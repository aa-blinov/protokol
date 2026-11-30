/** The language the window is speaking, so the sidecar can answer in the same one.
 *
 *  `system` is this window's answer to give: it reads `navigator.language`, the sidecar
 *  would be guessing from the machine's locale. It is sent as a header on every request
 *  (`lib/token.ts`) and set once at boot (`lib/i18n/index.ts`), which is why it lives
 *  here rather than in the store: `api.ts` needs it, and `i18n` imports `api.ts`.
 */

let speaking = "";

/** Remember the resolved language: `ru` or `en`. */
export function setUiLanguage(language: string): void {
  speaking = language;
}

/** The language for the `X-UI-Language` header, empty before the first boot. */
export function uiLanguage(): string {
  return speaking;
}
