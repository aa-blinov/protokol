"""Getting a check to the screen it is about.

Three clicks stand between a fresh browser profile and the app. The onboarding is
shown until `protokol.onboarded` is in localStorage, and localStorage is scoped
to the host *and the port*; `desktop/verify.sh` picks a free port on every run, so
every run is a profile that has never seen the flag. Behind it the window opens
on the home screen, which carries neither the history rail, nor a document, nor
the search field.

Four checks looked for those on whatever screen happened to be there and reported
a defect that was not there. They now do what a person does: skip the onboarding,
open «История», open the first recording.
"""

from __future__ import annotations

import time

SEEN = """
(() => {
  try {
    localStorage.setItem('protokol.onboarded', '1');
    location.reload();
    return true;
  } catch (error) {
    return false;
  }
})()
"""

# The words the app itself uses, in both languages: the checks are not tied to one.
OPEN_HISTORY = """
(() => {
  const button = Array.from(document.querySelectorAll('nav button'))
    .find((item) => /История|History/.test(item.textContent || ''));
  if (!button) return false;
  button.click();
  return true;
})()
"""

OPEN_FIRST = """
(() => {
  const row = Array.from(document.querySelectorAll('li')).find((item) => item.querySelector('button'));
  const target = row && row.querySelector('button');
  if (!target) return false;
  target.click();
  return true;
})()
"""


def dismiss_onboarding(tab, wait: float = 4.0) -> bool:
    """Mark the onboarding as seen and load the app again."""
    stored = bool(tab.js(SEEN))
    time.sleep(wait)
    return stored


def _until(tab, expression: str, seconds: float = 20.0) -> bool:
    for _ in range(int(seconds * 2)):
        if tab.js(expression):
            return True
        time.sleep(0.5)
    return False


DOCUMENT = "Boolean(document.querySelector('article'))"


def open_first_recording(tab) -> bool:
    """Open «История» and the first row in it: a document on screen.

    True when a document is there afterwards -- every check below measures parts
    of one, and a check that measures nothing must say so instead of reporting
    that everything is in order.
    """
    if not tab.js(DOCUMENT):
        if not _until(tab, "Boolean(document.querySelector('nav button'))"):
            return False
        if not tab.js(OPEN_HISTORY):
            return False
        if not _until(
            tab,
            "Boolean(Array.from(document.querySelectorAll('li')).find((item) => item.querySelector('button')))",
        ):
            return False
        if not tab.js(OPEN_FIRST):
            return False
    return _until(tab, DOCUMENT, 30.0)
