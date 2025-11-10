# MCP Tool RAG Implementation Guide

## Overview

This implementation provides **Retrieval-Augmented Selection (RAG-MCP)** to reduce context usage from MCP servers. Instead of including all 94 tools (~68k tokens), the system:

1. **Indexes** MCP tool descriptions/metadata into ChromaDB
2. **Retrieves** top-k most relevant tools based on query context
3. **Filters** tools before passing to Claude, dramatically reducing token usage

## Architecture

```
┌─────────────────┐
│  MCP Servers    │  (94 tools, ~68k tokens)
│  (Docker, etc.) │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ Tool Indexer    │  → Indexes tool descriptions
│ (mcp_tool_      │     into ChromaDB
│  indexer.py)    │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ Retrieval       │  → Semantic search service
│ Service         │     (port 8002)
│ (mcp_tool_      │
│  retrieval_     │
│  service.py)    │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ MCP Tool Proxy  │  → Filters tools based on
│ (mcp_tool_      │     query context
│  proxy.py)      │     (15 tools, ~10k tokens)
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│  Claude/Cursor  │
└─────────────────┘
```

## Setup

### 1. Install Dependencies

The required packages should already be in `requirements.txt`. If not, install:

```bash
pip install mcp chromadb sentence-transformers flask requests
```

### 2. Index MCP Tools

First, enumerate and index all tools from your MCP servers:

```bash
# Index tools from all configured servers
python mcp_tool_indexer.py --force

# Or test with a query first
python mcp_tool_indexer.py --query "search the web" --top-k 5
```

**For Docker Gateway specifically:**

The Docker MCP Gateway requires special handling. You can:

1. **Manual enumeration**: Use Claude Desktop to see all tools, then manually create a tool list
2. **Use the proxy**: The proxy will enumerate tools on first use
3. **Query existing tools**: If tools are already indexed, query them directly

### 3. Start Retrieval Service

```bash
# Start the retrieval service (runs on port 8002)
python mcp_tool_retrieval_service.py
```

Or add to your `docker-compose.yml`:

```yaml
  mcp-tool-retrieval:
    build:
      context: .
      dockerfile: Dockerfile.embedding
    command: python mcp_tool_retrieval_service.py
    ports:
      - "8002:8002"
    volumes:
      - ./chroma_db:/app/chroma_db
    environment:
      - FLASK_ENV=production
```

### 4. Configure MCP Tool Proxy

Update your Claude Desktop config to use the proxy instead of direct servers:

**Before** (`claude_desktop_config.json`):
```json
{
  "mcpServers": {
    "docker-gateway": {
      "command": "docker",
      "args": ["mcp", "gateway", "run"]
    }
  }
}
```

**After** (using proxy):
```json
{
  "mcpServers": {
    "mcp-tool-proxy": {
      "command": "/path/to/venv/bin/python",
      "args": [
        "/path/to/mcp_tool_proxy.py"
      ],
      "env": {
        "MCP_TOOL_RETRIEVAL_URL": "http://localhost:8002",
        "MCP_TOOL_TOP_K": "15",
        "MCP_TOOL_MIN_RELEVANCE": "0.3",
        "MCP_TOOL_FILTERING": "true"
      }
    }
  }
}
```

## Usage

### Query Relevant Tools

```bash
# Query the retrieval service directly
curl -X POST http://localhost:8002/query \
  -H "Content-Type: application/json" \
  -d '{
    "query": "search the web for information",
    "top_k": 10
  }'
```

### Test Tool Filtering

1. Start the retrieval service: `python mcp_tool_retrieval_service.py`
2. Start the proxy: `python mcp_tool_proxy.py`
3. In Claude Desktop, ask a question that would benefit from specific tools
4. The proxy will automatically filter to the most relevant tools

### Monitor Tool Usage

```bash
# Check retrieval service stats
curl http://localhost:8002/stats

# List all indexed tools
curl http://localhost:8002/tools

# Get specific tool
curl http://localhost:8002/tool/docker-gateway::search_web
```

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `MCP_TOOL_RETRIEVAL_URL` | `http://localhost:8002` | Retrieval service URL |
| `MCP_TOOL_TOP_K` | `15` | Number of tools to retrieve |
| `MCP_TOOL_MIN_RELEVANCE` | `0.3` | Minimum relevance score (0-1) |
| `MCP_TOOL_FILTERING` | `true` | Enable/disable filtering |

### Tuning

**For more aggressive filtering** (fewer tools, lower context):
- Set `MCP_TOOL_TOP_K=10`
- Set `MCP_TOOL_MIN_RELEVANCE=0.5`

**For more permissive filtering** (more tools, higher recall):
- Set `MCP_TOOL_TOP_K=20`
- Set `MCP_TOOL_MIN_RELEVANCE=0.2`

## How It Works

### 1. Tool Indexing

When you run `mcp_tool_indexer.py`:

1. Connects to each configured MCP server
2. Enumerates all available tools
3. Extracts tool name, description, and input schema
4. Generates embeddings using `all-MiniLM-L6-v2`
5. Stores in ChromaDB collection `mcp_tools`

### 2. Query-Time Retrieval

When Claude makes a request:

1. Proxy extracts query context (from conversation or environment)
2. Queries retrieval service with the context
3. Retrieval service performs semantic search
4. Returns top-k most relevant tools
5. Proxy filters tool list to only relevant tools
6. Passes filtered list to Claude

### 3. Tool Execution

When Claude calls a tool:

1. Proxy receives tool call
2. Identifies which server owns the tool
3. Forwards call to appropriate server
4. Returns result to Claude

## Benefits

- **Reduced Context**: From 94 tools (~68k tokens) to ~15 tools (~10k tokens)
- **Better Relevance**: Only tools relevant to current query are included
- **Faster Responses**: Smaller tool list = faster processing
- **Lower Costs**: Fewer tokens = lower API costs

## Troubleshooting

### Tools Not Being Filtered

1. Check retrieval service is running: `curl http://localhost:8002/health`
2. Verify tools are indexed: `curl http://localhost:8002/stats`
3. Check proxy logs for errors
4. Ensure `MCP_TOOL_FILTERING=true` in environment

### Docker Gateway Tools Not Indexed

The Docker Gateway requires special handling. Options:

1. **Manual indexing**: Export tools from Claude Desktop and index manually
2. **Use enumerate script**: `python enumerate_mcp_tools.py --docker-gateway`
3. **Proxy enumeration**: Let the proxy enumerate on first use

### Low Relevance Scores

If tools aren't being retrieved:

1. Re-index with better descriptions: `python mcp_tool_indexer.py --force`
2. Lower `MCP_TOOL_MIN_RELEVANCE` threshold
3. Increase `MCP_TOOL_TOP_K` to get more candidates

## Advanced Usage

### Custom Query Extraction

Modify `mcp_tool_proxy.py` to extract query context from:

- Recent conversation messages
- User intent detection
- Active file/context in editor
- Explicit query parameters

### Multi-Stage Retrieval

Implement a two-stage retrieval:

1. **Coarse**: Retrieve top-30 tools
2. **Fine**: Re-rank with cross-encoder (like embedding_service.py)
3. **Final**: Return top-15

### Tool Usage Analytics

Track which tools are actually used:

```python
# In mcp_tool_proxy.py, log tool calls
@app.call_tool()
async def call_tool(name: str, arguments: dict):
    # Log usage
    log_tool_usage(name, arguments)
    # ... rest of implementation
```

## Integration with Existing Services

This system integrates with your existing RAG infrastructure:

- **Same ChromaDB**: Uses existing `chroma_db` directory
- **Same Embeddings**: Uses `all-MiniLM-L6-v2` model
- **Same Patterns**: Follows your existing service architecture

## Next Steps

1. **Index your tools**: Run `python mcp_tool_indexer.py --force`
2. **Start retrieval service**: `python mcp_tool_retrieval_service.py`
3. **Test filtering**: Query with different contexts
4. **Tune parameters**: Adjust `TOP_K` and `MIN_RELEVANCE` for your use case
5. **Monitor usage**: Track which tools are actually being used

## Example Workflow

```bash
# 1. Index all tools
python mcp_tool_indexer.py --force
# ✅ Indexed 94 tools

# 2. Start retrieval service
python mcp_tool_retrieval_service.py &
# 🚀 Service running on port 8002

# 3. Test query
curl -X POST http://localhost:8002/query \
  -H "Content-Type: application/json" \
  -d '{"query": "search web", "top_k": 5}'
# Returns: duckduckgo_search, brave_search, etc.

# 4. Configure proxy in Claude Desktop
# Update claude_desktop_config.json

# 5. Use Claude - tools are automatically filtered!
```

## Files

- `mcp_tool_indexer.py` - Enumerates and indexes MCP tools
- `mcp_tool_retrieval_service.py` - HTTP service for tool retrieval
- `mcp_tool_proxy.py` - MCP proxy server that filters tools
- `enumerate_mcp_tools.py` - Helper for Docker Gateway enumeration

