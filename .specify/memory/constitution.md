<!--
Sync Impact Report:
- Version change: N/A → 1.0.0 (initial constitution)
- Modified principles: N/A (new file)
- Added sections: Core Principles, Service Architecture, Development Workflow
- Removed sections: N/A
- Templates requiring updates:
  ✅ plan-template.md (Constitution Check section exists)
  ✅ spec-template.md (no direct constitution references, but aligns with principles)
  ✅ tasks-template.md (no direct constitution references, but aligns with principles)
  ⚠ pending: Review command files in .cursor/commands/ for outdated references
- Follow-up TODOs: None
-->

# Docker_RAG Constitution

## Core Principles

### I. Service-Oriented Architecture

The system MUST be decomposed into independent, composable services:
- **Tool Indexer** (`mcp_tool_indexer.py`): Enumerates and indexes MCP tools into ChromaDB
- **Retrieval Service** (`mcp_tool_retrieval_service.py`): HTTP service providing semantic search (port 8002)
- **Tool Proxy** (`mcp_tool_proxy.py`): MCP proxy that filters tools based on query context

Each service MUST be independently testable, deployable, and documented. Services communicate via well-defined interfaces (HTTP APIs, MCP protocol).

**Rationale**: Enables independent development, testing, and scaling of components. Supports the RAG filtering pipeline architecture.

### II. Token Efficiency (NON-NEGOTIABLE)

The system MUST reduce context token usage by at least 80% compared to exposing all MCP tools directly.

- Target: Filter from 94 tools (~68k tokens) to ~15 tools (~10k tokens)
- Semantic search MUST retrieve only top-k most relevant tools per query
- Relevance threshold MUST be configurable (default: 0.3)
- Filtering MUST be enabled by default and configurable via environment variables

**Rationale**: Primary project goal is reducing context consumption in Claude conversations. Token efficiency directly impacts cost and performance.

### III. Test-First Development

TDD mandatory for all new features and critical paths:
- Tests written → User approved → Tests fail → Then implement
- Red-Green-Refactor cycle strictly enforced
- Integration tests REQUIRED for: Tool indexing workflows, Retrieval service endpoints, Proxy filtering logic, Inter-service communication

**Rationale**: Ensures reliability of the RAG filtering pipeline and prevents regressions in token efficiency.

### IV. Embedding Model Consistency

The system MUST use a single, consistent embedding model across all components:
- Model: `all-MiniLM-L6-v2` (sentence-transformers)
- ChromaDB collection: `mcp_tools`
- Embeddings MUST be generated consistently for tool descriptions, names, and input schemas

**Rationale**: Consistency ensures accurate semantic search results. Model changes require full re-indexing.

### V. Observability & Debugging

All services MUST provide structured logging and health check endpoints:
- Retrieval service: `/health`, `/stats`, `/tools` endpoints
- Proxy: Log tool filtering decisions with relevance scores
- Indexer: Log indexing progress and tool counts
- Error handling MUST surface actionable diagnostics

**Rationale**: RAG systems require visibility into retrieval quality and filtering decisions for debugging and optimization.

## Service Architecture

### Technology Stack

- **Language**: Python 3.8+
- **Dependencies**: MCP library, ChromaDB, sentence-transformers, Flask
- **Storage**: ChromaDB (local `chroma_db/` directory)
- **Embeddings**: `all-MiniLM-L6-v2` via sentence-transformers
- **API Protocol**: HTTP REST (retrieval service), MCP protocol (proxy)

### Performance Standards

- Retrieval service response time: <200ms p95 for semantic search queries
- Proxy filtering overhead: <50ms per request
- Indexing: Must handle 100+ tools without timeout
- Memory: Embedding model must load efficiently (<500MB)

### Integration Requirements

- Services MUST integrate with existing RAG infrastructure (shared ChromaDB, embedding model)
- Proxy MUST be compatible with Claude Desktop MCP configuration
- Indexer MUST support Docker Gateway and other MCP servers

## Development Workflow

### Code Review Requirements

- All PRs MUST verify constitution compliance
- Token efficiency impact MUST be documented for filtering changes
- Service interface changes REQUIRE integration test updates
- Constitution violations MUST be justified in Complexity Tracking section

### Testing Gates

- Unit tests for service logic (indexing, retrieval, filtering)
- Integration tests for service communication
- Contract tests for HTTP endpoints
- Manual validation via `query_tools.sh` and retrieval service endpoints

### Documentation Standards

- README MUST include quick start, architecture diagram, and results metrics
- Service-specific guides (e.g., `MCP_TOOL_RAG_GUIDE.md`) for detailed usage
- Code MUST include docstrings for public functions and classes
- Configuration options MUST be documented with defaults and rationale

## Governance

This constitution supersedes all other development practices. Amendments require:

1. **Documentation**: Update this file with version bump and rationale
2. **Sync Check**: Update dependent templates (plan, spec, tasks) and command files
3. **Validation**: Ensure no remaining placeholder tokens or inconsistencies
4. **Communication**: Summary of changes and impact on existing work

All PRs and reviews MUST verify compliance with these principles. Complexity beyond these principles MUST be justified in implementation plans with simpler alternatives considered and rejected.

**Version**: 1.0.0 | **Ratified**: 2025-01-27 | **Last Amended**: 2025-01-27
