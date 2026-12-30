/* Made-up data for the /states page. Development only: never in a production build. */
import type { CarEpisode, Feed, Job, Pacing, Preset, Rendered, Session, Settings, SilenceMap, Storage, TimeMap, Video } from "@lucid/shared-types";
import showcase from "../../../../backend/lucid_api/showcase_data.json";
import { PRESETS } from "../lib/pace";

const [tiruppavai, vedanta, llm] = showcase.videos as unknown as (Video & { label: string; speaker: string; video_id: string; pace: unknown })[];
export const PACING: Pacing = {
  pause_threshold_sec: 0.3, kept_breath_sec: 0.15, speech_speed: 1.25, silence_speed: 2.5, keep_music: true,
  chapter_start_sec: null, chapter_end_sec: null,
};
export const LONG_WORD = "பிரம்மஸூத்திரபாஷ்யவியாக்கியானமஹாஸபை".repeat(3);

/** One pause every few seconds, and `long` of them longer than 1.5 s. */
function silence(durationSec: number, long: number): SilenceMap {
  const pauses: [number, number][] = [];
  const every = long ? Math.floor(durationSec / 4.2 / long) : 0;
  for (let i = 0; i * 4.2 + 3 < durationSec; i++) {
    const start = Math.round(i * 4200 + 1800);
    pauses.push([start, start + (every && i % every === 3 ? 2300 : 480 + ((i * 137) % 420))]);
  }
  return { source: "vad", music_analyzed: true, min_pause_sec: 0.15, pauses, protected: [] };
}
export const file = (id: string, megabytes: number, minutes: number): Rendered => ({
  id, size_bytes: megabytes * 1e6, duration_ms: minutes * 60_000, mime_type: id.startsWith("car") ? "audio/mp4" : "video/mp4", pinned: id.startsWith("car"),
  lufs: null, true_peak_dbtp: null, pacing: PACING,
});
export const TIME_MAP: TimeMap = {
  source_duration_ms: 911_000, output_duration_ms: 612_000,
  segments: [{ src_start_ms: 0, src_end_ms: 911_000, out_start_ms: 0, out_end_ms: 612_000, rate: 911 / 612 }],
};
export const job = (kind: string, change: Partial<Job> = {}): Job => ({
  job_id: `job-${kind}`, video_id: "talk", kind, status: "running", progress: 42, eta_sec: 82, error_code: null, error_message: null,
  label: { pace_map: "Finding the pauses", pace_mp4: "Rendering the faster video", car_m4a: "Rendering the car audio" }[kind]!, ...change,
});

function talk(source: typeof tiruppavai, change: Partial<Video>): Video {
  const { label, speaker, video_id, transcript, waveform, ...rest } = source!;
  const pace = {
    silence_map: silence(source!.duration_sec, 18), effective_pacing: PACING, overrides: {}, based_on: "your default pacing",
    render_jobs: [], paced_mp4: null, car_m4a: null,
  };
  return {
    ...rest, id: "talk", platform: "youtube", source_id: video_id, source_url: `https://www.youtube.com/watch?v=${video_id}`,
    title: label, channel: speaker, status: "ready", created_at: 1, embeddable: true, indic_mode: Boolean(source!.native_lang),
    indic_override: false, error_code: null, error_message: null, model_id: null, artifact: null, job: null,
    insights: (rest.insights as unknown as Record<string, Video["insights"]>).insightful ?? null,
    transcript: { ...transcript!, engine: "captions", language_code: "en", timestamps_approx: false },
    waveform: { ...waveform!, bars: waveform!.bars.map((bar, i) => (i % 9 === 6 ? { level: 0, pause: true } : bar)) },
    ...pace, ...change,
  } as Video;
}
const plainBars = { ...tiruppavai!.waveform!, bars: tiruppavai!.waveform!.bars.map((bar) => ({ ...bar, pause: false })) };
const flat = { waveform: plainBars };

export const VIDEOS: Record<string, Video> = {
  ready: talk(tiruppavai, { effective_pacing: { ...PACING, ...PRESETS[2]!.pacing } }),
  analyze: talk(tiruppavai, { silence_map: null, waveform: null }),
  analyzing: talk(tiruppavai, { silence_map: null, waveform: null, render_jobs: [job("pace_map", { progress: 40, eta_sec: null })] }),
  blocked: talk(tiruppavai, { silence_map: null, waveform: null, render_jobs: [job("pace_map", { status: "failed", error_code: "needs_upload", error_message: "YouTube blocked this server from getting the sound." })] }),
  "no-pauses": talk(tiruppavai, { silence_map: silence(911, 0), ...flat }),
  "words-only": talk(tiruppavai, { silence_map: { ...silence(911, 18), source: "transcript", music_analyzed: false } }),
  file: talk(tiruppavai, { embeddable: false, artifact: { id: "source", kind: "video", mime_type: "video/mp4", duration_ms: 911_000 } }),
  "on-x": talk(llm, { platform: "x", source_id: "2128098883616075968", source_url: "https://x.com/pranvtwt/status/2128098883616075968", silence_map: null, waveform: null }),
  rendering: talk(tiruppavai, { render_jobs: [job("pace_mp4"), job("car_m4a", { status: "queued", progress: 0, eta_sec: null })] }),
  rendered: talk(tiruppavai, { paced_mp4: file("mp4", 148, 10.2), car_m4a: file("car", 5, 10.2) }),
  failed: talk(tiruppavai, {
    render_jobs: [
      job("pace_mp4", { status: "failed", error_code: "render_failed", error_message: "The render stopped partway. Your transcript is safe." }),
      job("car_m4a", { status: "failed", error_code: "storage_full", error_message: "Storage full. Unpin episodes or delete old uploads." }),
    ],
  }),
  "needs-upload": talk(tiruppavai, { render_jobs: [job("pace_mp4", { status: "failed", error_code: "needs_upload", error_message: "YouTube blocked this server from downloading the video." })] }),
  tuned: talk(vedanta, {
    effective_pacing: { ...PACING, ...PRESETS[1]!.pacing, speech_speed: 1.2, chapter_start_sec: 266, chapter_end_sec: 2591 },
    overrides: { speech_speed: 1.2, chapter_start_sec: 266, chapter_end_sec: 2591, focus: "Explain every Sanskrit term" }, based_on: "your Vedanta talks preset",
  }),
  "worst-case": talk(tiruppavai, {
    title: `${LONG_WORD} and a very long English title that keeps going well past two lines on a phone`, channel: "averylongchannelnamewithoutanyspaces".repeat(3),
    duration_sec: 41_000, silence_map: silence(41_000, 900), summary: { ...tiruppavai!.summary!, chapters: [{ start: 0, title: "chapter".repeat(12) }, { start: 9000, title: LONG_WORD }] },
    paced_mp4: file("mp4", 98_700, 512), render_jobs: [job("car_m4a", { progress: 3, eta_sec: 7920 })],
  }),
};

const lines = (source: typeof tiruppavai, script: string, from: number) =>
  (source!.transcript!.scripts[script] ?? []).flatMap((line) => line.split(/(?<=[.?])\s+/)).filter((text) => text.length > 12).map((text, i) => ({ start: from + i * 7, text }));
const chapters = (source: typeof tiruppavai) => source!.summary!.chapters.map((chapter) => ({ ...chapter, start: Math.round(chapter.start / 1.49) }));
export const EPISODES: CarEpisode[] = [
  { id: "car-1", video_id: "a", title: "Tiruppavai, verse 11", speaker: "Dushyanth Sridhar", native_lang: "ta", duration_ms: 612_000, size_bytes: 4_900_000, pinned: true, chapters: chapters(tiruppavai), lines: lines(tiruppavai, "native", 41) },
  { id: "car-2", video_id: "b", title: "Aparokshanubhuti, a first talk", speaker: "Swami Sarvapriyananda", native_lang: "sa", duration_ms: 2_790_000, size_bytes: 22_400_000, pinned: true, chapters: chapters(vedanta), lines: lines(vedanta, "codemix", 1700) },
  { id: "car-3", video_id: "c", title: "Intro to large language models", speaker: "Andrej Karpathy", native_lang: null, duration_ms: 2_408_000, size_bytes: 19_300_000, pinned: false, chapters: chapters(llm), lines: lines(llm, "english", 820) },
];
export const WORST_EPISODE: CarEpisode = {
  ...EPISODES[0]!, id: "car-worst", title: `${LONG_WORD} முழு உபன்யாஸம், and a very long English title after it`, speaker: "averylongchannelnamewithoutanyspaces".repeat(2),
  duration_ms: 41_000_000, chapters: [{ start: 0, title: LONG_WORD }],
  lines: [{ start: 0, text: LONG_WORD }, { start: 60, text: lines(tiruppavai, "native", 0).map((line) => line.text).join(" ") }],
};
export const FEED: Feed = { available: true, episode_count: 2, feed_url: "https://lucid.example/rss/k7Qm2vX9dT4bN8sR1wYc5hLf0pZaJeUg.xml" };
export const NO_FEED: Feed = { available: false, episode_count: 0, reason: "Set LUCID_VAULT_KEY to turn on your Private Podcast RSS feed." };

const limits = { confirm_micro_usd: 250_000, per_job_micro_usd: 5_000_000, monthly_micro_usd: 15_000_000 };
export const SETTINGS: Settings = {
  deployment_mode: "local", default_model: "gemini:gemini-3.8-flash", ollama_url: null, voice_provider: "fish:s3-pro",
  spent_micro_usd: 2_140_000, cap_micro_usd: 15_000_000, confirm_above_micro_usd: 250_000,
  pacing: PACING, prompts: { insights: "Name the verse each idea comes from, and explain every Tamil and Sanskrit term in a few words.", summary: "", comments: "" },
  limits, ceilings: null, modules: {},
};
export const CHANNELS: Preset[] = [
  { id: "p1", name: "Dushyanth Sridhar", handle: "@DushyanthSridhar", native_lang: "ta", keyterms: ["Tiruppavai", "Ramanuja", "Vishnu Sahasranama"], pacing: { ...PACING, ...PRESETS[1]!.pacing }, focus: "Name the verse each idea comes from" },
  { id: "p2", name: "Vedanta talks", handle: "@vedantany", native_lang: "sa", keyterms: ["drashta", "Aparokshanubhuti"], pacing: { ...PACING, ...PRESETS[1]!.pacing }, focus: "" },
  { id: "p3", name: "Andrej Karpathy", handle: "@AndrejKarpathy", native_lang: null, keyterms: [], pacing: { ...PACING, ...PRESETS[2]!.pacing }, focus: "" },
];
const GB = 1e9;
const pinned = [
  { id: "car-2", title: "Aparokshanubhuti, a first talk", native_lang: "sa" as const, size_bytes: 22_400_000 },
  { id: "car-1", title: "Tiruppavai, verse 11", native_lang: "ta" as const, size_bytes: 4_900_000 },
];
export const STORAGE: Storage = {
  used_bytes: 1.92 * GB, max_bytes: 4 * GB, upload_bytes: 1.1 * GB, pinned_bytes: 0.03 * GB, evictable_bytes: 0.79 * GB,
  disk_free_bytes: 38.4 * GB, disk_floor_bytes: 2 * GB, pinned_warn: false, artifact_count: 9, upload_count: 2, pinned_count: 2, pinned,
};
export const STORAGE_FULL: Storage = {
  ...STORAGE, used_bytes: 3.7 * GB, upload_bytes: 2.1 * GB, pinned_bytes: 1.6 * GB, evictable_bytes: 0, disk_free_bytes: 6.2 * GB, pinned_warn: true,
  pinned: [{ id: "w", title: WORST_EPISODE.title, native_lang: "ta", size_bytes: 1.2 * GB }, ...pinned],
};
export const SESSION: Session = { user: { id: "u", email: "owner@example.test" } as Session["user"], csrf_token: "x" };
export const MODELS = [
  { id: "gemini:gemini-3.8-flash", provider: "gemini", label: "Gemini 3.8 Flash", kind: "api", available: true, price: [0.5, 3] },
  { id: "anthropic:claude-haiku-5-5", provider: "anthropic", label: "Claude Haiku 5.5", kind: "api", available: false, reason: "Needs an Anthropic key" },
  { id: "fish:s3-pro", provider: "fish", label: "Fish Audio s3-pro", kind: "voice", available: true, primary: true, has_key: true },
  { id: "sarvam:bulbul:v3", provider: "sarvam", label: "Sarvam bulbul v3", kind: "voice", available: true, primary: true, has_key: false },
  { id: "elevenlabs:x", provider: "elevenlabs", label: "ElevenLabs", kind: "voice", available: false, primary: false, has_key: false },
];
export const PROVIDERS = ["gemini", "anthropic", "openai", "sarvam", "youtube", "fish"].map((provider, i) => ({
  provider, source: i === 0 ? "saved" : i === 3 ? "server" : "none", key_hint: i === 0 ? "…f41c" : null,
}));
