/** Two languages, one dictionary, and a fallback that never breaks a screen.
 *
 * The Russian text in the components is the key. A string that has no translation is
 * rendered as it is, so a screen nobody has translated yet shows Russian instead of a
 * blank or an identifier like `settings.title`, and adding a language is adding a map.
 *
 * The language is chosen once, before the first render (`bootLocale`), and a change in the
 * settings reloads the window: a reactive lookup in every expression would buy a
 * re-render that happens perhaps twice in the life of an install.
 *
 * The resolved language also goes to the API as `X-UI-Language` (`lib/ui-language.ts`),
 * because the sidecar writes the error text and the problem hints itself.
 */

import { get, writable } from "svelte/store";
import { getSettings } from "../../api";
import { setUiLanguage } from "../ui-language";
import { EN } from "./en";

export type Locale = "ru" | "en";

/** Which language the interface is speaking right now. */
export const locale = writable<Locale>("ru");

const DICTIONARIES: Record<Locale, Record<string, string>> = { ru: {}, en: EN };

/** The machine's language, when the settings say `system`. */
export function systemLocale(language?: string): Locale {
  const raw = language ?? (typeof navigator === "undefined" ? "ru" : navigator.language);
  return String(raw || "").toLowerCase().startsWith("ru") ? "ru" : "en";
}

/** `system`, `ru` or `en` from the settings file, resolved against the machine. */
export function resolveLocale(setting: string | undefined | null): Locale {
  if (setting === "ru" || setting === "en") return setting;
  return systemLocale();
}

function interpolate(text: string, vars?: Record<string, string | number>): string {
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (whole, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : whole,
  );
}

function lookup(language: Locale, ru: string, vars?: Record<string, string | number>): string {
  const table = DICTIONARIES[language];
  return interpolate((table && table[ru]) || ru, vars);
}

/** The string in the language that is on, with `{name}` filled in. */
export function t(ru: string, vars?: Record<string, string | number>): string {
  return lookup(get(locale), ru, vars);
}

/** `1 запись`, `3 записи`, `5 записей` — or `1 record`, `3 records`. */
export function tn(n: number, ru: [string, string, string], en: [string, string]): string {
  if (get(locale) !== "ru") return n === 1 ? en[0] : en[1];
  const tens = Math.abs(n) % 100;
  const ones = Math.abs(n) % 10;
  if (tens >= 11 && tens <= 14) return ru[2];
  if (ones === 1) return ru[0];
  if (ones >= 2 && ones <= 4) return ru[1];
  return ru[2];
}

/**
 * Read the choice before the first render, so the window does not paint one language and
 * then jump to the other. A failed request keeps the machine's language: the interface
 * works without the settings file.
 */
export async function bootLocale(): Promise<Locale> {
  let setting: string | undefined;
  try {
    setting = (await getSettings()).ui_language;
  } catch {
    setting = undefined;
  }
  const resolved = resolveLocale(setting);
  locale.set(resolved);
  setUiLanguage(resolved);
  if (typeof document !== "undefined") document.documentElement.lang = resolved;
  return resolved;
}
