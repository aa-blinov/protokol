/** What the privacy line on screen may honestly claim, read from the settings.
 *
 * The home screen used to say «ПДн не покидают устройство» whatever the settings were.
 * With remote recognition on, the recording itself leaves before any masking; with masking
 * off, the model receives names and numbers as they were spoken. A badge that says the
 * same thing in all three cases is the one false sentence this product cannot afford, so
 * the claim is derived here and nowhere else.
 */

import type { SettingsState } from "../api";

export type PrivacyMode = "local-masked" | "remote-stt" | "unmasked" | "remote-stt-unmasked" | "unknown";

export function privacyMode(settings: SettingsState | null | undefined): PrivacyMode {
  if (!settings) return "unknown";
  const remote = settings.stt_engine === "remote";
  const masked = settings.mask_pii !== false;
  if (remote && !masked) return "remote-stt-unmasked";
  if (remote) return "remote-stt";
  if (!masked) return "unmasked";
  return "local-masked";
}

export type PrivacyTone = "accent" | "warning" | "danger" | "neutral";

/** Tone of the badge: the safe default is calm, each step away from it is louder. */
export function privacyTone(mode: PrivacyMode): PrivacyTone {
  if (mode === "local-masked") return "accent";
  if (mode === "remote-stt" || mode === "unmasked") return "warning";
  if (mode === "remote-stt-unmasked") return "danger";
  return "neutral";
}
