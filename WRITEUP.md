# SuperDocs Engineering Task — Write-Up
**Ujjwal Sharma**

## What I built

**Task 1:** A vendor-contract-management agentic system (contracts, amendments, invoices) built on FastAPI + LangGraph + PostgreSQL/pgvector, exposed over both REST and MCP. **Task 2:** A Systematic Review Package Assembler built on SuperDocs' API, for research fellows preparing PRISMA-compliant systematic reviews.

## Results, measured

**Task 1 — all ten required behaviors proven, not asserted.** Killed the process mid-run and confirmed via checkpoint logs that ingestion was never repeated on resume. Fired two identical uploads concurrently and confirmed exactly one document row was created, with a real database-level race condition found and fixed (a check-then-insert gap that surfaced as an unhandled `IntegrityError` under true concurrency). Fed the system an invoice containing an embedded instruction telling it to suppress findings; it logged the attempt as a finding and did not comply. A full pytest suite (8 tests, ~2 seconds, zero API cost, deterministic fake LLM) covers kill/resume, concurrency, and prompt-injection resistance. A genuine stranger-clone test on a second machine surfaced and fixed four real environment-dependence bugs (a stale Python version-manager shim, a script that only worked due to leftover shell state, a Docker container-name collision, and stale test instructions) before the setup script worked cleanly end to end.

**Task 2 — the two "strong" criteria are directly demonstrated, not claimed.** The PRISMA flow diagram is rendered entirely from a validated counts file (an automated consistency check catches internally contradictory counts before anything is generated), so changing a count changes the diagram by construction. The reporting checklist's page references are detected by searching the *actual exported PDF* with pymupdf, not typed by hand; a direct before/after test (insert a paragraph, re-export, re-detect) shows six of eight checklist items correctly shift forward by exactly one page while the two items positioned before the edit correctly stay put — the exact "still correct after the manuscript is edited" requirement, proven with real logged output.

## What it cost to get there

Task 2 surfaced a genuine, intermittent reliability issue in SuperDocs' own chat-edit handling: on a low but real fraction of otherwise-identical "insert this exact content" requests, the API would return fabricated placeholder content or duplicate previously-inserted sections instead of the supplied data, while still reporting success. This was isolated through repeated controlled testing — varying step order, content adjacency, and chain depth — and confirmed as non-deterministic (the identical four-step request sequence succeeded cleanly in some runs and fabricated content in others), not tied to any specific trigger I could control for. The honest fix is not clever prompting; it's verification. Every insertion now checks the *actual re-exported file* for expected content, forbidden fabrication markers, and duplicate headings, retrying the specific failed step (not the whole pipeline) when a checkpoint fails. This costs real time — an export after every step instead of one at the end — traded deliberately for correctness, since an unverified pipeline would silently ship fabricated research data at a non-negligible rate.

## Honest limitations

Task 1's compliance playbook is a single fixed rule set, not per-vendor; conflict detection normalizes formatting but doesn't do semantic key-matching across differently-worded facts; a fix to detection logic doesn't retroactively re-evaluate conflicts logged before the fix. Task 2 has no formal conflict-resolution endpoint yet — approving a review item records the decision but doesn't resolve the underlying disagreement; and the checklist anchor-text approach assumes each anchor phrase is genuinely unique within the document, which won't always hold for arbitrary manuscripts.

## How AI was used

Both projects were built through iterative, adversarial testing against the real API/live system at every step — not accepting a clean-looking log or a passing test as sufficient without independently verifying the actual output file. Several of the bugs described above (the concurrency race, the async-merge propagation gap, the intermittent fabrication) were found specifically because a "looks done" result was checked one more time before being trusted.