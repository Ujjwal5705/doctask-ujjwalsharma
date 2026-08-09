# PROGRESS.md

Running log of assumptions, decisions, and bugs found while building the
Vendor Contract Register Agent (SuperDocs Task 1). Newest entries at the
bottom of each section, in the order they actually happened.

## Assumptions made without waiting for clarification

- **Domain:** vendor contracts + amendments + invoices, as assigned.
- **Deliverable shape:** one register row per vendor, keyed by fact type
  (payment_days, auto_renewal_notice_days, monthly_rate_usd /
  invoice_amount_usd), rather than a single flat document. Chosen because
  it maps cleanly to "update should cost like an update" — a new invoice
  only ever touches its own vendor's row.
- **Conflict semantics:** any later document's value for a comparable key
  is treated as disagreeing with the first-seen value unless they're
  formatting-equivalent — never silently assumed to "supersede" it, even
  for amendments that are legitimately supposed to change terms. A human
  confirms what's happening. This trades convenience for the brief's
  "surfaced, not silently resolved" requirement.
- **Field-level gating in the register:** if ANY fact for a given key is
  part of an unresolved conflict for a vendor, that key is omitted from
  `terms` entirely — not just the specific conflicting fact rows — so the
  register can never show a value that contradicts a conflict listed in
  the same response.
- **LLM:** Groq (llama-3.3-70b-versatile), chosen for free-tier
  availability and speed. Swappable via `.env` (`GROQ_MODEL`).
- **Approve/reject scope:** approving or rejecting a `ReviewItem` currently
  records the human's decision but does NOT automatically resolve the
  underlying `Conflict`/`Finding` row or change what the register shows.
  This is a deliberate simplification, not an oversight — actual conflict
  resolution (choosing which fact wins, or entering a corrected value)
  would need its own endpoint and is flagged under "not built" below.

## Bugs found, root-caused, and fixed (in the order discovered)

1. **False-positive conflicts from formatting differences.**
   `8,500.00` vs `8500.00` were flagged as disagreeing values because
   comparison used raw string `!=`. Fixed by adding `normalize_value()`
   (strips commas/currency symbols, canonicalizes numeric formatting)
   used consistently by both `reconciliation.py` and `compliance.py`.
   Found via manual testing in Part 5; confirmed fixed against a
   deliberately-matching invoice with different formatting.

2. **State fields silently dropped between LangGraph nodes.**
   `GraphState` (a `TypedDict`) didn't declare `conflict_count`,
   `finding_count`, or `deliverable_version` — LangGraph only carries
   forward fields declared in the state schema, so those values were
   computed correctly by `compliance_node` but vanished by the time
   `generate_deliverable_node` ran, causing the human-review gate to
   silently NOT trigger despite a high-severity compliance finding
   existing. Root cause was schema incompleteness, not logic. Fixed by
   declaring all fields explicitly in `GraphState`. This was the most
   serious bug found — a "success" that didn't mean what it claimed,
   which is exactly what the brief's "never bluffs" requirement is
   about avoiding.

3. **Duplicate conflict rows on re-run.** `detect_conflicts` re-created
   the same conflict every time it ran, with no check for an
   already-logged pair. A watcher-triggered re-run on an already-conflicted
   vendor kept adding duplicate rows. Fixed by checking existing
   `(fact_a_id, fact_b_id)` pairs (as an unordered set) before creating
   a new `Conflict`. Note: this fix is NOT retroactive — conflicts
   already duplicated before the fix remain duplicated; a real
   production system would need a reprocessing/reconciliation job.

4. **Register showed contradictory data.** Even after fix #3, disputed
   keys could still leak into `terms` if a *newer*, non-conflicting fact
   for that same key existed — because the exclusion logic only checked
   specific fact IDs referenced by a conflict, not the key itself. Fixed
   by computing `disputed_keys` (the set of fact *keys* involved in any
   unresolved conflict for the vendor) and excluding by key, not by
   fact ID.

5. **Non-atomic check-then-insert race on document dedup.** Two
   concurrent uploads of byte-identical content could both pass the
   "does this hash exist?" pre-check before either committed, causing
   the loser to hit a raw `IntegrityError` (HTTP 500) instead of being
   treated as a normal duplicate. The database's `UniqueConstraint` on
   `content_hash` correctly prevented actual data corruption — no
   duplicate document was ever created — but the API surfaced a crash
   instead of a graceful response. Fixed by catching `IntegrityError`
   around the insert and falling back to a fresh lookup, exactly
   mirroring the pre-check's `DuplicateDocumentError` path. Proven with
   both a live concurrent-curl test and an automated pytest test
   (`test_concurrent_identical_uploads_produce_exactly_one_document`).

6. **`/api/upload` silently did a fraction of the job.** The plain
   upload endpoint only ran `ingest_document` (hashing, chunking,
   classification) — it never invoked the LangGraph pipeline, so
   uploaded contracts got zero fact extraction, zero conflict detection,
   zero compliance checks, and zero deliverable contribution, with
   no error or warning to the caller. This is significant because the
   brief explicitly names "upload a document" as one of the four
   minimum-contract operations. Found by actually using the built
   React UI end-to-end (uploading a contract, then finding its facts
   never showed up) rather than only testing via the endpoints that
   happened to invoke the graph. Fixed by making `/api/upload` invoke
   the full graph, matching `/api/runs/start`'s behavior and response
   shape.

## Known limitations, told honestly (not yet fixed, and why)

- **No conflict-resolution UI/endpoint.** A human can approve/reject a
  `ReviewItem`, but there's no operation to say "fact A wins" or "here's
  the corrected value" — the underlying `Conflict` persists and the
  disputed key stays hidden from the register even after review items
  tied to it are approved. This is the most significant gap in the
  human-gate story and would be the next thing built.
- **Ingestion-time classification isn't cost-attributed.** The
  classification call inside `ingest_document` (used by the initial
  upload path before Part 6's fix) doesn't have a `run_id` in scope in
  every call path, so its Groq cost/latency isn't logged to
  `cost_events` in all cases. Reclassification and extraction stages
  are fully tracked.
- **Classifier casing inconsistency.** The LLM occasionally returns a
  `doc_type` string that doesn't match our enum's exact casing, falling
  through to `unknown` even when vendor-name extraction succeeded in
  the same call. The retry/escalate path in `confidence_check_node`
  exists to catch this but doesn't reliably fire in every observed
  case — flagged for follow-up, not blocking.
- **No retroactive reprocessing.** Fixing detection logic (formatting
  normalization, duplicate-conflict prevention) does not re-evaluate
  facts/conflicts logged before the fix. Old, stale conflict rows from
  early testing remain in the dev database as artifacts.
- **Reconciliation is same-vendor, same-key only.** It doesn't attempt
  cross-document semantic matching beyond exact key equality (e.g. it
  won't notice that "monthly fee" in one document and "service charge"
  in another refer to the same concept unless the extractor already
  normalized them to the same `key`).

## Testing notes

- Full test suite: `pytest tests/ -v` — 8 passing, ~2.2s, zero network
  calls, zero API cost (`USE_FAKE_LLM=true` set automatically in
  `conftest.py`).
- Deliberately tested "hard" scenarios live before writing automated
  tests for them: kill -9 mid-`slow_processing` and resume (proven
  live via curl + Ctrl+C before being encoded as
  `test_kill_mid_run_resumes_without_repeating_completed_steps`);
  concurrent identical uploads racing (proven live, found the
  IntegrityError bug, then encoded as an automated test); prompt
  injection embedded in an invoice explicitly instructing the system
  to suppress findings (system correctly logged it as a Finding and
  did not comply).

## Fresh-clone verification (behavior #6) — bugs found and fixed

Ran `./setup.sh` from a genuine fresh clone in a separate directory,
simulating a stranger. This surfaced four real environment-dependence bugs
invisible from the original development machine's already-configured state:

7. **`setup.sh` resolved `python3` through a stale pyenv shim** (global
   pyenv version 3.8.10) instead of the Homebrew 3.12 actually used during
   development, causing pinned dependency resolution to fail outright.
   Fixed by having `setup.sh` search explicit candidates
   (`python3.12`, `python3.11`, `python3`) and validate the version rather
   than trusting bare `python3`.

8. **`scripts/init_db.py` failed with `ModuleNotFoundError` depending on
   invocation context** — it happened to work during development due to
   leftover `PYTHONPATH` state from an unrelated earlier command in that
   shell session, which a fresh terminal would never have. Fixed by having
   the script insert its own parent directory onto `sys.path` explicitly,
   making it correct regardless of cwd or `PYTHONPATH`.

9. **`docker-compose.yml` hardcoded `container_name: doctask_postgres`**,
   which is global per-machine, not per-project-directory — a second clone
   of this repo on the same machine would collide with (or silently attach
   to) the original project's container instead of getting its own. Fixed
   by removing the hardcoded name and letting Compose scope it by
   directory automatically.

10. **Documented test commands used the now-removed hardcoded container
    name**, which would fail for anyone following them after fix #9. Fixed
    by switching to `docker compose exec postgres ...`, which resolves via
    the service name regardless of the underlying container name.

Verified clean end-to-end after fixes: `./setup.sh` completes without
manual intervention, and `pytest tests/ -v` passes all 8 tests (8 passed,
4.91s) from a directory that had never seen this project before.
