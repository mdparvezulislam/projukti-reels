"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  Download,
  ExternalLink,
  Film,
  HardDrive,
  Maximize2,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Wrench,
} from "lucide-react";
import {
  apiFetch,
  outMediaUrl,
  type AgentReportsResponse,
  type RenderItem,
} from "@/lib/api";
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

type FilterKey = "all" | "playable" | "published" | "needs_qc";

function formatRelativeDate(iso: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const diffMin = Math.round((Date.now() - d.getTime()) / 60000);
  if (diffMin < 1) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function isPlayable(r: RenderItem): boolean {
  if (typeof r.has_local_video === "boolean") return r.has_local_video;
  return Boolean(r.final_mp4);
}

function isCleanedPublished(r: RenderItem): boolean {
  return r.status === "published_cleaned" || (!isPlayable(r) && Boolean(r.publications?.some((p) => p.status === "published" || p.status === "published_sandbox")));
}

function platformLabel(platform: string): string {
  if (platform === "facebook") return "Facebook";
  if (platform === "youtube") return "YouTube";
  return platform;
}

export default function RendersPage() {
  const [renders, setRenders] = useState<RenderItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [filter, setFilter] = useState<FilterKey>("all");
  const [search, setSearch] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<RenderItem | null>(null);
  const [fullscreenItem, setFullscreenItem] = useState<RenderItem | null>(null);
  const [agentModal, setAgentModal] = useState<RenderItem | null>(null);
  const [agentData, setAgentData] = useState<AgentReportsResponse | null>(null);
  const [agentLoading, setAgentLoading] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const openAgentModal = useCallback(async (item: RenderItem) => {
    setAgentModal(item);
    setAgentData(null);
    setAgentLoading(true);
    try {
      const res = await apiFetch<AgentReportsResponse>(
        `/api/renders/${item.id}/agent-reports`
      );
      setAgentData(res);
    } catch {
      setAgentData(null);
    } finally {
      setAgentLoading(false);
    }
  }, []);

  const handleFixFailedScenes = useCallback(async (renderId: number) => {
    setBusyId(renderId);
    try {
      const res = await apiFetch<{
        job_id: number;
        failing_visual_scenes: number[];
        failing_voice_scenes: number[];
      }>(`/api/renders/${renderId}/fix-failed-scenes`, { method: "POST" });
      const count = res.failing_visual_scenes.length + res.failing_voice_scenes.length;
      setNotice(
        `Queued selective repair (Job #${res.job_id}) for ${count || "all"} flagged scene(s) on Render #${renderId}.`
      );
      setAgentModal(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue scene repair");
    } finally {
      setBusyId(null);
    }
  }, []);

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
    apiFetch<RenderItem[]>("/api/renders")
      .then((data) => {
        if (!active) return;
        setRenders(data);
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

  const counts = useMemo(() => {
    const playable = renders.filter(isPlayable).length;
    const published = renders.filter(isCleanedPublished).length;
    const needsQc = renders.filter((r) => isPlayable(r) && !r.qc_passed).length;
    return { all: renders.length, playable, published, needsQc };
  }, [renders]);

  const visibleRenders = useMemo(() => {
    const q = search.trim().toLowerCase();
    return renders.filter((r) => {
      if (filter === "playable" && !isPlayable(r)) return false;
      if (filter === "published" && !isCleanedPublished(r)) return false;
      if (filter === "needs_qc" && !(isPlayable(r) && !r.qc_passed)) return false;
      if (!q) return true;
      const hay = `#${r.id} ${r.script_title || ""} ${r.status || ""}`.toLowerCase();
      return hay.includes(q);
    });
  }, [renders, filter, search]);

  async function runQc(renderId: number) {
    setBusyId(renderId);
    setError("");
    try {
      const res = await apiFetch<{ status: string; qc_score: number }>(
        `/api/renders/${renderId}/qc`,
        { method: "POST" }
      );
      setNotice(`QC complete for #${renderId}: ${res.status} (score ${res.qc_score})`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "QC failed");
    } finally {
      setBusyId(null);
    }
  }

  async function fixRerender(renderId: number) {
    setBusyId(renderId);
    setError("");
    try {
      const res = await apiFetch<{ job_id: number }>(
        `/api/renders/${renderId}/fix-rerender`,
        { method: "POST" }
      );
      setNotice(`Fix & re-render queued (Job #${res.job_id}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Fix & re-render failed");
    } finally {
      setBusyId(null);
    }
  }

  async function upgradeUltraRender(renderId: number) {
    setBusyId(renderId);
    setError("");
    try {
      const res = await apiFetch<{ job_id: number }>(
        `/api/renders/${renderId}/upgrade`,
        { method: "POST" }
      );
      setNotice(`Ultra quality render queued (Job #${res.job_id}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upgrade render failed");
    } finally {
      setBusyId(null);
    }
  }

  async function rerenderFromScript(render: RenderItem) {
    setBusyId(render.id);
    setError("");
    try {
      const res = await apiFetch<{ job_id: number }>(
        `/api/renders/start/${render.script_id}`,
        {
          method: "POST",
          body: JSON.stringify({ quality: "high", regenerate_visuals: true, regenerate_voices: false }),
        }
      );
      setNotice(`Fresh re-render queued for Script #${render.script_id} (Job #${res.job_id}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-render failed");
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

  const filterTabs: { key: FilterKey; label: string; count: number }[] = [
    { key: "all", label: "All", count: counts.all },
    { key: "playable", label: "Ready to Play", count: counts.playable },
    { key: "published", label: "Published & Cleaned", count: counts.published },
    { key: "needs_qc", label: "Needs QC", count: counts.needsQc },
  ];

  return (
    <div className="space-y-5">
      {/* Header */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div className="min-w-0">
          <h1 className="text-[22px] font-semibold tracking-tight text-foreground">
            Renders &amp; QC
          </h1>
          <p className="text-xs text-muted-foreground">
            1080×1920 VideoToolbox exports • Auto-cleaned after live publish to protect M1 storage
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          onClick={load}
          className="min-h-[44px] border-border bg-card text-xs font-medium hover:bg-secondary lg:min-h-[40px]"
        >
          <RefreshCw className="mr-1.5 h-3.5 w-3.5" /> Refresh
        </Button>
      </header>

      {/* Filter Toolbar + Search */}
      <section aria-label="Render filters" className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-border bg-card p-1 shadow-xs">
          {filterTabs.map((t) => {
            const active = filter === t.key;
            return (
              <button
                key={t.key}
                type="button"
                onClick={() => setFilter(t.key)}
                aria-pressed={active}
                className={`inline-flex min-h-[38px] items-center gap-1.5 rounded-lg px-3 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                  active
                    ? "bg-[var(--primary-soft)] text-primary"
                    : "text-muted-foreground hover:bg-secondary hover:text-foreground"
                }`}
              >
                <span>{t.label}</span>
                <span className={`rounded-full px-1.5 py-0.5 font-mono text-[10px] tabular-nums ${
                  active ? "bg-primary/15 text-primary" : "bg-secondary text-muted-foreground"
                }`}>
                  {t.count}
                </span>
              </button>
            );
          })}
        </div>

        <div className="relative w-full sm:w-64">
          <label htmlFor="renders-search" className="sr-only">
            Search renders by title or ID
          </label>
          <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
          <input
            id="renders-search"
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search title or #ID…"
            className="min-h-[42px] w-full rounded-xl border border-border bg-card pl-9 pr-3 text-xs text-foreground shadow-xs placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
        </div>
      </section>

      {notice && (
        <div role="status" aria-live="polite" className="rounded-xl border border-primary/30 bg-[var(--primary-soft)] px-4 py-2.5 text-sm text-primary">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-xl border border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-4 py-2.5 text-sm text-[var(--status-danger-text)]">
          {error}
        </div>
      )}

      <LiveJobsBar
        onJobFinished={(job) => {
          if (job.status === "completed") {
            setNotice(`Pipeline Job #${job.id} finished!`);
          } else if (job.status === "failed") {
            setError(`Job #${job.id} failed. Check logs above.`);
          }
          void load();
        }}
        onRefresh={load}
      />

      {loading ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" aria-busy="true" aria-label="Loading renders">
          {[1, 2, 3].map((n) => (
            <div key={n} className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4 shadow-xs">
              <div className="h-4 w-28 animate-pulse rounded bg-secondary" />
              <div className="h-5 w-4/5 animate-pulse rounded bg-secondary" />
              <div className="mx-auto aspect-[9/16] w-full max-w-[230px] animate-pulse rounded-lg bg-secondary" />
              <div className="h-9 w-full animate-pulse rounded-lg bg-secondary" />
            </div>
          ))}
        </div>
      ) : visibleRenders.length === 0 ? (
        <div className="rounded-xl border border-border bg-card p-10 text-center shadow-xs">
          <Film className="mx-auto h-8 w-8 text-muted-foreground" />
          <p className="mt-3 text-sm font-medium text-foreground">
            {renders.length === 0 ? "No rendered MP4s yet" : "No renders match this filter"}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {renders.length === 0 ? (
              <>
                Trigger a pipeline run from{" "}
                <Link href="/queue" className="font-medium text-primary underline">
                  Queue &amp; Topics
                </Link>
                .
              </>
            ) : (
              "Try switching back to All or clearing your search."
            )}
          </p>
          {renders.length > 0 && (
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setFilter("all");
                setSearch("");
              }}
              className="mt-4 min-h-[40px] border-border bg-background text-xs"
            >
              Show All Renders
            </Button>
          )}
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {visibleRenders.map((r) => {
            const playable = isPlayable(r);
            const cleaned = isCleanedPublished(r);
            const videoUrl = playable ? outMediaUrl(r.final_mp4) : "";
            const posterUrl = r.has_thumbnail !== false ? outMediaUrl(r.thumbnail_path) : "";
            const livePubs = (r.publications || []).filter(
              (p) => (p.status === "published" || p.status === "published_sandbox") && Boolean(p.url)
            );
            const primaryLiveUrl = livePubs.find((p) => p.mode === "live")?.url || livePubs[0]?.url || "";
            const totalViews = (r.publications || []).reduce((sum, p) => sum + (p.plays_count || 0), 0);
            const totalLikes = (r.publications || []).reduce((sum, p) => sum + (p.likes_count || 0), 0);
            const totalComments = (r.publications || []).reduce((sum, p) => sum + (p.comments_count || 0), 0);

            return (
              <article
                key={r.id}
                className="flex min-w-0 flex-col gap-3 rounded-xl border border-border bg-card p-4 shadow-xs transition-shadow hover:shadow-sm"
              >
                {/* Top Meta Row */}
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-[11px] font-medium text-muted-foreground">
                        #{r.id}
                      </span>
                      <Badge
                        variant="outline"
                        className={`font-mono text-[10px] uppercase ${
                          r.qc_passed
                            ? "border-[var(--status-ok)]/30 bg-[var(--status-ok-bg)] text-[var(--status-ok-text)]"
                            : "border-[var(--status-warn)]/30 bg-[var(--status-warn-bg)] text-[var(--status-warn-text)]"
                        }`}
                      >
                        QC {r.qc_score}
                      </Badge>
                      {r.agent_summary && r.agent_summary.stages_reported > 0 ? (
                        <button
                          type="button"
                          onClick={() => openAgentModal(r)}
                          aria-label={`Inspect AI agent verdicts for render #${r.id}`}
                          className={`inline-flex items-center rounded-full border px-2 py-0.5 font-mono text-[10px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                            r.agent_summary.all_passed
                              ? "border-[var(--status-ok)]/30 bg-[var(--status-ok-bg)] text-[var(--status-ok-text)] hover:opacity-85"
                              : "border-[var(--status-warn)]/30 bg-[var(--status-warn-bg)] text-[var(--status-warn-text)] hover:opacity-85"
                          }`}
                        >
                          Agents {r.agent_summary.stages_passed}/{r.agent_summary.stages_reported}
                        </button>
                      ) : null}
                      {playable ? (
                        <Badge
                          variant="outline"
                          className="border-primary/30 bg-[var(--primary-soft)] font-mono text-[10px] text-primary"
                        >
                          <Play className="mr-1 h-2.5 w-2.5" /> Ready
                        </Badge>
                      ) : cleaned ? (
                        <Badge
                          variant="outline"
                          className="border-[var(--status-ok)]/30 bg-[var(--status-ok-bg)] font-mono text-[10px] text-[var(--status-ok-text)]"
                        >
                          <CheckCircle2 className="mr-1 h-2.5 w-2.5" /> Live &amp; Cleaned
                        </Badge>
                      ) : (
                        <Badge
                          variant="outline"
                          className="border-[var(--status-warn)]/30 bg-[var(--status-warn-bg)] font-mono text-[10px] text-[var(--status-warn-text)]"
                        >
                          File Cleaned
                        </Badge>
                      )}
                    </div>
                    <h2 className="mt-1.5 line-clamp-2 min-h-[2.5rem] text-sm font-semibold leading-snug text-foreground">
                      {r.script_title || `Script #${r.script_id}`}
                    </h2>
                  </div>
                  <div className="shrink-0 text-right">
                    <div className="font-mono text-xs font-medium tabular-nums text-foreground">
                      {r.duration_sec.toFixed(1)}s
                    </div>
                    <div className="font-mono text-[10px] text-muted-foreground">
                      {formatRelativeDate(r.created_at)}
                    </div>
                  </div>
                </div>

                {/* Consistent 9:16 Visual Stage */}
                {playable && videoUrl ? (
                  <div className="relative mx-auto aspect-[9/16] w-full max-w-[232px] overflow-hidden rounded-lg border border-border bg-[#0F172A]">
                    <video
                      controls
                      playsInline
                      preload="metadata"
                      poster={posterUrl || undefined}
                      src={videoUrl}
                      className="h-full w-full object-contain"
                    />
                    <button
                      type="button"
                      onClick={() => setFullscreenItem(r)}
                      aria-label={`Open fullscreen preview for render ${r.id}`}
                      className="absolute right-2 top-2 inline-flex h-8 w-8 items-center justify-center rounded-full bg-black/65 text-white backdrop-blur-sm transition-colors hover:bg-black/85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <Maximize2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ) : (
                  <div className="mx-auto flex aspect-[9/16] w-full max-w-[232px] flex-col items-center justify-between rounded-lg border border-dashed border-border bg-secondary/70 p-4 text-center">
                    <div className="flex w-full items-center justify-between font-mono text-[10px] text-muted-foreground">
                      <span>{r.resolution}</span>
                      <span>{(r.language || "bn").toUpperCase()}</span>
                    </div>

                    <div className="flex flex-col items-center gap-2">
                      <div className={`flex h-12 w-12 items-center justify-center rounded-full ${
                        cleaned
                          ? "bg-[var(--status-ok-bg)] text-[var(--status-ok-text)]"
                          : "bg-[var(--status-warn-bg)] text-[var(--status-warn-text)]"
                      }`}>
                        {cleaned ? <CheckCircle2 className="h-6 w-6" /> : <HardDrive className="h-6 w-6" />}
                      </div>
                      <p className="text-xs font-semibold text-foreground">
                        {cleaned ? "Published Live & Cleaned" : "Local MP4 Removed"}
                      </p>
                      <p className="text-[11px] leading-relaxed text-muted-foreground">
                        {cleaned
                          ? "Disk space was auto-freed after publishing. Open the live Reel below or re-render anytime."
                          : "Local export file is missing from disk. Click Re-render to recreate it from the script."}
                      </p>
                    </div>

                    <div className="w-full space-y-1.5">
                      {livePubs.length > 0 ? (
                        livePubs.slice(0, 2).map((pub, i) => (
                          <a
                            key={`${pub.platform}-${i}`}
                            href={pub.url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex min-h-[36px] w-full items-center justify-center gap-1.5 rounded-lg border border-border bg-card px-2.5 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:text-primary"
                          >
                            <span>Watch on {platformLabel(pub.platform)}</span>
                            <ExternalLink className="h-3 w-3 shrink-0" />
                          </a>
                        ))
                      ) : (
                        <div className="rounded-lg bg-card/70 px-2.5 py-1.5 font-mono text-[10px] text-muted-foreground">
                          No live link recorded
                        </div>
                      )}
                      {(totalViews > 0 || totalLikes > 0 || totalComments > 0) && (
                        <div className="flex items-center justify-center gap-3 pt-1 font-mono text-[10px] tabular-nums text-muted-foreground">
                          <span>{totalViews.toLocaleString()} views</span>
                          <span>{totalLikes.toLocaleString()} likes</span>
                          <span>{totalComments.toLocaleString()} cmt</span>
                        </div>
                      )}
                    </div>
                  </div>
                )}

                {/* Telemetry Footer Strip */}
                <div className="flex items-center justify-between gap-2 rounded-lg bg-secondary/70 px-2.5 py-1.5 font-mono text-[10px] text-muted-foreground">
                  <span className="shrink-0">{r.resolution}</span>
                  <span className="truncate">
                    {cleaned ? "Auto-cleaned after publish" : r.llm_fix_notes || "QC Ready"}
                  </span>
                </div>

                {/* Context-Aware Action Row */}
                <div className="mt-auto flex flex-wrap items-center gap-1.5">
                  {playable ? (
                    <>
                      <Button
                        type="button"
                        variant="outline"
                        disabled={busyId === r.id}
                        onClick={() => runQc(r.id)}
                        className="min-h-[40px] border-border bg-background px-2.5 text-xs hover:bg-secondary"
                      >
                        <ShieldCheck className="mr-1 h-3.5 w-3.5" /> QC
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        disabled={busyId === r.id}
                        onClick={() => upgradeUltraRender(r.id)}
                        className="min-h-[40px] border-primary/35 bg-[var(--primary-soft)] px-2.5 text-xs text-primary hover:bg-[var(--primary-soft)]"
                      >
                        <Sparkles className="mr-1 h-3.5 w-3.5" /> Ultra
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        disabled={busyId === r.id}
                        onClick={() => fixRerender(r.id)}
                        className="min-h-[40px] border-border bg-background px-2.5 text-xs hover:bg-secondary"
                      >
                        <Wrench className="mr-1 h-3.5 w-3.5" /> Fix
                      </Button>
                      <Link
                        href={`/studio/${r.script_id}`}
                        className="inline-flex min-h-[40px] items-center rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-secondary"
                      >
                        Edit
                      </Link>
                      {posterUrl && (
                        <a
                          href={posterUrl}
                          download={`cover_${r.script_id}.jpg`}
                          aria-label={`Download cover thumbnail for render ${r.id}`}
                          className="inline-flex min-h-[40px] items-center gap-1 rounded-md border border-border bg-background px-2.5 text-xs text-muted-foreground hover:bg-secondary hover:text-foreground"
                        >
                          <Download className="h-3.5 w-3.5" />
                        </a>
                      )}
                      {videoUrl && (
                        <a
                          href={videoUrl}
                          download={`projukti_reel_${r.script_id}.mp4`}
                          aria-label={`Download MP4 video for render ${r.id}`}
                          className="inline-flex min-h-[40px] items-center gap-1 rounded-md border border-border bg-background px-2.5 text-xs text-muted-foreground hover:bg-secondary hover:text-foreground"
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
                        className="min-h-[40px] border-[var(--status-danger)]/35 bg-[var(--status-danger-bg)] px-2.5 text-xs text-[var(--status-danger-text)] hover:bg-[var(--status-danger-bg)]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                      {r.qc_passed === 1 && (
                        <Link
                          href={`/publish?render_id=${r.id}`}
                          className="ml-auto inline-flex min-h-[40px] items-center rounded-md bg-primary px-3.5 text-xs font-semibold text-primary-foreground transition-colors hover:bg-[var(--primary-hover)]"
                        >
                          Publish →
                        </Link>
                      )}
                    </>
                  ) : (
                    <>
                      <Button
                        type="button"
                        variant="outline"
                        disabled={busyId === r.id}
                        onClick={() => rerenderFromScript(r)}
                        className="min-h-[38px] border-border bg-background px-2 text-xs font-medium hover:bg-secondary"
                      >
                        <RotateCcw className="mr-1 h-3.5 w-3.5" /> Re-render
                      </Button>
                      <Link
                        href={`/studio/${r.script_id}`}
                        className="inline-flex min-h-[38px] items-center rounded-md border border-border bg-background px-2 text-xs font-medium text-foreground transition-colors hover:bg-secondary"
                      >
                        Script
                      </Link>
                      <Button
                        type="button"
                        variant="outline"
                        disabled={busyId === r.id}
                        onClick={() => setConfirmDelete(r)}
                        aria-label={`Delete render ${r.id} permanently`}
                        className="min-h-[38px] border-[var(--status-danger)]/35 bg-[var(--status-danger-bg)] px-2 text-xs text-[var(--status-danger-text)] hover:bg-[var(--status-danger-bg)]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                      {primaryLiveUrl && (
                        <a
                          href={primaryLiveUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="ml-auto inline-flex min-h-[38px] items-center gap-1 rounded-md bg-primary px-2.5 text-xs font-semibold text-primary-foreground transition-colors hover:bg-[var(--primary-hover)]"
                        >
                          Live <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                    </>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Fullscreen Theater Video Preview */}
      <Dialog open={fullscreenItem !== null} onOpenChange={(open) => !open && setFullscreenItem(null)}>
        <DialogContent className="w-[92vw] max-w-md overflow-hidden border-border bg-card p-4 text-foreground">
          <DialogHeader className="pr-6">
            <DialogTitle className="line-clamp-2 text-sm">
              #{fullscreenItem?.id} — {fullscreenItem?.script_title || `Script #${fullscreenItem?.script_id}`}
            </DialogTitle>
          </DialogHeader>
          {fullscreenItem && isPlayable(fullscreenItem) && (
            <div className="mx-auto aspect-[9/16] max-h-[76dvh] w-auto max-w-full overflow-hidden rounded-lg border border-border bg-[#0F172A]">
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
        <DialogContent className="border-border bg-card text-foreground">
          <DialogHeader>
            <DialogTitle>Delete Render #{confirmDelete?.id} Permanently?</DialogTitle>
            <DialogDescription className="text-muted-foreground">
              This will permanently remove the render record and any remaining local media files from disk. This action cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setConfirmDelete(null)}
              className="min-h-[40px] border-[var(--border-strong)] bg-secondary"
            >
              Cancel
            </Button>
            <Button
              type="button"
              disabled={busyId !== null}
              onClick={() => confirmDelete && handlePermanentDelete(confirmDelete)}
              className="min-h-[40px] bg-[var(--status-danger)] font-semibold text-white hover:bg-[var(--status-danger)]/90"
            >
              Delete Permanently
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={agentModal !== null} onOpenChange={(open) => !open && setAgentModal(null)}>
        <DialogContent className="max-w-lg border-border bg-card text-foreground">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-base">
              <ShieldCheck className="h-4 w-4 text-primary" />
              AI Agent Verifier Council — Render #{agentModal?.id}
            </DialogTitle>
            <DialogDescription className="text-muted-foreground">
              {agentData
                ? `${agentData.stages_passed}/${agentData.stages_reported} stages passed • Overall ${agentData.overall_score}/100 • Mode: ${agentData.mode}`
                : "Loading per-stage verification verdicts..."}
            </DialogDescription>
          </DialogHeader>
          {agentLoading ? (
            <div className="py-6 text-center text-sm text-muted-foreground">
              Loading agent reports...
            </div>
          ) : !agentData || agentData.stages.length === 0 ? (
            <div className="py-6 text-center text-sm text-muted-foreground">
              No agent verdicts recorded yet for this render.
            </div>
          ) : (
            <div className="max-h-[55vh] space-y-2 overflow-y-auto pr-1">
              {agentData.stages.map((st) => (
                <div
                  key={st.stage}
                  className="rounded-lg border border-border bg-secondary/40 p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">{st.agent_name}</span>
                    <div className="flex items-center gap-1.5">
                      {st.repairs > 0 ? (
                        <Badge variant="outline" className="font-mono text-[10px]">
                          {st.repairs} repaired
                        </Badge>
                      ) : null}
                      <Badge
                        variant="outline"
                        className={`font-mono text-[10px] ${
                          st.passed
                            ? "border-[var(--status-ok)]/30 bg-[var(--status-ok-bg)] text-[var(--status-ok-text)]"
                            : "border-[var(--status-warn)]/30 bg-[var(--status-warn-bg)] text-[var(--status-warn-text)]"
                        }`}
                      >
                        {st.score.toFixed(0)}/100
                      </Badge>
                    </div>
                  </div>
                  <div className="mt-1 font-mono text-[10px] text-muted-foreground">
                    {st.checks} check(s) • {st.model_used}
                  </div>
                  {st.issues.length > 0 ? (
                    <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[11px] text-muted-foreground">
                      {st.issues.map((iss, idx) => (
                        <li key={`${st.stage}-${idx}`}>{iss}</li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              ))}
            </div>
          )}
          <DialogFooter className="gap-2 sm:gap-2">
            {agentData && !agentData.all_passed && agentModal ? (
              <Button
                type="button"
                disabled={busyId !== null}
                onClick={() => handleFixFailedScenes(agentModal.id)}
                className="min-h-[40px] bg-primary font-semibold text-primary-foreground hover:bg-primary/90"
              >
                <Wrench className="mr-1.5 h-3.5 w-3.5" />
                Fix Failed Scenes
              </Button>
            ) : null}
            <Button
              type="button"
              variant="outline"
              onClick={() => setAgentModal(null)}
              className="min-h-[40px] border-[var(--border-strong)] bg-secondary"
            >
              Close
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
