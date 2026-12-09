/** Desktop platform facts available to the renderer without Node integration. */
export function isMacPlatform(): boolean {
  return typeof navigator !== "undefined" && /Mac/i.test(navigator.platform || navigator.userAgent);
}

export function defaultDictationHotkey(): string {
  return isMacPlatform() ? "RightCmd" : "CommandOrControl+Shift+Space";
}

export function defaultDictationMode(): "hold" | "toggle" {
  return isMacPlatform() ? "hold" : "toggle";
}

export function supportsHoldMode(): boolean {
  return typeof navigator !== "undefined" && /Mac|Win/i.test(navigator.platform || navigator.userAgent);
}
