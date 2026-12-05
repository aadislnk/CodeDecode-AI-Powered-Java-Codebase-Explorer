# CodeDecode
CodeDecode is an AI-powered Java codebase understanding platform that uses AST parsing to extract code structures, visualize class dependencies, and enable semantic code search. It leverages RAG and LLMs to provide context-aware code explanations with source-level citations.

## Architecture

The React frontend communicates with the Spring Boot REST API. Spring Boot
persists application data and background jobs in PostgreSQL 16 with pgvector.
PostgreSQL `LISTEN`/`NOTIFY` wakes Python workers, which claim jobs safely,
process them, and write results back to PostgreSQL. The database is the source
of truth; notifications are hints, with startup recovery and periodic polling
for reliability. These documents describe the target architecture:

- [Component architecture](./docs/architecture/component-architecture.md)
- [Repository indexing flow](./docs/architecture/repository-indexing-flow.md)
- [AI question-answering flow](./docs/architecture/ai-question-answering-flow.md)
- [Job processing flow](./docs/architecture/job-processing-flow.md)

## Codebase map

Use the [codebase map](./docs/architecture/codebase-map.md) to find each
service's entry point, feature code, API/data layers, configuration and build
commands. The source directories already follow those responsibility
boundaries, so the map documents the existing organization without moving
working modules or changing their imports.
