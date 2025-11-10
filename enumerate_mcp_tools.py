#!/usr/bin/env python3
"""
Enumerate MCP Tools from Docker Gateway
Queries the Docker MCP Gateway to get all available tools and indexes them.
"""

import json
import subprocess
import sys
import time
from typing import List, Dict, Any
import requests

# Import the indexer
from mcp_tool_indexer import MCPToolIndexer


def query_docker_gateway_tools() -> List[Dict[str, Any]]:
    """Query Docker MCP Gateway for all available tools using JSON-RPC"""
    
    tools = []
    
    try:
        # Start the gateway process
        process = subprocess.Popen(
            ["docker", "mcp", "gateway", "run"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        
        # Send initialize request
        init_request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "tool-enumerator",
                    "version": "1.0.0"
                }
            }
        }
        
        process.stdin.write(json.dumps(init_request) + "\n")
        process.stdin.flush()
        
        # Wait a bit for response
        time.sleep(2)
        
        # Send list_tools request
        list_tools_request = {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/list",
            "params": {}
        }
        
        process.stdin.write(json.dumps(list_tools_request) + "\n")
        process.stdin.flush()
        
        # Read response
        time.sleep(1)
        output = process.stdout.read(4096)
        
        # Parse response
        for line in output.split('\n'):
            if line.strip():
                try:
                    response = json.loads(line)
                    if response.get('result') and 'tools' in response['result']:
                        gateway_tools = response['result']['tools']
                        for tool in gateway_tools:
                            tools.append({
                                'tool': tool,
                                'server': 'docker-gateway'
                            })
                        break
                except json.JSONDecodeError:
                    continue
        
        process.terminate()
        process.wait(timeout=5)
        
    except Exception as e:
        print(f"Error querying Docker gateway: {e}", file=sys.stderr)
        return []
    
    return tools


def enumerate_from_config() -> List[Dict[str, Any]]:
    """Enumerate tools from all configured MCP servers"""
    # This would use the async indexer
    # For now, return empty and let user run the async version
    return []


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Enumerate MCP tools for indexing")
    parser.add_argument('--docker-gateway', action='store_true', 
                       help='Enumerate from Docker MCP Gateway')
    parser.add_argument('--index', action='store_true',
                       help='Index the enumerated tools')
    
    args = parser.parse_args()
    
    if args.docker_gateway:
        print("📡 Querying Docker MCP Gateway for tools...")
        tools = query_docker_gateway_tools()
        print(f"✅ Found {len(tools)} tools from Docker Gateway")
        
        if args.index and tools:
            print("📝 Indexing tools...")
            indexer = MCPToolIndexer()
            indexer.index_tools(tools)
            print(f"✅ Indexed {len(tools)} tools")
    else:
        print("💡 Use --docker-gateway to enumerate from Docker Gateway")
        print("💡 Or use mcp_tool_indexer.py for async enumeration from config")

