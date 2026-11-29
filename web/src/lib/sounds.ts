/** The sounds dictation plays when it starts and when it ends.
 *
 *  A set is a start and its end made together, so choosing one sets both and the
 *  two never sound like they belong to different places. A person can also put
 *  one WAV of their own on a cue; that is the only way to mix, and it is why the
 *  server keeps the pair as two values instead of one id.
 *
 *  Kept outside the components, like the other settings state, so the overlay
 *  that plays the cues and the screen that chooses them read the same pair.
 */

import { writable } from "svelte/store";

import { withToken } from "./token";

export interface SoundSet {
  id: string;
  label: string;
  start_url: string;
  stop_url: string;
}

export interface CustomSound {
  name: string;
  url: string;
}

export interface CueSound {
  /** `""`, `set:<id>` or `custom:<name>` -- what the server stored. */
  value: string;
  /** What to call it in the interface. */
  name: string;
  /** Where to play it from; `""` when the cue is off. */
  url: string;
}

export interface SoundsState {
  sets: SoundSet[];
  custom: CustomSound[];
  /** The id of the set the pair belongs to, `custom`, or `none`. */
  theme: string;
  start: CueSound;
  stop: CueSound;
  cancel_url: string;
}

export const CUSTOM = "custom";
export const NONE = "none";

const OFF: CueSound = { value: "", name: "Без звука", url: "" };

export const soundsState = writable<SoundsState>({
  sets: [],
  custom: [],
  theme: "warm",
  start: OFF,
  stop: OFF,
  cancel_url: "/sounds/record_cancel.wav",
});

export function urlOfCue(state: SoundsState, slot: "start" | "stop"): string {
  return slot === "start" ? state.start.url : state.stop.url;
}

async function jsonResponse(response: Response): Promise<SoundsState> {
  if (!response.ok) {
    let detail = String(response.status);
    try {
      const body = await response.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* keep the status */
    }
    throw new Error(detail);
  }
  const state = (await response.json()) as SoundsState;
  soundsState.set(state);
  return state;
}

/** Read the sets, the files of one's own, and the pair in force. */
export async function loadSounds(): Promise<SoundsState> {
  const response = await fetch("/api/sounds", withToken());
  return jsonResponse(response);
}

/** Set both cues to one set, or to silence. */
export async function chooseTheme(theme: string): Promise<SoundsState> {
  const response = await fetch(
    "/api/sounds/theme",
    withToken({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ theme }),
    }),
  );
  return jsonResponse(response);
}

/** Set one cue: a set, a file of one's own, or silence. */
export async function chooseCue(slot: "start" | "stop", value: string): Promise<SoundsState> {
  const response = await fetch(
    "/api/sounds/cue",
    withToken({
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slot, value }),
    }),
  );
  return jsonResponse(response);
}

/** Copy a WAV of one's own into the settings folder. */
export async function uploadSound(file: File): Promise<{ name: string; value: string; url: string; state: SoundsState }> {
  const body = new FormData();
  body.append("file", file, file.name);
  const response = await fetch("/api/sounds/upload", withToken({ method: "POST", body }));
  if (!response.ok) {
    let detail = String(response.status);
    try {
      const payload = await response.json();
      detail = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail ?? payload);
    } catch {
      /* keep the status */
    }
    throw new Error(detail);
  }
  const added = (await response.json()) as { name: string; value: string; url: string };
  const state = await loadSounds();
  return { ...added, state };
}

/** Delete a sound of one's own; a cue that used it falls back to the first set. */
export async function removeSound(name: string): Promise<SoundsState> {
  const response = await fetch(`/api/sounds/custom/${encodeURIComponent(name)}`, withToken({ method: "DELETE" }));
  return jsonResponse(response);
}

// --- playback -----------------------------------------------------------

// One element per URL, kept so that a cue starts within a few milliseconds of
// the key press: building an element decodes the file before the first sample.
const players = new Map<string, HTMLAudioElement>();

function player(url: string): HTMLAudioElement {
  let found = players.get(url);
  if (!found) {
    found = new Audio(url);
    found.preload = "auto";
    players.set(url, found);
  }
  return found;
}

/** Play a cue, quietly. A browser that refuses to play is not an error worth showing. */
export function playUrl(url: string, volume = 0.55): void {
  if (!url) return;
  try {
    const audio = player(url);
    audio.currentTime = 0;
    audio.volume = volume;
    void audio.play().catch(() => {});
  } catch {
    /* ignore audio cue errors */
  }
}

/** Play the sound of a cue from the pair in force. */
export function playCueKind(state: SoundsState, kind: "start" | "stop" | "cancel"): void {
  if (kind === "cancel") {
    playUrl(state.cancel_url);
    return;
  }
  playUrl(urlOfCue(state, kind));
}

/** Decode every set and the files of one's own ahead of the first key press. */
export function prefetchSounds(state: SoundsState): void {
  const urls = [state.cancel_url, state.start.url, state.stop.url];
  for (const set of state.sets) urls.push(set.start_url, set.stop_url);
  for (const custom of state.custom) urls.push(custom.url);
  for (const url of urls) {
    if (url) player(url);
  }
}
