#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Tree-sitter Based Project Parser
Use tree-sitter instead of ANTLR for project parsing
"""

import os
import re
from pathlib import Path
from typing import List, Dict, Any, Optional
import sys

# 使用安装的tree-sitter包
from tree_sitter import Language, Parser, Node
import tree_sitter_solidity
import tree_sitter_rust
import tree_sitter_cpp
import tree_sitter_go

# Move language support is optional
try:
    import tree_sitter_move
    MOVE_AVAILABLE = True
except (ImportError, OSError) as e:
    print(f"⚠️  Warning: tree-sitter-move not available: {e}")
    print("   Move language support disabled. Other languages will work normally.")
    MOVE_AVAILABLE = False
    tree_sitter_move = None

# Import document chunker
try:
    from .document_chunker import chunk_project_files
    from .chunk_config import ChunkConfigManager
except ImportError:
    # If relative import fails, try direct import
    from document_chunker import chunk_project_files
    from chunk_config import ChunkConfigManager

# 创建语言对象
LANGUAGES = {
    'solidity': Language(tree_sitter_solidity.language()),
    'rust': Language(tree_sitter_rust.language()),
    'cpp': Language(tree_sitter_cpp.language()),
    'go': Language(tree_sitter_go.language())
}

# Add Move support if available
if MOVE_AVAILABLE:
    LANGUAGES['move'] = Language(tree_sitter_move.language())

TREE_SITTER_AVAILABLE = True
num_languages = len(LANGUAGES)
print(f"✅ Tree-sitter parser loaded, supporting {num_languages} languages: {', '.join(LANGUAGES.keys())}")


class LanguageType:
    SOLIDITY = 'solidity'
    RUST = 'rust'
    CPP = 'cpp'
    MOVE = 'move'
    GO = 'go'


class TreeSitterProjectFilter(object):
    """Tree-sitter based project filter"""
    
    def __init__(self):
        pass

    def filter_file(self, path, filename):
        """Filter files"""
        # Check file extension - supports five languages: Solidity, Rust, C++, Move, Go
        valid_extensions = ('.sol', '.rs', '.move', '.c', '.cpp', '.cxx', '.cc', '.C', '.h', '.hpp', '.hxx', '.go')
        if not any(filename.endswith(ext) for ext in valid_extensions) or filename.endswith('.t.sol'):
            return True
        
        return False

    def filter_contract(self, function):
        """Filter contract functions"""
        # Supported languages without filtering: rust, move, cpp
        # Check file extension or function name features to identify language type
        file_path = function.get('file_path', '')
        if file_path:
            if file_path.endswith('.rs'):  # Rust file
                return False
            if file_path.endswith('.move'):  # Move file
                return False
            if file_path.endswith(('.c', '.cpp', '.cxx', '.cc', '.C', '.h', '.hpp', '.hxx')):  # C++ file
                return False
        
        # Compatible with old naming conventions
        if '_rust' in function["name"]:
            return False
        if '_move' in function["name"]:
            return False
        if '_cpp' in function["name"]:
            return False
        
        # Filter constructor and receive functions
        if function.get('visibility') in ['constructor', 'receive', 'fallback']:
            return True
        
        return False

    def should_check_function_code_if_statevar_assign(self, function_code, contract_code):
        """Check if state variable assignment check should be performed in function code"""
        return True

    def check_function_code_if_statevar_assign(self, function_code, contract_code):
        """Check state variable assignments in function code"""
        return self.should_check_function_code_if_statevar_assign(function_code, contract_code)


def _detect_language_from_path(file_path: Path) -> Optional[str]:
    """Detect language type from file path"""
    suffix = file_path.suffix.lower()
    
    if suffix == '.sol':
        return 'solidity'
    elif suffix == '.rs':
        return 'rust'
    elif suffix in ['.cpp', '.cc', '.cxx', '.c', '.h', '.hpp', '.hxx']:
        return 'cpp'
    elif suffix == '.move':
        return 'move'
    elif suffix == '.go':
        return 'go'
    return None


def _extract_functions_from_node(node: Node, source_code: bytes, language: str, file_path: str) -> List[Dict]:
    """Extract function information from AST nodes"""
    functions = []
    
    def traverse_node(node, contract_name=""):
        if node.type == 'function_definition' and language == 'solidity':
            # Solidity function definition
            func_info = _parse_solidity_function(node, source_code, contract_name, file_path)
            if func_info:
                functions.append(func_info)
        
        elif node.type == 'function_item' and language == 'rust':
            # Rust function definition
            func_info = _parse_rust_function(node, source_code, file_path)
            if func_info:
                functions.append(func_info)
        
        elif node.type == 'function_definition' and language == 'cpp':
            # C++ function definition
            func_info = _parse_cpp_function(node, source_code, file_path)
            if func_info:
                functions.append(func_info)
        
        elif node.type == 'function_decl' and language == 'move':
            # Move function definition
            func_info = _parse_move_function(node, source_code, file_path)
            if func_info:
                functions.append(func_info)
        
        elif node.type == 'function_declaration' and language == 'go':
            # Go function definition
            func_info = _parse_go_function(node, source_code, file_path)
            if func_info:
                functions.append(func_info)
        
        elif node.type == 'contract_declaration' and language == 'solidity':
            # Solidity contract declaration
            contract_name = _get_node_text(node.child_by_field_name('name'), source_code)
        
        # Recursively traverse child nodes
        for child in node.children:
            traverse_node(child, contract_name)
    
    traverse_node(node)
    return functions


def _get_node_text(node: Node, source_code: bytes) -> str:
    """Get the source code text corresponding to the node"""
    if node is None:
        return ""
    return source_code[node.start_byte:node.end_byte].decode('utf-8')


def _extract_function_calls(node: Node, source_code: bytes) -> List[str]:
    """Extract function calls from function nodes"""
    calls = []
    
    def traverse_for_calls(node):
        # Move language function call node types
        if node.type in ['call_expr', 'receiver_call']:
            called_func = _get_function_call_name(node, source_code)
            if called_func:
                calls.append(called_func)
        # Other language function call node types
        elif node.type == 'call_expression':
            called_func = _get_function_call_name(node, source_code)
            if called_func:
                calls.append(called_func)
        
        # Recursively traverse child nodes
        for child in node.children:
            traverse_for_calls(child)
    
    traverse_for_calls(node)
    return calls


def _get_function_call_name(call_node: Node, source_code: bytes) -> Optional[str]:
    """Extract the called function name from call_expression node"""
    try:
        # Move language: call_expr and receiver_call
        if call_node.type == 'call_expr':
            # Move function call: name_access_chain + call_args
            for child in call_node.children:
                if child.type == 'name_access_chain':
                    chain_text = _get_node_text(child, source_code).strip()
                    # Handle module calls: module::function -> module.function
                    if '::' in chain_text:
                        parts = chain_text.split('::')
                        if len(parts) >= 2:
                            module_name = parts[-2]
                            func_name = parts[-1]
                            return f"{module_name}.{func_name}"
                    # Simple function call
                    return chain_text
        elif call_node.type == 'receiver_call':
            # Move method call: obj.method()
            for child in call_node.children:
                if child.type == 'identifier':
                    # Return method name
                    return _get_node_text(child, source_code).strip()
        
        # Traverse call_expression child nodes to find function name (Rust/Solidity)
        for child in call_node.children:
            # Rust: scoped_identifier (e.g. instructions::borrow)
            if child.type == 'scoped_identifier':
                scoped_text = _get_node_text(child, source_code).strip()
                # Convert Rust module calls to our naming format
                # instructions::withdraw -> withdraw.withdraw
                if '::' in scoped_text:
                    parts = scoped_text.split('::')
                    if len(parts) >= 2:
                        module_name = parts[-2]  # instructions
                        func_name = parts[-1]    # withdraw
                        # For instructions module, function name is the file name
                        if module_name == 'instructions':
                            return f"{func_name}.{func_name}"
                        else:
                            return f"{module_name}.{func_name}"
                return scoped_text  # Keep original name as fallback
            # Rust: identifier (e.g. simple_function_call)
            elif child.type == 'identifier':
                return _get_node_text(child, source_code).strip()
            # Rust: field_expression (e.g. obj.method)
            elif child.type == 'field_expression':
                field_text = _get_node_text(child, source_code).strip()
                return field_text
            # Solidity: expression
            elif child.type == 'expression':
                # Find actual function name in expression
                for expr_child in child.children:
                    if expr_child.type == 'identifier':
                        # Simple function call, e.g.: functionName()
                        return _get_node_text(expr_child, source_code).strip()
                    elif expr_child.type == 'member_expression':
                        # Member function call, e.g.: obj.method()
                        member_text = _get_node_text(expr_child, source_code).strip()
                        if '.' in member_text:
                            return member_text.split('.')[-1]  # Return method name
                        return member_text
            # Solidity: member_expression (as fallback)
            elif child.type == 'member_expression':
                member_text = _get_node_text(child, source_code).strip()
                if '.' in member_text:
                    return member_text.split('.')[-1]
                return member_text
        return None
    except Exception:
        return None


def _parse_solidity_function(node: Node, source_code: bytes, contract_name: str, file_path: str) -> Optional[Dict]:
    """Parse Solidity functions"""
    try:
        name_node = node.child_by_field_name('name')
        if not name_node:
            return None
        
        func_name = _get_node_text(name_node, source_code)
        func_content = _get_node_text(node, source_code)
        
        # Extract visibility
        visibility = 'public'  # default
        for child in node.children:
            if child.type == 'visibility':
                # Find specific visibility keywords in visibility node's children
                for vis_child in child.children:
                    if vis_child.type in ['public', 'private', 'internal', 'external']:
                        visibility = vis_child.type
                        break
                break
        
        # Extract modifiers and parameters
        modifiers = []
        parameters = []
        return_type = ''
        
        for child in node.children:
            if child.type == 'modifier_invocation':
                # Parse modifiers
                modifier_name = _get_node_text(child, source_code).strip()
                if modifier_name:
                    modifiers.append(modifier_name)
            elif child.type == 'parameter':
                # Parse parameters
                param_text = _get_node_text(child, source_code).strip()
                if param_text:
                    parameters.append(param_text)
            elif child.type == 'return_type_definition':
                # Parse return type
                return_type = _get_node_text(child, source_code).strip().replace('returns', '').strip().strip('(').strip(')')
        
        # Extract function calls
        function_calls = _extract_function_calls(node, source_code)
        
        return {
            'name': f"{contract_name}.{func_name}" if contract_name else func_name,
            'contract_name': contract_name,
            'content': func_content,
            'signature': func_content.split('{')[0].strip() if '{' in func_content else func_content,
            'visibility': visibility,
            'modifiers': modifiers,
            'parameters': parameters,
            'return_type': return_type,
            'calls': function_calls,
            'line_number': node.start_point[0] + 1,
            'start_line': node.start_point[0] + 1,
            'end_line': node.end_point[0] + 1,
            'file_path': file_path,
            'relative_file_path': os.path.relpath(file_path) if file_path else '',
            'absolute_file_path': os.path.abspath(file_path) if file_path else '',
            'type': 'FunctionDefinition'
        }
    except Exception as e:
        print(f"Failed to parse Solidity function: {e}")
        return None


def _parse_rust_function(node: Node, source_code: bytes, file_path: str) -> Optional[Dict]:
    """Parse Rust functions"""
    try:
        name_node = node.child_by_field_name('name')
        if not name_node:
            return None
        
        func_name = _get_node_text(name_node, source_code)
        func_content = _get_node_text(node, source_code)
        
        # Extract filename from file path (without extension)
        import os
        file_name = os.path.splitext(os.path.basename(file_path))[0] if file_path else 'unknown'
        
        # Extract visibility modifiers
        visibility = 'private'  # Rust defaults to private
        modifiers = []
        parameters = []
        return_type = ''
        
        for child in node.children:
            if child.type == 'visibility_modifier':
                # Rust visibility: pub, pub(crate), pub(super), pub(in path)
                vis_text = _get_node_text(child, source_code).strip()
                if vis_text.startswith('pub'):
                    visibility = 'public'
                    if '(' in vis_text:  # pub(crate), pub(super) etc.
                        modifiers.append(vis_text)
            elif child.type == 'parameters':
                # Parse parameter list
                param_text = _get_node_text(child, source_code).strip().strip('(').strip(')')
                if param_text:
                    # Simple parameter splitting (can be further optimized)
                    params = [p.strip() for p in param_text.split(',') if p.strip()]
                    parameters.extend(params)
            elif child.type in ['type', 'primitive_type', 'generic_type']:
                # Possibly return type
                return_type = _get_node_text(child, source_code).strip()
        
        # Check if there's a return type arrow
        if '->' in func_content:
            return_part = func_content.split('->')[1].split('{')[0].strip() if '{' in func_content else func_content.split('->')[1].strip()
            if return_part:
                return_type = return_part
        
        # Extract function calls
        function_calls = _extract_function_calls(node, source_code)
        
        return {
            'name': f"{file_name}.{func_name}",  # Changed to filename.functionname format
            'contract_name': file_name,  # Changed to filename
            'content': func_content,
            'signature': func_content.split('{')[0].strip() if '{' in func_content else func_content,
            'visibility': visibility,
            'modifiers': modifiers,
            'parameters': parameters,
            'return_type': return_type,
            'calls': function_calls,
            'line_number': node.start_point[0] + 1,
            'start_line': node.start_point[0] + 1,
            'end_line': node.end_point[0] + 1,
            'file_path': file_path,
            'relative_file_path': os.path.relpath(file_path) if file_path else '',
            'absolute_file_path': os.path.abspath(file_path) if file_path else '',
            'type': 'FunctionDefinition'
        }
    except Exception as e:
        print(f"Failed to parse Rust function: {e}")
        return None


def _parse_cpp_function(node: Node, source_code: bytes, file_path: str) -> Optional[Dict]:
    """Parse C++ functions"""
    try:
        declarator = node.child_by_field_name('declarator')
        if not declarator:
            return None
        
        # 提取函数名（从 declarator 中提取）
        func_name = ''
        if declarator.type == 'function_declarator':
            name_node = declarator.child_by_field_name('declarator')
            if name_node:
                func_name = _get_node_text(name_node, source_code).strip()
        else:
            func_name = _get_node_text(declarator, source_code).strip()
        
        # 如果仍然没有名称，尝试其他方法
        if not func_name or '(' in func_name:
            func_name = func_name.split('(')[0].strip() if '(' in func_name else func_name
        
        func_content = _get_node_text(node, source_code)
        
        # 提取返回类型、可见性和修饰符
        visibility = 'public'  # C++默认公有（在class中可能不同）
        modifiers = []
        parameters = []
        return_type = ''
        
        # 提取返回类型
        type_node = node.child_by_field_name('type')
        if type_node:
            return_type = _get_node_text(type_node, source_code).strip()
        
        # 提取参数
        if declarator.type == 'function_declarator':
            params_node = declarator.child_by_field_name('parameters')
            if params_node:
                param_text = _get_node_text(params_node, source_code).strip().strip('(').strip(')')
                if param_text and param_text != 'void':
                    # 简单分割参数
                    params = [p.strip() for p in param_text.split(',') if p.strip() and p.strip() != 'void']
                    parameters.extend(params)
        
        # 检查修饰符（static, const, virtual, override 等）
        for child in node.children:
            if child.type in ['storage_class_specifier', 'type_qualifier']:
                modifier_text = _get_node_text(child, source_code).strip()
                if modifier_text in ['static', 'const', 'virtual', 'override', 'final', 'inline']:
                    modifiers.append(modifier_text)
        
        # 检查声明中的const修饰符
        if 'const' in func_content and func_content.count('const') > len([m for m in modifiers if m == 'const']):
            if 'const' not in modifiers:
                modifiers.append('const')
        
        # 提取函数调用
        function_calls = _extract_function_calls(node, source_code)
        
        return {
            'name': f"_cpp.{func_name}",
            'contract_name': 'CppModule',
            'content': func_content,
            'signature': func_content.split('{')[0].strip() if '{' in func_content else func_content,
            'visibility': visibility,
            'modifiers': modifiers,
            'parameters': parameters,
            'return_type': return_type,
            'calls': function_calls,
            'line_number': node.start_point[0] + 1,
            'start_line': node.start_point[0] + 1,
            'end_line': node.end_point[0] + 1,
            'file_path': file_path,
            'relative_file_path': os.path.relpath(file_path) if file_path else '',
            'absolute_file_path': os.path.abspath(file_path) if file_path else '',
            'type': 'FunctionDefinition'
        }
    except Exception as e:
        print(f"Failed to parse C++ function: {e}")
        return None


def _parse_move_function(node: Node, source_code: bytes, file_path: str) -> Optional[Dict]:
    """Parse Move functions"""
    try:
        name_node = node.child_by_field_name('name')
        if not name_node:
            return None
        
        func_name = _get_node_text(name_node, source_code)
        func_content = _get_node_text(node, source_code)
        
        # 提取可见性、修饰符、参数和返回类型
        visibility = 'public'  # Move默认为公开（与其他语言不同）
        modifiers = []
        parameters = []
        return_type = ''
        is_test_function = False
        
        # 检查是否是测试函数（测试函数默认为private）
        func_content_str = func_content
        if '#[test' in func_content_str or 'test_only' in func_content_str:
            visibility = 'private'
            is_test_function = True
        
        # 检查父节点中的可见性修饰符（Move特有的结构）
        if node.parent and node.parent.type == 'declaration':
            for sibling in node.parent.children:
                if sibling.type == 'module_member_modifier':
                    modifier_text = _get_node_text(sibling, source_code).strip()
                    if modifier_text.startswith('public'):
                        visibility = 'public'
                        if '(' in modifier_text:  # public(script), public(friend), public(package)
                            modifiers.append(modifier_text)
                elif sibling.type == 'attributes' or '#[test' in _get_node_text(sibling, source_code):
                    # 检查属性节点中的测试标记
                    attr_text = _get_node_text(sibling, source_code)
                    if '#[test' in attr_text or 'test_only' in attr_text:
                        visibility = 'private'
                        is_test_function = True
        
        for child in node.children:
            if child.type == 'visibility':
                # Move可见性：public, public(script), public(friend)
                vis_text = _get_node_text(child, source_code).strip()
                if vis_text.startswith('public'):
                    visibility = 'public'
                    if '(' in vis_text:  # public(script), public(friend)
                        modifiers.append(vis_text)
            elif child.type == 'public':
                # Move AST中的public节点
                visibility = 'public'
                # 检查是否有修饰符如public(friend)
                next_sibling = child.next_sibling
                if next_sibling and next_sibling.type == '(':
                    # 收集public(...)形式的修饰符
                    pub_modifier = 'public'
                    current = next_sibling
                    while current and current.type != ')':
                        pub_modifier += _get_node_text(current, source_code)
                        current = current.next_sibling
                    if current and current.type == ')':
                        pub_modifier += ')'
                        modifiers.append(pub_modifier)
            elif child.type == 'ability':
                # Move特有的 ability
                ability_text = _get_node_text(child, source_code).strip()
                modifiers.append(ability_text)
            elif child.type == 'parameters':
                # 解析参数列表
                param_text = _get_node_text(child, source_code).strip().strip('(').strip(')')
                if param_text:
                    # 简单分割参数
                    params = [p.strip() for p in param_text.split(',') if p.strip()]
                    parameters.extend(params)
            elif child.type in ['type', 'primitive_type', 'struct_type']:
                # 可能是返回类型
                return_type = _get_node_text(child, source_code).strip()
        
        # 检查是否有返回类型冒号
        if ':' in func_content and '{' in func_content:
            # 尝试提取 : 和 { 之间的返回类型
            try:
                colon_part = func_content.split(':')[1].split('{')[0].strip()
                if colon_part and not return_type:
                    return_type = colon_part
            except:
                pass
        
        # 检查native修饰符
        if 'native' in func_content:
            modifiers.append('native')
        
        # 从文件路径提取文件名（不包含扩展名）
        import os
        file_name = os.path.splitext(os.path.basename(file_path))[0] if file_path else 'unknown'
        
        # 提取函数调用
        function_calls = _extract_function_calls(node, source_code)
        
        return {
            'name': f"{file_name}.{func_name}",  # 修改为 文件名.函数名 格式
            'contract_name': file_name,  # 使用文件名作为模块名
            'content': func_content,
            'signature': func_content.split('{')[0].strip() if '{' in func_content else func_content,
            'visibility': visibility,
            'modifiers': modifiers,
            'parameters': parameters,
            'return_type': return_type,
            'calls': function_calls,
            'line_number': node.start_point[0] + 1,
            'start_line': node.start_point[0] + 1,
            'end_line': node.end_point[0] + 1,
            'file_path': file_path,
            'relative_file_path': os.path.relpath(file_path) if file_path else '',
            'absolute_file_path': os.path.abspath(file_path) if file_path else '',
            'type': 'FunctionDefinition'
        }
    except Exception as e:
        print(f"Failed to parse Move function: {e}")
        return None


def _parse_go_function(node: Node, source_code: bytes, file_path: str) -> Optional[Dict]:
    """Parse Go functions"""
    try:
        name_node = node.child_by_field_name('name')
        if not name_node:
            return None
        
        func_name = _get_node_text(name_node, source_code)
        func_content = _get_node_text(node, source_code)
        
        # 提取可见性、修饰符、参数和返回类型
        visibility = 'private'  # Go默认为私有
        modifiers = []
        parameters = []
        return_type = ''
        
        # Go语言的可见性是基于首字母大小写
        if func_name and func_name[0].isupper():
            visibility = 'public'
        
        # 遍历子节点提取参数和返回类型
        for child in node.children:
            if child.type == 'parameter_list':
                # 解析参数列表
                param_text = _get_node_text(child, source_code).strip().strip('(').strip(')')
                if param_text:
                    # 简单分割参数
                    params = [p.strip() for p in param_text.split(',') if p.strip()]
                    parameters.extend(params)
            elif child.type in ['type_identifier', 'pointer_type', 'slice_type', 'array_type']:
                # 可能是返回类型
                return_type = _get_node_text(child, source_code).strip()
        
        # 检查是否为方法（receiver）
        receiver_node = node.child_by_field_name('receiver')
        if receiver_node:
            receiver_text = _get_node_text(receiver_node, source_code).strip()
            modifiers.append(f"method:{receiver_text}")
        
        # 提取函数调用
        function_calls = _extract_function_calls(node, source_code)
        
        return {
            'name': f"_go.{func_name}",
            'contract_name': 'GoPackage',
            'content': func_content,
            'signature': func_content.split('{')[0].strip() if '{' in func_content else func_content,
            'visibility': visibility,
            'modifiers': modifiers,
            'parameters': parameters,
            'return_type': return_type,
            'calls': function_calls,
            'line_number': node.start_point[0] + 1,
            'start_line': node.start_point[0] + 1,
            'end_line': node.end_point[0] + 1,
            'file_path': file_path,
            'relative_file_path': os.path.relpath(file_path) if file_path else '',
            'absolute_file_path': os.path.abspath(file_path) if file_path else '',
            'type': 'FunctionDefinition'
        }
    except Exception as e:
        print(f"Failed to parse Go function: {e}")
        return None


def parse_project(project_path, project_filter=None):
    """
    Parse project using tree-sitter
    Maintains the same interface as the original parse_project function, with document chunking functionality
    """
    if project_filter is None:
        project_filter = TreeSitterProjectFilter([], [])

    ignore_folders = set()
    if os.environ.get('IGNORE_FOLDERS'):
        ignore_folders = set(os.environ.get('IGNORE_FOLDERS').split(','))
    ignore_folders.add('.git')

    all_results = []
    all_file_paths = []  # Collect all file paths for chunking

    # Traverse project directory
    for dirpath, dirs, files in os.walk(project_path):
        dirs[:] = [d for d in dirs if d not in ignore_folders]
        for file in files:
            file_path = os.path.join(dirpath, file)
            
            # Collect all file paths (regardless of extension) for chunking
            all_file_paths.append(file_path)
            
            # Apply file filtering (only for function parsing)
            to_scan = not project_filter.filter_file(dirpath, file)
            print("parsing file: ", file_path, " " if to_scan else "[skipped]")

            if to_scan:
                # Detect language type
                language = _detect_language_from_path(Path(file))
                if language:
                    try:
                        # Analyze file using tree-sitter
                        with open(file_path, 'rb') as f:
                            source_code = f.read()
                        
                        parser = Parser()
                        parser.language = LANGUAGES[language]  # Corrected API call
                        
                        tree = parser.parse(source_code)
                        functions = _extract_functions_from_node(tree.root_node, source_code, language, file_path)
                        
                        all_results.extend(functions)
                        
                        if functions:
                            print(f"  -> Parsed {len(functions)} functions")
                                
                    except Exception as e:
                        print(f"⚠️  Failed to parse file {file_path}: {e}")
                        continue

    # Filter functions
    functions = [result for result in all_results if result['type'] == 'FunctionDefinition']
    
    # Apply function filtering
    functions_to_check = []
    for function in functions:
        if not project_filter.filter_contract(function):
            functions_to_check.append(function)

    print(f"📊 Parsing completed: Total functions {len(functions)}, Functions to check {len(functions_to_check)}")
    
    # Chunk all project files (regardless of extension)
    print("🧩 Starting project file chunking...")
    
    # Get chunking config - project parsing defaults to code project config
    config = ChunkConfigManager.get_config('code_project')
    print(f"📋 Using config: code_project")
    
    # Process file chunking
    chunks = chunk_project_files(all_file_paths, config=config)
    
    print(f"✅ Chunking completed: Generated {len(chunks)} document chunks")
    
    # Output chunking statistics
    if chunks:
        chunk_stats = {}
        for chunk in chunks:
            ext = chunk.metadata.get('file_extension', 'unknown') if hasattr(chunk, 'metadata') else 'unknown'
            chunk_stats[ext] = chunk_stats.get(ext, 0) + 1
        
        print("📊 Chunking statistics:")
        for ext, count in sorted(chunk_stats.items()):
            ext_display = ext if ext else '[no extension]'
            print(f"  - {ext_display}: {count} chunks")
    
    return functions, functions_to_check, chunks


if __name__ == "__main__":
    # Simple test
    print("🧪 Testing Tree-sitter project parser...")
    
    import tempfile
    with tempfile.TemporaryDirectory() as temp_dir:
        # Create test file
        test_file = os.path.join(temp_dir, 'test.sol')
        with open(test_file, 'w') as f:
            f.write("""
pragma solidity ^0.8.0;

contract TestContract {
    uint256 public balance;
    
    function deposit() public payable {
        balance += msg.value;
    }
    
    function withdraw(uint256 amount) public {
        require(balance >= amount, "Insufficient balance");
        balance -= amount;
        payable(msg.sender).transfer(amount);
    }
}
""")
        
        # Test parsing
        functions, functions_to_check = parse_project(temp_dir)
        print(f"✅ Found {len(functions)} functions, {len(functions_to_check)} need checking")
        
        if functions_to_check:
            for func in functions_to_check:
                print(f"  - {func['name']} ({func['visibility']})")
        
    print("✅ Test completed")