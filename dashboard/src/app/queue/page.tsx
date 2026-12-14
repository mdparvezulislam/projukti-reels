"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Clapperboard,
  Play,
  RefreshCw,
  Sparkles,
  Trash2,
  Wand2,
} from "lucide-react";
import {
  apiFetch,
  type HealthInfo,
  type JobItem,
  type ScriptItem,
  type TopicItem,
  type VoiceListResponse,
  type VoiceProfileItem,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";

const QUICK_TEMPLATES: Array<{
  label: string;
  genre: "story" | "tech" | "news" | "tutorial";
  scenes: number;
  title: string;
  details: string;
}> = [
  {
    label: "Moral Story (Bangla)",
    genre: "story",
    scenes: 6,
    title: "রাইসা ও চালাক শিয়ালের গল্প",
    details:
      "রাইসা নামের এক বুদ্ধিমতী মেয়ে বিকেলে বনের পাশ দিয়ে বাড়ি ফিরছিল। হঠাৎ এক চালাক শিয়াল মিষ্টি কথায় তাকে ভুলিয়ে খাবার নিতে চাইল। রাইসা ভয় না পেয়ে বুদ্ধি খাটিয়ে শিয়ালকে বোকা বানিয়ে নিরাপদে বাড়ি ফিরে এল। শিক্ষা: বিপদে মাথা ঠান্ডা রাখলে বুদ্ধির জোরে সব ফাঁদ এড়ানো যায়।",
  },
  {
    label: "AI Tool Breakdown",
    genre: "tech",
    scenes: 6,
    title: "২০২৬ সালের সেরা ফ্রি AI অটোমেশন টুল",
    details:
      "১. কোন নতুন AI টুলটি এখন ডেভেলপার ও ক্রিয়েটরদের সময় বাঁচাচ্ছে। ২. পুরনো ম্যানুয়াল কাজের তুলনায় স্পিড ও কোয়ালিটি কেমন। ৩. কীভাবে লোকাল বা ক্লাউডে ফ্রি-তে শুরু করবেন।",
  },
  {
    label: "Coding Tip",
    genre: "tutorial",
    scenes: 5,
    title: "পাইথন ও FastAPI দিয়ে সুপার-ফাস্ট API টিপস",
    details:
      "কীভাবে async ওয়ার্কার এবং SQLite WAL মোড দিয়ে কোনো ভারী Redis সার্ভার ছাড়াই Mac Mini M1-এ ব্যাকগ্রাউন্ড জব প্রসেস করা যায়, ৩টি প্র্যাকটিক্যাল কোড ধাপসহ।",
  },
  {
    label: "Before vs After",
    genre: "tech",
    scenes: 6,
    title: "ম্যানুয়াল ভিডিও এডিটিং বনাম ১০০% অটোমেটেড AI স্টুডিও",
    details:
      "আগে ঘণ্টার পর ঘণ্টা স্ক্রিপ্ট, ভয়েসওভার আর সাবটাইটেল বসাতে লাগত। এখন ১ ক্লিকে স্ক্রিপ্ট, ন্যাচারাল ভয়েস, মোশন কার্ড ও ক্যাপশনসহ রিল তৈরি হয়—বাস্তব তুলনা ও লাভ।",
  },
];

export default function QueuePage() {
  const [activeTab, setActiveTab] = useState("scripts");
  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [scripts, setScripts] = useState<ScriptItem[]>([]);
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [notice, setNotice] = useState<string>("");
  const [error, setError] = useState<string>("");

  // Custom Video / Story form state
  const [customTitle, setCustomTitle] = useState("");
  const [customDetails, setCustomDetails] = useState("");
  const [customGenre, setCustomGenre] = useState<"story" | "tech" | "news" | "tutorial">("story");
  const [customLang, setCustomLang] = useState<"bn" | "en">("bn");
  const [customScenes, setCustomScenes] = useState(6);
  const [customTts, setCustomTts] = useState<"auto" | "gemini" | "piper" | "edge">("auto");
  const [voices, setVoices] = useState<VoiceProfileItem[]>([]);
  const [customVoice, setCustomVoice] = useState<string>("");
  const [customAutoRender, setCustomAutoRender] = useState(true);

  const loadAll = useCallback(async () => {
    try {
      const [t, s, j, h, v] = await Promise.all([
        apiFetch<TopicItem[]>("/api/topics"),
        apiFetch<ScriptItem[]>("/api/scripts"),
        apiFetch<JobItem[]>("/api/jobs"),
        apiFetch<HealthInfo>("/api/health"),
        apiFetch<VoiceListResponse>("/api/voices"),
      ]);
      setTopics(t);
      setScripts(s);
      setJobs(j);
      setHealth(h);
      setVoices(v.profiles || []);
      setCustomVoice((prev) => prev || v.active_voice || "");
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load queue");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    apiFetch<VoiceListResponse>("/api/voices")
      .then((v) => {
        if (!active) return;
        setVoices(v.profiles || []);
        setCustomVoice((prev) => prev || v.active_voice || "");
      })
      .catch(() => {});
    const sync = () => {
      Promise.all([
        apiFetch<TopicItem[]>("/api/topics"),
        apiFetch<ScriptItem[]>("/api/scripts"),
        apiFetch<JobItem[]>("/api/jobs"),
        apiFetch<HealthInfo>("/api/health"),
      ])
        .then(([t, s, j, h]) => {
          if (!active) return;
          setTopics(t);
          setScripts(s);
          setJobs(j);
          setHealth(h);
          setError("");
        })
        .catch((err) => {
          if (active) {
            setError(err instanceof Error ? err.message : "Failed to load queue");
          }
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    };
    sync();
    const timer = setInterval(sync, 4000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  async function handleScrape() {
    setBusyAction("scrape");
    setNotice("");
    try {
      const res = await apiFetch<{ job_id?: number }>("/api/topics/scrape", {
        method: "POST",
      });
      setNotice(`Scrape & rank job #${res.job_id ?? "done"} queued.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Scrape failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDeleteScript(scriptId: number) {
    setBusyAction(`del-${scriptId}`);
    setNotice("");
    try {
      await apiFetch(`/api/scripts/${scriptId}`, { method: "DELETE" });
      setScripts((prev) => prev.filter((x) => x.id !== scriptId));
      setNotice(`Script #${scriptId} and its media assets permanently deleted.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleClearJobs() {
    setBusyAction("clear-jobs");
    try {
      await apiFetch("/api/jobs/clear?include_queued=true", { method: "POST" });
      setNotice("Cleared finished and queued jobs.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to clear jobs");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleGenerate(language: "bn" | "en", topicId?: number) {
    setBusyAction(topicId ? `topic-${topicId}` : `gen-${language}`);
    setNotice("");
    try {
      const res = await apiFetch<{ job_id?: number }>("/api/scripts/generate", {
        method: "POST",
        body: JSON.stringify({
          topic_id: topicId ?? null,
          language,
          genre: "tech",
          tts_provider: customTts,
          voice: customVoice || undefined,
          auto_render: true,
        }),
      });
      setNotice(
        `Queued ${language.toUpperCase()} script + render pipeline (Job #${res.job_id ?? "—"}).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Generation failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleExpandBrief() {
    if (!customTitle.trim()) {
      setError("Enter a video title first, then click AI Expand Title.");
      return;
    }
    setBusyAction("expand");
    setError("");
    try {
      const res = await apiFetch<{ details: string; provider: string }>(
        "/api/scripts/expand-brief",
        {
          method: "POST",
          body: JSON.stringify({
            title: customTitle.trim(),
            genre: customGenre,
            language: customLang,
          }),
        }
      );
      setCustomDetails(res.details);
      setNotice(`Expanded story/script brief using ${res.provider}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to expand title");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleCustomSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!customTitle.trim()) {
      setError("Please enter a title or topic.");
      return;
    }
    setBusyAction("custom");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ job_id?: number; script_id?: number }>("/api/scripts/custom", {
        method: "POST",
        body: JSON.stringify({
          title: customTitle.trim(),
          details: customDetails.trim(),
          genre: customGenre,
          language: customLang,
          scene_count: Number(customScenes),
          tts_provider: customTts,
          voice: customVoice || undefined,
          auto_render: customAutoRender,
        }),
      });
      setNotice(
        res.job_id
          ? `Custom ${customGenre} video queued (Job #${res.job_id}). Watch progress below.`
          : `Custom script #${res.script_id} created! Open Studio to review.`
      );
      setCustomTitle("");
      setCustomDetails("");
      setActiveTab(res.job_id ? "jobs" : "scripts");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Custom generation failed");
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 border-b border-[#1E293B] pb-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-[#F8FAFC]">
            Production Queue
          </h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Scraped tech signals, custom AI stories, ranked topics, and Bangla / English reels.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => setActiveTab("custom")}
            className="min-h-[44px] border-[#F59E0B]/50 bg-[#F59E0B]/10 text-[#FBBF24] hover:bg-[#F59E0B]/20"
          >
            <Clapperboard className="mr-2 h-4 w-4" />
            Custom Video
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={handleScrape}
            disabled={busyAction !== null}
            className="min-h-[44px] border-[#334155] bg-[#101624] text-[#F8FAFC] hover:bg-[#161F33]"
          >
            <RefreshCw className={`mr-2 h-4 w-4 ${busyAction === "scrape" ? "animate-spin" : ""}`} />
            Scrape &amp; Rank
          </Button>
          <Button
            type="button"
            onClick={() => handleGenerate("bn")}
            disabled={busyAction !== null}
            className="min-h-[44px] bg-[#06B6D4] font-semibold text-[#041016] hover:bg-[#22D3EE]"
          >
            <Sparkles className="mr-2 h-4 w-4" />
            Auto Reel (BN)
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={() => handleGenerate("en")}
            disabled={busyAction !== null}
            className="min-h-[44px] bg-[#161F33] text-[#F8FAFC] hover:bg-[#1E293B]"
          >
            <Play className="mr-2 h-4 w-4" />
            Auto Reel (EN)
          </Button>
        </div>
      </div>

      {/* Type-first KPI strip */}
      <section aria-label="Pipeline metrics" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs font-medium text-[#94A3B8]">Topics</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F8FAFC]">
            {health?.counts?.topics ?? 0}
          </div>
        </div>
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs font-medium text-[#94A3B8]">Scripts</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F8FAFC]">
            {health?.counts?.scripts ?? 0}
          </div>
        </div>
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs font-medium text-[#94A3B8]">Renders</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#06B6D4]">
            {health?.counts?.renders ?? 0}
          </div>
        </div>
        <div className="rounded-md border border-[#1E293B] bg-[#101624] px-4 py-3">
          <div className="text-xs font-medium text-[#94A3B8]">DuckDB Hooks</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-[#F8FAFC]">
            {health?.analytics?.word_candidates ?? 0}
          </div>
        </div>
      </section>

      {notice && (
        <div role="status" className="rounded-md border border-[#06B6D4]/40 bg-[#06B6D4]/10 px-4 py-2.5 text-sm text-[#67E8F9]">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[#EF4444]/40 bg-[#EF4444]/10 px-4 py-2.5 text-sm text-[#FCA5A5]">
          {error}
        </div>
      )}

      <Tabs value={activeTab} onValueChange={setActiveTab} className="min-w-0 space-y-4">
        <TabsList className="h-auto w-full flex-wrap justify-start gap-1 bg-[#101624] border border-[#1E293B] p-1 sm:w-fit">
          <TabsTrigger value="scripts">Scripts ({scripts.length})</TabsTrigger>
          <TabsTrigger value="custom">Custom Creator</TabsTrigger>
          <TabsTrigger value="topics">Topics ({topics.length})</TabsTrigger>
          <TabsTrigger value="jobs">Worker Jobs ({jobs.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="custom">
          <form
            onSubmit={handleCustomSubmit}
            className="space-y-5 rounded-md border border-[#1E293B] bg-[#101624] p-5"
          >
            <div>
              <h2 className="text-base font-semibold text-[#F8FAFC]">
                Custom Story &amp; AI Title-to-Video Creator
              </h2>
              <p className="mt-1 text-xs text-[#94A3B8]">
                Pick a starter template or enter any title (even without details) and let Gemini generate scenes, voiceover, and motion graphics.
              </p>
            </div>

            {/* Quick One-Click Templates */}
            <div className="space-y-2">
              <div className="text-xs font-medium text-[#94A3B8]">Quick Templates</div>
              <div className="flex flex-wrap gap-2">
                {QUICK_TEMPLATES.map((tpl) => (
                  <button
                    key={tpl.label}
                    type="button"
                    onClick={() => {
                      setCustomTitle(tpl.title);
                      setCustomDetails(tpl.details);
                      setCustomGenre(tpl.genre);
                      setCustomScenes(tpl.scenes);
                      setCustomLang("bn");
                    }}
                    className="min-h-[36px] rounded-md border border-[#334155] bg-[#090D16] px-3 text-xs font-medium text-[#CBD5E1] hover:border-[#06B6D4] hover:text-[#F8FAFC]"
                  >
                    {tpl.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <div className="space-y-1.5">
                <Label htmlFor="custom-title">Video Title / Topic</Label>
                <div className="flex gap-2">
                  <Input
                    id="custom-title"
                    required
                    placeholder="e.g., Raisa and the Fox Story / রাইসা ও চালাক শিয়ালের গল্প"
                    value={customTitle}
                    onChange={(e) => setCustomTitle(e.target.value)}
                    className="h-11 bg-[#090D16] border-[#1E293B]"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busyAction !== null}
                    onClick={handleExpandBrief}
                    className="h-11 shrink-0 border-[#06B6D4]/40 bg-[#06B6D4]/10 text-xs text-[#22D3EE] hover:bg-[#06B6D4]/20"
                  >
                    <Wand2 className="mr-1.5 h-3.5 w-3.5" />
                    {busyAction === "expand" ? "Expanding…" : "AI Expand"}
                  </Button>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <Label htmlFor="custom-genre">Visual Genre</Label>
                  <select
                    id="custom-genre"
                    value={customGenre}
                    onChange={(e) =>
                      setCustomGenre(e.target.value as "story" | "tech" | "news" | "tutorial")
                    }
                    className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
                  >
                    <option value="story">Story / Moral Reel</option>
                    <option value="tech">Tech Explainer</option>
                    <option value="news">News Briefing</option>
                    <option value="tutorial">Tutorial / Guide</option>
                  </select>
                </div>

                <div className="space-y-1.5">
                  <Label htmlFor="custom-lang">Language</Label>
                  <select
                    id="custom-lang"
                    value={customLang}
                    onChange={(e) => setCustomLang(e.target.value === "en" ? "en" : "bn")}
                    className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
                  >
                    <option value="bn">Bangla (bn-BD)</option>
                    <option value="en">English (en-US)</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="custom-details">
                Story Plot / Video Details (Optional — leave blank to auto-generate from Title)
              </Label>
              <Textarea
                id="custom-details"
                rows={4}
                placeholder="Click 'AI Expand' above or write characters, plot points, dialogue, moral, or tech notes..."
                value={customDetails}
                onChange={(e) => setCustomDetails(e.target.value)}
                className="bg-[#090D16] border-[#1E293B]"
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="space-y-1.5">
                <Label htmlFor="custom-scenes">Scenes (4–8)</Label>
                <Input
                  id="custom-scenes"
                  type="number"
                  min={4}
                  max={8}
                  value={customScenes}
                  onChange={(e) => setCustomScenes(Number(e.target.value))}
                  className="h-11 bg-[#090D16] border-[#1E293B] font-mono tabular-nums"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="custom-tts">Voice Engine</Label>
                <select
                  id="custom-tts"
                  value={customTts}
                  onChange={(e) => setCustomTts(e.target.value as "auto" | "gemini" | "piper" | "edge")}
                  className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
                >
                  <option value="auto">Auto (Gemini Human Studio)</option>
                  <option value="gemini">Gemini Live / 3.8 Human</option>
                  <option value="piper">Local M1 Neural (Instant)</option>
                  <option value="edge">Edge-TTS (Free Neural)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="custom-voice-persona">Voice Persona (Male / Female)</Label>
                <select
                  id="custom-voice-persona"
                  value={customVoice}
                  onChange={(e) => setCustomVoice(e.target.value)}
                  className="h-11 w-full rounded-md border border-[#1E293B] bg-[#090D16] px-3 text-sm text-[#F8FAFC]"
                >
                  {voices.map((v) => (
                    <option key={v.voice_id} value={v.voice_id}>
                      {v.display_name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex items-end pb-2">
                <label className="inline-flex min-h-[44px] items-center gap-2 text-sm text-[#CBD5E1] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={customAutoRender}
                    onChange={(e) => setCustomAutoRender(e.target.checked)}
                    className="h-4 w-4 accent-[#06B6D4]"
                  />
                  Auto-Render Full MP4 + QC
                </label>
              </div>
            </div>

            <Button
              type="submit"
              disabled={busyAction !== null}
              className="min-h-[44px] bg-[#06B6D4] font-semibold text-[#041016] hover:bg-[#22D3EE]"
            >
              <Clapperboard className="mr-2 h-4 w-4" />
              {busyAction === "custom" ? "Submitting…" : "Generate Custom Video"}
            </Button>
          </form>
        </TabsContent>

        <TabsContent value="scripts">
          {loading ? (
            <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
              Loading scripts…
            </div>
          ) : scripts.length === 0 ? (
            <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
              No scripts generated yet. Scrape topics, use <strong>Custom Video</strong>, or click <strong>Auto Reel (BN)</strong>.
            </div>
          ) : (
            <div className="divide-y divide-[#1E293B] rounded-md border border-[#1E293B] bg-[#101624]">
              {scripts.map((s) => (
                <div
                  key={s.id}
                  className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className="border-[#334155] font-mono text-[11px] uppercase text-[#06B6D4]">
                        {s.language}
                      </Badge>
                      {s.genre && (
                        <Badge variant="outline" className="border-[#334155] font-mono text-[11px] uppercase text-[#FBBF24]">
                          {s.genre}
                        </Badge>
                      )}
                      <Badge
                        variant="outline"
                        className={`font-mono text-[11px] uppercase ${
                          s.status === "rendered" || s.status === "approved"
                            ? "border-[#10B981]/40 text-[#10B981]"
                            : s.status === "rejected"
                            ? "border-[#EF4444]/40 text-[#EF4444]"
                            : "border-[#F59E0B]/40 text-[#F59E0B]"
                        }`}
                      >
                        {s.status}
                      </Badge>
                      <span className="font-mono text-xs text-[#64748B]">
                        {s.scene_count} scenes
                      </span>
                    </div>
                    <h2 className="truncate text-sm font-semibold text-[#F8FAFC]">
                      {s.title}
                    </h2>
                    <p className="line-clamp-1 text-xs text-[#94A3B8]">{s.hook}</p>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <Link
                      href={`/studio/${s.id}`}
                      className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-[#334155] bg-[#161F33] px-4 text-xs font-semibold text-[#F8FAFC] hover:bg-[#1E293B]"
                    >
                      Open Studio →
                    </Link>
                    <Button
                      type="button"
                      variant="outline"
                      disabled={busyAction !== null}
                      onClick={() => handleDeleteScript(s.id)}
                      aria-label={`Delete script ${s.id} permanently`}
                      className="min-h-[44px] border-[#EF4444]/40 bg-[#EF4444]/10 px-3 text-xs text-[#FCA5A5] hover:bg-[#EF4444]/20"
                    >
                      <Trash2 className="h-4 w-4" />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </TabsContent>

        <TabsContent value="topics">
          {topics.length === 0 ? (
            <div className="rounded-md border border-[#1E293B] bg-[#101624] p-8 text-center text-sm text-[#94A3B8]">
              No topics scraped yet. Click <strong>Scrape &amp; Rank</strong> above.
            </div>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-label="Scraped tech topics"
              className="overflow-x-auto rounded-md border border-[#1E293B] bg-[#101624]"
            >
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-[#1E293B] text-xs font-medium text-[#94A3B8]">
                    <th className="px-4 py-3">Topic</th>
                    <th className="px-3 py-3">Source</th>
                    <th className="px-3 py-3 text-right">Viral</th>
                    <th className="px-3 py-3 text-right">Risk</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1E293B]">
                  {topics.map((t) => (
                    <tr key={t.id} className="hover:bg-[#161F33]/50">
                      <td className="max-w-md px-4 py-3">
                        <div className="font-medium text-[#F8FAFC]">{t.title}</div>
                        <div className="mt-0.5 line-clamp-1 text-xs text-[#94A3B8]">
                          {t.recommended_angle || t.url}
                        </div>
                      </td>
                      <td className="px-3 py-3 font-mono text-xs text-[#94A3B8]">{t.source}</td>
                      <td className="px-3 py-3 text-right font-mono tabular-nums text-[#10B981]">
                        {t.viral_score.toFixed(0)}
                      </td>
                      <td className="px-3 py-3 text-right font-mono tabular-nums text-[#F59E0B]">
                        {t.copyright_risk.toFixed(0)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={busyAction !== null}
                          onClick={() => handleGenerate("bn", t.id)}
                          className="min-h-[36px] border-[#334155] bg-[#161F33] text-xs text-[#F8FAFC]"
                        >
                          Script This
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </TabsContent>

        <TabsContent value="jobs" className="space-y-3">
          <div className="flex justify-end">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={busyAction !== null || jobs.length === 0}
              onClick={handleClearJobs}
              className="min-h-[36px] border-[#334155] bg-[#101624] text-xs text-[#CBD5E1]"
            >
              Clear All Jobs
            </Button>
          </div>
          <div className="divide-y divide-[#1E293B] rounded-md border border-[#1E293B] bg-[#101624]">
            {jobs.length === 0 ? (
              <div className="p-8 text-center text-sm text-[#94A3B8]">No background jobs recorded.</div>
            ) : (
              jobs.map((job) => (
                <div key={job.id} className="p-4 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 font-mono text-xs">
                      <span className="text-[#F8FAFC]">#{job.id}</span>
                      <span className="text-[#06B6D4]">{job.job_type}</span>
                    </div>
                    <Badge
                      variant="outline"
                      className={`font-mono text-[11px] uppercase ${
                        job.status === "completed"
                          ? "border-[#10B981]/40 text-[#10B981]"
                          : job.status === "failed"
                          ? "border-[#EF4444]/40 text-[#EF4444]"
                          : "border-[#F59E0B]/40 text-[#F59E0B]"
                      }`}
                    >
                      {job.status}
                    </Badge>
                  </div>
                  {job.logs && (
                    <pre className="overflow-x-auto rounded bg-[#090D16] p-2.5 font-mono text-[11px] text-[#94A3B8]">
                      {job.logs}
                    </pre>
                  )}
                </div>
              ))
            )}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
