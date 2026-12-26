"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Calendar,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  RefreshCw,
  Send,
  Share2,
  Sparkles,
  Trash2,
  X,
  Zap,
} from "lucide-react";
import {
  apiFetch,
  outMediaUrl,
  type DestinationItem,
  type GeneratedCopyResponse,
  type GroupShareTaskItem,
  type HealthInfo,
  type PublicationItem,
  type RenderItem,
} from "@/lib/api";
import { LiveJobsBar } from "@/components/live-jobs-bar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

function PublishWorkspace() {
  const searchParams = useSearchParams();
  const initialRenderId = Number(searchParams.get("render_id") || 0);
  const ytConnectedBanner = searchParams.get("yt_connected") === "1";

  const [renders, setRenders] = useState<RenderItem[]>([]);
  const [pubs, setPubs] = useState<PublicationItem[]>([]);
  const [destinations, setDestinations] = useState<DestinationItem[]>([]);
  const [groupShares, setGroupShares] = useState<GroupShareTaskItem[]>([]);

  const [selectedRenderId, setSelectedRenderId] = useState<number>(initialRenderId);
  const [selectedDestIds, setSelectedDestIds] = useState<number[]>([]);
  const [autoPublishAfterQc, setAutoPublishAfterQc] = useState(false);
  const [savingDefaults, setSavingDefaults] = useState(false);
  const [ytChecked, setYtChecked] = useState(true);
  const [fbChecked, setFbChecked] = useState(true);
  const [mode, setMode] = useState<"sandbox" | "live">("live");
  const [scheduledFor, setScheduledFor] = useState("");
  const [titleOverride, setTitleOverride] = useState("");
  const [descriptionOverride, setDescriptionOverride] = useState("");
  const [firstComment, setFirstComment] = useState("");
  const [spinCaptions, setSpinCaptions] = useState(true);
  const [createGroupShares, setCreateGroupShares] = useState(true);
  const [copyLang, setCopyLang] = useState<"bn" | "en">("bn");
  const [generatedCopy, setGeneratedCopy] = useState<GeneratedCopyResponse | null>(null);
  const [generatingCopy, setGeneratingCopy] = useState(false);
  const [showCopyDrawer, setShowCopyDrawer] = useState(false);
  const copyCacheRef = useRef<Record<string, GeneratedCopyResponse>>({});

  const [busy, setBusy] = useState(false);
  const [rowBusyId, setRowBusyId] = useState<number | null>(null);
  const [editingScheduleId, setEditingScheduleId] = useState<number | null>(null);
  const [editingScheduleVal, setEditingScheduleVal] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [notice, setNotice] = useState(
    ytConnectedBanner
      ? "YouTube channel connected & auto-selected as a default target for your next Reels."
      : ""
  );
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [r, p, d, gs] = await Promise.all([
        apiFetch<RenderItem[]>("/api/renders"),
        apiFetch<PublicationItem[]>("/api/publish"),
        apiFetch<DestinationItem[]>("/api/destinations"),
        apiFetch<GroupShareTaskItem[]>("/api/group-shares"),
      ]);
      const passed = r.filter(
        (x) => x.qc_passed === 1 && Boolean(x.final_mp4) && x.has_local_video !== false
      );
      setRenders(passed);
      if ((!selectedRenderId || !passed.some((x) => x.id === selectedRenderId)) && passed.length > 0) {
        setSelectedRenderId(passed[0].id);
      } else if (passed.length === 0) {
        setSelectedRenderId(0);
      }
      setPubs(p);
      setDestinations(d);
      setGroupShares(gs);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load publish data");
    }
  }, [selectedRenderId]);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<RenderItem[]>("/api/renders"),
      apiFetch<PublicationItem[]>("/api/publish"),
      apiFetch<DestinationItem[]>("/api/destinations"),
      apiFetch<GroupShareTaskItem[]>("/api/group-shares"),
      apiFetch<HealthInfo>("/api/health").catch(() => null),
      apiFetch<{ destination_ids: number[]; auto_publish_after_qc?: boolean }>(
        "/api/publish/defaults"
      ).catch(() => ({ destination_ids: [], auto_publish_after_qc: false })),
    ])
      .then(([r, p, d, gs, health, defs]) => {
        if (!active) return;
        const passed = r.filter(
          (x) => x.qc_passed === 1 && Boolean(x.final_mp4) && x.has_local_video !== false
        );
        setRenders(passed);
        setSelectedRenderId((prev) =>
          prev && passed.some((x) => x.id === prev) ? prev : passed.length > 0 ? passed[0].id : 0
        );
        setPubs(p);
        setDestinations(d);
        setGroupShares(gs);
        const validIds = new Set(
          d.filter((x) => x.enabled && x.dest_type !== "facebook_group").map((x) => x.id)
        );
        const savedIds = (defs?.destination_ids || []).filter((id) => validIds.has(id));
        setSelectedDestIds(savedIds.length > 0 ? savedIds : Array.from(validIds));
        setAutoPublishAfterQc(Boolean(defs?.auto_publish_after_qc));
        if (validIds.size > 0) {
          setMode("live");
        } else if (health?.defaults?.publish_mode) {
          setMode(health.defaults.publish_mode);
        }
        if (health?.defaults?.language) {
          setCopyLang(health.defaults.language);
        }
        setError("");
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load publish data");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  const applyCopyToForm = useCallback((res: GeneratedCopyResponse) => {
    setGeneratedCopy(res);
    setTitleOverride(res.title_options?.[0] || "");
    const tags = (res.hashtags || []).join(" ");
    setDescriptionOverride([res.page_caption, tags].filter(Boolean).join("\n\n"));
    setFirstComment(res.first_comment_cta || "");
  }, []);

  useEffect(() => {
    if (!selectedRenderId) return;
    const cacheKey = `${selectedRenderId}:${copyLang}`;
    const cached = copyCacheRef.current[cacheKey];
    if (cached) {
      applyCopyToForm(cached);
      return;
    }
    let active = true;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 18000);
    setGeneratingCopy(true);
    apiFetch<GeneratedCopyResponse>("/api/publish/generate-copy", {
      method: "POST",
      signal: ctrl.signal,
      body: JSON.stringify({
        render_id: selectedRenderId,
        target_platform: "facebook_page",
        language: copyLang,
      }),
    })
      .then((res) => {
        copyCacheRef.current[cacheKey] = res;
        if (!active) return;
        applyCopyToForm(res);
      })
      .catch(() => {})
      .finally(() => {
        clearTimeout(timer);
        if (active) setGeneratingCopy(false);
      });
    return () => {
      active = false;
      clearTimeout(timer);
      ctrl.abort();
    };
  }, [selectedRenderId, copyLang, applyCopyToForm]);

  const postableDests = destinations.filter((d) => d.dest_type !== "facebook_group");

  async function persistDefaults(nextIds: number[], nextAutoPub?: boolean) {
    setSavingDefaults(true);
    try {
      await apiFetch("/api/publish/defaults", {
        method: "PUT",
        body: JSON.stringify({
          destination_ids: nextIds,
          sync_autopilot: true,
          ...(nextAutoPub !== undefined ? { auto_publish_after_qc: nextAutoPub } : {}),
        }),
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save defaults");
    } finally {
      setSavingDefaults(false);
    }
  }

  function handleToggleDest(destId: number, isChecked: boolean) {
    const nextIds = isChecked
      ? Array.from(new Set([...selectedDestIds, destId]))
      : selectedDestIds.filter((id) => id !== destId);
    setSelectedDestIds(nextIds);
    void persistDefaults(nextIds);
  }

  function handleSelectAllDests() {
    const allIds = postableDests.map((d) => d.id);
    setSelectedDestIds(allIds);
    void persistDefaults(allIds);
  }

  function handleClearDests() {
    setSelectedDestIds([]);
    void persistDefaults([]);
  }

  function handleToggleAutoPublish(checked: boolean) {
    setAutoPublishAfterQc(checked);
    void persistDefaults(selectedDestIds, checked);
    setNotice(
      checked
        ? "Auto-Publish ON: QC-passed reels will automatically upload in background to your saved targets even when this tab is closed."
        : "Auto-Publish paused. Reels will wait in Queue/Publish until triggered manually or via Daily schedule."
    );
  }

  async function submitPublish(forceDirect: boolean) {
    if (!selectedRenderId || !activeRender || !mp4Url) {
      setError("Pick a Reel with a ready MP4 file first.");
      return;
    }
    const platforms: Array<"youtube" | "facebook"> = [];
    if (ytChecked) platforms.push("youtube");
    if (fbChecked) platforms.push("facebook");
    if (postableDests.length > 0 && selectedDestIds.length === 0 && platforms.length === 0) {
      setError("Select at least one Page or YouTube Channel.");
      return;
    }

    setBusy(true);
    setNotice("");
    setError("");
    const isScheduled = !forceDirect && Boolean(scheduledFor.trim());
    try {
      const res = await apiFetch<{
        status?: string;
        job_id?: number;
        results?: Array<{ platform: string; destination_name?: string; status: string; error?: string }>;
      }>("/api/publish", {
        method: "POST",
        body: JSON.stringify({
          render_id: selectedRenderId,
          platforms,
          destination_ids: selectedDestIds.length > 0 ? selectedDestIds : [],
          mode,
          scheduled_for: isScheduled ? new Date(scheduledFor).toISOString() : null,
          title_override: titleOverride.trim() ? titleOverride.trim() : null,
          description_override: descriptionOverride.trim() ? descriptionOverride.trim() : null,
          first_comment: firstComment.trim() ? firstComment.trim() : null,
          spin_captions: spinCaptions,
          create_group_shares: createGroupShares,
          background: !isScheduled,
        }),
      });
      if (res.job_id) {
        setNotice(
          `Upload Job #${res.job_id} queued in background (${mode.toUpperCase()} — Direct Publish). Safe to refresh or close browser.`
        );
      } else if (res.results) {
        setNotice(`Scheduled ${res.results.length} post(s) cleanly.`);
      }
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Publish failed");
    } finally {
      setBusy(false);
    }
  }

  async function handlePublish(e: React.FormEvent) {
    e.preventDefault();
    await submitPublish(false);
  }

  async function handleSyncInsights() {
    setSyncing(true);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ checked: number; synced: number }>("/api/publish/sync-insights", {
        method: "POST",
      });
      setNotice(`Synced Facebook Reels insights: ${res.synced}/${res.checked} live Reel(s).`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Insights sync failed");
    } finally {
      setSyncing(false);
    }
  }

  async function handleCopy(text: string, label: string) {
    try {
      await navigator.clipboard.writeText(text);
      setNotice(`Copied ${label} to clipboard.`);
    } catch {
      setError("Clipboard permission denied.");
    }
  }

  async function handleGenerateCopy() {
    if (!selectedRenderId) {
      setError("Select a QC-passed render first.");
      return;
    }
    setGeneratingCopy(true);
    setError("");
    setNotice("");
    try {
      const res = await apiFetch<GeneratedCopyResponse>("/api/publish/generate-copy", {
        method: "POST",
        body: JSON.stringify({
          render_id: selectedRenderId,
          target_platform: "facebook_page",
          language: copyLang,
        }),
      });
      copyCacheRef.current[`${selectedRenderId}:${copyLang}`] = res;
      applyCopyToForm(res);
      setNotice("Regenerated viral title, caption, hashtags & first comment.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate social copy");
    } finally {
      setGeneratingCopy(false);
    }
  }

  // Realtime polling when any publication is scheduled or queued so status & live URLs update automatically
  useEffect(() => {
    const hasActive = pubs.some((p) => p.status === "scheduled" || p.status === "queued");
    if (!hasActive) return;
    const timer = window.setInterval(() => {
      void load();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [pubs, load]);

  function toLocalDatetimeInput(iso?: string | null): string {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    const pad = (n: number) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }

  function formatScheduleDisplay(iso?: string | null): string {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString("en-GB", {
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    });
  }

  async function handlePublishScheduledNow(pubId: number) {
    setRowBusyId(pubId);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ status: string; publication_id: number; job_id?: number }>(
        `/api/publish/${pubId}/publish-now`,
        { method: "POST" }
      );
      setNotice(
        res.job_id
          ? `Publication #${pubId} queued for immediate upload (Job #${res.job_id}). Status updates automatically.`
          : `Publication #${pubId} queued for immediate upload.`
      );
      setEditingScheduleId(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to publish scheduled item now");
    } finally {
      setRowBusyId(null);
    }
  }

  function handleStartEditSchedule(p: PublicationItem) {
    setEditingScheduleId(p.id);
    setEditingScheduleVal(toLocalDatetimeInput(p.scheduled_for) || toLocalDatetimeInput(new Date(Date.now() + 30 * 60_000).toISOString()));
    setError("");
  }

  async function handleSaveSchedule(pubId: number) {
    if (!editingScheduleVal.trim()) {
      setError("Please select a valid date and time.");
      return;
    }
    const parsed = new Date(editingScheduleVal);
    if (Number.isNaN(parsed.getTime())) {
      setError("Invalid schedule date/time.");
      return;
    }
    setRowBusyId(pubId);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ updated: boolean; scheduled_for: string }>(
        `/api/publish/${pubId}/schedule`,
        {
          method: "PATCH",
          body: JSON.stringify({ scheduled_for: parsed.toISOString() }),
        }
      );
      setNotice(`Schedule updated for Publication #${pubId} → ${formatScheduleDisplay(res.scheduled_for)}.`);
      setEditingScheduleId(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update schedule time");
    } finally {
      setRowBusyId(null);
    }
  }

  async function handleRetryPub(pubId: number) {
    setBusy(true);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ status?: string; job_id?: number }>(
        `/api/publish/${pubId}/retry?background=true`,
        { method: "POST" }
      );
      setNotice(
        `Retry Upload Job #${res.job_id ?? ""} queued in background. Track real progress above.`
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeletePub(pubId: number) {
    try {
      await apiFetch(`/api/publish/${pubId}`, { method: "DELETE" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  async function handleUpdateGroupTask(taskId: number, status: "shared" | "skipped" | "pending") {
    try {
      await apiFetch(`/api/group-shares/${taskId}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update group share task");
    }
  }

  const activeRender = renders.find((r) => r.id === selectedRenderId);
  const mp4Url = activeRender ? outMediaUrl(activeRender.final_mp4) : "";

  return (
    <div className="min-w-0 space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-[22px] font-semibold tracking-tight text-foreground">
              Publish &amp; Distribution
            </h1>
            <Badge
              variant="outline"
              className="border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] font-mono text-[11px] text-[var(--status-ok-text)]"
            >
              Server Background Queue • Tab-Close Safe
            </Badge>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            Target selection auto-saves permanently. Uploads stream chunked in the backend even if you refresh or close the browser.
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          disabled={syncing}
          onClick={handleSyncInsights}
          className="min-h-[44px] border-border bg-card text-xs text-foreground hover:bg-secondary"
        >
          <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
          {syncing ? "Syncing…" : "Sync Insights"}
        </Button>
      </header>

      {/* Real SSE Background Progress (survives reload & browser close) */}
      <LiveJobsBar onRefresh={load} onJobFinished={() => void load()} />

      {notice && (
        <div
          role="status"
          aria-live="polite"
          className="rounded-md border border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] px-4 py-2.5 text-sm text-[var(--status-ok-text)]"
        >
          {notice}
        </div>
      )}
      {error && (
        <div
          role="alert"
          className="rounded-md border border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-4 py-2.5 text-sm text-[var(--status-danger-text)]"
        >
          {error}
        </div>
      )}

      <form
        onSubmit={handlePublish}
        className="min-w-0 space-y-5 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-3.5 sm:p-5"
      >
        {/* Step 1: Reel, Mode & Auto-Saved Destinations */}
        <div className="grid min-w-0 gap-4 lg:grid-cols-12">
          <div className="min-w-0 space-y-4 lg:col-span-5">
            <div className="space-y-1.5">
              <Label htmlFor="render-select">1. QC-Passed Reel</Label>
              <select
                id="render-select"
                value={selectedRenderId || ""}
                onChange={(e) => setSelectedRenderId(Number(e.target.value))}
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                {renders.length === 0 ? (
                  <option value="">No QC-passed renders yet</option>
                ) : (
                  renders.map((r) => (
                    <option key={r.id} value={r.id}>
                      #{r.id} — {r.script_title || `Script #${r.script_id}`} ({r.duration_sec.toFixed(1)}s)
                    </option>
                  ))
                )}
              </select>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="publish-mode">Execution Mode</Label>
                <select
                  id="publish-mode"
                  value={mode}
                  onChange={(e) => setMode(e.target.value === "live" ? "live" : "sandbox")}
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="sandbox">Safe Sandbox (Dry-Run)</option>
                  <option value="live">Live Upload (FB + YT)</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="sched-dt">Schedule Time (Optional)</Label>
                <Input
                  id="sched-dt"
                  type="datetime-local"
                  value={scheduledFor}
                  onChange={(e) => setScheduledFor(e.target.value)}
                  className="h-11 bg-background border-border font-mono text-xs"
                />
              </div>
            </div>

            {activeRender && mp4Url && (
              <div className="flex items-center gap-3 rounded border border-border bg-background p-2.5">
                <video
                  key={mp4Url}
                  src={mp4Url}
                  controls
                  preload="metadata"
                  className="h-24 w-14 shrink-0 rounded border border-border bg-black object-cover"
                />
                <div className="min-w-0 space-y-1 text-xs">
                  <div className="truncate font-semibold text-foreground">
                    {activeRender.script_title || `Render #${activeRender.id}`}
                  </div>
                  <div className="font-mono text-[11px] tabular-nums text-muted-foreground">
                    {activeRender.duration_sec.toFixed(1)}s • QC {activeRender.qc_score ?? "PASS"}
                  </div>
                  <div className="font-mono text-[10px] text-[var(--status-ok-text)]">
                    1080×1920 H.264 Ready
                  </div>
                </div>
              </div>
            )}
          </div>

          <fieldset className="min-w-0 space-y-3 rounded border border-border bg-background p-4 lg:col-span-7">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <legend className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                2. Target Pages &amp; YouTube (Auto-Saved Default)
              </legend>
              <span className="font-mono text-[11px] text-[var(--status-ok-text)]">
                {savingDefaults ? "Saving…" : `${selectedDestIds.length} active default`}
              </span>
            </div>

            {postableDests.length > 0 ? (
              <div className="space-y-3">
                <div className="flex flex-wrap gap-2">
                  {postableDests.map((d) => {
                    const checked = selectedDestIds.includes(d.id);
                    return (
                      <label
                        key={d.id}
                        className={`inline-flex min-h-[40px] max-w-full cursor-pointer items-center gap-2 rounded border px-3 text-xs transition-colors ${
                          checked
                            ? "border-primary bg-[var(--primary-soft)] text-foreground"
                            : "border-border bg-card text-muted-foreground hover:border-[var(--border-strong)]"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) => handleToggleDest(d.id, e.target.checked)}
                          className="h-4 w-4 shrink-0 accent-primary"
                        />
                        <span className="truncate font-medium">{d.name}</span>
                        <span className="shrink-0 font-mono text-[10px] uppercase text-muted-foreground tabular-nums">
                          {d.dest_type === "facebook_page" ? "FB" : "YT"} {d.today_count ?? 0}/{d.daily_limit}
                        </span>
                      </label>
                    );
                  })}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={handleSelectAllDests}
                      className="text-xs font-medium text-primary hover:underline"
                    >
                      Select All
                    </button>
                    <button
                      type="button"
                      onClick={handleClearDests}
                      className="text-xs text-muted-foreground hover:text-foreground"
                    >
                      Clear
                    </button>
                  </div>

                  <label className="inline-flex min-h-[36px] cursor-pointer items-center gap-2 rounded-xl shadow-xs border border-border bg-card px-3 py-1 text-xs text-foreground/85">
                    <input
                      type="checkbox"
                      checked={autoPublishAfterQc}
                      onChange={(e) => handleToggleAutoPublish(e.target.checked)}
                      className="h-4 w-4 accent-[var(--status-ok)]"
                    />
                    <Zap className="h-3.5 w-3.5 text-[var(--status-ok-text)]" aria-hidden="true" />
                    <span>Auto-Publish After Render QC</span>
                  </label>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap gap-5 pt-1">
                <label className="inline-flex min-h-[40px] items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ytChecked}
                    onChange={(e) => setYtChecked(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  YouTube Shorts
                </label>
                <label className="inline-flex min-h-[40px] items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    checked={fbChecked}
                    onChange={(e) => setFbChecked(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  Facebook Page Reels
                </label>
              </div>
            )}
          </fieldset>
        </div>

        {/* Step 2: Clean Copy & Comment Inputs */}
        <div className="space-y-4 border-t border-border pt-4">
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="title-override">Post Title</Label>
              <Input
                id="title-override"
                placeholder="Auto-filled viral title or custom override..."
                value={titleOverride}
                onChange={(e) => setTitleOverride(e.target.value)}
                className="h-11 bg-background border-border"
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="first-comment">First Engagement Comment (Auto-Posted)</Label>
              <Input
                id="first-comment"
                placeholder="Auto-generated question or CTA..."
                value={firstComment}
                onChange={(e) => setFirstComment(e.target.value)}
                className="h-11 bg-background border-border"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Label htmlFor="desc-override">
                Caption &amp; Hashtags {generatingCopy ? "(Generating…)" : ""}
              </Label>
              <div className="flex items-center gap-3">
                <select
                  aria-label="Copy language"
                  value={copyLang}
                  onChange={(e) => setCopyLang(e.target.value === "en" ? "en" : "bn")}
                  className="h-8 rounded border border-border bg-background px-2 text-xs text-foreground"
                >
                  <option value="bn">BN</option>
                  <option value="en">EN</option>
                </select>
                <button
                  type="button"
                  disabled={generatingCopy || !selectedRenderId}
                  onClick={handleGenerateCopy}
                  className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:text-[var(--primary-hover)] disabled:opacity-50"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  {generatingCopy ? "Generating…" : "Regenerate AI Copy"}
                </button>
                {generatedCopy && (
                  <button
                    type="button"
                    onClick={() => setShowCopyDrawer((v) => !v)}
                    className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
                  >
                    Variants {showCopyDrawer ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                  </button>
                )}
              </div>
            </div>
            <Textarea
              id="desc-override"
              rows={3}
              placeholder="Auto-fills viral caption & hashtags when you select a Reel..."
              value={descriptionOverride}
              onChange={(e) => setDescriptionOverride(e.target.value)}
              className="bg-background border-border"
            />
          </div>

          {showCopyDrawer && generatedCopy && (
            <div className="space-y-3 rounded border border-border bg-background p-3 text-xs">
              <div className="flex flex-wrap gap-2">
                {generatedCopy.title_options.map((t, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setTitleOverride(t)}
                    className="rounded-xl shadow-xs border border-[var(--border-strong)] bg-card px-2.5 py-1.5 text-left text-foreground hover:border-primary"
                  >
                    Title #{i + 1}: {t}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-muted-foreground">
                <span className="font-mono text-[11px]">{generatedCopy.hashtags.join(" ")}</span>
                <button
                  type="button"
                  onClick={() =>
                    handleCopy(
                      `${generatedCopy.group_caption}\n\n${generatedCopy.hashtags.join(" ")}`,
                      "Group caption"
                    )
                  }
                  className="text-xs font-medium text-[var(--status-ok-text)] hover:underline"
                >
                  Copy Group Variant
                </button>
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
            <div className="flex flex-wrap items-center gap-5">
              <label className="inline-flex min-h-[36px] cursor-pointer items-center gap-2 text-xs text-foreground/85">
                <input
                  type="checkbox"
                  checked={spinCaptions}
                  onChange={(e) => setSpinCaptions(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                Spin Captions Per Page
              </label>
              <label className="inline-flex min-h-[36px] cursor-pointer items-center gap-2 text-xs text-foreground/85">
                <input
                  type="checkbox"
                  checked={createGroupShares}
                  onChange={(e) => setCreateGroupShares(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                Queue Group Share Kit
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              {scheduledFor.trim() && (
                <Button
                  type="submit"
                  disabled={busy || !activeRender || !mp4Url}
                  variant="outline"
                  className="min-h-[44px] border-primary/50 px-5 font-semibold text-foreground hover:bg-[var(--primary-soft)]"
                >
                  <Calendar className="mr-2 h-4 w-4 text-primary" /> Schedule Reel
                </Button>
              )}
              <Button
                type="button"
                onClick={() => void submitPublish(true)}
                disabled={busy || !activeRender || !mp4Url}
                className="min-h-[44px] bg-primary px-6 font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
              >
                <Send className="mr-2 h-4 w-4" />{" "}
                {busy ? "Queuing…" : `Publish Now (${mode.toUpperCase()})`}
              </Button>
            </div>
          </div>
        </div>
      </form>

      {/* Publication Ledger */}
      <section aria-label="Publication history" className="space-y-3">
        <h2 className="text-[15px] font-semibold text-foreground">
          Publication Ledger ({pubs.length})
        </h2>
        {pubs.length === 0 ? (
          <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-8 text-center text-sm text-muted-foreground">
            No publications recorded yet.
          </div>
        ) : (
          <div
            tabIndex={0}
            role="region"
            aria-label="Publication history table"
            className="overflow-x-auto rounded-xl shadow-xs-xl shadow-xs border border-border bg-card"
          >
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border text-xs font-medium text-muted-foreground">
                  <th className="px-4 py-3">Reel</th>
                  <th className="px-3 py-3">Destination</th>
                  <th className="px-3 py-3">Mode</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3 py-3 text-right">Plays</th>
                  <th className="px-3 py-3 text-right">Reach</th>
                  <th className="px-4 py-3">URL / Result</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {pubs.map((p) => (
                  <tr key={p.id}>
                    <td className="px-4 py-3 font-medium text-foreground">
                      {p.script_title || `Render #${p.render_id}`}
                    </td>
                    <td className="px-3 py-3 font-mono text-xs text-foreground/85">
                      {p.destination_name || p.platform.toUpperCase()}
                    </td>
                    <td className="px-3 py-3">
                      <Badge variant="outline" className="font-mono text-[11px] uppercase">
                        {p.mode}
                      </Badge>
                    </td>
                    <td className="px-3 py-3 font-mono text-xs">
                      <span
                        className={
                          p.status === "failed" || p.status === "skipped_quota"
                            ? "text-[var(--status-danger-text)]"
                            : p.status === "published" || p.status === "scheduled_cloud"
                            ? "text-[var(--status-ok-text)]"
                            : "text-[var(--status-warn-text)]"
                        }
                        title={
                          p.status === "scheduled_cloud"
                            ? "Uploaded to YouTube/Facebook cloud schedule — publishes automatically even if your PC is off."
                            : undefined
                        }
                      >
                        {p.status === "scheduled_cloud" ? "cloud scheduled" : p.status}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right font-mono tabular-nums text-foreground/85">
                      {p.plays_count ?? 0}
                    </td>
                    <td className="px-3 py-3 text-right font-mono tabular-nums text-primary">
                      {p.reach_count ?? 0}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-muted-foreground">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0 flex-1 break-all">
                          {p.status === "scheduled" && editingScheduleId === p.id ? (
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Input
                                type="datetime-local"
                                aria-label={`New schedule time for publication ${p.id}`}
                                value={editingScheduleVal}
                                onChange={(e) => setEditingScheduleVal(e.target.value)}
                                className="h-8 w-auto min-w-[200px] border-primary/40 bg-background font-mono text-xs"
                              />
                              <Button
                                type="button"
                                size="sm"
                                disabled={rowBusyId === p.id}
                                onClick={() => handleSaveSchedule(p.id)}
                                className="h-8 px-2.5 text-[11px]"
                              >
                                <Check className="mr-1 h-3 w-3" />
                                {rowBusyId === p.id ? "Saving…" : "Save"}
                              </Button>
                              <button
                                type="button"
                                onClick={() => setEditingScheduleId(null)}
                                aria-label="Cancel schedule edit"
                                className="inline-flex h-8 w-8 items-center justify-center rounded border border-border text-muted-foreground hover:text-foreground"
                              >
                                <X className="h-3.5 w-3.5" />
                              </button>
                            </div>
                          ) : p.status === "scheduled_cloud" ? (
                            <div className="space-y-0.5">
                              {p.url?.startsWith("http") && (
                                <a
                                  href={p.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1 text-primary hover:underline"
                                >
                                  {p.url} <ExternalLink className="h-3 w-3 shrink-0" />
                                </a>
                              )}
                              <div className="text-[11px] text-[var(--status-ok-text)]">
                                Cloud: {formatScheduleDisplay(p.scheduled_for)} · Safe Offline
                              </div>
                            </div>
                          ) : p.url?.startsWith("http") ? (
                            <a
                              href={p.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-primary hover:underline"
                            >
                              {p.url} <ExternalLink className="h-3 w-3 shrink-0" />
                            </a>
                          ) : p.status === "scheduled" && p.scheduled_for ? (
                            <span title={p.scheduled_for} className="text-foreground/85">
                              {formatScheduleDisplay(p.scheduled_for)}
                            </span>
                          ) : (
                            p.error_message || p.url || p.scheduled_for || "—"
                          )}
                          {p.first_comment_status && (
                            <div className="text-[11px] text-[var(--status-ok-text)]">
                              1st Comment: {p.first_comment_status}
                            </div>
                          )}
                        </div>
                        <div className="flex shrink-0 items-center gap-1.5">
                          {p.status === "scheduled" && (
                            <>
                              <Button
                                type="button"
                                size="sm"
                                disabled={rowBusyId === p.id || busy}
                                onClick={() => handlePublishScheduledNow(p.id)}
                                className="h-8 px-2.5 text-[11px]"
                                aria-label={`Publish publication ${p.id} now`}
                              >
                                <Send className="mr-1 h-3 w-3" />
                                {rowBusyId === p.id ? "Queuing…" : "Publish Now"}
                              </Button>
                              <button
                                type="button"
                                disabled={rowBusyId === p.id || busy}
                                onClick={() => handleStartEditSchedule(p)}
                                aria-label={`Edit schedule time for publication ${p.id}`}
                                title="Edit schedule time"
                                className="inline-flex h-8 w-8 items-center justify-center rounded border border-border text-muted-foreground hover:border-primary/50 hover:text-primary"
                              >
                                <Calendar className="h-3.5 w-3.5" />
                              </button>
                            </>
                          )}
                          {(p.status === "failed" || p.status === "skipped_quota") &&
                            (p.final_mp4 ? (
                              <Button
                                type="button"
                                size="sm"
                                variant="outline"
                                disabled={busy}
                                onClick={() => handleRetryPub(p.id)}
                                className="h-8 border-primary/40 bg-[var(--primary-soft)] px-2.5 text-[11px] text-primary"
                              >
                                Retry
                              </Button>
                            ) : (
                              <Badge
                                variant="outline"
                                className="h-7 border-border px-2 font-mono text-[10px] text-muted-foreground"
                                title="Local MP4 was cleaned after publishing. Re-render script to re-post."
                              >
                                Cleaned
                              </Badge>
                            ))}
                          <button
                            type="button"
                            onClick={() => handleDeletePub(p.id)}
                            aria-label={`Delete publication ${p.id}`}
                            className="inline-flex h-8 w-8 items-center justify-center rounded border border-border text-muted-foreground hover:border-[var(--status-danger)]/40 hover:text-[var(--status-danger-text)]"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Group Share Kit Queue */}
      <section aria-label="Group Share Kit Queue" className="space-y-3">
        <div className="flex items-center gap-2">
          <Share2 className="h-4 w-4 text-primary" aria-hidden="true" />
          <h2 className="text-[15px] font-semibold text-foreground">
            Facebook Group Share Kit Queue ({groupShares.filter((g) => g.status === "pending").length} Pending)
          </h2>
        </div>
        {groupShares.length === 0 ? (
          <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-6 text-center text-sm text-muted-foreground">
            No Group Share Kit tasks yet. Add Facebook Groups in <strong>Commerce</strong> and publish a Reel to generate anti-spam captions.
          </div>
        ) : (
          <div className="space-y-3">
            {groupShares.map((task) => (
              <div
                key={task.id}
                className="flex flex-col gap-3 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-4 sm:flex-row sm:items-start sm:justify-between"
              >
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-foreground">{task.group_name}</span>
                    <Badge
                      variant="outline"
                      className={`font-mono text-[11px] uppercase ${
                        task.status === "shared"
                          ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]"
                          : task.status === "skipped"
                          ? "border-border text-muted-foreground"
                          : "border-[var(--status-warn)]/40 text-[var(--status-warn-text)]"
                      }`}
                    >
                      {task.status}
                    </Badge>
                    <span className="text-xs text-muted-foreground">{task.script_title}</span>
                  </div>
                  <p className="whitespace-pre-line text-xs text-foreground/85">{task.spun_caption}</p>
                  {task.hashtags && (
                    <div className="font-mono text-[11px] text-primary">{task.hashtags}</div>
                  )}
                </div>

                <div className="flex shrink-0 flex-wrap gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() =>
                      handleCopy(
                        `${task.spun_caption}\n\n${task.hashtags}${task.page_post_url ? `\n\n${task.page_post_url}` : ""}`,
                        "caption"
                      )
                    }
                    className="min-h-[40px] border-[var(--border-strong)] bg-secondary text-xs text-foreground"
                  >
                    <Copy className="mr-1.5 h-3.5 w-3.5" />
                    Copy Text
                  </Button>
                  {task.group_url && (
                    <a
                      href={task.group_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex min-h-[40px] items-center rounded-md border border-[var(--border-strong)] bg-background px-3 text-xs font-medium text-primary hover:bg-secondary"
                    >
                      Open Group <ExternalLink className="ml-1.5 h-3.5 w-3.5" />
                    </a>
                  )}
                  {task.status === "pending" && (
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => handleUpdateGroupTask(task.id, "shared")}
                      className="min-h-[40px] bg-[var(--status-ok)] text-xs font-semibold text-white hover:opacity-90"
                    >
                      <Check className="mr-1 h-3.5 w-3.5" />
                      Mark Shared
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

export default function PublishPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading publish workspace…</div>}>
      <PublishWorkspace />
    </Suspense>
  );
}
