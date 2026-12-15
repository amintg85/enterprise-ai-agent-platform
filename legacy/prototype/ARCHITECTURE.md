# Architecture

```mermaid
flowchart LR
  UI[Operations Console\nvanilla JS] --> API[Python HTTP API]
  API --> Engine[AgentEngine\ndeterministic tools]
  API --> DB[(SQLite)]
  Engine --> Trace[Execution trace]
  API --> Audit[Audit events]
  Trace --> DB
  Audit --> DB
```

The API is intentionally small and explicit: workflow definitions are read from SQLite, the engine executes only allow-listed steps, and every successful run stores both output and step-level trace. The provider boundary is the `execute` function; a production adapter can call an LLM provider while preserving the same trace and audit contract.
