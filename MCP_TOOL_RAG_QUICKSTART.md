# MCP Tool RAG - Quick Start

## Problem
Docker MCP Gateway exposes 94 tools (~68,185 tokens), consuming too much context.

## Solution
Use semantic search to retrieve only the top-k most relevant tools per query.

## Quick Setup (5 minutes)

### 1. Install & Index
```bash
./Scripts/setup_mcp_tool_rag.sh
```

### 2. Start Service
```bash
./Scripts/start_mcp_tool_rag.sh
```

### 3. Update Claude Desktop Config

Replace your `docker-gateway` entry with:

```json
{
  "mcpServers": {
    "mcp-tool-proxy": {
      "command": "/path/to/venv/bin/python",
      "args": ["/path/to/mcp_tool_proxy.py"],
      "env": {
        "MCP_TOOL_RETRIEVAL_URL": "http://localhost:8002",
        "MCP_TOOL_TOP_K": "15",
        "MCP_TOOL_MIN_RELEVANCE": "0.3"
      }
    }
  }
}
```

### 4. Restart Claude Desktop

That's it! Tools are now automatically filtered based on query context.

## Results

- **Before**: 94 tools, ~68k tokens
- **After**: ~15 tools, ~10k tokens
- **Savings**: ~85% reduction in context usage

## Test It

```bash
# Query for relevant tools
curl -X POST http://localhost:8002/query \
  -H "Content-Type: application/json" \
  -d '{"query": "search the web", "top_k": 5}'
```

## Files Created

- `mcp_tool_indexer.py` - Indexes tool descriptions
- `mcp_tool_retrieval_service.py` - HTTP retrieval service
- `mcp_tool_proxy.py` - MCP proxy with filtering
- `MCP_TOOL_RAG_GUIDE.md` - Full documentation

## Troubleshooting

**Tools not filtering?**
1. Check service: `curl http://localhost:8002/health`
2. Verify tools indexed: `curl http://localhost:8002/stats`
3. Check proxy logs

**Need to re-index?**
```bash
python mcp_tool_indexer.py --force
```

See `MCP_TOOL_RAG_GUIDE.md` for detailed documentation.

