#!/bin/bash
# Setup script for MCP Tool RAG system

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

echo "🚀 Setting up MCP Tool RAG System"
echo "=================================="
echo ""

# Virtual environment location (outside iCloud to avoid sync issues)
VENV_DIR="$HOME/venvs/docker_rag"

# Check if virtual environment exists
if [ ! -d "$VENV_DIR" ]; then
    echo "📦 Creating virtual environment with Python 3.12..."
    mkdir -p "$HOME/venvs"
    # Try to use python3.12, fallback to python3
    if command -v python3.12 &> /dev/null; then
        python3.12 -m venv "$VENV_DIR"
    else
        echo "⚠️  python3.12 not found, using python3 (may cause compatibility issues)"
        python3 -m venv "$VENV_DIR"
    fi
fi

# Activate virtual environment
source "$VENV_DIR/bin/activate"

# Install dependencies
echo "📦 Installing dependencies from requirements.txt..."
pip install -q --upgrade pip
pip install -q -r "$PROJECT_DIR/requirements.txt"

# Check if ChromaDB directory exists
if [ ! -d "$PROJECT_DIR/chroma_db" ]; then
    echo "📁 Creating ChromaDB directory..."
    mkdir -p "$PROJECT_DIR/chroma_db"
fi

# Index tools
echo ""
echo "📝 Indexing MCP tools..."
echo "   This may take a few minutes..."
python "$PROJECT_DIR/mcp_tool_indexer.py" --force

# Check indexing result
if [ $? -eq 0 ]; then
    echo "✅ Tools indexed successfully"
else
    echo "⚠️  Tool indexing had issues. You may need to run it manually:"
    echo "   python mcp_tool_indexer.py --force"
fi

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo "1. Start the retrieval service:"
echo "   python mcp_tool_retrieval_service.py"
echo ""
echo "2. Test the service:"
echo "   curl http://localhost:8002/health"
echo ""
echo "3. Update your Claude Desktop config to use mcp_tool_proxy.py"
echo "   See MCP_TOOL_RAG_GUIDE.md for details"

