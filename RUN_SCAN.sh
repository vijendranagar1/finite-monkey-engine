#!/bin/bash

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🧹 Step 1: Clear Previous Scan Data"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

PGPASSWORD=postgres psql -h 127.0.0.1 -U postgres -d postgres -c "DELETE FROM project_task WHERE project_id = 'my-contract';"

if [ $? -eq 0 ]; then
    echo ""
    echo "✅ Database cleared successfully!"
else
    echo ""
    echo "⚠️  Failed to clear database. Continuing anyway..."
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🚀 Step 2: Starting Vulnerability Scan"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📊 Configuration:"
echo "   🖥️  Server: 192.168.1.95:1234"
echo "   🤖 Model: openai/gpt-oss-20b"
echo "   🔄 Threads: 4"
echo "   ⚡ No Rate Limits!"
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

python src/main.py

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ Scan Complete!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📄 Check output.xlsx for results"
echo ""


