# Docker_RAG - MCP Tool RAG System

A Retrieval-Augmented Selection (RAG-MCP) system that reduces context usage from MCP servers by semantically filtering tools based on query context.

## Problem

Docker MCP Gateway exposes 94 tools (~68,185 tokens), consuming too much context in Claude conversations.

## Solution

This system uses semantic search to retrieve only the top-k most relevant tools per query, reducing context usage by ~85%.

## Quick Start

```bash
# 1. Setup and index tools
./Scripts/setup_mcp_tool_rag.sh

# 2. Start retrieval service
./Scripts/start_mcp_tool_rag.sh

# 3. Query tools (make sure you're in the Docker_RAG directory!)
cd /path/to/Docker_RAG
source venv/bin/activate
python mcp_tool_indexer.py --query "your query" --top-k 5

# Or use the helper script:
./query_tools.sh "docker container management" 5

# 4. Update Claude Desktop config (see MCP_TOOL_RAG_QUICKSTART.md)
```

**Important**: Always activate the virtual environment in the `Docker_RAG` directory:
```bash
cd /Users/michel/Library/Mobile\ Documents/com~apple~CloudDocs/ai/RAG/Docker_RAG
source venv/bin/activate
```

## Files

- `mcp_tool_indexer.py` - Enumerates and indexes MCP tools
- `mcp_tool_retrieval_service.py` - HTTP service for tool retrieval (port 8002)
- `mcp_tool_proxy.py` - MCP proxy server with filtering
- `enumerate_mcp_tools.py` - Helper for Docker Gateway enumeration
- `MCP_TOOL_RAG_GUIDE.md` - Full documentation
- `MCP_TOOL_RAG_QUICKSTART.md` - Quick start guide

## Architecture

```
MCP Servers → Tool Indexer → ChromaDB
                              ↓
                         Retrieval Service
                              ↓
                         Tool Proxy → Claude
```

## Results

- **Before**: 94 tools, ~68k tokens
- **After**: ~15 tools, ~10k tokens  
- **Savings**: ~85% reduction

## Requirements

- Python 3.8+
- MCP library (`pip install mcp`)
- ChromaDB (`pip install chromadb`)
- Sentence Transformers (`pip install sentence-transformers`)
- Flask (`pip install flask`)

See `MCP_TOOL_RAG_GUIDE.md` for detailed documentation.


