#!/bin/bash

# Script to manually confirm vulnerabilities and generate output.xlsx
# Use this when validation fails but you want to see the results

set -e

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📊 Manual Report Generation"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# Step 1: Count unconfirmed vulnerabilities
echo "📋 Step 1: Checking for unconfirmed vulnerabilities..."
UNCONFIRMED=$(PGPASSWORD=postgres psql -h 127.0.0.1 -U postgres -d postgres -t -c \
  "SELECT COUNT(*) FROM project_task WHERE project_id = 'my-contract' AND short_result IS NULL OR short_result = '';")

UNCONFIRMED=$(echo $UNCONFIRMED | tr -d '[:space:]')

if [ "$UNCONFIRMED" = "0" ]; then
    echo "✅ No unconfirmed vulnerabilities found"
    echo "   All vulnerabilities already have validation results"
else
    echo "   Found $UNCONFIRMED unconfirmed vulnerabilities"
    echo ""
    
    # Step 2: Show what will be confirmed
    echo "📋 Step 2: Preview of vulnerabilities to confirm:"
    echo ""
    PGPASSWORD=postgres psql -h 127.0.0.1 -U postgres -d postgres -c \
      "SELECT id, LEFT(result, 80) || '...' as vulnerability FROM project_task WHERE project_id = 'my-contract' AND (short_result IS NULL OR short_result = '');"
    echo ""
    
    # Step 3: Ask for confirmation
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo "⚠️  WARNING: This will mark all unconfirmed vulnerabilities as 'yes'"
    echo "   (This bypasses the normal validation process)"
    echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    echo ""
    read -p "Do you want to proceed? (yes/no): " CONFIRM
    echo ""
    
    if [ "$CONFIRM" != "yes" ]; then
        echo "❌ Cancelled by user"
        exit 1
    fi
    
    # Step 4: Mark all as confirmed
    echo "📋 Step 3: Marking vulnerabilities as confirmed..."
    PGPASSWORD=postgres psql -h 127.0.0.1 -U postgres -d postgres -c \
      "UPDATE project_task SET short_result = 'yes' WHERE project_id = 'my-contract' AND (short_result IS NULL OR short_result = '');"
    echo "   ✅ Marked $UNCONFIRMED vulnerabilities as 'yes'"
    echo ""
fi

# Step 5: Generate Excel report
echo "📋 Step 4: Generating Excel report..."
echo ""

python3 << 'EOF'
import sys
sys.path.insert(0, 'src')

from res_processor.res_processor import ResProcessor
from sqlalchemy import create_engine

try:
    engine = create_engine('postgresql://postgres:postgres@127.0.0.1:5432/postgres')
    print("   🔗 Connected to database")
    
    ResProcessor.generate_excel('./output.xlsx', 'my-contract', engine)
    print("   ✅ Excel report generated successfully!")
    
except Exception as e:
    print(f"   ❌ Error: {str(e)}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
EOF

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "✅ Report Generation Complete!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "📄 Output file: ./output.xlsx"
echo ""

# Check if file was created
if [ -f "./output.xlsx" ]; then
    FILE_SIZE=$(du -h output.xlsx | cut -f1)
    echo "📊 File size: $FILE_SIZE"
    
    # Count rows in database
    TOTAL_ROWS=$(PGPASSWORD=postgres psql -h 127.0.0.1 -U postgres -d postgres -t -c \
      "SELECT COUNT(*) FROM project_task WHERE project_id = 'my-contract' AND short_result = 'yes';")
    TOTAL_ROWS=$(echo $TOTAL_ROWS | tr -d '[:space:]')
    echo "📊 Confirmed vulnerabilities: $TOTAL_ROWS"
    echo ""
    echo "🎉 You can now open output.xlsx to view the results!"
else
    echo "❌ output.xlsx was not created"
    echo "   Check the error messages above"
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

