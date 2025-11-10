#!/bin/bash
# Quick script to query indexed MCP tools
# Usage: 
#   ./query_tools.sh "your query" [top-k]
#   ./query_tools.sh --query "your query" --top-k 5
#   ./query_tools.sh "your query" --top-k 5

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Activate virtual environment
source venv/bin/activate

# Check if first argument is a flag
if [[ "$1" == --* ]] || [[ "$1" == -q ]] || [[ "$1" == --query ]]; then
    # Flag format: pass all arguments through
    python mcp_tool_indexer.py "$@"
else
    # Positional format or mixed format
    QUERY="$1"
    shift  # Remove query from arguments
    
    # Check if remaining arguments contain flags
    if [ $# -gt 0 ] && [[ "$1" == --* ]]; then
        # Mixed format: positional query + flags
        python mcp_tool_indexer.py --query "$QUERY" "$@"
    else
        # Pure positional: query and optional top-k number
        TOP_K="${1:-10}"
        if [ -z "$QUERY" ]; then
            echo "Usage: $0 \"your query\" [top-k]"
            echo "   or: $0 --query \"your query\" --top-k 5"
            echo "   or: $0 \"your query\" --top-k 5"
            exit 1
        fi
        python mcp_tool_indexer.py --query "$QUERY" --top-k "$TOP_K"
    fi
fi

