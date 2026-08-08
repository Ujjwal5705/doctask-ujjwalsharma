# TASK.md

How this repository is organized and how to work in it — written the way
the brief's "How to Work on This" section suggests, for anyone (human or
AI assistant) picking this project up.

## What this is

A vendor-contract-management agentic system: ingest contracts, amendments,
and invoices in mixed formats; extract structured facts with citations to
the exact source chunk; detect disagreements across documents; run a
compliance playbook; assemble a per-vendor register; stay alive as new
documents land in a watched folder; gate every material change behind
human review; expose the whole thing over both REST and MCP.

Built for SuperDocs' Round 2 engineering task (see the task document in
this repo, if included, or the original PDF for full requirements).

# Repository Layout

Here is the directory structure and organization of the repository:

- **`backend/`**: Backend application directory.
  - **`app/`**: Main application code.
    - **`api/`**: REST endpoints (upload, runs, review, deliverable).
    - **`core/`**: Configuration, DB session setup.
    - **`graph/`**: LangGraph state, nodes, graph construction.
    - **`mcp/`**: MCP server exposing the same operations as tools.
    - **`models/`**: SQLAlchemy models.
    - **`services/`**: Business logic (extraction, reconciliation, compliance, deliverable generation, embeddings, watcher, cost tracking).
  - **`tests/`**: pytest suite, no live API key required.
  - **`scripts/`**: One-off DB init script.
- **`frontend/`**: React review console (Vite).
- **`data/`**: Data directory.
  - **`sample_docs/`**: Test documents used throughout development.
  - **`watched_inbox/`**: Drop files here for automatic pickup.
- **`docker-compose.yml`**: Postgres + pgvector configuration.
- **`setup.sh`**: One-command bootstrap script.

## Core design principle

Business logic lives in `app/services/`, used identically by the REST
API, the MCP server, and the filesystem watcher. None of those three
surfaces contain their own copy of extraction/reconciliation/compliance
logic — they're thin triggers around the same LangGraph graph
(`app/graph/build.py`). This is why the `/api/upload` bug (see
PROGRESS.md #6) was worth fixing at the entry-point level rather than
patching each caller separately: one graph, three doors in.

## Working conventions used while building this

- **Configuration over code.** The compliance playbook
  (`app/services/playbook.py`) is a list of dicts, not branching logic —
  adding a rule means adding an entry, not touching a function.
- **Every claim traces to a source.** Facts, findings, and register
  entries all carry `source_document_id`/`source_chunk_id` back to the
  exact chunk they came from.
- **Proof over assertion.** Where the brief asks for something to be
  provably true (idempotent updates, unaffected-parts-unchanged,
  concurrent-safety), there's either a `content_hash` check or an
  automated test backing the claim — see PROGRESS.md's testing notes.
- **Fresh eyes on verification.** Bugs in this project were consistently
  found by actually running the live system end-to-end (curl sequences,
  the React UI) rather than only trusting code review — see PROGRESS.md
  bug list, several of which were only visible once real requests hit
  real state.

## Running it

See README.md for the one-command setup (`./setup.sh`) and test
instructions (`pytest tests/ -v`, no API key needed).

## If you're an AI assistant picking this up

Read PROGRESS.md first — it has the accumulated context on what's been
tried, what broke, and why certain design choices were made. Don't
re-litigate decisions already logged there without a concrete reason;
do flag anything that looks wrong so it can be checked against real
behavior, not just re-reasoned about in the abstract.
