/** The token the desktop shell hands the page, so only this window can call the API.
 *
 *  The sidecar listens on 127.0.0.1, which every process on the machine can reach
 *  and, through DNS rebinding, a web page can too. The shell puts the token in the
 *  address of the window it opens; the page keeps it for the session and sends it
 *  on every request. Without the shell (a dev server, the browser checks) no token
 *  is set and the API does not ask for one.
 */

import { uiLanguage } from "./ui-language";

const KEY = "protokol.api-token";
let cached: string | null = null;

/** The token for this window, read once and removed from the address bar. */
export function apiToken(): string {
  if (cached !== null) return cached;
  let fromUrl = "";
  try {
    fromUrl = new URLSearchParams(window.location.search).get("token") ?? "";
  } catch {
    fromUrl = "";
  }
  if (fromUrl) {
    try {
      sessionStorage.setItem(KEY, fromUrl);
    } catch {
      /* private mode: the token lives in memory only */
    }
    const url = new URL(window.location.href);
    url.searchParams.delete("token");
    window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
    cached = fromUrl;
    return cached;
  }
  try {
    cached = sessionStorage.getItem(KEY) ?? "";
  } catch {
    cached = "";
  }
  return cached;
}

/** `init` for `fetch`, with the token and the window's language attached.
 *
 *  The language goes on every request because the API writes the error text and the
 *  problem hints itself, and it should write them in the language the window shows.
 *  A request without either header is still sent: the API does not ask for a token
 *  outside the shell, and it falls back to Russian for the words.
 */
export function withToken(init?: RequestInit): RequestInit {
  const token = apiToken();
  const language = uiLanguage();
  if (!token && !language) return init ?? {};
  const headers = new Headers(init?.headers);
  if (token) headers.set("X-Protokol-Token", token);
  if (language) headers.set("X-UI-Language", language);
  return { ...init, headers };
}
