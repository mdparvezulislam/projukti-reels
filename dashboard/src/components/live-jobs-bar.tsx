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
            className="h-8 border-[#1E293B] bg-[#101624] text-xs text-[#94A3B8] hover:text-[#F8FAFC]"
          >
            <Clock className="mr-1.5 h-3.5 w-3.5 text-[#06B6D4]" />
            Show Recent Pipeline Runs ({finishedCount})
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

        const isMultiStage = [
          "generate_script",
          "generate_custom",
          "render_script",
          "auto_perfect_script",
        ].includes(job.job_type);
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
            className={`rounded-md border px-4 py-3.5 transition-colors ${
              isFailed
                ? "border-[#EF4444]/40 bg-[#EF4444]/10"
                : isRunning || isQueued
                ? "border-[#06B6D4]/45 bg-[#101624]"
                : "border-[#10B981]/40 bg-[#101624]"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex min-w-0 items-center gap-2.5">
                {isRunning || isQueued ? (
                  <Loader2 className="h-4 w-4 shrink-0 animate-spin text-[#06B6D4]" />
                ) : isFailed ? (
                  <AlertTriangle className="h-4 w-4 shrink-0 text-[#EF4444]" />
                ) : (
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-[#10B981]" />
                )}
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="font-mono text-[#64748B]">Job #{job.id}</span>
                    <span className="font-semibold text-[#F8FAFC] truncate">{context}</span>
                    <span className="font-mono text-[10px] text-[#64748B]">
                      ({job.job_type})
                    </span>
                    <Badge
                      variant="outline"
                      className={`font-mono text-[10px] uppercase ${
                        isFailed
                          ? "border-[#EF4444]/50 text-[#FCA5A5]"
                          : isRunning
                          ? "border-[#06B6D4]/50 text-[#67E8F9]"
                          : isQueued
                          ? "border-[#F59E0B]/50 text-[#FCD34D]"
                          : "border-[#10B981]/50 text-[#6EE7B7]"
                      }`}
                    >
                      {job.status}
                    </Badge>
                  </div>
                  <p className="mt-0.5 truncate text-xs text-[#E2E8F0]">{stage}</p>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {startClock && (
                  <span className="font-mono text-[11px] text-[#94A3B8]">
                    Start {startClock}
                  </span>
                )}
                {endClock && (
                  <span className="font-mono text-[11px] text-[#94A3B8]">
                    • End {endClock}
                  </span>
                )}
                {durationTxt && (
                  <span className="rounded bg-[#090D16] px-2 py-0.5 font-mono text-[11px] tabular-nums text-[#CBD5E1]">
                    {durationTxt}
                  </span>
                )}
                {(isRunning || isQueued) && (
                  <span className="font-mono text-sm font-bold tabular-nums text-[#06B6D4]">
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
                    className="h-7 border-[#334155] bg-[#090D16] px-2 text-[11px] text-[#94A3B8] hover:text-[#FCA5A5]"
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
                    className="h-9 border-[#06B6D4]/40 bg-[#090D16] px-2.5 text-[11px] text-[#67E8F9]"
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
                    className="inline-flex h-9 w-9 items-center justify-center rounded border border-[#1E293B] bg-[#090D16] text-[#94A3B8] hover:border-[#EF4444]/50 hover:text-[#F8FAFC] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#06B6D4]"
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
                    className="h-7 border-[#1E293B] bg-[#090D16] px-2 text-[11px] text-[#94A3B8]"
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
                className="mt-2.5 h-2 w-full overflow-hidden rounded-full bg-[#090D16]"
              >
                <div
                  className="h-full rounded-full bg-gradient-to-r from-[#06B6D4] to-[#22D3EE] transition-all duration-300"
                  style={{ width: `${pct}%` }}
                />
              </div>
            )}

            {isMultiStage && (isRunning || isQueued || isFailed || isDone) && (
              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {PIPELINE_STEPS.map((st, sIdx) => {
                  const doneStep = isDone || sIdx < activeStepIdx;
                  const activeStep = (isRunning || isQueued) && sIdx === activeStepIdx;
                  const errStep = isFailed && sIdx === activeStepIdx;
                  return (
                    <span
                      key={st.key}
                      className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[10px] ${
                        errStep
                          ? "border border-[#EF4444]/50 bg-[#EF4444]/15 text-[#FCA5A5]"
                          : activeStep
                          ? "border border-[#06B6D4]/60 bg-[#06B6D4]/20 text-[#67E8F9]"
                          : doneStep
                          ? "border border-[#10B981]/40 bg-[#10B981]/15 text-[#6EE7B7]"
                          : "border border-[#1E293B] bg-[#090D16] text-[#64748B]"
                      }`}
                    >
                      {doneStep ? "✓" : activeStep ? "●" : errStep ? "✕" : "○"} {st.label}
                    </span>
                  );
                })}
              </div>
            )}

            {shownLogs.length > 0 && (
              <div className="mt-2.5 rounded border border-[#1E293B] bg-[#090D16] p-2.5">
                <div className="mb-1 flex items-center justify-between font-mono text-[10px] text-[#64748B]">
                  <span className="inline-flex items-center gap-1">
                    <Terminal className="h-3 w-3 text-[#06B6D4]" /> REALTIME EVENT LOG ({logLines.length})
                  </span>
                  {logLines.length > 3 && (
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedLogs((prev) => ({ ...prev, [job.id]: !isExpanded }))
                      }
                      className="inline-flex items-center gap-1 text-[#06B6D4] hover:underline"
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
                <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-[#94A3B8]">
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
