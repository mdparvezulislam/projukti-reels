"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  BookOpen,
  Check,
  Copy,
  ExternalLink,
  Eye,
  EyeOff,
  HardDrive,
  Link2,
  Mic,
  RotateCcw,
  Save,
  Sparkles,
  Trash2,
  Zap,
} from "lucide-react";
import {
  apiFetch,
  getApiUrl,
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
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
  { key: "PEXELS_API_KEY", label: "Pexels API Key (Free HD B-Roll)", group: "ai", secret: true },
  { key: "PIXABAY_API_KEY", label: "Pixabay API Key (Free HD B-Roll)", group: "ai", secret: true },
  { key: "VIDEO_REALISM_TIER", label: "Video Realism Engine", group: "ai", placeholder: "hybrid_cinema_hook" },
  { key: "DEFAULT_LANGUAGE", label: "Default Language", group: "voice", placeholder: "bn" },
  { key: "DEFAULT_TTS_PROVIDER", label: "Default TTS Provider", group: "voice", placeholder: "auto" },
  { key: "STUDIO_NAME", label: "Studio Brand Name", group: "publish", placeholder: "Projukti Reels" },
  { key: "SHOP_NAME", label: "Store / Brand Name", group: "publish", placeholder: "My Shop" },
  { key: "SHOP_URL", label: "Store / Website Domain", group: "publish", placeholder: "https://yourstore.example/" },
  { key: "PUBLISH_MODE", label: "Publish Mode", group: "publish", placeholder: "sandbox" },
];

const FIELD_HELP_LINKS: Record<string, { label: string; href: string }> = {
  GEMINI_API_KEY: { label: "Get Gemini Key", href: "https://aistudio.google.com/apikey" },
  PEXELS_API_KEY: { label: "Get Pexels Key", href: "https://www.pexels.com/api/" },
  PIXABAY_API_KEY: { label: "Get Pixabay Key", href: "https://pixabay.com/api/docs/" },
  FISH_API_KEY: { label: "Get Fish Audio Key", href: "https://fish.audio/app/api-keys/" },
  CARTESIA_API_KEY: { label: "Get Cartesia Free Key", href: "https://play.cartesia.ai/keys" },
  ELEVENLABS_API_KEY: { label: "Get ElevenLabs Key", href: "https://elevenlabs.io/app/settings/api-keys" },
  SARVAM_API_KEY: { label: "Get Sarvam AI Key", href: "https://dashboard.sarvam.ai/" },
  META_PAGE_ID: { label: "Meta Graph Explorer", href: "https://developers.facebook.com/tools/explorer/" },
  META_PAGE_ACCESS_TOKEN: { label: "Meta System Users", href: "https://business.facebook.com/settings/system-users" },
  YOUTUBE_CLIENT_SECRETS_PATH: { label: "Google Cloud Credentials", href: "https://console.cloud.google.com/apis/credentials" },
  YOUTUBE_REFRESH_TOKEN: { label: "Enable YouTube Data API", href: "https://console.cloud.google.com/apis/library/youtube.googleapis.com" },
};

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
  const [voices, setVoices] = useState<VoiceProfileItem[]>([]);
  const [designUrl, setDesignUrl] = useState("");
  const [designName, setDesignName] = useState("BD Creator Energetic Tone");
  const [designDesc, setDesignDesc] = useState("");
  const [designGender, setDesignGender] = useState<"male" | "female">("male");
  const [repName, setRepName] = useState("My Studio Voice");
  const [sourceFile, setSourceFile] = useState<File | null>(null);
  const [consentFile, setConsentFile] = useState<File | null>(null);
  const [remixBaseId, setRemixBaseId] = useState("voice_s96wfse3hn7k");
  const [remixName, setRemixName] = useState("BD Studio Pro v2");
  const [remixNotes, setRemixNotes] = useState(
    "Keep the natural young Dhaka creator warmth, make delivery brisk and conversational, clean word endings, zero trailing vowel stretch."
  );
  const [auditionText, setAuditionText] = useState(
    "নতুন এআই আপডেটে এখন ১ ক্লিকেই রিল তৈরি করা সম্ভব, তবে আসল চমকটা এখনো বাকি!"
  );
  const [auditionResult, setAuditionResult] = useState<{
    audio_path: string;
    provider_used: string;
    duration_sec: number;
  } | null>(null);
  const [refUploadFile, setRefUploadFile] = useState<File | null>(null);
  const [voiceBusy, setVoiceBusy] = useState<string | null>(null);
  const [storage, setStorage] = useState<StorageStatsResponse | null>(null);
  const [cleaningScope, setCleaningScope] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  // Social Connect + Guide state
  const [fbAppId, setFbAppId] = useState("");
  const [fbAppSecret, setFbAppSecret] = useState("");
  const [fbShortToken, setFbShortToken] = useState("");
  const [socialBusy, setSocialBusy] = useState<string | null>(null);
  const [copiedUri, setCopiedUri] = useState(false);
  const [showYtGuide, setShowYtGuide] = useState(false);
  const [showFbGuide, setShowFbGuide] = useState(false);

  const ytCallbackUri = "http://127.0.0.1:8000/api/auth/youtube/callback";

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

  async function saveDirtySettings(extraUpdates: Record<string, string> = {}) {
    const dirtyUpdates: Record<string, string> = { ...extraUpdates };
    for (const [k, val] of Object.entries(values)) {
      if (k in dirtyUpdates) continue;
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
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus("");
    setError("");
    try {
      await saveDirtySettings();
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

  async function handleConnectYouTube() {
    setSocialBusy("yt");
    setStatus("");
    setError("");
    try {
      const secretPath = (values.YOUTUBE_CLIENT_SECRETS_PATH || "").trim();
      if (secretPath) {
        await saveDirtySettings({ YOUTUBE_CLIENT_SECRETS_PATH: secretPath });
      }
      const res = await apiFetch<{ auth_url: string }>("/api/auth/youtube/start");
      window.location.href = res.auth_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "YouTube OAuth failed");
      setSocialBusy(null);
    }
  }

  async function handleExchangeFacebook(e: React.FormEvent) {
    e.preventDefault();
    setSocialBusy("fb");
    setStatus("");
    setError("");
    try {
      const res = await apiFetch<{ pages_connected: number; pages: { name: string }[] }>(
        "/api/auth/facebook/exchange-token",
        {
          method: "POST",
          body: JSON.stringify({
            app_id: fbAppId.trim(),
            app_secret: fbAppSecret.trim(),
            short_token: fbShortToken.trim(),
          }),
        }
      );
      setFbShortToken("");
      await refreshAll();
      setStatus(
        `Connected ${res.pages_connected} Facebook Page(s) with never-expiring tokens: ${res.pages.map((p) => p.name).join(", ")}`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Facebook token exchange failed");
    } finally {
      setSocialBusy(null);
    }
  }

  async function handleSetupDaily5() {
    setSocialBusy("daily5");
    setStatus("");
    setError("");
    try {
      const res = await apiFetch<{
        daily_target: number;
        interval_hours: number;
        slots_csv: string;
        destination_ids: number[];
      }>("/api/automation/setup-daily-5", {
        method: "POST",
        body: JSON.stringify({ daily_target: 10 }),
      });
      await refreshAll();
      setStatus(
        `Daily ${res.daily_target}x BD Peak Auto-Schedule (every ${res.interval_hours}h) active (${res.slots_csv}) for ${res.destination_ids.length} destination(s).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Daily 10x BD peak setup failed");
    } finally {
      setSocialBusy(null);
    }
  }

  async function handleCopyRedirectUri() {
    try {
      await navigator.clipboard.writeText(ytCallbackUri);
      setCopiedUri(true);
      setTimeout(() => setCopiedUri(false), 1800);
    } catch {
      setStatus(`Copy this Redirect URI: ${ytCallbackUri}`);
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
      setStatus(`Designed & activated voice persona "${res.profile.display_name}" (${res.profile.voice_id}).`);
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

  async function handleRemixVoice(e: React.FormEvent) {
    e.preventDefault();
    setVoiceBusy("remix");
    setError("");
    setStatus("");
    try {
      const res = await apiFetch<{ profile: VoiceProfileItem }>("/api/voices/remix", {
        method: "POST",
        body: JSON.stringify({
          base_voice_id: remixBaseId,
          display_name: remixName,
          instructions: remixNotes,
          gender: "male",
          language_code: "bn-BD",
          set_active: true,
        }),
      });
      await refreshAll();
      setStatus(
        `Remixed & activated "${res.profile.display_name}" (${res.profile.voice_id}).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice remixing failed");
    } finally {
      setVoiceBusy(null);
    }
  }

  async function handleAuditionVoice(e: React.FormEvent) {
    e.preventDefault();
    if (!auditionText.trim()) return;
    setVoiceBusy("audition");
    setError("");
    setStatus("");
    try {
      const res = await apiFetch<{
        audio_path: string;
        provider_used: string;
        duration_sec: number;
      }>("/api/voices/audition", {
        method: "POST",
        body: JSON.stringify({
          text: auditionText.trim(),
          voice_id: values.DEFAULT_GEMINI_VOICE || undefined,
          voice_realism_tier: values.VOICE_REALISM_TIER || undefined,
          language: "bn",
          emotion: "neutral",
        }),
      });
      setAuditionResult(res);
      setStatus(`Audition synthesized (${res.duration_sec}s via ${res.provider_used}).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Voice audition failed");
    } finally {
      setVoiceBusy(null);
    }
  }

  async function handleUploadReferenceSample() {
    if (!refUploadFile) {
      setError("Choose a 5-20s clean Bangla audio sample (.wav or .mp3) first.");
      return;
    }
    setVoiceBusy("ref-upload");
    setError("");
    setStatus("");
    try {
      const fd = new FormData();
      fd.append("file", refUploadFile);
      const resp = await fetch(getApiUrl("/api/voices/reference-sample"), {
        method: "POST",
        body: fd,
      });
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || "Upload failed");
      setRefUploadFile(null);
      await refreshAll();
      setStatus(`Local zero-shot clone reference updated: ${data.reference_wav}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reference upload failed");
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
      setStatus(`Storage cleanup (${scope}) freed ${res.freed_mb} MB (${res.deleted_files} files removed).`);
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

  function renderGroup(group: "ai" | "voice" | "publish" | "models" | "sources", title: string) {
    const fields = getGroupFields(group);
    if (fields.length === 0) return null;
    return (
      <fieldset className="min-w-0 space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5">
        <legend className="px-2 text-sm font-semibold text-foreground">{title}</legend>
        <div className="grid min-w-0 gap-4 md:grid-cols-2">
          {fields.map((f) => {
            const key = f.key || "";
            const isHidden = f.is_secret && !revealed[key];
            const opts = f.options || [];
            const val = values[key] ?? "";
            const helpLink = FIELD_HELP_LINKS[key];
            return (
              <div key={key} className={`min-w-0 space-y-1.5 ${f.multiline ? "md:col-span-2" : ""}`}>
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor={`set-${key}`} className="truncate">
                    {f.label || key}
                  </Label>
                  <div className="flex shrink-0 items-center gap-1.5">
                    {helpLink && (
                      <a
                        href={helpLink.href}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 rounded border border-border bg-background px-1.5 py-0.5 text-[10px] font-medium text-primary hover:border-primary/50"
                      >
                        {helpLink.label}
                        <ExternalLink className="h-2.5 w-2.5" />
                      </a>
                    )}
                    {f.source && (
                      <span
                        className={`rounded px-1.5 py-0.5 font-mono text-[10px] uppercase ${
                          f.source === "db"
                            ? "bg-[var(--primary-soft)] text-primary"
                            : f.source === "env"
                            ? "bg-[var(--status-ok-bg)] text-[var(--status-ok-text)]"
                            : "bg-secondary text-muted-foreground"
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
                        className="inline-flex h-6 items-center gap-1 rounded border border-[var(--border-strong)] bg-background px-1.5 font-mono text-[10px] text-muted-foreground hover:text-foreground"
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
                      onChange={(e) => setValues((prev) => ({ ...prev, [key]: e.target.value }))}
                      className="h-11 w-full rounded-md border border-border bg-background px-3 font-mono text-sm text-foreground"
                    >
                      {!opts.includes(val) && val !== "" && <option value={val}>{val}</option>}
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
                      onChange={(e) => setValues((prev) => ({ ...prev, [key]: e.target.value }))}
                      className="bg-background border-border font-mono text-xs"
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
                      onChange={(e) => setValues((prev) => ({ ...prev, [key]: e.target.value }))}
                      className="h-11 bg-background border-border font-mono text-sm"
                    />
                  )}
                  {f.is_secret && (
                    <button
                      type="button"
                      aria-label={revealed[key] ? `Hide ${f.label || key}` : `Show ${f.label || key}`}
                      aria-pressed={Boolean(revealed[key])}
                      onClick={() => setRevealed((prev) => ({ ...prev, [key]: !prev[key] }))}
                      className="flex h-11 w-11 shrink-0 items-center justify-center rounded-md border border-border bg-background text-muted-foreground hover:text-foreground"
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

  const hasGemini = Boolean((values.GEMINI_API_KEY || "").trim());
  const hasFb = Boolean((values.META_PAGE_ID || "").trim() && (values.META_PAGE_ACCESS_TOKEN || "").trim());
  const hasYt = Boolean((values.YOUTUBE_REFRESH_TOKEN || "").trim());
  const dailyAutoOn = Number(values.AUTO_PRODUCE_INTERVAL_HOURS || "0") > 0;
  const publishMode = values.PUBLISH_MODE || "sandbox";

  return (
    <div className="min-w-0 space-y-6">
      {/* Studio Header + Live Telemetry Strip */}
      <div className="flex flex-col gap-4 border-b border-border pb-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-foreground">
            Studio Settings &amp; Social Connect
          </h1>
          <p className="text-xs text-muted-foreground">
            1-Click Facebook &amp; YouTube OAuth, Daily 5x Automation, Gemini Hybrid AI &amp; Voice Studio
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
          <Badge variant="outline" className={hasGemini ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]" : "border-[var(--status-danger)]/40 text-[var(--status-danger-text)]"}>
            Gemini: {hasGemini ? "Ready" : "Missing"}
          </Badge>
          <Badge variant="outline" className={hasFb ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]" : "border-[var(--border-strong)] text-muted-foreground"}>
            FB Page: {hasFb ? "Connected" : "Not Set"}
          </Badge>
          <Badge variant="outline" className={hasYt ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]" : "border-[var(--border-strong)] text-muted-foreground"}>
            YouTube: {hasYt ? "Connected" : "Not Set"}
          </Badge>
          <Badge variant="outline" className={dailyAutoOn ? "border-primary/45 text-primary" : "border-[var(--border-strong)] text-muted-foreground"}>
            Auto 5x: {dailyAutoOn ? "Active" : "Off"}
          </Badge>
          <Badge variant="outline" className="border-primary/45 text-primary">
            Video: {values.VIDEO_REALISM_TIER || "hybrid_cinema_hook"}
          </Badge>
          <Badge variant="outline" className="border-primary/45 text-primary">
            Voice: {values.VOICE_REALISM_TIER || "gemini_studio_v2"}
          </Badge>
          <Badge variant="outline" className={publishMode === "live" ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]" : "border-[var(--status-warn)]/40 text-[var(--status-warn-text)]"}>
            Mode: {publishMode.toUpperCase()}
          </Badge>
        </div>
      </div>

      {status && (
        <div role="status" className="rounded-md border border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] px-4 py-2.5 text-sm text-[var(--status-ok-text)]">
          {status}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-4 py-2.5 text-sm text-[var(--status-danger-text)]">
          {error}
        </div>
      )}

      <Tabs defaultValue="social" className="min-w-0 space-y-5">
        <TabsList className="h-auto w-full flex-wrap justify-start gap-1 border border-border bg-card p-1">
          <TabsTrigger value="social" className="min-h-[40px] gap-1.5 px-3 text-xs">
            <Link2 className="h-3.5 w-3.5" /> Social Connect &amp; Daily 5x
          </TabsTrigger>
          <TabsTrigger value="pipeline" className="min-h-[40px] gap-1.5 px-3 text-xs">
            <Zap className="h-3.5 w-3.5" /> Brand, AI &amp; Limits
          </TabsTrigger>
          <TabsTrigger value="voices" className="min-h-[40px] gap-1.5 px-3 text-xs">
            <Mic className="h-3.5 w-3.5" /> Voices &amp; Style ({voices.length})
          </TabsTrigger>
          <TabsTrigger value="advanced" className="min-h-[40px] gap-1.5 px-3 text-xs">
            <HardDrive className="h-3.5 w-3.5" /> Models, Sources &amp; Storage
          </TabsTrigger>
        </TabsList>

        {/* TAB 1: 1-Click Social Connect + Token Links + Daily 5x Automation */}
        <TabsContent value="social" className="space-y-5">
          {/* Daily 5x Hero Banner */}
          <section className="flex flex-col gap-4 rounded-xl shadow-xs-xl shadow-xs border border-primary/40 bg-card p-5 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <div className="flex items-center gap-2 text-base font-semibold text-foreground">
                <Zap className="h-4 w-4 text-primary" />
                1-Click Daily 10x BD Peak Auto-Generate &amp; Schedule
              </div>
              <p className="text-xs text-muted-foreground">
                Auto-generates up to <span className="font-mono text-foreground">10 Reels/day</span> one by one (every <span className="font-mono text-foreground">1.6h</span>) across balanced BD categories and auto-schedules Facebook &amp; YouTube uploads at daily <span className="font-mono text-foreground">Asia/Dhaka (BST)</span> peak hours (auto-skips Friday Jummah <span className="font-mono text-foreground">11:30–15:30</span>).
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                type="button"
                onClick={handleSetupDaily5}
                disabled={socialBusy !== null}
                className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
              >
                <Zap className="mr-1.5 h-4 w-4" />
                {socialBusy === "daily5" ? "Activating..." : "Enable Daily 10x BD Peak"}
              </Button>
            </div>
          </section>

          <div className="grid min-w-0 gap-5 lg:grid-cols-2">
            {/* Facebook Pages 1-Click Connect-All */}
            <section className="min-w-0 flex flex-col justify-between space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-4 sm:p-5">
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-semibold text-foreground">
                    Facebook Pages — Connect All in 1 Click
                  </h2>
                  <Badge variant="outline" className={hasFb ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]" : "border-[var(--border-strong)] text-muted-foreground"}>
                    {hasFb ? "Connected" : "Setup Needed"}
                  </Badge>
                </div>

                {/* Direct Token Links */}
                <div className="flex flex-wrap gap-2">
                  <a
                    href="https://developers.facebook.com/tools/explorer/"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded border border-border bg-background px-2.5 text-xs font-medium text-primary hover:border-primary/50"
                  >
                    1. Open Graph API Explorer <ExternalLink className="h-3 w-3" />
                  </a>
                  <a
                    href="https://developers.facebook.com/apps/"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded border border-border bg-background px-2.5 text-xs font-medium text-foreground/85 hover:border-[var(--border-strong)]"
                  >
                    2. Meta App ID &amp; Secret <ExternalLink className="h-3 w-3" />
                  </a>
                  <a
                    href="https://business.facebook.com/settings/system-users"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded border border-border bg-background px-2.5 text-xs font-medium text-foreground/85 hover:border-[var(--border-strong)]"
                  >
                    System Users (Permanent) <ExternalLink className="h-3 w-3" />
                  </a>
                </div>

                {/* Click-to-show Guideline */}
                <div className="rounded border border-border bg-background">
                  <button
                    type="button"
                    onClick={() => setShowFbGuide((v) => !v)}
                    className="flex min-h-[40px] w-full items-center justify-between px-3 py-2 text-left text-xs font-medium text-foreground/85 hover:text-foreground"
                  >
                    <span className="flex items-center gap-1.5">
                      <BookOpen className="h-3.5 w-3.5 text-primary" />
                      How to get Never-Expiring Facebook Page Token (30s Guide)
                    </span>
                    <span className="font-mono text-[11px] text-primary">
                      {showFbGuide ? "Hide" : "Show Guide"}
                    </span>
                  </button>
                  {showFbGuide && (
                    <ol className="space-y-1.5 border-t border-border px-3 py-2.5 text-xs text-muted-foreground list-decimal list-inside">
                      <li>Open <strong className="text-foreground">Graph API Explorer</strong> above and select your Meta App.</li>
                      <li>Under <strong className="text-foreground">Permissions</strong>, add <code className="text-primary">pages_show_list</code>, <code className="text-primary">pages_read_engagement</code>, and <code className="text-primary">pages_manage_posts</code>.</li>
                      <li>Click <strong className="text-foreground">Generate Access Token</strong> and copy the User Token.</li>
                      <li>Paste your <strong className="text-foreground">App ID</strong>, <strong className="text-foreground">App Secret</strong> (from Meta App → Settings → Basic), and Token below — we auto-convert it into permanent Page Tokens for <em>all</em> your Pages!</li>
                    </ol>
                  )}
                </div>

                <form onSubmit={handleExchangeFacebook} className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label htmlFor="fb-app-id">Meta App ID (Optional for System User)</Label>
                      <Input
                        id="fb-app-id"
                        value={fbAppId}
                        onChange={(e) => setFbAppId(e.target.value)}
                        placeholder="123456789012345"
                        className="h-11 bg-background border-border font-mono text-xs"
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="fb-app-secret">Meta App Secret</Label>
                      <Input
                        id="fb-app-secret"
                        type="password"
                        value={fbAppSecret}
                        onChange={(e) => setFbAppSecret(e.target.value)}
                        placeholder="••••••••••••••••"
                        className="h-11 bg-background border-border font-mono text-xs"
                      />
                    </div>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="fb-short-token">User Token or System User Token</Label>
                    <Input
                      id="fb-short-token"
                      type="password"
                      required
                      value={fbShortToken}
                      onChange={(e) => setFbShortToken(e.target.value)}
                      placeholder="EAA..."
                      className="h-11 bg-background border-border font-mono text-xs"
                    />
                  </div>
                  <Button
                    type="submit"
                    disabled={socialBusy !== null}
                    className="min-h-[44px] w-full bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
                  >
                    {socialBusy === "fb" ? "Exchanging & Connecting Pages..." : "Connect All My Facebook Pages"}
                  </Button>
                </form>
              </div>
            </section>

            {/* YouTube Shorts 1-Click OAuth */}
            <section className="min-w-0 flex flex-col justify-between space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-4 sm:p-5">
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-base font-semibold text-foreground">
                    YouTube Shorts — 1-Click Localhost OAuth
                  </h2>
                  <Badge variant="outline" className={hasYt ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]" : "border-[var(--border-strong)] text-muted-foreground"}>
                    {hasYt ? "Connected" : "Setup Needed"}
                  </Badge>
                </div>

                {/* Direct Google Cloud Links */}
                <div className="flex flex-wrap gap-2">
                  <a
                    href="https://console.cloud.google.com/apis/library/youtube.googleapis.com"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded border border-border bg-background px-2.5 text-xs font-medium text-primary hover:border-primary/50"
                  >
                    1. Enable YouTube API v3 <ExternalLink className="h-3 w-3" />
                  </a>
                  <a
                    href="https://console.cloud.google.com/apis/credentials"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded border border-border bg-background px-2.5 text-xs font-medium text-foreground/85 hover:border-[var(--border-strong)]"
                  >
                    2. Create OAuth Client JSON <ExternalLink className="h-3 w-3" />
                  </a>
                  <a
                    href="https://console.cloud.google.com/apis/consent"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded border border-border bg-background px-2.5 text-xs font-medium text-foreground/85 hover:border-[var(--border-strong)]"
                  >
                    OAuth Consent Screen <ExternalLink className="h-3 w-3" />
                  </a>
                </div>

                {/* Click-to-show Guideline */}
                <div className="rounded border border-border bg-background">
                  <button
                    type="button"
                    onClick={() => setShowYtGuide((v) => !v)}
                    className="flex min-h-[40px] w-full items-center justify-between px-3 py-2 text-left text-xs font-medium text-foreground/85 hover:text-foreground"
                  >
                    <span className="flex items-center gap-1.5">
                      <BookOpen className="h-3.5 w-3.5 text-primary" />
                      How to connect YouTube from Localhost (30s Guide)
                    </span>
                    <span className="font-mono text-[11px] text-primary">
                      {showYtGuide ? "Hide" : "Show Guide"}
                    </span>
                  </button>
                  {showYtGuide && (
                    <div className="space-y-2 border-t border-border px-3 py-2.5 text-xs text-muted-foreground">
                      <ol className="list-decimal list-inside space-y-1">
                        <li>Enable <strong className="text-foreground">YouTube Data API v3</strong> in Google Cloud Console.</li>
                        <li>Create an <strong className="text-foreground">OAuth 2.0 Client ID</strong> (Web application) and add this exact Authorized Redirect URI:</li>
                      </ol>
                      <div className="flex items-center justify-between gap-2 rounded-xl shadow-xs border border-border bg-card px-2.5 py-1.5 font-mono text-[11px] text-primary">
                        <span className="truncate">{ytCallbackUri}</span>
                        <button
                          type="button"
                          onClick={handleCopyRedirectUri}
                          className="inline-flex shrink-0 items-center gap-1 rounded border border-[var(--border-strong)] px-2 py-0.5 text-[10px] text-foreground hover:border-primary"
                        >
                          {copiedUri ? <Check className="h-3 w-3 text-[var(--status-ok-text)]" /> : <Copy className="h-3 w-3" />}
                          {copiedUri ? "Copied" : "Copy"}
                        </button>
                      </div>
                      <p>3. Download the JSON file, paste its local path below, and click <strong className="text-foreground">Connect YouTube</strong>.</p>
                    </div>
                  )}
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="yt-secrets-quick">Local path to <code className="font-mono text-primary">client_secret.json</code></Label>
                  <Input
                    id="yt-secrets-quick"
                    value={values.YOUTUBE_CLIENT_SECRETS_PATH ?? ""}
                    onChange={(e) =>
                      setValues((prev) => ({ ...prev, YOUTUBE_CLIENT_SECRETS_PATH: e.target.value }))
                    }
                    placeholder="/Users/parvez/CODE/projukti_reels/client_secret.json"
                    className="h-11 bg-background border-border font-mono text-xs"
                  />
                </div>
              </div>

              <Button
                type="button"
                onClick={handleConnectYouTube}
                disabled={socialBusy !== null}
                className="min-h-[44px] w-full bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
              >
                <Link2 className="mr-1.5 h-4 w-4" />
                {socialBusy === "yt" ? "Redirecting to Google..." : "Save Path & Connect YouTube (1-Click OAuth)"}
              </Button>
            </section>
          </div>
        </TabsContent>

        {/* TAB 2: Brand, AI & Limits */}
        <TabsContent value="pipeline" className="space-y-5">
          <form onSubmit={handleSubmit} className="space-y-6">
            {renderGroup("publish", "Brand, Shop & Publishing")}
            {renderGroup("ai", "AI Engines & Pipeline Limits")}
            <Button
              type="submit"
              disabled={saving}
              className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
            >
              <Save className="mr-2 h-4 w-4" />
              {saving ? "Saving…" : "Save Studio Settings"}
            </Button>
          </form>
        </TabsContent>

        {/* TAB 3: Voices & Style */}
        <TabsContent value="voices" className="space-y-5">
          <form onSubmit={handleSubmit} className="space-y-4">
            {renderGroup("voice", "Language, Voice & Reel Style Defaults")}
            <Button
              type="submit"
              disabled={saving}
              className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
            >
              <Save className="mr-2 h-4 w-4" />
              {saving ? "Saving…" : "Save Voice & Style Defaults"}
            </Button>
          </form>

          <section aria-label="Voice Persona Studio" className="min-w-0 space-y-5 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5">
            <div>
              <h2 className="text-base font-semibold text-foreground">
                Voice Persona &amp; Style Matcher (Gemini 3.8 TTS)
              </h2>
              <p className="mt-1 text-xs text-muted-foreground">
                Extract vocal energy, Dhaka-Bangla cadence &amp; pronunciation pacing from a YouTube/Facebook URL or replicate your own voice with spoken consent.
              </p>
            </div>

            <div className="grid min-w-0 gap-4 md:grid-cols-2">
              {voices.map((v) => {
                const sampleUrl = outMediaUrl(v.sample_audio_path);
                return (
                  <div
                    key={v.voice_id}
                    className={`min-w-0 flex flex-col gap-3 rounded-md border p-3.5 ${
                      v.is_active ? "border-[var(--status-ok)]/40 bg-background" : "border-border bg-background/70"
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="truncate text-sm font-semibold text-foreground">{v.display_name}</span>
                          <Badge variant="outline" className="font-mono text-[10px] uppercase">{v.profile_type}</Badge>
                          {v.is_active && (
                            <Badge variant="outline" className="border-[var(--status-ok)]/40 font-mono text-[10px] uppercase text-[var(--status-ok-text)]">
                              Active
                            </Badge>
                          )}
                        </div>
                        <div className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">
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
                            className="h-9 bg-primary px-2.5 text-xs font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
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
                            className="h-9 w-9 border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] p-0 text-[var(--status-danger-text)]"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        )}
                      </div>
                    </div>

                    {v.style_prompt && <p className="line-clamp-2 text-xs text-muted-foreground">{v.style_prompt}</p>}
                    {sampleUrl && <audio controls preload="metadata" src={sampleUrl} className="h-9 w-full" />}
                  </div>
                );
              })}
            </div>

            <div className="grid min-w-0 gap-5 border-t border-border pt-5 lg:grid-cols-2">
              <form onSubmit={handleDesignVoice} className="min-w-0 space-y-3 rounded border border-border bg-background p-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  <Sparkles className="h-4 w-4 text-primary" />
                  Match Delivery Style from YouTube / Prompt
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="vd-name">Persona Name</Label>
                    <Input id="vd-name" required value={designName} onChange={(e) => setDesignName(e.target.value)} className="bg-card border-border" />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="vd-gender">Vocal Register</Label>
                    <select
                      id="vd-gender"
                      value={designGender}
                      onChange={(e) => setDesignGender(e.target.value as "male" | "female")}
                      className="h-10 w-full rounded-xl shadow-xs-xl shadow-xs border border-border bg-card px-3 text-sm text-foreground"
                    >
                      <option value="male">Male Creator</option>
                      <option value="female">Female Creator</option>
                    </select>
                  </div>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="vd-url">Reference YouTube or Facebook Reel URL (Optional)</Label>
                  <Input
                    id="vd-url"
                    value={designUrl}
                    onChange={(e) => setDesignUrl(e.target.value)}
                    placeholder="https://www.youtube.com/... or https://www.facebook.com/reel/..."
                    className="bg-card border-border font-mono text-xs"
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
                    className="bg-card border-border text-xs"
                  />
                </div>
                <Button type="submit" disabled={voiceBusy !== null} className="min-h-[44px] bg-primary text-xs font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]">
                  <Sparkles className="mr-1.5 h-3.5 w-3.5" />
                  {voiceBusy === "design" ? "Analyzing Style & Designing…" : "Create Matched Voice Persona"}
                </Button>
              </form>

              <form onSubmit={handleReplicateOwnVoice} className="min-w-0 space-y-3 rounded border border-border bg-background p-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  <Mic className="h-4 w-4 text-[var(--status-ok-text)]" />
                  Clone Your Own Voice (Consent Verified)
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Upload a 10–30s clip of your voice + your recorded consent saying: &ldquo;I am the owner of this voice and I consent to Google using this voice to create a synthetic voice model.&rdquo;
                </p>
                <div className="space-y-1">
                  <Label htmlFor="rep-name">Voice Label</Label>
                  <Input id="rep-name" required value={repName} onChange={(e) => setRepName(e.target.value)} className="bg-card border-border" />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="rep-src">1. Your Speech Clip (WAV/MP3)</Label>
                    <Input id="rep-src" type="file" accept="audio/*" onChange={(e) => setSourceFile(e.target.files?.[0] || null)} className="bg-card border-border text-xs" />
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="rep-con">2. Consent Recording (WAV/MP3)</Label>
                    <Input id="rep-con" type="file" accept="audio/*" onChange={(e) => setConsentFile(e.target.files?.[0] || null)} className="bg-card border-border text-xs" />
                  </div>
                </div>
                <Button type="submit" variant="outline" disabled={voiceBusy !== null} className="min-h-[44px] border-[var(--status-ok)]/40 bg-[var(--status-ok-bg)] text-xs font-semibold text-[var(--status-ok-text)] hover:bg-[var(--status-ok-bg)]">
                  <Mic className="mr-1.5 h-3.5 w-3.5" />
                  {voiceBusy === "replicate" ? "Verifying & Cloning…" : "Clone My Verified Voice"}
                </Button>
              </form>
            </div>

            <div className="grid min-w-0 gap-5 border-t border-border pt-5 lg:grid-cols-2">
              <form onSubmit={handleRemixVoice} className="min-w-0 space-y-3 rounded border border-border bg-background p-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  <Sparkles className="h-4 w-4 text-primary" />
                  Voice Remix Studio (Tune Speed, Warmth &amp; Tone)
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Keep your favorite voice identity while adjusting delivery pace, vocal depth, or accent cleanly via Gemini 3.8 Voice Remixing.
                </p>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="rmx-base">Base Voice</Label>
                    <select
                      id="rmx-base"
                      value={remixBaseId}
                      onChange={(e) => setRemixBaseId(e.target.value)}
                      className="h-10 w-full rounded-md border border-border bg-card px-3 text-xs text-foreground"
                    >
                      {voices.map((v) => (
                        <option key={v.voice_id} value={v.voice_id}>
                          {v.display_name}
                        </option>
                      ))}
                      <option value="Puck">Puck (Prebuilt Male)</option>
                      <option value="Kore">Kore (Prebuilt Female)</option>
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="rmx-name">Remixed Voice Name</Label>
                    <Input id="rmx-name" required value={remixName} onChange={(e) => setRemixName(e.target.value)} className="bg-card border-border" />
                  </div>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="rmx-inst">Acoustic Refinement Notes</Label>
                  <Textarea
                    id="rmx-inst"
                    rows={2}
                    required
                    value={remixNotes}
                    onChange={(e) => setRemixNotes(e.target.value)}
                    className="bg-card border-border text-xs"
                  />
                </div>
                <Button type="submit" disabled={voiceBusy !== null} className="min-h-[44px] bg-primary text-xs font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]">
                  <Sparkles className="mr-1.5 h-3.5 w-3.5" />
                  {voiceBusy === "remix" ? "Remixing Voice…" : "Remix & Activate Voice"}
                </Button>
              </form>

              <form onSubmit={handleAuditionVoice} className="min-w-0 space-y-3 rounded border border-border bg-background p-4">
                <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                  <Mic className="h-4 w-4 text-primary" />
                  Live Studio Voice Audition (SM7B Mastered)
                </div>
                <p className="text-[11px] text-muted-foreground">
                  Test your selected Voice + Voice Realism Engine + Broadcast EQ chain instantly with any Bangla or Banglish line.
                </p>
                <div className="space-y-1">
                  <Label htmlFor="aud-text">Sample Narration Line</Label>
                  <Textarea
                    id="aud-text"
                    rows={2}
                    required
                    value={auditionText}
                    onChange={(e) => setAuditionText(e.target.value)}
                    className="bg-card border-border text-xs"
                  />
                </div>
                <Button type="submit" variant="outline" disabled={voiceBusy !== null} className="min-h-[44px] border-primary/40 bg-[var(--primary-soft)] text-xs font-semibold text-primary">
                  <Mic className="mr-1.5 h-3.5 w-3.5" />
                  {voiceBusy === "audition" ? "Synthesizing Preview…" : "Audition Active Voice Tier"}
                </Button>
                {auditionResult && outMediaUrl(auditionResult.audio_path) && (
                  <div className="space-y-1.5 pt-1">
                    <div className="font-mono text-[11px] text-muted-foreground">
                      Engine: {auditionResult.provider_used} • {auditionResult.duration_sec}s
                    </div>
                    <audio controls src={`${outMediaUrl(auditionResult.audio_path)}?t=${auditionResult.duration_sec}`} className="h-9 w-full" />
                  </div>
                )}

                <div className="mt-2 space-y-2 border-t border-border pt-3">
                  <Label htmlFor="local-ref-file" className="text-xs text-foreground">
                    Upload Clean Reference Sample for Local BanglaBox Cloner (5–20s WAV/MP3)
                  </Label>
                  <div className="flex flex-wrap gap-2">
                    <Input
                      id="local-ref-file"
                      type="file"
                      accept="audio/*"
                      onChange={(e) => setRefUploadFile(e.target.files?.[0] || null)}
                      className="max-w-xs bg-card border-border text-xs"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      disabled={voiceBusy !== null || !refUploadFile}
                      onClick={handleUploadReferenceSample}
                      className="min-h-[40px] border-border text-xs"
                    >
                      {voiceBusy === "ref-upload" ? "Uploading…" : "Save Local Clone Reference"}
                    </Button>
                  </div>
                </div>
              </form>
            </div>
          </section>
        </TabsContent>

        {/* TAB 4: Models, Sources & Storage */}
        <TabsContent value="advanced" className="space-y-6">
          <form onSubmit={handleSubmit} className="space-y-6">
            {renderGroup("models", "Gemini Model Registry Overrides")}
            {renderGroup("sources", "Scrapers, Feeds & Network Overrides")}
            <Button
              type="submit"
              disabled={saving}
              className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
            >
              <Save className="mr-2 h-4 w-4" />
              {saving ? "Saving…" : "Save Model & Source Overrides"}
            </Button>
          </form>

          <section aria-label="Storage and cache cleanup" className="space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
                  <HardDrive className="h-4 w-4 text-primary" />
                  Storage &amp; Memory Cleanup (Mac Mini 8 GB)
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  Delete temporary intermediate clips, Playwright caches, failed renders, or downloaded raw videos without touching your final QC-passed MP4 reels.
                </p>
              </div>
              <div className="font-mono text-sm font-semibold tabular-nums text-primary">
                {storage ? `${storage.total_mb} MB (${storage.total_files} files)` : "Measuring…"}
              </div>
            </div>

            {storage && (
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 lg:grid-cols-7">
                {Object.entries(storage.breakdown).map(([name, info]) => (
                  <div key={name} className="rounded border border-border bg-background px-3 py-2 font-mono">
                    <div className="text-[11px] uppercase text-muted-foreground">{name}</div>
                    <div className="mt-0.5 text-sm font-semibold tabular-nums text-foreground">{info.mb} MB</div>
                    <div className="text-[10px] tabular-nums text-muted-foreground">{info.files} files</div>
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
                className="h-auto min-h-[44px] max-w-full whitespace-normal py-2 text-left border-primary/40 bg-[var(--primary-soft)] text-xs text-primary"
              >
                <Trash2 className="mr-1.5 h-3.5 w-3.5 shrink-0" />
                {cleaningScope === "temp_caches" ? "Cleaning…" : "Clean Temp Caches (Keep Final MP4s)"}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={cleaningScope !== null}
                onClick={() => handleStorageCleanup("old_ingests")}
                className="h-auto min-h-[44px] max-w-full whitespace-normal py-2 text-left border-[var(--status-warn)]/40 bg-[var(--status-warn-bg)] text-xs text-[var(--status-warn-text)]"
              >
                <Trash2 className="mr-1.5 h-3.5 w-3.5 shrink-0" />
                {cleaningScope === "old_ingests" ? "Cleaning…" : "Delete Raw Downloaded / Uploaded Videos"}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={cleaningScope !== null}
                onClick={() => handleStorageCleanup("failed_renders")}
                className="h-auto min-h-[44px] max-w-full whitespace-normal py-2 text-left border-[var(--border-strong)] bg-background text-xs text-foreground/85"
              >
                Delete Failed Renders
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={cleaningScope !== null}
                onClick={() => handleStorageCleanup("all_safe")}
                className="h-auto min-h-[44px] max-w-full whitespace-normal py-2 text-left border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] text-xs text-[var(--status-danger-text)]"
              >
                Clean All Caches &amp; Sources
              </Button>
            </div>
          </section>
        </TabsContent>
      </Tabs>
    </div>
  );
}
