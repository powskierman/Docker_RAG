#!/bin/bash
# Test if the proxy can be started correctly
cd "/Users/michel/Library/Mobile Documents/com~apple~CloudDocs/ai/RAG/Docker_RAG"
source venv/bin/activate
export MCP_TOOL_RETRIEVAL_URL="http://localhost:8003"
export MCP_TOOL_TOP_K="15"
export MCP_TOOL_MIN_RELEVANCE="0.3"
export MCP_TOOL_FILTERING="true"

echo "Testing proxy startup..."
timeout 3 python mcp_tool_proxy.py 2>&1 | head -10
