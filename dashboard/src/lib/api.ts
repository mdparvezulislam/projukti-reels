export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export interface TopicItem {
  id: number;
  source: string;
  title: string;
  url: string;
  raw_text: string;
  viral_score: number;
  copyright_risk: number;
  recommended_angle: string;
  status: string;
  created_at: string;
}

export interface SceneItem {
  id: number;
  script_id: number;
  order_no: number;
  narration_text: string;
  on_screen_headline: string;
  on_screen_subtext: string;
  visual_prompt: string;
  template_type: string;
  motion: string;
  emotion?: string;
  use_broll: number;
  duration_sec: number;
  audio_path: string;
  visual_path: string;
}

export interface ScriptItem {
  id: number;
  topic_id: number | null;
  title: string;
  language: "bn" | "en";
  genre?: string;
  hook: string;
  seo_description: string;
  hashtags: string[];
  scene_count: number;
  status: string;
  created_at: string;
  updated_at: string;
  scenes?: SceneItem[];
  renders?: RenderItem[];
}

export interface RenderItem {
  id: number;
  script_id: number;
  script_title?: string;
  language?: string;
  final_mp4: string;
  thumbnail_path: string;
  captions_ass_path: string;
  duration_sec: number;
  resolution: string;
  qc_score: number;
  qc_passed: number;
  llm_fix_notes: string;
  fix_script_path: string;
  phash_signature: string;
  status: string;
  created_at: string;
}

export interface PublicationItem {
  id: number;
  render_id: number;
  script_title?: string;
  final_mp4?: string;
  platform: "youtube" | "facebook";
  mode: "sandbox" | "live";
  post_id: string;
  url: string;
  scheduled_for: string;
  posted_at: string;
  status: string;
  error_message: string;
}

export interface JobItem {
  id: number;
  job_type: string;
  payload_json: string;
  status: string;
  attempts: number;
  logs: string;
  created_at: string;
  updated_at: string;
}

export interface HealthInfo {
  status: string;
  ffmpeg_available: boolean;
  gemini_configured: boolean;
  ollama: {
    running: boolean;
    configured_model: string;
    model_pulled: boolean;
  };
  analytics: {
    subtitles: number;
    word_candidates: number;
  };
  counts: {
    topics: number;
    scripts: number;
    renders: number;
    publications: number;
    queued_jobs: number;
  };
}

export interface AnalyticsResponse {
  corpus: { subtitles: number; word_candidates: number };
  top_hooks: Array<{
    phrase: string;
    ngram_size: number;
    total_freq: number;
    avg_hook_strength: number;
    occurrences: number;
  }>;
}

export type SettingsMap = Record<
  string,
  { value: string; is_secret: boolean; updated_at: string }
>;

export interface VoiceProfileItem {
  id: number;
  voice_id: string;
  display_name: string;
  profile_type: string;
  language_code: string;
  gender: string;
  source_url: string;
  style_prompt: string;
  sample_audio_path: string;
  created_at: string;
  is_active: boolean;
}

export interface VoiceListResponse {
  active_voice: string;
  profiles: VoiceProfileItem[];
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export function outMediaUrl(absPath: string): string {
  if (!absPath) return "";
  const idx = absPath.indexOf("/out/");
  if (idx === -1) return "";
  const rel = absPath.slice(idx + "/out/".length);
  return `${API_BASE}/api/media/${rel}`;
}
