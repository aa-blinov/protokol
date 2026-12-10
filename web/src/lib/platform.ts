/** Desktop platform facts available to the renderer without Node integration. */
export function isMacPlatform(): boolean {
  return typeof navigator !== "undefined" && /Mac/i.test(navigator.platform || navigator.userAgent);
}

export function isWindowsPlatform(): boolean {
  return typeof navigator !== "undefined" && /Win/i.test(navigator.platform || navigator.userAgent);
}

export function defaultDictationHotkey(): string {
  if (isMacPlatform()) return "RightCmd";
  if (isWindowsPlatform()) return "RightAlt";
  return "CommandOrControl+Shift+Space";
}

export function defaultDictationMode(): "hold" | "toggle" {
  return isMacPlatform() ? "hold" : "toggle";
}

export function supportsHoldMode(): boolean {
  return typeof navigator !== "undefined" && /Mac|Win/i.test(navigator.platform || navigator.userAgent);
}
