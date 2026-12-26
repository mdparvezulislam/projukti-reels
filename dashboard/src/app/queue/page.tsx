"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  BookOpen,
  Check,
  Clapperboard,
  Copy,
  FileText,
  Link2,
  Play,
  RefreshCw,
  Scissors,
  Sparkles,
  Trash2,
  Upload,
  Wand2,
} from "lucide-react";
import {
  apiFetch,
  getApiUrl,
  getJobsStreamUrl,
  type HealthInfo,
  type JobItem,
  type ProductItem,
  type ScriptItem,
  type SourceIngestItem,
  type TopicItem,
  type VoiceListResponse,
  type VoiceProfileItem,
} from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LiveJobsBar } from "@/components/live-jobs-bar";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";

const EXTERNAL_AI_README_PROMPT = `Write a complete, emotionally gripping 6-scene vertical Reel/Short script (40-50 seconds total) ready to paste into Projukti Reels Studio.

Topic / Idea: [WRITE YOUR STORY OR TOPIC HERE]
Language: Natural spoken Bangladeshi Bangla (or English if requested)
Tone: Authentic human storytelling — natural pauses, dialogue, curiosity hook in Scene 1, clear moral/insight at the end, NO "Order Now" or sales pitch.

Return ONLY this clean format:

Title: <Catchy viral title under 80 chars>
Hook: <Punchy opening line>

Scene 1 | Emotion: excited
Headline: <2-4 words for screen>
Narration: <Natural spoken voiceover with conversational rhythm>
Visual: <Photorealistic 9:16 scene description in English, zero text/logos>

Scene 2 | Emotion: suspense
Headline: <2-4 words>
Narration: <Continue story/explanation smoothly>
Visual: <Photorealistic 9:16 scene description in English>

Scene 3 | Emotion: angry
Headline: <2-4 words>
Narration: <Conflict / dramatic climax dialogue>
Visual: <Photorealistic 9:16 scene description in English>

Scene 4 | Emotion: sad
Headline: <2-4 words>
Narration: <Emotional turning point>
Visual: <Photorealistic 9:16 scene description in English>

Scene 5 | Emotion: warm
Headline: <2-4 words>
Narration: <Resolution / key moral lesson>
Visual: <Photorealistic 9:16 scene description in English>

Scene 6 | Emotion: excited
Headline: <Follow & Subscribe>
Narration: <Engaging closing question asking viewers to comment & follow>
Visual: <Warm cinematic sunset / studio ending shot in English>`;

const SAMPLE_FULL_SCRIPT = `Scene 1 | Emotion: excited
Headline: অবিশ্বাস্য এক বিকেল!
Narration: বিকেলের মিষ্টি রোদে বনের পাশ দিয়ে বাড়ি ফিরছিল ছোট্ট রাইসা, আর হঠাৎই ঘটল অদ্ভুত এক ঘটনা!
Visual: Golden hour sunlight filtering through lush green Bengal village trees, young girl walking peacefully with flower basket

Scene 2 | Emotion: suspense
Headline: চালাক শিয়ালের ফাঁদ
Narration: ঠিক তখনই ঝোপের আড়াল থেকে বেরিয়ে এল ধূর্ত শিয়াল টুকু! মিষ্টি হেসে বলল, ওই বনে নাকি সোনার খনি আছে!
Visual: Clever orange fox peeking out from behind misty forest bushes at dusk, moody cinematic depth

Scene 3 | Emotion: angry
Headline: রাইসার সতর্ক দৃষ্টি
Narration: কিন্তু রাইসা বোকা নয়! সে শিয়ালের লোভী চোখ দেখেই বুঝে ফেলল, শিয়াল আসলে তার ব্যাগের মিষ্টি ফলগুলো চুরি করতে চায়!
Visual: Close up alert eyes in dramatic warm forest light, subtle shadows on dirt path

Scene 4 | Emotion: loud
Headline: বুদ্ধির কঠিন ধাঁধা!
Narration: রাইসা সরাসরি বলল, আগে বলো পৃথিবীর সবচেয়ে দামি সম্পদ কী? শিয়াল আমতা আমতা করে কোনো উত্তরই দিতে পারল না!
Visual: Brave silhouette standing tall under glowing forest canopy sunbeams, dramatic tension

Scene 5 | Emotion: warm
Headline: লজ্জিত শিয়ালের ভুল স্বীকার
Narration: নিজের ভুল বুঝতে পেরে শিয়াল মাথা নিচু করে ক্ষমা চাইল। রাইসা হেসে নিজের ব্যাগ থেকে ফল ভাগ করে দিল!
Visual: Warm sunlit woodland clearing with shared fruits on mossy rock, peaceful harmony

Scene 6 | Emotion: excited
Headline: সততাই আসল জয়!
Narration: মনে রাখবেন, কাউকে ঠকিয়ে নয়—সততা আর বুদ্ধি দিয়েই সবার মন জয় করা যায়! গল্পটি ভালো লাগলে ফলো করে কমেন্টে জানান!
Visual: Peaceful twilight sky over cozy Bengali village cottages, warm lantern glow`;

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
    label: "Long AI Guide (/human)",
    genre: "tutorial",
    scenes: 10,
    title: "ChatGPT ও Gemini-তে সেরা রেজাল্ট পাওয়ার ৫টি রিয়েল কমান্ড!",
    details:
      "দৈনন্দিন কাজে ব্যবহার করার ৫টি প্র্যাকটিক্যাল সিক্রেট কমান্ড: ১. /truth (মিষ্টি কথা বাদ দিয়ে সৎ ও কড়া ফিডব্যাক নেওয়া), ২. /human (বসকে ছুটির মেইল বা ক্লায়েন্ট রিপ্লাই একদম মানুষের মতো লেখা), ৩. /redteam (ব্যবসার প্ল্যান বা আইডিয়ার ঝুঁকি আগেই ধরা), ৪. /eli10 (যেকোনো কঠিন টপিক ১০ বছরের বাচ্চার মতো সহজ করা), ৫. /futureyou (১০ বছর পরের সফল আমি আজকের অভ্যাস নিয়ে কী বলবে)। শেষে Save ও Follow CTA।",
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
  const [customScenes, setCustomScenes] = useState(0);
  const [customTts, setCustomTts] = useState<"auto" | "gemini" | "edge">("auto");
  const [customInputMode, setCustomInputMode] = useState<"brief" | "full_script">("brief");
  const [customAiEngine, setCustomAiEngine] = useState<"auto" | "ollama" | "gemini">("auto");
  const [customVisualStyle, setCustomVisualStyle] = useState<
    "threejs_3d" | "vox_editorial" | "explainer_clone" | "blueprint_workbench" | "deep_dive_long" | "geo_map_story" | "protocol_blueprint" | "tier_compare" | "cinematic_cards"
  >("explainer_clone");
  const [customRealismTier, setCustomRealismTier] = useState<
    "hybrid_cinema_hook" | "stock_free" | "full_omni_ai"
  >("hybrid_cinema_hook");
  const [customVoiceTier, setCustomVoiceTier] = useState<
    | "banglabox_local"
    | "gemini_studio_v2"
    | "fast_edge"
    | "fish_audio_s3"
    | "cartesia_sonic"
    | "hybrid_elevenlabs_hook"
    | "full_elevenlabs_v3"
    | "sarvam_bulbul"
  >("gemini_studio_v2");
  const [customQuality, setCustomQuality] = useState<"high" | "ultra">("high");
  const [showPromptReadme, setShowPromptReadme] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const [voices, setVoices] = useState<VoiceProfileItem[]>([]);
  const [customVoice, setCustomVoice] = useState<string>("");
  const [customAutoRender, setCustomAutoRender] = useState(true);

  // Video Link -> Viral Hook Remixer state
  const [ingests, setIngests] = useState<SourceIngestItem[]>([]);
  const [products, setProducts] = useState<ProductItem[]>([]);
  const [linkUrl, setLinkUrl] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadTitle, setUploadTitle] = useState("");
  const [linkUseWhisper, setLinkUseWhisper] = useState(true);
  const [linkProductId, setLinkProductId] = useState<string>("");
  const [selectedMomentIdx, setSelectedMomentIdx] = useState<Record<number, number>>({});
  const [remixMode, setRemixMode] = useState<
    "pro_video_edit" | "hybrid_hook_clip" | "best_part_remix" | "ai_original"
  >("pro_video_edit");
  const [remixFramework, setRemixFramework] = useState<string>("auto");
  const [remixFraming, setRemixFraming] = useState<
    "auto_fill" | "blur_pad" | "smart_crop" | "split_stack"
  >("auto_fill");
  const [remixAudioMix, setRemixAudioMix] = useState<
    "source_original" | "voiceover_over_ducked_source" | "tts_only"
  >("source_original");
  const [remixLang, setRemixLang] = useState<"bn" | "en">("bn");
  const [remixVariants, setRemixVariants] = useState<number>(1);
  const [remixOmni, setRemixOmni] = useState<boolean>(false);
  const [remixAutoRender, setRemixAutoRender] = useState<boolean>(true);
  const [trimSilence, setTrimSilence] = useState<boolean>(true);
  const [enhanceQuality, setEnhanceQuality] = useState<boolean>(true);
  const [paceSpeed, setPaceSpeed] = useState<number>(1.04);
  const [includeCtaOutro, setIncludeCtaOutro] = useState<boolean>(true);
  const [burnCaptionsMode, setBurnCaptionsMode] = useState<"auto" | "on" | "off">("auto");
  const defaultsHydratedRef = useRef(false);

  const loadAll = useCallback(async () => {
    try {
      const [t, s, j, h, v, ing, prods] = await Promise.all([
        apiFetch<TopicItem[]>("/api/topics"),
        apiFetch<ScriptItem[]>("/api/scripts"),
        apiFetch<JobItem[]>("/api/jobs"),
        apiFetch<HealthInfo>("/api/health"),
        apiFetch<VoiceListResponse>("/api/voices"),
        apiFetch<SourceIngestItem[]>("/api/ingest"),
        apiFetch<ProductItem[]>("/api/products"),
      ]);
      setTopics(t);
      setScripts(s);
      setJobs(j);
      setHealth(h);
      setVoices(v.profiles || []);
      if (!defaultsHydratedRef.current) {
        defaultsHydratedRef.current = true;
        if (h.defaults?.language) {
          setCustomLang(h.defaults.language);
          setRemixLang(h.defaults.language);
        }
        if (h.defaults?.tts_provider) {
          setCustomTts(h.defaults.tts_provider);
        }
        if (h.defaults?.visual_style) {
          setCustomVisualStyle(h.defaults.visual_style);
        }
        if (h.defaults?.video_realism_tier) {
          setCustomRealismTier(h.defaults.video_realism_tier);
        }
        if (h.defaults?.voice_realism_tier) {
          setCustomVoiceTier(h.defaults.voice_realism_tier);
        }
      }
      setCustomVoice((prev) => prev || v.active_voice || h.defaults?.active_voice || "");
      setIngests(ing);
      setProducts(prods);
      setError("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load queue");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    let source: EventSource | null = null;

    const sync = () => {
      Promise.all([
        apiFetch<TopicItem[]>("/api/topics"),
        apiFetch<ScriptItem[]>("/api/scripts"),
        apiFetch<JobItem[]>("/api/jobs"),
        apiFetch<HealthInfo>("/api/health"),
        apiFetch<VoiceListResponse>("/api/voices"),
        apiFetch<SourceIngestItem[]>("/api/ingest"),
        apiFetch<ProductItem[]>("/api/products"),
      ])
        .then(([t, s, j, h, v, ing, prods]) => {
          if (!active) return;
          setTopics(t);
          setScripts(s);
          setJobs(j);
          setHealth(h);
          setVoices(v.profiles || []);
          if (!defaultsHydratedRef.current) {
            defaultsHydratedRef.current = true;
            if (h.defaults?.language) {
              setCustomLang(h.defaults.language);
              setRemixLang(h.defaults.language);
            }
            if (h.defaults?.tts_provider) {
              setCustomTts(h.defaults.tts_provider);
            }
            if (h.defaults?.visual_style) {
              setCustomVisualStyle(h.defaults.visual_style);
            }
            if (h.defaults?.video_realism_tier) {
              setCustomRealismTier(h.defaults.video_realism_tier);
            }
            if (h.defaults?.voice_realism_tier) {
              setCustomVoiceTier(h.defaults.voice_realism_tier);
            }
          }
          setCustomVoice((prev) => prev || v.active_voice || h.defaults?.active_voice || "");
          setIngests(ing);
          setProducts(prods);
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

    try {
      source = new EventSource(getJobsStreamUrl());
      const handleStream = (ev: MessageEvent<string>) => {
        try {
          const list = JSON.parse(ev.data) as JobItem[];
          if (active) setJobs(list);
        } catch {
          // ignore malformed SSE frame
        }
      };
      source.addEventListener("snapshot", handleStream);
      source.addEventListener("jobs", handleStream);
    } catch {
      source = null;
    }

    sync();
    const timer = setInterval(sync, 15000);
    return () => {
      active = false;
      if (source) source.close();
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

  async function handleGenerateLong(language: "bn" | "en" = "bn") {
    setBusyAction("gen-long");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ job_id?: number }>("/api/pipeline/auto-produce", {
        method: "POST",
        body: JSON.stringify({
          language,
          genre: "tutorial",
          category: "ai_tech",
          scene_count: 10,
          visual_style: "deep_dive_long",
          quality: "ultra",
          video_realism_tier: customRealismTier,
          voice_realism_tier: customVoiceTier,
          tts_provider: customTts,
          voice: customVoice || null,
          auto_render: true,
          auto_scrape: true,
        }),
      });
      setNotice(
        res.job_id
          ? `Long Helpful Guide queued (Job #${res.job_id}) • Ultra quality, /commands, voice & auto-publish ready.`
          : "Long Helpful Guide queued!"
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue Long Guide");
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
          visual_style: customVisualStyle,
          video_realism_tier: customRealismTier,
          voice_realism_tier: customVoiceTier,
          tts_provider: customTts,
          voice: customVoice || undefined,
          auto_render: true,
          auto_scrape: topicId ? false : true,
        }),
      });
      setNotice(
        topicId
          ? `Queued ${language.toUpperCase()} 40-80s reel pipeline (Job #${res.job_id ?? "—"}).`
          : `Auto-fetching latest viral tech & gadget news -> queued ${language.toUpperCase()} reel (Job #${res.job_id ?? "—"}).`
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
          scene_count: Number(customScenes) > 0 ? Number(customScenes) : undefined,
          input_mode: customInputMode,
          ai_engine: customAiEngine,
          visual_style: customVisualStyle,
          video_realism_tier: customRealismTier,
          voice_realism_tier: customVoiceTier,
          quality: customQuality,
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

  async function handleIngestSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!linkUrl.trim()) {
      setError("Paste a YouTube or Facebook video/reel link first.");
      return;
    }
    setBusyAction("ingest");
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ ingest_id?: number; job_id?: number; platform?: string }>(
        "/api/ingest/video-link",
        {
          method: "POST",
          body: JSON.stringify({
            url: linkUrl.trim(),
            sync: false,
            use_mlx_whisper: linkUseWhisper,
            product_id: linkProductId ? Number(linkProductId) : null,
          }),
        }
      );
      setNotice(
        `Queued ${res.platform?.toUpperCase() || "video"} extraction & viral hook mining (Ingest #${res.ingest_id}, Job #${res.job_id}).`
      );
      setLinkUrl("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Video link extraction failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleUploadVideoSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!uploadFile) {
      setError("Choose a local MP4/MOV/MKV/WEBM video file first.");
      return;
    }
    setBusyAction("upload-video");
    setNotice("");
    setError("");
    try {
      const fd = new FormData();
      fd.append("file", uploadFile);
      fd.append("title", uploadTitle.trim());
      fd.append("use_mlx_whisper", String(linkUseWhisper));
      if (linkProductId) fd.append("product_id", linkProductId);
      const res = await fetch(getApiUrl("/api/ingest/upload-video"), {
        method: "POST",
        body: fd,
      });
      if (!res.ok) {
        throw new Error((await res.text()) || "Upload failed");
      }
      const data = (await res.json()) as { ingest_id?: number; job_id?: number };
      setNotice(
        `Uploaded video locally (Ingest #${data.ingest_id}, Job #${data.job_id}). Pro analysis queued.`
      );
      setUploadFile(null);
      setUploadTitle("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local video upload failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleGenerateFromIngest(ingestId: number) {
    setBusyAction(`remix-${ingestId}`);
    setNotice("");
    setError("");
    try {
      const res = await apiFetch<{ job_id?: number; status: string }>(
        `/api/ingest/${ingestId}/generate-reels`,
        {
          method: "POST",
          body: JSON.stringify({
            mode: remixMode,
            hook_framework: remixFramework,
            framing_mode: remixFraming,
            audio_mix_mode: remixAudioMix,
            product_id: linkProductId ? Number(linkProductId) : null,
            language: remixLang,
            generate_ab_variants: Number(remixVariants),
            moment_index: selectedMomentIdx[ingestId] ?? 0,
            scene_count: 4,
            tts_provider: customTts,
            voice: customVoice || undefined,
            auto_render: remixAutoRender,
            use_gemini_omni: remixOmni,
            trim_silence: trimSilence,
            enhance_quality: enhanceQuality,
            pace_speed: paceSpeed,
            include_cta_outro: includeCtaOutro,
            burn_captions:
              burnCaptionsMode === "auto" ? null : burnCaptionsMode === "on",
          }),
        }
      );
      setNotice(
        res.job_id
          ? `Queued ${remixVariants} viral hook Reel(s) from Ingest #${ingestId} (Job #${res.job_id}).`
          : `Generated viral hook script(s) from Ingest #${ingestId}.`
      );
      setActiveTab(remixAutoRender ? "jobs" : "scripts");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Viral hook generation failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function handleDeleteIngest(ingestId: number) {
    setBusyAction(`del-ing-${ingestId}`);
    try {
      await apiFetch(`/api/ingest/${ingestId}`, { method: "DELETE" });
      setIngests((prev) => prev.filter((x) => x.id !== ingestId));
      setNotice(`Deleted Ingest #${ingestId}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    } finally {
      setBusyAction(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col gap-3 border-b border-border pb-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-foreground">
            Queue
          </h1>
          <p className="text-xs text-muted-foreground">
            Auto research, custom stories, video remix &amp; script pipeline
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            onClick={() => setActiveTab("link_hook")}
            className="min-h-[40px] border-border bg-card text-xs text-foreground hover:bg-secondary"
          >
            <Link2 className="mr-1.5 h-3.5 w-3.5 text-primary" />
            Video Remix
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => setActiveTab("custom")}
            className="min-h-[40px] border-border bg-card text-xs text-foreground hover:bg-secondary"
          >
            <Clapperboard className="mr-1.5 h-3.5 w-3.5 text-[var(--status-warn-text)]" />
            Custom Video
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={handleScrape}
            disabled={busyAction !== null}
            className="min-h-[40px] border-border bg-card text-xs text-foreground hover:bg-secondary"
          >
            <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${busyAction === "scrape" ? "animate-spin" : ""}`} />
            Scrape
          </Button>
          <Button
            type="button"
            onClick={() => handleGenerate("bn")}
            disabled={busyAction !== null}
            className="min-h-[40px] bg-primary text-xs font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
          >
            <Sparkles className="mr-1.5 h-3.5 w-3.5" />
            Auto Reel (BN)
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => handleGenerateLong("bn")}
            disabled={busyAction !== null}
            className="min-h-[40px] border-[var(--status-danger)]/45 bg-[var(--status-danger-bg)] text-xs font-semibold text-[var(--status-danger-text)] hover:bg-[var(--status-danger-bg)]"
            title="Auto-writes a 10-scene helpful guide with real /commands, Ultra Crimson VFX, animated emojis, human voice & auto-publishes to Facebook & YouTube"
          >
            <Clapperboard className="mr-1.5 h-3.5 w-3.5" />
            Long Guide (BN)
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={() => handleGenerate("en")}
            disabled={busyAction !== null}
            className="min-h-[40px] bg-secondary text-xs text-foreground hover:bg-secondary"
          >
            <Play className="mr-2 h-4 w-4" />
            Auto Reel (EN)
          </Button>
        </div>
      </div>

      {/* Type-first KPI strip */}
      <section aria-label="Pipeline metrics" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card px-4 py-3">
          <div className="text-xs font-medium text-muted-foreground">Topics</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {health?.counts?.topics ?? 0}
          </div>
        </div>
        <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card px-4 py-3">
          <div className="text-xs font-medium text-muted-foreground">Scripts</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {health?.counts?.scripts ?? 0}
          </div>
        </div>
        <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card px-4 py-3">
          <div className="text-xs font-medium text-muted-foreground">Renders</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-primary">
            {health?.counts?.renders ?? 0}
          </div>
        </div>
        <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card px-4 py-3">
          <div className="text-xs font-medium text-muted-foreground">DuckDB Hooks</div>
          <div className="mt-1 font-mono text-2xl font-semibold tabular-nums text-foreground">
            {health?.analytics?.word_candidates ?? 0}
          </div>
        </div>
      </section>

      {notice && (
        <div role="status" className="rounded-md border border-primary/40 bg-[var(--primary-soft)] px-4 py-2.5 text-sm text-primary">
          {notice}
        </div>
      )}
      {error && (
        <div role="alert" className="rounded-md border border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-4 py-2.5 text-sm text-[var(--status-danger-text)]">
          {error}
        </div>
      )}

      <LiveJobsBar
        jobs={jobs}
        onRefresh={loadAll}
        onJobFinished={() => {
          void loadAll();
        }}
      />

      <Tabs value={activeTab} onValueChange={setActiveTab} className="min-w-0 space-y-4">
        <TabsList className="group-data-horizontal/tabs:h-auto w-full flex-wrap justify-start gap-1.5 bg-card border border-border p-1.5 sm:w-fit">
          <TabsTrigger value="scripts">Scripts ({scripts.length})</TabsTrigger>
          <TabsTrigger value="link_hook">Link → Viral Hook ({ingests.length})</TabsTrigger>
          <TabsTrigger value="custom">Custom Creator</TabsTrigger>
          <TabsTrigger value="topics">Topics ({topics.length})</TabsTrigger>
          <TabsTrigger value="jobs">Worker Jobs ({jobs.length})</TabsTrigger>
        </TabsList>

        <TabsContent value="link_hook" className="space-y-5">
          <form
            onSubmit={handleIngestSubmit}
            className="space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5"
          >
            <div>
              <h2 className="text-base font-semibold text-foreground">
                YouTube / Facebook Video → Viral Hook &amp; Best-Part Remixer
              </h2>
              <p className="mt-1 text-xs text-muted-foreground">
                Paste any YouTube or Facebook Video/Reel link. Our local M1 engine + Gemini 4 Hydrogen extracts speech, detects top viral hook moments, and builds 1–3 high-reach 9:16 Facebook Reels.
              </p>
            </div>

            <div className="grid gap-4 md:grid-cols-3">
              <div className="space-y-1.5 md:col-span-2">
                <Label htmlFor="ingest-url">YouTube or Facebook Video URL</Label>
                <Input
                  id="ingest-url"
                  type="url"
                  required
                  placeholder="https://www.youtube.com/watch?v=... or https://www.facebook.com/reel/..."
                  value={linkUrl}
                  onChange={(e) => setLinkUrl(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="ingest-product">Attach E-Commerce Product (Optional)</Label>
                <select
                  id="ingest-product"
                  value={linkProductId}
                  onChange={(e) => setLinkProductId(e.target.value)}
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="">No Product Attached</option>
                  {products.map((p) => (
                    <option key={p.id} value={String(p.id)}>
                      {p.name} {p.offer_price ? `(${p.offer_price} ${p.currency})` : ""}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="inline-flex min-h-[44px] items-center gap-2 text-sm text-foreground/85 cursor-pointer">
                <input
                  type="checkbox"
                  checked={linkUseWhisper}
                  onChange={(e) => setLinkUseWhisper(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                Use M1 GPU Whisper STT (for videos without subtitles)
              </label>

              <Button
                type="submit"
                disabled={busyAction !== null}
                className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
              >
                <Link2 className="mr-2 h-4 w-4" />
                {busyAction === "ingest" ? "Queuing…" : "Extract Video & Viral Hooks"}
              </Button>
            </div>
            </form>

          {/* Local Video File Upload Form */}
          <form
            onSubmit={handleUploadVideoSubmit}
            className="space-y-4 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5"
          >
            <div>
              <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
                <Upload className="h-4 w-4 text-[var(--status-ok-text)]" />
                Or Upload Local Video File Directly (Stored Locally)
              </h2>
              <p className="mt-1 text-xs text-muted-foreground">
                Upload any raw product clip or camera video (.mp4, .mov, .mkv, .webm) to trim silence, reorder the best viral hook first, master the voice, and export 1080×1920.
              </p>
            </div>
            <div className="grid gap-4 md:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="upload-video-file">Video File (Max 500 MB)</Label>
                <Input
                  id="upload-video-file"
                  type="file"
                  accept="video/*"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                  className="h-11 bg-background border-border pt-2 text-xs"
                />
              </div>
              <div className="space-y-1.5">
                <Label htmlFor="upload-video-title">Optional Video / Product Title</Label>
                <Input
                  id="upload-video-title"
                  placeholder={`e.g., Smart Blender Demo — ${health?.defaults?.shop_name || "My Shop"}`}
                  value={uploadTitle}
                  onChange={(e) => setUploadTitle(e.target.value)}
                  className="h-11 bg-background border-border"
                />
              </div>
              <div className="flex items-end">
                <Button
                  type="submit"
                  disabled={busyAction !== null || !uploadFile}
                  className="min-h-[44px] w-full bg-[var(--status-ok)] font-semibold text-white hover:opacity-90"
                >
                  <Upload className="mr-2 h-4 w-4" />
                  {busyAction === "upload-video" ? "Uploading…" : "Upload & Analyze Video"}
                </Button>
              </div>
            </div>
          </form>

          {/* Remix Generation Settings */}
          <div className="grid gap-3 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1.5">
              <Label htmlFor="remix-mode">Editor Mode</Label>
              <select
                id="remix-mode"
                value={remixMode}
                onChange={(e) =>
                  setRemixMode(
                    e.target.value as
                      | "pro_video_edit"
                      | "hybrid_hook_clip"
                      | "best_part_remix"
                      | "ai_original"
                  )
                }
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="pro_video_edit">Pro Video Editor (Same Video &amp; Mastered Voice)</option>
                <option value="hybrid_hook_clip">Hybrid: 3s AI Hook + Best Clip</option>
                <option value="best_part_remix">Best Part Remix + Hook Banner</option>
                <option value="ai_original">100% AI Original From Details</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="remix-fw">Hook Framework</Label>
              <select
                id="remix-fw"
                value={remixFramework}
                onChange={(e) => setRemixFramework(e.target.value)}
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="auto">Auto Pick Highest Reach</option>
                <option value="curiosity_secret">Curiosity / Secret Reveal</option>
                <option value="price_offer_shock">Price / Offer Shock</option>
                <option value="problem_agitate_solve">Problem → Agitate → Solve</option>
                <option value="before_after">Before vs After</option>
                <option value="social_proof_viral">Social Proof / Viral Alert</option>
                <option value="mistake_warning">Mistake / Warning Hook</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="remix-frame">9:16 Framing</Label>
              <select
                id="remix-frame"
                value={remixFraming}
                onChange={(e) =>
                  setRemixFraming(
                    e.target.value as "auto_fill" | "blur_pad" | "smart_crop" | "split_stack"
                  )
                }
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="auto_fill">Auto Full-Screen 9:16 (Recommended)</option>
                <option value="blur_pad">Blur Pad + Top Hook Banner</option>
                <option value="smart_crop">Smart Subject 9:16 Crop</option>
                <option value="split_stack">Split Hook Top + Demo Bottom</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="remix-audio">Audio Mix</Label>
              <select
                id="remix-audio"
                value={remixAudioMix}
                onChange={(e) =>
                  setRemixAudioMix(
                    e.target.value as "source_original" | "voiceover_over_ducked_source" | "tts_only"
                  )
                }
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="source_original">Same Real Voice (Studio Mastered)</option>
                <option value="voiceover_over_ducked_source">Bangla/EN Voice Over Ducked Clip</option>
                <option value="tts_only">Fresh Studio TTS Voice Only (Best for Silent Video)</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="remix-lang">Output Language</Label>
              <select
                id="remix-lang"
                value={remixLang}
                onChange={(e) => setRemixLang(e.target.value === "en" ? "en" : "bn")}
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="bn">Bangla (bn-BD)</option>
                <option value="en">English (en-US)</option>
              </select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="remix-ab">A/B Hook Variants (for multi-page)</Label>
              <select
                id="remix-ab"
                value={String(remixVariants)}
                onChange={(e) => setRemixVariants(Number(e.target.value))}
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="1">1 Viral Reel</option>
                <option value="2">2 Hook Variants (Distinct pHash)</option>
                <option value="3">3 Hook Variants (Multi-Page)</option>
              </select>
            </div>

            <div className="flex items-end pb-1">
              <label className="inline-flex min-h-[44px] items-center gap-2 text-xs text-foreground/85 cursor-pointer">
                <input
                  type="checkbox"
                  checked={remixOmni}
                  onChange={(e) => setRemixOmni(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                Gemini Omni 4s AI Opener
              </label>
            </div>

            <div className="flex items-end pb-1">
              <label className="inline-flex min-h-[44px] items-center gap-2 text-xs text-foreground/85 cursor-pointer">
                <input
                  type="checkbox"
                  checked={remixAutoRender}
                  onChange={(e) => setRemixAutoRender(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                Auto-Render 1080×1920 + QC
              </label>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="pace-speed">Pacing Speed</Label>
              <select
                id="pace-speed"
                value={String(paceSpeed)}
                onChange={(e) => setPaceSpeed(Number(e.target.value))}
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="1">1.00x (Original Pace)</option>
                <option value="1.04">1.04x (Snappy Viral Pace)</option>
                <option value="1.1">1.10x (Fast Cut)</option>
              </select>
            </div>

            <div className="flex items-end pb-1">
              <label className="inline-flex min-h-[44px] items-center gap-2 text-xs text-foreground/85 cursor-pointer">
                <input
                  type="checkbox"
                  checked={trimSilence}
                  onChange={(e) => setTrimSilence(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                Trim Dead Silence (Jump-Cuts)
              </label>
            </div>

            <div className="flex items-end pb-1">
              <label className="inline-flex min-h-[44px] items-center gap-2 text-xs text-foreground/85 cursor-pointer">
                <input
                  type="checkbox"
                  checked={enhanceQuality}
                  onChange={(e) => setEnhanceQuality(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                Denoise + Sharpen Video
              </label>
            </div>

            <div>
              <label htmlFor="remix-captions" className="mb-1 block text-xs text-muted-foreground">
                Captions Overlay
              </label>
              <select
                id="remix-captions"
                value={burnCaptionsMode}
                onChange={(e) =>
                  setBurnCaptionsMode(e.target.value as "auto" | "on" | "off")
                }
                className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
              >
                <option value="auto">Auto (Skip if Video Has Captions)</option>
                <option value="off">Off (Clean Cinema Video)</option>
                <option value="on">On (Borderless Kinetic Text)</option>
              </select>
            </div>

            <div className="flex items-end pb-1">
              <label className="inline-flex min-h-[44px] items-center gap-2 text-xs text-foreground/85 cursor-pointer">
                <input
                  type="checkbox"
                  checked={includeCtaOutro}
                  onChange={(e) => setIncludeCtaOutro(e.target.checked)}
                  className="h-4 w-4 accent-primary"
                />
                Add 3s Store CTA Outro
              </label>
            </div>
          </div>

          {/* Extracted Ingests List */}
          {ingests.length === 0 ? (
            <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-8 text-center text-sm text-muted-foreground">
              No YouTube or Facebook links ingested yet. Paste a link above to extract its best viral hook moments.
            </div>
          ) : (
            <div className="space-y-4">
              {ingests.map((ing) => {
                const chosenIdx = selectedMomentIdx[ing.id] ?? 0;
                return (
                  <div
                    key={ing.id}
                    className="space-y-3 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-4"
                  >
                    <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge variant="outline" className="border-[var(--border-strong)] font-mono text-[11px] uppercase text-primary">
                            {ing.platform}
                          </Badge>
                          <Badge
                            variant="outline"
                            className={`font-mono text-[11px] uppercase ${
                              ing.status === "analyzed"
                                ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]"
                                : ing.status === "failed"
                                ? "border-[var(--status-danger)]/40 text-[var(--status-danger-text)]"
                                : "border-[var(--status-warn)]/40 text-[var(--status-warn-text)]"
                            }`}
                          >
                            {ing.status}
                          </Badge>
                          <span className="font-mono text-xs tabular-nums text-muted-foreground">
                            {ing.duration_sec.toFixed(1)}s
                          </span>
                          {ing.analysis?.has_burned_captions ? (
                            <Badge variant="outline" className="border-[var(--status-warn)]/40 font-mono text-[10px] uppercase text-[var(--status-warn-text)]">
                              Captions Detected · Auto Skip
                            </Badge>
                          ) : null}
                        </div>
                        <h3 className="text-sm font-semibold text-foreground">
                          {ing.title || ing.source_url}
                        </h3>
                        {ing.analysis?.summary && (
                          <p className="line-clamp-2 text-xs text-muted-foreground">
                            {ing.analysis.summary}
                          </p>
                        )}
                        {ing.error_message && (
                          <p className="text-xs text-[var(--status-danger-text)]">{ing.error_message}</p>
                        )}
                      </div>

                      <div className="flex shrink-0 flex-wrap gap-2">
                        <Button
                          type="button"
                          disabled={busyAction !== null || ing.status !== "analyzed"}
                          onClick={() => handleGenerateFromIngest(ing.id)}
                          className="min-h-[44px] bg-primary text-xs font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
                        >
                          <Scissors className="mr-1.5 h-3.5 w-3.5" />
                          {busyAction === `remix-${ing.id}` ? "Generating…" : "Create Viral Hook Reel"}
                        </Button>
                        <Button
                          type="button"
                          variant="outline"
                          disabled={busyAction !== null}
                          onClick={() => handleDeleteIngest(ing.id)}
                          aria-label={`Delete ingest ${ing.id}`}
                          className="min-h-[44px] border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-3 text-xs text-[var(--status-danger-text)]"
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </div>

                    {ing.viral_moments?.length > 0 && (
                      <div className="grid gap-2 md:grid-cols-3">
                        {ing.viral_moments.map((m, idx) => {
                          const selected = chosenIdx === idx;
                          return (
                            <button
                              key={`${ing.id}-m-${idx}`}
                              type="button"
                              onClick={() =>
                                setSelectedMomentIdx((prev) => ({ ...prev, [ing.id]: idx }))
                              }
                              className={`rounded-md border p-3 text-left transition-colors ${
                                selected
                                  ? "border-primary bg-secondary"
                                  : "border-border bg-background hover:border-[var(--border-strong)]"
                              }`}
                            >
                              <div className="flex items-center justify-between font-mono text-[11px]">
                                <span className="text-primary">
                                  {m.start_sec.toFixed(1)}s – {m.end_sec.toFixed(1)}s
                                </span>
                                <span className="tabular-nums text-[var(--status-ok-text)]">
                                  Score {m.viral_score.toFixed(0)}
                                </span>
                              </div>
                              <div className="mt-1 text-xs font-semibold text-foreground">
                                {m.hook_type}
                              </div>
                              <div className="mt-1 line-clamp-2 text-[11px] text-muted-foreground">
                                {remixLang === "bn" ? m.suggested_hook_bn || m.why_it_hooks : m.suggested_hook_en || m.why_it_hooks}
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </TabsContent>

        <TabsContent value="custom">
          <form
            onSubmit={handleCustomSubmit}
            className="space-y-5 rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-5"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-base font-semibold text-foreground">
                  Custom Story &amp; Full Script Studio
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  Enter a short idea or paste a complete multi-scene script — Local Ollama ({health?.ollama?.configured_model || "local"}) &amp; Gemini turn every line into dynamic scenes with expressive human voiceover.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setShowPromptReadme((prev) => !prev)}
                  className="min-h-[36px] border-[var(--border-strong)] bg-background text-xs text-primary hover:bg-secondary"
                >
                  <BookOpen className="mr-1.5 h-3.5 w-3.5" />
                  {showPromptReadme ? "Hide AI Prompt README" : "External AI Prompt README"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(EXTERNAL_AI_README_PROMPT);
                      setCopiedPrompt(true);
                      setNotice("Copied External AI Master Prompt! Paste into ChatGPT/Claude/Gemini, then paste the result here.");
                      setTimeout(() => setCopiedPrompt(false), 2500);
                    } catch {
                      setError("Clipboard permission denied.");
                    }
                  }}
                  className="min-h-[36px] border-primary/40 bg-[var(--primary-soft)] text-xs text-primary hover:bg-[var(--primary-soft)]"
                >
                  {copiedPrompt ? (
                    <Check className="mr-1.5 h-3.5 w-3.5 text-[var(--status-ok-text)]" />
                  ) : (
                    <Copy className="mr-1.5 h-3.5 w-3.5" />
                  )}
                  {copiedPrompt ? "Copied Prompt!" : "Copy AI Prompt"}
                </Button>
              </div>
            </div>

            {showPromptReadme && (
              <div className="space-y-2.5 rounded-md border border-primary/30 bg-background p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-medium text-primary">
                    README — Copy this prompt to ChatGPT / Claude / Gemini to generate a full story or tech script, then paste the output into Full Script Mode below:
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      setCustomInputMode("full_script");
                      setCustomGenre("story");
                      setCustomTitle("রাইসা ও চালাক শিয়ালের গল্প");
                      setCustomDetails(SAMPLE_FULL_SCRIPT);
                      setCustomScenes(6);
                      setNotice("Loaded sample 6-scene full story script — ready to customize or generate!");
                    }}
                    className="h-7 border-[var(--border-strong)] bg-card px-2.5 text-[11px] text-foreground/85"
                  >
                    <FileText className="mr-1 h-3 w-3" /> Load Sample Full Script
                  </Button>
                </div>
                <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap rounded-xl shadow-xs border border-border bg-card p-3 font-mono text-[11px] leading-relaxed text-foreground/85">
                  {EXTERNAL_AI_README_PROMPT}
                </pre>
              </div>
            )}

            {/* Input Mode & Quick One-Click Templates */}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="inline-flex rounded-md border border-border bg-background p-1">
                <button
                  type="button"
                  onClick={() => setCustomInputMode("brief")}
                  className={`rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                    customInputMode === "brief"
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Short Idea / Brief
                </button>
                <button
                  type="button"
                  onClick={() => setCustomInputMode("full_script")}
                  className={`rounded px-3 py-1.5 text-xs font-medium transition-colors ${
                    customInputMode === "full_script"
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Paste Full Script (AI / Manual)
                </button>
              </div>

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
                      if (tpl.label.includes("Long AI Guide")) {
                        setCustomVisualStyle("deep_dive_long");
                      }
                    }}
                    className="min-h-[34px] rounded-md border border-[var(--border-strong)] bg-background px-2.5 text-xs font-medium text-foreground/85 hover:border-primary hover:text-foreground"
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
                    className="h-11 bg-background border-border"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    disabled={busyAction !== null}
                    onClick={handleExpandBrief}
                    className="h-11 shrink-0 border-primary/40 bg-[var(--primary-soft)] text-xs text-primary hover:bg-[var(--primary-soft)]"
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
                    className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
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
                    className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                  >
                    <option value="bn">Bangla (bn-BD)</option>
                    <option value="en">English (en-US)</option>
                  </select>
                </div>
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <Label htmlFor="custom-details">
                  {customInputMode === "full_script"
                    ? "Full Scene-by-Scene Script / Complete Story (AI preserves every scene, emotion & dialogue)"
                    : "Story Plot / Video Details (Optional — leave blank to auto-generate from Title)"}
                </Label>
                {customDetails.trim() && (
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {customDetails.trim().split(/\s+/).length} words
                  </span>
                )}
              </div>
              <Textarea
                id="custom-details"
                rows={customInputMode === "full_script" ? 9 : 4}
                placeholder={
                  customInputMode === "full_script"
                    ? "Paste the complete multi-scene script from ChatGPT / Claude / Gemini (up to 12,000 chars)..."
                    : "Click 'AI Expand' above or write characters, plot points, dialogue, moral, or tech notes..."
                }
                value={customDetails}
                onChange={(e) => setCustomDetails(e.target.value)}
                className="bg-background border-border"
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="custom-ai-engine">Script AI Brain</Label>
                <select
                  id="custom-ai-engine"
                  value={customAiEngine}
                  onChange={(e) =>
                    setCustomAiEngine(e.target.value as "auto" | "ollama" | "gemini")
                  }
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="auto">Auto Best (Gemini + Local Ollama)</option>
                  <option value="ollama">Local AI Full Power (Ollama {health?.ollama?.configured_model || "local"})</option>
                  <option value="gemini">Cloud Gemini ({health?.models?.script || "gemini"})</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="custom-scenes">Scene Count (Dynamic 4–10 / 40–80s)</Label>
                <select
                  id="custom-scenes"
                  value={customScenes}
                  onChange={(e) => setCustomScenes(Number(e.target.value))}
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value={0}>Auto (AI Dynamic 6–8 Scenes • 40–80s)</option>
                  <option value={4}>4 Scenes (Fast)</option>
                  <option value={5}>5 Scenes (Punchy)</option>
                  <option value={6}>6 Scenes (Balanced)</option>
                  <option value={7}>7 Scenes (Full News 45–60s)</option>
                  <option value={8}>8 Scenes (Deep Dive 55–72s)</option>
                  <option value={9}>9 Scenes (Extended 65–78s)</option>
                  <option value={10}>10 Scenes (Max Detail 70–80s)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="custom-quality">Render Quality</Label>
                <select
                  id="custom-quality"
                  value={customQuality}
                  onChange={(e) =>
                    setCustomQuality(e.target.value === "ultra" ? "ultra" : "high")
                  }
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="high">High 1080p (12M VideoToolbox)</option>
                  <option value="ultra">Ultra 1080p (15M Master)</option>
                </select>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <div className="space-y-1.5">
                <Label htmlFor="custom-tts">Voice Engine</Label>
                <select
                  id="custom-tts"
                  value={customTts}
                  onChange={(e) =>
                    setCustomTts(e.target.value as "auto" | "gemini" | "edge")
                  }
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="auto">Auto (Gemini Studio Native)</option>
                  <option value="gemini">Gemini Studio Direct</option>
                  <option value="edge">Edge Neural Backup</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="custom-voice-persona">Voice Persona (Male / Female)</Label>
                <select
                  id="custom-voice-persona"
                  value={customVoice}
                  onChange={(e) => setCustomVoice(e.target.value)}
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  {voices.map((v) => (
                    <option key={v.voice_id} value={v.voice_id}>
                      {v.display_name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="custom-visual-style">Reel Design Style</Label>
                <select
                  id="custom-visual-style"
                  value={customVisualStyle}
                  onChange={(e) => {
                    const v = e.target.value;
                    setCustomVisualStyle(
                      v === "cinematic_cards"
                        ? "cinematic_cards"
                        : v === "blueprint_workbench"
                          ? "blueprint_workbench"
                          : v === "deep_dive_long"
                            ? "deep_dive_long"
                            : v === "geo_map_story"
                              ? "geo_map_story"
                              : v === "protocol_blueprint"
                                ? "protocol_blueprint"
                                : v === "tier_compare"
                                  ? "tier_compare"
                                  : v === "vox_editorial"
                                    ? "vox_editorial"
                                    : v === "threejs_3d"
                                      ? "threejs_3d"
                                      : "explainer_clone"
                    );
                  }}
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="threejs_3d">Three.js 3D Worlds (Apple M1 Metal — New!)</option>
                  <option value="vox_editorial">Vox Warm Paper + Cinema Hook (Recommended)</option>
                  <option value="explainer_clone">Explainer Clone (Top Karaoke + Progress HUD)</option>
                  <option value="tier_compare">Good • Better • Best (Verified Health & Facts)</option>
                  <option value="protocol_blueprint">Ghost Mode Protocol (Dark Cyber HUD)</option>
                  <option value="geo_map_story">Map Animation & What-If (Globe / Flag Map)</option>
                  <option value="deep_dive_long">Deep-Dive Long Guide (90–150s Crimson VFX)</option>
                  <option value="blueprint_workbench">Blueprint Workbench (Zero Studio Tech VFX)</option>
                  <option value="cinematic_cards">Cinematic Cards (Classic B-Roll)</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="custom-realism-tier">Cinema Realism Engine</Label>
                <select
                  id="custom-realism-tier"
                  value={customRealismTier}
                  onChange={(e) => {
                    const v = e.target.value;
                    setCustomRealismTier(
                      v === "stock_free"
                        ? "stock_free"
                        : v === "full_omni_ai"
                          ? "full_omni_ai"
                          : "hybrid_cinema_hook"
                    );
                  }}
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="hybrid_cinema_hook">Hybrid Cinema Hook (Omni 1.2 + HD Stock)</option>
                  <option value="stock_free">Free HD Stock Only (Zero Cost)</option>
                  <option value="full_omni_ai">Full Omni AI Cinema</option>
                </select>
              </div>

              <div className="space-y-1.5">
                <Label htmlFor="custom-voice-tier">Voice Realism Engine</Label>
                <select
                  id="custom-voice-tier"
                  value={customVoiceTier}
                  onChange={(e) => {
                    const v = e.target.value;
                    setCustomVoiceTier(
                      v === "banglabox_local"
                        ? "banglabox_local"
                        : v === "fast_edge"
                          ? "fast_edge"
                          : v === "fish_audio_s3"
                            ? "fish_audio_s3"
                            : v === "cartesia_sonic"
                              ? "cartesia_sonic"
                              : v === "hybrid_elevenlabs_hook"
                                ? "hybrid_elevenlabs_hook"
                                : v === "full_elevenlabs_v3"
                                  ? "full_elevenlabs_v3"
                                  : v === "sarvam_bulbul"
                                    ? "sarvam_bulbul"
                                    : "gemini_studio_v2"
                    );
                  }}
                  className="h-11 w-full rounded-md border border-border bg-background px-3 text-sm text-foreground"
                >
                  <option value="banglabox_local">BanglaBox Local Clone (Best Human Desi $0)</option>
                  <option value="gemini_studio_v2">Gemini Studio v2 (Human Batch / BanglaBox Fallback)</option>
                  <option value="fast_edge">Fast Draft Only (Edge-TTS ~5s, Synthetic Voice)</option>
                  <option value="fish_audio_s3">Fish Audio S3-Pro (Desi Clone)</option>
                  <option value="cartesia_sonic">Cartesia Sonic (40ms Natural)</option>
                  <option value="hybrid_elevenlabs_hook">Hybrid ElevenLabs Hook + Gemini</option>
                  <option value="full_elevenlabs_v3">Full ElevenLabs v3 Ultra</option>
                  <option value="sarvam_bulbul">Sarvam Bulbul v3 (Benglish)</option>
                </select>
              </div>

              <div className="flex items-end pb-2 sm:col-span-2 lg:col-span-1">
                <label className="inline-flex min-h-[44px] items-center gap-2 text-sm text-foreground/85 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={customAutoRender}
                    onChange={(e) => setCustomAutoRender(e.target.checked)}
                    className="h-4 w-4 accent-primary"
                  />
                  Auto-Render Full MP4 + QC
                </label>
              </div>
            </div>

            <Button
              type="submit"
              disabled={busyAction !== null}
              className="min-h-[44px] bg-primary font-semibold text-primary-foreground hover:bg-[var(--primary-hover)]"
            >
              <Clapperboard className="mr-2 h-4 w-4" />
              {busyAction === "custom" ? "Submitting…" : "Generate Custom Video"}
            </Button>
          </form>
        </TabsContent>

        <TabsContent value="scripts">
          {loading ? (
            <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-8 text-center text-sm text-muted-foreground">
              Loading scripts…
            </div>
          ) : scripts.length === 0 ? (
            <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-8 text-center text-sm text-muted-foreground">
              No scripts generated yet. Scrape topics, use <strong>Custom Video</strong>, or click <strong>Auto Reel (BN)</strong>.
            </div>
          ) : (
            <div className="divide-y divide-border rounded-xl shadow-xs-xl shadow-xs border border-border bg-card">
              {scripts.map((s) => (
                <div
                  key={s.id}
                  className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline" className="border-[var(--border-strong)] font-mono text-[11px] uppercase text-primary">
                        {s.language}
                      </Badge>
                      {s.genre && (
                        <Badge variant="outline" className="border-[var(--border-strong)] font-mono text-[11px] uppercase text-[var(--status-warn-text)]">
                          {s.genre}
                        </Badge>
                      )}
                      <Badge
                        variant="outline"
                        className={`font-mono text-[11px] uppercase ${
                          s.status === "rendered" || s.status === "approved"
                            ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]"
                            : s.status === "rejected"
                            ? "border-[var(--status-danger)]/40 text-[var(--status-danger-text)]"
                            : "border-[var(--status-warn)]/40 text-[var(--status-warn-text)]"
                        }`}
                      >
                        {s.status}
                      </Badge>
                      <span className="font-mono text-xs text-muted-foreground">
                        {s.scene_count} scenes
                      </span>
                    </div>
                    <h2 className="truncate text-sm font-semibold text-foreground">
                      {s.title}
                    </h2>
                    <p className="line-clamp-1 text-xs text-muted-foreground">{s.hook}</p>
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    <Link
                      href={`/studio/${s.id}`}
                      className="inline-flex min-h-[44px] items-center justify-center rounded-md border border-[var(--border-strong)] bg-secondary px-4 text-xs font-semibold text-foreground hover:bg-secondary"
                    >
                      Open Studio →
                    </Link>
                    <Button
                      type="button"
                      variant="outline"
                      disabled={busyAction !== null}
                      onClick={() => handleDeleteScript(s.id)}
                      aria-label={`Delete script ${s.id} permanently`}
                      className="min-h-[44px] border-[var(--status-danger)]/40 bg-[var(--status-danger-bg)] px-3 text-xs text-[var(--status-danger-text)] hover:bg-[var(--status-danger-bg)]"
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
            <div className="rounded-xl shadow-xs-xl shadow-xs border border-border bg-card p-8 text-center text-sm text-muted-foreground">
              No topics scraped yet. Click <strong>Scrape &amp; Rank</strong> above.
            </div>
          ) : (
            <div
              tabIndex={0}
              role="region"
              aria-label="Scraped tech topics"
              className="overflow-x-auto rounded-xl shadow-xs-xl shadow-xs border border-border bg-card"
            >
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-border text-xs font-medium text-muted-foreground">
                    <th className="px-4 py-3">Topic</th>
                    <th className="px-3 py-3">Source</th>
                    <th className="px-3 py-3 text-right">Viral</th>
                    <th className="px-3 py-3 text-right">Risk</th>
                    <th className="px-4 py-3 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {topics.map((t) => (
                    <tr key={t.id} className="hover:bg-secondary/50">
                      <td className="max-w-md px-4 py-3">
                        <div className="font-medium text-foreground">{t.title}</div>
                        <div className="mt-0.5 line-clamp-1 text-xs text-muted-foreground">
                          {t.recommended_angle || t.url}
                        </div>
                      </td>
                      <td className="px-3 py-3 font-mono text-xs text-muted-foreground">{t.source}</td>
                      <td className="px-3 py-3 text-right font-mono tabular-nums text-[var(--status-ok-text)]">
                        {t.viral_score.toFixed(0)}
                      </td>
                      <td className="px-3 py-3 text-right font-mono tabular-nums text-[var(--status-warn-text)]">
                        {t.copyright_risk.toFixed(0)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={busyAction !== null}
                          onClick={() => handleGenerate("bn", t.id)}
                          className="min-h-[36px] border-[var(--border-strong)] bg-secondary text-xs text-foreground"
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
              className="min-h-[36px] border-[var(--border-strong)] bg-card text-xs text-foreground/85"
            >
              Clear All Jobs
            </Button>
          </div>
          <div className="divide-y divide-border rounded-xl shadow-xs-xl shadow-xs border border-border bg-card">
            {jobs.length === 0 ? (
              <div className="p-8 text-center text-sm text-muted-foreground">No background jobs recorded.</div>
            ) : (
              jobs.map((job) => {
                const pct = Math.max(
                  0,
                  Math.min(100, Number(job.progress_pct ?? (job.status === "completed" ? 100 : 0)))
                );
                return (
                  <div key={job.id} className="p-4 space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
                        <span className="text-foreground">#{job.id}</span>
                        <span className="text-primary">{job.job_type}</span>
                        {job.stage_label && (
                          <span className="text-muted-foreground">• {job.stage_label}</span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        {(job.status === "running" || job.status === "queued") && (
                          <span className="font-mono text-xs tabular-nums text-primary">{pct}%</span>
                        )}
                        <Badge
                          variant="outline"
                          className={`font-mono text-[11px] uppercase ${
                            job.status === "completed"
                              ? "border-[var(--status-ok)]/40 text-[var(--status-ok-text)]"
                              : job.status === "failed"
                              ? "border-[var(--status-danger)]/40 text-[var(--status-danger-text)]"
                              : "border-[var(--status-warn)]/40 text-[var(--status-warn-text)]"
                          }`}
                        >
                          {job.status}
                        </Badge>
                        {job.status === "failed" && (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={async () => {
                              await apiFetch(`/api/jobs/${job.id}/retry`, { method: "POST" });
                              await loadAll();
                            }}
                            className="h-7 border-primary/40 bg-background px-2 text-[11px] text-primary"
                          >
                            Retry
                          </Button>
                        )}
                      </div>
                    </div>
                    {(job.status === "running" || job.status === "queued") && (
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-background">
                        <div
                          className="h-full rounded-full bg-primary transition-all duration-300"
                          style={{ width: `${Math.max(4, pct)}%` }}
                        />
                      </div>
                    )}
                    {job.logs && (
                      <pre className="overflow-x-auto rounded bg-background p-2.5 font-mono text-[11px] text-muted-foreground">
                        {job.logs}
                      </pre>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </TabsContent>
      </Tabs>
    </div>
  );
}
