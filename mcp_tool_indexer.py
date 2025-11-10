#!/usr/bin/env python3
"""
MCP Tool Indexer
Enumerates tools from MCP servers and indexes their descriptions/metadata
into ChromaDB for semantic search-based tool selection.
"""

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime

try:
    from mcp.client.stdio import stdio_client, StdioServerParameters
    from mcp.client.session import ClientSession
    from mcp.types import Tool
    MCP_AVAILABLE = True
except ImportError:
    try:
        # Try alternative import path
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from mcp.types import Tool
        MCP_AVAILABLE = True
    except ImportError:
        print("MCP client not available. Install with: pip install mcp", file=sys.stderr)
        MCP_AVAILABLE = False
        ClientSession = None
        StdioServerParameters = None

import chromadb
from sentence_transformers import SentenceTransformer
import requests

# Initialize embedding model
print("Loading embedding model...")
embedding_model = SentenceTransformer('all-MiniLM-L6-v2')

# Initialize ChromaDB
print("Initializing ChromaDB for tool index...")
# ChromaDB 1.3.4+ uses PersistentClient
chroma_client = chromadb.PersistentClient(path="./chroma_db")

def get_or_create_collection():
    """Get or create the tool collection"""
    try:
        return chroma_client.get_collection(name="mcp_tools")
    except Exception:
        return chroma_client.create_collection(
            name="mcp_tools",
            metadata={"hnsw:space": "cosine"}
        )

# Initialize collection
tool_collection = get_or_create_collection()
print("✅ Tool collection ready")


class MCPToolIndexer:
    """Indexes MCP tools into ChromaDB for semantic search"""
    
    def __init__(self, config_path: Optional[str] = None):
        """Initialize with MCP server configuration"""
        if config_path is None:
            # Try default locations
            default_paths = [
                os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json"),
                os.path.expanduser("~/.config/claude/claude_desktop_config.json"),
                "claude_desktop_config_with_obsidian.json"
            ]
            for path in default_paths:
                if Path(path).exists():
                    config_path = path
                    break
        
        if not config_path or not Path(config_path).exists():
            raise FileNotFoundError(f"MCP config not found. Tried: {default_paths}")
        
        with open(config_path, 'r') as f:
            self.config = json.load(f)
        
        self.servers = self.config.get('mcpServers', {})
    
    def get_embedding(self, text: str) -> List[float]:
        """Generate embedding for text"""
        return embedding_model.encode(text).tolist()
    
    def build_tool_text(self, tool: Tool, server_name: str) -> str:
        """Build searchable text from tool metadata"""
        parts = [
            tool.name,
            tool.description or "",
        ]
        
        # Add input schema information
        if tool.inputSchema:
            schema = tool.inputSchema
            if isinstance(schema, dict):
                # Extract property descriptions
                properties = schema.get('properties', {})
                for prop_name, prop_info in properties.items():
                    if isinstance(prop_info, dict):
                        prop_desc = prop_info.get('description', '')
                        if prop_desc:
                            parts.append(f"{prop_name}: {prop_desc}")
        
        return " ".join(parts)
    
    async def enumerate_tools_from_server(self, server_name: str, server_config: Dict[str, Any]) -> List[Tool]:
        """Enumerate tools from an MCP server"""
        tools = []
        
        try:
            # Handle different server types
            command = server_config.get('command')
            args = server_config.get('args', [])
            env = server_config.get('env', {})
            
            if not command:
                print(f"⚠️  No command for server {server_name}, skipping")
                return []
            
            # Create server parameters (handle different MCP versions)
            if StdioServerParameters:
                server_params = StdioServerParameters(
                    command=command,
                    args=args,
                    env=env
                )
            else:
                # Fallback: use dict format
                server_params = {
                    'command': command,
                    'args': args,
                    'env': env
                }
            
            # Connect and list tools
            if ClientSession:
                async with stdio_client(server_params) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        tools_result = await session.list_tools()
                        tools = tools_result.tools if hasattr(tools_result, 'tools') else tools_result
                        print(f"✅ Found {len(tools)} tools from {server_name}")
            else:
                print(f"⚠️  MCP client not available, skipping {server_name}")
                tools = []
        
        except Exception as e:
            print(f"❌ Error enumerating tools from {server_name}: {e}", file=sys.stderr)
        
        return tools
    
    async def index_all_servers(self, force_reindex: bool = False):
        """Index tools from all configured MCP servers"""
        global tool_collection
        
        if force_reindex:
            # Clear existing index
            try:
                chroma_client.delete_collection(name="mcp_tools")
                print("🗑️  Deleted existing collection")
            except Exception:
                pass  # Collection might not exist
            # Recreate collection
            tool_collection = chroma_client.create_collection(
                name="mcp_tools",
                metadata={"hnsw:space": "cosine"}
            )
            print("✅ Created new collection")
        
        all_tools = []
        
        for server_name, server_config in self.servers.items():
            print(f"\n📡 Enumerating tools from {server_name}...")
            tools = await self.enumerate_tools_from_server(server_name, server_config)
            
            for tool in tools:
                all_tools.append({
                    'tool': tool,
                    'server': server_name
                })
        
        # Index all tools
        print(f"\n📝 Indexing {len(all_tools)} tools...")
        self.index_tools(all_tools)
        
        return len(all_tools)
    
    def index_tools(self, tools_with_servers: List[Dict[str, Any]]):
        """Index tools into ChromaDB"""
        global tool_collection
        
        # Ensure we have a valid collection reference
        try:
            # Refresh collection reference to ensure it's current
            tool_collection = chroma_client.get_collection(name="mcp_tools")
        except Exception as e:
            print(f"⚠️  Error getting collection: {e}")
            # Try to create it
            tool_collection = chroma_client.create_collection(
                name="mcp_tools",
                metadata={"hnsw:space": "cosine"}
            )
        
        ids = []
        texts = []
        embeddings = []
        metadatas = []
        
        for item in tools_with_servers:
            tool = item['tool']
            server_name = item['server']
            
            # Build searchable text
            tool_text = self.build_tool_text(tool, server_name)
            
            # Generate embedding
            embedding = self.get_embedding(tool_text)
            
            # Create ID
            tool_id = f"{server_name}::{tool.name}"
            
            # Create metadata with full tool schema for on-demand reconstruction
            metadata = {
                'server': server_name,
                'tool_name': tool.name,
                'description': tool.description or '',
                'indexed_at': datetime.now().isoformat()
            }
            
            # Store full inputSchema as JSON string for on-demand tool reconstruction
            # This allows us to list tools without connecting to servers
            if tool.inputSchema:
                if isinstance(tool.inputSchema, dict):
                    metadata['input_schema'] = json.dumps(tool.inputSchema)
                else:
                    metadata['input_schema'] = str(tool.inputSchema)
            
            # Also store schema hash for quick comparison
            if tool.inputSchema and isinstance(tool.inputSchema, dict):
                schema_str = json.dumps(tool.inputSchema, sort_keys=True)
                metadata['schema_hash'] = str(hash(schema_str))
            
            ids.append(tool_id)
            texts.append(tool_text)
            embeddings.append(embedding)
            metadatas.append(metadata)
        
        # Batch add to ChromaDB
        if ids:
            try:
                tool_collection.add(
                    ids=ids,
                    embeddings=embeddings,
                    documents=texts,
                    metadatas=metadatas
                )
                print(f"✅ Indexed {len(ids)} tools")
            except Exception as e:
                print(f"❌ Error adding tools to collection: {e}")
                # Try to refresh collection and retry once
                try:
                    tool_collection = chroma_client.get_collection(name="mcp_tools")
                    tool_collection.add(
                        ids=ids,
                        embeddings=embeddings,
                        documents=texts,
                        metadatas=metadatas
                    )
                    print(f"✅ Indexed {len(ids)} tools (after refresh)")
                except Exception as e2:
                    print(f"❌ Error after refresh: {e2}")
                    raise
    
    def query_relevant_tools(self, query: str, top_k: int = 10, server_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Query for relevant tools based on user query"""
        # Generate query embedding
        query_embedding = self.get_embedding(query)
        
        # Build where clause if server filter provided
        where_clause = None
        if server_filter:
            where_clause = {"server": {"$eq": server_filter}}
        
        # Query ChromaDB
        results = tool_collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            where=where_clause
        )
        
        # Format results
        relevant_tools = []
        for i, (doc_id, metadata, distance) in enumerate(zip(
            results['ids'][0],
            results['metadatas'][0],
            results['distances'][0]
        )):
            relevant_tools.append({
                'id': doc_id,
                'server': metadata['server'],
                'tool_name': metadata['tool_name'],
                'description': metadata.get('description', ''),
                'relevance_score': 1 - distance,  # Convert distance to similarity
                'rank': i + 1
            })
        
        return relevant_tools


async def main():
    """CLI for indexing tools"""
    import argparse
    
    parser = argparse.ArgumentParser(description="Index MCP tools for semantic search")
    parser.add_argument('--config', help='Path to MCP config file')
    parser.add_argument('--force', action='store_true', help='Force reindex (clear existing)')
    parser.add_argument('--query', help='Test query for tool retrieval')
    parser.add_argument('--top-k', type=int, default=10, help='Number of tools to retrieve')
    
    args = parser.parse_args()
    
    try:
        indexer = MCPToolIndexer(config_path=args.config)
        
        if args.query:
            # Test query mode
            print(f"\n🔍 Querying for: '{args.query}'")
            results = indexer.query_relevant_tools(args.query, top_k=args.top_k)
            
            print(f"\n📊 Found {len(results)} relevant tools:\n")
            for tool in results:
                print(f"{tool['rank']}. [{tool['server']}] {tool['tool_name']}")
                print(f"   Relevance: {tool['relevance_score']:.3f}")
                print(f"   {tool['description'][:100]}...")
                print()
        else:
            # Index mode
            count = await indexer.index_all_servers(force_reindex=args.force)
            print(f"\n✅ Successfully indexed {count} tools")
            print(f"\n💡 Test with: python {sys.argv[0]} --query 'your query here'")
    
    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

