export const USE_API_PROXY = process.env.NEXT_PUBLIC_API_PROXY !== "0";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export function getApiBase(): string {
  if (USE_API_PROXY && typeof window !== "undefined") {
    const port = window.location.port ? `:${window.location.port}` : "";
    return `${window.location.protocol}//${window.location.hostname}${port}`;
  }
  return API_BASE;
}

export function getApiUrl(path: string): string {
  const base = getApiBase();
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return USE_API_PROXY ? `${base}/backend${normalized}` : `${base}${normalized}`;
}

export function getJobsStreamUrl(): string {
  const base = getApiBase();
  return USE_API_PROXY
    ? `${base}/backend/api/jobs/stream`
    : `${API_BASE}/api/jobs/stream`;
}

export interface TopicItem {
  id: number;
  source: string;
  title: string;
  url: string;
  raw_text: string;
  category?: string;
  viral_score: number;
  copyright_risk: number;
  priority_score?: number;
  recommended_angle: string;
  status: string;
  created_at: string;
}

export interface TrendCategoryItem {
  key: string;
  label: string;
  label_bn: string;
  description: string;
  recommended_style: string;
  total_count: number;
  ready_count: number;
}

export interface TrendsSummaryResponse {
  categories: TrendCategoryItem[];
  active_category: string;
  filter_category: string;
  last_sync_at: string;
  auto_refresh_hours: string;
  google_hot_keywords: Array<{
    phrase: string;
    ngram_size: number;
    total_freq: number;
    avg_hook_strength: number;
    occurrences: number;
  }>;
  topics: TopicItem[];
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
  source_clip_path?: string;
  framing_mode?: string;
  audio_mix_mode?: string;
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
  product_id?: number | null;
  source_ingest_id?: number | null;
  hook_framework?: string;
  source_mode?: string;
  burn_captions?: number | null;
  created_at: string;
  updated_at: string;
  scenes?: SceneItem[];
  renders?: RenderItem[];
}

export interface RenderPublicationSummary {
  render_id: number;
  platform: string;
  mode: string;
  status: string;
  url: string;
  plays_count?: number;
  likes_count?: number;
  comments_count?: number;
  shares_count?: number;
}

export interface RenderItem {
  id: number;
  script_id: number;
  script_title?: string;
  language?: string;
  visual_style?: string;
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
  has_local_video?: boolean;
  has_thumbnail?: boolean;
  publications?: RenderPublicationSummary[];
  agent_summary?: {
    stages_reported: number;
    stages_passed: number;
    overall_score: number;
    all_passed: boolean;
    total_repairs: number;
  } | null;
}

export interface AgentStageSummary {
  stage: string;
  agent_name: string;
  score: number;
  passed: boolean;
  checks: number;
  repairs: number;
  issues: string[];
  model_used: string;
  updated_at: string;
}

export interface AgentReportsResponse {
  script_id: number | null;
  render_id: number | null;
  mode: string;
  total_stages: number;
  stages_reported: number;
  stages_passed: number;
  overall_score: number;
  all_passed: boolean;
  total_repairs: number;
  stages: AgentStageSummary[];
}

export interface PublicationItem {
  id: number;
  render_id: number;
  destination_id?: number | null;
  destination_name?: string | null;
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
  first_comment_status?: string;
  plays_count?: number;
  reach_count?: number;
  likes_count?: number;
  comments_count?: number;
  shares_count?: number;
}

export interface JobItem {
  id: number;
  job_type: string;
  payload_json: string;
  status: string;
  attempts: number;
  progress_pct?: number;
  stage_label?: string;
  started_at?: string;
  finished_at?: string;
  logs: string;
  created_at: string;
  updated_at: string;
}

export interface HealthInfo {
  status: string;
  studio_name?: string;
  ffmpeg_available: boolean;
  gemini_configured: boolean;
  ollama: {
    running: boolean;
    configured_model: string;
    model_pulled: boolean;
  };
  models?: {
    script: string;
    fast: string;
    vision: string;
    ollama: string;
  };
  defaults?: {
    studio_name: string;
    shop_name: string;
    shop_url: string;
    default_cta_keyword: string;
    default_hashtags: string;
    language: "bn" | "en";
    tts_provider: "auto" | "gemini" | "edge";
    active_voice: string;
    visual_style?: "threejs_3d" | "vox_editorial" | "explainer_clone" | "blueprint_workbench" | "deep_dive_long" | "geo_map_story" | "protocol_blueprint" | "tier_compare" | "cinematic_cards";
    quality?: "standard" | "high" | "ultra";
    video_realism_tier?: "stock_free" | "hybrid_cinema_hook" | "full_omni_ai";
    voice_realism_tier?:
      | "banglabox_local"
      | "gemini_studio_v2"
      | "fast_edge"
      | "fish_audio_s3"
      | "cartesia_sonic"
      | "hybrid_elevenlabs_hook"
      | "full_elevenlabs_v3"
      | "sarvam_bulbul";
    voice_continuity_mode?: "batch_unified" | "per_scene";
    banglabox_ready?: boolean;
    fish_configured?: boolean;
    cartesia_configured?: boolean;
    elevenlabs_configured?: boolean;
    sarvam_configured?: boolean;
    omni_video_resolution?: "360p" | "720p" | "1080p";
    enable_gemini_omni?: boolean;
    pexels_configured?: boolean;
    pixabay_configured?: boolean;
    content_category?: string;
    publish_mode: "sandbox" | "live";
  };
  analytics: {
    subtitles: number;
    word_candidates: number;
    reach_metrics?: number;
  };
  counts: {
    topics: number;
    scripts: number;
    renders: number;
    publications: number;
    ingests?: number;
    products?: number;
    destinations?: number;
    pending_group_shares?: number;
    queued_jobs: number;
  };
}

export interface AnalyticsResponse {
  corpus: { subtitles: number; word_candidates: number; reach_metrics?: number };
  top_hooks: Array<{
    phrase: string;
    ngram_size: number;
    total_freq: number;
    avg_hook_strength: number;
    occurrences: number;
  }>;
  reach?: {
    by_hook: Array<{
      hook_framework: string;
      posts: number;
      total_plays: number;
      avg_reach: number;
      total_comments: number;
      total_shares: number;
    }>;
    by_hour: Array<{
      hour: number;
      posts: number;
      avg_reach: number;
      total_plays: number;
    }>;
    by_variant?: Array<{
      ingest_group: number;
      hook_variant: string;
      posts: number;
      total_plays: number;
      avg_reach: number;
      total_likes: number;
      total_comments: number;
      total_shares: number;
    }>;
  };
}

export interface ProductItem {
  id: number;
  name: string;
  category: string;
  regular_price: string;
  offer_price: string;
  currency: string;
  benefits: string[];
  cta_keyword: string;
  order_url: string;
  brand_name: string;
  image_path: string;
  created_at: string;
}

export interface ViralMoment {
  start_sec: number;
  end_sec: number;
  viral_score: number;
  hook_type: string;
  focus_x_pct: number;
  why_it_hooks: string;
  suggested_hook_bn: string;
  suggested_hook_en: string;
}

export interface SourceIngestItem {
  id: number;
  source_url: string;
  platform: "youtube" | "facebook";
  video_id: string;
  title: string;
  author: string;
  duration_sec: number;
  transcript_text: string;
  viral_moments: ViralMoment[];
  analysis: {
    summary?: string;
    product_or_topic?: string;
    key_details?: string[];
    emotional_tone?: string;
    recommended_framework?: string;
    has_burned_captions?: boolean;
  };
  status: string;
  error_message: string;
  created_at: string;
}

export interface DestinationItem {
  id: number;
  dest_type: "facebook_page" | "facebook_group" | "youtube_channel";
  name: string;
  external_id: string;
  url: string;
  access_token: string;
  has_token?: boolean;
  niche: string;
  language: "bn" | "en";
  daily_limit: number;
  today_count?: number;
  default_hashtags: string;
  default_cta: string;
  enabled: boolean;
  created_at: string;
}

export interface AutopilotRuleItem {
  id: number;
  name: string;
  destination_ids: number[];
  slots_csv: string;
  jitter_minutes: number;
  cooldown_days: number;
  language: "bn" | "en" | "any";
  auto_first_comment: boolean;
  enabled: boolean;
  last_run_at: string;
  created_at: string;
}

export interface GroupShareTaskItem {
  id: number;
  render_id: number;
  destination_id: number;
  group_name: string;
  group_url: string;
  page_post_url: string;
  spun_caption: string;
  hashtags: string;
  final_mp4: string;
  script_title: string;
  status: "pending" | "shared" | "skipped";
  shared_at: string;
  created_at: string;
}

export interface StorageStatsResponse {
  total_bytes: number;
  total_mb: number;
  total_files: number;
  breakdown: Record<string, { bytes: number; mb: number; files: number }>;
}

export interface GeneratedCopyResponse {
  title_options: string[];
  page_caption: string;
  group_caption: string;
  first_comment_cta: string;
  hashtags: string[];
}

export interface SettingEntry {
  value: string;
  is_secret: boolean;
  updated_at: string;
  source?: "db" | "env" | "default";
  key?: string;
  label?: string;
  group?: "ai" | "voice" | "publish" | "models" | "sources";
  placeholder?: string;
  options?: string[];
  multiline?: boolean;
}

export type SettingsMap = Record<string, SettingEntry>;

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
  const res = await fetch(getApiUrl(path), {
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
  return getApiUrl(`/api/media/${rel}`);
}
