import lancedb
import os
import numpy as np
import pyarrow as pa
from typing import List, Dict, Any
from datetime import datetime
from tqdm import tqdm
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

from openai_api.openai import common_get_embedding, ask_openai_for_json


class RAGProcessor:
    """RAG processor responsible for creating and managing LanceDB-based retrieval augmented generation system"""
    
    def __init__(self, project_audit, db_path: str = "./lancedb", project_id: str = None):
        """
        Initialize RAG processor
        
        Args:
            project_audit: Project audit object containing functions, functions_to_check, chunks
            db_path: Database path
            project_id: Project ID, used for generating table names
        """
        os.makedirs(db_path, exist_ok=True)
        
        self.db = lancedb.connect(db_path)
        self.project_id = project_id
        self.project_audit = project_audit
        
        # 定义三个表名
        self.table_name_function = f"lancedb_function_{project_id}" if project_id else "lancedb_function"
        self.table_name_file = f"lancedb_file_{project_id}" if project_id else "lancedb_file"
        self.table_name_chunk = f"lancedb_chunk_{project_id}" if project_id else "lancedb_chunk"
        
        # For backward compatibility, provide a default table_name attribute pointing to function table
        self.table_name = self.table_name_function
        
        # Create schemas
        self._create_schemas()
        
        # Check if tables exist
        function_table_exists = self._table_exists(self.table_name_function)
        file_table_exists = self._table_exists(self.table_name_file)
        chunk_table_exists = self._table_exists(self.table_name_chunk)
        tables_exist = function_table_exists and file_table_exists and chunk_table_exists
        
        # Only check data count when tables exist
        functions_count_match = False
        files_count_match = False
        chunks_count_match = False
        
        if function_table_exists:
            functions_count_match = self._check_data_count(self.table_name_function, len(project_audit.functions_to_check))
        else:
            print(f"Table {self.table_name_function} does not exist, needs creation")
            
        if file_table_exists:
            unique_files = list(set(func['relative_file_path'] for func in project_audit.functions_to_check))
            files_count_match = self._check_data_count(self.table_name_file, len(unique_files))
        else:
            print(f"Table {self.table_name_file} does not exist, needs creation")
            
        if chunk_table_exists:
            chunks_count_match = self._check_data_count(self.table_name_chunk, len(project_audit.chunks))
        else:
            print(f"Table {self.table_name_chunk} does not exist, needs creation")
        
        if tables_exist and functions_count_match and files_count_match and chunks_count_match:
            print(f"All tables exist with correct data counts, skipping processing")
            return

        self._create_all_databases()
    
    def _get_embedding_dimension(self):
        """Determine vector dimension based on whether local embedding model is used
        
        Returns:
            int: Vector dimension
        """
        if os.getenv('USE_LOCAL_EMBEDDINGS', 'false').lower() == 'true':
            # BAAI/bge-small-en-v1.5 produces 384-dimensional embeddings
            return 384
        else:
            # OpenAI text-embedding-3-large produces 3072-dimensional embeddings
            return 3072
    
    def _create_schemas(self):
        """Create schemas for three tables"""
        
        # Get correct embedding dimension
        embedding_dim = self._get_embedding_dimension()
        print(f"📐 Using embedding dimension: {embedding_dim}")
        
        # Function-level table schema (contains 3 types of embeddings)
        self.schema_function = pa.schema([
            # 基本标识字段
            pa.field("id", pa.string()),
            pa.field("name", pa.string()),
            
            # 3种embedding字段
            pa.field("content_embedding", pa.list_(pa.float32(), embedding_dim)),        # 原始代码embedding
            pa.field("name_embedding", pa.list_(pa.float32(), embedding_dim)),           # 函数名embedding  
            pa.field("natural_embedding", pa.list_(pa.float32(), embedding_dim)),        # 自然语言embedding
            
            # 函数完整metadata（基于functions_to_check的字段）
            pa.field("content", pa.string()),
            pa.field("natural_description", pa.string()),
            pa.field("start_line", pa.int32()),
            pa.field("end_line", pa.int32()),
            pa.field("relative_file_path", pa.string()),
            pa.field("absolute_file_path", pa.string()),
            pa.field("contract_name", pa.string()),
            pa.field("contract_code", pa.string()),
            pa.field("modifiers", pa.list_(pa.string())),
            pa.field("visibility", pa.string()),
            pa.field("state_mutability", pa.string()),
            pa.field("function_name_only", pa.string()),  # 纯函数名（不含合约前缀）
            pa.field("full_name", pa.string())            # 合约名.函数名
        ])
        
        # 文件级别表schema（包含2种embedding）
        self.schema_file = pa.schema([
            # 基本标识字段
            pa.field("id", pa.string()),
            pa.field("file_path", pa.string()),
            
            # 2种embedding字段
            pa.field("content_embedding", pa.list_(pa.float32(), embedding_dim)),        # 文件内容embedding
            pa.field("natural_embedding", pa.list_(pa.float32(), embedding_dim)),        # 文件自然语言embedding
            
            # 文件完整metadata
            pa.field("file_content", pa.string()),
            pa.field("natural_description", pa.string()),
            pa.field("relative_file_path", pa.string()),
            pa.field("absolute_file_path", pa.string()),
            pa.field("file_length", pa.int32()),
            pa.field("functions_count", pa.int32()),
            pa.field("functions_list", pa.list_(pa.string())),
            pa.field("file_extension", pa.string())
        ])
        
        # 文档块级别表schema（包含2种embedding）
        self.schema_chunk = pa.schema([
            # 基本标识字段
            pa.field("id", pa.string()),
            pa.field("chunk_id", pa.string()),
            
            # 2种embedding字段
            pa.field("content_embedding", pa.list_(pa.float32(), embedding_dim)),        # 文档块内容embedding
            pa.field("natural_embedding", pa.list_(pa.float32(), embedding_dim)),        # 文档块自然语言embedding
            
            # 文档块完整metadata
            pa.field("chunk_text", pa.string()),
            pa.field("natural_description", pa.string()),
            pa.field("original_file", pa.string()),
            pa.field("chunk_order", pa.int32()),
            pa.field("parent_doc_id", pa.string()),
            pa.field("chunk_size", pa.int32()),
            pa.field("file_name", pa.string()),
            pa.field("file_path", pa.string()),
            pa.field("file_extension", pa.string()),
            pa.field("metadata", pa.string())  # JSON string of metadata
        ])
        
    def _table_exists(self, table_name: str) -> bool:
        """Check if specified table exists"""
        try:
            self.db.open_table(table_name)
            return True
        except Exception:
            return False

    def _check_data_count(self, table_name: str, expected_count: int) -> bool:
        """Check if data count in table matches"""
        try:
            table = self.db.open_table(table_name)
            actual_count = table.count_rows()
            print(f"Table {table_name} has {actual_count} rows, expected {expected_count} rows")
            if actual_count == expected_count:
                print(f"✅ Table {table_name} data count matches")
                return True
            else:
                print(f"⚠️ Table {table_name} data count mismatch, needs rebuilding")
                return False
        except Exception as e:
            # This shouldn't be reached as caller already checked table existence
            print(f"⚠️ Error checking data count for table {table_name}: {str(e)}")
            return False

    def _translate_to_natural_language(self, content: str, function_name: str) -> str:
        """Translate function content to natural language description"""
        prompt = f"""
Please explain the functionality of this function in natural language. 
Provide a clear, concise description of what this function does, its purpose, and its key operations.

Function name: {function_name}

Function code:
```
{content}
```

Please respond with a comprehensive explanation in English:
"""
        
        try:
            response = ask_openai_for_json(prompt)
            # 如果返回的是JSON格式，提取实际的描述内容
            if isinstance(response, dict):
                return response.get('description', response.get('explanation', str(response)))
            return str(response)
        except Exception as e:
            print(f"Error translating function {function_name} to natural language: {str(e)}")
            return f"Function {function_name} - unable to generate description"

    def _generate_file_description(self, file_path: str, file_content: str, functions_list: List[str]) -> str:
        """Generate natural language description for file"""
        prompt = f"""
Please analyze this code file and provide a comprehensive description of its purpose and functionality.
Describe what this file does, its main components, and its role in the overall system.

File path: {file_path}
Functions in this file: {', '.join(functions_list[:10])}{'...' if len(functions_list) > 10 else ''}

File content (first 2000 characters):
```
{file_content[:2000]}
```

Please provide a detailed explanation in English covering:
1. The main purpose of this file
2. Key functionalities it provides
3. Important classes/contracts/modules it contains
4. Its role in the broader system architecture

Response format: A clear, structured description in English.
"""
        
        try:
            response = ask_openai_for_json(prompt)
            if isinstance(response, dict):
                return response.get('description', response.get('explanation', str(response)))
            return str(response)
        except Exception as e:
            print(f"Error generating description for file {file_path}: {str(e)}")
            return f"File {file_path} - unable to generate description"

    def _generate_chunk_description(self, chunk_text: str, file_path: str, chunk_order: int) -> str:
        """Generate natural language description for document chunk"""
        prompt = f"""
Please analyze this document chunk and provide a concise description of its content and purpose.
Describe what this chunk contains, its main topics, and its significance.

Source file: {file_path}
Chunk order: {chunk_order}

Chunk content:
```
{chunk_text[:1500]}
```

Please provide a brief but comprehensive explanation in English covering:
1. The main content of this chunk
2. Key concepts or functionalities it discusses
3. Its relationship to the overall document/file

Response format: A clear, concise description in English (2-3 sentences).
"""
        
        try:
            response = ask_openai_for_json(prompt)
            if isinstance(response, dict):
                return response.get('description', response.get('explanation', str(response)))
            return str(response)
        except Exception as e:
            print(f"Error generating description for chunk from {file_path}: {str(e)}")
            return f"Document chunk from {file_path} - unable to generate description"

    def process_function(self, func: Dict[str, Any]) -> Dict[str, Any]:
        """Process single function, generate 3 types of embeddings"""
        
        # Extract function name information
        func_name = func['name']
        if '.' in func_name:
            contract_name, function_name_only = func_name.split('.', 1)
        else:
            contract_name = func.get('contract_name', 'Unknown')
            function_name_only = func_name
        
        full_name = f"{contract_name}.{function_name_only}"
        
        # Generate natural language description
        natural_description = self._translate_to_natural_language(func['content'], func['name'])
        
        # Generate 3 types of embeddings
        content_embedding = common_get_embedding(func['content'])
        name_embedding = common_get_embedding(full_name)
        natural_embedding = common_get_embedding(natural_description)
        
        return {
            # Basic identification
            "id": f"{func['name']}_{func['start_line']}",
            "name": func['name'],
            
            # 3 types of embeddings
            "content_embedding": content_embedding,
            "name_embedding": name_embedding, 
            "natural_embedding": natural_embedding,
            
            # Complete function metadata
            "content": func['content'],
            "natural_description": natural_description,
            "start_line": func['start_line'],
            "end_line": func['end_line'],
            "relative_file_path": func['relative_file_path'],
            "absolute_file_path": func.get('absolute_file_path', ''),
            "contract_name": contract_name,
            "contract_code": func.get('contract_code', ''),
            "modifiers": func.get('modifiers', []),
            "visibility": func.get('visibility', ''),
            "state_mutability": func.get('stateMutability', ''),
            "function_name_only": function_name_only,
            "full_name": full_name
        }

    def process_file(self, file_path: str, file_content: str, functions_list: List[str], 
                    absolute_file_path: str = "") -> Dict[str, Any]:
        """Process single file, generate 2 types of embeddings"""
        
        # Generate natural language description for file
        natural_description = self._generate_file_description(file_path, file_content, functions_list)
        
        # Generate 2 types of embeddings
        content_embedding = common_get_embedding(file_content[:4000])  # Limit file content length
        natural_embedding = common_get_embedding(natural_description)
        
        # Get file extension
        file_extension = os.path.splitext(file_path)[1] if '.' in file_path else ''
        
        return {
            # Basic identification
            "id": f"file_{file_path.replace('/', '_').replace('.', '_')}",
            "file_path": file_path,
            
            # 2 types of embeddings
            "content_embedding": content_embedding,
            "natural_embedding": natural_embedding,
            
            # Complete file metadata
            "file_content": file_content,
            "natural_description": natural_description,
            "relative_file_path": file_path,
            "absolute_file_path": absolute_file_path,
            "file_length": len(file_content),
            "functions_count": len(functions_list),
            "functions_list": functions_list,
            "file_extension": file_extension
        }

    def process_chunk(self, chunk) -> Dict[str, Any]:
        """Process single document chunk, generate 2 types of embeddings"""
        
        # Generate natural language description for document chunk
        natural_description = self._generate_chunk_description(
            chunk.chunk_text, 
            chunk.original_file, 
            chunk.chunk_order
        )
        
        # Generate 2 types of embeddings
        content_embedding = common_get_embedding(chunk.chunk_text)
        natural_embedding = common_get_embedding(natural_description)
        
        # Get file extension
        file_extension = os.path.splitext(chunk.original_file)[1] if '.' in chunk.original_file else ''
        
        # Convert metadata to JSON string
        import json
        metadata_str = json.dumps(chunk.metadata if hasattr(chunk, 'metadata') and chunk.metadata else {})
        
        return {
            # Basic identification
            "id": f"chunk_{chunk.chunk_id}",
            "chunk_id": chunk.chunk_id,
            
            # 2 types of embeddings
            "content_embedding": content_embedding,
            "natural_embedding": natural_embedding,
            
            # Complete document chunk metadata
            "chunk_text": chunk.chunk_text,
            "natural_description": natural_description,
            "original_file": chunk.original_file,
            "chunk_order": chunk.chunk_order,
            "parent_doc_id": chunk.parent_doc_id,
            "chunk_size": chunk.chunk_size,
            "file_name": os.path.basename(chunk.original_file),
            "file_path": chunk.original_file,
            "file_extension": file_extension,
            "metadata": metadata_str
        }

    def _create_all_databases(self) -> None:
        """Create all database tables"""
        print(f"Creating database tables for {len(self.project_audit.functions_to_check)} functions and {len(self.project_audit.chunks)} chunks...")
        
        # 1. Create function-level table
        self._create_function_database(self.project_audit.functions_to_check)
        
        # 2. Create file-level table
        self._create_file_database(self.project_audit.functions_to_check)
        
        # 3. Create document chunk-level table
        self._create_chunk_database(self.project_audit.chunks)
        
        print("All database tables creation completed!")

    def _create_function_database(self, functions_to_check: List[Dict[str, Any]]) -> None:
        """Create function-level database table"""
        print("Creating function-level embedding table...")
        
        table = self.db.create_table(self.table_name_function, schema=self.schema_function, mode="overwrite")
        table_lock = threading.Lock()
        max_workers = min(10, len(functions_to_check))  # Reduce concurrency due to multiple embeddings and LLM calls
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_func = {executor.submit(self.process_function, func): func for func in functions_to_check}
            
            with tqdm(total=len(functions_to_check), desc="Processing function embeddings", unit="function") as pbar:
                for future in as_completed(future_to_func):
                    func = future_to_func[future]
                    try:
                        processed_func = future.result()
                        with table_lock:
                            table.add([processed_func])
                        pbar.update(1)
                    except Exception as e:
                        print(f"Error processing function {func.get('name', 'unknown')}: {str(e)}")
                        pbar.update(1)
                        continue

    def _create_file_database(self, functions_to_check: List[Dict[str, Any]]) -> None:
        """Create file-level database table"""
        print("Creating file-level embedding table...")
        
        # Group functions by file
        files_dict = {}
        for func in functions_to_check:
            file_path = func['relative_file_path']
            if file_path not in files_dict:
                files_dict[file_path] = {
                    'functions': [],
                    'content': func.get('contract_code', ''),  # Use contract_code as file content
                    'absolute_path': func.get('absolute_file_path', '')
                }
            files_dict[file_path]['functions'].append(func['name'])
        
        table = self.db.create_table(self.table_name_file, schema=self.schema_file, mode="overwrite")
        table_lock = threading.Lock()
        max_workers = min(10, len(files_dict))  # Lower concurrency as file processing is more time-consuming
        
        file_items = [(file_path, data['content'], data['functions'], data['absolute_path']) 
                     for file_path, data in files_dict.items()]
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_file = {executor.submit(self.process_file, file_path, content, functions, abs_path): file_path 
                             for file_path, content, functions, abs_path in file_items}
            
            with tqdm(total=len(file_items), desc="Processing file-level embeddings", unit="file") as pbar:
                for future in as_completed(future_to_file):
                    file_path = future_to_file[future]
                    try:
                        processed_file = future.result()
                        with table_lock:
                            table.add([processed_file])
                        pbar.update(1)
                    except Exception as e:
                        print(f"Error processing file {file_path}: {str(e)}")
                        pbar.update(1)
                        continue

    def _create_chunk_database(self, chunks: List) -> None:
        """Create document chunk-level database table"""
        print("Creating chunk-level embedding table...")
        
        table = self.db.create_table(self.table_name_chunk, schema=self.schema_chunk, mode="overwrite")
        table_lock = threading.Lock()
        max_workers = min(10, len(chunks))  # Control concurrency
        
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_chunk = {executor.submit(self.process_chunk, chunk): chunk for chunk in chunks}
            
            with tqdm(total=len(chunks), desc="Processing chunk embeddings", unit="chunk") as pbar:
                for future in as_completed(future_to_chunk):
                    chunk = future_to_chunk[future]
                    try:
                        processed_chunk = future.result()
                        with table_lock:
                            table.add([processed_chunk])
                        pbar.update(1)
                    except Exception as e:
                        print(f"Error processing chunk {getattr(chunk, 'chunk_id', 'unknown')}: {str(e)}")
                        pbar.update(1)
                        continue

    # ========== Search Interface ==========
    
    def search_functions_by_content(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar functions based on function content"""
        query_embedding = common_get_embedding(query)
        table = self.db.open_table(self.table_name_function)
        return table.search(query_embedding, vector_column_name="content_embedding").limit(k).to_list()

    def search_functions_by_name(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar functions based on function name"""
        query_embedding = common_get_embedding(query)
        table = self.db.open_table(self.table_name_function)
        return table.search(query_embedding, vector_column_name="name_embedding").limit(k).to_list()

    def search_functions_by_natural_language(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar functions based on natural language description"""
        query_embedding = common_get_embedding(query)
        table = self.db.open_table(self.table_name_function)
        return table.search(query_embedding, vector_column_name="natural_embedding").limit(k).to_list()

    def search_files_by_content(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar files based on file content"""
        query_embedding = common_get_embedding(query)
        table = self.db.open_table(self.table_name_file)
        return table.search(query_embedding, vector_column_name="content_embedding").limit(k).to_list()

    def search_files_by_natural_language(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar files based on file natural language description"""
        query_embedding = common_get_embedding(query)
        table = self.db.open_table(self.table_name_file)
        return table.search(query_embedding, vector_column_name="natural_embedding").limit(k).to_list()

    def search_similar_files(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar files (defaults to using natural language embedding)"""
        return self.search_files_by_natural_language(query, k)

    def search_chunks_by_content(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar document chunks based on content"""
        query_embedding = common_get_embedding(query)
        table = self.db.open_table(self.table_name_chunk)
        return table.search(query_embedding, vector_column_name="content_embedding").limit(k).to_list()

    def search_chunks_by_natural_language(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar document chunks based on natural language description"""
        query_embedding = common_get_embedding(query)
        table = self.db.open_table(self.table_name_chunk)
        return table.search(query_embedding, vector_column_name="natural_embedding").limit(k).to_list()

    def search_similar_chunks(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar document chunks (defaults to using content embedding)"""
        return self.search_chunks_by_content(query, k)

    # ========== Compatibility Methods (maintain original interface) ==========
    
    def search_similar_functions(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Search for similar functions (defaults to using content embedding)"""
        return self.search_functions_by_content(query, k)

    def search_similar_functions_by_content(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Compatibility method: search based on content"""
        return self.search_functions_by_content(query, k)

    def search_similar_functions_by_name(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Compatibility method: search based on name"""
        return self.search_functions_by_name(query, k)

    def search_similar_functions_by_natural_language(self, query: str, k: int = 5) -> List[Dict[str, Any]]:
        """Compatibility method: search based on natural language"""
        return self.search_functions_by_natural_language(query, k)

    # ========== Data Retrieval Methods ==========
    
    def get_function_context(self, function_name: str) -> Dict[str, Any]:
        """Get context information for specific function"""
        table = self.db.open_table(self.table_name_function)
        try:
            # 尝试使用新的API
            results = table.filter(f"name = '{function_name}'").to_list()
        except AttributeError:
            # 如果filter方法不存在，回退到扫描整个表
            try:
                all_data = table.to_list()
            except AttributeError:
                try:
                    all_data = table.to_arrow().to_pylist()
                except AttributeError:
                    all_data = []
            results = [item for item in all_data if item.get('name') == function_name]
        return results[0] if results else None
    
    def get_functions_by_file(self, file_path: str) -> List[Dict[str, Any]]:
        """根据文件路径获取函数列表"""
        table = self.db.open_table(self.table_name_function)
        try:
            # 尝试使用新的API
            results = table.filter(f"relative_file_path = '{file_path}'").to_list()
        except AttributeError:
            # 如果filter方法不存在，回退到扫描整个表
            try:
                all_data = table.to_list()
            except AttributeError:
                try:
                    all_data = table.to_arrow().to_pylist()
                except AttributeError:
                    all_data = []
            results = [item for item in all_data if item.get('relative_file_path') == file_path]
        return results
    
    def get_functions_by_visibility(self, visibility: str) -> List[Dict[str, Any]]:
        """根据可见性获取函数列表"""
        table = self.db.open_table(self.table_name_function)
        try:
            # 尝试使用新的API
            results = table.filter(f"visibility = '{visibility}'").to_list()
        except AttributeError:
            # 如果filter方法不存在，回退到扫描整个表
            try:
                all_data = table.to_list()
            except AttributeError:
                try:
                    all_data = table.to_arrow().to_pylist()
                except AttributeError:
                    all_data = []
            results = [item for item in all_data if item.get('visibility') == visibility]
        return results
    
    def get_all_functions(self) -> List[Dict[str, Any]]:
        """获取所有函数"""
        table = self.db.open_table(self.table_name_function)
        try:
            return table.to_list()
        except AttributeError:
            # 如果to_list方法不存在，尝试其他方法
            try:
                return table.to_arrow().to_pylist()
            except AttributeError:
                # 如果都不存在，返回空列表
                print("Warning: Unable to retrieve data from function table")
                return []
    
    def get_all_files(self) -> List[Dict[str, Any]]:
        """获取所有文件"""
        table = self.db.open_table(self.table_name_file)
        try:
            return table.to_list()
        except AttributeError:
            # 如果to_list方法不存在，尝试其他方法
            try:
                return table.to_arrow().to_pylist()
            except AttributeError:
                # 如果都不存在，返回空列表
                print("Warning: Unable to retrieve data from file table")
                return []
    
    def get_file_by_path(self, file_path: str) -> Dict[str, Any]:
        """根据文件路径获取文件信息"""
        table = self.db.open_table(self.table_name_file)
        try:
            # 尝试使用新的API
            results = table.filter(f"relative_file_path = '{file_path}'").to_list()
        except AttributeError:
            # 如果filter方法不存在，回退到扫描整个表
            try:
                all_data = table.to_list()
            except AttributeError:
                try:
                    all_data = table.to_arrow().to_pylist()
                except AttributeError:
                    all_data = []
            results = [item for item in all_data if item.get('relative_file_path') == file_path]
        return results[0] if results else None
    
    def get_chunks_by_file(self, file_path: str) -> List[Dict[str, Any]]:
        """根据文件路径获取文档块列表"""
        table = self.db.open_table(self.table_name_chunk)
        try:
            # 尝试使用新的API
            results = table.filter(f"original_file = '{file_path}'").to_list()
        except AttributeError:
            # 如果filter方法不存在，回退到扫描整个表
            try:
                all_data = table.to_list()
            except AttributeError:
                try:
                    all_data = table.to_arrow().to_pylist()
                except AttributeError:
                    all_data = []
            results = [item for item in all_data if item.get('original_file') == file_path]
        return results
    
    def get_chunk_by_id(self, chunk_id: str) -> Dict[str, Any]:
        """根据chunk_id获取文档块信息"""
        table = self.db.open_table(self.table_name_chunk)
        try:
            # 尝试使用新的API
            results = table.filter(f"chunk_id = '{chunk_id}'").to_list()
        except AttributeError:
            # 如果filter方法不存在，回退到扫描整个表
            try:
                all_data = table.to_list()
            except AttributeError:
                try:
                    all_data = table.to_arrow().to_pylist()
                except AttributeError:
                    all_data = []
            results = [item for item in all_data if item.get('chunk_id') == chunk_id]
        return results[0] if results else None
    
    def get_all_chunks(self) -> List[Dict[str, Any]]:
        """获取所有文档块"""
        table = self.db.open_table(self.table_name_chunk)
        try:
            return table.to_list()
        except AttributeError:
            # 如果to_list方法不存在，尝试其他方法
            try:
                return table.to_arrow().to_pylist()
            except AttributeError:
                # 如果都不存在，返回空列表
                print("Warning: Unable to retrieve data from chunk table")
                return []
    
    # ========== 数据库管理方法 ==========
    
    def delete_all_tables(self) -> bool:
        """删除所有数据表"""
        try:
            self.db.drop_table(self.table_name_function)
            self.db.drop_table(self.table_name_file)
            self.db.drop_table(self.table_name_chunk)
            return True
        except Exception as e:
            print(f"Error deleting tables: {str(e)}")
            return False
    
    def get_all_tables_info(self) -> Dict[str, Any]:
        """获取所有表的信息"""
        try:
            function_table = self.db.open_table(self.table_name_function)
            file_table = self.db.open_table(self.table_name_file)
            chunk_table = self.db.open_table(self.table_name_chunk)
            
            return {
                "function_table": {
                    "table_name": self.table_name_function,
                    "row_count": function_table.count_rows(),
                    "schema": self.schema_function,
                    "embedding_types": ["content_embedding", "name_embedding", "natural_embedding"]
                },
                "file_table": {
                    "table_name": self.table_name_file,
                    "row_count": file_table.count_rows(),
                    "schema": self.schema_file,
                    "embedding_types": ["content_embedding", "natural_embedding"]
                },
                "chunk_table": {
                    "table_name": self.table_name_chunk,
                    "row_count": chunk_table.count_rows(),
                    "schema": self.schema_chunk,
                    "embedding_types": ["content_embedding", "natural_embedding"]
                }
            }
        except Exception as e:
            print(f"Error getting tables info: {str(e)}")
            return None 