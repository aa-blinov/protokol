/** What a screen reader hears, and where the keyboard lands after a dialog.
 *
 * One polite live region for the whole window (`App.svelte` renders it). Several regions
 * talking over each other read as noise, so everything that changes on its own — a view,
 * an analysis stage, a recording that started — goes through `announce`, and only the
 * changes a person did not cause themselves are worth announcing.
 */

import { writable } from "svelte/store";

export const announcement = writable("");

let clearTimer: ReturnType<typeof setTimeout> | null = null;

/** Says one sentence in the live region. The same sentence twice is still read twice:
 *  the region is emptied first, because an unchanged text node is not an update. */
export function announce(message: string) {
  if (!message) return;
  announcement.set("");
  if (clearTimer) clearTimeout(clearTimer);
  setTimeout(() => announcement.set(message), 60);
  // Emptied again later, so a reader that lands on the region by hand does not find an
  // old sentence there.
  clearTimer = setTimeout(() => announcement.set(""), 7000);
}

/** Remembers which control opened something, and gives the keyboard back to it.
 *
 *  A dialog that closes leaves the focus on `body`, and the next Tab starts from the top
 *  of the window — the person loses their place exactly when they finished a step. */
export function rememberFocus(): () => void {
  const invoker = typeof document === "undefined" ? null : (document.activeElement as HTMLElement | null);
  return () => {
    if (!invoker || invoker === document.body) return;
    // The invoker can be gone (a row deleted, a section re-rendered): nothing to give back.
    if (!invoker.isConnected) return;
    setTimeout(() => invoker.focus({ preventScroll: true }), 0);
  };
}

/** Whether a modal dialog is on screen. The window-level Escape handler steps aside for
 *  it: the topmost layer is the one Escape closes, never the page behind it. */
export function modalOpen(): boolean {
  if (typeof document === "undefined") return false;
  return Boolean(
    document.querySelector('dialog[open], [role="dialog"][aria-modal="true"], [role="alertdialog"]'),
  );
}

/** Puts the keyboard on the first heading of a region, without scrolling the page. */
export function focusHeading(root: ParentNode | null | undefined, selector = "h1, h2") {
  const heading = root?.querySelector<HTMLElement>(selector);
  if (!heading) return;
  if (!heading.hasAttribute("tabindex")) heading.tabIndex = -1;
  heading.focus({ preventScroll: true });
}
