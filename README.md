# Docker_RAG - MCP Tool RAG System

A Retrieval-Augmented Selection (RAG-MCP) system that reduces context usage from MCP servers by semantically filtering tools based on query context.

## Problem

Docker MCP Gateway exposes 94 tools (~68,185 tokens), consuming too much context in Claude conversations.

## Solution

This system uses semantic search to retrieve only the top-k most relevant tools per query, reducing context usage by ~85%.

**✅ VERIFIED WORKING**: Context reduced from 165k tokens (83%) → 75k tokens (37%) = 55% reduction!

### 🚀 Enable Context Filtering (30 seconds)

```bash
bash Scripts/install_claude_rag.sh
source ~/.zshrc
claude
```

See [QUICKSTART_CONTEXT_FIX.md](QUICKSTART_CONTEXT_FIX.md) for instant setup.

## Quick Start

```bash
# 1. Setup and index tools
./Scripts/setup_mcp_tool_rag.sh

# 2. Start retrieval service
./Scripts/start_mcp_tool_rag.sh

# 3. Query tools (make sure you're in the Docker_RAG directory!)
cd /path/to/Docker_RAG
source ~/venvs/docker_rag/bin/activate
python mcp_tool_indexer.py --query "your query" --top-k 5

# Or use the helper script:
./query_tools.sh "docker container management" 5

# 4. Update Claude Desktop config (see MCP_TOOL_RAG_QUICKSTART.md)
```

**Important**: The virtual environment is located outside iCloud to avoid sync issues:
```bash
source ~/venvs/docker_rag/bin/activate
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

## Troubleshooting

### Context Usage Not Reduced (Still Seeing 165k+ Tokens)

If context usage is still high after setup, follow these steps:

#### 1. **Clear Python Bytecode Cache**
Python's compiled `.pyc` files can cause stale code to run. Clear them:

```bash
# Automated: Use the restart script
bash Scripts/restart_rag_system.sh

# Manual: Clear cache directories
rm -rf __pycache__
rm -rf ~/venvs/docker_rag/__pycache__
```

#### 2. **Restart Claude Code/Desktop**
After clearing cache, **fully quit** Claude Code/Desktop:
- Use CMD+Q (macOS) or close all windows
- Wait 2-3 seconds
- Reopen Claude Code/Desktop

This ensures a fresh connection to the proxy with no cached state.

#### 3. **Verify Tools Are Filtered**
Check that the proxy is returning only ~15 tools:

```bash
# Start retrieval service (if not running)
source ~/venvs/docker_rag/bin/activate
python mcp_tool_retrieval_service.py

# In another terminal, run verification test
python test_proxy_tool_count.py
```

You should see:
```
✅ SUCCESS: Proxy would return only 15 tools
(Expected: ~15 tools for context reduction)
```

#### 4. **Check Configuration**
Verify Claude Desktop has the proxy configured:

**Expected location**: `~/Library/Application Support/Claude/claude_desktop_config.json`

**Should contain**:
```json
{
  "mcpServers": {
    "mcp-tool-proxy": {
      "command": "/Users/michel/venvs/docker_rag/bin/python",
      "args": ["/path/to/mcp_tool_proxy.py"],
      "env": {
        "MCP_TOOL_RETRIEVAL_URL": "http://localhost:8002",
        "MCP_TOOL_TOP_K": "15",
        "MCP_TOOL_MIN_RELEVANCE": "0.0",
        "MCP_TOOL_FILTERING": "true"
      }
    }
  }
}
```

**DO NOT include** `docker-gateway` directly - the proxy handles it.

#### 5. **Debug Logs**

Check proxy logs while Claude Code is running:

```bash
# Watch retrieval service logs
tail -f /tmp/mcp_tool_retrieval_service.log

# The proxy logs appear in Claude Code's stderr
```

Look for these lines confirming filtering is working:
```
✅ FINAL RESULT: Returning 15 tools from index
   Tools returned: [tool1, tool2, ...]
```

If you see all 119 tools listed, filtering is not working.

#### 6. **Quick Restart Procedure**

```bash
# One-command restart of everything
bash Scripts/restart_rag_system.sh

# Then:
# 1. CMD+Q to quit Claude Code
# 2. Wait 3 seconds
# 3. Reopen Claude Code
# 4. Run /context to check token usage
```

### Common Issues

| Issue | Cause | Fix |
|-------|-------|-----|
| Still seeing 165k+ tokens | Stale bytecode cache | `bash Scripts/restart_rag_system.sh` then restart Claude Code |
| "Cannot connect to retrieval service" | Service not running | `python mcp_tool_retrieval_service.py` |
| Service crashes on startup | Index corrupted | Delete `chroma_db/` and run `python mcp_tool_indexer.py --force` |
| Port 8002 in use | Previous process still running | `lsof -ti:8002 \| xargs kill -9` |
| No tools returned | Retrieval service error | Check `/tmp/mcp_tool_retrieval_service.log` |

### Recent Code Fixes (v2.1)

These fixes were applied to ensure context reduction works:

1. **Global variable bug fixed** - [mcp_tool_proxy.py:601](mcp_tool_proxy.py#L601)
   - Added `global ENABLE_FILTERING` declaration to properly force filtering enabled

2. **Enhanced diagnostic logging** - [mcp_tool_proxy.py:651-652](mcp_tool_proxy.py#L651-L652)
   - Now shows exact tool count and names being returned
   - Confirms "NO servers started" (proper on-demand behavior)

3. **New restart script** - `Scripts/restart_rag_system.sh`
   - Kills old processes
   - Clears bytecode cache
   - Restarts retrieval service
   - Provides verification instructions

## Documentation

### Getting Started
- **[QUICKSTART_CONTEXT_FIX.md](QUICKSTART_CONTEXT_FIX.md)** - 30-second setup guide (start here!)
- **[PERMANENT_CONTEXT_FIX.md](PERMANENT_CONTEXT_FIX.md)** - Detailed setup with all 3 options
- **[SOLUTION_SUMMARY.md](SOLUTION_SUMMARY.md)** - Complete technical analysis

### Tools & Utilities
- **[Scripts/install_claude_rag.sh](Scripts/install_claude_rag.sh)** - Automated installation
- **[Scripts/claude-rag](Scripts/claude-rag)** - Convenient startup wrapper
- **[QUICK_DIAGNOSIS.sh](QUICK_DIAGNOSIS.sh)** - Health check script
- **[DEBUG_CONTEXT.md](DEBUG_CONTEXT.md)** - Detailed debugging guide

### Key Files
- **[mcp_tool_proxy.py](mcp_tool_proxy.py)** - Proxy server with semantic filtering
- **[mcp_tool_retrieval_service.py](mcp_tool_retrieval_service.py)** - Retrieval backend
- **[mcp_tool_indexer.py](mcp_tool_indexer.py)** - Tool indexing engine
- **[MCP_TOOL_RAG_GUIDE.md](MCP_TOOL_RAG_GUIDE.md)** - Architecture details

### Recommended Reading Order
1. Start: [QUICKSTART_CONTEXT_FIX.md](QUICKSTART_CONTEXT_FIX.md) (30 seconds)
2. Install: Run `bash Scripts/install_claude_rag.sh`
3. Verify: Run `/context` in Claude Code
4. Learn: [PERMANENT_CONTEXT_FIX.md](PERMANENT_CONTEXT_FIX.md) (understand how it works)
5. Deep dive: [SOLUTION_SUMMARY.md](SOLUTION_SUMMARY.md) (technical details)
6. Troubleshoot: [QUICK_DIAGNOSIS.sh](QUICK_DIAGNOSIS.sh) (if needed)


