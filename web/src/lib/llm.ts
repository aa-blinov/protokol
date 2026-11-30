/** Whether a summary can be attempted: a key, or a server on this machine. */

import type { SettingsState } from "../api";

const LOCAL_HOSTS = new Set(["127.0.0.1", "localhost", "::1", "[::1]"]);

/** The host of an address, or `""` when it cannot be parsed. */
export function hostOf(url: string | undefined): string {
  const raw = (url || "").trim();
  if (!raw) return "";
  try {
    return new URL(raw.includes("//") ? raw : `//${raw}`).hostname.toLowerCase();
  } catch {
    return "";
  }
}

/** A server on this machine needs no key and keeps the prompt local. */
export function isLocalAddress(url: string | undefined): boolean {
  return LOCAL_HOSTS.has(hostOf(url));
}

/** A summary needs a verified key or a local server. A stored key alone is not enough. */
export function canReachModel(
  settings: Pick<SettingsState, "has_key" | "key_state" | "base_url"> | null | undefined,
): boolean {
  if (!settings) return false;
  return settings.key_state === "valid" || settings.key_state === "local" || isLocalAddress(settings.base_url);
}
