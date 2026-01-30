import json
import random
import csv
import sys
import os
import os.path
import uuid
from typing import List, Dict, Tuple, Optional

from dao.task_mgr import ProjectTaskMgr
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dao.entity import Project_Task
from openai_api.openai import extract_structured_json
from prompt_factory.core_prompt import CorePrompt
from prompt_factory.vul_prompt_common import VulPromptCommon
import json
from .business_flow_utils import BusinessFlowUtils
from .config_utils import ConfigUtils
from .complexity import complexity_calculator
from .call_tree_utils import CallTreeUtils
from .assumption_validation import AssumptionValidator

# 直接使用tree_sitter_parsing而不是通过context
from tree_sitter_parsing import TreeSitterProjectAudit, parse_project, TreeSitterProjectFilter


class PlanningProcessor:
    """Planning processor responsible for new planning logic based on public function downstream deep scanning"""
    
    def __init__(self, project_audit: TreeSitterProjectAudit, taskmgr: ProjectTaskMgr):
        """
        Directly accept project audit results instead of indirectly through ContextFactory
        
        Args:
            project_audit: TreeSitterProjectAudit instance containing parsed project data
            taskmgr: Task manager
        """
        self.project_audit = project_audit
        self.taskmgr = taskmgr
        
        # 从project_audit获取核心数据
        self.functions = project_audit.functions
        self.functions_to_check = project_audit.functions_to_check
        self.call_trees = project_audit.call_trees
        
        # Initialize call tree utils
        self.call_tree_utils = CallTreeUtils(project_audit)
        
        # Initialize assumption validator
        self.assumption_validator = AssumptionValidator(self.call_tree_utils)
        
        # RAG functionality (optional, if needed)
        self.rag_processor = None
    
    def initialize_rag_processor(self, lancedb_path, project_id):
        """Initialize RAG processor (optional functionality)"""
        try:
            from context.rag_processor import RAGProcessor
            # Correctly pass parameters: project_audit as first argument
            self.rag_processor = RAGProcessor(self.project_audit, lancedb_path, project_id)
            print("✅ RAG processor initialization completed")
            print(f"📊 Build RAG based on {len(self.functions_to_check)} tree-sitter parsed functions")
            call_trees = getattr(self.project_audit, 'call_trees', [])
            print(f"🔗 Build relational RAG using {len(call_trees)} call trees")
        except ImportError:
            print("⚠️  RAG processor unavailable, will use simplified search")
            self.rag_processor = None
        except Exception as e:
            print(f"⚠️  RAG processor initialization failed: {e}")
            self.rag_processor = None
    
    def find_public_functions_by_language(self) -> Dict[str, List[Dict]]:
        """Find all public functions by language type
        
        Returns:
            Dict[str, List[Dict]]: Dictionary of public functions categorized by language
        """
        public_functions_by_lang = {
            'solidity': [],
            'rust': [],
            'cpp': [],
            'move': []
        }
        
        for func in self.functions_to_check:
            # Check visibility
            visibility = func.get('visibility', '').lower()
            func_name = func.get('name', '')
            relative_path = func.get('relative_file_path', '').lower()
            
            # Determine language type and public visibility
            # Note: Use file extension instead of language name in path to avoid misjudgment (e.g. vbsol project misidentified as solidity)
            if relative_path.endswith('.sol'):
                if visibility in ['public', 'external']:
                    public_functions_by_lang['solidity'].append(func)
            elif relative_path.endswith('.rs'):
                if visibility == 'pub' or visibility == 'public':
                    public_functions_by_lang['rust'].append(func)
            elif relative_path.endswith('.cpp') or relative_path.endswith('.c') or relative_path.endswith('.cc') or relative_path.endswith('.h'):
                if visibility == 'public' or not visibility:  # C++ defaults to public
                    if "exec" in func_name:
                        public_functions_by_lang['cpp'].append(func)
            elif relative_path.endswith('.move'):
                if visibility == 'public' or visibility == 'public(friend)':
                    public_functions_by_lang['move'].append(func)
        
        # Print statistics
        total_public = sum(len(funcs) for funcs in public_functions_by_lang.values())
        print(f"🔍 Found {total_public} public functions:")
        for lang, funcs in public_functions_by_lang.items():
            if funcs:
                print(f"  📋 {lang}: {len(funcs)} public functions")
        
        return public_functions_by_lang
        
    def convert_tasks_to_project_tasks_v3(self, tasks: List[Dict]) -> List[Project_Task]:
        """Convert task data to Project_Task entities (V3 version)"""
        project_tasks = []
        
        for task in tasks:
            root_function = task['root_function']
            rule_list = task['rule_list']
            downstream_content = task.get('downstream_content', '')
            
            # Build business_flow_code: root func content + all downstream content
            business_flow_code = root_function.get('content', '')
            if downstream_content:
                business_flow_code += '\n\n' + downstream_content
            
            # Create Project_Task instance
            # scan_record will be assigned during validation
            
            # Create Project_Task instance (UUID will be auto-generated)
            project_task = Project_Task(
                project_id=self.taskmgr.project_id,
                name=root_function.get('name', ''),  # Contract name + function name connected by dot
                content=root_function.get('content', ''),  # Root function content
                rule=json.dumps(rule_list, ensure_ascii=False, indent=2),  # Original list
                rule_key=task.get('rule_key', ''),  # Rule key
                start_line=str(root_function.get('start_line', '')),
                end_line=str(root_function.get('end_line', '')),
                relative_file_path=root_function.get('relative_file_path', ''),
                absolute_file_path=root_function.get('absolute_file_path', ''),
                business_flow_code=business_flow_code,
                group=task.get('group', '')  # Task group UUID
            )
            
            project_tasks.append(project_task)
        
        return project_tasks
    
    def create_database_tasks_v3(self, project_tasks: List[Project_Task]):
        """Store Project_Task entities to database (V3 version)"""
        print(f"💾 Starting to store {len(project_tasks)} tasks to database...")
        
        success_count = 0
        for project_task in project_tasks:
            try:
                self.taskmgr.save_task(project_task)
                success_count += 1
            except Exception as e:
                print(f"⚠️ Failed to save task: {project_task.name} - {str(e)}")
        
        print(f"✅ Successfully stored {success_count}/{len(project_tasks)} tasks")


    def create_public_function_tasks_v3(self, max_depth: int = 5) -> List[Dict]:
        """Create new version tasks for each public function (V3 version)
        Use call tree to get downstream content, create multiple tasks based on base_iteration_count
        
        Different behavior based on scan_mode:
        - PURE_SCAN: Ignore checklist, create base_iteration_count tasks for each public function
        - Other modes: Create base_iteration_count tasks for each public function + each rule_key
        
        Single file mode (SINGLE_FILE_MODE=true):
        - Create tasks by file, don't get downstream
        - Each file as one business_flow_code
        
        Args:
            max_depth: Maximum depth limit
            
        Returns:
            List[Dict]: Task list, each task has unique UUID
        """
        print("🚀 Starting to create new version tasks (V3)...")
        
        # Get scan configuration
        scan_config = ConfigUtils.get_scan_configuration()
        scan_mode = scan_config['scan_mode']
        base_iteration_count = scan_config['base_iteration_count']
        
        # Check if single file mode is enabled
        single_file_mode = os.getenv('SINGLE_FILE_MODE', 'false').lower() == 'true'
        
        print(f"📋 Scan mode: {scan_mode}")
        print(f"🔄 Base iteration count: {base_iteration_count}")
        
        if single_file_mode:
            print(f"📄 Single file mode: Enabled")
            return self._create_single_file_tasks(scan_mode, base_iteration_count)
        
        # Get all public functions
        public_functions_by_lang = self.find_public_functions_by_language()
        
        # 🎯 Filter functions based on complexity (optimized based on fishcake project analysis)
        # Filter strategy: Simple functions with cognitive complexity=0 and cyclomatic complexity≤2 will be skipped
        # Can be disabled via environment variable ENABLE_COMPLEXITY_FILTER=false
        public_functions_by_lang = complexity_calculator.filter_functions_by_complexity(public_functions_by_lang)
        
        tasks = []
        task_id = 0
        
        # Decide task creation logic based on scan_mode
        if scan_mode == 'PURE_SCAN':
            print("🎯 PURE_SCAN mode: Ignoring all checklists")
            
            for lang, public_funcs in public_functions_by_lang.items():
                if not public_funcs:
                    continue
                    
                print(f"\n📋 Processing {len(public_funcs)} public functions in {lang} language...")
                
                for public_func in public_funcs:
                    func_name = public_func['name']                    
                    # print(f"  🔍 Analyzing public function: {func_name}")
                    
                    if "test" in str(func_name).lower():
                        print("Found test function, skipping")
                        continue

                    # Use call tree to get downstream content
                    downstream_content = self.call_tree_utils.get_downstream_content_with_call_tree(func_name, max_depth)
                    
                    # Check if iteration count needs to be reduced
                    actual_iteration_count = base_iteration_count
                    if public_func.get('reduced_iterations', False):
                        actual_iteration_count = 4  # Reduce to 4 times
                        print(f"  🔄 Detected medium complexity function, iteration count reduced to {actual_iteration_count}")
                    
                    # Create actual iteration count tasks for each public function
                    for iteration in range(actual_iteration_count):
                        # Generate a group UUID for each iteration
                        group_uuid = str(uuid.uuid4())
                        
                        task_data = {
                            'task_id': task_id,
                            'iteration_index': iteration + 1,
                            'language': lang,
                            'root_function': public_func,
                            'rule_key': 'PURE_SCAN',
                            'rule_list': [],  # No checklist in PURE_SCAN mode
                            'downstream_content': downstream_content,
                            'max_depth': max_depth,
                            'task_type': 'public_function_pure_scan',
                            'group': group_uuid  # Assign a group UUID for each iteration
                        }
                        
                        tasks.append(task_data)
                        task_id += 1
                        
                        print(f"    ✅ Created task: PURE_SCAN - Iteration {iteration + 1}/{actual_iteration_count} (Group: {group_uuid[:8]}...)")
        
        else:
            # Non-PURE_SCAN mode: Use checklist
            print(f"📄 Standard mode: Using checklist")
            
            # Get all check rules
            all_checklists = VulPromptCommon.vul_prompt_common_new()
            
            for lang, public_funcs in public_functions_by_lang.items():
                if not public_funcs:
                    continue
                    
                print(f"\n📋 Processing {len(public_funcs)} public functions in {lang} language...")
                
                for public_func in public_funcs:
                    func_name = public_func['name']
                    
                    # print(f"  🔍 Analyzing public function: {func_name}")
                    if "test" in str(func_name).lower():
                        print("Found test function, skipping")
                        continue

                    
                    # Use call tree to get downstream content
                    downstream_content = self.call_tree_utils.get_downstream_content_with_call_tree(func_name, max_depth)

                    # # Add root func content
                    # downstream_content = public_func['content'] + '\n\n' + downstream_content
                    
                    # Check if iteration count needs to be reduced
                    actual_iteration_count = base_iteration_count
                    if public_func.get('reduced_iterations', False):
                        actual_iteration_count = 4  # Reduce to 4 times
                        print(f"  🔄 Detected medium complexity function, iteration count reduced to {actual_iteration_count}")
                    
                    # Create actual iteration count tasks for each check type
                    for rule_key, rule_list in all_checklists.items():
                        # Generate a group UUID for each rule_key, rule_list combination
                        group_uuid = str(uuid.uuid4())
                        
                        for iteration in range(actual_iteration_count):
                            task_data = {
                                'task_id': task_id,
                                'iteration_index': iteration + 1,
                                'language': lang,
                                'root_function': public_func,
                                'rule_key': rule_key,
                                'rule_list': rule_list,
                                'downstream_content': downstream_content,
                                'max_depth': max_depth,
                                'task_type': 'public_function_checklist_scan',
                                'group': group_uuid  # Assign a group UUID for each rule_key, rule_list combination
                            }
                            
                            tasks.append(task_data)
                            task_id += 1
                        
                        print(f"    ✅ Created task group: {rule_key} - {actual_iteration_count} iterations (Group: {group_uuid[:8]}...)")
                        
        if os.getenv("SCAN_MODE_AVA", "False").lower() == "true":
            #==========New detection mode AVA (Assumption Violation Analysis)==========
            # In this mode, code assumption evaluation is performed, checklist generated based on assumptions, then scanned
            print("🎯 AVA mode: Performing code assumption evaluation checklist generation")
            # Input code to test, output checklist, corresponding rule key called assumption_violation
            # Then generate tasks based on checklist and add to tasks
            
            # Use multithreading to process function analysis
            self.assumption_validator.process_ava_mode_with_threading(public_functions_by_lang, max_depth, tasks, task_id)


        
        print(f"\n🎉 Task creation completed!")
        print(f"  Total: {len(tasks)} tasks")
        print(f"  Scan mode: {scan_mode}")
        print(f"  Base iteration count: {base_iteration_count}")
        print(f"  Maximum depth: {max_depth}")
        
        return tasks
    
    def _create_single_file_tasks(self, scan_mode: str, base_iteration_count: int) -> List[Dict]:
        """Single file mode: Create tasks for each file (scan all project files)
        
        Args:
            scan_mode: Scan mode
            base_iteration_count: Base iteration count
            
        Returns:
            List[Dict]: Task list
        """
        print("📄 Single file mode: Creating tasks by file (scanning all project files)")
        
        # 🎯 Collect all code files in project (no longer filter public functions)
        file_set = set()
        file_to_lang = {}
        
        # Get all file paths from functions_to_check
        for func in self.functions_to_check:
            file_path = func.get('absolute_file_path', '')
            relative_path = func.get('relative_file_path', '')
            
            if file_path and relative_path:
                # Skip test files (but allow main contract file named test.sol)
                # Only skip explicit test files: filename starts with .t. or contains _test, Test etc. test identifiers
                filename = os.path.basename(relative_path).lower()
                if '.t.sol' in relative_path or filename.startswith('test_') or '_test.' in filename:
                    continue
                    
                file_set.add(file_path)
                
                # Determine language based on file extension
                if relative_path.endswith('.sol'):
                    file_to_lang[file_path] = 'solidity'
                elif relative_path.endswith('.rs'):
                    file_to_lang[file_path] = 'rust'
                elif relative_path.endswith('.move'):
                    file_to_lang[file_path] = 'move'
                elif relative_path.endswith(('.cpp', '.c', '.cc', '.h', '.hpp')):
                    file_to_lang[file_path] = 'cpp'
                elif relative_path.endswith('.go'):
                    file_to_lang[file_path] = 'go'
                else:
                    file_to_lang[file_path] = 'unknown'
        
        print(f"📊 Found {len(file_set)} project files")
        
        tasks = []
        task_id = 0
        
        # Decide whether to use checklist based on scan_mode
        if scan_mode == 'PURE_SCAN':
            print("🎯 PURE_SCAN mode: Ignoring all checklists")
            
            for file_path in sorted(file_set):
                lang = file_to_lang.get(file_path, 'unknown')
                
                # Read entire file content
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        file_content = f.read()
                except Exception as e:
                    print(f"  ⚠️ Failed to read file: {file_path} - {e}")
                    continue
                
                # Get relative path as display name
                relative_path = os.path.relpath(file_path)
                file_name = os.path.basename(file_path)
                
                print(f"  📄 Processing file: {relative_path}")
                
                # Create base_iteration_count tasks for each file
                for iteration in range(base_iteration_count):
                    group_uuid = str(uuid.uuid4())
                    
                    # Create a virtual root_function object (representing the entire file)
                    file_function = {
                        'name': file_name,
                        'content': file_content,
                        'start_line': 1,
                        'end_line': file_content.count('\n') + 1,
                        'relative_file_path': relative_path,
                        'absolute_file_path': file_path,
                        'visibility': 'file',
                        'type': 'FileLevel'
                    }
                    
                    task_data = {
                        'task_id': task_id,
                        'iteration_index': iteration + 1,
                        'language': lang,
                        'root_function': file_function,
                        'rule_key': 'PURE_SCAN',
                        'rule_list': [],
                        'downstream_content': '',  # Single file mode doesn't use downstream
                        'max_depth': 0,
                        'task_type': 'single_file_pure_scan',
                        'group': group_uuid
                    }
                    
                    tasks.append(task_data)
                    task_id += 1
                
                print(f"    ✅ Created {base_iteration_count} tasks")
        
        else:
            # Standard mode: Use checklist
            print(f"📄 Standard mode: Using checklist")
            
            # Get all check rules
            all_checklists = VulPromptCommon.vul_prompt_common_new()
            
            for file_path in sorted(file_set):
                lang = file_to_lang.get(file_path, 'unknown')
                
                # Read entire file content
                try:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        file_content = f.read()
                except Exception as e:
                    print(f"  ⚠️ Failed to read file: {file_path} - {e}")
                    continue
                
                # Get relative path as display name
                relative_path = os.path.relpath(file_path)
                file_name = os.path.basename(file_path)
                
                print(f"  📄 Processing file: {relative_path}")
                
                # Create a virtual root_function object (representing the entire file)
                file_function = {
                    'name': file_name,
                    'content': file_content,
                    'start_line': 1,
                    'end_line': file_content.count('\n') + 1,
                    'relative_file_path': relative_path,
                    'absolute_file_path': file_path,
                    'visibility': 'file',
                    'type': 'FileLevel'
                }
                
                # Create tasks for each check type
                for rule_key, rule_list in all_checklists.items():
                    group_uuid = str(uuid.uuid4())
                    
                    for iteration in range(base_iteration_count):
                        task_data = {
                            'task_id': task_id,
                            'iteration_index': iteration + 1,
                            'language': lang,
                            'root_function': file_function,
                            'rule_key': rule_key,
                            'rule_list': rule_list,
                            'downstream_content': '',  # Single file mode doesn't use downstream
                            'max_depth': 0,
                            'task_type': 'single_file_checklist_scan',
                            'group': group_uuid
                        }
                        
                        tasks.append(task_data)
                        task_id += 1
                    
                    print(f"    ✅ Created task group: {rule_key} - {base_iteration_count} iterations")
        
        print(f"\n🎉 Single file mode task creation completed!")
        print(f"  Total: {len(tasks)} tasks")
        print(f"  File count: {len(file_set)}")
        print(f"  Scan mode: {scan_mode}")
        print(f"  Base iteration count: {base_iteration_count}")
        
        return tasks
    
        

    

    def process_for_common_project_mode(self, max_depth: int = 5) -> Dict:
        """New COMMON_PROJECT mode processing logic - using V3 version"""
        
        print("🎯 Starting V3 version Planning mode (using call tree and all_checklists)")
        print("="*60)
        
        try:
            # 0. Check if project_id already has tasks
            existing_tasks = self.taskmgr.query_task_by_project_id(self.project_audit.project_id)
            if existing_tasks and len(existing_tasks) > 0:
                print(f"⚠️ Project {self.project_audit.project_id} already has {len(existing_tasks)} tasks, skipping task creation")
                return {
                    'success': True,
                    'message': f'Project {self.project_audit.project_id} already has tasks, skip creation',
                    'tasks_created': 0,
                    'project_tasks_created': len(existing_tasks),
                    'tasks_by_language': {},
                    'max_depth_used': max_depth,
                    'skipped': True
                }
            
            # 1. Use V3 method to create tasks
            tasks = self.create_public_function_tasks_v3(max_depth)
            
            if not tasks:
                print("⚠️ No tasks created, possibly no public functions found")
                return {
                    'success': False,
                    'message': 'No public functions found',
                    'tasks_created': 0
                }
            
            # 2. Convert and store tasks to database
            project_tasks = self.convert_tasks_to_project_tasks_v3(tasks)
            self.create_database_tasks_v3(project_tasks)
            
            # 3. Return processing results
            result = {
                'success': True,
                'message': 'Planning task creation successful',
                'tasks_created': len(tasks),
                'project_tasks_created': len(project_tasks),
                'tasks_by_language': {},
                'max_depth_used': max_depth
            }
            
            # Count tasks per language
            for task in tasks:
                lang = task['language']
                if lang not in result['tasks_by_language']:
                    result['tasks_by_language'][lang] = 0
                result['tasks_by_language'][lang] += 1
            
            print(f"\n🎉 V3 Planning processing completed:")
            print(f"  📊 Created tasks: {result['tasks_created']}")
            print(f"  💾 Stored to database: {result['project_tasks_created']}")
            print(f"  📏 Used maximum depth: {result['max_depth_used']}")
            print(f"  🌐 Language distribution: {result['tasks_by_language']}")
            print(f"  🔍 Used call tree to get downstream content")
            print(f"  📋 Used all_checklists to generate check rules")
            
            return result
            
        except Exception as e:
            print(f"❌ Planning processing failed: {e}")
            import traceback
            traceback.print_exc()
            
            return {
                'success': False,
                'message': f'Planning processing failed: {str(e)}',
                'tasks_created': 0
            }
    
    

    def do_planning(self):
        """Execute planning processing - call process_for_common_project_mode method"""
        return self.process_for_common_project_mode()
    