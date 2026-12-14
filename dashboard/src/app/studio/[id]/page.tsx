"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Check, Film, Image as ImageIcon, Volume2, X } from "lucide-react";
import {
  apiFetch,
  outMediaUrl,
  type SceneItem,
  type ScriptItem,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

const TEMPLATES = [
  "hook_title_card",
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

export default function StudioDetailPage() {
  const params = useParams<{ id: string }>();
  const scriptId = Number(params.id);
  const [script, setScript] = useState<ScriptItem | null>(null);
  const [scenes, setScenes] = useState<SceneItem[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string>("");
  const [error, setError] = useState<string>("");

  const load = useCallback(async () => {
    try {
      const data = await apiFetch<ScriptItem>(`/api/scripts/${scriptId}`);
      setScript(data);
      setScenes(data.scenes || []);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load script");
    }
  }, [scriptId]);

  useEffect(() => {
    let active = true;
    apiFetch<ScriptItem>(`/api/scripts/${scriptId}`)
      .then((data) => {
        if (!active) return;
        setScript(data);
        setScenes(data.scenes || []);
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

  function updateLocalScene(sceneId: number, patch: Partial<SceneItem>) {
    setScenes((prev) => prev.map((s) => (s.id === sceneId ? { ...s, ...patch } : s)));
  }

  async function saveScene(scene: SceneItem) {
    setBusy(`save-${scene.id}`);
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
    try {
      await apiFetch(`/api/scenes/${sceneId}/preview-voice`, { method: "POST" });
      await load();
      setStatusMsg("Voice audio synthesized.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice synthesis failed");
    } finally {
      setBusy(null);
    }
  }

  async function regenerateVisuals(sceneId: number) {
    setBusy(`vis-${sceneId}`);
    try {
      await apiFetch(`/api/scenes/${sceneId}/regenerate-visual`, { method: "POST" });
      await load();
      setStatusMsg("Playwright 1080×1920 visuals regenerated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Visual render failed");
    } finally {
      setBusy(null);
    }
  }

  async function startFullRender() {
    setBusy("render");
    try {
      const res = await apiFetch<{ job_id: number }>(`/api/renders/start/${scriptId}`, {
        method: "POST",
      });
      setStatusMsg(`Full FFmpeg VideoToolbox render queued (Job #${res.job_id}). Check Renders & QC.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Render queue failed");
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

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 border-b border-[#1E293B] pb-5 sm:flex-row sm:items-start sm:justify-between">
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
            <Badge variant="outline" className="font-mono text-xs uppercase text-[#F59E0B]">
              {script.status}
            </Badge>
          </div>
          <p className="text-sm text-[#94A3B8]">{script.hook}</p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => setScriptStatus("approved")}
            disabled={busy !== null}
            className="min-h-[44px] border-[#10B981]/40 bg-[#101624] text-[#10B981] hover:bg-[#10B981]/10"
          >
            <Check className="mr-1.5 h-4 w-4" /> Approve
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => setScriptStatus("rejected")}
            disabled={busy !== null}
            className="min-h-[44px] border-[#EF4444]/40 bg-[#101624] text-[#FCA5A5] hover:bg-[#EF4444]/10"
          >
            <X className="mr-1.5 h-4 w-4" /> Reject
          </Button>
          <Button
            type="button"
            onClick={startFullRender}
            disabled={busy !== null}
            className="min-h-[44px] bg-[#06B6D4] font-semibold text-[#041016] hover:bg-[#22D3EE]"
          >
            <Film className="mr-1.5 h-4 w-4" /> Render Full Reel
          </Button>
        </div>
      </div>

      {statusMsg && (
        <div role="status" className="rounded-md border border-[#06B6D4]/40 bg-[#06B6D4]/10 px-4 py-2.5 text-sm text-[#67E8F9]">
          {statusMsg}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}

      <div className="space-y-4">
        {scenes.map((scene) => {
          const mediaUrl = outMediaUrl(scene.visual_path);
          const previewPngUrl =
            mediaUrl && scene.visual_path.endsWith(".webm")
              ? mediaUrl.replace(/\.webm$/, ".png")
              : mediaUrl;
          const audioUrl = outMediaUrl(scene.audio_path);
          return (
            <section
              key={scene.id}
              aria-label={`Scene ${scene.order_no}`}
              className="grid gap-5 rounded-md border border-[#1E293B] bg-[#101624] p-4 lg:grid-cols-[220px_1fr]"
            >
              {/* Visual Preview Column */}
              <div className="space-y-2.5">
                <div className="aspect-[9/16] w-full max-w-[220px] overflow-hidden rounded border border-[#1E293B] bg-[#090D16] flex items-center justify-center">
                  {previewPngUrl && (scene.visual_path.endsWith(".png") || scene.visual_path.endsWith(".webm")) ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={`${previewPngUrl}?t=${encodeURIComponent(scene.visual_path)}`}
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
                  className="w-full max-w-[220px] min-h-[40px] border-[#334155] bg-[#161F33] text-xs"
                >
                  <ImageIcon className="mr-1.5 h-3.5 w-3.5" /> Regenerate Visual
                </Button>
              </div>

              {/* Editor Column */}
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1E293B] pb-3">
                  <span className="font-mono text-xs font-semibold text-[#06B6D4]">
                    SCENE {String(scene.order_no).padStart(2, "0")}
                  </span>
                  <span className="font-mono text-xs tabular-nums text-[#94A3B8]">
                    Duration: {scene.duration_sec}s
                  </span>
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

                <div className="grid gap-3 sm:grid-cols-3">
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
                      <Volume2 className="mr-1.5 h-3.5 w-3.5" /> Test Voice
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

                {audioUrl && (
                  <audio controls src={audioUrl} className="w-full h-9" preload="none" />
                )}
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}
