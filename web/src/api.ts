/** Typed client for the FastAPI backend. */

import { withToken } from "./lib/token";

declare global {
  interface Window {
    protokolDesktop?: {
      setRecording: (active: boolean) => void;
      setDictationState?: (active: boolean) => void;
      hideDictationOverlay?: () => void;
      setDictationConfig?: (cfg: {
        hotkey?: string;
        mode?: string;
        autoPaste?: boolean;
        muteOutput?: boolean;
        minHoldMs?: number;
        cancelKey?: string;
        pasteDelayMs?: number;
        startAtLogin?: boolean;
      }) => void;
      openAccessibilitySettings?: () => void;
      openMicrophoneSettings?: () => void;
      /** Screen & System Audio Recording, which the computer-audio channel needs. */
      openScreenRecordingSettings?: () => void;
      /** `screen` is `systemPreferences.getMediaAccessStatus("screen")`; absent in shells
       *  built before it was reported, and then the page does not guess. */
      getPermissionsStatus?: () => Promise<{ platform?: string; microphone: string; accessibility: boolean; screen?: string }>;
      requestMicrophonePermission?: () => Promise<boolean>;
      /** Asks macOS to show its Accessibility prompt (`isTrustedAccessibilityClient(true)`). */
      requestAccessibilityPermission?: () => Promise<boolean>;
      /** Closes the separate Settings window (`?settings=1`). */
      closeSettingsWindow?: () => void;
      /** Sets the main window title to the current document or view. */
      setWindowTitle?: (title: string) => void;
      /** Reports the resolved light/dark theme so the Windows caption-button
       *  overlay can take the canvas colour instead of the OS one. */
      setTitlebarTheme?: (dark: boolean) => void;
      /** Hands a protocol to the OS share handoff (temp file + system dialog). */
      shareText?: (payload: { title: string; text: string; filename?: string }) => Promise<{ ok: boolean; via?: string; error?: string }>;
      getDesktopLogs?: () => Promise<string>;
      deliverDictation?: (text: string) => Promise<{ copied: boolean; pasted: boolean }>;
      onOpenAudioFile?: (callback: (payload: { name: string; path?: string; bytes: Uint8Array }) => void) => () => void;
      ackOpenAudioFile?: (filePath: string) => void;
      onDictationToggle?: (callback: () => void) => () => void;
      onDictationStart?: (callback: () => void) => () => void;
      onDictationStop?: (callback: () => void) => () => void;
      onDictationCancel?: (callback: () => void) => () => void;
      onDictationUpdated?: (callback: () => void) => () => void;
      onDictationModeFallback?: (callback: (payload: { requested: string; effective: string }) => void) => () => void;
      onTrayAction: (callback: (action: string) => void) => () => void;
      onCallDetected?: (callback: (appName: string) => void) => () => void;
      onCallEnded?: (callback: (appName: string) => void) => () => void;
      /** The engine process stopped: one sentence, a detail block and a restart. */
      onSidecarDown?: (
        callback: (payload: { message: string; detail: string }) => void,
      ) => () => void;
      restartSidecar?: () => void;
      /** The dictation key is held by another application. */
      onDictationHotkeyConflict?: (
        callback: (payload: { hotkey: string; registered: boolean }) => void,
      ) => () => void;
    };
  }
}

export interface Entity {
  token: string;
  type: string;
  label: string;
  start: number;
  end: number;
  text: string;
  score: number;
}

export interface SpeakerSegment {
  speaker: number;
  label?: string | null;
  start: number;
  end: number;
  text: string;
  offset: number;
}

/** The single-pass shape, kept only to read history written before the split. */
export interface ProcessResult {
  transcript: string;
  masked_text: string;
  entity_map: Record<string, string>;
  entities: Entity[];
  llm_model: string;
  reply: string;
  reply_unmasked: string;
  duration_sec: number;
  segments: SpeakerSegment[];
  timings: Record<string, number>;
}

/** Audio turned into text, speakers and masks -- but no summary yet. */
export interface AnalysisResult {
  cache_key: string;
  transcript: string;
  masked_text: string;
  entity_map: Record<string, string>;
  entities: Entity[];
  segments: SpeakerSegment[];
  duration_sec: number;
  timings: Record<string, number>;
  /** True when the transcript came back from the previous run's cache. */
  cached: boolean;
  /** Where the recording was recognised: `remote` means the audio left the machine. */
  stt_engine?: "local" | "remote";
  stt_model?: string;
  /** Microphone and system audio were analysed as separate channels. */
  dual_channel?: boolean;
}

export interface AnalysisProgress {
  stage: "transcribe" | "diarize" | "words" | "mask" | "done" | "error";
  pct: number;
  message: string;
  result?: AnalysisResult;
}

export interface SummarizeResult {
  reply: string;
  reply_unmasked: string;
  llm_model: string;
  /** Which focus produced this summary; null before the first one runs. */
  preset: string | null;
  tokens_in: number | null;
  tokens_out: number | null;
  /** What it actually cost. Null when the provider quotes no fixed price. */
  cost: { input: number | null; output: number | null; total: number | null };
  timings: Record<string, number>;
  /** Things to check before trusting the summary. Absent in summaries made earlier. */
  warnings?: string[];
}

/** What one summary will roughly cost, before it is sent. */
export interface EstimateResult {
  tokens_in: number;
  tokens_out: number;
  /** More than one when the transcript is long enough to be split first. */
  requests: number;
  input: number | null;
  output: number | null;
  total: number | null;
  currency: string;
}

export interface MeetingNote {
  timeSec: number;
  text: string;
}

/** A recording in the history: the analysis, plus a summary once one exists. */
export interface Session {
  id: string;
  name: string;
  createdAt: string;
  analysis: AnalysisResult;
  /** One entry per mode. A recording summarised three ways keeps all three:
   *  making a second one never replaces the first. */
  summaries: Record<string, SummarizeResult>;
  notes?: MeetingNote[];
  folder?: string;
  deletedAt?: string;
  attendees?: { name: string; email: string }[];
  /** The speakers were redistributed after the summaries were made: they describe
   *  the old split. Cleared once every mode in stale_summary_modes is regenerated. */
  summary_stale?: boolean;
  /** Summary modes still describing the speaker split from before a redistribution. */
  stale_summary_modes?: string[];
}

const jsonHeaders = { "Content-Type": "application/json" };

/** Lists user-created meeting folders. */
export async function getFolders(): Promise<string[]> {
  const response = await request("/api/folders");
  if (!response.ok) await toError(response);
  return response.json();
}

/** Saves user-created meeting folders on disk. */
export async function saveFolders(folders: string[]): Promise<void> {
  const response = await request("/api/folders", {
    method: "PUT",
    headers: jsonHeaders,
    body: JSON.stringify(folders),
  });
  if (!response.ok) await toError(response);
}

/** Wraps fetch so a dropped connection reads as a sentence, not as a browser string.
 *
 *  `fetch` rejects with a bare `TypeError: Failed to fetch` when the sidecar is
 *  gone, and that string reached the toast verbatim. The person restarting the
 *  app needs to be told that, not shown the inside of Chromium's error. */
async function request(input: string, init?: RequestInit): Promise<Response> {
  try {
    // `fetch`, not `request`: a bulk rename of `await fetch(` to
    // `await request(` once rewrote this line too, so the wrapper called itself
    // forever. The resulting RangeError was caught by the wrapper's own catch,
    // turned into "connection lost", and swallowed by the callers — every
    // request in the app failed silently and the history rendered empty.
    return await fetch(input, withToken(init));
  } catch (error) {
    // This catch used to swallow cancellations too, and turned them into
    // "connection lost": the person pressed Cancel and got a red failure notice.
    // A cancellation is not a failure -- `isCancelled` recognises it and the
    // callers keep quiet about it.
    if (isCancelled(error)) throw error;
    throw new Error(
      "Связь с внутренним сервисом прервалась. Закройте и снова откройте приложение, затем повторите.",
    );
  }
}

/** True when a request was dropped by its own AbortController.
 *
 *  The person pressed «Отменить», so the screen must go quiet instead of showing
 *  the "connection lost" sentence the wrapper invents for a dead sidecar. */
export function isCancelled(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

async function toError(response: Response): Promise<never> {
  let detail = `${response.status}`;
  try {
    const body = await response.json();
    detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
  } catch {
    /* keep status only */
  }
  throw new Error(detail);
}

/** Reads an NDJSON stream, handing each line to `onEvent`.
 *
 *  Shared by /api/process and /api/analyse: both speak one JSON object per
 *  line, and the difference between them is which field carries the result --
 *  not how the bytes arrive. */
async function readStream<T>(
  response: Response,
  onEvent: (event: T) => void,
  isError: (event: T) => boolean,
  messageOf: (event: T) => string,
): Promise<void> {
  if (!response.body) throw new Error("Сервер не вернул поток ответа");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let newline = buffer.indexOf("\n");
    while (newline !== -1) {
      const line = buffer.slice(0, newline).trim();
      buffer = buffer.slice(newline + 1);
      if (line) {
        const event = JSON.parse(line) as T;
        onEvent(event);
        if (isError(event)) throw new Error(messageOf(event) || "Ошибка обработки");
      }
      newline = buffer.indexOf("\n");
    }
  }
}

/** Transcription, speaker split and masking -- everything but the summary.
 *
 *  No money is spent here and no text leaves the machine: the response carries
 *  the masked text that *would* be sent, so the user can read it before
 *  deciding whether to send anything. */
export async function analyseAudio(
  file: File,
  onProgress: (event: AnalysisProgress) => void,
  speakers?: number | null,
  diarize = true,
  dualChannel = false,
  diarizeMic = false,
  /** Lets the person stop waiting: the request is dropped, the answer is not read. */
  signal?: AbortSignal,
): Promise<AnalysisResult> {
  const form = new FormData();
  form.append("file", file);
  // Left out, the clustering decides the count; a number is the participant count
  // the person gave, and the server keeps its answer apart from the automatic one.
  if (speakers) form.append("speakers", String(speakers));
  // False keeps the speaker model out of this run, which saves its time and memory.
  form.append("diarize", String(diarize));
  if (dualChannel) form.append("dual_channel", "true");
  if (diarizeMic) form.append("diarize_mic", "true");
  const response = await request("/api/analyse", { method: "POST", body: form, signal });
  if (!response.ok) await toError(response);

  let result: AnalysisResult | null = null;
  await readStream<AnalysisProgress>(
    response,
    (event) => {
      onProgress(event);
      if (event.result) result = event.result;
    },
    (event) => event.stage === "error",
    (event) => event.message,
  );
  if (!result) throw new Error("Сервер не вернул результат");
  return result;
}

export interface LiveTurn {
  speaker: string;
  text: string;
}

/** Lightweight chunk transcription for live captions during a call. */
export async function transcribeLiveChunk(
  blob: Blob,
  dualChannel: boolean,
): Promise<{ turns: LiveTurn[] }> {
  const form = new FormData();
  form.append("file", blob, "chunk.wav");
  if (dualChannel) form.append("dual_channel", "true");
  const response = await request("/api/transcribe/live", { method: "POST", body: form });
  if (!response.ok) return { turns: [] };
  return response.json();
}

/** The summary alone, over a recording that has already been analysed.
 *
 *  Takes a cache key rather than audio: changing the focus re-runs this call
 *  without the recording ever being decoded a second time. */
export async function summarize(
  cacheKey: string,
  model: string,
  preset: string,
  extra?: string | null,
  maskedText?: string,
  entityMap?: Record<string, string>,
  /** Dropping the wait is not the same as not paying, so the caller says so. */
  signal?: AbortSignal,
): Promise<SummarizeResult> {
  const response = await request("/api/summarize", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({
      cache_key: cacheKey,
      model,
      preset,
      extra: extra ?? null,
      // Sent alongside the key because the analysis cache holds only eight
      // recordings: without this, re-summarising anything from the history
      // works for a while and then fails with "загрузите заново".
      masked_text: maskedText ?? "",
      // Without the map the same request answers with [PERSON_1] where the
      // names belong; it is only needed when the cache misses, but sending it
      // always costs nothing.
      entity_map: entityMap ?? {},
    }),
    signal,
  });
  if (!response.ok) await toError(response);
  return response.json();
}

/** What one summary over `chars` characters will roughly cost. */
export async function estimateCost(chars: number, model: string): Promise<EstimateResult> {
  const response = await request("/api/estimate", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ chars, model }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

/* ------------------------------------------------------------------ settings */

export interface SettingsState {
  has_key: boolean;
  /** missing, unverified, valid, invalid, or local. */
  key_state: "missing" | "unverified" | "valid" | "invalid" | "local";
  /** Masked prefix/suffix; the key itself never reaches the browser. */
  key_hint: string;
  model: string;
  base_url: string;
  key_page: string;
  models_page: string;
  /** What to pull out of the recording. */
  preset: string;
  /** Extra requirement appended to the prompt; "" when none. */
  extra: string;
  presets: { key: string; label: string }[];
  /** Masked key per API address, so switching service and back keeps each one. */
  saved_keys: Record<string, string>;
  /** Days of history to keep; 0 keeps everything. */
  retention_days: number;
  /** Whether NER and rule-based PII masking is enabled. */
  mask_pii?: boolean;
  /** UI theme persisted on disk across Electron port changes. */
  theme?: "system" | "light" | "dark";
  /** Optional iCalendar (.ics) feed URL for upcoming meetings. */
  calendar_ics_url?: string;
  /** Custom terms and proper names for transcription/LLM accuracy. */
  jargon?: string[];
  /** Allow local MCP clients to edit meeting titles/notes. */
  mcp_allow_write?: boolean;
  /** Global hotkey for quick dictation. */
  dictation_hotkey?: string;
  /** Auto-paste dictated text into the active window. */
  dictation_auto_paste?: boolean;
  /** Dictation stop mode: toggle, hold, or silence. */
  dictation_mode?: "toggle" | "hold" | "silence";
  /** Optional LLM post-processing preset for dictation. */
  dictation_preset?: "none" | "clean" | "message" | "task" | "custom";
  /** The id of the sound set the cues play, `custom`, or `none`. Chosen
   *  through `/api/sounds`; written here so the key is not lost on save. */
  dictation_sound?: string;
  /** Preferred microphone deviceId. */
  dictation_mic_id?: string;
  /** Custom LLM prompt for dictation when preset=custom. */
  dictation_custom_prompt?: string;
  /** Trim silence with VAD before dictation recognition. */
  dictation_vad?: boolean;
  /** Mute macOS system output while dictating. */
  dictation_mute_output?: boolean;
  /** Minimum hold duration (ms) for push-to-talk. */
  dictation_min_hold_ms?: number;
  /** Hotkey to cancel active dictation. */
  dictation_cancel_key?: string;
  /** Silence sound cues during quiet hours. */
  dictation_quiet_hours_enabled?: boolean;
  /** Quiet hours start (HH:MM). */
  dictation_quiet_hours_start?: string;
  /** Quiet hours end (HH:MM). */
  dictation_quiet_hours_end?: string;
  /** Delay before paste simulation (ms). */
  dictation_paste_delay_ms?: number;
  /** Launch app at login. */
  start_at_login?: boolean;
  /** Interface language: `system` follows the machine, or `ru` / `en`. */
  ui_language?: string;
  /** Interface scale, 1.0 is the design baseline. */
  text_scale?: number;
  /** Recognition: `local` keeps the recording on this computer, `remote` sends it out. */
  stt_engine?: "local" | "remote";
  /** The dialect the service speaks: `openai`, `deepgram` or `elevenlabs`. */
  stt_remote_provider?: string;
  stt_remote_url?: string;
  stt_remote_model?: string;
  stt_remote_has_key?: boolean;
  stt_remote_key_hint?: string;
  /** A dictation stops itself after this many seconds; 0 is no limit. */
  dictation_max_seconds?: number;
  /** What the organisation fixed on this computer, if it deployed a policy. */
  policy: PolicyState;
}

export interface PolicyState {
  managed: boolean;
  lock_settings: boolean;
  /** False when the organisation forbids sending recordings to a remote service. */
  allow_remote_stt?: boolean;
  base_url_locked: boolean;
  allow_export: boolean;
  retention_days: number | null;
  /** Problems in the policy file. The valid part of it still applies. */
  errors: string[];
}

export interface SettingsResult {
  ok: boolean;
  detail: string;
  settings: SettingsState;
}

export interface KeyCheckResult {
  ok: boolean;
  detail: string;
  settings: SettingsState | null;
}

export interface ModelInfo {
  id: string;
  name: string;
  context: number | null;
  /** USD per million tokens; null when OpenRouter quotes no fixed price. */
  prompt_price: number | null;
  completion_price: number | null;
}

export async function getSettings(): Promise<SettingsState> {
  const response = await request("/api/settings");
  if (!response.ok) await toError(response);
  return response.json();
}

/** The stored choice: `system` follows the operating system, the other two pin it. */
export type ThemeMode = "system" | "light" | "dark";

export async function saveTheme(theme: ThemeMode): Promise<void> {
  const response = await request("/api/settings", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ theme }),
  });
  if (!response.ok) await toError(response);
}

/** Checks a key against the given address without storing it. */
export async function verifyKey(key: string, baseUrl: string, remember: boolean): Promise<KeyCheckResult> {
  const response = await request("/api/settings/verify", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ key, base_url: baseUrl, remember }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

/** Saves the address, key, model and, when given, the days of history to keep.
 *  Empty values keep what is stored. */
export async function saveSettings(
  key: string,
  model: string,
  baseUrl: string,
  preset: string,
  extra: string,
  retentionDays: number | null = null,
  maskPii: boolean | null = null,
  calendarIcsUrl: string | null = null,
  jargon: string[] | null = null,
  mcpAllowWrite: boolean | null = null,
  dictationHotkey: string | null = null,
  dictationAutoPaste: boolean | null = null,
  dictationMode: string | null = null,
  dictationPreset: string | null = null,
  startAtLogin: boolean | null = null,
  dictationSound: string | null = null,
  dictationMicId: string | null = null,
  dictationCustomPrompt: string | null = null,
  textScale: number | null = null,
  uiLanguage: string | null = null,
): Promise<SettingsResult> {
  const response = await request("/api/settings", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({
      key,
      model,
      base_url: baseUrl,
      preset,
      extra,
      retention_days: retentionDays,
      ...(maskPii !== null ? { mask_pii: maskPii } : {}),
      ...(calendarIcsUrl !== null ? { calendar_ics_url: calendarIcsUrl } : {}),
      ...(jargon !== null ? { jargon } : {}),
      ...(mcpAllowWrite !== null ? { mcp_allow_write: mcpAllowWrite } : {}),
      ...(dictationHotkey !== null ? { dictation_hotkey: dictationHotkey } : {}),
      ...(dictationAutoPaste !== null ? { dictation_auto_paste: dictationAutoPaste } : {}),
      ...(dictationMode !== null ? { dictation_mode: dictationMode } : {}),
      ...(dictationPreset !== null ? { dictation_preset: dictationPreset } : {}),
      ...(startAtLogin !== null ? { start_at_login: startAtLogin } : {}),
      ...(dictationSound !== null ? { dictation_sound: dictationSound } : {}),
      ...(dictationMicId !== null ? { dictation_mic_id: dictationMicId } : {}),
      ...(dictationCustomPrompt !== null ? { dictation_custom_prompt: dictationCustomPrompt } : {}),
      ...(textScale !== null ? { text_scale: textScale } : {}),
      ...(uiLanguage !== null ? { ui_language: uiLanguage } : {}),
    }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function saveSettingsPatch(patch: Record<string, unknown>): Promise<SettingsResult> {
  const response = await request("/api/settings", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(patch),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

/** Asks the remote recognition service what it has, without uploading a recording.
 *
 *  A transcription endpoint only answers to an upload, and an upload is exactly what
 *  the person has not agreed to yet, so the catalogue is the honest check: it proves
 *  the address and the key without sending a second of audio. */
export async function checkRemoteStt(payload: {
  url?: string;
  key?: string;
  model?: string;
  provider?: string;
}): Promise<{ ok: boolean; detail: string; models: string[] }> {
  const response = await request("/api/stt/remote/check", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function getModels(): Promise<ModelInfo[]> {
  const response = await request("/api/models");
  if (!response.ok) await toError(response);
  return response.json();
}

export interface LicenceState {
  state: "trial" | "licensed" | "expired";
  days_left: number | null;
  customer: string | null;
  edition: string | null;
  seats: number | null;
  expires: string | null;
  /** Why the licence is not in force, when it is not. */
  problem: string;
}

export interface HealthState {
  /** FileVault on or off; null where the question cannot be asked. */
  filevault: boolean | null;
  license: LicenceState;
  policy: { managed: boolean; errors: string[] };
  retention_days: number;
}

/** An on-device model the app fetches on first use (see api/model_store.py). */
export interface LocalModel {
  id: string;
  title: string;
  required: boolean;
  installed: boolean;
  size: number;
  missing: number;
  partial_bytes: number;
  group?: string | null;
  description?: string;
  source_label?: string;
  digits_safe?: boolean;
}

export interface LocalModelsState {
  ready: boolean;
  allowed: boolean;
  folder: string;
  active_stt?: string;
  models: LocalModel[];
}

/** One NDJSON line of a model download. `done` and `total` are bytes. */
export interface ModelProgress {
  stage: "progress" | "done" | "cancelled" | "error";
  model?: string;
  file?: string;
  done?: number;
  total?: number;
  message?: string;
}

export async function getLocalModels(): Promise<LocalModelsState> {
  const response = await request("/api/local-models");
  if (!response.ok) await toError(response);
  return response.json();
}

/** Fetches the named models. An interrupted download resumes from the bytes on disk. */
export async function downloadLocalModels(
  ids: string[],
  onEvent: (event: ModelProgress) => void,
): Promise<void> {
  const response = await request("/api/local-models/download", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ids }),
  });
  if (!response.ok) await toError(response);
  await readStream<ModelProgress>(
    response,
    onEvent,
    (event) => event.stage === "error",
    (event) => event.message ?? "Не удалось загрузить модели",
  );
}

export async function deleteLocalModel(id: string): Promise<{ freed: number }> {
  const response = await request(`/api/local-models/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function cancelLocalModels(): Promise<void> {
  await request("/api/local-models/cancel", { method: "POST" });
}

export async function selectSttModel(id: string): Promise<{ ok: boolean; active_stt: string }> {
  const response = await request("/api/local-models/stt", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ id }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function dictateAudio(audio: Blob): Promise<{ text: string; duration: number }> {
  const form = new FormData();
  form.append("audio", audio, "dictation.webm");
  const response = await request("/api/dictate", { method: "POST", body: form });
  if (!response.ok) await toError(response);
  return response.json();
}

export interface DictationItem {
  id: string;
  created_at: string;
  duration: number;
  text: string;
  raw_text?: string;
  preset?: string;
}

export async function getDictations(): Promise<DictationItem[]> {
  const response = await request("/api/dictations");
  if (!response.ok) await toError(response);
  const body = await response.json();
  return Array.isArray(body?.items) ? body.items : [];
}

export async function deleteDictation(id: string): Promise<void> {
  const response = await request(`/api/dictations/${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!response.ok) await toError(response);
}

export async function clearDictations(): Promise<void> {
  const response = await request("/api/dictations", { method: "DELETE" });
  if (!response.ok) await toError(response);
}

export async function restoreDictation(item: DictationItem): Promise<void> {
  const response = await request("/api/dictations/restore", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(item),
  });
  if (!response.ok) await toError(response);
}

/** One focus the summary can be asked for. */
export interface PresetItem {
  key: string;
  label: string;
  body: string;
  builtin: boolean;
}

export async function getPresets(): Promise<PresetItem[]> {
  const response = await request("/api/presets");
  if (!response.ok) await toError(response);
  return response.json();
}

export async function createPreset(label: string, body: string): Promise<PresetItem> {
  const response = await request("/api/presets", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ label, body }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function updatePreset(key: string, label: string, body: string): Promise<PresetItem> {
  const response = await request(`/api/presets/${encodeURIComponent(key)}`, {
    method: "PUT",
    headers: jsonHeaders,
    body: JSON.stringify({ label, body }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function deletePreset(key: string): Promise<void> {
  const response = await request(`/api/presets/${encodeURIComponent(key)}`, { method: "DELETE" });
  if (!response.ok) await toError(response);
}

export async function duplicatePreset(key: string): Promise<PresetItem> {
  const response = await request(`/api/presets/${encodeURIComponent(key)}/duplicate`, { method: "POST" });
  if (!response.ok) await toError(response);
  return response.json();
}

/** Every word the model would receive for this focus, safety rules included. */
export async function previewPreset(label: string, body: string): Promise<string> {
  const response = await request("/api/presets/preview", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ label, body }),
  });
  if (!response.ok) await toError(response);
  return (await response.json()).prompt;
}

/** What the drop zone reads, and what to do with a file it refuses. */
export interface FormatsState {
  audio: string[];
  note: string;
}

export async function getFormats(): Promise<FormatsState> {
  const response = await request("/api/formats");
  if (!response.ok) await toError(response);
  return response.json();
}

/** A speaker turn as the person corrected it. */
export interface DialogueTurnInput {
  speaker: number;
  start: number;
  end: number;
  label?: string | null;
  text: string;
}

/** The transcript rebuilt from corrected turns, and masked again from them. */
export interface RetranscriptResult {
  transcript: string;
  masked_text: string;
  entity_map: Record<string, string>;
  entities: Entity[];
  segments: SpeakerSegment[];
}

export async function retranscript(turns: DialogueTurnInput[]): Promise<RetranscriptResult> {
  const response = await request("/api/retranscript", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ turns }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

/** The same recognised words, split between a different number of voices. */
export interface RediarizeResult {
  analysis: AnalysisResult;
  /** The summaries were made from the old split, so they no longer describe this one. */
  summary_stale: boolean;
}

/** Redistributes the words of a recording over `speakers` voices.
 *
 *  The text is not recognised again: only the speaker turns change, and the
 *  masked text is rebuilt from them by the API, as with a corrected turn. */
export async function rediarize(
  sessionId: string,
  speakers: number,
  analysis: AnalysisResult,
): Promise<RediarizeResult> {
  const response = await request("/api/rediarize", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({
      session_id: sessionId,
      speakers,
      // Send the document currently on screen, not a possibly older disk copy.
      segments: analysis.segments,
      transcript: analysis.transcript,
      duration_sec: analysis.duration_sec,
      dual_channel: analysis.dual_channel,
    }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

/** One thing that went wrong: where, when, and what to do about it. */
export interface ProblemRecord {
  ts: string;
  level: "info" | "warning" | "error";
  /** The stage of the run: stt, masking, llm, storage... */
  stage: string;
  run: string;
  message: string;
  hint?: string;
  error?: string;
  detail?: string;
  fields?: Record<string, string>;
}

export interface ProblemsState {
  problems: ProblemRecord[];
  counts: Record<string, number>;
  /** The log file, for the vendor; never shown as text in the interface. */
  file: string;
  folder: string;
}

/** The records a person can act on, not a tail of log lines. */
export async function getProblems(): Promise<ProblemsState> {
  const response = await request("/api/logs");
  if (!response.ok) await toError(response);
  return response.json();
}

/** One redacted text block to paste wherever support is being asked. */
/** Load and footprint, so a slow run can be blamed on the right thing. */
export interface ResourceState {
  cores: number;
  load1: number;
  load5: number;
  load15: number;
  busy_percent: number;
  rss_mb: number;
}

export async function getResources(): Promise<ResourceState> {
  const response = await request("/api/diagnostics/resources");
  if (!response.ok) await toError(response);
  return response.json();
}

/** Whether an address is a server on this machine, asked as it is typed. */
export interface AddressPrivacy {
  url: string;
  local: boolean;
  valid: boolean;
  message: string;
}

export async function checkAddress(address: string): Promise<AddressPrivacy> {
  const response = await request(`/api/llm/privacy?url=${encodeURIComponent(address)}`);
  if (!response.ok) await toError(response);
  return response.json();
}

export async function getDiagnosticsReport(): Promise<string> {
  const response = await request("/api/logs/report");
  if (!response.ok) await toError(response);
  return response.text();
}

export async function getHealth(): Promise<HealthState> {
  const response = await request("/api/health");
  if (!response.ok) await toError(response);
  return response.json();
}

export async function getLicence(): Promise<LicenceState> {
  const response = await request("/api/license");
  if (!response.ok) await toError(response);
  return response.json();
}

/** Installs a licence file. The sidecar refuses it unless its signature checks out. */
export async function activateLicence(text: string): Promise<LicenceState> {
  const response = await request("/api/license", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ text }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export interface S3State {
  endpoint: string;
  region: string;
  bucket: string;
  key_id: string;
  has_secret: boolean;
  secret_hint: string;
  configured: boolean;
}

export async function getS3(): Promise<S3State> {
  const response = await request("/api/s3");
  if (!response.ok) await toError(response);
  return response.json();
}

export async function saveS3(payload: {
  endpoint: string;
  region: string;
  bucket: string;
  key_id: string;
  secret_key: string;
}): Promise<S3State> {
  const response = await request("/api/s3", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function testS3(payload?: {
  endpoint: string;
  region: string;
  bucket: string;
  key_id: string;
  secret_key: string;
}): Promise<{ ok: boolean; detail: string }> {
  const response = await request("/api/s3/test", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(payload ?? {}),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function uploadToS3(filename: string, content: string): Promise<{ ok: boolean; uri: string; key: string }> {
  const response = await request("/api/s3/upload", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ filename, content }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export interface SmtpState {
  host: string;
  port: number;
  username: string;
  has_password: boolean;
  password_hint: string;
  from_addr: string;
  use_tls: boolean;
  use_starttls: boolean;
  configured: boolean;
}

export interface SmtpPayload {
  host: string;
  port: number;
  username: string;
  password: string;
  from_addr: string;
  use_tls: boolean;
  use_starttls: boolean;
}

export async function getSmtp(): Promise<SmtpState> {
  const response = await request("/api/smtp");
  if (!response.ok) await toError(response);
  return response.json();
}

export async function saveSmtp(payload: SmtpPayload): Promise<SmtpState> {
  const response = await request("/api/smtp", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(payload),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function testSmtp(payload?: SmtpPayload): Promise<{ ok: boolean; detail: string }> {
  const response = await request("/api/smtp/test", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify(payload ?? {}),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function sendByEmail(to: string, subject: string, content: string): Promise<{ ok: boolean; to: string }> {
  const response = await request("/api/smtp/send", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ to, subject, content }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export interface AskSource {
  index: number;
  session_id: string;
  name: string;
  created_at: string;
  excerpt: string;
}

export interface AskResponse {
  answer: string;
  sources: AskSource[];
  model: string;
  tokens_in: number | null;
  tokens_out: number | null;
}

export interface LocalLlmProvider {
  name: string;
  base_url: string;
  models: string[];
}

export async function askMeetings(
  question: string,
  sessionIds?: string[],
  folder?: string,
  signal?: AbortSignal,
): Promise<AskResponse> {
  const response = await request("/api/ask", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({
      question,
      session_ids: sessionIds ?? null,
      folder: folder ?? null,
    }),
    signal,
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export interface CalendarEvent {
  uid: string;
  title: string;
  start: string;
  end: string;
  attendees: { name: string; email: string }[];
  meeting_link: string | null;
}

export async function getUpcomingCalendar(): Promise<{ status: string; events: CalendarEvent[] }> {
  const response = await request("/api/calendar/upcoming");
  if (!response.ok) await toError(response);
  return response.json();
}

export async function probeLocalLlm(): Promise<LocalLlmProvider[]> {
  const response = await request("/api/local-llm/probe");
  if (!response.ok) await toError(response);
  return response.json();
}

export async function pullLocalLlmModel(model: string): Promise<{ ok: boolean; model: string; status: string }> {
  const response = await request("/api/local-llm/pull", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ model }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export interface LocalLlmRunnerStatus {
  llama_server_available: boolean;
  ollama_available: boolean;
  running: boolean;
  port: number | null;
  base_url: string;
  model: string;
  gguf_files: { name: string; path: string; size_mb: number }[];
  default_gguf: string;
  downloading: { active: boolean; model: string; downloaded_mb: number; total_mb: number; error: string };
}

export interface AppUpdateInfo {
  current_version: string;
  latest_version?: string;
  update_available: boolean;
  release_url?: string;
  download_url?: string;
}

export async function getLocalLlmRunner(): Promise<LocalLlmRunnerStatus> {
  const response = await request("/api/local-llm/runner");
  if (!response.ok) await toError(response);
  return response.json();
}

export async function downloadLocalGguf(): Promise<LocalLlmRunnerStatus["downloading"]> {
  const response = await request("/api/local-llm/runner/download", { method: "POST" });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function startLocalLlmRunner(modelPath = ""): Promise<LocalLlmRunnerStatus> {
  const response = await request("/api/local-llm/runner/start", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ model_path: modelPath }),
  });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function stopLocalLlmRunner(): Promise<LocalLlmRunnerStatus> {
  const response = await request("/api/local-llm/runner/stop", { method: "POST" });
  if (!response.ok) await toError(response);
  return response.json();
}

export async function getAppUpdate(): Promise<AppUpdateInfo> {
  const response = await request("/api/app/update");
  if (!response.ok) await toError(response);
  return response.json();
}

/* ------------------------------------------------------------------- history */

/** Recordings kept by the sidecar in a file next to the settings.
 *
 *  Not localStorage: the desktop shell takes a random free port on every launch
 *  and Chromium scopes localStorage to the origin including the port, so the
 *  history was empty again after each restart. */
let historyRevision: string | null = null;
let historySnapshot: Session[] = [];

function cloneSessions(sessions: Session[]): Session[] {
  return JSON.parse(JSON.stringify(sessions)) as Session[];
}

/** Keep the merge base aligned after the UI normalises loaded titles. */
export function acceptHistorySnapshot(sessions: Session[]): void {
  historySnapshot = cloneSessions(sessions);
}

export async function getSessions(): Promise<Session[]> {
  const response = await request("/api/sessions");
  if (!response.ok) await toError(response);
  historyRevision = response.headers.get("X-History-Revision");
  const stored = (await response.json()) as unknown[];
  const sessions = stored.map(toSession).filter((session): session is Session => session !== null);
  historySnapshot = cloneSessions(sessions);
  return sessions;
}

function mergeSessionHistory(base: Session[], local: Session[], latest: Session[]): Session[] {
  const baseById = new Map(base.map((session) => [session.id, session]));
  const localById = new Map(local.map((session) => [session.id, session]));
  const latestIds = new Set(latest.map((session) => session.id));
  const merged = latest
    .filter((session) => !baseById.has(session.id) || localById.has(session.id))
    .map((session) => {
      const before = baseById.get(session.id);
      const mine = localById.get(session.id);
      if (!mine) return session;
      if (!before || JSON.stringify(mine) !== JSON.stringify(before)) return mine;
      return session;
    });
  for (const session of local) {
    if (!baseById.has(session.id) && !latestIds.has(session.id)) merged.unshift(session);
  }
  return merged.slice(0, 50);
}

export async function saveSessions(sessions: Session[]): Promise<void> {
  const base = cloneSessions(historySnapshot);
  let submitted = sessions.slice(0, 50);
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const response = await request("/api/sessions", {
      method: "PUT",
      headers: {
        ...jsonHeaders,
        ...(historyRevision ? { "If-Match": `"${historyRevision}"` } : {}),
      },
      body: JSON.stringify(submitted),
    });
    if (response.status === 412 && attempt === 0) {
      const latest = await getSessions();
      submitted = mergeSessionHistory(base, sessions, latest);
      continue;
    }
    if (!response.ok) await toError(response);
    historyRevision = response.headers.get("X-History-Revision") || historyRevision;
    historySnapshot = cloneSessions(submitted);
    return;
  }
  throw new Error("История изменилась в другом окне. Обновите страницу и повторите сохранение.");
}

/** Reads one stored entry, in the current shape or in the old one.
 *
 *  History written before the pipeline was split stores everything under
 *  `result`; those recordings are kept working rather than dropped. Their
 *  `cache_key` is empty, which is honest: the transcript they came from is no
 *  longer in the analysis cache, so re-running a summary on one would need the
 *  file again. The UI checks for that instead of pretending otherwise. */
function toSession(stored: unknown): Session | null {
  const entry = stored as Partial<Session> & {
    result?: ProcessResult;
    /** Sessions written before one-summary-per-mode kept a single summary. */
    summary?: SummarizeResult | null;
  };
  if (!entry || typeof entry !== "object") return null;
  if (entry.analysis && typeof entry.analysis === "object") {
    // Everything the file holds is kept: notes, the folder, the attendees, the
    // bin marker. Listing fields one by one used to drop them -- and the history
    // is written back whole a moment after it is read, so the dropped values were
    // erased from the disk at the next launch.
    const { result: _legacyResult, summary: legacySummary, ...kept } = entry;
    return {
      ...kept,
      id: entry.id ?? "",
      name: entry.name ?? "Без названия",
      createdAt: entry.createdAt ?? new Date(0).toISOString(),
      analysis: entry.analysis,
      // A session written before one-summary-per-mode arrives with a single
      // `summary`; it becomes the entry for the mode it was made in, which is
      // carried in the summary itself.
      summaries: entry.summaries ?? (legacySummary ? { [legacySummary.preset ?? "decisions"]: legacySummary } : {}),
    } as Session;
  }
  const legacy = entry.result;
  if (!legacy || typeof legacy.transcript !== "string") return null;
  return {
    id: entry.id ?? "",
    name: entry.name ?? "Без названия",
    createdAt: entry.createdAt ?? new Date(0).toISOString(),
    analysis: {
      cache_key: "",
      transcript: legacy.transcript,
      masked_text: legacy.masked_text ?? "",
      entity_map: legacy.entity_map ?? {},
      entities: legacy.entities ?? [],
      segments: legacy.segments ?? [],
      duration_sec: legacy.duration_sec ?? 0,
      timings: legacy.timings ?? {},
      cached: false,
    },
    summaries: legacy.reply
      ? {
          decisions: {
            reply: legacy.reply,
            reply_unmasked: legacy.reply_unmasked ?? legacy.reply,
            llm_model: legacy.llm_model ?? "",
            preset: null,
            tokens_in: null,
            tokens_out: null,
            cost: { input: null, output: null, total: null },
            timings: {},
          },
        }
      : {},
  };
}
