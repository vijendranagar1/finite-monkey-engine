import os
from typing import List, Dict, Any, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from tqdm import tqdm

from .utils.scan_utils import ScanUtils
from prompt_factory.vul_prompt_common import VulPromptCommon
from prompt_factory.periphery_prompt import PeripheryPrompt
from prompt_factory.core_prompt import CorePrompt
from prompt_factory.assumption_validation_prompt import AssumptionValidationPrompt
from prompt_factory.prompt_assembler import PromptAssembler
from openai_api.openai import detect_vulnerabilities, analyze_code_assumptions
from logging_config import get_logger
import json


class VulnerabilityScanner:
    """Vulnerability scanner responsible for smart contract code vulnerability scanning"""
    
    def __init__(self, project_audit):
        self.project_audit = project_audit
        self.logger = get_logger(f"VulnerabilityScanner[{project_audit.project_id}]")

    def do_scan(self, task_manager, is_gpt4=False, filter_func=None):
        """Execute vulnerability scanning"""
        # Get task list
        tasks = task_manager.get_task_list()
        if len(tasks) == 0:
            return []

        print("🔄 Standard mode running")
        return self._scan_standard_mode(tasks, task_manager, filter_func, is_gpt4)

    def _scan_standard_mode(self, tasks, task_manager, filter_func, is_gpt4):
        """Standard mode scanning
        
        Execution strategy:
        1. Group tasks by group
        2. Tasks within the same group execute serially (ensure summary order within group)
        3. Different groups execute in parallel (improve overall efficiency)
        """
        max_threads = int(os.getenv("MAX_THREADS_OF_SCAN", 5))
        
        # Group tasks by group
        group_dict = {}
        for task in tasks:
            group_uuid = getattr(task, 'group', '') or 'no_group'
            if group_uuid not in group_dict:
                group_dict[group_uuid] = []
            group_dict[group_uuid].append(task)
        
        # Define processing function for each group (serially process tasks within group)
        def process_group(group_tasks):
            for task in group_tasks:
                self._process_single_task_standard(task, task_manager, filter_func, is_gpt4)
        
        # Parallel process different groups
        group_list = list(group_dict.values())
        ScanUtils.execute_parallel_scan(group_list, process_group, max_threads)
        return tasks

    def _execute_vulnerability_scan(self, task, task_manager, is_gpt4: bool) -> str:
        """Execute vulnerability scanning (using rules already determined in task)
        
        Note: Now uniformly using vulnerability_detection configuration (claude4sonnet), is_gpt4 parameter no longer used but retained for compatibility
        """
        try:
            # Get task's business_flow_code as code portion
            business_flow_code = getattr(task, 'business_flow_code', task.content)
            
            # Get rule already determined from task (checklist assigned during Planning phase)
            task_rule = getattr(task, 'rule', '')
            rule_key = getattr(task, 'rule_key', '')
            
            # Parse rule
            rule_list = []
            if task_rule:
                # 🎯 For assumption_violation type tasks, rule is directly in string format
                if rule_key == "assumption_violation":
                    rule_list = task_rule  # Directly use string
                else:
                    # For other task types, try to parse JSON format
                    try:
                        rule_list = json.loads(task_rule)
                    except json.JSONDecodeError as e:
                        self.logger.warning(f"Task {task.name} rule parsing failed: {e}")
                        rule_list = []
            
            # 🎯 New: Query same group existing results and generate summary based on group (controlled by environment variable switch)
            summary_in_reasoning = os.getenv("SUMMARY_IN_REASONING", "True").lower() == "true"
            group_summary = ""
            if summary_in_reasoning:
                group_summary = self._get_group_results_summary(task, task_manager)
            
            # Manually assemble prompt (use task's specific rule instead of index)
            assembled_prompt = self._assemble_prompt_with_specific_rule(
                business_flow_code, 
                rule_list, 
                rule_key
            )
            
            # 🎯 If same group summary is enabled and has summary content, add it to front of prompt
            if summary_in_reasoning and group_summary:
                from prompt_factory.group_summary_prompt import GroupSummaryPrompt
                enhanced_prefix = GroupSummaryPrompt.get_enhanced_reasoning_prompt_prefix()
                assembled_prompt = enhanced_prefix + group_summary + "\n\n" + "=" * 80 + "\n\n" + assembled_prompt
            
            # 🎯 Reasoning phase core vulnerability detection uniformly uses vulnerability_detection configuration (claude4sonnet)
            result = detect_vulnerabilities(assembled_prompt)
            
            # Save result
            if hasattr(task, 'id') and task.id:
                task_manager.update_result(task.id, result)
            else:
                self.logger.warning(f"Task {task.name} has no ID, cannot save result")
            
            print(f"✅ Task {task.name} scanning completed, using rule: {rule_key} ({len(rule_list)} check items)")
            return result
        except Exception as e:
            print(f"❌ Vulnerability scanning execution failed: {e}")
            return ""

    def _process_single_task_standard(self, task, task_manager, filter_func, is_gpt4):
        """Standard mode process single task"""
        # Check if task already scanned
        if ScanUtils.is_task_already_scanned(task):
            self.logger.info(f"Task {task.name} already scanned, skipping")
            return
        
        # Check if should scan this task
        if not ScanUtils.should_scan_task(task, filter_func):
            self.logger.info(f"Task {task.name} does not meet scanning criteria, skipping")
            return
        
        # Execute vulnerability scanning
        self._execute_vulnerability_scan(task, task_manager, is_gpt4)
    
    def _get_group_results_summary(self, task, task_manager) -> str:
        """Get results summary for same group tasks"""
        try:
            # Get task's group UUID
            group_uuid = getattr(task, 'group', None)
            if not group_uuid or group_uuid.strip() == "":
                return ""
            
            # Query tasks with results in same group
            tasks_with_results = task_manager.query_tasks_with_results_by_group(group_uuid)
            if not tasks_with_results:
                return ""
            
            # Exclude current task itself
            current_task_uuid = getattr(task, 'uuid', None)
            if current_task_uuid:
                tasks_with_results = [t for t in tasks_with_results if t.uuid != current_task_uuid]
            
            if not tasks_with_results:
                return ""
            
            # Use result summarizer to generate summary
            from .utils.group_result_summarizer import GroupResultSummarizer
            summary = GroupResultSummarizer.summarize_group_results(tasks_with_results)
            
            if summary:
                print(f"🔍 For task {task.name} found {len(tasks_with_results)} completed tasks in same group results summary")
            
            return summary or ""
        except Exception as e:
            self.logger.warning(f"Failed to get same group results summary: {e}")
            return ""

    def _assemble_prompt_with_specific_rule(self, code: str, rule_list: list, rule_key: str) -> str:
        """Assemble prompt using specific rule list"""
        
        # 🎯 Specially handle assumption_violation type tasks
        if rule_key == "assumption_violation":
            # For assumption validation, rule_list is in string format (single assumption statement)
            # Directly use dedicated assumption validation prompt
            return AssumptionValidationPrompt.get_assumption_validation_prompt(
                code, rule_list
            )
        
        # 🎯 Specially handle PURE_SCAN type tasks
        if rule_key == "PURE_SCAN":
            # Use pure scan's prompt assembler
            return PromptAssembler.assemble_prompt_pure(code)
        
        # Original vulnerability scanning logic (non-assumption type)
        else:
            rule_content = f"### {rule_key} Vulnerability Checks:\n"
            for i, rule in enumerate(rule_list, 1):
                rule_content += f"{i}. {rule}\n"
        
        # Assemble complete prompt
        ret_prompt = code + "\n" \
                    + PeripheryPrompt.role_set_move_common() + "\n" \
                    + PeripheryPrompt.task_set_blockchain_common() + "\n" \
                    + CorePrompt.core_prompt_assembled() + "\n" \
                    + rule_content + "\n" \
                    + PeripheryPrompt.guidelines() + "\n" \
                    + PeripheryPrompt.jailbreak_prompt()
        
        return ret_prompt 