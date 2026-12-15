"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, Loader2, RotateCcw, X } from "lucide-react";
import { apiFetch, type JobItem } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

interface LiveJobsBarProps {
  /** Optional externally managed jobs list (e.g., on /queue). If omitted, polls /api/jobs internally. */
  jobs?: JobItem[];
  onRefresh?: () => Promise<void> | void;
  onJobFinished?: (job: JobItem) => void;
}

function formatElapsed(startIso: string, endIso?: string, nowMs?: number): string {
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
    if (p.title) return String(p.title).slice(0, 48);
    if (p.script_id) return `Script #${p.script_id}`;
    if (p.render_id) return `Render #${p.render_id}`;
    if (p.topic_id) return `Topic #${p.topic_id}`;
  } catch {
    // ignore
  }
  return job.job_type.replaceAll("_", " ");
}

function lastErrorLine(job: JobItem): string {
  const lines = (job.logs || "")
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean);
  const errLine = [...lines].reverse().find((l) => l.includes("ERROR:") || l.includes("failed"));
  return job.stage_label || errLine || "Job failed — inspect logs or retry";
}

export function LiveJobsBar({ jobs: externalJobs, onRefresh, onJobFinished }: LiveJobsBarProps) {
  const [internalJobs, setInternalJobs] = useState<JobItem[]>([]);
  const [busyJobId, setBusyJobId] = useState<number | null>(null);
  const [dismissedIds, setDismissedIds] = useState<number[]>([]);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());
  const prevActiveIdsRef = useRef<Set<number>>(new Set());

  const jobs = externalJobs ?? internalJobs;

  useEffect(() => {
    if (externalJobs !== undefined) return;
    let active = true;
    const fetchJobs = () => {
      apiFetch<JobItem[]>("/api/jobs?limit=15")
        .then((list) => {
          if (active) setInternalJobs(list);
        })
        .catch(() => {});
    };
    fetchJobs();
    const timer = setInterval(fetchJobs, 2000);
    return () => {
      active = false;
      clearInterval(timer);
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
        if (finished && onJobFinished) {
          onJobFinished(finished);
        }
      }
    }
    prevActiveIdsRef.current = currentlyActive;
  }, [jobs, onJobFinished]);

  const visibleJobs = useMemo(() => {
    const active = jobs.filter((j) => j.status === "running" || j.status === "queued");
    const failedRecent = jobs
      .filter((j) => {
        if (j.status !== "failed" || dismissedIds.includes(j.id)) return false;
        const ts = Date.parse(j.updated_at || j.created_at);
        return !Number.isFinite(ts) || nowMs - ts < 30 * 60 * 1000;
      })
      .slice(0, 2);
    const doneRecent =
      active.length === 0
        ? jobs
            .filter((j) => {
              if (j.status !== "completed" || dismissedIds.includes(j.id)) return false;
              const ts = Date.parse(j.updated_at || j.created_at);
              return Number.isFinite(ts) && nowMs - ts < 90 * 1000;
            })
            .slice(0, 1)
        : [];
    return [...active, ...failedRecent, ...doneRecent];
  }, [jobs, dismissedIds, nowMs]);

  if (visibleJobs.length === 0) return null;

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

  return (
    <section
      aria-label="Realtime video pipeline progress"
      aria-live="polite"
      className="space-y-2.5"
    >
      {visibleJobs.map((job) => {
        const isRunning = job.status === "running";
        const isQueued = job.status === "queued";
        const isFailed = job.status === "failed";
        const pct = Math.max(
          isQueued ? 4 : isRunning ? 8 : 100,
          Math.min(100, Number(job.progress_pct ?? (job.status === "completed" ? 100 : 12)))
        );
        const context = parseJobContext(job);
        const stage =
          job.stage_label ||
          (isQueued
            ? "Waiting in worker queue…"
            : isRunning
            ? "Processing pipeline…"
            : isFailed
            ? lastErrorLine(job)
            : "Completed");
        const elapsed = formatElapsed(
          job.created_at,
          isRunning || isQueued ? undefined : job.updated_at,
          nowMs
        );

        return (
          <div
            key={job.id}
            className={`rounded-md border px-4 py-3 transition-colors ${
              isFailed
                ? "border-[#EF4444]/40 bg-[#EF4444]/10"
                : isRunning || isQueued
                ? "border-[#06B6D4]/40 bg-[#101624]"
                : "border-[#10B981]/40 bg-[#10B981]/10"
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
                    <span className="font-mono text-[#64748B]">#{job.id}</span>
                    <span className="font-medium text-[#F8FAFC] truncate">{context}</span>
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
                  <p className="mt-0.5 truncate text-xs text-[#94A3B8]">{stage}</p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                {(isRunning || isQueued) && (
                  <span className="font-mono text-xs font-semibold tabular-nums text-[#06B6D4]">
                    {pct}%
                  </span>
                )}
                {elapsed && (
                  <span className="font-mono text-[11px] tabular-nums text-[#64748B]">
                    {elapsed}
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
                  <>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={busyJobId === job.id}
                      onClick={() => handleRetry(job.id)}
                      className="h-7 border-[#06B6D4]/40 bg-[#090D16] px-2.5 text-[11px] text-[#67E8F9]"
                    >
                      <RotateCcw className="mr-1 h-3 w-3" /> Retry
                    </Button>
                    <button
                      type="button"
                      aria-label={`Dismiss failed job ${job.id}`}
                      onClick={() => setDismissedIds((prev) => [...prev, job.id])}
                      className="inline-flex h-7 w-7 items-center justify-center rounded border border-[#1E293B] bg-[#090D16] text-[#94A3B8] hover:text-[#F8FAFC]"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </>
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
                  className="h-full rounded-full bg-gradient-to-r from-[#06B6D4] to-[#22D3EE] transition-all duration-500"
                  style={{ width: `${pct}%` }}
                />
              </div>
            )}
          </div>
        );
      })}
    </section>
  );
}
