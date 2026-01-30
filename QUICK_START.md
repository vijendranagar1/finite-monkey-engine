# Quick Start Guide - Scan Your Smart Contract in 10 Minutes

## ⚡ Ultra-Fast Setup

### 1️⃣ Install PostgreSQL
```bash
# Ubuntu/Debian
sudo apt install postgresql postgresql-contrib
sudo systemctl start postgresql
```

### 2️⃣ Setup Database
```bash
psql -U postgres -d postgres -f project_task.sql
# Password: postgres (or your password)
```

### 3️⃣ Install Python Dependencies
```bash
cd /home/im/Downloads/finite-monkey-engine
pip install -r requirements.txt
```

### 4️⃣ Configure Environment
```bash
cp env.example .env
nano .env
```

**Choose your AI provider:**

#### Option A: OpenAI (Paid)
```bash
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@127.0.0.1:5432/postgres
OPENAI_API_BASE="api.openai.com"
OPENAI_API_KEY="sk-your-openai-key"
SCAN_MODE=PURE_SCAN
MAX_THREADS_OF_SCAN=3
BUSINESS_FLOW_COUNT=2
```

#### Option B: Groq (FREE!) ⭐ Recommended for Testing
```bash
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@127.0.0.1:5432/postgres
OPENAI_API_BASE="https://api.groq.com/openai/v1"
OPENAI_API_KEY="gsk-your-groq-key"  # Get free at https://console.groq.com
SINGLE_FILE_MODE=true
SCAN_MODE=PURE_SCAN
MAX_THREADS_OF_SCAN=2
BUSINESS_FLOW_COUNT=2
```

Then update models in `src/openai_api/model_config.json` to use `llama-3.3-70b-versatile`

#### Option C: DeepSeek (Very Cheap)
```bash
DATABASE_URL=postgresql://postgres:YOUR_PASSWORD@127.0.0.1:5432/postgres
OPENAI_API_BASE="https://api.deepseek.com/v1"
OPENAI_API_KEY="sk-your-deepseek-key"
SINGLE_FILE_MODE=true
SCAN_MODE=PURE_SCAN
MAX_THREADS_OF_SCAN=3
BUSINESS_FLOW_COUNT=2
```

Then update models in `src/openai_api/model_config.json` to use `deepseek-coder`

**📖 See `ALTERNATIVE_AI_PROVIDERS.md` for detailed instructions!**

### 5️⃣ Add Your Contract
```bash
mkdir src/dataset/agent-v1-c4/my-contract
cp /path/to/your/contract.sol src/dataset/agent-v1-c4/my-contract/
```

### 6️⃣ Register Project
```bash
nano src/dataset/agent-v1-c4/datasets.json
```

Add this before the last `}`:
```json
,
"my-contract": {
    "path": "my-contract",
    "files": [],
    "functions": []
}
```

### 7️⃣ Configure Main Script
```bash
nano src/main.py
```

Change line 219:
```python
project_id = 'my-contract'  # Your project name
```

### 8️⃣ Run Scan!
```bash
python src/main.py
```

### 9️⃣ Check Results
Open `output.xlsx` in Excel/Google Sheets

---

## 🎛️ Quick Configuration Reference

### For Quick Test (Cheap & Fast)
```bash
SCAN_MODE=PURE_SCAN
MAX_THREADS_OF_SCAN=3
BUSINESS_FLOW_COUNT=1
ENABLE_COMPLEXITY_FILTER=true
```

### For Production Audit (Thorough)
```bash
SCAN_MODE=COMMON_PROJECT_FINE_GRAINED
MAX_THREADS_OF_SCAN=10
BUSINESS_FLOW_COUNT=4
ENABLE_COMPLEXITY_FILTER=false
```

---

## 🚨 Quick Troubleshooting

| Problem | Solution |
|---------|----------|
| Database error | `sudo systemctl start postgresql` |
| Module not found | `pip install -r requirements.txt` |
| Invalid API key | Check `.env` file, verify key on provider site |
| Project not found | Check `datasets.json` project name matches folder |

---

## 💰 Approximate Costs

### OpenAI/Claude (Paid)
| Contract Size | PURE_SCAN | FINE_GRAINED |
|--------------|-----------|--------------|
| Small (< 1K lines) | $2-5 | $20-50 |
| Medium (1-3K lines) | $5-15 | $50-150 |
| Large (3K+ lines) | $15-30 | $150-300 |

### Groq (FREE!) ⭐
| Contract Size | PURE_SCAN | FINE_GRAINED |
|--------------|-----------|--------------|
| Any size | **FREE** | **FREE** |
- Rate limited: 30 req/min on free tier

### DeepSeek (Very Cheap)
| Contract Size | PURE_SCAN | FINE_GRAINED |
|--------------|-----------|--------------|
| Small (< 1K lines) | $0.50-1 | $5-10 |
| Medium (1-3K lines) | $1-3 | $10-30 |
| Large (3K+ lines) | $3-8 | $30-80 |

---

## 📖 Need More Help?

- **Using Groq/DeepSeek/other providers?** → `ALTERNATIVE_AI_PROVIDERS.md`
- **Detailed setup guide** → `README.md`
- **Problems?** → Check logs in `logs/` folder

---

**Ready to scan? Just copy-paste the commands above! 🚀**

