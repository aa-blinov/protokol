/** The token the desktop shell hands the page, so only this window can call the API.
 *
 *  The sidecar listens on 127.0.0.1, which every process on the machine can reach
 *  and, through DNS rebinding, a web page can too. The shell puts the token in the
 *  address of the window it opens; the page keeps it for the session and sends it
 *  on every request. Without the shell (a dev server, the browser checks) no token
 *  is set and the API does not ask for one.
 */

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

/** `init` for `fetch`, with the token attached when this window has one. */
export function withToken(init?: RequestInit): RequestInit {
  const token = apiToken();
  if (!token) return init ?? {};
  const headers = new Headers(init?.headers);
  headers.set("X-Protokol-Token", token);
  return { ...init, headers };
}
