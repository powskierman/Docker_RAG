#!/bin/bash
# Start MCP Tool RAG services

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

# Activate virtual environment (outside iCloud to avoid sync issues)
VENV_DIR="$HOME/venvs/docker_rag"
source "$VENV_DIR/bin/activate"

# Get port from environment or use default
RETRIEVAL_PORT="${MCP_TOOL_RETRIEVAL_PORT:-8002}"

# Check if retrieval service is already running
if lsof -Pi :$RETRIEVAL_PORT -sTCP:LISTEN -t >/dev/null ; then
    echo "⚠️  Service already running on port $RETRIEVAL_PORT"
    # Check if it's our service
    if curl -s http://localhost:$RETRIEVAL_PORT/health 2>/dev/null | grep -q "tool_count"; then
        echo "✅ MCP Tool Retrieval Service is already running"
    else
        echo "⚠️  Port $RETRIEVAL_PORT is in use by another service"
        echo "💡 Use a different port: MCP_TOOL_RETRIEVAL_PORT=8003 ./Scripts/start_mcp_tool_rag.sh"
        exit 1
    fi
else
    echo "🚀 Starting MCP Tool Retrieval Service..."
    cd "$PROJECT_DIR"
    MCP_TOOL_RETRIEVAL_PORT=$RETRIEVAL_PORT python mcp_tool_retrieval_service.py &
    RETRIEVAL_PID=$!
    echo "   PID: $RETRIEVAL_PID"
    echo "   Service: http://localhost:$RETRIEVAL_PORT"
    
    # Wait a moment for service to start
    sleep 3
    
    # Check if service started successfully
    if curl -s http://localhost:$RETRIEVAL_PORT/health > /dev/null; then
        echo "✅ Retrieval service started successfully"
    else
        echo "❌ Retrieval service failed to start"
        exit 1
    fi
fi

echo ""
echo "📊 Service Status:"
curl -s http://localhost:$RETRIEVAL_PORT/stats | python -m json.tool

echo ""
echo "💡 To stop the service:"
echo "   pkill -f mcp_tool_retrieval_service.py"

