"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Loader2,
  RotateCcw,
  Terminal,
  X,
} from "lucide-react";
import { apiFetch, getApiBase, type JobItem } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

interface LiveJobsBarProps {
  /** Optional externally managed jobs list (e.g., on /queue). If omitted, streams /api/jobs/stream internally. */
  jobs?: JobItem[];
  onRefresh?: () => Promise<void> | void;
  onJobFinished?: (job: JobItem) => void;
  onJobsChange?: (jobs: JobItem[]) => void;
}

const PIPELINE_STEPS = [
  { key: "script", label: "1. Script" },
  { key: "voice", label: "2. Voice" },
  { key: "visuals", label: "3. Visuals" },
  { key: "render", label: "4. Render" },
  { key: "qc", label: "5. QC" },
] as const;

const PUBLISH_STEPS = [
  { key: "prep", label: "1. Prepare" },
  { key: "upload", label: "2. Upload" },
  { key: "finalize", label: "3. Finalize" },
  { key: "comment", label: "4. Comment" },
  { key: "live", label: "5. Live" },
] as const;

function formatClock(iso?: string): string {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  return new Date(ts).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function formatDuration(startIso?: string, endIso?: string, nowMs?: number): string {
  if (!startIso) return "";
  const start = Date.parse(startIso);
  if (!Number.isFinite(start)) return "";
  const end = endIso ? Date.parse(endIso) : (nowMs ?? start);
  const sec = Math.max(0, Math.round(((Number.isFinite(end) ? end : start) - start) / 1000));
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}m ${s}s`;
}

function parseJobContext(job: JobItem): string {
  try {
    const p = JSON.parse(job.payload_json || "{}") as Record<string, unknown>;
    if (p.title) return String(p.title).slice(0, 54);
    if (p.script_id) return `Script #${p.script_id}`;
    if (p.render_id) return `Render #${p.render_id}`;
    if (p.topic_id) return `Topic #${p.topic_id}`;
  } catch {
    // ignore
  }
  return job.job_type.replaceAll("_", " ");
}

function inferStepIndex(job: JobItem): number {
  const pct = Number(job.progress_pct ?? 0);
  const stage = (job.stage_label || "").toLowerCase();
  if (job.status === "completed") return 5;
  if (job.job_type === "publish_reel" || job.job_type === "publish_due") {
    if (pct >= 95 || stage.includes("first comment")) return 3;
    if (pct >= 72 || stage.includes("finalizing") || stage.includes("cover thumbnail")) return 2;
    if (pct >= 18 || stage.includes("streaming") || stage.includes("uploading") || stage.includes("initializing")) {
      return 1;
    }
    return 0;
  }
  if (pct >= 94 || stage.includes("running gemini qc") || stage.includes("qc ")) return 4;
  if (
    pct >= 74 ||
    stage.includes("assembling") ||
    stage.includes("ffmpeg clip") ||
    stage.includes("joining scene") ||
    stage.includes("encoding videotoolbox")
  ) {
    return 3;
  }
  if (pct >= 42 || stage.includes("rendering dynamic visuals") || stage.includes("visuals ")) {
    return 2;
  }
  if (
    (pct >= 16 && job.job_type !== "scrape_and_rank") ||
    stage.includes("synthesizing") ||
    stage.includes("voice")
  ) {
    return 1;
  }
  return 0;
}

function lastErrorLine(job: JobItem): string {
  const lines = (job.logs || "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const errLine = [...lines].reverse().find((l) => l.includes("ERROR:") || l.includes("failed"));
  return job.stage_label || errLine || "Job failed — inspect logs or retry";
}

export function LiveJobsBar({
  jobs: externalJobs,
  onRefresh,
  onJobFinished,
  onJobsChange,
}: LiveJobsBarProps) {
  const [internalJobs, setInternalJobs] = useState<JobItem[]>([]);
  const [busyJobId, setBusyJobId] = useState<number | null>(null);
  const [dismissedIds, setDismissedIds] = useState<number[]>([]);
  const [expandedLogs, setExpandedLogs] = useState<Record<number, boolean>>({});
  const [showRecent, setShowRecent] = useState(false);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const prevActiveIdsRef = useRef<Set<number>>(new Set());
  const onJobFinishedRef = useRef(onJobFinished);
  const onJobsChangeRef = useRef(onJobsChange);

  useEffect(() => {
    onJobFinishedRef.current = onJobFinished;
  }, [onJobFinished]);

  useEffect(() => {
    onJobsChangeRef.current = onJobsChange;
  }, [onJobsChange]);

  const jobs = externalJobs ?? internalJobs;

  useEffect(() => {
    if (externalJobs !== undefined) return;
    let active = true;
    let source: EventSource | null = null;
    let timer: ReturnType<typeof setInterval> | null = null;

    const applyJobs = (list: JobItem[]) => {
      if (!active) return;
      setInternalJobs(list);
      onJobsChangeRef.current?.(list);
    };

    const fetchJobs = () => {
      apiFetch<JobItem[]>("/api/jobs?limit=15")
        .then(applyJobs)
        .catch(() => {});
    };

    const connect = () => {
      try {
        source = new EventSource(`${getApiBase()}/api/jobs/stream`);
        source.addEventListener("snapshot", (ev: MessageEvent<string>) => {
          try {
            applyJobs(JSON.parse(ev.data) as JobItem[]);
          } catch {
            // ignore malformed frame
          }
        });
        source.addEventListener("jobs", (ev: MessageEvent<string>) => {
          try {
            applyJobs(JSON.parse(ev.data) as JobItem[]);
          } catch {
            // ignore malformed frame
          }
        });
        source.onerror = () => {
          // EventSource auto-reconnects; keep a light polling safety net.
        };
      } catch {
        // EventSource unavailable (older browser) — fall back to polling.
        source = null;
      }
    };

    connect();
    fetchJobs();
    timer = setInterval(fetchJobs, 3000);
    return () => {
      active = false;
      if (source) source.close();
      if (timer) clearInterval(timer);
    };
  }, [externalJobs]);

  useEffect(() => {
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    const currentlyActive = new Set(
      jobs.filter((j) => j.status === "queued" || j.status === "running").map((j) => j.id)
    );
    for (const prevId of prevActiveIdsRef.current) {
      if (!currentlyActive.has(prevId)) {
        const finished = jobs.find((j) => j.id === prevId);
        if (finished && onJobFinishedRef.current) {
          onJobFinishedRef.current(finished);
        }
      }
    }
    prevActiveIdsRef.current = currentlyActive;
  }, [jobs]);

  const { visibleJobs, finishedCount } = useMemo(() => {
    const active = jobs.filter((j) => j.status === "running" || j.status === "queued");
    const failedRecent = jobs
      .filter((j) => {
        if (j.status !== "failed" || dismissedIds.includes(j.id)) return false;
        const ts = Date.parse(j.finished_at || j.updated_at || j.created_at);
        return !Number.isFinite(ts) || nowMs - ts < 30 * 60 * 1000;
      })
      .slice(0, showRecent ? 4 : 2);
    const donePool = jobs.filter((j) => j.status === "completed" && !dismissedIds.includes(j.id));
    const doneRecent = showRecent
      ? donePool.slice(0, 3)
      : active.length === 0
      ? donePool
          .filter((j) => {
            const ts = Date.parse(j.finished_at || j.updated_at || j.created_at);
            return Number.isFinite(ts) && nowMs - ts < 3 * 60 * 1000;
          })
          .slice(0, 1)
      : [];
    return {
      visibleJobs: [...active, ...failedRecent, ...doneRecent],
      finishedCount: donePool.length,
    };
  }, [jobs, dismissedIds, nowMs, showRecent]);

  if (visibleJobs.length === 0 && finishedCount === 0) return null;

  async function handleRetry(jobId: number) {
    setBusyJobId(jobId);
    try {
      await apiFetch(`/api/jobs/${jobId}/retry`, { method: "POST" });
      setDismissedIds((prev) => [...prev, jobId]);
      if (onRefresh) await onRefresh();
    } finally {
      setBusyJobId(null);
    }
  }

  async function handleCancel(jobId: number) {
    setBusyJobId(jobId);
    try {
      await apiFetch(`/api/jobs/${jobId}/cancel`, { method: "POST" });
      if (onRefresh) await onRefresh();
    } finally {
      setBusyJobId(null);
    }
  }

  async function handleDismissJob(jobId: number) {
    setBusyJobId(jobId);
    setDismissedIds((prev) => (prev.includes(jobId) ? prev : [...prev, jobId]));
    setInternalJobs((prev) => prev.filter((j) => j.id !== jobId));
    try {
      await apiFetch(`/api/jobs/${jobId}`, { method: "DELETE" });
      if (onRefresh) await onRefresh();
    } catch {
      // keep locally hidden if already deleted on backend
    } finally {
      setBusyJobId(null);
    }
  }

  return (
    <section
      aria-label="Realtime video pipeline progress"
      aria-live="polite"
      className="space-y-2.5"
    >
      {visibleJobs.length === 0 && finishedCount > 0 && (
        <div className="flex justify-end">
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => setShowRecent(true)}
            className="h-8 rounded-full border-border bg-card px-3.5 text-xs text-muted-foreground shadow-xs hover:text-foreground"
          >
            <Clock className="mr-1.5 h-3.5 w-3.5 text-primary" />
            Show Recent Runs ({finishedCount})
          </Button>
        </div>
      )}

      {visibleJobs.map((job, idx) => {
        const isRunning = job.status === "running";
        const isQueued = job.status === "queued";
        const isFailed = job.status === "failed";
        const isDone = job.status === "completed";
        const rawPct = Number(job.progress_pct ?? 0);
        const pct = Math.max(
          isQueued ? 2 : isRunning ? Math.max(5, rawPct) : 100,
          Math.min(100, isDone ? 100 : rawPct)
        );
        const context = parseJobContext(job);
        const stage =
          job.stage_label ||
          (isQueued
            ? "Waiting in M1 worker queue…"
            : isRunning
            ? "Processing pipeline stage…"
            : isFailed
            ? lastErrorLine(job)
            : "Completed");

        const startIso = job.started_at || job.created_at;
        const endIso = isRunning || isQueued ? undefined : job.finished_at || job.updated_at;
        const startClock = formatClock(startIso);
        const endClock = !isRunning && !isQueued ? formatClock(endIso) : "";
        const durationTxt = formatDuration(startIso, endIso, nowMs);

        const isPublishJob = job.job_type === "publish_reel" || job.job_type === "publish_due";
        const isMultiStage =
          isPublishJob ||
          [
            "generate_script",
            "generate_custom",
            "render_script",
            "auto_perfect_script",
          ].includes(job.job_type);
        const stepDefs = isPublishJob ? PUBLISH_STEPS : PIPELINE_STEPS;
        const activeStepIdx = inferStepIndex(job);

        const logLines = (job.logs || "")
          .split("\n")
          .map((l) => l.trim())
          .filter(Boolean);
        const isExpanded = Boolean(expandedLogs[job.id]);
        const shownLogs = isExpanded ? logLines : logLines.slice(-3);

        return (
          <div
            key={job.id}
            className={`rounded-xl border px-4 py-3.5 shadow-xs transition-colors ${
              isFailed
                ? "border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)]"
                : isRunning || isQueued
                ? "border-primary/40 bg-card"
                : "border-[var(--status-ok)]/40 bg-card"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-2.5">
                {isRunning || isQueued ? (
                  <Loader2 className="h-4 w-4 shrink-0 animate-spin text-primary" />
                ) : isFailed ? (
                  <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--status-danger-text)]" />
                ) : (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--status-ok-text)]" />
                )}
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-mono text-muted-foreground">Job #{job.id}</span>
                    <span className="font-semibold text-foreground truncate">{context}</span>
                    <span className="font-mono text-[10px] text-muted-foreground">
                      ({job.job_type})
                    </span>
                    <Badge
                      variant="outline"
                      className={`font-mono text-[10px] uppercase ${
                        isFailed
                          ? "border-[var(--status-danger)]/40 bg-card/80 text-[var(--status-danger-text)]"
                          : isRunning
                          ? "border-primary/40 bg-[var(--primary-soft)] text-[var(--primary-soft-text)]"
                          : isQueued
                          ? "border-[var(--status-warn)]/40 bg-[var(--status-warn-bg)] text-[var(--status-warn-text)]"
                          : "border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] text-[var(--status-ok-text)]"
                      }`}
                    >
                      {job.status}
                    </Badge>
                  </div>
                  <p className="mt-0.5 truncate text-xs text-foreground/85">{stage}</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {startClock && (
                  <span className="font-mono text-[11px] text-muted-foreground">
                    Start {startClock}
                  </span>
                )}
                {endClock && (
                  <span className="font-mono text-[11px] text-muted-foreground">
                    • End {endClock}
                  </span>
                )}
                {durationTxt && (
                  <span className="rounded-md bg-secondary px-2 py-0.5 font-mono text-[11px] tabular-nums text-foreground">
                    {durationTxt}
                  </span>
                )}
                {(isRunning || isQueued) && (
                  <span className="font-mono text-sm font-bold tabular-nums text-primary">
                    {pct}%
                  </span>
                )}
                {(isRunning || isQueued) && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={busyJobId === job.id}
                    onClick={() => handleCancel(job.id)}
                    className="h-8 border-border bg-card px-2.5 text-[11px] text-muted-foreground hover:text-[var(--status-danger-text)]"
                  >
                    Cancel
                  </Button>
                )}
                {isFailed && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={busyJobId === job.id}
                    onClick={() => handleRetry(job.id)}
                    className="h-9 border-primary/40 bg-card px-2.5 text-[11px] text-primary"
                  >
                    <RotateCcw className="mr-1 h-3 w-3" /> Retry
                  </Button>
                )}
                {(isFailed || isDone) && (
                  <button
                    type="button"
                    aria-label={`Close job ${job.id}`}
                    title="Close job alert"
                    disabled={busyJobId === job.id}
                    onClick={() => void handleDismissJob(job.id)}
                    className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-border bg-card text-muted-foreground hover:border-[var(--status-danger)]/50 hover:text-[var(--status-danger-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </button>
                )}
                {idx === 0 && finishedCount > 0 && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => setShowRecent((prev) => !prev)}
                    className="h-8 border-border bg-card px-2.5 text-[11px] text-muted-foreground"
                  >
                    {showRecent ? "Hide History" : `History (${finishedCount})`}
                  </Button>
                )}
              </div>
            </div>

            {(isRunning || isQueued) && (
              <div
                role="progressbar"
                aria-valuenow={pct}
                aria-valuemin={0}
                aria-valuemax={100}
                className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-secondary"
              >
                <div
                  className="h-full rounded-full bg-primary transition-all duration-300"
                  style={{ width: `${pct}%` }}
                />
              </div>
            )}

            {isMultiStage && (isRunning || isQueued || isFailed || isDone) && (
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {stepDefs.map((st, sIdx) => {
                  const doneStep = isDone || sIdx < activeStepIdx;
                  const activeStep = (isRunning || isQueued) && sIdx === activeStepIdx;
                  const errStep = isFailed && sIdx === activeStepIdx;
                  return (
                    <span
                      key={st.key}
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 font-mono text-[10px] font-medium ${
                        errStep
                          ? "border border-[var(--status-danger)]/40 bg-card text-[var(--status-danger-text)]"
                          : activeStep
                          ? "border border-primary/50 bg-[var(--primary-soft)] text-[var(--primary-soft-text)]"
                          : doneStep
                          ? "border border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] text-[var(--status-ok-text)]"
                          : "border border-border bg-secondary text-muted-foreground"
                      }`}
                    >
                      {doneStep ? "✓" : activeStep ? "●" : errStep ? "✕" : "○"} {st.label}
                    </span>
                  );
                })}
              </div>
            )}

            {shownLogs.length > 0 && (
              <div className="mt-2.5 rounded-lg border border-border bg-secondary/50 p-2.5">
                <div className="mb-1 flex items-center justify-between font-mono text-[10px] text-muted-foreground">
                  <span className="inline-flex items-center gap-1">
                    <Terminal className="h-3 w-3 text-primary" /> REALTIME EVENT LOG ({logLines.length})
                  </span>
                  {logLines.length > 3 && (
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedLogs((prev) => ({ ...prev, [job.id]: !isExpanded }))
                      }
                      className="inline-flex items-center gap-1 text-primary hover:underline"
                    >
                      {isExpanded ? (
                        <>
                          Less <ChevronUp className="h-3 w-3" />
                        </>
                      ) : (
                        <>
                          All Logs <ChevronDown className="h-3 w-3" />
                        </>
                      )}
                    </button>
                  )}
                </div>
                <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-foreground/80">
                  {shownLogs.join("\n")}
                </pre>
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}
