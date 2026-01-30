# Using Alternative AI Providers (Groq, DeepSeek, etc.)

## ✅ Yes, You Can Use Other AI Providers!

The Finite Monkey Engine works with **any OpenAI-compatible API**, including:
- ✅ **Groq** (Free tier available!)
- ✅ **DeepSeek** (Your own API key)
- ✅ **OpenRouter** (Access to multiple models)
- ✅ **Together AI**
- ✅ **Ollama** (Local models)
- ✅ Any other OpenAI-compatible endpoint

---

## 🚀 Option 1: Using Groq (Free for Testing!)

Groq offers **free API access** with generous rate limits - perfect for testing!

### Step 1: Get Groq API Key

1. Go to: https://console.groq.com/
2. Sign up for a free account
3. Navigate to "API Keys"
4. Create a new API key
5. Copy the key (starts with `gsk_`)

### Step 2: Configure .env File

```bash
# Edit your .env file
nano .env
```

**Update these lines:**
```bash
# Groq Configuration
OPENAI_API_BASE="https://api.groq.com/openai/v1"
OPENAI_API_KEY="gsk_your_groq_api_key_here"
```

### Step 3: Update Model Configuration

```bash
# Edit model config
nano src/openai_api/model_config.json
```

**Groq Available Models (as of 2024):**
- `llama-3.3-70b-versatile` - Best for reasoning
- `llama-3.1-70b-versatile` - Good balance
- `mixtral-8x7b-32768` - Fast and efficient
- `gemma2-9b-it` - Lightweight

**Recommended Configuration for Groq:**
```json
{
  "openai_general": "llama-3.3-70b-versatile",
  "code_assumptions_analysis": "llama-3.3-70b-versatile",
  "vulnerability_detection": "llama-3.3-70b-versatile",
  "initial_vulnerability_validation": "llama-3.3-70b-versatile",
  "vulnerability_findings_json_extraction": "llama-3.1-70b-versatile",
  "additional_context_determination": "llama-3.3-70b-versatile",
  "comprehensive_vulnerability_analysis": "llama-3.3-70b-versatile",
  "final_vulnerability_extraction": "llama-3.1-70b-versatile",
  "structured_json_extraction": "llama-3.1-70b-versatile",
  "embedding_model": "text-embedding-3-large"
}
```

**Note:** Groq doesn't provide embedding models, so you'll need to:
- Keep using OpenAI for embeddings, OR
- Use a different provider for embeddings, OR
- Disable RAG features (set `SINGLE_FILE_MODE=true` in .env)

### Step 4: Test It!

```bash
python src/main.py
```

**Groq Benefits:**
- ✅ **FREE** for testing (generous free tier)
- ✅ **Very fast** inference
- ✅ Good models (Llama 3.3, Mixtral)
- ✅ OpenAI-compatible API

**Groq Limitations:**
- ⚠️ Rate limits on free tier (30 requests/minute)
- ⚠️ No embedding models (need alternative for RAG)
- ⚠️ Smaller context windows than GPT-4/Claude

---

## 🧠 Option 2: Using DeepSeek (Your Own API)

DeepSeek offers powerful models including reasoning models like DeepSeek-R1!

### Step 1: Get DeepSeek API Key

1. Go to: https://platform.deepseek.com/
2. Sign up and add credits
3. Go to API Keys section
4. Create and copy your API key

### Step 2: Configure .env File

```bash
nano .env
```

**Update these lines:**
```bash
# DeepSeek Configuration
OPENAI_API_BASE="https://api.deepseek.com/v1"
OPENAI_API_KEY="sk-your-deepseek-api-key"
```

### Step 3: Update Model Configuration

```bash
nano src/openai_api/model_config.json
```

**DeepSeek Available Models:**
- `deepseek-chat` - General purpose
- `deepseek-coder` - Best for code analysis
- `deepseek-reasoner` - Advanced reasoning (R1)

**Recommended Configuration for DeepSeek:**
```json
{
  "openai_general": "deepseek-chat",
  "code_assumptions_analysis": "deepseek-coder",
  "vulnerability_detection": "deepseek-coder",
  "initial_vulnerability_validation": "deepseek-reasoner",
  "vulnerability_findings_json_extraction": "deepseek-chat",
  "additional_context_determination": "deepseek-reasoner",
  "comprehensive_vulnerability_analysis": "deepseek-reasoner",
  "final_vulnerability_extraction": "deepseek-chat",
  "structured_json_extraction": "deepseek-chat",
  "embedding_model": "text-embedding-3-large"
}
```

### Step 4: Run Your Scan

```bash
python src/main.py
```

**DeepSeek Benefits:**
- ✅ **Very affordable** (cheaper than GPT-4)
- ✅ **Excellent for code** (deepseek-coder is specialized)
- ✅ **Reasoning model** (deepseek-reasoner/R1)
- ✅ Good context windows

**DeepSeek Costs (Approximate):**
- deepseek-chat: ~$0.14 per 1M input tokens
- deepseek-coder: ~$0.14 per 1M input tokens
- deepseek-reasoner: ~$0.55 per 1M input tokens

**Much cheaper than OpenAI GPT-4!**

---

## 🔄 Option 3: Using OpenRouter (Multiple Models)

OpenRouter gives you access to **many models** through one API!

### Step 1: Get OpenRouter API Key

1. Go to: https://openrouter.ai/
2. Sign up and add credits
3. Get your API key

### Step 2: Configure .env

```bash
OPENAI_API_BASE="https://openrouter.ai/api/v1"
OPENAI_API_KEY="sk-or-v1-your-openrouter-key"
```

### Step 3: Update Models

**OpenRouter Model Names Format:**
- `anthropic/claude-sonnet-4` (for Claude)
- `google/gemini-pro-1.5` (for Gemini)
- `meta-llama/llama-3.3-70b-instruct` (for Llama)
- `deepseek/deepseek-chat` (for DeepSeek)

```json
{
  "openai_general": "anthropic/claude-sonnet-4",
  "code_assumptions_analysis": "anthropic/claude-sonnet-4",
  "vulnerability_detection": "anthropic/claude-sonnet-4",
  "initial_vulnerability_validation": "deepseek/deepseek-reasoner",
  "vulnerability_findings_json_extraction": "google/gemini-flash-1.5",
  "additional_context_determination": "deepseek/deepseek-reasoner",
  "comprehensive_vulnerability_analysis": "deepseek/deepseek-reasoner",
  "final_vulnerability_extraction": "google/gemini-flash-1.5",
  "structured_json_extraction": "google/gemini-flash-1.5",
  "embedding_model": "text-embedding-3-large"
}
```

**OpenRouter Benefits:**
- ✅ Access to **all major models** (GPT, Claude, Gemini, Llama, etc.)
- ✅ Single API key for everything
- ✅ Competitive pricing
- ✅ Automatic fallback if a model is down

---

## 🏠 Option 4: Using Ollama (Local/Free!)

Run models **locally on your own computer** - completely free!

### Step 1: Install Ollama

```bash
# Linux/macOS
curl -fsSL https://ollama.com/install.sh | sh

# Start Ollama
ollama serve
```

### Step 2: Pull Models

```bash
# Download models
ollama pull llama3.3:70b
ollama pull codellama:34b
ollama pull deepseek-coder:33b
```

### Step 3: Configure .env

```bash
OPENAI_API_BASE="http://localhost:11434/v1"
OPENAI_API_KEY="ollama"  # Can be anything
```

### Step 4: Update Models

```json
{
  "openai_general": "llama3.3:70b",
  "code_assumptions_analysis": "deepseek-coder:33b",
  "vulnerability_detection": "deepseek-coder:33b",
  "initial_vulnerability_validation": "llama3.3:70b",
  "vulnerability_findings_json_extraction": "llama3.1:8b",
  "additional_context_determination": "llama3.3:70b",
  "comprehensive_vulnerability_analysis": "llama3.3:70b",
  "final_vulnerability_extraction": "llama3.1:8b",
  "structured_json_extraction": "llama3.1:8b",
  "embedding_model": "nomic-embed-text"
}
```

**Ollama Benefits:**
- ✅ **Completely FREE** (runs locally)
- ✅ **No API costs** at all
- ✅ **Privacy** - your code never leaves your computer
- ✅ Many models available

**Ollama Requirements:**
- ⚠️ Powerful computer needed (16GB+ RAM for 70B models)
- ⚠️ Slower than cloud APIs
- ⚠️ Need to download large model files

---

## 🔧 Mixed Provider Setup (Recommended!)

You can **mix and match** providers for cost optimization!

### Example: Groq + OpenAI

```bash
# .env file
OPENAI_API_BASE="https://api.groq.com/openai/v1"
OPENAI_API_KEY="gsk_your_groq_key"
```

```json
{
  "openai_general": "llama-3.3-70b-versatile",
  "code_assumptions_analysis": "llama-3.3-70b-versatile",
  "vulnerability_detection": "llama-3.3-70b-versatile",
  "initial_vulnerability_validation": "llama-3.3-70b-versatile",
  "vulnerability_findings_json_extraction": "llama-3.1-70b-versatile",
  "additional_context_determination": "llama-3.3-70b-versatile",
  "comprehensive_vulnerability_analysis": "llama-3.3-70b-versatile",
  "final_vulnerability_extraction": "llama-3.1-70b-versatile",
  "structured_json_extraction": "llama-3.1-70b-versatile",
  "embedding_model": "text-embedding-3-large"
}
```

**Note:** For embeddings, you'll need to either:
1. Keep a separate OpenAI key for embeddings
2. Use `SINGLE_FILE_MODE=true` to disable RAG
3. Modify the code to support alternative embedding providers

---

## ⚙️ Handling Embeddings (RAG Feature)

Most alternative providers **don't offer embedding models**. Here are your options:

### Option 1: Disable RAG (Simplest)

```bash
# In .env file
SINGLE_FILE_MODE=true
```

This disables the RAG context retrieval feature. The tool will still work but without intelligent context gathering.

### Option 2: Keep OpenAI for Embeddings Only

```bash
# You'll need to modify src/context/rag_processor.py to use a separate API key
# for embeddings while using Groq/DeepSeek for everything else
```

### Option 3: Use Local Embeddings (Ollama)

```bash
# Install sentence-transformers
pip install sentence-transformers

# Modify code to use local embeddings
# This requires code changes
```

### Option 4: Use Cohere/VoyageAI for Embeddings

Both offer embedding APIs that can be integrated.

---

## 📊 Cost Comparison (Approximate)

### Per 1M Input Tokens:

| Provider | Model | Cost |
|----------|-------|------|
| **Groq** | llama-3.3-70b | **FREE** (rate limited) |
| **DeepSeek** | deepseek-coder | **$0.14** |
| **DeepSeek** | deepseek-reasoner | **$0.55** |
| **OpenAI** | gpt-4o | $2.50 |
| **OpenAI** | gpt-4o-mini | $0.15 |
| **Anthropic** | claude-sonnet-4 | $3.00 |
| **Ollama** | Any local model | **FREE** |

### Small Contract Scan (~500 lines):

| Provider | PURE_SCAN | FINE_GRAINED |
|----------|-----------|--------------|
| **Groq** | **FREE** | **FREE** |
| **DeepSeek** | **$0.50-1** | **$5-10** |
| OpenAI | $2-5 | $20-50 |
| Claude | $3-7 | $30-70 |
| **Ollama** | **FREE** | **FREE** |

---

## 🧪 Testing Configuration

### Recommended Test Setup with Groq (Free!)

```bash
# .env
OPENAI_API_BASE="https://api.groq.com/openai/v1"
OPENAI_API_KEY="gsk_your_groq_key"
SCAN_MODE=PURE_SCAN
SINGLE_FILE_MODE=true
MAX_THREADS_OF_SCAN=3
BUSINESS_FLOW_COUNT=2
ENABLE_COMPLEXITY_FILTER=true
```

```json
// model_config.json
{
  "openai_general": "llama-3.3-70b-versatile",
  "code_assumptions_analysis": "llama-3.3-70b-versatile",
  "vulnerability_detection": "llama-3.3-70b-versatile",
  "initial_vulnerability_validation": "llama-3.3-70b-versatile",
  "vulnerability_findings_json_extraction": "llama-3.1-70b-versatile",
  "additional_context_determination": "llama-3.3-70b-versatile",
  "comprehensive_vulnerability_analysis": "llama-3.3-70b-versatile",
  "final_vulnerability_extraction": "llama-3.1-70b-versatile",
  "structured_json_extraction": "llama-3.1-70b-versatile",
  "embedding_model": "text-embedding-3-large"
}
```

**This setup is:**
- ✅ Completely free
- ✅ Fast (Groq is very fast)
- ✅ Good for testing
- ✅ Perfect for learning the tool

---

## ⚠️ Important Notes

### Rate Limits

**Groq Free Tier:**
- 30 requests per minute
- 7,000 requests per day
- May need to lower `MAX_THREADS_OF_SCAN` to avoid hitting limits

```bash
# Recommended for Groq:
MAX_THREADS_OF_SCAN=2
MAX_THREADS_OF_CONFIRMATION=5
```

### Model Compatibility

Most alternative providers use **OpenAI-compatible APIs**, but:
- Model names differ
- Some features may not be available
- Response formats should be compatible

### Quality Considerations

**Best Results:**
- Claude Sonnet 4 (most accurate, expensive)
- GPT-4o (very good, moderate cost)
- DeepSeek Coder (good for code, cheap)
- Llama 3.3 70B (free via Groq, decent quality)

**For Testing:**
- Groq (free, fast, good quality)
- DeepSeek (very affordable, good quality)

**For Production:**
- Claude Sonnet 4 (best accuracy)
- DeepSeek Reasoner (good balance of cost/quality)

---

## 🔍 Quick Setup Guide for Groq (Free Testing)

**Complete setup in 5 minutes:**

```bash
# 1. Get Groq API key from https://console.groq.com/

# 2. Edit .env
nano .env

# Add:
OPENAI_API_BASE="https://api.groq.com/openai/v1"
OPENAI_API_KEY="gsk_YOUR_GROQ_KEY"
SINGLE_FILE_MODE=true
MAX_THREADS_OF_SCAN=2
BUSINESS_FLOW_COUNT=2

# 3. Edit model config
nano src/openai_api/model_config.json

# Replace all models with:
"llama-3.3-70b-versatile"

# 4. Run!
python src/main.py
```

**Done! You're now scanning for FREE! 🎉**

---

## 🐛 Troubleshooting

### Error: "Model not found"

**Solution:** Check model names for your provider
- Groq: Use exact model names from https://console.groq.com/docs/models
- DeepSeek: Use `deepseek-chat`, `deepseek-coder`, or `deepseek-reasoner`
- OpenRouter: Use provider/model format like `anthropic/claude-sonnet-4`

### Error: "Rate limit exceeded" (Groq)

**Solution:** Reduce parallelization
```bash
MAX_THREADS_OF_SCAN=1
MAX_THREADS_OF_CONFIRMATION=3
```

### Error: "Embedding failed"

**Solution:** Either:
```bash
SINGLE_FILE_MODE=true  # Disable RAG
```
Or keep a separate OpenAI key for embeddings

---

## 📚 Additional Resources

- **Groq**: https://console.groq.com/docs
- **DeepSeek**: https://platform.deepseek.com/docs
- **OpenRouter**: https://openrouter.ai/docs
- **Ollama**: https://ollama.com/

---

## ✅ Summary

**Yes, you CAN use alternative providers!**

- ✅ **Groq**: FREE for testing, fast, good models
- ✅ **DeepSeek**: Very affordable, specialized code models
- ✅ **OpenRouter**: Access to all models
- ✅ **Ollama**: Run locally for free

**Recommended for beginners: Start with Groq (free!)**

**Quick config:**
1. Change `OPENAI_API_BASE` in .env
2. Update `OPENAI_API_KEY` with your new key
3. Change model names in `model_config.json`
4. Set `SINGLE_FILE_MODE=true` if no embeddings
5. Run `python src/main.py`

**Happy scanning! 🚀**



