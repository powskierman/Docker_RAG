#!/usr/bin/env python3
"""
MCP Tool Retrieval Service
HTTP service for querying indexed MCP tools and retrieving relevant tools
based on semantic search.
"""

from flask import Flask, request, jsonify

import chromadb
from sentence_transformers import SentenceTransformer
from typing import List, Dict, Any, Optional

app = Flask(__name__)

# Initialize embedding model
print("Loading embedding model for tool retrieval...")
embedding_model = SentenceTransformer('all-MiniLM-L6-v2')

# Initialize ChromaDB
print("Initializing ChromaDB...")
# ChromaDB 1.3.4+ uses PersistentClient
chroma_client = chromadb.PersistentClient(path="./chroma_db")
try:
    tool_collection = chroma_client.get_collection(name="mcp_tools")
    print(f"✅ Found tool collection with {tool_collection.count()} tools")
except Exception as e:
    print(f"❌ Tool collection not found: {e}")
    print("💡 Run mcp_tool_indexer.py first to index tools")
    tool_collection = None


def get_embedding(text: str) -> List[float]:
    """Generate embedding for text"""
    return embedding_model.encode(text).tolist()


@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint"""
    if tool_collection is None:
        return jsonify({"status": "unhealthy", "error": "Tool collection not initialized"}), 503
    return jsonify({"status": "healthy", "tool_count": tool_collection.count()}), 200


@app.route('/stats', methods=['GET'])
def stats():
    """Get collection statistics"""
    if tool_collection is None:
        return jsonify({"error": "Tool collection not initialized"}), 503
    
    try:
        count = tool_collection.count()
        
        # Get unique servers
        results = tool_collection.get()
        servers = set()
        for metadata in results.get('metadatas', []):
            if 'server' in metadata:
                servers.add(metadata['server'])
        
        return jsonify({
            "total_tools": count,
            "unique_servers": len(servers),
            "servers": list(servers)
        }), 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/query', methods=['POST'])
def query_tools():
    """Query for relevant tools based on user query"""
    if tool_collection is None:
        return jsonify({"error": "Tool collection not initialized"}), 503
    
    try:
        data = request.json
        query = data.get('query')
        top_k = data.get('top_k', 10)
        server_filter = data.get('server_filter')
        min_relevance = data.get('min_relevance', 0.0)
        
        if not query:
            return jsonify({"error": "Missing query"}), 400
        
        # Generate query embedding
        query_embedding = get_embedding(query)
        
        # Build where clause if server filter provided
        where_clause = None
        if server_filter:
            where_clause = {"server": {"$eq": server_filter}}
        
        # Query ChromaDB
        results = tool_collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k * 2,  # Get extra for filtering
            where=where_clause
        )
        
        # Format results
        relevant_tools = []
        for doc_id, metadata, distance in zip(
            results['ids'][0],
            results['metadatas'][0],
            results['distances'][0]
        ):
            relevance_score = 1 - distance
            
            # Filter by minimum relevance
            if relevance_score < min_relevance:
                continue
            
            tool_data = {
                'id': doc_id,
                'server': metadata['server'],
                'tool_name': metadata['tool_name'],
                'description': metadata.get('description', ''),
                'relevance_score': float(relevance_score),
                'distance': float(distance)
            }
            
            # Include input schema if available (for on-demand tool reconstruction)
            if 'input_schema' in metadata:
                tool_data['input_schema'] = metadata['input_schema']
            
            relevant_tools.append(tool_data)
        
        # Sort by relevance and limit
        relevant_tools.sort(key=lambda x: x['relevance_score'], reverse=True)
        relevant_tools = relevant_tools[:top_k]
        
        return jsonify({
            "query": query,
            "count": len(relevant_tools),
            "tools": relevant_tools
        }), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/tools', methods=['GET'])
def list_all_tools():
    """List all indexed tools (optionally filtered by server)"""
    if tool_collection is None:
        return jsonify({"error": "Tool collection not initialized"}), 503
    
    try:
        server_filter = request.args.get('server')
        
        if server_filter:
            results = tool_collection.get(
                where={"server": {"$eq": server_filter}}
            )
        else:
            results = tool_collection.get()
        
        tools = []
        for i, (doc_id, metadata) in enumerate(zip(
            results.get('ids', []),
            results.get('metadatas', [])
        )):
            tools.append({
                'id': doc_id,
                'server': metadata.get('server', ''),
                'tool_name': metadata.get('tool_name', ''),
                'description': metadata.get('description', '')
            })
        
        return jsonify({
            "count": len(tools),
            "tools": tools
        }), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/tool/<path:tool_id>', methods=['GET'])
def get_tool(tool_id: str):
    """Get specific tool by ID"""
    if tool_collection is None:
        return jsonify({"error": "Tool collection not initialized"}), 503
    
    try:
        results = tool_collection.get(ids=[tool_id])
        
        if not results['ids']:
            return jsonify({"error": "Tool not found"}), 404
        
        metadata = results['metadatas'][0]
        document = results['documents'][0]
        
        return jsonify({
            'id': tool_id,
            'server': metadata.get('server', ''),
            'tool_name': metadata.get('tool_name', ''),
            'description': metadata.get('description', ''),
            'indexed_text': document,
            'metadata': metadata
        }), 200
    
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == '__main__':
    import os
    port = int(os.environ.get('MCP_TOOL_RETRIEVAL_PORT', 8002))
    
    print(f"\n{'='*60}")
    print("MCP Tool Retrieval Service Ready!")
    if tool_collection:
        print(f"Total tools indexed: {tool_collection.count()}")
    print(f"Listening on port: {port}")
    print(f"{'='*60}\n")
    
    app.run(host='0.0.0.0', port=port, debug=False)

