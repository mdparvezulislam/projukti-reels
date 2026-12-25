# P3 — Scale Gate: When (and Only When) to Move Off the Single-Mac Queue

> Decision date: 2026-12-25 · Owner: Studio Operations · Status: active decision gate

## 1. Decision now: stay on SQLite WAL + serialized heavy worker

The current workload does not justify a managed queue or cloud database. From the live operational DB
on 2026-12-25: 139 jobs total; active days in the last two weeks ran 4, 29, 54, 16, 14 and 22 jobs per day.
Average completed job duration was about 1.1–4.9 minutes depending on type. A 5-reels/day target with
serialized Playwright + FFmpeg rendering fits comfortably in the 8 GB M1 design.

Moving to a distributed queue now would add a daemon, another failure domain, network latency and cost
without a measured problem to solve. This is a deliberate YAGNI decision, not an unfinished migration.

## 2. Measured trigger conditions

Re-open the scale decision only if **any** condition is true for two consecutive weeks (or immediately for a
hard failure such as data loss / repeated OOM):

| Signal | Trigger | Where it comes from |
|---|---|---|
| Queue age | oldest queued job > 30 min for more than 3 checks in a week, or p95 wait > 15 min | Automation Health + `jobs` table |
| Queue depth | more than 10 heavy jobs queued at once for 30 min | job status history |
| Publish SLA misses | more than 2 scheduled publications late by > 15 min per week | `publications.scheduled_for` vs `posted_at` |
| Failure pressure | > 5% failed heavy jobs or > 5% restart-interrupted jobs over 7 days | `jobs` |
| Memory pressure | repeated swap/OOM or FFmpeg killed for memory more than twice in a week | macOS logs / worker |
| Parallel need | two independent Macs/operators must produce concurrently | operations |
| User demand | sustained > 25 finished reels/day or > 100 heavy jobs/day | `scripts` / `jobs` |

The Automation Health page computes a lightweight **scale recommendation** from queue depth, oldest queue
age and 7-day volume. It is advisory; the table above is the formal gate. Threshold choices should be revisited
after at least 14 days of data rather than tuned from one busy day.

## 3. What would change if the gate trips

1. Keep SQLite as the operational source of truth initially; put a durable external worker/queue in front of it.
2. Move SQLite control-plane reads to a pooled Postgres only if multi-host access is required; do not move to
   DuckDB as OLTP.
3. Replace in-process APScheduler ticks with a single leader election/lease so only one scheduler enqueues.
4. Keep the existing idempotency keys and publication state machine; they remain valid in any queue.
5. Re-run the full backend test suite, the real-video smoke test and the restore drill after the migration.

Candidate implementations (only after a trigger): (a) SQLite control plane + Redis/RQ-style worker, or
(b) managed cloud queue + managed Postgres. Estimate monthly cost, ops burden, Mac dependency and vendor
lock-in before choosing. Do not select a tool by hype.

## 4. Operating guardrails that stay in force at current scale

- One heavy render/TTS/Playwright stage at a time on the 8 GB M1; light jobs have a small separate pool.
- Every queued occurrence has an active dedupe key; retries and restarts cannot enqueue duplicates.
- Lost scheduled rows are unacceptable; uncertain live uploads go to manual verification before retry.
- Backups must be restore-tested (not just copied) on a regular schedule.
- Every incident should be recorded with job id, render id, publication id, time and owner action.

## 5. Weekly KPI review (P2 output)

Review the generated weekly report every Monday and record decisions in the report or a linked issue:

- reliability: queued age, failure %, restart-interrupted %, scheduled SLA misses, backup restore status;
- output: scripts, renders, QC pass %, live posts, publish split by platform;
- audience: views/plays, reach, likes, comments, shares, engagement rate; retention when available;
- learning: top/bottom hook frameworks with sample counts and whether the feedback weight changed;
- next action: keep, fix, automate or stop one thing. Do not change more than one major variable per week.

## 6. Research anchors

- SQLite WAL: readers do not block a writer, but there is only one writer at a time — reason to keep one heavy worker: https://sqlite.org/wal.html
- APScheduler missed-job/coalescing guidance: grace windows and coalescing matter after restarts: https://apscheduler.readthedocs.io/en/3.x/userguide.html#missed-job-executions-and-coalescing
- AWS Builders’ Library — Making retries safe with idempotent APIs: https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/
- OWASP API Security Top 10: https://api-security.owasp.org/

**Bottom line:** implement the gate, measure it every week, and stay lean until the measurements earn the
complexity of a distributed queue.
