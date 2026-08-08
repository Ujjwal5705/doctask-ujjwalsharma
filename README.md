# Vendor Contract Register Agent

Built for the SuperDocs engineering task. An agentic system that owns a pile of
vendor documents (contracts, amendments, invoices) end to end: understands them,
checks them against a compliance playbook, stays alive as new documents arrive,
and gates every material change behind human review.

## What it accepts

**Formats:** `.txt`, `.md`, `.pdf`, `.docx`
**Domain:** vendor contract management — contracts, amendments, and invoices.
Documents are classified automatically; no manual tagging needed.

## Quickstart

```bash
git clone <this-repo>
cd doctask-<yourname>
./setup.sh
# add your Groq API key to backend/.env (GROQ_API_KEY=...)
cd backend && source .venv/bin/activate
uvicorn app.main:app --reload
```

Visit `http://localhost:8000/health`.

## Try it

```bash
curl -X POST http://localhost:8000/api/upload -F "file=@../data/sample_docs/acme_contract.txt"
```

Or drop a file into `data/watched_inbox/` — the system picks it up automatically
within a couple of seconds.

## Running tests (no API key required)

```bash
docker exec -it doctask_postgres psql -U doctask -d doctask -c "CREATE DATABASE doctask_test;"
docker exec -it doctask_postgres psql -U doctask -d doctask_test -c "CREATE EXTENSION IF NOT EXISTS vector;"
cd backend && pytest tests/ -v
```

Tests use a deterministic fake LLM (`USE_FAKE_LLM=true`, set automatically by
`conftest.py`) — zero cost, zero network calls. They cover: prompt-injection
detection, idempotent deduplication under a concurrent race, and kill/resume
via LangGraph's checkpointer.

## Architecture

[See ARCHITECTURE.md / architecture diagram]

Short version: FastAPI + LangGraph (Postgres-checkpointed) + PostgreSQL/pgvector
+ Groq (llama-3.3-70b-versatile) for classification/extraction. Every stage
transition is logged to `stage_events`; every LLM call is cost-tracked in
`cost_events`; every human-gated decision lives in `review_items`.

## MCP server (machine interface)

```bash
cd backend
mcp dev app/mcp/server.py
```

Exposes: `upload_document`, `list_pending_reviews`, `approve_item`,
`reject_item`, `export_register`, `get_run_cost`.

## Design decisions & assumptions (logged as we built)

- **Domain:** vendor contracts + amendments + invoices (assigned choice).
- **LLM:** Groq / llama-3.3-70b-versatile, chosen for free-tier availability
  and speed; swappable via `.env`.
- **Conflict detection** is deliberately conservative: a later document's
  value for a comparable key always gets surfaced as a conflict against the
  first-seen value, never silently assumed to supersede it — even for
  amendments that are *supposed* to change terms. A human confirms that's
  what's happening. This trades convenience for the brief's "never silently
  resolved" requirement.
- **Deliverable field-level gating:** if a key has *any* unresolved conflict
  for a vendor, that key is omitted from the register entirely — not just the
  specific conflicting fact rows — so the register never shows a value that
  contradicts a conflict sitting in the same response.
- **Idempotent updates:** `DeliverableVersion` only creates a new version row
  when the content hash actually changes; a re-run with no net effect is a
  no-op, proven in Part 6/7 testing.

## Known limitations (found via testing, honestly reported)

- Retroactive re-evaluation: fixing conflict-detection logic (e.g. the
  formatting-normalization fix in Part 5) does not reprocess conflicts
  already logged before the fix. A real production system would need a
  reprocessing job.
- Ingestion-time classification (inside `ingest_document`) isn't yet
  attributed to a `run_id` for cost tracking — only reclassification and
  extraction stages are. Scope boundary, not a crash risk.
- Classifier occasionally returns a `doc_type` that doesn't land in the
  expected enum casing, falling through to `unknown` even when vendor
  extraction succeeds; the retry/escalate path exists for this but doesn't
  always trigger reliably — flagged for follow-up.

## What I cut, and why

