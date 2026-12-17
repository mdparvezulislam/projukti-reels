"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Check, Eye, EyeOff, HardDrive, Mic, Save, Sparkles, Trash2 } from "lucide-react";
import {
  apiFetch,
  outMediaUrl,
  type SettingsMap,
  type StorageStatsResponse,
  type VoiceListResponse,
  type VoiceProfileItem,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

const SETTING_FIELDS: Array<{
  key: string;
  label: string;
  group: "ai" | "voice" | "publish";
  secret?: boolean;
  placeholder?: string;
}> = [
  { key: "GEMINI_API_KEY", label: "Gemini API Key", group: "ai", secret: true, placeholder: "AIza..." },
  { key: "OLLAMA_MODEL", label: "Local Ollama Model (8GB M1)", group: "ai", placeholder: "qwen3.5:4b" },
  { key: "PEXELS_API_KEY", label: "Pexels API Key (Optional B-Roll)", group: "ai", secret: true },
  { key: "ENABLE_GEMINI_OMNI", label: "Enable Gemini Omni 1.2 Video Hook (true/false)", group: "ai", placeholder: "false" },
  { key: "ENABLE_LYRIA_BGM", label: "Enable Lyria 3.5 Custom BGM (true/false)", group: "ai", placeholder: "false" },
  { key: "SHOP_NAME", label: "Store / Brand Name", group: "publish", placeholder: "My Shop" },
  { key: "SHOP_URL", label: "Store / Website Domain", group: "publish", placeholder: "https://yourstore.example/" },
  { key: "DEFAULT_CTA_KEYWORD", label: "Default Order Comment Keyword", group: "publish", placeholder: "DAM" },
  { key: "DEFAULT_HASHTAGS", label: "Default Brand Hashtags", group: "publish", placeholder: "#Reels #Bangladesh #Viral" },
  { key: "FACEBOOK_COOKIES_PATH", label: "Facebook Cookies File Path (Optional for yt-dlp)", group: "publish" },
  { key: "DEFAULT_LANGUAGE", label: "Default Language (bn / en)", group: "voice", placeholder: "bn" },
  { key: "DEFAULT_TTS_PROVIDER", label: "TTS Provider (auto / gemini / piper / edge)", group: "voice", placeholder: "auto" },
  { key: "DEFAULT_GEMINI_VOICE", label: "Active Gemini Voice ID", group: "voice", placeholder: "Puck" },
  { key: "DEFAULT_VOICE_BN", label: "Bangla Voice (Edge-TTS Fallback)", group: "voice", placeholder: "bn-BD-NabanitaNeural" },
  { key: "DEFAULT_VOICE_EN", label: "English Voice (Edge-TTS Fallback)", group: "voice", placeholder: "en-US-GuyNeural" },
  { key: "PUBLISH_MODE", label: "Publish Mode (sandbox / live)", group: "publish", placeholder: "sandbox" },
  { key: "SCHEDULE_HOURS", label: "Daily Schedule Slots (HH:MM)", group: "publish", placeholder: "11:00,21:00" },
  { key: "META_PAGE_ID", label: "Facebook Page ID", group: "publish" },
  { key: "META_PAGE_ACCESS_TOKEN", label: "Facebook Page Access Token", group: "publish", secret: true },
  { key: "YOUTUBE_CLIENT_SECRETS_PATH", label: "YouTube client_secret.json Path", group: "publish" },
  { key: "YOUTUBE_REFRESH_TOKEN", label: "YouTube OAuth Refresh Token", group: "publish", secret: true },
];

function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const res = String(reader.result || "");
      const idx = res.indexOf(",");
      resolve(idx >= 0 ? res.slice(idx + 1) : res);
    };
    reader.onerror = () => reject(new Error("Failed to read audio file"));
    reader.readAsDataURL(file);
  });
}

export default function SettingsPage() {
  const [values, setValues] = useState<Record<string, string>>({});
  const [revealed, setRevealed] = useState<Record<string, boolean>>({});
  const [voices, setVoices] = useState<VoiceProfileItem[]>([]);
  const [designUrl, setDesignUrl] = useState("");
  const [designName, setDesignName] = useState("BD Creator Energetic Tone");
  const [designDesc, setDesignDesc] = useState("");
  const [designGender, setDesignGender] = useState<"male" | "female">("male");
  const [repName, setRepName] = useState("My Studio Voice");
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [consentFile, setConsentFile] = useState<File | null>(null);
  const [voiceBusy, setVoiceBusy] = useState<string | null>(null);
  const [storage, setStorage] = useState<StorageStatsResponse | null>(null);
  const [cleaningScope, setCleaningScope] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  const refreshAll = useCallback(async () => {
    try {
      const [map, vResp] = await Promise.all([
        apiFetch<SettingsMap>("/api/settings"),
        apiFetch<VoiceListResponse>("/api/voices"),
      ]);
      const next: Record<string, string> = {};
      for (const f of SETTING_FIELDS) {
        next[f.key] = map[f.key]?.value ?? "";
      }
      setValues(next);
      setVoices(vResp.profiles || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings");
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<SettingsMap>("/api/settings"),
      apiFetch<VoiceListResponse>("/api/voices"),
      apiFetch<StorageStatsResponse>("/api/storage/stats"),
    ])
      .then(([map, vResp, st]) => {
        if (!active) return;
        const next: Record<string, string> = {};
        for (const f of SETTING_FIELDS) {
          next[f.key] = map[f.key]?.value ?? "";
        }
        setValues(next);
        setVoices(vResp.profiles || []);
        setStorage(st);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load settings");
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus("");
    setError("");
    try {
      await apiFetch<SettingsMap>("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ updates: values }),
      });
      await refreshAll();
      setStatus("Settings saved to local SQLite studio configuration.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function handleDesignVoice(e: React.FormEvent) {
    e.preventDefault();
    setVoiceBusy("design");
    setError("");
    setStatus("");
    try {
      const res = await apiFetch<{ profile: VoiceProfileItem }>("/api/voices/design", {
        method: "POST",
        body: JSON.stringify({
          display_name: designName,
          source_url: designUrl,
          style_description: designDesc,
          gender: designGender,
          language_code: "bn-IN",
          set_active: true,
        }),
      });
      setDesignUrl("");
      setDesignDesc("");
      await refreshAll();
      setStatus(
        `Designed & activated voice persona "${res.profile.display_name}" (${res.profile.voice_id}).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice style matching failed");
    } finally {
      setVoiceBusy(null);
    }
  }

  async function handleReplicateOwnVoice(e: React.FormEvent) {
    e.preventDefault();
    if (!sourceFile || !consentFile) {
      setError("Please attach both your voice sample audio and spoken consent recording.");
      return;
    }
    setVoiceBusy("replicate");
    setError("");
    setStatus("");
    try {
      const [sourceB64, consentB64] = await Promise.all([
        fileToBase64(sourceFile),
        fileToBase64(consentFile),
      ]);
      const res = await apiFetch<{ profile: VoiceProfileItem }>("/api/voices/replicate", {
        method: "POST",
        body: JSON.stringify({
          display_name: repName,
          source_audio_b64: sourceB64,
          source_mime: sourceFile.type || "audio/wav",
          consent_audio_b64: consentB64,
          consent_mime: consentFile.type || "audio/wav",
          language_code: "bn-IN",
          set_active: true,
        }),
      });
      setSourceFile(null);
      setConsentFile(null);
      await refreshAll();
      setStatus(`Replicated & activated your voice "${res.profile.display_name}" (${res.profile.voice_id}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice replication failed");
    } finally {
      setVoiceBusy(null);
    }
  }

  async function activateVoice(voiceId: string) {
    setVoiceBusy(`act-${voiceId}`);
    setError("");
    try {
      await apiFetch(`/api/voices/${encodeURIComponent(voiceId)}/activate`, { method: "POST" });
      await refreshAll();
      setStatus(`Active reel voice switched to ${voiceId}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to switch voice");
    } finally {
      setVoiceBusy(null);
    }
  }

  async function deleteVoice(voiceId: string) {
    setVoiceBusy(`del-${voiceId}`);
    setError("");
    try {
      await apiFetch(`/api/voices/${encodeURIComponent(voiceId)}`, { method: "DELETE" });
      await refreshAll();
      setStatus(`Removed custom voice ${voiceId}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete voice failed");
    } finally {
      setVoiceBusy(null);
    }
  }

  async function handleStorageCleanup(
    scope: "temp_caches" | "old_ingests" | "failed_renders" | "all_safe"
  ) {
    setCleaningScope(scope);
    setStatus("");
    setError("");
    try {
      const res = await apiFetch<{
        freed_mb: number;
        deleted_files: number;
        after: StorageStatsResponse;
      }>("/api/storage/cleanup", {
        method: "POST",
        body: JSON.stringify({ scope }),
      });
      setStorage(res.after);
      setStatus(
        `Storage cleanup (${scope}) freed ${res.freed_mb} MB (${res.deleted_files} files removed).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Storage cleanup failed");
    } finally {
      setCleaningScope(null);
    }
  }

  function renderGroup(group: "ai" | "voice" | "publish", title: string) {
    const fields = SETTING_FIELDS.filter((f) => f.group === group);
    return (
      <fieldset className="min-w-0 space-y-4 rounded-md border border-[#1E293B] bg-[#101624] p-5">
        <legend className="px-2 text-sm font-semibold text-[#F8FAFC]">{title}</legend>
        <div className="grid min-w-0 gap-4 md:grid-cols-2">
          {fields.map((f) => {
            const isHidden = f.secret && !revealed[f.key];
            return (
              <div key={f.key} className="min-w-0 space-y-1.5">
                <Label htmlFor={`set-${f.key}`}>{f.label}</Label>
                <div className="flex gap-2">
                  <Input
                    id={`set-${f.key}`}
                    name={f.key}
                    type={isHidden ? "password" : "text"}
                    autoComplete="off"
                    spellCheck={false}
                    placeholder={f.placeholder || ""}
                    value={values[f.key] ?? ""}
                    onChange={(e) => setValues((prev) => ({ ...prev, [f.key]: e.target.value }))}
                    className="h-11 bg-[#090D16] border-[#1E293B] font-mono text-sm"
                  />
                  {f.secret && (
                    <button
                      type="button"
                      aria-label={revealed[f.key] ? `Hide ${f.label}` : `Show ${f.label}`}
                      aria-pressed={Boolean(revealed[f.key])}
                      onClick={() =>
                        setRevealed((prev) => ({ ...prev, [f.key]: !prev[f.key] }))
                      }
                      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-md border border-[#1E293B] bg-[#090D16] text-[#94A3B8] hover:text-[#F8FAFC]"
                    >
                      {revealed[f.key] ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </fieldset>
    );
  }

  return (
    <div className="space-y-6">
      <div className="border-b border-[#1E293B] pb-4">
        <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
          Settings &amp; Voices
        </h1>
        <p className="text-xs text-[#94A3B8]">
          Gemini 3.1/4/3.8 Human Voices, Ollama local config, storage &amp; API credentials
        </p>
      </div>

      {status && (
        <div role="status" className="rounded-md border border-[#10B981]/40 bg-[#10B981]/10 px-4 py-2.5 text-sm text-[#34D399]">
          {status}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}

      {/* Voice Style & Clone Lab */}
      <section aria-label="Voice Persona Studio" className="min-w-0 space-y-5 rounded-md border border-[#06B6D4]/30 bg-[#101624] p-4 sm:p-5">
        <div>
          <h2 className="text-base font-semibold text-[#F8FAFC]">
            Voice Persona &amp; Style Matcher (Gemini 3.8 TTS)
          </h2>
          <p className="mt-1 text-xs text-[#94A3B8]">
            Extract vocal energy, Dhaka-Bangla cadence &amp; pronunciation pacing from a YouTube reference URL to design a copyright-safe voice persona, or replicate your own voice with spoken consent.
          </p>
        </div>

        <div className="grid min-w-0 gap-4 md:grid-cols-2">
          {voices.map((v) => {
            const sampleUrl = outMediaUrl(v.sample_audio_path);
            return (
              <div
                key={v.voice_id}
                className={`min-w-0 flex flex-col gap-3 rounded-md border p-3.5 ${
                  v.is_active
                    ? "border-[#10B981]/50 bg-[#090D16]"
                    : "border-[#1E293B] bg-[#090D16]/70"
                }`}
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-semibold text-[#F8FAFC]">
                        {v.display_name}
                      </span>
                      <Badge variant="outline" className="font-mono text-[10px] uppercase">
                        {v.profile_type}
                      </Badge>
                      {v.is_active && (
                        <Badge variant="outline" className="border-[#10B981]/50 font-mono text-[10px] uppercase text-[#10B981]">
                          Active
                        </Badge>
                      )}
                    </div>
                    <div className="mt-0.5 truncate font-mono text-[11px] text-[#64748B]">
                      {v.voice_id} • {v.language_code}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    {!v.is_active && (
                      <Button
                        type="button"
                        size="sm"
                        disabled={voiceBusy !== null}
                        onClick={() => activateVoice(v.voice_id)}
                        className="h-8 bg-[#06B6D4] px-2.5 text-xs font-semibold text-[#041016] hover:bg-[#22D3EE]"
                      >
                        <Check className="mr-1 h-3 w-3" /> Use Voice
                      </Button>
                    )}
                    {v.profile_type !== "prebuilt" && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={voiceBusy !== null}
                        onClick={() => deleteVoice(v.voice_id)}
                        aria-label={`Delete voice ${v.display_name}`}
                        className="h-8 w-8 border-[#EF4444]/40 bg-[#EF4444]/10 p-0 text-[#FCA5A5]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    )}
                  </div>
                </div>

                {v.style_prompt && (
                  <p className="line-clamp-2 text-xs text-[#94A3B8]">{v.style_prompt}</p>
                )}

                {sampleUrl && (
                  <audio controls preload="metadata" src={sampleUrl} className="h-9 w-full" />
                )}
              </div>
            );
          })}
        </div>

        <div className="grid min-w-0 gap-5 border-t border-[#1E293B] pt-5 lg:grid-cols-2">
          <form onSubmit={handleDesignVoice} className="min-w-0 space-y-3 rounded border border-[#1E293B] bg-[#090D16] p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#F8FAFC]">
              <Sparkles className="h-4 w-4 text-[#06B6D4]" />
              Match Delivery Style from YouTube / Prompt
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="vd-name">Persona Name</Label>
                <Input
                  id="vd-name"
                  required
                  value={designName}
                  onChange={(e) => setDesignName(e.target.value)}
                  className="bg-[#101624] border-[#1E293B]"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="vd-gender">Vocal Register</Label>
                <select
                  id="vd-gender"
                  value={designGender}
                  onChange={(e) => setDesignGender(e.target.value as "male" | "female")}
                  className="h-10 w-full rounded-md border border-[#1E293B] bg-[#101624] px-3 text-sm text-[#F8FAFC]"
                >
                  <option value="male">Male Creator</option>
                  <option value="female">Female Creator</option>
                </select>
              </div>
            </div>
            <div className="space-y-1">
              <Label htmlFor="vd-url">Reference YouTube URL (Optional style analyzer)</Label>
              <Input
                id="vd-url"
                value={designUrl}
                onChange={(e) => setDesignUrl(e.target.value)}
                placeholder="https://www.youtube.com/watch?v=..."
                className="bg-[#101624] border-[#1E293B] font-mono text-xs"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="vd-desc">Extra Tone Notes (Optional)</Label>
              <Textarea
                id="vd-desc"
                rows={2}
                value={designDesc}
                onChange={(e) => setDesignDesc(e.target.value)}
                placeholder="Energetic Bangladeshi creator, warm Dhaka tone, dramatic pauses..."
                className="bg-[#101624] border-[#1E293B] text-xs"
              />
            </div>
            <Button
              type="submit"
              disabled={voiceBusy !== null}
              className="min-h-[42px] bg-[#06B6D4] text-xs font-semibold text-[#041016] hover:bg-[#22D3EE]"
            >
              <Sparkles className="mr-1.5 h-3.5 w-3.5" />
              {voiceBusy === "design" ? "Analyzing Style & Designing…" : "Create Matched Voice Persona"}
            </Button>
          </form>

          <form onSubmit={handleReplicateOwnVoice} className="min-w-0 space-y-3 rounded border border-[#1E293B] bg-[#090D16] p-4">
            <div className="flex items-center gap-2 text-sm font-semibold text-[#F8FAFC]">
              <Mic className="h-4 w-4 text-[#10B981]" />
              Clone Your Own Voice (Consent Verified)
            </div>
            <p className="text-[11px] text-[#94A3B8]">
              Upload a 10–30s clip of your voice + your recorded consent saying: &ldquo;I am the owner of this voice and I consent to Google using this voice to create a synthetic voice model.&rdquo;
            </p>
            <div className="space-y-1">
              <Label htmlFor="rep-name">Voice Label</Label>
              <Input
                id="rep-name"
                required
                value={repName}
                onChange={(e) => setRepName(e.target.value)}
                className="bg-[#101624] border-[#1E293B]"
              />
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="rep-src">1. Your Speech Clip (WAV/MP3)</Label>
                <Input
                  id="rep-src"
                  type="file"
                  accept="audio/*"
                  onChange={(e) => setSourceFile(e.target.files?.[0] || null)}
                  className="bg-[#101624] border-[#1E293B] text-xs"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="rep-con">2. Consent Recording (WAV/MP3)</Label>
                <Input
                  id="rep-con"
                  type="file"
                  accept="audio/*"
                  onChange={(e) => setConsentFile(e.target.files?.[0] || null)}
                  className="bg-[#101624] border-[#1E293B] text-xs"
                />
              </div>
            </div>
            <Button
              type="submit"
              variant="outline"
              disabled={voiceBusy !== null}
              className="min-h-[42px] border-[#10B981]/50 bg-[#10B981]/10 text-xs font-semibold text-[#34D399] hover:bg-[#10B981]/20"
            >
              <Mic className="mr-1.5 h-3.5 w-3.5" />
              {voiceBusy === "replicate" ? "Verifying & Cloning…" : "Clone My Verified Voice"}
            </Button>
          </form>
        </div>
      </section>

      <form onSubmit={handleSubmit} className="space-y-6">
        {renderGroup("ai", "AI Models & Stock Media")}
        {renderGroup("voice", "Language & Voice Synthesis")}
        {renderGroup("publish", "YouTube Shorts & Facebook Reels")}

        <Button
          type="submit"
          disabled={saving}
          className="min-h-[44px] bg-[#06B6D4] font-semibold text-[#041016] hover:bg-[#22D3EE]"
        >
          <Save className="mr-2 h-4 w-4" />
          {saving ? "Saving…" : "Save Studio Settings"}
        </Button>
      </form>

      {/* Local Disk & Memory Cleanup Manager */}
      <section
        aria-label="Storage and cache cleanup"
        className="space-y-4 rounded-md border border-[#1E293B] bg-[#101624] p-5"
      >
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-[#F8FAFC]">
              <HardDrive className="h-4 w-4 text-[#06B6D4]" />
              Storage &amp; Memory Cleanup (Mac Mini 8 GB)
            </h2>
            <p className="mt-1 text-xs text-[#94A3B8]">
              Delete temporary intermediate clips, Playwright caches, failed renders, or downloaded raw videos without touching your final QC-passed MP4 reels.
            </p>
          </div>
          <div className="font-mono text-sm font-semibold tabular-nums text-[#06B6D4]">
            {storage ? `${storage.total_mb} MB (${storage.total_files} files)` : "Measuring…"}
          </div>
        </div>

        {storage && (
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-7">
            {Object.entries(storage.breakdown).map(([name, info]) => (
              <div
                key={name}
                className="rounded border border-[#1E293B] bg-[#090D16] px-3 py-2 font-mono"
              >
                <div className="text-[11px] uppercase text-[#94A3B8]">{name}</div>
                <div className="mt-0.5 text-sm font-semibold tabular-nums text-[#F8FAFC]">
                  {info.mb} MB
                </div>
                <div className="text-[10px] tabular-nums text-[#64748B]">{info.files} files</div>
              </div>
            ))}
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            disabled={cleaningScope !== null}
            onClick={() => handleStorageCleanup("temp_caches")}
            className="min-h-[44px] border-[#06B6D4]/40 bg-[#06B6D4]/10 text-xs text-[#22D3EE]"
          >
            <Trash2 className="mr-1.5 h-3.5 w-3.5" />
            {cleaningScope === "temp_caches"
              ? "Cleaning…"
              : "Clean Temp Caches (Keep Final MP4s)"}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={cleaningScope !== null}
            onClick={() => handleStorageCleanup("old_ingests")}
            className="min-h-[44px] border-[#F59E0B]/40 bg-[#F59E0B]/10 text-xs text-[#FBBF24]"
          >
            <Trash2 className="mr-1.5 h-3.5 w-3.5" />
            {cleaningScope === "old_ingests"
              ? "Cleaning…"
              : "Delete Raw Downloaded / Uploaded Videos"}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={cleaningScope !== null}
            onClick={() => handleStorageCleanup("failed_renders")}
            className="min-h-[44px] border-[#334155] bg-[#090D16] text-xs text-[#CBD5E1]"
          >
            Delete Failed Renders
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={cleaningScope !== null}
            onClick={() => handleStorageCleanup("all_safe")}
            className="min-h-[44px] border-[#EF4444]/40 bg-[#EF4444]/10 text-xs text-[#FCA5A5]"
          >
            Clean All Caches &amp; Sources
          </Button>
        </div>
      </section>
    </div>
  );
}
