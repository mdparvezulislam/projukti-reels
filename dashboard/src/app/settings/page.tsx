"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  HardDrive,
  Mic,
  RotateCcw,
  Save,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  apiFetch,
  outMediaUrl,
  type SettingEntry,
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

const FALLBACK_FIELD_META: Array<{
  key: string;
  label: string;
  group: "ai" | "voice" | "publish" | "models" | "sources";
  secret?: boolean;
  placeholder?: string;
}> = [
  { key: "GEMINI_API_KEY", label: "Gemini API Key", group: "ai", secret: true, placeholder: "AIza..." },
  { key: "OLLAMA_BASE_URL", label: "Ollama Base URL", group: "ai", placeholder: "http://127.0.0.1:11434" },
  { key: "OLLAMA_MODEL", label: "Local Ollama Model (8GB M1)", group: "ai", placeholder: "qwen3.5:4b" },
  { key: "PEXELS_API_KEY", label: "Pexels API Key (Optional B-Roll)", group: "ai", secret: true },
  { key: "DEFAULT_LANGUAGE", label: "Default Language", group: "voice", placeholder: "bn" },
  { key: "DEFAULT_TTS_PROVIDER", label: "Default TTS Provider", group: "voice", placeholder: "auto" },
  { key: "STUDIO_NAME", label: "Studio Brand Name", group: "publish", placeholder: "Projukti Reels" },
  { key: "SHOP_NAME", label: "Store / Brand Name", group: "publish", placeholder: "My Shop" },
  { key: "SHOP_URL", label: "Store / Website Domain", group: "publish", placeholder: "https://yourstore.example/" },
  { key: "PUBLISH_MODE", label: "Publish Mode", group: "publish", placeholder: "sandbox" },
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
  const [schemaMap, setSchemaMap] = useState<SettingsMap>({});
  const [values, setValues] = useState<Record<string, string>>({});
  const [revealed, setRevealed] = useState<Record<string, boolean>>({});
  const [showAdvanced, setShowAdvanced] = useState(false);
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

  const hydrateSettings = useCallback((map: SettingsMap) => {
    setSchemaMap(map);
    const next: Record<string, string> = {};
    for (const [k, entry] of Object.entries(map)) {
      next[k] = entry?.value ?? "";
    }
    setValues(next);
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      const [map, vResp] = await Promise.all([
        apiFetch<SettingsMap>("/api/settings"),
        apiFetch<VoiceListResponse>("/api/voices"),
      ]);
      hydrateSettings(map);
      setVoices(vResp.profiles || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load settings");
    }
  }, [hydrateSettings]);

  useEffect(() => {
    let active = true;
    Promise.all([
      apiFetch<SettingsMap>("/api/settings"),
      apiFetch<VoiceListResponse>("/api/voices"),
      apiFetch<StorageStatsResponse>("/api/storage/stats"),
    ])
      .then(([map, vResp, st]) => {
        if (!active) return;
        hydrateSettings(map);
        setVoices(vResp.profiles || []);
        setStorage(st);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Failed to load settings");
      });
    return () => {
      active = false;
    };
  }, [hydrateSettings]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus("");
    setError("");
    try {
      // Only persist keys whose value differs from inherited env/default or was already in DB
      const dirtyUpdates: Record<string, string> = {};
      for (const [k, val] of Object.entries(values)) {
        const entry = schemaMap[k];
        if (!entry) {
          dirtyUpdates[k] = val;
          continue;
        }
        if (entry.source === "db" || val !== (entry.value ?? "")) {
          dirtyUpdates[k] = val;
        }
      }
      const updated = await apiFetch<SettingsMap>("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ updates: dirtyUpdates }),
      });
      hydrateSettings(updated);
      const vResp = await apiFetch<VoiceListResponse>("/api/voices");
      setVoices(vResp.profiles || []);
      setStatus("Settings saved dynamically to SQLite studio configuration.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function handleResetKey(key: string) {
    setSaving(true);
    setStatus("");
    setError("");
    try {
      const updated = await apiFetch<SettingsMap>(`/api/settings/${encodeURIComponent(key)}`, {
        method: "DELETE",
      });
      hydrateSettings(updated);
      setStatus(`Reverted ${key} to its .env / built-in default.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to reset ${key}`);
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

  function getGroupFields(group: "ai" | "voice" | "publish" | "models" | "sources"): SettingEntry[] {
    const fromApi = Object.entries(schemaMap)
      .filter(([, entry]) => entry.group === group)
      .map(([k, entry]) => ({ ...entry, key: entry.key || k }));
    if (fromApi.length > 0) return fromApi;
    return FALLBACK_FIELD_META.filter((f) => f.group === group).map((f) => ({
      key: f.key,
      label: f.label,
      group: f.group,
      value: values[f.key] ?? "",
      is_secret: Boolean(f.secret),
      updated_at: "",
      placeholder: f.placeholder || "",
      options: [],
      multiline: false,
    }));
  }

  function renderGroup(
    group: "ai" | "voice" | "publish" | "models" | "sources",
    title: string
  ) {
    const fields = getGroupFields(group);
    if (fields.length === 0) return null;
    return (
      <fieldset className="min-w-0 space-y-4 rounded-md border border-[#1E293B] bg-[#101624] p-5">
        <legend className="px-2 text-sm font-semibold text-[#F8FAFC]">{title}</legend>
        <div className="grid min-w-0 gap-4 md:grid-cols-2">
          {fields.map((f) => {
            const key = f.key || "";
            const isHidden = f.is_secret && !revealed[key];
            const opts = f.options || [];
            const val = values[key] ?? "";
            return (
              <div
                key={key}
                className={`min-w-0 space-y-1.5 ${f.multiline ? "md:col-span-2" : ""}`}
              >
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor={`set-${key}`} className="truncate">
                    {f.label || key}
                  </Label>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {f.source && (
                      <span
                        className={`rounded px-1.5 py-0.5 font-mono text-[10px] uppercase ${
                          f.source === "db"
                            ? "bg-[#06B6D4]/15 text-[#67E8F9]"
                            : f.source === "env"
                            ? "bg-[#10B981]/15 text-[#6EE7B7]"
                            : "bg-[#161F33] text-[#64748B]"
                        }`}
                      >
                        {f.source}
                      </span>
                    )}
                    {f.source === "db" && (
                      <button
                        type="button"
                        onClick={() => handleResetKey(key)}
                        disabled={saving}
                        title={`Reset ${key} to .env / default`}
                        aria-label={`Reset ${key} to default`}
                        className="inline-flex h-5 items-center gap-1 rounded border border-[#334155] bg-[#090D16] px-1.5 font-mono text-[10px] text-[#94A3B8] hover:text-[#F8FAFC]"
                      >
                        <RotateCcw className="h-2.5 w-2.5" /> Reset
                      </button>
                    )}
                  </div>
                </div>
                <div className="flex gap-2">
                  {opts.length > 0 ? (
                    <select
                      id={`set-${key}`}
                      name={key}
                      value={val}
                      onChange={(e) =>
                        setValues((prev) => ({ ...prev, [key]: e.target.value }))
                      }
                      className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 font-mono text-sm text-[#F8FAFC]"
                    >
                      {!opts.includes(val) && val !== "" && (
                        <option value={val}>{val}</option>
                      )}
                      {opts.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  ) : f.multiline ? (
                    <Textarea
                      id={`set-${key}`}
                      name={key}
                      rows={2}
                      spellCheck={false}
                      placeholder={f.placeholder || ""}
                      value={val}
                      onChange={(e) =>
                        setValues((prev) => ({ ...prev, [key]: e.target.value }))
                      }
                      className="bg-[#090D16] border-[#1E293B] font-mono text-xs"
                    />
                  ) : (
                    <Input
                      id={`set-${key}`}
                      name={key}
                      type={isHidden ? "password" : "text"}
                      autoComplete="off"
                      spellCheck={false}
                      placeholder={f.placeholder || ""}
                      value={val}
                      onChange={(e) =>
                        setValues((prev) => ({ ...prev, [key]: e.target.value }))
                      }
                      className="h-11 bg-[#090D16] border-[#1E293B] font-mono text-sm"
                    />
                  )}
                  {f.is_secret && (
                    <button
                      type="button"
                      aria-label={revealed[key] ? `Hide ${f.label || key}` : `Show ${f.label || key}`}
                      aria-pressed={Boolean(revealed[key])}
                      onClick={() =>
                        setRevealed((prev) => ({ ...prev, [key]: !prev[key] }))
                      }
                      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-md border border-[#1E293B] bg-[#090D16] text-[#94A3B8] hover:text-[#F8FAFC]"
                    >
                      {revealed[key] ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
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
          Dynamic studio runtime configuration, AI model overrides, human voices &amp; storage cleanup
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
              <Label htmlFor="vd-url">Reference YouTube or Facebook Reel URL (Optional style analyzer)</Label>
              <Input
                id="vd-url"
                value={designUrl}
                onChange={(e) => setDesignUrl(e.target.value)}
                placeholder="https://www.youtube.com/... or https://www.facebook.com/reel/..."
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
        {renderGroup("ai", "AI Engines & Pipeline Limits")}
        {renderGroup("voice", "Language & Voice Synthesis")}
        {renderGroup("publish", "Brand, Shop & Publishing")}

        <div className="space-y-4">
          <Button
            type="button"
            variant="outline"
            onClick={() => setShowAdvanced((v) => !v)}
            className="min-h-[40px] border-[#334155] bg-[#101624] text-xs text-[#CBD5E1] hover:bg-[#161F33]"
          >
            {showAdvanced ? (
              <ChevronUp className="mr-1.5 h-3.5 w-3.5 text-[#06B6D4]" />
            ) : (
              <ChevronDown className="mr-1.5 h-3.5 w-3.5 text-[#06B6D4]" />
            )}
            {showAdvanced
              ? "Hide Advanced Model & Source Overrides"
              : "Show Advanced Model & Source Overrides"}
          </Button>

          {showAdvanced && (
            <div className="space-y-6">
              {renderGroup("models", "Gemini Model Registry Overrides")}
              {renderGroup("sources", "Scrapers, Feeds & Network Overrides")}
            </div>
          )}
        </div>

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
            className="h-auto min-h-[44px] max-w-full whitespace-normal py-2 text-left border-[#06B6D4]/40 bg-[#06B6D4]/10 text-xs text-[#22D3EE]"
          >
            <Trash2 className="mr-1.5 h-3.5 w-3.5 shrink-0" />
            {cleaningScope === "temp_caches"
              ? "Cleaning…"
              : "Clean Temp Caches (Keep Final MP4s)"}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={cleaningScope !== null}
            onClick={() => handleStorageCleanup("old_ingests")}
            className="h-auto min-h-[44px] max-w-full whitespace-normal py-2 text-left border-[#F59E0B]/40 bg-[#F59E0B]/10 text-xs text-[#FBBF24]"
          >
            <Trash2 className="mr-1.5 h-3.5 w-3.5 shrink-0" />
            {cleaningScope === "old_ingests"
              ? "Cleaning…"
              : "Delete Raw Downloaded / Uploaded Videos"}
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={cleaningScope !== null}
            onClick={() => handleStorageCleanup("failed_renders")}
            className="h-auto min-h-[44px] max-w-full whitespace-normal py-2 text-left border-[#334155] bg-[#090D16] text-xs text-[#CBD5E1]"
          >
            Delete Failed Renders
          </Button>
          <Button
            type="button"
            variant="outline"
            disabled={cleaningScope !== null}
            onClick={() => handleStorageCleanup("all_safe")}
            className="h-auto min-h-[44px] max-w-full whitespace-normal py-2 text-left border-[#EF4444]/40 bg-[#EF4444]/10 text-xs text-[#FCA5A5]"
          >
            Clean All Caches &amp; Sources
          </Button>
        </div>
      </section>
    </div>
  );
}
