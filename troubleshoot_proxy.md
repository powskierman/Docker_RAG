# Troubleshooting mcp-tool-proxy Connection

## Issue: Claude Desktop shows "mcp-tool-proxy: no"

### Quick Checks

1. **Verify retrieval service is running:**
   ```bash
   curl http://localhost:8003/health
   ```
   Should return: `{"status":"healthy","tool_count":99}`

2. **Test proxy manually:**
   ```bash
   cd "/Users/michel/Library/Mobile Documents/com~apple~CloudDocs/ai/RAG/Docker_RAG"
   source venv/bin/activate
   export MCP_TOOL_RETRIEVAL_URL="http://localhost:8003"
   python mcp_tool_proxy.py
   ```
   Should show: "🚀 MCP Tool Proxy Server starting..."

3. **Check Claude Desktop logs:**
   - Look for errors in: `~/Library/Logs/Claude/`
   - Or check Console.app for Claude Desktop errors

### Common Issues

**Issue 1: Path with spaces**
- The path has spaces: `Mobile Documents`
- Claude Desktop should handle this, but verify the path is correct in config

**Issue 2: Environment variables not passed**
- Claude Desktop might not be passing env vars correctly
- Check that `MCP_TOOL_RETRIEVAL_URL` is set in config

**Issue 3: Python path incorrect**
- Verify: `/Users/michel/Library/Mobile Documents/com~apple~CloudDocs/ai/RAG/Docker_RAG/venv/bin/python` exists
- Run: `ls -la "/Users/michel/Library/Mobile Documents/com~apple~CloudDocs/ai/RAG/Docker_RAG/venv/bin/python"`

**Issue 4: Retrieval service not running**
- Start it: `MCP_TOOL_RETRIEVAL_PORT=8003 ./Scripts/start_mcp_tool_rag.sh`

### Solution: Check Claude Desktop Logs

1. Open Console.app (Applications > Utilities > Console)
2. Filter for "Claude" or "mcp"
3. Look for errors when Claude Desktop tries to start the proxy

### Alternative: Test with absolute paths

Try updating your config to use absolute paths without spaces (if possible) or ensure paths are properly quoted.


