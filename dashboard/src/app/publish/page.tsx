"use client";

import React, { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  Calendar,
  Check,
  Copy,
  ExternalLink,
  RefreshCw,
  Send,
  Share2,
  Sparkles,
  Trash2,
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
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

function PublishWorkspace() {
  const searchParams = useSearchParams();
  const initialRenderId = Number(searchParams.get("render_id") || 0);

  const [renders, setRenders] = useState<RenderItem[]>([]);
  const [pubs, setPubs] = useState<PublicationItem[]>([]);
  const [destinations, setDestinations] = useState<DestinationItem[]>([]);
  const [groupShares, setGroupShares] = useState<GroupShareTaskItem[]>([]);

  const [selectedRenderId, setSelectedRenderId] = useState<number>(initialRenderId);
  const [selectedDestIds, setSelectedDestIds] = useState<number[]>([]);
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
  const copyCacheRef = useRef<Record<string, GeneratedCopyResponse>>({});

  const [busy, setBusy] = useState(false);
  const [uploadStage, setUploadStage] = useState<string>("");
  const [uploadPct, setUploadPct] = useState<number>(0);
  const [lastLiveUrl, setLastLiveUrl] = useState<string>("");
  const [syncing, setSyncing] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [r, p, d, gs] = await Promise.all([
        apiFetch<RenderItem[]>("/api/renders"),
        apiFetch<PublicationItem[]>("/api/publish"),
        apiFetch<DestinationItem[]>("/api/destinations"),
        apiFetch<GroupShareTaskItem[]>("/api/group-shares"),
      ]);
      const passed = r.filter((x) => x.qc_passed === 1);
      setRenders(passed);
      if (!selectedRenderId && passed.length > 0) {
        setSelectedRenderId(passed[0].id);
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
      apiFetch<{ destination_ids: number[] }>("/api/publish/defaults").catch(() => ({ destination_ids: [] })),
    ])
      .then(([r, p, d, gs, health, defs]) => {
        if (!active) return;
        const passed = r.filter((x) => x.qc_passed === 1);
        setRenders(passed);
        setSelectedRenderId((prev) => prev || (passed.length > 0 ? passed[0].id : 0));
        setPubs(p);
        setDestinations(d);
        setGroupShares(gs);
        const validIds = new Set(d.filter((x) => x.enabled && x.dest_type !== "facebook_group").map((x) => x.id));
        const savedIds = (defs?.destination_ids || []).filter((id) => validIds.has(id));
        setSelectedDestIds(savedIds.length > 0 ? savedIds : Array.from(validIds));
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
    setGeneratingCopy(true);
    apiFetch<GeneratedCopyResponse>("/api/publish/generate-copy", {
      method: "POST",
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
        if (active) setGeneratingCopy(false);
      });
    return () => {
      active = false;
    };
  }, [selectedRenderId, copyLang, applyCopyToForm]);

  const postableDests = destinations.filter((d) => d.dest_type !== "facebook_group");

  async function handlePublish(e: React.FormEvent) {
    e.preventDefault();
    const platforms: Array<"youtube" | "facebook"> = [];
    if (ytChecked) platforms.push("youtube");
    if (fbChecked) platforms.push("facebook");

    if (!selectedRenderId) {
      setError("Select a QC-passed render first.");
      return;
    }
    if (postableDests.length > 0 && selectedDestIds.length === 0 && platforms.length === 0) {
      setError("Select at least one Page/Channel destination or platform.");
      return;
    }

    setBusy(true);
    setNotice("");
    setError("");
    setLastLiveUrl("");
    setUploadStage("1/3 Preparing video & AI metadata...");
    setUploadPct(25);
    const stageTimer1 = setTimeout(() => {
      setUploadStage("2/3 Uploading video binary to Meta / YouTube...");
      setUploadPct(65);
    }, 900);
    const stageTimer2 = setTimeout(() => {
      setUploadStage("3/3 Finalizing Reel & posting first comment...");
      setUploadPct(88);
    }, 3200);
    try {
      const res = await apiFetch<{
        results: Array<{ platform: string; destination_name?: string; status: string; error?: string; url?: string }>;
      }>("/api/publish", {
        method: "POST",
        body: JSON.stringify({
          render_id: selectedRenderId,
          platforms,
          destination_ids: selectedDestIds.length > 0 ? selectedDestIds : [],
          mode,
          scheduled_for: scheduledFor ? new Date(scheduledFor).toISOString() : null,
          title_override: titleOverride.trim() ? titleOverride.trim() : null,
          description_override: descriptionOverride.trim() ? descriptionOverride.trim() : null,
          first_comment: firstComment.trim() ? firstComment.trim() : null,
          spin_captions: spinCaptions,
          create_group_shares: createGroupShares,
        }),
      });
      setUploadPct(100);
      const failed = res.results.filter((x) => x.status === "failed" || x.status === "skipped_quota");
      const succeeded = res.results.filter((x) => x.status !== "failed" && x.status !== "skipped_quota");
      const liveHit = succeeded.find((x) => x.url && x.url.startsWith("http"));
      if (liveHit?.url) {
        setLastLiveUrl(liveHit.url);
      }
      if (succeeded.length > 0) {
        setUploadStage("Published successfully!");
        setNotice(
          `Published: ${succeeded.map((x) => `${x.destination_name || x.platform} (${x.status})`).join(", ")}`
        );
      } else {
        setUploadStage("");
      }
      if (failed.length > 0) {
        setError(
          failed.map((x) => `${x.destination_name || x.platform}: ${x.error || x.status}`).join(" | ")
        );
      }
      await load();
    } catch (err) {
      setUploadStage("");
      setUploadPct(0);
      setError(err instanceof Error ? err.message : "Publish failed");
    } finally {
      clearTimeout(stageTimer1);
      clearTimeout(stageTimer2);
      setBusy(false);
    }
  }

  async function handleSaveDefaultDests() {
    if (selectedDestIds.length === 0) {
      setError("Select at least one Page/Channel before saving defaults.");
      return;
    }
    setBusy(true);
    setNotice("");
    setError("");
    try {
      await apiFetch("/api/publish/defaults", {
        method: "PUT",
        body: JSON.stringify({ destination_ids: selectedDestIds, sync_autopilot: true }),
      });
      setNotice(`Saved ${selectedDestIds.length} default target page(s) permanently & synced Daily 5x Auto-Pilot.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save default pages");
    } finally {
      setBusy(false);
    }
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
      setError("Select a QC-passed render first to generate viral titles & captions.");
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
      setNotice("Generated viral titles, link-free Page caption, Group caption & dynamic first comment.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate social copy");
    } finally {
      setGeneratingCopy(false);
    }
  }

  async function handleRetryPub(pubId: number) {
    setBusy(true);
    setNotice("");
    setError("");
    setUploadStage("Retrying upload to destination...");
    setUploadPct(55);
    try {
      const res = await apiFetch<{
        results: Array<{ destination_name?: string; platform: string; status: string; error?: string; url?: string }>;
      }>(`/api/publish/${pubId}/retry`, { method: "POST" });
      setUploadPct(100);
      const hit = res.results[0];
      if (hit && hit.status !== "failed" && hit.status !== "skipped_quota") {
        setUploadStage("Retry succeeded!");
        if (hit.url?.startsWith("http")) setLastLiveUrl(hit.url);
        setNotice(`Retried ${hit.destination_name || hit.platform}: ${hit.status}`);
      } else if (hit) {
        setUploadStage("");
        setError(`${hit.destination_name || hit.platform}: ${hit.error || hit.status}`);
      }
      await load();
    } catch (err) {
      setUploadStage("");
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

  return (
    <div className="min-w-0 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#1E293B] pb-4">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
            Publish
          </h1>
          <p className="text-xs text-[#94A3B8]">
            YouTube Shorts, multi-page Facebook Reels &amp; Group Share Kit
          </p>
        </div>

        <Button
          type="button"
          variant="outline"
          disabled={syncing}
          onClick={handleSyncInsights}
          className="min-h-[40px] border-[#1E293B] bg-[#101624] text-xs text-[#F8FAFC] hover:bg-[#161F33]"
        >
          <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} />
          Sync Insights
        </Button>
      </div>

      <form
        onSubmit={handlePublish}
        className="space-y-4 rounded-md border border-[#1E293B] bg-[#101624] p-5"
      >
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="render-select">QC-Passed Reel</Label>
            <select
              id="render-select"
              value={selectedRenderId || ""}
              onChange={(e) => setSelectedRenderId(Number(e.target.value))}
              className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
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

          <div className="space-y-1.5">
            <Label htmlFor="publish-mode">Execution Mode</Label>
            <select
              id="publish-mode"
              value={mode}
              onChange={(e) => setMode(e.target.value === "live" ? "live" : "sandbox")}
              className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
            >
              <option value="sandbox">Safe Sandbox (Dry-Run Simulation)</option>
              <option value="live">Live API Upload (Requires Tokens)</option>
            </select>
          </div>
        </div>

        <div className="grid min-w-0 gap-4 md:grid-cols-2">
          <fieldset className="min-w-0 space-y-2 rounded border border-[#1E293B] bg-[#090D16] p-3">
            <legend className="px-1 text-xs font-medium text-[#94A3B8]">
              {postableDests.length > 0 ? "Target Pages / Channels" : "Target Platforms"}
            </legend>
            {postableDests.length > 0 ? (
              <div className="space-y-3 pt-1">
                <div className="flex flex-wrap gap-3">
                  {postableDests.map((d) => {
                    const checked = selectedDestIds.includes(d.id);
                    return (
                      <label
                        key={d.id}
                        className="inline-flex min-h-[36px] items-center gap-2 text-sm cursor-pointer"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={(e) =>
                            setSelectedDestIds((prev) =>
                              e.target.checked
                                ? [...prev, d.id]
                                : prev.filter((x) => x !== d.id)
                            )
                          }
                          className="h-4 w-4 accent-[#06B6D4]"
                        />
                        <span>{d.name}</span>
                        <span className="font-mono text-[10px] uppercase text-[#64748B]">
                          ({d.dest_type === "facebook_page" ? "FB" : "YT"} · {d.today_count ?? 0}/{d.daily_limit})
                        </span>
                      </label>
                    );
                  })}
                </div>
                <div className="flex flex-wrap items-center gap-2 border-t border-[#1E293B] pt-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={handleSaveDefaultDests}
                    className="h-8 border-[#06B6D4]/40 bg-[#06B6D4]/10 text-xs text-[#67E8F9] hover:bg-[#06B6D4]/20"
                  >
                    Save Selected as Default (+ Sync Auto-Pilot)
                  </Button>
                  <button
                    type="button"
                    onClick={() => setSelectedDestIds(postableDests.map((d) => d.id))}
                    className="text-[11px] text-[#94A3B8] hover:text-[#F8FAFC]"
                  >
                    Select All
                  </button>
                  <button
                    type="button"
                    onClick={() => setSelectedDestIds([])}
                    className="text-[11px] text-[#94A3B8] hover:text-[#F8FAFC]"
                  >
                    Clear
                  </button>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap gap-5 pt-1">
                <label className="inline-flex min-h-[36px] items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ytChecked}
                    onChange={(e) => setYtChecked(e.target.checked)}
                    className="h-4 w-4 accent-[#06B6D4]"
                  />
                  YouTube Shorts
                </label>
                <label className="inline-flex min-h-[36px] items-center gap-2 text-sm cursor-pointer">
                  <input
                    type="checkbox"
                    checked={fbChecked}
                    onChange={(e) => setFbChecked(e.target.checked)}
                    className="h-4 w-4 accent-[#06B6D4]"
                  />
                  Facebook Page Reels
                </label>
              </div>
            )}
          </fieldset>

          <div className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="sched-dt">Schedule (Optional — blank publishes immediately)</Label>
              <Input
                id="sched-dt"
                type="datetime-local"
                value={scheduledFor}
                onChange={(e) => setScheduledFor(e.target.value)}
                className="h-11 bg-[#090D16] border-[#1E293B] font-mono text-sm"
              />
            </div>
            {(() => {
              const activeRender = renders.find((r) => r.id === selectedRenderId);
              const mp4Url = activeRender ? outMediaUrl(activeRender.final_mp4) : "";
              if (!activeRender || !mp4Url) return null;
              return (
                <div className="flex items-center gap-3 rounded border border-[#1E293B] bg-[#090D16] p-2.5">
                  <video
                    key={mp4Url}
                    src={mp4Url}
                    controls
                    preload="metadata"
                    className="h-28 w-16 shrink-0 rounded border border-[#1E293B] bg-black object-cover"
                  />
                  <div className="min-w-0 space-y-1 text-xs">
                    <div className="truncate font-semibold text-[#F8FAFC]">
                      {activeRender.script_title || `Render #${activeRender.id}`}
                    </div>
                    <div className="font-mono text-[11px] text-[#94A3B8]">
                      Duration: {activeRender.duration_sec.toFixed(1)}s • QC: {activeRender.qc_score ?? "PASS"}
                    </div>
                    <div className="font-mono text-[10px] text-[#10B981]">
                      1080×1920 H.264 Ready for Upload
                    </div>
                  </div>
                </div>
              );
            })()}
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="title-override">Post Title Override (Optional)</Label>
            <Input
              id="title-override"
              placeholder="Pick or type a viral hook title..."
              value={titleOverride}
              onChange={(e) => setTitleOverride(e.target.value)}
              className="h-11 bg-[#090D16] border-[#1E293B]"
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="first-comment">
              Dynamic First Comment (Auto-generated engagement question / CTA)
            </Label>
            <Input
              id="first-comment"
              placeholder="e.g., আপনার মতে এর কোন অংশটা সবচেয়ে কাজের মনে হলো? কমেন্টে জানান 👇"
              value={firstComment}
              onChange={(e) => setFirstComment(e.target.value)}
              className="h-11 bg-[#090D16] border-[#1E293B]"
            />
          </div>
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor="desc-override">
              Auto-Ready Caption &amp; Hashtags {generatingCopy ? "(Generating…)" : ""}
            </Label>
            <button
              type="button"
              disabled={generatingCopy || !selectedRenderId}
              onClick={handleGenerateCopy}
              className="inline-flex items-center gap-1 text-xs font-medium text-[#06B6D4] hover:text-[#22D3EE] disabled:opacity-50"
            >
              <Sparkles className="h-3 w-3" /> Regenerate AI Caption
            </button>
          </div>
          <Textarea
            id="desc-override"
            rows={3}
            placeholder="Auto-fills viral caption & hashtags when you select a Reel..."
            value={descriptionOverride}
            onChange={(e) => setDescriptionOverride(e.target.value)}
            className="bg-[#090D16] border-[#1E293B]"
          />
        </div>

        <div className="flex flex-wrap items-center gap-5">
          <label className="inline-flex min-h-[36px] items-center gap-2 text-xs text-[#CBD5E1] cursor-pointer">
            <input
              type="checkbox"
              checked={spinCaptions}
              onChange={(e) => setSpinCaptions(e.target.checked)}
              className="h-4 w-4 accent-[#06B6D4]"
            />
            Spin Unique Captions Per Page/Group
          </label>
          <label className="inline-flex min-h-[36px] items-center gap-2 text-xs text-[#CBD5E1] cursor-pointer">
            <input
              type="checkbox"
              checked={createGroupShares}
              onChange={(e) => setCreateGroupShares(e.target.checked)}
              className="h-4 w-4 accent-[#06B6D4]"
            />
            Queue Group Share Kit Tasks
          </label>
        </div>

        {/* AI Post Copy Generator */}
        <div className="space-y-3 rounded-md border border-[#1E293B] bg-[#090D16] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="flex items-center gap-2 text-sm font-semibold text-[#F8FAFC]">
                <Sparkles className="h-4 w-4 text-[#06B6D4]" />
                AI Viral Title, Caption &amp; Hashtags Generator
              </div>
              <p className="text-xs text-[#94A3B8]">
                Generates scroll-stopping titles, link-free Facebook Page caption, Group post variation &amp; dynamic engagement comment.
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Copy language"
                value={copyLang}
                onChange={(e) => setCopyLang(e.target.value === "en" ? "en" : "bn")}
                className="h-10 rounded-md border border-[#1E293B] bg-[#101624] px-2.5 text-xs text-[#F8FAFC]"
              >
                <option value="bn">Bangla (bn-BD)</option>
                <option value="en">English (en-US)</option>
              </select>
              <Button
                type="button"
                variant="outline"
                disabled={generatingCopy || !selectedRenderId}
                onClick={handleGenerateCopy}
                className="min-h-[40px] border-[#06B6D4]/50 bg-[#06B6D4]/10 text-xs text-[#22D3EE] hover:bg-[#06B6D4]/20"
              >
                <Sparkles className="mr-1.5 h-3.5 w-3.5" />
                {generatingCopy ? "Generating…" : "Generate Viral Copy"}
              </Button>
            </div>
          </div>

          {generatedCopy && (
            <div className="space-y-3 border-t border-[#1E293B] pt-3 text-xs">
              <div className="flex flex-wrap gap-2">
                {generatedCopy.title_options.map((t, i) => (
                  <button
                    key={i}
                    type="button"
                    onClick={() => setTitleOverride(t)}
                    className="rounded border border-[#334155] bg-[#101624] px-2.5 py-1.5 text-left text-[#F8FAFC] hover:border-[#06B6D4]"
                  >
                    Use Title #{i + 1}: {t}
                  </button>
                ))}
              </div>
              <div className="grid gap-3 md:grid-cols-2">
                <div className="space-y-1 rounded border border-[#1E293B] bg-[#101624] p-3">
                  <div className="flex items-center justify-between font-semibold text-[#06B6D4]">
                    <span>Facebook Page Caption</span>
                    <button
                      type="button"
                      onClick={() =>
                        handleCopy(
                          `${generatedCopy.page_caption}\n\n${generatedCopy.hashtags.join(" ")}`,
                          "Page caption"
                        )
                      }
                      className="text-[11px] underline"
                    >
                      Copy
                    </button>
                  </div>
                  <p className="whitespace-pre-line text-[#CBD5E1]">{generatedCopy.page_caption}</p>
                </div>
                <div className="space-y-1 rounded border border-[#1E293B] bg-[#101624] p-3">
                  <div className="flex items-center justify-between font-semibold text-[#10B981]">
                    <span>Facebook Group Post</span>
                    <button
                      type="button"
                      onClick={() =>
                        handleCopy(
                          `${generatedCopy.group_caption}\n\n${generatedCopy.hashtags.join(" ")}`,
                          "Group caption"
                        )
                      }
                      className="text-[11px] underline"
                    >
                      Copy
                    </button>
                  </div>
                  <p className="whitespace-pre-line text-[#CBD5E1]">{generatedCopy.group_caption}</p>
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-[11px] text-[#94A3B8]">
                  {generatedCopy.hashtags.join(" ")}
                </span>
                <Button
                  type="button"
                  size="sm"
                  onClick={() => {
                    setTitleOverride(generatedCopy.title_options[0] || "");
                    setDescriptionOverride(
                      `${generatedCopy.page_caption}\n\n${generatedCopy.hashtags.join(" ")}`
                    );
                    setFirstComment(generatedCopy.first_comment_cta);
                    setNotice("Applied AI title, caption & dynamic first-comment to Publish form.");
                  }}
                  className="min-h-[36px] bg-[#10B981] text-xs font-semibold text-[#041016]"
                >
                  Apply All to Publish Form
                </Button>
              </div>
            </div>
          )}
        </div>

        {notice && (
          <div role="status" className="rounded-md border border-[#10B981]/40 bg-[#10B981]/10 px-4 py-2.5 text-sm text-[#34D399]">
            {notice}
          </div>
        )}
        {error && (
          <div role="alert" className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]">
            {error}
          </div>
        )}

        {(busy || uploadStage) && (
          <div className="space-y-2 rounded-md border border-[#06B6D4]/40 bg-[#090D16] p-3.5">
            <div className="flex items-center justify-between text-xs font-medium text-[#F8FAFC]">
              <span>{uploadStage || "Uploading..."}</span>
              <span className="font-mono text-[#06B6D4]">{uploadPct}%</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-[#1E293B]">
              <div
                className="h-full bg-[#06B6D4] transition-all duration-500"
                style={{ width: `${uploadPct}%` }}
              />
            </div>
            {lastLiveUrl && (
              <a
                href={lastLiveUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#10B981] hover:underline"
              >
                Open Live Reel on Facebook/YouTube <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
          </div>
        )}

        <Button
          type="submit"
          disabled={busy || renders.length === 0}
          className="min-h-[44px] bg-[#06B6D4] font-semibold text-[#041016] hover:bg-[#22D3EE]"
        >
          {scheduledFor ? (
            <>
              <Calendar className="mr-2 h-4 w-4" /> Schedule Reel
            </>
          ) : (
            <>
              <Send className="mr-2 h-4 w-4" /> Publish Reel ({mode.toUpperCase()})
            </>
          )}
        </Button>
      </form>

      {/* Compliant Facebook Group Share Kit Queue */}
      <section aria-label="Group Share Kit Queue" className="space-y-3">
        <div className="flex items-center gap-2">
          <Share2 className="h-4 w-4 text-[#06B6D4]" />
          <h2 className="text-sm font-semibold text-[#F8FAFC]">
            Facebook Group Share Kit Queue ({groupShares.filter((g) => g.status === "pending").length} Pending)
          </h2>
        </div>
        {groupShares.length === 0 ? (
          <div className="rounded-md border border-[#1E293B] bg-[#101624] p-6 text-center text-sm text-[#94A3B8]">
            No Group Share Kit tasks yet. Add Facebook Groups in <strong>Commerce &amp; Pages</strong> and publish a Reel to generate unique anti-spam captions.
          </div>
        ) : (
          <div className="space-y-3">
            {groupShares.map((task) => (
              <div
                key={task.id}
                className="flex flex-col gap-3 rounded-md border border-[#1E293B] bg-[#101624] p-4 sm:flex-row sm:items-start sm:justify-between"
              >
                <div className="min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-[#F8FAFC]">{task.group_name}</span>
                    <Badge
                      variant="outline"
                      className={`font-mono text-[11px] uppercase ${
                        task.status === "shared"
                          ? "border-[#10B981]/40 text-[#10B981]"
                          : task.status === "skipped"
                          ? "border-[#64748B]/40 text-[#94A3B8]"
                          : "border-[#F59E0B]/40 text-[#F59E0B]"
                      }`}
                    >
                      {task.status}
                    </Badge>
                    <span className="text-xs text-[#94A3B8]">{task.script_title}</span>
                  </div>
                  <p className="whitespace-pre-line text-xs text-[#CBD5E1]">
                    {task.spun_caption}
                  </p>
                  {task.hashtags && (
                    <div className="font-mono text-[11px] text-[#06B6D4]">{task.hashtags}</div>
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
                    className="min-h-[40px] border-[#334155] bg-[#161F33] text-xs text-[#F8FAFC]"
                  >
                    <Copy className="mr-1.5 h-3.5 w-3.5" />
                    Copy Text
                  </Button>
                  {task.group_url && (
                    <a
                      href={task.group_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex min-h-[40px] items-center rounded-md border border-[#334155] bg-[#090D16] px-3 text-xs font-medium text-[#22D3EE] hover:bg-[#161F33]"
                    >
                      Open Group <ExternalLink className="ml-1.5 h-3.5 w-3.5" />
                    </a>
                  )}
                  {task.status === "pending" && (
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => handleUpdateGroupTask(task.id, "shared")}
                      className="min-h-[40px] bg-[#10B981] text-xs font-semibold text-[#041016] hover:bg-[#34D399]"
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

      <section aria-label="Publication history">
        <h2 className="mb-3 text-sm font-semibold text-[#F8FAFC]">Publication Ledger</h2>
        {pubs.length === 0 ? (
          <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
            No publications recorded yet.
          </div>
        ) : (
          <div
            tabIndex={0}
            role="region"
            aria-label="Publication history table"
            className="overflow-x-auto rounded-md border border-[#1E293B] bg-[#101624]"
          >
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-[#1E293B] text-xs font-medium text-[#94A3B8]">
                  <th className="px-4 py-3">Reel</th>
                  <th className="px-3 py-3">Destination</th>
                  <th className="px-3 py-3">Mode</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3 py-3 text-right">Plays</th>
                  <th className="px-3 py-3 text-right">Reach</th>
                  <th className="px-4 py-3">URL / First Comment</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E293B]">
                {pubs.map((p) => (
                  <tr key={p.id}>
                    <td className="px-4 py-3 font-medium text-[#F8FAFC]">
                      {p.script_title || `Render #${p.render_id}`}
                    </td>
                    <td className="px-3 py-3 font-mono text-xs text-[#CBD5E1]">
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
                            ? "text-[#EF4444]"
                            : p.status === "published"
                            ? "text-[#10B981]"
                            : "text-[#F59E0B]"
                        }
                      >
                        {p.status}
                      </span>
                    </td>
                    <td className="px-3 py-3 text-right font-mono tabular-nums text-[#CBD5E1]">
                      {p.plays_count ?? 0}
                    </td>
                    <td className="px-3 py-3 text-right font-mono tabular-nums text-[#06B6D4]">
                      {p.reach_count ?? 0}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-[#94A3B8]">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0 break-all">
                          {p.url?.startsWith("http") ? (
                            <a
                              href={p.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-1 text-[#06B6D4] hover:underline"
                            >
                              {p.url} <ExternalLink className="h-3 w-3 shrink-0" />
                            </a>
                          ) : (
                            p.error_message || p.url || p.scheduled_for || "—"
                          )}
                          {p.first_comment_status && (
                            <div className="text-[11px] text-[#10B981]">
                              1st Comment: {p.first_comment_status}
                            </div>
                          )}
                        </div>
                        <div className="flex shrink-0 items-center gap-1">
                          {(p.status === "failed" || p.status === "skipped_quota") && (
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              disabled={busy}
                              onClick={() => handleRetryPub(p.id)}
                              className="h-7 border-[#06B6D4]/40 bg-[#06B6D4]/10 px-2 text-[11px] text-[#67E8F9]"
                            >
                              Retry
                            </Button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleDeletePub(p.id)}
                            aria-label={`Delete publication ${p.id}`}
                            className="inline-flex h-7 w-7 items-center justify-center rounded border border-[#1E293B] text-[#64748B] hover:border-[#EF4444]/40 hover:text-[#FCA5A5]"
                          >
                            <Trash2 className="h-3 w-3" />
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
    </div>
  );
}

export default function PublishPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-[#94A3B8]">Loading publish workspace…</div>}>
      <PublishWorkspace />
    </Suspense>
  );
}
