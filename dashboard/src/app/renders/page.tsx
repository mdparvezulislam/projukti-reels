"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Download, Maximize2, RefreshCw, ShieldCheck, Sparkles, Trash2, Wrench } from "lucide-react";
import { apiFetch, outMediaUrl, type JobItem, type RenderItem } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { LiveJobsBar } from "@/components/live-jobs-bar";

export default function RendersPage() {
  const [renders, setRenders] = useState<RenderItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<RenderItem | null>(null);
  const [fullscreenItem, setFullscreenItem] = useState<RenderItem | null>(null);
  const [activeJob, setActiveJob] = useState<JobItem | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<RenderItem[]>("/api/renders");
      setRenders(data);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load renders");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<RenderItem[]>("/api/renders"),
      apiFetch<JobItem[]>("/api/jobs?limit=10"),
    ])
      .then(([data, jobs]) => {
        if (!active) return;
        setRenders(data);
        const live = jobs.find(
          (j) =>
            ["queued", "running"].includes(j.status) &&
            ["render_script", "auto_perfect_script", "fix_rerender", "generate_script", "generate_custom"].includes(
              j.job_type
            )
        );
        if (live) setActiveJob(live);
        setError("");
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load renders");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function runQc(renderId: number) {
    setBusyId(renderId);
    try {
      const res = await apiFetch<{ status: string; qc_score: number }>(
        `/api/renders/${renderId}/qc`,
        { method: "POST" }
      );
      setNotice(`QC complete: ${res.status} (score ${res.qc_score})`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "QC failed");
    } finally {
      setBusyId(null);
    }
  }

  useEffect(() => {
    if (!activeJob || !["queued", "running"].includes(activeJob.status)) return;
    let active = true;
    const timer = setInterval(() => {
      apiFetch<JobItem>(`/api/jobs/${activeJob.id}`)
        .then((job) => {
          if (!active) return;
          setActiveJob(job);
          if (job.status === "completed") {
            setNotice(`Render Job #${job.id} finished!`);
            load();
          } else if (job.status === "failed") {
            setError(`Job #${job.id} failed. Check logs below.`);
          }
        })
        .catch(() => {});
    }, 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [activeJob, load]);

  async function fixRerender(renderId: number) {
    setBusyId(renderId);
    try {
      const res = await apiFetch<{ job_id: number }>(
        `/api/renders/${renderId}/fix-rerender`,
        { method: "POST" }
      );
      const job = await apiFetch<JobItem>(`/api/jobs/${res.job_id}`);
      setActiveJob(job);
      setNotice(`Fix & re-render queued (Job #${res.job_id}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fix & re-render failed");
    } finally {
      setBusyId(null);
    }
  }

  async function upgradeUltraRender(renderId: number) {
    setBusyId(renderId);
    try {
      const res = await apiFetch<{ job_id: number }>(
        `/api/renders/${renderId}/upgrade`,
        { method: "POST" }
      );
      const job = await apiFetch<JobItem>(`/api/jobs/${res.job_id}`);
      setActiveJob(job);
      setNotice(`Ultra 15M quality new render queued (Job #${res.job_id}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upgrade render failed");
    } finally {
      setBusyId(null);
    }
  }

  async function handlePermanentDelete(item: RenderItem) {
    setBusyId(item.id);
    setError("");
    try {
      await apiFetch(`/api/renders/${item.id}`, { method: "DELETE" });
      setRenders((prev) => prev.filter((x) => x.id !== item.id));
      setConfirmDelete(null);
      setNotice(`Render #${item.id} permanently deleted from disk and database.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1E293B] pb-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
            Renders &amp; QC
          </h1>
          <p className="text-xs text-[#94A3B8]">
            1080×1920 VideoToolbox exports • Gemini QC &amp; pHash verified
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          onClick={load}
          className="min-h-[40px] border-[#1E293B] bg-[#101624] text-xs"
        >
          <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> Refresh
        </Button>
      </div>

      {notice && (
        <div role="status" className="rounded-md border border-[#06B6D4]/40 bg-[#06B6D4]/10 px-4 py-2.5 text-sm text-[#67E8F9]">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}

      <LiveJobsBar onJobFinished={() => { void load(); }} onRefresh={load} />

      {activeJob && (
        <div className="space-y-2 rounded-md border border-[#1E293B] bg-[#101624] p-4">
          <div className="flex items-center justify-between font-mono text-xs">
            <span className="text-[#06B6D4]">
              RENDER JOB #{activeJob.id} {activeJob.stage_label ? `• ${activeJob.stage_label}` : ""}
            </span>
            <div className="flex items-center gap-2">
              <span className="text-[#06B6D4]">{activeJob.progress_pct ?? 0}%</span>
              <Badge variant="outline" className="uppercase">{activeJob.status}</Badge>
            </div>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#090D16]">
            <div
              className="h-full rounded-full bg-[#06B6D4] transition-all duration-300"
              style={{ width: `${Math.max(4, activeJob.progress_pct ?? 5)}%` }}
            />
          </div>
          {activeJob.logs && (
            <pre className="overflow-x-auto rounded bg-[#090D16] p-2.5 font-mono text-[11px] text-[#94A3B8]">
              {activeJob.logs}
            </pre>
          )}
        </div>
      )}

      {loading ? (
        <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
          Loading renders…
        </div>
      ) : renders.length === 0 ? (
        <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
          No rendered MP4s yet. Trigger a pipeline run from{" "}
          <Link href="/queue" className="text-[#06B6D4] underline">
            Queue &amp; Topics
          </Link>
          .
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {renders.map((r) => {
            const videoUrl = outMediaUrl(r.final_mp4);
            const posterUrl = outMediaUrl(r.thumbnail_path);
            return (
              <article
                key={r.id}
                className="min-w-0 flex flex-col gap-3 rounded-md border border-[#1E293B] bg-[#101624] p-3.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] text-[#64748B]">#{r.id}</span>
                      <Badge
                        variant="outline"
                        className={`font-mono text-[10px] uppercase ${
                          r.qc_passed
                            ? "border-[#10B981]/40 text-[#10B981]"
                            : "border-[#F59E0B]/40 text-[#F59E0B]"
                        }`}
                      >
                        QC {r.qc_score}
                      </Badge>
                    </div>
                    <h2 className="mt-1 truncate text-sm font-medium text-[#F8FAFC]">
                      {r.script_title || `Script #${r.script_id}`}
                    </h2>
                  </div>
                  <span className="shrink-0 font-mono text-[11px] tabular-nums text-[#94A3B8]">
                    {r.duration_sec.toFixed(1)}s
                  </span>
                </div>

                {videoUrl && (
                  <div className="mx-auto aspect-[9/16] w-full max-w-[220px] overflow-hidden rounded border border-[#1E293B] bg-black">
                    <video
                      controls
                      playsInline
                      preload="metadata"
                      poster={posterUrl || undefined}
                      src={videoUrl}
                      className="h-full w-full object-contain"
                    />
                  </div>
                )}

                <div className="flex items-center justify-between rounded bg-[#090D16] px-2.5 py-1.5 font-mono text-[10px] text-[#94A3B8]">
                  <span>{r.resolution}</span>
                  <span className="truncate pl-2">{r.llm_fix_notes || "QC Ready"}</span>
                </div>

                <div className="mt-auto flex flex-wrap items-center gap-1.5">
                  {videoUrl && (
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => setFullscreenItem(r)}
                      aria-label={`Fullscreen preview render ${r.id}`}
                      className="min-h-[38px] border-[#1E293B] bg-[#090D16] px-2.5 text-xs"
                    >
                      <Maximize2 className="h-3.5 w-3.5" />
                    </Button>
                  )}
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busyId === r.id}
                    onClick={() => runQc(r.id)}
                    className="min-h-[38px] border-[#1E293B] bg-[#090D16] px-2.5 text-xs"
                  >
                    <ShieldCheck className="mr-1 h-3.5 w-3.5" /> QC
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busyId === r.id}
                    onClick={() => upgradeUltraRender(r.id)}
                    className="min-h-[38px] border-[#06B6D4]/40 bg-[#06B6D4]/10 px-2.5 text-xs text-[#67E8F9] hover:bg-[#06B6D4]/20"
                  >
                    <Sparkles className="mr-1 h-3.5 w-3.5" /> Ultra
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busyId === r.id}
                    onClick={() => fixRerender(r.id)}
                    className="min-h-[38px] border-[#1E293B] bg-[#090D16] px-2.5 text-xs"
                  >
                    <Wrench className="mr-1 h-3.5 w-3.5" /> Fix
                  </Button>
                  <Link
                    href={`/studio/${r.script_id}`}
                    className="inline-flex min-h-[38px] items-center rounded-md border border-[#1E293B] bg-[#090D16] px-2.5 text-xs text-[#E2E8F0] hover:bg-[#161F33]"
                  >
                    Edit
                  </Link>
                  {posterUrl && (
                    <a
                      href={posterUrl}
                      download={`cover_${r.script_id}.jpg`}
                      aria-label={`Download cover thumbnail for render ${r.id}`}
                      className="inline-flex min-h-[38px] items-center gap-1 rounded-md border border-[#1E293B] bg-[#090D16] px-2.5 text-xs text-[#94A3B8] hover:bg-[#161F33] hover:text-[#F8FAFC]"
                    >
                      <Download className="h-3.5 w-3.5" /> Cover
                    </a>
                  )}
                  {videoUrl && (
                    <a
                      href={videoUrl}
                      download={`projukti_reel_${r.script_id}.mp4`}
                      aria-label={`Download MP4 video for render ${r.id}`}
                      className="inline-flex min-h-[38px] items-center gap-1 rounded-md border border-[#1E293B] bg-[#090D16] px-2.5 text-xs text-[#94A3B8] hover:bg-[#161F33] hover:text-[#F8FAFC]"
                    >
                      <Download className="h-3.5 w-3.5" /> MP4
                    </a>
                  )}
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busyId === r.id}
                    onClick={() => setConfirmDelete(r)}
                    aria-label={`Delete render ${r.id} permanently`}
                    className="min-h-[38px] border-[#EF4444]/40 bg-[#EF4444]/10 px-2.5 text-xs text-[#FCA5A5] hover:bg-[#EF4444]/20"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                  {r.qc_passed === 1 && (
                    <Link
                      href={`/publish?render_id=${r.id}`}
                      className="ml-auto inline-flex min-h-[38px] items-center rounded-md bg-[#06B6D4] px-3 text-xs font-semibold text-[#041016] hover:bg-[#22D3EE]"
                    >
                      Publish →
                    </Link>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Fullscreen Theater Video Preview */}
      <Dialog open={fullscreenItem !== null} onOpenChange={(open) => !open && setFullscreenItem(null)}>
        <DialogContent className="max-w-lg border-[#1E293B] bg-[#090D16] p-4 text-[#F8FAFC]">
          <DialogHeader>
            <DialogTitle className="text-sm">
              #{fullscreenItem?.id} — {fullscreenItem?.script_title || `Script #${fullscreenItem?.script_id}`}
            </DialogTitle>
          </DialogHeader>
          {fullscreenItem && (
            <div className="mx-auto aspect-[9/16] h-[78dvh] max-h-[820px] overflow-hidden rounded border border-[#1E293B] bg-black">
              <video
                controls
                autoPlay
                playsInline
                src={outMediaUrl(fullscreenItem.final_mp4)}
                className="h-full w-full object-contain"
              />
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Permanent Delete Confirmation */}
      <Dialog open={confirmDelete !== null} onOpenChange={(open) => !open && setConfirmDelete(null)}>
        <DialogContent className="border-[#1E293B] bg-[#101624] text-[#F8FAFC]">
          <DialogHeader>
            <DialogTitle>Delete Render #{confirmDelete?.id} Permanently?</DialogTitle>
            <DialogDescription className="text-[#94A3B8]">
              This will permanently remove the rendered MP4 file, cover thumbnail, and database record from disk. This action cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setConfirmDelete(null)}
              className="border-[#334155] bg-[#161F33]"
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={busyId !== null}
              onClick={() => confirmDelete && handlePermanentDelete(confirmDelete)}
              className="bg-[#EF4444] font-semibold text-white hover:bg-[#DC2626]"
            >
              Delete Permanently
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
