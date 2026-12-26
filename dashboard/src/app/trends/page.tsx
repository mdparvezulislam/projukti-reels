"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Check,
  ExternalLink,
  Flame,
  Play,
  RefreshCw,
  Search,
  Sparkles,
  Trash2,
  TrendingUp,
} from "lucide-react";
import {
  apiFetch,
  getJobsStreamUrl,
  type JobItem,
  type TrendCategoryItem,
  type TrendsSummaryResponse,
} from "@/lib/api";
import { LiveJobsBar } from "@/components/live-jobs-bar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

function formatSourceLabel(src: string): string {
  const s = (src || "").toLowerCase();
  const map: Record<string, string> = {
    gtrends_bd: "Google Trends BD",
    gtrends_us: "Google Trends US",
    gnews_tech_us: "Google News Tech",
    gnews_sci_us: "Google News Science",
    gnews_ai: "Google News AI",
    gnews_security: "Google News Security",
    gnews_diy: "Google News DIY",
    gnews_bn_tech: "Google News BN",
    gnews_bd_top: "BD Tech News",
    gnews_bd_viral: "BD Viral News",
    verified_health_db: "USDA / NIH Verified",
    gnews_health_verified: "Health Science",
    gnews_health_bn: "BD Health News",
    gnews_sports_bd: "BD Sports & Cricket",
    gnews_sports_global: "Global Sports",
    gnews_geo_world: "World Map & Geo",
    gnews_geo_bn: "BD Geo & Map",
    gnews_protocol_en: "Protocol & Habits",
    gsmarena: "GSMArena",
    "9to5mac": "9to5Mac",
    androidauthority: "Android Authority",
    theverge: "The Verge",
    techcrunch: "TechCrunch",
    arstechnica: "Ars Technica",
    engadget: "Engadget",
    hackernews: "Hacker News",
    github_trending: "GitHub Trending",
  };
  return map[s] || src || "Feed";
}

function formatSyncTime(iso: string): string {
  if (!iso) return "Pending initial sync";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatAgeLabel(iso: string): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const diffMin = Math.max(0, Math.round((Date.now() - d.getTime()) / 60000));
  if (diffMin < 10) return "Just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  return `${Math.round(diffHr / 24)}d ago`;
}

function isBangladeshTrend(src: string, title: string): boolean {
  const s = (src || "").toLowerCase();
  if (["gtrends_bd", "gnews_bd_top", "gnews_bd_viral", "gnews_bn_tech", "gnews_sports_bd", "gnews_health_bn", "verified_health_db"].includes(s)) {
    return true;
  }
  return /[\u0980-\u09FF]/.test(title) || title.toLowerCase().includes("bangladesh");
}

export default function TrendsPage() {
  const [summary, setSummary] = useState<TrendsSummaryResponse | null>(null);
  const [selectedFilter, setSelectedFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedStyle, setSelectedStyle] = useState<
    "" | "threejs_3d" | "vox_editorial" | "explainer_clone" | "blueprint_workbench" | "geo_map_story" | "protocol_blueprint" | "tier_compare" | "cinematic_cards"
  >("");
  const [selectedRealism, setSelectedRealism] = useState<
    "" | "hybrid_cinema_hook" | "stock_free" | "full_omni_ai"
  >("");
  const [selectedVoiceTier, setSelectedVoiceTier] = useState<
    | ""
    | "banglabox_local"
    | "gemini_studio_v2"
    | "fast_edge"
    | "fish_audio_s3"
    | "cartesia_sonic"
    | "hybrid_elevenlabs_hook"
    | "full_elevenlabs_v3"
    | "sarvam_bulbul"
  >("");
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const loadSummary = useCallback(async (cat: string, q: string) => {
    try {
      const qs = new URLSearchParams();
      if (cat && cat !== "all") qs.set("category", cat);
      if (q.trim()) qs.set("search", q.trim());
      qs.set("limit", "60");
      const [sum, jobList] = await Promise.all([
        apiFetch<TrendsSummaryResponse>(`/api/trends/summary?${qs.toString()}`),
        apiFetch<JobItem[]>("/api/jobs?limit=15"),
      ]);
      setSummary(sum);
      setJobs(jobList);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load trending feeds");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    let source: EventSource | null = null;

    const sync = () => {
      const qs = new URLSearchParams();
      if (selectedFilter && selectedFilter !== "all") qs.set("category", selectedFilter);
      if (searchQuery.trim()) qs.set("search", searchQuery.trim());
      qs.set("limit", "60");
      Promise.all([
        apiFetch<TrendsSummaryResponse>(`/api/trends/summary?${qs.toString()}`),
        apiFetch<JobItem[]>("/api/jobs?limit=15"),
      ])
        .then(([sum, jobList]) => {
          if (!active) return;
          setSummary(sum);
          setJobs(jobList);
          setError("");
        })
        .catch((err) => {
          if (active) {
            setError(err instanceof Error ? err.message : "Failed to load trending feeds");
          }
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    };

    const completedSeen = new Set<number>();
    let hydratedOnce = false;
    try {
      source = new EventSource(getJobsStreamUrl());
      const handleStream = (ev: MessageEvent<string>) => {
        try {
          const list = JSON.parse(ev.data) as JobItem[];
          if (!active) return;
          setJobs(list);
          let needsRefresh = false;
          for (const j of list) {
            if (
              j.status === "completed" &&
              (j.job_type === "scrape_and_rank" || j.job_type === "generate_script" || j.job_type === "auto_produce_viral")
            ) {
              if (hydratedOnce && !completedSeen.has(j.id)) {
                needsRefresh = true;
              }
              completedSeen.add(j.id);
            }
          }
          hydratedOnce = true;
          if (needsRefresh) sync();
        } catch {
          // ignore malformed SSE packet
        }
      };
      source.addEventListener("snapshot", handleStream);
      source.addEventListener("jobs", handleStream);
    } catch {
      source = null;
    }

    sync();
    const timer = setInterval(sync, 20000);
    return () => {
      active = false;
      if (source) source.close();
      clearInterval(timer);
    };
  }, [selectedFilter, searchQuery]);

  async function handleSyncNow() {
    setBusyKey("sync");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ job_id?: number }>("/api/topics/scrape", {
        method: "POST",
      });
      setNotice(
        `Google Trends & Category News sync queued (Job #${res.job_id ?? "ok"}). Fresh ranked stories appear automatically.`
      );
      await loadSummary(selectedFilter, searchQuery);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sync trigger failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleCleanupOld() {
    setBusyKey("cleanup");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{
        archived_stale: number;
        entities_fixed: number;
        scripted_hidden: number;
      }>("/api/topics/cleanup?max_age_hours=24", { method: "POST" });
      setNotice(
        `Cleaned feed: archived ${res.archived_stale} old topic(s), fixed ${res.entities_fixed} text snippet(s), hiding ${res.scripted_hidden} already-scripted topic(s).`
      );
      await loadSummary(selectedFilter, searchQuery);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cleanup failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleSetPriorityCategory(categoryKey: string) {
    setBusyKey(`cat-${categoryKey}`);
    setNotice("");
    setError("");
    try {
      await apiFetch("/api/trends/category", {
        method: "POST",
        body: JSON.stringify({ category: categoryKey }),
      });
      setNotice(
        `Auto-Reel priority locked to "${categoryKey}". Upcoming Auto-Reels & daily schedules will pick top viral stories from this category first.`
      );
      await loadSummary(selectedFilter, searchQuery);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save priority category");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleAutoProduce(lang: "bn" | "en") {
    const activeOrFilter = selectedFilter !== "all" ? selectedFilter : summary?.active_category || "all";
    setBusyKey(`auto-${lang}`);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ job_id: number }>("/api/pipeline/auto-produce", {
        method: "POST",
        body: JSON.stringify({
          language: lang,
          genre: "tech",
          category: activeOrFilter,
          visual_style: selectedStyle || undefined,
          video_realism_tier: selectedRealism || undefined,
          voice_realism_tier: selectedVoiceTier || undefined,
          auto_render: true,
        }),
      });
      setNotice(
        `Auto-Produce (${lang.toUpperCase()}) started for "${activeOrFilter}" → Job #${res.job_id}.`
      );
      await loadSummary(selectedFilter, searchQuery);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Auto-Produce failed");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleCreateTopicReel(topicId: number, catKey: string, lang: "bn" | "en") {
    setBusyKey(`gen-${topicId}-${lang}`);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ job_id: number }>("/api/scripts/generate", {
        method: "POST",
        body: JSON.stringify({
          topic_id: topicId,
          language: lang,
          genre: "tech",
          category: catKey,
          visual_style: selectedStyle || undefined,
          video_realism_tier: selectedRealism || undefined,
          voice_realism_tier: selectedVoiceTier || undefined,
          auto_render: true,
        }),
      });
      setNotice(
        `Queued ${lang.toUpperCase()} full Reel pipeline (Job #${res.job_id}) for Topic #${topicId}.`
      );
      await loadSummary(selectedFilter, searchQuery);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reel generation failed");
    } finally {
      setBusyKey(null);
    }
  }

  const categories: TrendCategoryItem[] = summary?.categories || [];
  const activePriority = summary?.active_category || "all";
  const categoryLabelMap: Record<string, string> = Object.fromEntries(
    categories.map((c) => [c.key, c.label])
  );

  return (
    <div className="min-w-0 space-y-6">
      {/* Header */}
      <header className="flex flex-col gap-4 border-b border-border pb-5 md:flex-row md:items-center md:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[26px] font-semibold tracking-tight text-foreground">
              Trending &amp; Content Categories
            </h1>
            <Badge variant="outline" className="border-primary/40 bg-[var(--primary-soft)] font-mono text-xs text-primary">
              Auto-Sync: Every {summary?.auto_refresh_hours || "3"}h &amp; Startup
            </Badge>
          </div>
          <p className="mt-1.5 text-[15px] text-muted-foreground">
            Google Daily Trends + categorized news ranked by viral velocity. Choose a priority category for daily automated Reels or launch any story in 1 click.
          </p>
          <p className="mt-1.5 font-mono text-[13px] text-muted-foreground">
            Last Auto-Sync: <span className="text-foreground/85">{formatSyncTime(summary?.last_sync_at || "")}</span>
            {" • "}
            Active Auto Priority:{" "}
            <span className="font-medium text-[var(--status-ok-text)]">
              {categoryLabelMap[activePriority] || activePriority}
            </span>
          </p>
        </div>

        <div className="flex shrink-0 flex-wrap items-center gap-2.5 lg:flex-nowrap">
          <Button
            type="button"
            variant="outline"
            onClick={handleSyncNow}
            disabled={busyKey === "sync"}
            className="min-h-[44px] border-[var(--border-strong)] bg-card text-foreground hover:border-primary"
          >
            <RefreshCw className={`mr-1.5 h-4 w-4 ${busyKey === "sync" ? "animate-spin" : ""}`} />
            {busyKey === "sync" ? "Syncing…" : "Sync Google & News"}
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={handleCleanupOld}
            disabled={busyKey === "cleanup"}
            className="min-h-[44px] border-[var(--border-strong)] bg-card text-foreground hover:border-primary"
          >
            <Trash2 className="mr-1.5 h-4 w-4" aria-hidden="true" />
            {busyKey === "cleanup" ? "Cleaning…" : "Clean Old"}
          </Button>
          <Button
            type="button"
            onClick={() => handleAutoProduce("bn")}
            disabled={busyKey === "auto-bn"}
            className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
          >
            <Sparkles className="mr-1.5 h-4 w-4" />
            {busyKey === "auto-bn" ? "Starting…" : "Auto Reel (BN)"}
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => handleAutoProduce("en")}
            disabled={busyKey === "auto-en"}
            className="min-h-[44px] border-[var(--border-strong)] bg-card text-foreground hover:border-primary"
          >
            <Play className="mr-1.5 h-4 w-4" />
            Auto Reel (EN)
          </Button>
        </div>
      </header>

      <LiveJobsBar
        jobs={jobs}
        onRefresh={() => loadSummary(selectedFilter, searchQuery)}
      />

      {notice && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-md border border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] px-4 py-3 text-sm text-[var(--status-ok-text)]"
        >
          {notice}
        </div>
      )}
      {error && (
        <div
          role="alert"
          className="rounded-md border border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-4 py-3 text-sm text-[var(--status-danger-text)]"
        >
          {error}
        </div>
      )}

      {/* Category Selection & Auto-Priority Cards */}
      <section aria-labelledby="cat-heading" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="cat-heading" className="text-[15px] font-semibold text-foreground">
            1. Select Content Category &amp; Auto-Reel Focus
          </h2>
          <span className="text-xs text-muted-foreground">
            Click card to browse • Click <strong className="text-foreground">Set Auto Priority</strong> to steer all automated daily reels
          </span>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {categories.map((cat) => {
            const isFiltered = selectedFilter === cat.key;
            const isPriority = activePriority === cat.key;
            return (
              <div
                key={cat.key}
                className={`flex flex-col justify-between rounded-xl border p-4 transition-all ${
                  isFiltered
                    ? "border-primary bg-[var(--primary-soft)]/35 shadow-xs"
                    : "border-border bg-card hover:border-[var(--border-strong)] hover:shadow-xs"
                }`}
              >
                <button
                  type="button"
                  onClick={() => setSelectedFilter(cat.key)}
                  className="text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring rounded"
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-[15px] font-semibold text-foreground">
                      {cat.label}
                    </span>
                    <span className="shrink-0 rounded-md border border-border bg-background px-2.5 py-0.5 font-mono text-[13px] tabular-nums text-foreground/90">
                      {cat.total_count}
                    </span>
                  </div>
                  <p className="mt-1 text-[13px] font-medium text-primary">{cat.label_bn}</p>
                  <p className="mt-1.5 line-clamp-2 text-[13px] leading-relaxed text-muted-foreground">
                    {cat.description}
                  </p>
                </button>

                <div className="mt-3 flex items-center justify-between gap-2 border-t border-border pt-2.5">
                  <span className="font-mono text-[11px] text-muted-foreground tabular-nums">
                    {cat.ready_count} ready
                  </span>
                  <button
                    type="button"
                    onClick={() => handleSetPriorityCategory(cat.key)}
                    disabled={isPriority || busyKey === `cat-${cat.key}`}
                    className={`inline-flex min-h-[32px] items-center gap-1 rounded border px-2.5 text-xs font-medium transition-colors ${
                      isPriority
                        ? "border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] text-[var(--status-ok-text)]"
                        : "border-[var(--border-strong)] bg-background text-foreground/85 hover:border-primary hover:text-primary"
                    }`}
                  >
                    {isPriority ? (
                      <>
                        <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        Auto Priority
                      </>
                    ) : busyKey === `cat-${cat.key}` ? (
                      "Saving…"
                    ) : (
                      "Set Auto Priority"
                    )}
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Google Hot Signals Strip */}
      {summary && summary.google_hot_keywords.length > 0 && (
        <section aria-label="Google hot trend keywords" className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-foreground">
              <Flame className="h-4 w-4 text-[var(--status-warn-text)]" aria-hidden="true" />
              Google Trends &amp; Viral Keyword Signals
            </h2>
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery("")}
                className="text-xs text-primary hover:underline"
              >
                Clear search filter
              </button>
            )}
          </div>
          <div className="mt-2.5 flex flex-wrap gap-2">
            {summary.google_hot_keywords.slice(0, 12).map((kw) => {
              const active = searchQuery.toLowerCase() === kw.phrase.toLowerCase();
              return (
                <button
                  key={kw.phrase}
                  type="button"
                  onClick={() => setSearchQuery(active ? "" : kw.phrase)}
                  className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 font-mono text-xs transition-colors ${
                    active
                      ? "border-primary bg-[var(--primary-soft)] text-primary"
                      : "border-border bg-background text-foreground/85 hover:border-[var(--border-strong)]"
                  }`}
                >
                  <span>{kw.phrase}</span>
                  <span className="text-[10px] tabular-nums text-[var(--status-warn-text)]">
                    {Math.round(kw.avg_hook_strength)}
                  </span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* Search, Visual Style & Realism Engine Bar */}
      <section className="grid grid-cols-1 gap-3 rounded-xl shadow-xs border border-border bg-card p-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="space-y-1.5 lg:col-span-2">
          <Label htmlFor="trend-search" className="text-xs text-muted-foreground">
            Filter Ranked Viral Updates
          </Label>
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input
              id="trend-search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search Gemini, protein, cricket, ESP32, security..."
              className="h-11 bg-background border-border pl-9 text-sm text-foreground"
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="trend-style" className="text-xs text-muted-foreground">
            Reel Visual Design
          </Label>
          <select
            id="trend-style"
            value={selectedStyle}
            onChange={(e) =>
              setSelectedStyle(
                e.target.value as "" | "threejs_3d" | "vox_editorial" | "explainer_clone" | "blueprint_workbench" | "geo_map_story" | "protocol_blueprint" | "tier_compare" | "cinematic_cards"
              )
            }
            className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="">Studio Default ({summary ? "Auto" : "Auto"})</option>
            <option value="threejs_3d">Three.js 3D Worlds (Apple M1 Metal — New!)</option>
            <option value="vox_editorial">Vox Warm Paper + Cinema Hook (Recommended)</option>
            <option value="explainer_clone">Dynamic Tech Explainer (Sohag360)</option>
            <option value="tier_compare">Good • Better • Best (Verified Health & Facts)</option>
            <option value="protocol_blueprint">Ghost Mode Protocol (Dark Cyber HUD)</option>
            <option value="geo_map_story">Map Animation & What-If (Globe / Flag Map)</option>
            <option value="blueprint_workbench">Blueprint Workbench (Zero Studio Tech VFX)</option>
            <option value="cinematic_cards">Cinematic Dark Cards</option>
          </select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="trend-realism" className="text-xs text-muted-foreground">
            Cinema Realism
          </Label>
          <select
            id="trend-realism"
            value={selectedRealism}
            onChange={(e) =>
              setSelectedRealism(
                e.target.value as "" | "hybrid_cinema_hook" | "stock_free" | "full_omni_ai"
              )
            }
            className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="">Studio Default (Hybrid)</option>
            <option value="hybrid_cinema_hook">Hybrid Cinema Hook (Omni + HD Stock)</option>
            <option value="stock_free">Free HD Stock Only (Zero Cost)</option>
            <option value="full_omni_ai">Full Omni AI Cinema</option>
          </select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="trend-voice" className="text-xs text-muted-foreground">
            Voice Realism
          </Label>
          <select
            id="trend-voice"
            value={selectedVoiceTier}
            onChange={(e) =>
              setSelectedVoiceTier(
                e.target.value as
                  | ""
                  | "banglabox_local"
                  | "gemini_studio_v2"
                  | "fast_edge"
                  | "fish_audio_s3"
                  | "cartesia_sonic"
                  | "hybrid_elevenlabs_hook"
                  | "full_elevenlabs_v3"
                  | "sarvam_bulbul"
              )
            }
            className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="">Studio Default (Auto)</option>
            <option value="banglabox_local">BanglaBox Local Clone (Best Human Desi $0)</option>
            <option value="gemini_studio_v2">Gemini Studio v2 (Human Batch / BanglaBox Fallback)</option>
            <option value="fast_edge">Fast Draft Only (Edge-TTS ~5s, Synthetic Voice)</option>
            <option value="fish_audio_s3">Fish Audio S3-Pro (Desi Clone)</option>
            <option value="cartesia_sonic">Cartesia Sonic (40ms Natural)</option>
            <option value="hybrid_elevenlabs_hook">Hybrid ElevenLabs Hook</option>
            <option value="full_elevenlabs_v3">Full ElevenLabs v3</option>
            <option value="sarvam_bulbul">Sarvam Bulbul v3</option>
          </select>
        </div>
      </section>

      {/* Ranked Trending Topics Feed */}
      <section aria-labelledby="feed-heading" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="feed-heading" className="flex items-center gap-2 text-[15px] font-semibold text-foreground">
            <TrendingUp className="h-4 w-4 text-primary" aria-hidden="true" />
            Ranked Viral Stories ({summary?.topics.length ?? 0})
          </h2>
          <Link href="/queue" className="text-xs text-primary hover:underline">
            View Generated Scripts in Queue →
          </Link>
        </div>

        {loading ? (
          <div className="rounded-xl border border-border bg-card p-8 text-center text-sm text-muted-foreground shadow-xs">
            Loading live Google Trends &amp; ranked stories…
          </div>
        ) : !summary || summary.topics.length === 0 ? (
          <div className="rounded-xl border border-border bg-card p-8 text-center shadow-xs">
            <p className="text-sm text-foreground">
              No fresh unscripted stories match this filter yet.
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              Click <strong>Sync Google &amp; News</strong> above to fetch fresh trending topics across all categories.
            </p>
          </div>
        ) : (
          <div className="space-y-2.5">
            {summary.topics.map((t) => {
              const netScore = Math.round(t.viral_score - t.copyright_risk);
              const catKey = t.category || "ai_tech";
              const catLabel = categoryLabelMap[catKey] || catKey;
              const ageLbl = formatAgeLabel(t.created_at);
              const bdFlag = isBangladeshTrend(t.source, t.title);
              return (
                <article
                  key={t.id}
                  className="flex flex-col justify-between gap-4 rounded-xl border border-border bg-card p-4 shadow-xs transition-colors hover:border-[var(--border-strong)] lg:flex-row lg:items-center"
                >
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <Badge
                        variant="outline"
                        className="border-primary/40 bg-[var(--primary-soft)] font-mono text-[11px] text-primary"
                      >
                        {formatSourceLabel(t.source)}
                      </Badge>
                      {bdFlag && (
                        <Badge
                          variant="outline"
                          className="border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] font-mono text-[11px] text-[var(--status-ok-text)]"
                        >
                          BD Priority
                        </Badge>
                      )}
                      <Badge
                        variant="outline"
                        className="border-[var(--border-strong)] bg-background text-[11px] text-foreground/85"
                      >
                        {catLabel}
                      </Badge>
                      <span
                        className={`font-mono text-xs font-semibold tabular-nums ${
                          netScore >= 65
                            ? "text-[var(--status-ok-text)]"
                            : netScore >= 40
                              ? "text-[var(--status-warn-text)]"
                              : "text-muted-foreground"
                        }`}
                      >
                        Viral {Math.round(t.viral_score)} • Risk {Math.round(t.copyright_risk)}
                        {typeof t.priority_score === "number" ? ` • P${Math.round(t.priority_score)}` : ""}
                      </span>
                      {ageLbl && (
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {ageLbl}
                        </span>
                      )}
                    </div>

                    <h3 className="text-sm font-semibold leading-snug text-foreground break-words">
                      {t.title}
                    </h3>

                    {t.recommended_angle && (
                      <p className="text-xs text-primary">
                        Angle: {t.recommended_angle}
                      </p>
                    )}

                    {t.raw_text && (
                      <p className="line-clamp-2 text-xs leading-relaxed text-muted-foreground">
                        {t.raw_text}
                      </p>
                    )}

                    {t.url && t.url.startsWith("http") && (
                      <a
                        href={t.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-primary"
                      >
                        Read source article <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    )}
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-2 lg:justify-end">
                    <Button
                      type="button"
                      onClick={() => handleCreateTopicReel(t.id, catKey, "bn")}
                      disabled={busyKey === `gen-${t.id}-bn`}
                      className="min-h-[44px] bg-primary px-3.5 text-xs font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
                    >
                      <Sparkles className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                      {busyKey === `gen-${t.id}-bn` ? "Queuing…" : "Create Reel (BN)"}
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => handleCreateTopicReel(t.id, catKey, "en")}
                      disabled={busyKey === `gen-${t.id}-en`}
                      className="min-h-[44px] border-[var(--border-strong)] bg-background px-3.5 text-xs text-foreground hover:border-primary"
                    >
                      <Play className="mr-1.5 h-3.5 w-3.5" aria-hidden="true" />
                      {busyKey === `gen-${t.id}-en` ? "Queuing…" : "Create Reel (EN)"}
                    </Button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
