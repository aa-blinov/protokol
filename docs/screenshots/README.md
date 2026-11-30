# Screenshots

The images referenced from the README and from the landing page.

Every file here is taken from the current build by one script:

```bash
cd web && npm run shots
```

`web/e2e/shots.mjs` starts the sidecar on a free port with an empty
settings file, writes the invented history from `web/e2e/demo/sessions.json`
through the API, and drives the interface with Playwright against the
installed Google Chrome. The desktop viewport is 1280 by 900 at a device
scale factor of 2, and the phone viewport is 480 by 900 at the same scale.
`SHOTS_OUT` sends the files somewhere else, and `SHOTS_LANGUAGE` picks the
language of the window: `en` writes the files here, which the English page
shows, and `ru` writes a second set into `ru/`, which the Russian page shows.

```bash
cd web && SHOTS_LANGUAGE=en npm run shots
cd web && SHOTS_OUT=../docs/screenshots/ru npm run shots
```

| File | What it shows |
| --- | --- |
| `app-empty.png` | The first screen of a new profile: the onboarding, step 1 of 3, which explains the two ways of working — a hotkey for quick dictation, and recordings for meetings. |
| `app-empty-mobile.png` | The same screen at 480 pixels wide, where the cards stack and the page has no horizontal scroll. |
| `app-results.png` | The finished document: the summary with its mode chips, the cost of the call, the transcript with the speaker rail and the masked entities in their chips. |
| `app-diarization.png` | The transcript scrolled to the second speaker, with the turn label, the timecode and the entity chips in the running text. |
| `app-search.png` | The search field above the transcript filled with «график», with the matches in amber. |
| `app-settings.png` | The settings panel in the left rail, in place of the document, at the full page height. |
| `app-history.png` | The history row in rename mode: the name has become an input, with the focus ring on it. |
| `app-dark-results.png` | The same document in the dark theme. |
| `app-dark-settings.png` | The settings panel in the dark theme, at the full page height. |

| `app-review.png` | The same recording in two forms: the transcript with the personal data highlighted, and below it the masked text that leaves the machine, where a name is `[PERSON_1]` and the phone number is `[PHONE_1]`. |

The invented history the script writes through the API is
`web/e2e/demo/sessions.json`: one meeting about a credit line, with two
speakers, three tokens and two ready summaries. Every name, phone number and
amount in it is invented. The meeting does not exist, and the people in it are
not people.
