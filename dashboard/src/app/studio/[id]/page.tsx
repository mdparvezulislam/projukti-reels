"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Check,
  Film,
  Image as ImageIcon,
  Maximize2,
  Mic,
  Plus,
  Sparkles,
  Trash2,
  Volume2,
  Wand2,
  X,
} from "lucide-react";
import {
  apiFetch,
  outMediaUrl,
  type JobItem,
  type SceneItem,
  type ScriptItem,
  type VoiceListResponse,
  type VoiceProfileItem,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LiveJobsBar } from "@/components/live-jobs-bar";
import { Textarea } from "@/components/ui/textarea";

const TEMPLATES = [
  "hook_title_card",
  "viral_hook_banner",
  "product_showcase_card",
  "split_reaction_hook",
  "news_headline_card",
  "code_diff_card",
  "metric_counter_card",
  "comparison_split_card",
  "cta_outro_card",
];

const MOTIONS = [
  "zoom_in_fast",
  "zoom_in_slow",
  "pan_up",
  "slide_left",
  "pulse_glow",
  "static_clean",
];

const EMOTIONS: Array<{ value: string; label: string }> = [
  { value: "neutral", label: "Conversational (Natural)" },
  { value: "excited", label: "Excited / High Energy" },
  { value: "warm", label: "Warm / Friendly" },
  { value: "sad", label: "Sad / Emotional" },
  { value: "angry", label: "Angry / Intense" },
  { value: "loud", label: "Loud / Shouting" },
  { value: "suspense", label: "Suspense / Dramatic" },
];

export default function StudioDetailPage() {
  const params = useParams<{ id: string }>();
  const scriptId = Number(params.id);
  const [script, setScript] = useState<ScriptItem | null>(null);
  const [scenes, setScenes] = useState<SceneItem[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [renderJob, setRenderJob] = useState<JobItem | null>(null);
  const [fullscreenUrl, setFullscreenUrl] = useState<string | null>(null);
  const [quality, setQuality] = useState<"standard" | "high" | "ultra">("high");
  const [ttsProvider, setTtsProvider] = useState<"auto" | "gemini" | "piper" | "edge">("auto");
  const [voices, setVoices] = useState<VoiceProfileItem[]>([]);
  const [selectedVoice, setSelectedVoice] = useState<string>("");
  const [voiceDirty, setVoiceDirty] = useState<boolean>(false);
  const [aiNotes, setAiNotes] = useState<Record<number, string>>({});
  const [newSceneHint, setNewSceneHint] = useState("");
  const [mediaTick, setMediaTick] = useState<number>(1);
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [error, setError] = useState<string>("");

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<ScriptItem>(`/api/scripts/${scriptId}`);
      setScript(data);
      setScenes(data.scenes || []);
      setMediaTick((t) => t + 1);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load script");
    }
  }, [scriptId]);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<ScriptItem>(`/api/scripts/${scriptId}`),
      apiFetch<VoiceListResponse>("/api/voices"),
      apiFetch<JobItem[]>("/api/jobs?limit=15"),
    ])
      .then(([data, vResp, jobs]) => {
        if (!active) return;
        setScript(data);
        setScenes(data.scenes || []);
        setVoices(vResp.profiles || []);
        setSelectedVoice(vResp.active_voice || "");
        const runningJob = jobs.find(
          (j) =>
            ["queued", "running"].includes(j.status) &&
            j.payload_json.includes(`"script_id": ${scriptId}`)
        );
        if (runningJob) setRenderJob(runningJob);
        setError("");
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load script");
        }
      });
    return () => {
      active = false;
    };
  }, [scriptId]);

  // Poll active render / auto-perfect job until completion or failure
  useEffect(() => {
    if (!renderJob || !["queued", "running"].includes(renderJob.status)) return;
    let active = true;
    const timer = setInterval(() => {
      apiFetch<JobItem>(`/api/jobs/${renderJob.id}`)
        .then((job) => {
          if (!active) return;
          setRenderJob(job);
          if (job.status === "completed") {
            setStatusMsg(
              "Reel & QC finished successfully! Watch Fullscreen Preview below or open Renders & QC."
            );
            load();
          } else if (job.status === "failed") {
            setError("Render job failed. Check logs below.");
          }
        })
        .catch(() => {});
    }, 2000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [renderJob, load]);

  function updateLocalScene(sceneId: number, patch: Partial<SceneItem>) {
    setScenes((prev) => prev.map((s) => (s.id === sceneId ? { ...s, ...patch } : s)));
  }

  async function saveScene(scene: SceneItem) {
    setBusy(`save-${scene.id}`);
    setError("");
    try {
      await apiFetch(`/api/scenes/${scene.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          narration_text: scene.narration_text,
          on_screen_headline: scene.on_screen_headline,
          on_screen_subtext: scene.on_screen_subtext,
          visual_prompt: scene.visual_prompt,
          template_type: scene.template_type,
          motion: scene.motion,
          emotion: scene.emotion || "neutral",
          duration_sec: Number(scene.duration_sec),
          use_broll: Boolean(scene.use_broll),
        }),
      });
      setStatusMsg(`Scene ${scene.order_no} saved.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setBusy(null);
    }
  }

  async function testVoice(sceneId: number) {
    setBusy(`voice-${sceneId}`);
    setError("");
    try {
      const target = scenes.find((s) => s.id === sceneId);
      if (target) {
        await apiFetch(`/api/scenes/${sceneId}`, {
          method: "PATCH",
          body: JSON.stringify({
            narration_text: target.narration_text,
            emotion: target.emotion || "neutral",
          }),
        });
      }
      const params = new URLSearchParams();
      if (ttsProvider) params.set("tts_provider", ttsProvider);
      if (selectedVoice) params.set("voice", selectedVoice);
      const res = await apiFetch<{ audio_path: string; scene_duration: number; provider_used?: string }>(
        `/api/scenes/${sceneId}/preview-voice?${params.toString()}`,
        { method: "POST" }
      );
      setScenes((prev) =>
        prev.map((s) =>
          s.id === sceneId
            ? { ...s, audio_path: res.audio_path, duration_sec: res.scene_duration }
            : s
        )
      );
      setMediaTick((t) => t + 1);
      setStatusMsg(
        res.provider_used === "edge_fallback" || res.provider_used === "edge"
          ? `Voice synthesized (${res.scene_duration}s) via Edge Neural fallback.`
          : `Human voice synthesized (${res.scene_duration}s via ${res.provider_used || "gemini_live"}).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice synthesis failed");
    } finally {
      setBusy(null);
    }
  }

  async function synthesizeAllVoices(onlyMissing: boolean) {
    setBusy("all-voices");
    setError("");
    try {
      const res = await apiFetch<{ scenes: SceneItem[]; note?: string }>(
        `/api/scripts/${scriptId}/synthesize-voices`,
        {
          method: "POST",
          body: JSON.stringify({
            only_missing: onlyMissing,
            tts_provider: ttsProvider,
            voice: selectedVoice || undefined,
          }),
        }
      );
      if (res.scenes) setScenes(res.scenes);
      setVoiceDirty(false);
      setMediaTick((t) => t + 1);
      setStatusMsg(
        res.note ||
          (onlyMissing
            ? "Missing scene voices generated successfully!"
            : "All scene voices regenerated!")
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Batch voice generation failed");
    } finally {
      setBusy(null);
    }
  }

  async function aiUpgradeScene(sceneId: number) {
    setBusy(`ai-${sceneId}`);
    setError("");
    try {
      const res = await apiFetch<{ scene: SceneItem; elapsed_sec?: number }>(
        `/api/scenes/${sceneId}/ai-rewrite`,
        {
          method: "POST",
          body: JSON.stringify({
            instruction: aiNotes[sceneId] || "",
            regenerate_media: true,
            tts_provider: ttsProvider,
            voice: selectedVoice || undefined,
          }),
        }
      );
      setAiNotes((prev) => ({ ...prev, [sceneId]: "" }));
      if (res.scene) {
        setScenes((prev) => prev.map((s) => (s.id === sceneId ? res.scene : s)));
      }
      setMediaTick((t) => t + 1);
      setStatusMsg(
        `Scene upgraded with AI rewrite + fresh voice & visual${res.elapsed_sec ? ` in ${res.elapsed_sec}s` : ""}.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI scene upgrade failed");
    } finally {
      setBusy(null);
    }
  }

  async function moveScene(sceneId: number, direction: "up" | "down") {
    setBusy(`move-${sceneId}`);
    setError("");
    try {
      const res = await apiFetch<{ scenes: SceneItem[] }>(
        `/api/scripts/${scriptId}/scenes/${sceneId}/move`,
        {
          method: "POST",
          body: JSON.stringify({ direction }),
        }
      );
      if (res.scenes) setScenes(res.scenes);
      setStatusMsg(`Scene moved ${direction}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reorder failed");
    } finally {
      setBusy(null);
    }
  }

  async function removeScene(sceneId: number) {
    setBusy(`del-${sceneId}`);
    setError("");
    try {
      const res = await apiFetch<{ scenes: SceneItem[] }>(
        `/api/scripts/${scriptId}/scenes/${sceneId}`,
        {
          method: "DELETE",
        }
      );
      if (res.scenes) setScenes(res.scenes);
      setStatusMsg("Scene removed.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete scene failed");
    } finally {
      setBusy(null);
    }
  }

  async function addScene() {
    setBusy("add-scene");
    setError("");
    try {
      const res = await apiFetch<{ scene: SceneItem }>(`/api/scripts/${scriptId}/scenes`, {
        method: "POST",
        body: JSON.stringify({ instruction: newSceneHint }),
      });
      setNewSceneHint("");
      if (res.scene) setScenes((prev) => [...prev, res.scene]);
      setStatusMsg("New scene added — click Test Voice or Fix Missing Voices.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Add scene failed");
    } finally {
      setBusy(null);
    }
  }

  async function regenerateVisuals(sceneId: number) {
    setBusy(`vis-${sceneId}`);
    setError("");
    try {
      const res = await apiFetch<{ scene?: SceneItem; elapsed_sec?: number }>(
        `/api/scenes/${sceneId}/regenerate-visual`,
        { method: "POST" }
      );
      if (res.scene) {
        setScenes((prev) => prev.map((s) => (s.id === sceneId ? res.scene! : s)));
      }
      setMediaTick((t) => t + 1);
      setStatusMsg(
        `Playwright 1080×1920 visual regenerated${res.elapsed_sec ? ` in ${res.elapsed_sec}s` : ""}.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Visual render failed");
    } finally {
      setBusy(null);
    }
  }

  async function startFullRender(regenVoices = false) {
    setBusy("render");
    setError("");
    const shouldRegenVoices = regenVoices || voiceDirty || missingVoiceCount > 0;
    try {
      const res = await apiFetch<{ job_id: number }>(`/api/renders/start/${scriptId}`, {
        method: "POST",
        body: JSON.stringify({
          quality,
          tts_provider: ttsProvider,
          voice: selectedVoice || undefined,
          regenerate_voices: shouldRegenVoices,
          regenerate_visuals: true,
        }),
      });
      setVoiceDirty(false);
      const job = await apiFetch<JobItem>(`/api/jobs/${res.job_id}`);
      setRenderJob(job);
      setStatusMsg(
        `New ${quality.toUpperCase()} render Job #${res.job_id} queued${shouldRegenVoices ? " (regenerating human voices)" : ""} — tracking progress below.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Render queue failed");
    } finally {
      setBusy(null);
    }
  }

  async function runAiAutoPerfect() {
    setBusy("auto-perfect");
    setError("");
    try {
      const res = await apiFetch<{ job_id: number }>(`/api/scripts/${scriptId}/ai-perfect`, {
        method: "POST",
        body: JSON.stringify({
          auto_render: true,
          quality: "ultra",
          tts_provider: ttsProvider,
          voice: selectedVoice || undefined,
        }),
      });
      setVoiceDirty(false);
      const job = await apiFetch<JobItem>(`/api/jobs/${res.job_id}`);
      setRenderJob(job);
      setStatusMsg(
        `AI Auto-Perfect + Ultra Render Job #${res.job_id} started — upgrading flow, human voice & 1080p visuals.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI Auto-Perfect failed");
    } finally {
      setBusy(null);
    }
  }

  async function setScriptStatus(status: "approved" | "rejected") {
    setBusy(status);
    try {
      await apiFetch(`/api/scripts/${scriptId}/status?status=${status}`, { method: "PATCH" });
      await load();
      setStatusMsg(`Script marked ${status}.`);
    } finally {
      setBusy(null);
    }
  }

  if (!script) {
    return (
      <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-sm text-[#94A3B8]">
        {error || "Loading studio workspace…"}
      </div>
    );
  }

  const latestRender = script.renders && script.renders.length > 0 ? script.renders[0] : null;
  const latestVideoUrl = latestRender ? outMediaUrl(latestRender.final_mp4) : "";
  const missingVoiceCount = scenes.filter((s) => !s.audio_path).length;
  const jobActive = renderJob !== null && ["queued", "running"].includes(renderJob.status);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 border-b border-[#1E293B] pb-5">
        <div className="space-y-2">
          <Link
            href="/queue"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-[#94A3B8] hover:text-[#F8FAFC]"
          >
            <ArrowLeft className="h-3.5 w-3.5" /> Back to Queue
          </Link>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
              {script.title}
            </h1>
            <Badge variant="outline" className="font-mono text-xs uppercase text-[#06B6D4]">
              {script.language}
            </Badge>
            {script.genre && (
              <Badge variant="outline" className="font-mono text-xs uppercase text-[#FBBF24]">
                {script.genre}
              </Badge>
            )}
            <Badge variant="outline" className="font-mono text-xs uppercase text-[#10B981]">
              {script.status}
            </Badge>
          </div>
          <p className="text-sm text-[#94A3B8]">{script.hook}</p>
        </div>

        {/* Studio Action & Quality Control Bar */}
        <div className="flex flex-wrap items-end gap-2.5 rounded-md border border-[#1E293B] bg-[#101624] p-3.5">
          <div className="space-y-1">
            <Label htmlFor="studio-quality" className="text-[11px] uppercase text-[#94A3B8]">
              Export Quality
            </Label>
            <select
              id="studio-quality"
              value={quality}
              onChange={(e) => setQuality(e.target.value as "standard" | "high" | "ultra")}
              className="h-10 rounded-md border border-[#1E293B] bg-[#090D16] px-2.5 text-xs text-[#F8FAFC]"
            >
              <option value="standard">Standard 1080p (10M)</option>
              <option value="high">Studio High 1080p (12M)</option>
              <option value="ultra">Ultra Cinematic (15M)</option>
            </select>
          </div>

          <div className="space-y-1">
            <Label htmlFor="studio-voice" className="text-[11px] uppercase text-[#94A3B8]">
              Voice Engine
            </Label>
            <select
              id="studio-voice"
              value={ttsProvider}
              onChange={(e) => {
                setTtsProvider(e.target.value as "auto" | "gemini" | "piper" | "edge");
                setVoiceDirty(true);
              }}
              className="h-10 rounded-md border border-[#1E293B] bg-[#090D16] px-2.5 text-xs text-[#F8FAFC]"
            >
              <option value="auto">Auto (Gemini Human Studio)</option>
              <option value="gemini">Gemini Live / 3.8 Human</option>
              <option value="piper">Local M1 Neural (Instant)</option>
              <option value="edge">Edge Cloud Neural</option>
            </select>
          </div>

          <div className="space-y-1">
            <Label htmlFor="studio-persona" className="text-[11px] uppercase text-[#94A3B8]">
              Voice Persona
            </Label>
            <select
              id="studio-persona"
              value={selectedVoice}
              onChange={(e) => {
                setSelectedVoice(e.target.value);
                setVoiceDirty(true);
              }}
              className="h-10 max-w-[220px] rounded-md border border-[#1E293B] bg-[#090D16] px-2.5 text-xs text-[#F8FAFC]"
            >
              {voices.map((v) => (
                <option key={v.voice_id} value={v.voice_id}>
                  {v.display_name}
                </option>
              ))}
            </select>
          </div>

          <Button
            type="button"
            variant="outline"
            onClick={() => synthesizeAllVoices(missingVoiceCount > 0)}
            disabled={busy !== null}
            className={`min-h-[40px] text-xs ${
              missingVoiceCount > 0
                ? "border-[#F59E0B]/50 bg-[#F59E0B]/15 text-[#FDE68A] hover:bg-[#F59E0B]/25"
                : "border-[#334155] bg-[#161F33]"
            }`}
          >
            <Mic className="mr-1.5 h-3.5 w-3.5" />
            {busy === "all-voices"
              ? "Synthesizing…"
              : missingVoiceCount > 0
                ? `Fix ${missingVoiceCount} Missing Voices`
                : "Regenerate All Voices"}
          </Button>

          <Button
            type="button"
            variant="outline"
            onClick={runAiAutoPerfect}
            disabled={busy !== null || jobActive}
            className="min-h-[40px] border-[#06B6D4]/45 bg-[#06B6D4]/10 text-xs font-medium text-[#67E8F9] hover:bg-[#06B6D4]/20"
          >
            <Wand2 className="mr-1.5 h-3.5 w-3.5" /> AI Auto-Perfect &amp; Render
          </Button>

          <Button
            type="button"
            variant="outline"
            onClick={() => setScriptStatus("approved")}
            disabled={busy !== null}
            className="min-h-[40px] border-[#10B981]/40 bg-[#090D16] text-xs text-[#10B981] hover:bg-[#10B981]/10"
          >
            <Check className="mr-1.5 h-3.5 w-3.5" /> Approve
          </Button>

          <Button
            type="button"
            variant="outline"
            onClick={() => setScriptStatus("rejected")}
            disabled={busy !== null}
            className="min-h-[40px] border-[#EF4444]/40 bg-[#090D16] text-xs text-[#FCA5A5] hover:bg-[#EF4444]/10"
          >
            <X className="mr-1.5 h-3.5 w-3.5" /> Reject
          </Button>

          <Button
            type="button"
            onClick={() => startFullRender(false)}
            disabled={busy !== null || jobActive}
            className="ml-auto min-h-[40px] bg-[#06B6D4] text-xs font-semibold text-[#041016] hover:bg-[#22D3EE]"
          >
            <Film className="mr-1.5 h-4 w-4" />
            {jobActive ? `Rendering (${renderJob.status})…` : "New Render Full Reel"}
          </Button>
        </div>
      </div>

      <LiveJobsBar onJobFinished={() => { void load(); }} onRefresh={load} />

      {renderJob && (
        <div className="space-y-2 rounded-md border border-[#1E293B] bg-[#101624] p-4">
          <div className="flex items-center justify-between font-mono text-xs">
            <span className="text-[#06B6D4]">
              RENDER JOB #{renderJob.id} {renderJob.stage_label ? `• ${renderJob.stage_label}` : ""}
            </span>
            <div className="flex items-center gap-2">
              <span className="text-[#06B6D4]">{renderJob.progress_pct ?? 0}%</span>
              <Badge variant="outline" className="uppercase">
                {renderJob.status}
              </Badge>
            </div>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#090D16]">
            <div
              className="h-full rounded-full bg-[#06B6D4] transition-all duration-300"
              style={{ width: `${Math.max(4, renderJob.progress_pct ?? 5)}%` }}
            />
          </div>
          {renderJob.logs && (
            <pre className="overflow-x-auto rounded bg-[#090D16] p-2.5 font-mono text-[11px] text-[#94A3B8]">
              {renderJob.logs}
            </pre>
          )}
        </div>
      )}

      {latestRender && latestVideoUrl && (
        <div className="flex flex-col items-start justify-between gap-4 rounded-md border border-[#10B981]/35 bg-[#101624] p-4 sm:flex-row sm:items-center">
          <div className="space-y-1">
            <div className="font-mono text-xs text-[#10B981]">
              LATEST RENDER #{latestRender.id} • {latestRender.duration_sec.toFixed(1)}s • QC{" "}
              {latestRender.qc_score}
            </div>
            <div className="text-sm text-[#CBD5E1]">
              {latestRender.llm_fix_notes || "Rendered and ready for review."}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => setFullscreenUrl(latestVideoUrl)}
              className="min-h-[40px] border-[#334155] bg-[#161F33] text-xs"
            >
              <Maximize2 className="mr-1.5 h-3.5 w-3.5" /> Fullscreen Preview
            </Button>
            <Link
              href="/renders"
              className="inline-flex min-h-[40px] items-center rounded-md bg-[#06B6D4] px-3.5 text-xs font-semibold text-[#041016] hover:bg-[#22D3EE]"
            >
              Open Renders &amp; QC →
            </Link>
          </div>
        </div>
      )}

      {statusMsg && (
        <div
          role="status"
          className="rounded-md border border-[#06B6D4]/40 bg-[#06B6D4]/10 px-4 py-2.5 text-sm text-[#67E8F9]"
        >
          {statusMsg}
        </div>
      )}
      {error && (
        <div
          role="alert"
          className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]"
        >
          {error}
        </div>
      )}

      <div className="space-y-4">
        {scenes.map((scene, idx) => {
          const mediaUrl = outMediaUrl(scene.visual_path);
          const previewPngUrl =
            mediaUrl && scene.visual_path.endsWith(".webm")
              ? mediaUrl.replace(/\.webm$/, ".png")
              : mediaUrl;
          const audioUrl = outMediaUrl(scene.audio_path);
          const hasAudio = Boolean(audioUrl);
          return (
            <section
              key={scene.id}
              aria-label={`Scene ${scene.order_no}`}
              className="grid gap-5 rounded-md border border-[#1E293B] bg-[#101624] p-4 lg:grid-cols-[220px_1fr]"
            >
              {/* Visual Preview Column */}
              <div className="space-y-2.5">
                <div className="mx-auto aspect-[9/16] w-full max-w-[220px] overflow-hidden rounded border border-[#1E293B] bg-[#090D16] flex items-center justify-center">
                  {previewPngUrl &&
                  (scene.visual_path.endsWith(".png") || scene.visual_path.endsWith(".webm")) ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={`${previewPngUrl}?v=${mediaTick}`}
                      alt={`Scene ${scene.order_no} card`}
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <div className="px-4 text-center font-mono text-xs text-[#64748B]">
                      {scene.template_type}
                      <div className="mt-1 text-[11px]">Click Regenerate Visual</div>
                    </div>
                  )}
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={busy !== null}
                  onClick={() => regenerateVisuals(scene.id)}
                  className="mx-auto flex w-full max-w-[220px] min-h-[40px] border-[#334155] bg-[#161F33] text-xs"
                >
                  <ImageIcon className="mr-1.5 h-3.5 w-3.5" /> Regenerate Visual
                </Button>
              </div>

              {/* Editor Column */}
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1E293B] pb-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-[#06B6D4]">
                      SCENE {String(scene.order_no).padStart(2, "0")}
                    </span>
                    <Badge
                      variant="outline"
                      className={`font-mono text-[10px] uppercase ${
                        hasAudio
                          ? "border-[#10B981]/40 text-[#10B981]"
                          : "border-[#F59E0B]/40 text-[#FDE68A]"
                      }`}
                    >
                      {hasAudio ? `Voice Ready · ${scene.duration_sec}s` : "Voice Missing"}
                    </Badge>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={busy !== null || idx === 0}
                      onClick={() => moveScene(scene.id, "up")}
                      aria-label={`Move scene ${scene.order_no} up`}
                      className="h-8 w-8 border-[#334155] bg-[#161F33] p-0"
                    >
                      <ArrowUp className="h-3.5 w-3.5" />
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={busy !== null || idx === scenes.length - 1}
                      onClick={() => moveScene(scene.id, "down")}
                      aria-label={`Move scene ${scene.order_no} down`}
                      className="h-8 w-8 border-[#334155] bg-[#161F33] p-0"
                    >
                      <ArrowDown className="h-3.5 w-3.5" />
                    </Button>
                    {scenes.length > 2 && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={busy !== null}
                        onClick={() => removeScene(scene.id)}
                        aria-label={`Delete scene ${scene.order_no}`}
                        className="h-8 w-8 border-[#EF4444]/40 bg-[#EF4444]/10 p-0 text-[#FCA5A5] hover:bg-[#EF4444]/20"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                </div>

                {/* Quick AI Change / Rewrite Bar */}
                <div className="flex flex-col gap-2 rounded border border-[#1E293B] bg-[#090D16] p-2.5 sm:flex-row">
                  <Input
                    value={aiNotes[scene.id] || ""}
                    onChange={(e) =>
                      setAiNotes((prev) => ({ ...prev, [scene.id]: e.target.value }))
                    }
                    placeholder="Optional instruction to AI change this scene (e.g. make more dramatic or shorter)…"
                    className="h-9 border-[#1E293B] bg-[#101624] text-xs"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busy !== null}
                    onClick={() => aiUpgradeScene(scene.id)}
                    className="h-9 shrink-0 border-[#06B6D4]/40 bg-[#06B6D4]/10 px-3 text-xs text-[#67E8F9] hover:bg-[#06B6D4]/20"
                  >
                    <Sparkles className="mr-1.5 h-3.5 w-3.5" />
                    {busy === `ai-${scene.id}` ? "Upgrading…" : "AI Change Scene"}
                  </Button>
                </div>

                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <Label htmlFor={`head-${scene.id}`}>On-Screen Headline</Label>
                    <Input
                      id={`head-${scene.id}`}
                      value={scene.on_screen_headline}
                      onChange={(e) =>
                        updateLocalScene(scene.id, { on_screen_headline: e.target.value })
                      }
                      className="bg-[#090D16] border-[#1E293B]"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor={`sub-${scene.id}`}>On-Screen Subtext</Label>
                    <Input
                      id={`sub-${scene.id}`}
                      value={scene.on_screen_subtext}
                      onChange={(e) =>
                        updateLocalScene(scene.id, { on_screen_subtext: e.target.value })
                      }
                      className="bg-[#090D16] border-[#1E293B]"
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor={`nar-${scene.id}`}>Voiceover Narration</Label>
                  <Textarea
                    id={`nar-${scene.id}`}
                    rows={2}
                    value={scene.narration_text}
                    onChange={(e) =>
                      updateLocalScene(scene.id, { narration_text: e.target.value })
                    }
                    className="bg-[#090D16] border-[#1E293B]"
                  />
                </div>

                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <div className="space-y-1.5">
                    <Label htmlFor={`tpl-${scene.id}`}>Template</Label>
                    <select
                      id={`tpl-${scene.id}`}
                      value={scene.template_type}
                      onChange={(e) =>
                        updateLocalScene(scene.id, { template_type: e.target.value })
                      }
                      className="h-10 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
                    >
                      {TEMPLATES.map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`mot-${scene.id}`}>Motion</Label>
                    <select
                      id={`mot-${scene.id}`}
                      value={scene.motion}
                      onChange={(e) => updateLocalScene(scene.id, { motion: e.target.value })}
                      className="h-10 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
                    >
                      {MOTIONS.map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`emo-${scene.id}`}>Emotion / Tone</Label>
                    <select
                      id={`emo-${scene.id}`}
                      value={scene.emotion || "neutral"}
                      onChange={(e) => updateLocalScene(scene.id, { emotion: e.target.value })}
                      className="h-10 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
                    >
                      {EMOTIONS.map((em) => (
                        <option key={em.value} value={em.value}>
                          {em.label}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="space-y-1.5">
                    <Label htmlFor={`dur-${scene.id}`}>Duration (sec)</Label>
                    <Input
                      id={`dur-${scene.id}`}
                      type="number"
                      step="0.1"
                      min="1.5"
                      max="20"
                      value={scene.duration_sec}
                      onChange={(e) =>
                        updateLocalScene(scene.id, { duration_sec: Number(e.target.value) })
                      }
                      className="bg-[#090D16] border-[#1E293B] font-mono tabular-nums"
                    />
                  </div>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor={`vis-${scene.id}`}>B-Roll Visual Prompt (English)</Label>
                  <Input
                    id={`vis-${scene.id}`}
                    value={scene.visual_prompt}
                    onChange={(e) => updateLocalScene(scene.id, { visual_prompt: e.target.value })}
                    className="bg-[#090D16] border-[#1E293B]"
                  />
                </div>

                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <label className="inline-flex min-h-[44px] items-center gap-2 text-xs text-[#CBD5E1] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={Boolean(scene.use_broll)}
                      onChange={(e) =>
                        updateLocalScene(scene.id, { use_broll: e.target.checked ? 1 : 0 })
                      }
                      className="h-4 w-4 accent-[#06B6D4]"
                    />
                    Blend Licensed B-Roll (≤30% rule)
                  </label>

                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      disabled={busy !== null}
                      onClick={() => testVoice(scene.id)}
                      className="min-h-[40px] border-[#334155] bg-[#161F33] text-xs"
                    >
                      <Volume2 className="mr-1.5 h-3.5 w-3.5" />
                      {busy === `voice-${scene.id}` ? "Synthesizing…" : "Test Voice"}
                    </Button>
                    <Button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => saveScene(scene)}
                      className="min-h-[40px] bg-[#06B6D4] text-xs font-semibold text-[#041016] hover:bg-[#22D3EE]"
                    >
                      Save Scene
                    </Button>
                  </div>
                </div>

                {audioUrl ? (
                  <audio
                    key={`audio-${scene.id}-${mediaTick}-${scene.audio_path}`}
                    controls
                    preload="metadata"
                    src={`${audioUrl}?v=${mediaTick}`}
                    className="w-full h-10"
                  />
                ) : (
                  <div className="flex items-center justify-between rounded border border-dashed border-[#F59E0B]/40 bg-[#F59E0B]/5 px-3 py-2 text-xs text-[#FDE68A]">
                    <span>Audio not generated yet for Scene {scene.order_no}.</span>
                    <button
                      type="button"
                      disabled={busy !== null}
                      onClick={() => testVoice(scene.id)}
                      className="font-semibold text-[#06B6D4] underline hover:text-[#67E8F9]"
                    >
                      Generate Now
                    </button>
                  </div>
                )}
              </div>
            </section>
          );
        })}
      </div>

      {/* Add New Scene Footer */}
      <div className="flex flex-col gap-3 rounded-md border border-dashed border-[#334155] bg-[#101624] p-4 sm:flex-row sm:items-center">
        <Input
          value={newSceneHint}
          onChange={(e) => setNewSceneHint(e.target.value)}
          placeholder="Add new scene topic/twist (or leave empty for AI continuation)…"
          className="bg-[#090D16] border-[#1E293B]"
        />
        <Button
          type="button"
          variant="outline"
          disabled={busy !== null}
          onClick={addScene}
          className="min-h-[44px] shrink-0 border-[#06B6D4]/45 bg-[#161F33] text-xs text-[#67E8F9]"
        >
          <Plus className="mr-1.5 h-4 w-4" /> Add Scene
        </Button>
      </div>

      <Dialog open={fullscreenUrl !== null} onOpenChange={(open) => !open && setFullscreenUrl(null)}>
        <DialogContent className="max-w-lg border-[#1E293B] bg-[#090D16] p-4 text-[#F8FAFC]">
          <DialogHeader>
            <DialogTitle className="text-sm">{script.title}</DialogTitle>
          </DialogHeader>
          {fullscreenUrl && (
            <div className="mx-auto aspect-[9/16] h-[78dvh] max-h-[820px] overflow-hidden rounded border border-[#1E293B] bg-black">
              <video
                controls
                autoPlay
                playsInline
                src={fullscreenUrl}
                className="h-full w-full object-contain"
              />
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
