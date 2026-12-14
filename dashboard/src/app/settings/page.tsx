"use client";

import React, { useEffect, useState } from "react";
import { Eye, EyeOff, Save } from "lucide-react";
import { apiFetch, type SettingsMap } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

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
  { key: "DEFAULT_LANGUAGE", label: "Default Language (bn / en)", group: "voice", placeholder: "bn" },
  { key: "DEFAULT_TTS_PROVIDER", label: "TTS Provider (auto / edge / gemini)", group: "voice", placeholder: "edge" },
  { key: "DEFAULT_VOICE_BN", label: "Bangla Voice (Edge-TTS)", group: "voice", placeholder: "bn-BD-NabanitaNeural" },
  { key: "DEFAULT_VOICE_EN", label: "English Voice (Edge-TTS)", group: "voice", placeholder: "en-US-GuyNeural" },
  { key: "PUBLISH_MODE", label: "Publish Mode (sandbox / live)", group: "publish", placeholder: "sandbox" },
  { key: "SCHEDULE_HOURS", label: "Daily Schedule Slots (HH:MM)", group: "publish", placeholder: "11:00,21:00" },
  { key: "META_PAGE_ID", label: "Facebook Page ID", group: "publish" },
  { key: "META_PAGE_ACCESS_TOKEN", label: "Facebook Page Access Token", group: "publish", secret: true },
  { key: "YOUTUBE_CLIENT_SECRETS_PATH", label: "YouTube client_secret.json Path", group: "publish" },
  { key: "YOUTUBE_REFRESH_TOKEN", label: "YouTube OAuth Refresh Token", group: "publish", secret: true },
];

export default function SettingsPage() {
  const [values, setValues] = useState<Record<string, string>>({});
  const [revealed, setRevealed] = useState<Record<string, boolean>>({});
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<SettingsMap>("/api/settings")
      .then((map) => {
        const next: Record<string, string> = {};
        for (const f of SETTING_FIELDS) {
          next[f.key] = map[f.key]?.value ?? "";
        }
        setValues(next);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load settings"));
  }, []);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setStatus("");
    setError("");
    try {
      const updated = await apiFetch<SettingsMap>("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ updates: values }),
      });
      const next: Record<string, string> = {};
      for (const f of SETTING_FIELDS) {
        next[f.key] = updated[f.key]?.value ?? values[f.key] ?? "";
      }
      setValues(next);
      setStatus("Settings saved to local SQLite studio configuration.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  function renderGroup(group: "ai" | "voice" | "publish", title: string) {
    const fields = SETTING_FIELDS.filter((f) => f.group === group);
    return (
      <fieldset className="space-y-4 rounded-md border border-[#1E293B] bg-[#101624] p-5">
        <legend className="px-2 text-sm font-semibold text-[#F8FAFC]">{title}</legend>
        <div className="grid gap-4 md:grid-cols-2">
          {fields.map((f) => {
            const isHidden = f.secret && !revealed[f.key];
            return (
              <div key={f.key} className="space-y-1.5">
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
      <div className="border-b border-[#1E293B] pb-5">
        <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
          Studio Settings
        </h1>
        <p className="mt-1 text-sm text-[#94A3B8]">
          API credentials, 8 GB M1 Ollama configuration, voice selection, and platform tokens.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="space-y-6">
        {renderGroup("ai", "AI Models & Stock Media")}
        {renderGroup("voice", "Language & Voice Synthesis")}
        {renderGroup("publish", "YouTube Shorts & Facebook Reels")}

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

        <Button
          type="submit"
          disabled={saving}
          className="min-h-[44px] bg-[#06B6D4] font-semibold text-[#041016] hover:bg-[#22D3EE]"
        >
          <Save className="mr-2 h-4 w-4" />
          {saving ? "Saving…" : "Save Studio Settings"}
        </Button>
      </form>
    </div>
  );
}
