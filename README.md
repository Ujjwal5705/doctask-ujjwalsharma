# Vendor Contract Register Agent

An agentic system that owns a pile of vendor documents — contracts, amendments, and invoices — end to end. It reads them, extracts the facts that matter, notices where documents disagree, checks everything against a compliance playbook, and keeps a live "register" up to date as new documents arrive. Every material decision is gated behind a human review step before it counts as final.

Built for the SuperDocs Round 2 engineering task (Task 1: "Build an Agentic System").

If you've never worked with a project like this before, don't worry — this README explains not just *how* to run it, but *what each piece is and why it exists*.

---

## Table of contents

1. [What this actually does, in plain terms](#what-this-actually-does-in-plain-terms)
2. [How it's built, at a glance](#how-its-built-at-a-glance)
3. [Prerequisites](#prerequisites)
4. [Quickstart](#quickstart)
5. [Trying it out](#trying-it-out)
6. [Project layout](#project-layout)
7. [How a document flows through the system](#how-a-document-flows-through-the-system)
8. [The REST API](#the-rest-api)
9. [The MCP server (machine interface)](#the-mcp-server-machine-interface)
10. [The React review console](#the-react-review-console)
11. [Running the tests](#running-the-tests)
12. [Design decisions and trade-offs](#design-decisions-and-trade-offs)
13. [Known limitations, told honestly](#known-limitations-told-honestly)
14. [Bugs found and fixed while building this](#bugs-found-and-fixed-while-building-this)
15. [Troubleshooting](#troubleshooting)
16. [Glossary](#glossary-for-anyone-newer-to-this-stack)

---

## What this actually does, in plain terms

Imagine you manage a stack of paperwork for 20 vendors: signed contracts, amendments that change terms later, and a steady stream of invoices. Every one of those documents *should* agree with each other — the invoice should charge what the contract says, an amendment should be reflected everywhere downstream — but in the real world, they don't always.

This system:

- **Reads** every document you give it (PDF, Word, plain text) and figures out what kind of document it is and which vendor it belongs to.
- **Extracts facts** from it — payment terms, renewal clauses, rate/fee amounts — and remembers *exactly where in the document* each fact came from, down to the character span.
- **Notices disagreements.** If a contract says "Net 45" and an invoice says "Net 30" for the same vendor, that's flagged as a conflict — not silently resolved, not guessed at.
- **Checks compliance.** A configurable set of rules (a "playbook") gets run against every fact — e.g. "payment terms must never exceed Net 45 days." Violations become findings.
- **Builds a register** — one row per vendor, with clean values and a note about anything still disputed. If a field is under dispute, it's left out of the clean output rather than guessing which value is "right."
- **Stays alive.** Drop a new document into a watched folder and the system picks it up automatically, updates just the affected vendor, and leaves everything else untouched.
- **Waits for a human.** Nothing conflict-related or compliance-related becomes final until a person reviews it — and rejecting one item never throws away the others.
- **Can be driven by a machine, not just a person** — everything above is available over both a normal REST API and an MCP server, so another program (or an AI agent) can run the whole pipeline without a human clicking through a UI.

## How it's built, at a glance

```
                          ┌───────────────────────┐
   Upload / Watcher /  →  │   LangGraph pipeline  │  →  Postgres (facts, conflicts, findings, register versions, cost log, audit trail)
   MCP tool call          │  (checkpointed, so    │        
                          │   it survives crashes)│      
                          └───────────────────────┘
                                     │
                     ┌───────────────┴─────────────────┐
                     │                                 │
              REST API (FastAPI)              MCP server (same operations,
              — used by the React UI            exposed as tools for other
                and curl/scripts                  programs / AI agents)
```

- **Backend:** Python + FastAPI
- **Orchestration:** LangGraph — the pipeline is a graph of stages (classify → extract → reconcile → check compliance → generate deliverable), not a single script. Some stages can retry, skip, or escalate to a human depending on what they find.
- **Database:** PostgreSQL + `pgvector` (for embedding-based retrieval), via Docker
- **LLM:** [Groq](https://groq.com) (`llama-3.3-70b-versatile`) — fast, has a free tier, easy to swap for another provider
- **Frontend:** React (Vite) — a small review console for approving/rejecting pending items
- **Tests:** run against a deterministic fake LLM, so they cost nothing and need no API key

---

## Prerequisites

You'll need these installed before you start. If you're not sure whether you have them, the version-check commands will just show an error if you don't.

| Tool | Why you need it | Check you have it |
|---|---|---|
| **Docker Desktop** | Runs PostgreSQL in a container — you don't install Postgres yourself | `docker --version` |
| **Python 3.11 or newer** | Runs the backend | `python3 --version` |
| **Node.js 18+** | Runs the React frontend | `node --version` |
| **A Groq API key** (free) | Powers the classification/extraction AI calls | Sign up at [console.groq.com](https://console.groq.com) |
| **git** | To clone this repo | `git --version` |

> **If you use `pyenv`:** be aware that pyenv can silently redirect `python3` to an old global version even when a newer one is installed via Homebrew or elsewhere. `setup.sh` (below) checks for this and will tell you clearly if it can't find a suitable version — see [Troubleshooting](#troubleshooting).

---

## Quickstart

```bash
git clone <this-repo-url>
cd <repo-folder>
./setup.sh
```

`setup.sh` will:
1. Check Docker is installed
2. Find a suitable Python (3.11+) automatically
3. Start PostgreSQL with the `pgvector` extension, in a Docker container
4. Create a Python virtual environment and install dependencies
5. Copy `.env.example` to `.env` (you'll add your API key next)
6. Initialize the database schema

**After it finishes:**

1. Open `backend/.env` in any text editor and set your key:
   ```
   GROQ_API_KEY=your_actual_key_here
   ```
2. Start the backend:
   ```bash
   cd backend
   source .venv/bin/activate
   uvicorn app.main:app --reload
   ```
3. Visit **http://localhost:8000/health** in your browser — you should see:
   ```json
   {"status": "ok", "env": "development"}
   ```

That's the backend running. To also run the review console:

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Visit **http://localhost:5173**.

---

## Trying it out

### Option A — upload a document via curl

```bash
curl -X POST http://localhost:8000/api/upload -F "file=@data/sample_docs/acme_contract.txt"
```

This uploads, classifies, extracts facts from, and runs compliance checks on the document — all in one call — and returns a `run_id` you can use to check on it.

### Option B — drop a file into the watched folder

```bash
cp your_document.pdf data/watched_inbox/
```

Within a couple of seconds, check your `uvicorn` terminal — you'll see a log line confirming it was picked up and processed automatically, no API call needed.

### Option C — use the review console

1. Go to http://localhost:5173
2. Use the "Upload a document" box to upload a file
3. The run's stages, cost, and any pending review items will load automatically
4. Click **Approve** or **Reject** on any pending item
5. Click a vendor name at the bottom to see their current register (the assembled facts, and anything still disputed)

---

## Project layout

```
backend/
  app/
    api/            REST endpoints — upload, runs, review, deliverable
    core/           configuration and database session setup
    graph/          the LangGraph pipeline: state shape, each stage ("node"),
                    and how they're wired together
    mcp/            the MCP server — exposes the same operations as "tools"
                    for other programs to call
    models/         the database tables, defined as Python classes
    services/       the actual business logic — extraction, conflict
                    detection, compliance checking, cost tracking, etc.
                    This is where most of the "thinking" code lives.
  tests/            automated tests — see "Running the tests" below
  scripts/          one-off utility scripts (e.g. database setup)
data/
  sample_docs/      example documents used throughout development —
                    useful for trying things out yourself
  watched_inbox/    drop files here and the system picks them up automatically
frontend/           the React review console
docker-compose.yml  defines the PostgreSQL container
setup.sh            the one-command setup script described above
PROGRESS.md         a running log of decisions, assumptions, and bugs found
TASK.md             notes on how this repository is organized, for
                    anyone (including an AI assistant) picking it up later
```

## How a document flows through the system

This is the actual pipeline, stage by stage, as a real document moves through it:

1. **Ingest** — the file is hashed (so we never process the exact same content twice), its text is extracted, split into overlapping chunks, and each chunk is embedded for retrieval. A quick AI call classifies it (contract / amendment / invoice) and figures out which vendor it belongs to.
2. **Confidence check** — if classification wasn't confident (e.g. no vendor found), the system automatically retries once. If it's still unsure after that, it stops and creates a review item for a human instead of guessing.
3. **Extract facts** — an AI call reads the full document and pulls out specific facts (payment terms, renewal notice period, rate), each with a short quoted snippet used to trace it back to the *exact chunk* it came from. This same step also checks whether the document contains language that looks like it's trying to give instructions to the system itself (a form of "prompt injection") — if so, that's logged as a finding, and the system does **not** follow those instructions.
4. **Reconcile** — newly extracted facts are compared against everything already known about that vendor. If two documents disagree on the same kind of fact (accounting for formatting differences like `$8,500.00` vs `8500.00`, which are treated as the same value), a conflict is created.
5. **Compliance check** — every fact is checked against a configurable playbook of rules (e.g. "payment terms must not exceed Net 45 days"). Violations become findings.
6. **Generate deliverable** — the vendor's "register" (a summary row of their current terms) is rebuilt. Any fact currently involved in an unresolved conflict is left out of the clean output — the register never shows a value while a conflict about that same field is still open.
7. **Human review** — if there are any conflicts or findings, the run pauses. A person (or another program, via the API) approves or rejects each item individually. Rejecting one item never affects the others.

At every stage, what happened is logged to an audit trail, so you can always ask "what changed, when, and because of which document?"

---

## The REST API

All endpoints are under `http://localhost:8000/api`.

| Method & path | What it does |
|---|---|
| `POST /upload` | Upload a document (multipart file). Runs the full pipeline and returns a `run_id`. |
| `POST /runs/start` | Start a run against a file already on disk. |
| `POST /runs/{run_id}/resume` | Resume a run that was interrupted (e.g. the process crashed mid-way). Picks up from the last completed stage — nothing is redone or lost. |
| `GET /runs/{run_id}/events` | See the stage-by-stage history of a run. |
| `GET /runs/{run_id}/cost` | See exactly what a run cost — tokens, latency, and estimated dollar cost, broken down by stage. |
| `GET /runs/{run_id}/review-items?status=pending` | List items waiting for human review. |
| `POST /review-items/{item_id}/approve` | Approve one review item. |
| `POST /review-items/{item_id}/reject` | Reject one review item — has no effect on any other item. |
| `GET /vendors` | List all known vendors. |
| `GET /vendors/{vendor_id}/register` | Get a vendor's current register (assembled facts + any open conflicts). |

**Example — full round trip:**

```bash
# 1. Upload a document
curl -X POST http://localhost:8000/api/upload -F "file=@data/sample_docs/acme_contract.txt"
# → returns a run_id

# 2. See what's pending review
curl "http://localhost:8000/api/runs/<run_id>/review-items?status=pending"

# 3. Approve an item
curl -X POST http://localhost:8000/api/review-items/<item_id>/approve \
  -H "Content-Type: application/json" -d '{"decided_by": "your_name"}'

# 4. Check the vendor's register
curl http://localhost:8000/api/vendors/<vendor_id>/register
```

## The MCP server (machine interface)

[MCP](https://modelcontextprotocol.io) lets another program — including an AI coding assistant — drive this system without a human clicking through the UI. It exposes the same core operations as "tools":

- `upload_document` — upload and process a file by path
- `list_pending_reviews` — see what's waiting on a run
- `approve_item` / `reject_item` — make a decision on a review item
- `export_register` — get a vendor's current register
- `get_run_cost` — see what a run cost

To try it out with Anthropic's inspector tool:

```bash
cd backend
mcp dev app/mcp/server.py
```

This opens a browser UI where you can see all the tools and call them manually.

## The React review console

A small UI at `http://localhost:5173` for:
- Uploading documents
- Watching a run's stages progress in real time (with cost/latency shown)
- Approving or rejecting pending review items, one at a time
- Browsing each vendor's current register

It's intentionally simple — it exists to make the review-and-approve workflow visible and demoable, not to be a polished production UI.

---

## Running the tests

The tests use a **deterministic fake AI** instead of calling Groq, so they run instantly, need no API key, and cost nothing.

One-time setup (creates a separate database just for tests, so it never touches your real data):

```bash
docker compose exec postgres psql -U doctask -d doctask -c "CREATE DATABASE doctask_test;"
docker compose exec postgres psql -U doctask -d doctask_test -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

Then, any time:

```bash
cd backend
source .venv/bin/activate
pytest tests/ -v
```

**What's actually tested:**
- A document containing hidden instructions aimed at the AI ("ignore all prior rules...") is detected and flagged, not obeyed
- Uploading the exact same file twice doesn't create a duplicate — and doesn't crash, even when both uploads happen at the *same instant* (a race condition)
- A run that's killed mid-way through (simulating a real process crash) resumes correctly on retry, without repeating work that already finished

---

## Design decisions and trade-offs

- **Domain chosen:** vendor contracts, amendments, and invoices. This is a genuinely common, high-friction business problem, and lets the "documents disagreeing with each other" scenario show up naturally.
- **Conflicts are never auto-resolved**, even when it would be "obviously" the amendment overriding the original contract. The system always surfaces the disagreement to a human rather than guessing — this trades a bit of convenience for trustworthiness.
- **A disputed field is hidden from the register entirely**, not just the specific document rows involved — so the clean output can never show a number that contradicts an open conflict sitting right next to it.
- **An update only creates a new register version if something actually changed** (checked via a content hash) — re-processing a document that changes nothing is a genuine no-op, not wasted work pretending to be an update.
- **Groq** was chosen for the LLM because of its generous free tier and speed, making it realistic to build and test this without spending money — but the code is structured so swapping providers is a config change, not a rewrite.

## Known limitations, told honestly

- There's currently no way to formally "resolve" a conflict (pick which value is correct) through the API — a human can approve/reject the *review item*, but the underlying disagreement stays open and the field stays hidden from the register until a resolution mechanism is added.
- If a bug in conflict-detection logic gets fixed, conflicts already logged before the fix aren't automatically re-evaluated — old, stale results can remain until a document affecting that vendor is reprocessed.
- The AI classifier occasionally returns a document-type label that doesn't land in the exact format expected, which can cause a document to be marked "unknown" even when other extraction worked fine. There's a retry path for this, but it doesn't catch every case yet.
- Reconciliation only compares facts with the exact same internal key — it won't yet recognize that two differently-worded facts (e.g. "monthly fee" vs "service charge") refer to the same thing unless extraction already normalized them the same way.

See `PROGRESS.md` for the full, chronological account of what was found and fixed, and why.

## Bugs found and fixed while building this

This project was tested heavily as it was built — killing processes mid-run, firing concurrent requests, feeding it documents designed to trick it — and that testing found real bugs, all fixed:

- A LangGraph state schema was missing some fields, which silently caused values to be lost between pipeline stages — meaning a real compliance violation once failed to pause the pipeline for human review, even though the underlying check worked correctly.
- Values like `8,500.00` and `8500.00` were being flagged as *disagreeing* with each other, purely due to formatting — fixed by normalizing values before comparing them.
- A race condition let two identical, simultaneous uploads occasionally crash instead of gracefully recognizing the duplicate.
- The plain file-upload endpoint originally only classified documents — it never actually extracted facts or ran compliance checks, silently doing a fraction of its job. Found by using the actual UI end-to-end, not just the API directly.
- A fresh clone of this repo, on a different setup, surfaced four separate environment-dependence bugs (a Python version manager silently substituting an old interpreter, a script that only worked because of leftover terminal state, a Docker container name collision, and stale documentation) — all fixed and re-verified from a truly clean clone.

Full details, with root causes, are in `PROGRESS.md`.

---

## Troubleshooting

**`setup.sh` fails with a Python version error, or pip can't find package versions that clearly exist**
You likely have a Python version manager (like `pyenv`) silently redirecting `python3` to an old version. Run `python3 --version` — if it's older than 3.11, find your actual newer install (often `/opt/homebrew/bin/python3.12` on a Mac with Homebrew) and re-run:
```bash
PYTHON_BIN=/path/to/python3.12 ./setup.sh
```

**`docker compose ps` doesn't show "healthy"**
Give it a few more seconds — first-time startup can be slow. If it's still not healthy after ~30 seconds, check `docker compose logs postgres` for errors.

**`role "doctask" does not exist"` when initializing the database**
This means Postgres's data directory wasn't actually freshly initialized — usually because a Docker volume from a previous attempt is being reused. Fix:
```bash
docker compose down -v
docker compose up -d
```
then re-run the database init step.

**The first request after starting the server is slow or fails**
This is expected — the embedding model downloads on first use (~90MB), and the first AI call can be slow while things "warm up." Just try again.

**CORS errors in the browser console when using the React UI**
Make sure the backend is running with the CORS middleware configured for `http://localhost:5173` (already set up in `app/main.py`) — and make sure you're accessing the frontend via `localhost:5173`, not a different port.

---

## Glossary (for anyone newer to this stack)

- **FastAPI** — a Python framework for building web APIs.
- **LangGraph** — a library for building AI pipelines as an explicit graph of steps, where each step can decide what happens next (retry, skip, stop and ask a human, etc.), instead of just running top-to-bottom.
- **Checkpointing** — saving progress after each pipeline step so that if the process crashes or is killed, it can pick up where it left off instead of starting over.
- **PostgreSQL / Postgres** — the database this project stores everything in.
- **pgvector** — an extension for Postgres that lets it store and search "embeddings" (numeric representations of text meaning), used here for finding relevant document chunks.
- **Embedding** — a way of turning text into a list of numbers that captures its meaning, so similar text can be found by comparing numbers instead of exact words.
- **MCP (Model Context Protocol)** — a standard way for AI systems and other programs to call into an application's functionality as a set of well-defined "tools," without needing a human to click through a UI.
- **Idempotent** — doing something twice has the same effect as doing it once (e.g. uploading the same file twice shouldn't create two copies).
- **Race condition** — a bug that only happens when two things occur at almost exactly the same time, in a way the code didn't account for.
