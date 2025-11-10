#!/usr/bin/env python3
"""
MCP Tool Proxy Server
Intercepts MCP tool listing and filters tools based on query context
using semantic search. Reduces context usage by only including relevant tools.
"""

import asyncio
import json
import os
import re
import sys
import subprocess
import time
from pathlib import Path
from typing import List, Dict, Any, Optional
import requests

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
    MCP_AVAILABLE = True
except ImportError:
    print("MCP not available. Install with: pip install mcp", file=sys.stderr)
    sys.exit(1)

# Try to import client components (optional, for proxying)
try:
    from mcp.client.stdio import stdio_client, StdioServerParameters
    from mcp.client.session import ClientSession
    CLIENT_AVAILABLE = True
except ImportError:
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        CLIENT_AVAILABLE = True
    except ImportError:
        CLIENT_AVAILABLE = False
        ClientSession = None
        StdioServerParameters = None

# Configuration
RETRIEVAL_SERVICE_URL = os.environ.get("MCP_TOOL_RETRIEVAL_URL", "http://localhost:8002")
TOP_K_TOOLS = int(os.environ.get("MCP_TOOL_TOP_K", "15"))  # Default to 15 most relevant tools
MIN_RELEVANCE = float(os.environ.get("MCP_TOOL_MIN_RELEVANCE", "0.3"))  # Minimum relevance score
# CRITICAL: Default to filtering enabled (true) to prevent loading all tools
# Only disable if explicitly set to "false"
filtering_env = os.environ.get("MCP_TOOL_FILTERING", "true")
# Handle empty string, None, or "false" explicitly
if not filtering_env or filtering_env.strip() == "":
    ENABLE_FILTERING = True  # Default to enabled
elif filtering_env.lower() == "false":
    ENABLE_FILTERING = False
else:
    ENABLE_FILTERING = True  # Any other value defaults to enabled

# Initialize server
app = Server("mcp-tool-proxy")

# Cache for tool definitions (server -> tools mapping)
tool_cache: Dict[str, List[Tool]] = {}
server_configs: Dict[str, Dict[str, Any]] = {}

# Active server connections (for on-demand connection management)
# Format: {server_name: {'session': ClientSession, 'last_used': timestamp, 'read': stream, 'write': stream}}
active_connections: Dict[str, Dict[str, Any]] = {}
CONNECTION_TIMEOUT = 60.0  # Keep connections alive for 60 seconds after last use

# Docker services lifecycle management
# Maps tool names/patterns to required Docker services
# Format: {tool_pattern: {'container_patterns': [patterns], 'port': port, 'compose_service': name, 'compose_file': path}}
DOCKER_SERVICE_MAP: Dict[str, Dict[str, Any]] = {
    'brave': {
        'container_patterns': ['brave.*mcp', 'mcp.*brave', 'brave-search', 'brave_search'],
        'port': None,  # Will be determined by docker-gateway
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'context7': {
        'container_patterns': ['context7.*mcp', 'mcp.*context7', 'context7', 'context-7'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'docker': {
        'container_patterns': ['docker.*mcp', 'mcp.*docker', 'docker-gateway'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'duckduckgo': {
        'container_patterns': ['duckduckgo.*mcp', 'mcp.*duckduckgo', 'duck.*duck', 'duckduck-go'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'fetch': {
        'container_patterns': ['fetch.*mcp', 'mcp.*fetch', 'fetch-reference', 'fetch_reference'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'filesystem': {
        'container_patterns': ['filesystem.*mcp', 'mcp.*filesystem', 'file.*system', 'fs.*reference'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'git': {
        'container_patterns': ['git.*mcp', 'mcp.*git', 'git-reference', 'git_reference'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'markdownify': {
        'container_patterns': ['markdownify.*mcp', 'mcp.*markdownify', 'markdownify', 'markdown-ify'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'obsidian': {
        'container_patterns': ['obsidian.*mcp', 'mcp.*obsidian', 'obsidian-mcp', 'obsidian'],
        'port': 27124,
        'health_check': 'http://host.docker.internal:27124/health',
        'compose_service': None,
        'compose_file': None
    },
    'openweather': {
        'container_patterns': ['openweather.*mcp', 'mcp.*openweather', 'open.*weather', 'weather'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'perplexity': {
        'container_patterns': ['perplexity.*mcp', 'mcp.*perplexity', 'perplexity'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'puppeteer': {
        'container_patterns': ['puppeteer.*mcp', 'mcp.*puppeteer', 'puppeteer'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'postman': {
        'container_patterns': ['postman.*mcp', 'mcp.*postman', 'postman'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
    'sequential': {
        'container_patterns': ['sequential.*mcp', 'mcp.*sequential', 'sequential.*thinking', 'sequential-thinking'],
        'port': None,
        'health_check': None,
        'compose_service': None,
        'compose_file': None
    },
}

# Track which Docker services we've started (so we can stop them later)
# Format: {service_key: {'containers': [list], 'started_at': timestamp}}
started_docker_services: Dict[str, Dict[str, Any]] = {}
DOCKER_SERVICE_TIMEOUT = 300.0  # Stop Docker services after 5 minutes of inactivity


def check_docker_container_running(container_name: str) -> bool:
    """Check if a Docker container is running"""
    try:
        result = subprocess.run(
            ['docker', 'ps', '--filter', f'name={container_name}', '--format', '{{.Names}}'],
            capture_output=True,
            text=True,
            timeout=5
        )
        return container_name in result.stdout or any(container_name in line for line in result.stdout.split('\n'))
    except Exception as e:
        print(f"⚠️  Error checking Docker container {container_name}: {e}", file=sys.stderr)
        return False


def find_docker_containers_by_pattern(pattern: str) -> List[str]:
    """Find Docker containers matching a pattern (supports regex)"""
    try:
        result = subprocess.run(
            ['docker', 'ps', '-a', '--format', '{{.Names}}'],
            capture_output=True,
            text=True,
            timeout=5
        )
        containers = [line.strip() for line in result.stdout.split('\n') if line.strip()]
        matching = []
        
        # Try regex first, fallback to substring
        try:
            regex = re.compile(pattern, re.IGNORECASE)
            matching = [c for c in containers if regex.search(c)]
        except re.error:
            # If pattern is not valid regex, use substring matching
            pattern_lower = pattern.lower()
            matching = [c for c in containers if pattern_lower in c.lower()]
        
        return matching
    except Exception as e:
        print(f"⚠️  Error finding Docker containers: {e}", file=sys.stderr)
        return []


def start_docker_service(service_key: str, service_config: Dict[str, Any]) -> bool:
    """Start a Docker service (container or compose service)"""
    try:
        # Try docker-compose first if specified
        compose_service = service_config.get('compose_service')
        compose_file = service_config.get('compose_file')
        
        if compose_service and compose_file:
            print(f"🚀 Starting Docker Compose service '{compose_service}'...", file=sys.stderr)
            cmd = ['docker', 'compose', '-f', compose_file, 'up', '-d', compose_service]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if result.returncode == 0:
                print(f"✅ Started Docker Compose service '{compose_service}'", file=sys.stderr)
                started_docker_services[service_key] = {
                    'compose_service': compose_service,
                    'compose_file': compose_file,
                    'started_at': time.time(),
                    'last_used': time.time()
                }
                return True
            else:
                print(f"⚠️  Failed to start compose service: {result.stderr}", file=sys.stderr)
        
        # Try container patterns
        container_patterns = service_config.get('container_patterns', [])
        started_containers = []
        
        for pattern in container_patterns:
            # Find containers matching the pattern
            matching_containers = find_docker_containers_by_pattern(pattern)
            
            if not matching_containers:
                continue
            
            for container_name in matching_containers:
                # Check if already running
                if check_docker_container_running(container_name):
                    print(f"✅ Docker container '{container_name}' is already running", file=sys.stderr)
                    if container_name not in started_containers:
                        started_containers.append(container_name)
                    continue
                
                # Start the container
                print(f"🚀 Starting Docker container '{container_name}'...", file=sys.stderr)
                result = subprocess.run(
                    ['docker', 'start', container_name],
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                
                if result.returncode == 0:
                    print(f"✅ Started Docker container '{container_name}'", file=sys.stderr)
                    if container_name not in started_containers:
                        started_containers.append(container_name)
                else:
                    print(f"⚠️  Failed to start '{container_name}': {result.stderr}", file=sys.stderr)
        
        if started_containers:
            started_docker_services[service_key] = {
                'containers': started_containers,
                'started_at': time.time(),
                'last_used': time.time()
            }
            return True
        
        # If no containers found, log a helpful message
        print(f"⚠️  Could not find Docker containers matching patterns: {container_patterns}", file=sys.stderr)
        print(f"💡 Available containers:", file=sys.stderr)
        try:
            result = subprocess.run(
                ['docker', 'ps', '-a', '--format', '{{.Names}}'],
                capture_output=True,
                text=True,
                timeout=5
            )
            for line in result.stdout.split('\n'):
                if line.strip():
                    print(f"   - {line.strip()}", file=sys.stderr)
        except:
            pass
        
        return False
    except Exception as e:
        print(f"⚠️  Error starting Docker service {service_key}: {e}", file=sys.stderr)
        return False


def stop_docker_service(service_key: str) -> bool:
    """Stop a Docker service that we started"""
    if service_key not in started_docker_services:
        return False
    
    try:
        service_info = started_docker_services[service_key]
        
        # Stop docker-compose service if that's what we started
        if 'compose_service' in service_info:
            compose_service = service_info['compose_service']
            compose_file = service_info.get('compose_file')
            if compose_file:
                print(f"🛑 Stopping Docker Compose service '{compose_service}'...", file=sys.stderr)
                cmd = ['docker', 'compose', '-f', compose_file, 'stop', compose_service]
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                if result.returncode == 0:
                    print(f"✅ Stopped Docker Compose service '{compose_service}'", file=sys.stderr)
                else:
                    print(f"⚠️  Failed to stop compose service: {result.stderr}", file=sys.stderr)
        
        # Stop containers
        containers = service_info.get('containers', [])
        for container_name in containers:
            if check_docker_container_running(container_name):
                print(f"🛑 Stopping Docker container '{container_name}'...", file=sys.stderr)
                result = subprocess.run(
                    ['docker', 'stop', container_name],
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                if result.returncode == 0:
                    print(f"✅ Stopped Docker container '{container_name}'", file=sys.stderr)
                else:
                    print(f"⚠️  Failed to stop '{container_name}': {result.stderr}", file=sys.stderr)
        
        del started_docker_services[service_key]
        return True
    except Exception as e:
        print(f"⚠️  Error stopping Docker service {service_key}: {e}", file=sys.stderr)
        return False


def get_required_docker_service(tool_name: str) -> Optional[Dict[str, Any]]:
    """Determine which Docker service is required for a tool"""
    tool_lower = tool_name.lower()
    
    # Check for exact matches first (service key in tool name)
    for service_key, service_config in DOCKER_SERVICE_MAP.items():
        if service_key.lower() in tool_lower:
            return service_config
    
    # Check for specific patterns in tool name
    service_patterns = {
        'brave': ['brave', 'brave_search', 'brave-search'],
        'context7': ['context7', 'context-7', 'context_7'],
        'docker': ['docker', 'docker_gateway', 'docker-gateway'],
        'duckduckgo': ['duckduckgo', 'duck_duck_go', 'duck-duck-go', 'ddg'],
        'fetch': ['fetch'],
        'filesystem': ['filesystem', 'file_system', 'fs'],
        'git': ['git'],
        'markdownify': ['markdownify', 'markdown_ify'],
        'obsidian': ['obsidian'],
        'openweather': ['openweather', 'open_weather', 'weather'],
        'perplexity': ['perplexity'],
        'puppeteer': ['puppeteer'],
        'postman': ['postman'],
        'sequential': ['sequential', 'sequential_thinking', 'sequential-thinking'],
    }
    
    for service_key, patterns in service_patterns.items():
        if any(pattern in tool_lower for pattern in patterns):
            return DOCKER_SERVICE_MAP.get(service_key)
    
    return None


async def ensure_docker_service_available(tool_name: str) -> bool:
    """Ensure the required Docker service is running for a tool"""
    service_config = get_required_docker_service(tool_name)
    if not service_config:
        return True  # No Docker service required for this tool
    
    service_key = next((k for k, v in DOCKER_SERVICE_MAP.items() if v == service_config), 'unknown')
    
    # Check if we've started this service
    if service_key in started_docker_services:
        started_docker_services[service_key]['last_used'] = time.time()
        return True
    
    # Check if containers are already running
    container_patterns = service_config.get('container_patterns', [])
    all_running = True
    
    if container_patterns:
        found_running = False
        for pattern in container_patterns:
            matching = find_docker_containers_by_pattern(pattern)
            if matching and any(check_docker_container_running(c) for c in matching):
                found_running = True
                break
        all_running = found_running
    
    if all_running:
        # Service is already running (we didn't start it)
        return True
    
    # Start the service
    return start_docker_service(service_key, service_config)


async def cleanup_unused_docker_services():
    """Stop Docker services that haven't been used recently"""
    current_time = time.time()
    services_to_stop = []
    
    for service_key, service_info in started_docker_services.items():
        last_used = service_info.get('last_used', service_info.get('started_at', 0))
        if current_time - last_used > DOCKER_SERVICE_TIMEOUT:
            services_to_stop.append(service_key)
    
    for service_key in services_to_stop:
        stop_docker_service(service_key)


def load_server_configs():
    """Load MCP server configurations - exclude proxy itself to prevent recursion"""
    global server_configs
    
    config_paths = [
        os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json"),
        os.path.expanduser("~/.config/claude/claude_desktop_config.json"),
        "claude_desktop_config_with_obsidian.json"
    ]
    
    for config_path in config_paths:
        if Path(config_path).exists():
            with open(config_path, 'r') as f:
                config = json.load(f)
                all_servers = config.get('mcpServers', {})

                # Exclude proxy itself to prevent recursion/infinite loops
                server_configs = {}

                # First, add servers from mcpServers section (excluding proxy)
                for k, v in all_servers.items():
                    if k == "mcp-tool-proxy":
                        continue  # Skip proxy itself
                    elif not k.startswith("_"):  # Skip underscore-prefixed keys (they're metadata)
                        server_configs[k] = v

                # Also check for backup servers at the top level (_original_servers_backup)
                # These are used when docker-gateway and other servers are proxied
                backup_servers = config.get('_original_servers_backup', {})
                if isinstance(backup_servers, dict):
                    for k, v in backup_servers.items():
                        if k != "mcp-tool-proxy":
                            server_configs[k] = v

                if server_configs:
                    print(f"📋 Loaded {len(server_configs)} server configs: {list(server_configs.keys())}", file=sys.stderr)
                    return True
    
    return False


async def get_tools_from_server(server_name: str, server_config: Dict[str, Any]) -> List[Tool]:
    """Get tools from an MCP server - with caching to prevent memory issues"""
    # Check cache first - CRITICAL for memory management
    if server_name in tool_cache:
        return tool_cache[server_name]
    
    tools = []
    
    try:
        command = server_config.get('command')
        args = server_config.get('args', [])
        env = server_config.get('env', {})
        
        if not command:
            return []
        
        # Skip proxy itself to prevent recursion
        if server_name == "mcp-tool-proxy":
            return []
        
        # Create server parameters
        if StdioServerParameters:
            server_params = StdioServerParameters(
                command=command,
                args=args,
                env=env
            )
        else:
            server_params = {
                'command': command,
                'args': args,
                'env': env
            }
        
        # Connect and list tools with timeout to prevent hanging
        if ClientSession and CLIENT_AVAILABLE:
            try:
                # Use asyncio.wait_for for timeout (compatible with Python 3.8+)
                async with stdio_client(server_params) as (read, write):
                    async with ClientSession(read, write) as session:
                        await asyncio.wait_for(session.initialize(), timeout=10.0)
                        tools_result = await asyncio.wait_for(session.list_tools(), timeout=10.0)
                        tools = tools_result.tools if hasattr(tools_result, 'tools') else tools_result
            except asyncio.TimeoutError:
                print(f"⚠️  Timeout connecting to {server_name}", file=sys.stderr)
                tools = []
        else:
            print(f"⚠️  MCP client not available, cannot enumerate tools from {server_name}", file=sys.stderr)
            tools = []
        
        # Cache tools - this prevents reloading on every call
        tool_cache[server_name] = tools
        print(f"✅ Cached {len(tools)} tools from {server_name}", file=sys.stderr)
    
    except Exception as e:
        print(f"Error getting tools from {server_name}: {e}", file=sys.stderr)
        # Cache empty list to prevent retrying on every call
        tool_cache[server_name] = []
    
    return tools


def query_relevant_tools(query: str, top_k: int = TOP_K_TOOLS) -> List[Dict[str, Any]]:
    """Query retrieval service for relevant tools"""
    try:
        print(f"🔍 Calling retrieval service: {RETRIEVAL_SERVICE_URL}/query with query='{query}', top_k={top_k}, min_relevance={MIN_RELEVANCE}", file=sys.stderr)
        response = requests.post(
            f"{RETRIEVAL_SERVICE_URL}/query",
            json={
                'query': query,
                'top_k': top_k,
                'min_relevance': MIN_RELEVANCE
            },
            timeout=5
        )
        response.raise_for_status()
        data = response.json()
        tools = data.get('tools', [])
        print(f"✅ Retrieval service returned {len(tools)} tools", file=sys.stderr)
        return tools
    except requests.exceptions.ConnectionError as e:
        print(f"❌ CRITICAL: Cannot connect to retrieval service at {RETRIEVAL_SERVICE_URL}: {e}", file=sys.stderr)
        print(f"❌ Returning EMPTY list instead of all tools to prevent context bloat!", file=sys.stderr)
        return []  # Return empty instead of all tools
    except Exception as e:
        print(f"❌ Error querying tool retrieval service: {e}", file=sys.stderr)
        print(f"❌ Returning EMPTY list instead of all tools to prevent context bloat!", file=sys.stderr)
        return []  # Return empty instead of all tools


def extract_query_from_context() -> Optional[str]:
    """
    Extract query context from environment or recent messages.
    This helps the retrieval service find relevant tools.
    """
    # Try to get query from environment (set by Claude Desktop/Cursor)
    query = os.environ.get("MCP_QUERY_CONTEXT")
    if query:
        return query
    
    # Note: In the future, we could extract context from recent messages
    # For now, return None to use generic query
    # The generic query will still return relevant tools via semantic search
    return None


@app.list_tools()
async def list_tools() -> List[Tool]:
    """
    List available tools - ON-DEMAND: Uses indexed tools only, no server connections!
    This prevents starting servers unnecessarily.
    """
    # CRITICAL: Declare global ENABLE_FILTERING FIRST before any use
    global ENABLE_FILTERING

    # Load server configs (just for reference, not to connect)
    if not server_configs:
        if not load_server_configs():
            return []

    # Debug: Log filtering status
    filtering_env_val = os.environ.get("MCP_TOOL_FILTERING", "NOT SET")
    print(f"🔍 DEBUG: ENABLE_FILTERING={ENABLE_FILTERING} (env='{filtering_env_val}'), TOP_K_TOOLS={TOP_K_TOOLS}, MIN_RELEVANCE={MIN_RELEVANCE}", file=sys.stderr)
    print(f"🔍 DEBUG: RETRIEVAL_SERVICE_URL={RETRIEVAL_SERVICE_URL}", file=sys.stderr)

    # Check if filtering is enabled
    # CRITICAL: Force filtering enabled as safety measure to prevent loading all 100+ tools
    if not ENABLE_FILTERING:
        # Log warning but force filtering enabled
        print(f"⚠️  WARNING: ENABLE_FILTERING was False, but forcing filtering enabled for safety!", file=sys.stderr)
        ENABLE_FILTERING = True  # Force enable as safety measure
    
    # Always use filtering path (ENABLE_FILTERING is now guaranteed to be True)
    # IMPORTANT: Default to using retrieval service with a generic query
    # This prevents loading all 99 tools into memory
    query_context = extract_query_from_context()
    
    if not query_context:
        # No specific context - use retrieval service with generic query
        query_context = "general purpose tools"
        print(f"🔍 No specific context, using generic query for top-{TOP_K_TOOLS} tools", file=sys.stderr)
    
    top_k = TOP_K_TOOLS
    print(f"✅ Filtering ENABLED: query='{query_context}', top_k={top_k}, min_relevance={MIN_RELEVANCE}", file=sys.stderr)
    
    # Query for relevant tools using retrieval service (NO SERVER CONNECTIONS!)
    print(f"🔍 Querying retrieval service: URL={RETRIEVAL_SERVICE_URL}, query='{query_context}', top_k={top_k}", file=sys.stderr)
    relevant_tools_data = query_relevant_tools(query_context, top_k=top_k)
    
    print(f"🔍 Retrieval service returned {len(relevant_tools_data) if relevant_tools_data else 0} tools", file=sys.stderr)
    
    if not relevant_tools_data:
        # If retrieval fails, return empty list instead of loading all tools
        print(f"⚠️  Retrieval service failed, returning empty tool list", file=sys.stderr)
        return []
    
    # Reconstruct Tool objects from indexed metadata (NO SERVER CONNECTION!)
    reconstructed_tools = []
    for tool_data in relevant_tools_data:
        tool_name = tool_data.get('tool_name')
        description = tool_data.get('description', '')
        input_schema_str = tool_data.get('input_schema')

        # Reconstruct input schema if available
        input_schema = None
        if input_schema_str:
            try:
                input_schema = json.loads(input_schema_str)
            except (json.JSONDecodeError, TypeError):
                pass

        # Create Tool object from indexed data
        tool = Tool(
            name=tool_name,
            description=description,
            inputSchema=input_schema
        )
        reconstructed_tools.append(tool)

    print(f"✅ FINAL RESULT: Returning {len(reconstructed_tools)} tools from index (query: '{query_context[:50]}...') - NO servers started!", file=sys.stderr)
    print(f"   Tools returned: {[t.name for t in reconstructed_tools]}", file=sys.stderr)

    return reconstructed_tools


async def get_or_create_server_connection(server_name: str, server_config: Dict[str, Any]) -> Optional[Any]:
    """
    Get or create a server connection - ON-DEMAND connection management.
    Connections are kept alive for CONNECTION_TIMEOUT seconds after last use.
    Returns a tuple (session, read, write) for the connection.
    """
    import time
    
    # Check if we have an active connection
    if server_name in active_connections:
        conn_info = active_connections[server_name]
        last_used = conn_info.get('last_used', 0)
        
        # Check if connection is still valid (not timed out)
        if time.time() - last_used < CONNECTION_TIMEOUT:
            conn_info['last_used'] = time.time()
            return conn_info  # Return connection info dict
        else:
            # Connection timed out, clean it up
            try:
                # Close old connection
                if 'stdio_conn' in conn_info:
                    try:
                        await conn_info['stdio_conn'].__aexit__(None, None, None)
                    except:
                        pass
            except:
                pass
            del active_connections[server_name]
            
            # Also cleanup Docker services if this was the last connection
            await cleanup_unused_docker_services()
    
    # Create new connection
    command = server_config.get('command')
    args = server_config.get('args', [])
    env = server_config.get('env', {})
    
    if not command:
        return None
    
    if server_name == "mcp-tool-proxy":
        return None  # Skip proxy itself
    
    try:
        if StdioServerParameters and ClientSession and CLIENT_AVAILABLE:
            server_params = StdioServerParameters(
                command=command,
                args=args,
                env=env
            )
            
            # Create connection using context manager
            stdio_conn = stdio_client(server_params)
            read, write = await stdio_conn.__aenter__()
            session = ClientSession(read, write)
            await session.__aenter__()
            await asyncio.wait_for(session.initialize(), timeout=10.0)
            
            # Store connection info
            conn_info = {
                'session': session,
                'last_used': time.time(),
                'read': read,
                'write': write,
                'stdio_conn': stdio_conn
            }
            active_connections[server_name] = conn_info
            
            print(f"🚀 Started server '{server_name}' on-demand", file=sys.stderr)
            return conn_info
    except Exception as e:
        print(f"⚠️  Error creating connection to {server_name}: {e}", file=sys.stderr)
        return None
    
    return None


@app.call_tool()
async def call_tool(name: str, arguments: dict) -> List[TextContent]:
    """
    Proxy tool calls to appropriate MCP server - ON-DEMAND: 
    Only starts the server when the tool is actually called!
    """
    
    # Load server configs if not loaded
    if not server_configs:
        if not load_server_configs():
            return [TextContent(
                type="text",
                text=f"❌ No server configurations found"
            )]
    
    # Find which server has this tool by querying the index (NO SERVER CONNECTION!)
    target_server = None
    target_config = None
    
    # Query index to find which server has this tool
    try:
        # First, try direct lookup by tool ID format: "server::tool_name"
        if '::' in name:
            # Tool name includes server prefix, extract it
            parts = name.split('::', 1)
            if len(parts) == 2:
                server_prefix, tool_name_only = parts
                # Try to find server matching the prefix
                for server_name in server_configs.keys():
                    if server_name == server_prefix or server_name.replace('-', '_') == server_prefix.replace('-', '_'):
                        target_server = server_name
                        target_config = server_configs[server_name]
                        name = tool_name_only  # Use just the tool name for the actual call
                        print(f"✅ Found tool '{name}' on server '{target_server}' (from prefix)", file=sys.stderr)
                        break
        
        # If not found via prefix, query retrieval service
        if not target_server:
            response = requests.post(
                f"{RETRIEVAL_SERVICE_URL}/query",
                json={
                    'query': name,  # Use tool name as query
                    'top_k': 20,  # Get more results for better matching
                    'min_relevance': 0.0
                },
                timeout=2
            )
            if response.status_code == 200:
                data = response.json()
                # Try exact match first
                for tool_data in data.get('tools', []):
                    tool_name = tool_data.get('tool_name', '')
                    # Match exact name or name with/without underscores
                    if (tool_name == name or 
                        tool_name.replace('_', '') == name.replace('_', '') or
                        tool_name.lower() == name.lower()):
                        target_server = tool_data.get('server')
                        if target_server and target_server in server_configs:
                            target_config = server_configs[target_server]
                            print(f"✅ Found tool '{name}' on server '{target_server}'", file=sys.stderr)
                            break
                
                # If not found, try fuzzy match (tool name contains query or vice versa)
                if not target_server:
                    for tool_data in data.get('tools', []):
                        tool_name = tool_data.get('tool_name', '').lower()
                        name_lower = name.lower()
                        if name_lower in tool_name or tool_name in name_lower:
                            target_server = tool_data.get('server')
                            if target_server and target_server in server_configs:
                                target_config = server_configs[target_server]
                                print(f"✅ Found tool '{name}' (fuzzy match: '{tool_data.get('tool_name')}') on server '{target_server}'", file=sys.stderr)
                                break
    except Exception as e:
        print(f"⚠️  Error querying index for tool '{name}': {e}", file=sys.stderr)
    
    # Fallback: if not found in index, try to find by checking server configs
    # (but this should rarely happen if indexing is up to date)
    if not target_server:
        # Try to find server by tool name pattern (last resort)
        for server_name, server_config in server_configs.items():
            if server_name == "mcp-tool-proxy":
                continue
            # We can't check without connecting, so just try the first likely server
            # This is a fallback - ideally the index should have this
            target_server = server_name
            target_config = server_config
            break
    
    if not target_server or not target_config:
        return [TextContent(
            type="text",
            text=f"❌ Tool '{name}' not found in any configured MCP server. The tool may need to be re-indexed."
        )]
    
    # Ensure required Docker services are running (ON-DEMAND!)
    docker_service_available = await ensure_docker_service_available(name)
    if not docker_service_available:
        return [TextContent(
            type="text",
            text=f"❌ Could not start required Docker service for tool '{name}'. Please check Docker and ensure the required containers are available."
        )]
    
    # Get or create connection to the server (ON-DEMAND!)
    conn_info = await get_or_create_server_connection(target_server, target_config)
    
    if not conn_info:
        return [TextContent(
            type="text",
            text=f"❌ Could not connect to server '{target_server}' for tool '{name}'. The server may not be accessible."
        )]
    
    # Call the tool using the existing connection
    session = conn_info['session']
    try:
        result = await asyncio.wait_for(session.call_tool(name, arguments), timeout=30.0)
        return result.content if hasattr(result, 'content') else result
    
    except asyncio.TimeoutError:
        return [TextContent(
            type="text",
            text=f"❌ Timeout calling tool '{name}' on server '{target_server}'. The server may be unresponsive or not running."
        )]
    except ConnectionError as e:
        return [TextContent(
            type="text",
            text=f"❌ Connection error calling tool '{name}' on server '{target_server}': {str(e)}\n\n💡 Make sure the MCP server is running and accessible."
        )]
    except Exception as e:
        error_msg = str(e)
        # Provide more helpful error messages for common issues
        if "Connection refused" in error_msg or "Failed to establish" in error_msg:
            # Check if this is an Obsidian server connection issue
            if "host.docker.internal" in error_msg and "27124" in error_msg:
                return [TextContent(
                    type="text",
                    text=f"❌ Cannot connect to Obsidian MCP server for tool '{name}': {error_msg}\n\n💡 The Obsidian MCP server is not running or not accessible.\n\nTo fix this:\n1. Start the Obsidian MCP server (it should be running on host.docker.internal:27124)\n2. Check if the Obsidian server is configured correctly in docker-gateway\n3. Verify Docker networking allows access to host.docker.internal\n\nNote: The docker-gateway server is running, but it cannot connect to the Obsidian MCP server backend."
                )]
            return [TextContent(
                type="text",
                text=f"❌ Cannot connect to server '{target_server}' for tool '{name}': {error_msg}\n\n💡 The MCP server may not be running. Please check:\n1. Is the server process running?\n2. Is the server accessible at the configured address?\n3. For HTTP/SSE servers, ensure the server is listening on the correct port."
            )]
        return [TextContent(
            type="text",
            text=f"❌ Error calling tool '{name}' on server '{target_server}': {error_msg}"
        )]


async def main():
    """Run the MCP proxy server"""
    try:
        print(f"🚀 MCP Tool Proxy Server starting...", file=sys.stderr)
        print(f"   Retrieval Service: {RETRIEVAL_SERVICE_URL}", file=sys.stderr)
        print(f"   Top-K Tools: {TOP_K_TOOLS}", file=sys.stderr)
        print(f"   Filtering: {'Enabled' if ENABLE_FILTERING else 'Disabled'}", file=sys.stderr)
        
        # Test retrieval service connection
        try:
            import requests
            response = requests.get(f"{RETRIEVAL_SERVICE_URL}/health", timeout=2)
            if response.status_code == 200:
                print(f"   ✅ Retrieval service connected", file=sys.stderr)
            else:
                print(f"   ⚠️  Retrieval service returned status {response.status_code}", file=sys.stderr)
        except Exception as e:
            print(f"   ⚠️  Could not connect to retrieval service: {e}", file=sys.stderr)
            print(f"   💡 Make sure the service is running: MCP_TOOL_RETRIEVAL_PORT=8003 python mcp_tool_retrieval_service.py", file=sys.stderr)
        
        # Load server configs
        if load_server_configs():
            print(f"   ✅ Loaded {len(server_configs)} server configurations", file=sys.stderr)
        else:
            print(f"   ⚠️  Could not load server configurations", file=sys.stderr)
        
        # Start background task to cleanup unused Docker services
        async def cleanup_task():
            while True:
                await asyncio.sleep(60)  # Check every minute
                await cleanup_unused_docker_services()
        
        cleanup_task_handle = asyncio.create_task(cleanup_task())
        
        try:
            async with stdio_server() as (read_stream, write_stream):
                await app.run(
                    read_stream,
                    write_stream,
                    app.create_initialization_options()
                )
        finally:
            # Cleanup all Docker services we started on shutdown
            cleanup_task_handle.cancel()
            for service_key in list(started_docker_services.keys()):
                stop_docker_service(service_key)
    except Exception as e:
        print(f"❌ Fatal error in proxy: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())

