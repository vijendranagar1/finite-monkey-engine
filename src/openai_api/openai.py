import json
import os
import re
import numpy as np
import requests
from openai import OpenAI

# 全局模型配置缓存
_model_config = None

def _build_api_url(api_base: str, endpoint: str) -> str:
    """
    Build complete API URL with smart protocol detection.
    Args:
        api_base: Base URL from environment (can be with or without protocol)
        endpoint: API endpoint (e.g., 'chat/completions', 'embeddings')
    Returns:
        Complete URL with protocol
    """
    # Smart protocol detection: use http:// for localhost/local IPs, https:// for everything else
    if api_base.startswith('http://') or api_base.startswith('https://'):
        # Already has protocol
        base_url = api_base
    elif api_base.startswith('localhost') or api_base.startswith('127.0.0.1') or api_base.startswith('192.168.') or api_base.startswith('10.') or api_base.startswith('172.'):
        # Local server - use HTTP
        base_url = f'http://{api_base}'
    else:
        # Remote server - use HTTPS
        base_url = f'https://{api_base}'
    
    # Add /v1 if not already present
    if not base_url.endswith('/v1'):
        base_url = f'{base_url}/v1'
    
    # Add endpoint
    return f'{base_url}/{endpoint}'

def get_model(model_key: str) -> str:
    """直接从JSON读取模型名称"""
    global _model_config
    if _model_config is None:
        config_path = os.path.join(os.path.dirname(__file__), 'model_config.json')
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                _model_config = json.load(f)
        except:
            _model_config = {}
    
    return _model_config.get(model_key, 'gpt-4o-mini')

class JSONExtractError(Exception):
    def __init__(self, ErrorInfo):
        super().__init__(self)
        self.errorinfo=ErrorInfo
    def __str__(self):
        return self.errorinfo

def ask_openai_common(prompt):
        api_base = os.environ.get('OPENAI_API_BASE', 'api.openai.com')
        api_key = os.environ.get('OPENAI_API_KEY')
        api_url = _build_api_url(api_base, 'chat/completions')
        
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}"
        }
        data = {
            "model": get_model('openai_general'),
            "messages": [
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        }
        response = requests.post(api_url, headers=headers, json=data)
        try:
            response_josn = response.json()
        except Exception as e:
            return ''
        if 'choices' not in response_josn:
            return ''
        return response_josn['choices'][0]['message']['content']
def ask_openai_for_json(prompt):
    api_base = os.environ.get('OPENAI_API_BASE', 'api.openai.com')  # Replace with your actual OpenAI API base URL
    api_key = os.environ.get('OPENAI_API_KEY')  # Replace with your actual OpenAI API key
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}"
    }
    data = {
        "model": get_model('structured_json_extraction'),
        "response_format": { "type": "json_object" },
        "messages": [
            {
                "role": "system",
                "content": "You are a helpful assistant designed to output JSON."
            },
            {
                "role": "user",
                "content": prompt
            }
        ]
    }
    # response = requests.post(f'https://{api_base}/v1/chat/completions', headers=headers, json=data)
    # # if response.status_code != 200:
    # #     print(response.text)
    
    # response_josn = response.json()
    # if 'choices' not in response_josn:
    #     return ''
    # # print(response_josn['choices'][0]['message']['content'])
    # return response_josn['choices'][0]['message']['content']
    api_url = _build_api_url(api_base, 'chat/completions')
    while True:
        try:
            response = requests.post(api_url, headers=headers, json=data)
            response_json = response.json()
            if 'choices' not in response_json:
                return ''
            response_content = response_json['choices'][0]['message']['content']
            if "```json" in response_content:
                try:
                    cleaned_json = extract_json_string(response_content)
                    break
                except JSONExtractError as e:
                    print(e)
                    print("===Error in extracting json. Retry request===")
                    continue
            else:
                try:
                    decoded_content = json.loads(response_content)
                    if isinstance(decoded_content, dict):
                        cleaned_json = response_content
                        break
                    else:
                        print("===Unexpected JSON format. Retry request===")
                        print(response_content)
                        continue
                except json.JSONDecodeError as e:
                    print("===Error in decoding JSON. Retry request===")
                    continue
                except Exception as e:
                    print("===Unexpected error. Retry request===")
                    print(e)
                    continue
        except Exception as e:
            print(f"===Error in requesting LLM: {str(e)}===")
            print(f"   API Base: {api_base}")
            print(f"   Model: {data.get('model', 'unknown')}")
            if hasattr(e, 'response') and e.response is not None:
                print(f"   Response: {e.response.text[:200]}")
    return cleaned_json

def extract_json_string(response):
    json_pattern = re.compile(r'```json(.*?)```', re.DOTALL)
    response = response.strip()
    extracted_json = re.findall(json_pattern, response)
    if len(extracted_json) > 1:
        print("[DEBUG]⚠️Error json string:")
        print(response)
        raise JSONExtractError("⚠️Return JSON format error: More than one JSON format found")
    elif len(extracted_json) == 0:
        print("[DEBUG]⚠️Error json string:")
        print(response)
        raise JSONExtractError("⚠️Return JSON format error: No JSON format found")
    else:
        cleaned_json = extracted_json[0]
        data_json = json.loads(cleaned_json)
        if isinstance(data_json, dict):
            return cleaned_json
        else:
            print("[DEBUG]⚠️Error json string:")
            print(response)
            raise JSONExtractError("⚠️Return JSON format error: input format is not a JSON")

def extract_structured_json(prompt):
    return ask_openai_for_json(prompt)
def detect_vulnerabilities(prompt):
    model = get_model('vulnerability_detection')
    api_key = os.environ.get('OPENAI_API_KEY')
    api_base = os.environ.get('OPENAI_API_BASE')
    api_url = _build_api_url(api_base, 'chat/completions')
    
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}'
    }

    data = {
        'model': model,
        'messages': [
            {
                'role': 'user',
                'content': prompt
            }
        ]
    }

    try:
        response = requests.post(api_url, 
                               headers=headers, 
                               json=data)
        response.raise_for_status()
        response_data = response.json()
        if 'choices' in response_data and len(response_data['choices']) > 0:
            return response_data['choices'][0]['message']['content']
        else:
            return ""
    except requests.exceptions.RequestException as e:
        print(f"vul API调用失败。错误: {str(e)}")
        return ""
def analyze_code_assumptions(prompt):
    model = get_model('code_assumptions_analysis')
    api_key = os.environ.get('OPENAI_API_KEY','sk-0fzQWrcTc0DASaFT7Q0V0e7c24ZyHMKYgIDpXWrry8XHQAcj')
    api_base = os.environ.get('OPENAI_API_BASE', '4.0.wokaai.com')
    api_url = _build_api_url(api_base, 'chat/completions')
    
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}'
    }

    data = {
        'model': model,
        'messages': [
            {
                'role': 'user',
                'content': prompt
            }
        ]
    }

    try:
        response = requests.post(api_url, 
                               headers=headers, 
                               json=data)
        response.raise_for_status()
        response_data = response.json()
        if 'choices' in response_data and len(response_data['choices']) > 0:
            return response_data['choices'][0]['message']['content']
        else:
            return ""
    except requests.exceptions.RequestException as e:
        print(f"Claude API调用失败。错误: {str(e)}")
        return ""

def ask_deepseek(prompt):
    model = 'deepseek-reasoner'
    # print("prompt:",prompt)
    api_key = os.environ.get('OPENAI_API_KEY')
    api_base = os.environ.get('OPENAI_API_BASE', '4.0.wokaai.com')
    api_url = _build_api_url(api_base, 'chat/completions')
    # print("api_base:",api_base)
    # print("api_key:",api_key)
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}'
    }

    data = {
        'model': model,
        'messages': [
            {
                'role': 'user',
                'content': prompt
            }
        ]
    }

    try:
        response = requests.post(api_url, 
                               headers=headers, 
                               json=data)
        response.raise_for_status()
        response_data = response.json()
        if 'choices' in response_data and len(response_data['choices']) > 0:
            return response_data['choices'][0]['message']['content']
        else:
            return ""
    except requests.exceptions.RequestException as e:
        print(f"wokaai deepseek API调用失败。错误: {str(e)}")
        return ""








def clean_text(text: str) -> str:
    return str(text).replace(" ", "").replace("\n", "").replace("\r", "")

def common_get_embedding(text: str):
    """
    生成文本的Embedding，支持OpenAI API或本地HuggingFace模型
    根据环境变量 USE_LOCAL_EMBEDDINGS 决定使用哪种方式
    """
    use_local = os.getenv('USE_LOCAL_EMBEDDINGS', 'false').lower() == 'true'
    
    if use_local:
        return _get_local_embedding(text)
    else:
        return _get_openai_embedding(text)


# Global variable and lock for thread-safe model loading
_local_embedding_model = None
_model_lock = None

def _get_local_embedding(text: str):
    """
    使用本地HuggingFace模型生成Embedding（无需API调用）
    Thread-safe implementation with proper locking
    """
    try:
        # 延迟导入，只在需要时加载
        from sentence_transformers import SentenceTransformer
        import threading
        
        # 单例模式：只加载一次模型（线程安全）
        global _local_embedding_model, _model_lock
        
        # Initialize lock on first use
        if _model_lock is None:
            _model_lock = threading.Lock()
        
        # Thread-safe model loading
        if _local_embedding_model is None:
            with _model_lock:
                # Double-check after acquiring lock
                if _local_embedding_model is None:
                    model_name = os.getenv('LOCAL_EMBEDDING_MODEL', 'BAAI/bge-small-en-v1.5')
                    print(f"🔧 First use, loading local embedding model: {model_name}")
                    print(f"   (This may take a few minutes to download model files, only needed on first use)")
                    _local_embedding_model = SentenceTransformer(model_name)
                    print(f"✅ Local embedding model loaded successfully!")
        
        cleaned_text = clean_text(text)
        embedding = _local_embedding_model.encode(cleaned_text, convert_to_numpy=True)
        return embedding.tolist()
        
    except ImportError:
        print("❌ 错误: sentence-transformers 未安装")
        print("   请运行: pip install sentence-transformers")
        print("   正在使用零向量作为后备...")
        return list(np.zeros(384))  # bge-small-en-v1.5 的维度
    except Exception as e:
        print(f"❌ 本地嵌入生成错误: {e}")
        return list(np.zeros(384))


def _get_openai_embedding(text: str):
    """
    使用OpenAI API生成Embedding
    """
    api_key = os.getenv('OPENAI_API_KEY')
    if not api_key:
        raise ValueError("OPENAI_API_KEY environment variable is not set")

    api_base = os.getenv('OPENAI_API_BASE', 'api.openai.com')
    model = get_model("embedding_model")
    
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    cleaned_text = clean_text(text)
    
    data = {
        "input": cleaned_text,
        "model": model,
        "encoding_format": "float"
    }

    try:
        api_url = _build_api_url(api_base, 'embeddings')
        response = requests.post(api_url, json=data, headers=headers)
        response.raise_for_status()
        embedding_data = response.json()
        return embedding_data['data'][0]['embedding']
    except requests.exceptions.RequestException as e:
        print(f"❌ OpenAI Embedding API错误: {e}")
        print(f"   提示: 如果你没有OpenAI embedding API，可以在.env中设置:")
        print(f"   USE_LOCAL_EMBEDDINGS=true")
        return list(np.zeros(3072))  # 返回长度为3072的全0数组


# ========== 漏洞检测多轮分析专用函数 ==========

def perform_initial_vulnerability_validation(prompt):
    """
    代理初始分析 - 执行初步漏洞检测分析
    环境变量: AGENT_INITIAL_MODEL (默认: claude-3-haiku-20240307)
    """
    model = get_model('initial_vulnerability_validation')
    api_key = os.environ.get('OPENAI_API_KEY')
    api_base = os.environ.get('OPENAI_API_BASE', '4.0.wokaai.com')
    api_url = _build_api_url(api_base, 'chat/completions')
    
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}'
    }

    data = {
        'model': model,
        'messages': [
            {
                'role': 'user',
                'content': prompt
            }
        ]
    }

    try:
        response = requests.post(api_url, 
                               headers=headers, 
                               json=data)
        response.raise_for_status()
        response_data = response.json()
        if 'choices' in response_data and len(response_data['choices']) > 0:
            return response_data['choices'][0]['message']['content']
        else:
            return ""
    except requests.exceptions.RequestException as e:
        print(f"代理初始分析API调用失败。错误: {str(e)}")
        return ""


def extract_vulnerability_findings_json(prompt):
    """
    代理JSON提取 - 从自然语言中提取结构化JSON
    环境变量: AGENT_JSON_MODEL (默认: gpt-4o-mini)
    """
    model = get_model('vulnerability_findings_json_extraction')
    api_key = os.environ.get('OPENAI_API_KEY')
    api_base = os.environ.get('OPENAI_API_BASE', '4.0.wokaai.com')
    api_url = _build_api_url(api_base, 'chat/completions')
    
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}'
    }

    data = {
        'model': model,
        'messages': [
            {
                'role': 'user',
                'content': prompt
            }
        ]
    }

    try:
        response = requests.post(api_url, 
                               headers=headers, 
                               json=data)
        response.raise_for_status()
        response_data = response.json()
        if 'choices' in response_data and len(response_data['choices']) > 0:
            return response_data['choices'][0]['message']['content']
        else:
            return ""
    except requests.exceptions.RequestException as e:
        print(f"代理JSON提取API调用失败。错误: {str(e)}")
        return ""


def determine_additional_context_needed(prompt):
    """
    代理信息查询 - 确定需要什么类型的额外信息
    环境变量: AGENT_INFO_QUERY_MODEL (默认: claude-3-sonnet-20240229)
    """
    model = get_model('additional_context_determination')
    api_key = os.environ.get('OPENAI_API_KEY')
    api_base = os.environ.get('OPENAI_API_BASE', '4.0.wokaai.com')
    api_url = _build_api_url(api_base, 'chat/completions')
    
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}'
    }

    data = {
        'model': model,
        'messages': [
            {
                'role': 'user',
                'content': prompt
            }
        ]
    }

    try:
        response = requests.post(api_url, 
                               headers=headers, 
                               json=data)
        response.raise_for_status()
        response_data = response.json()
        if 'choices' in response_data and len(response_data['choices']) > 0:
            return response_data['choices'][0]['message']['content']
        else:
            return ""
    except requests.exceptions.RequestException as e:
        print(f"代理信息查询API调用失败。错误: {str(e)}")
        return ""




def perform_comprehensive_vulnerability_analysis(prompt):
    """
    代理最终分析 - 基于所有收集的信息做最终判断
    环境变量: AGENT_FINAL_MODEL (默认: claude-opus-4-20250514)
    """
    model = get_model('comprehensive_vulnerability_analysis')
    api_key = os.environ.get('OPENAI_API_KEY')
    api_base = os.environ.get('OPENAI_API_BASE', '4.0.wokaai.com')
    api_url = _build_api_url(api_base, 'chat/completions')
    
    headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}'
    }

    data = {
        'model': model,
        'messages': [
            {
                'role': 'user',
                'content': prompt
            }
        ]
    }

    try:
        response = requests.post(api_url, 
                               headers=headers, 
                               json=data)
        response.raise_for_status()
        response_data = response.json()
        if 'choices' in response_data and len(response_data['choices']) > 0:
            return response_data['choices'][0]['message']['content']
        else:
            return ""
    except requests.exceptions.RequestException as e:
        print(f"代理最终分析API调用失败。错误: {str(e)}")
        return ""


def summarize_group_vulnerability_results(group_results_prompt: str) -> str:
    """使用LLM总结同组任务的漏洞结果
    
    Args:
        group_results_prompt: 包含同组结果的完整提示词
        
    Returns:
        str: LLM生成的漏洞总结
    """
    try:
        # 从model_config.json获取用于总结的模型配置
        # 使用专门的group_results_summarization模型进行总结
        model_key = "group_results_summarization"
        api_key = os.environ.get('OPENAI_API_KEY')
        api_base = os.environ.get('OPENAI_API_BASE', '4.0.wokaai.com')

        headers = {
        'Content-Type': 'application/json',
        'Authorization': f'Bearer {api_key}'
        }
        # 构建API请求
        payload = {
            "model": get_model(model_key),
            "messages": [
                {
                    "role": "user", 
                    "content": group_results_prompt
                }
            ],
            "temperature": 0.3,  # 较低的温度确保总结的一致性
            "max_tokens": 1000   # 限制总结长度
        }
        
        print(f"🤖 使用模型 {get_model(model_key)} 总结同组漏洞结果...")
        
        api_url = _build_api_url(api_base, 'chat/completions')
        response = requests.post(api_url,
                               headers=headers,
                               json=payload)
        response.raise_for_status()
        
        response_data = response.json()
        
        if 'choices' in response_data and len(response_data['choices']) > 0:
            summary = response_data['choices'][0]['message']['content']
            print(f"✅ 同组结果总结完成，长度: {len(summary)} 字符")
            return summary
        else:
            print("⚠️ 同组结果总结API响应格式异常")
            return ""
            
    except requests.exceptions.RequestException as e:
        print(f"❌ 同组结果总结API调用失败: {str(e)}")
        return ""
    except Exception as e:
        print(f"❌ 同组结果总结处理失败: {str(e)}")
        return ""



