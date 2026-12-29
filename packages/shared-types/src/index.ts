import type { components } from "./schema";

// `schema.ts` is generated from the API: run `pnpm types` after changing a route.
type S = components["schemas"];

export type Ask = S["AskOut"];
export type Analysis = S["AnalyzeOut"];
export type Artifact = S["Artifact"];
export type Chapter = S["Chapter"];
export type Comment = S["Comment"];
export type Comments = S["Comments"];
export type ErrorDetail = S["ErrorDetail"];
export type Insights = S["Insights"];
export type Ingest = S["IngestOut"];
export type Job = S["JobOut"];
export type ModelInfo = S["ModelOut"];
export type NewToken = S["NewTokenOut"];
export type Passkey = S["PasskeyOut"];
export type PasskeyOptions = S["PasskeyOptions"];
export type Provider = S["ProviderOut"];
export type ScriptLines = S["ScriptOut"];
export type Segment = S["Segment"];
export type Session = S["SessionOut"];
export type Settings = S["SettingsOut"];
export type ShowcaseVideo = S["ShowcaseVideo"];
export type Span = S["Span"];
export type Summary = S["Summary"];
export type Token = S["TokenOut"];
export type Upload = S["UploadOut"];
export type Video = S["VideoOut"];
export type VideoCard = S["VideoCard"];
export type Waveform = S["Waveform"];

export type Engine = NonNullable<S["IngestIn"]["engine"]>;
export type Lang = NonNullable<Video["native_lang"]>;
export type Script = S["ScriptIn"]["script"];
export type Style = NonNullable<S["AnalyzeIn"]["style"]>;

/** Voices Lucid will use for Accent Dub. Only the preference is saved for now; nothing is dubbed yet. */
export type VoiceProvider = NonNullable<S["SettingsIn"]["voice_provider"]>;
