# Phase 11 — Automation Reliability & Safety Upgrade

> Implemented: 2026-12-25 · Target: Mac Mini M1 8 GB · Status: code complete, verified
> Scope: scheduling, retry, crash recovery, publication history, database indexes and CI. No UI breaking change.

## 1. Executive summary

The existing Projukti Reels pipeline is unusually complete: a 29.5k-line Python backend covers scraping, ranking,
Bangla script generation, two-voice TTS, Playwright visuals, FFmpeg VideoToolbox rendering, QC, DuckDB analytics,
publishing and a Next.js 16 studio. The baseline was green (85 tests, ruff, eslint and tsc all passing).

The audit of the live database and scheduling code found reliability gaps that only appear when the server restarts,
a scheduler tick is late, a transient API error occurs, or an old render is pruned. Phase 11 fixes those gaps without
changing the product surface or the existing API contracts.

**Result so far: 94 tests pass (85 existing + 9 new), ruff passes, and dashboard lint/typecheck remain clean.**

## 2. Evidence from the real project state

| Signal at audit time | Observed | Meaning |
|---|---:|---|
| SQLite jobs | 139 total, 14 failed | Failures are real, not hypothetical |
| Jobs whose logs contain “Interrupted by server restart” | 19 logs (11 currently failed) | Restarts repeatedly break in-flight work |
| Failed publications | 15, all with Facebook HTTP 403 | These are Page permission/token problems; retry alone cannot fix them |
| Publish job failures | 1 × `FOREIGN KEY constraint failed` | A render needed by a publish job can disappear |
| Scheduled publications waiting at audit time | 0 | No scheduled queue was cleared or deleted during this upgrade |

The audit concentrated on real failure paths, not only on adding features: schedule loss, duplicate execution,
idempotency, crash recovery, data retention and supply-chain safety.

## 3. What was fixed and why

### 3.1 Durable, race-safe job idempotency

- Added nullable `jobs.dedupe_key` and a partial UNIQUE index on **active** (`queued`/`running`) jobs.
- `SQLiteStore.create_job(..., dedupe_key="...")` now returns the existing active job id if the same occurrence is
  enqueued again. A terminal job releases the key so a future cycle can run.
- Connected keys: trends sync, autopilot rule + date + slot, auto-produce occurrence and scheduled-publish attempt.
- Repeated scheduler ticks, slow ticks and restart re-checks can no longer create a second copy of the same job.

### 3.2 Missed autopilot slots are caught — not silently skipped

Before: `_check_autopilot_rules()` only fired when `effective_hhmm == now_hhmm` — an exact minute. A restart,
sleep/wake or a delayed tick skipped that slot for the whole day.

Now: `autopilot_slot_in_grace_window()` accepts a slot whose effective time fell within the last 15 minutes.
The fired marker is written only after the job insert succeeds; the active dedupe key protects the retry path.
Repeated checks inside the window are harmless.

### 3.3 Scheduled publishing is now a real state machine

Before: the due-publish handler **deleted the scheduled publication row before calling the platform**. A crash at
the wrong moment lost the row; failures were hard to reconcile; the job could report success after a failed upload.

Now:

1. `scheduled -> queued` is an atomic conditional UPDATE, increments `attempt_count` and writes `claimed_at`.
2. A `publish_due` job is inserted with a per-attempt dedupe key.
3. The scheduling placeholder is removed **only after** a successful publication result exists.
4. Transient failures (`timeout`, connection errors, HTTP 408/425/429/500/502/503/504) are automatically re-scheduled
   after 1 minute, then 4 minutes; maximum 3 attempts.
5. Permanent failures (permission 403, missing file, bad auth) fail fast with a clear error — no blind retry loop.
6. The publication keeps its original `mode` (`sandbox` or `live`) instead of reading the current global switch.
7. Auto-cleanup runs only after all pending targets complete, using the existing `_cleanup_render_if_complete()` guard.

### 3.4 Restart reconciliation without double-posting

`PipelineWorker._recover_interrupted_work()` now does more than mark running jobs failed:

- If a newer successful publication row exists for a queued placeholder, the placeholder is removed (the post was
  recorded before the crash).
- If the claim was saved but no job was ever enqueued (no upload could have started), it safely returns to `scheduled`.
- If an upload may have started but its result is unknown, the placeholder becomes `failed` with the message
  “Interrupted by server restart while publishing — verify the platform before retrying.” It is **not** auto-retried,
  because the platform APIs used here do not provide an idempotency key for video upload.

### 3.5 Render pruning can no longer erase publication history

Before: `prune_duplicate_renders()` protected only scheduled/queued publications. Because publications and
group-share tasks have `ON DELETE CASCADE` on `render_id`, pruning an old published render also deleted its
publication and analytics history. A queued publish job could also point at a just-pruned render and fail its FK.

Now: any render referenced by **any** publication record, group-share task, or active (`queued`/`running`) job is
pinned. Old renders with no history and no active work are still pruned normally. Explicit manual delete is unchanged.

### 3.6 Smaller but important hardening

- Added targeted SQLite indexes for queue status, publication schedule, render→script, scenes, topic category and
  script creation time. The queue lookup no longer depends only on scanning the table.
- `POST /api/jobs/{id}/retry` now returns HTTP 409 for an active job; retrying a queued/running job could execute side
  effects twice. Completed/failed jobs retain their previous retry behavior.
- Failed scheduled attempts now leave **one clear retryable publication row** (the original placeholder) instead of
  duplicate failed rows from the publisher attempt.

### 3.7 CI supply-chain and toolchain parity

- GitHub Actions are pinned to full-length commit SHAs and annotated with their original tag.
- Workflow-level `permissions: contents: read`, `concurrency` cancel-in-progress and 30-minute job timeouts.
- pnpm version matches `dashboard/package.json` (`11.17.0`); Python commands use `uv run --no-sync` after `uv sync`.

## 4. Files changed

| File | Change |
|---|---|
| `core/db.py` | `dedupe_key`, `attempt_count`, `claimed_at`, partial unique index, queue/analytics indexes, idempotent `create_job` |
| `api/worker.py` | grace-window scheduler, atomic claim, retry/backoff state machine, restart reconciliation, dedupe keys |
| `core/storage.py` | `_protected_render_ids()` retention guard for publication / group-share / active-job history |
| `api/main.py` | active-job retry guard (HTTP 409) |
| `.github/workflows/ci.yml` | SHA-pinned actions, least-privilege permissions, concurrency, timeouts, pnpm 11.17.0 |
| `tests/test_automation_reliability.py` | 9 new regression tests for the above paths |

The schema is migrated automatically by the existing `SQLiteStore.init_schema()` on import/start; no manual SQL
migration is required. The process must be restarted to load the new Python code.

## 5. What will be better after deployment

- **Scheduled posts stop disappearing after a restart or crash.** The placeholder survives until a successful result
  or a deliberate, visible failure.
- **A temporary network timeout retries by itself** (1m → 4m, at most 3 attempts) instead of needing a manual retry.
- **Permanent permission failures are honest immediately.** They are not hammered with retries and show a clear reason.
- **Duplicate posts from duplicate scheduler ticks are prevented at the database layer**, not by timing luck.
- **A late tick is caught within 15 minutes.** Autopilot slots are no longer tied to one exact minute.
- **Analytics history survives new re-renders.** Publications linked to old renders are not cascade-deleted by pruning.
- **The queue is indexed and cheaper at scale**, ready for more daily jobs.
- **CI uses immutable actions and matching pnpm version**, reducing supply-chain and “works locally” drift risk.

Measurable targets for the next operating window: zero lost scheduled rows, zero duplicate publishes caused by
scheduler double ticks, fewer than 5 minutes from transient failure to retry, and 100% of restart-interrupted publishes
visible in the dashboard with an actionable status. Content quality/virality is a separate experiment and is not
claimed as improved by this infrastructure group of changes.

**Important:** all 15 failed publications in the live DB are Facebook HTTP 403 `pages_read_engagement` permission
errors. Code retries cannot fix a missing Page permission. Fix the Meta App permission / Page access token first,
then retry one failed publication as a sandbox/live test.

## 6. Verification

| Check | Result |
|---|---|
| New regression tests: `tests/test_automation_reliability.py` | 9 passed |
| Full backend suite | 94 passed in 43.73s (baseline: 85 passed in 49.81s) |
| `ruff check .` | passed |
| Dashboard `pnpm lint` + `tsc --noEmit` | passed (baseline; no dashboard source changed) |
| Syntax compile of edited modules | passed |

New tests cover: active-only dedupe, concurrent atomic job claims, retention of published/active renders, one-claim
scheduled publishing, transient retry exhaustion/backoff, permanent failure short-circuit, crash reconciliation,
15-minute grace-window logic, late-tick autopilot dedupe and the active-job retry guard.

## 7. Recommended next phases (priority order)

### P0 — security and recovery basics (next)

1. Add an optional API auth token for any non-loopback binding, tighten CORS to explicit origins and never enable
   credentialed wildcard/LAN origins by default. OWASP API2 highlights broken authentication as a top API risk.
2. Encrypt secret settings at rest (or move to OS Keychain) and verify `.env` / credentials stay untracked.
3. Add a nightly SQLite + DuckDB backup with a monthly restore test; keep one off-disk copy.
4. Resolve the Facebook Page permission errors and re-test one real scheduled publish manually.

### P1 — resilient long jobs and operator visibility

1. Add heartbeats/lease expiry and resumable checkpoints for render/TTS/script-generate jobs. Today a restart still
   marks those running jobs failed; only scheduled publishing has automatic reconciliation now.
2. Add an “Automation health” panel: next slots, oldest queued job, retry queue, failure rate (7 days), last successful
   scraped data time, Facebook token expiry warning.
3. Send one concise alert (e.g. Telegram/email) for a failed publish after all retries and for a growing queue.

### P2 — quality and growth measurement

1. Feed actual retention/plays from YouTube Analytics and Facebook Insights back into the hook selector; evaluate weekly
   with the existing A/B `hook_variant` data instead of changing multiple variables at once.
2. Define KPI: hold rate, saves/shares, comment rate, cost per reel, time to first publish. Review 7-day cohorts.
3. Add an end-to-end smoke test with a 10-second real FFmpeg render and screenshot checks of the dashboard.

### P3 — only if volume outgrows the Mac Mini

Move to a managed queue/worker or Postgres only after measured queue age or daily volume justifies the operational
cost. With the current 8 GB M1 and ~5 reels/day target, SQLite WAL + serialized heavy worker is the right choice.

## 8. Primary sources used for this upgrade

- APScheduler — *Missed job executions and coalescing*: misfire grace windows and coalescing exist because restarts
  routinely miss scheduled executions. https://apscheduler.readthedocs.io/en/3.x/userguide.html#missed-job-executions-and-coalescing
- SQLite — *Write-Ahead Logging*: readers do not block writers, but there is still only one writer at a time; the
  atomic conditional UPDATE claim is designed around that. https://sqlite.org/wal.html
- AWS Builders’ Library — *Making retries safe with idempotent APIs*: safe retry needs idempotency, not just an
  `except` block. https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/
- GitHub Docs — *Security hardening for GitHub Actions*: pin actions to a full-length commit SHA and use least
  privilege for `GITHUB_TOKEN`. https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions
- OWASP API Security Top 10 (2023) — *API2: Broken Authentication*: https://api-security.owasp.org/editions/2023/en/0xa2-broken-authentication/

No software can guarantee 100% correctness: external APIs, permissions, network conditions and platform policy can
change. The upgrade instead adds deterministic database guards, bounded retries, explicit failure states and
repeatable tests so failures are rare, visible and recoverable.
