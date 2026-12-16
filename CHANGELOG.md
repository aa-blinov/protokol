# Changelog

All notable changes to protokol. Versions are ordered newest first.

<!--
  The format is Keep a Changelog. Each entry says what changed and why it
  was worth changing.

  The traps do not go here. They go in AGENTS.md, because the changelog is
  read by the people who use the software and the traps are read by whoever
  works on the code next.
-->

## [1.4.2] - 2026-12-16

### Fixed

- Mobile layout: the navigation is a sticky horizontal strip under the header instead of the end of a long page; History rows and Dictation selects no longer overflow at 320–390 px; the document toolbar scrolls away on narrow windows and search takes a full row; long vocabulary chips and folder names fit their cards.
- Settings index jumps leave section headings below the sticky header and keep the chosen section highlighted; metadata separators no longer wrap onto the start of a new line.
- Accessibility and contrast: the dictation overlay follows the active theme (8.45:1), accent links and the "New meeting" icon button have accessible contrast and names, and the mobile Review action bar no longer covers text.
- Long recordings show hours (31 ч 7 мин 1 с); Review's masked-value count matches its type breakdown; Ask source titles are left-aligned; dictation history badges are localized and timestamps drop seconds.
- Small fixes: spacing in the STT catalog warning, the update banner wording, and the stale privacy expectation in the UI audit.

## [1.4.1] - 2026-12-12

### Added

- Send the protocol by email (SMTP): a Settings section with an explicit check-then-save flow like S3, and a "By email" button in the document toolbar that asks for the recipient and sends the markdown protocol in the chosen kind. Verified end to end against a local SMTP sink.
- Classic Share button next to it: in the desktop app the protocol goes to a temp `.md` and the OS handoff (open / copy / mail), in a browser the Web Share API or a mailto draft. The masked kind stays masked on every path.

### Fixed

- Plain SMTP connections no longer demand TLS semantics, and the mail subject is composed without a raw Header object.

## [1.4.0] - 2026-12-11

### Added

- First-run wizard to the first result: download the local models with live speed and ETA, optionally connect an LLM (with a skip that says transcription works without it), then pick a file or try dictation; the first finished transcription advances the wizard to its closing step.
- History shows current tasks: the running transcription with stage, progress and cancel, plus queued files.
- `docs/VERIFICATION.md` — the exact commands behind every published quality claim (WER, PII F1, DER, tests), with the known limits stated plainly.

### Changed

- The interface library is `@monos/ui` 3.5.3 (pinned to a commit in `web/package-lock.json`); the build, types and the 81-check interface audit pass unchanged on it.
- Progress stages, model-download lines and summary label warnings are translated into the window's language; summaries and Ask answers now follow the interface language, while dictation keeps the spoken language.
- Meeting uploads default to a 10 GiB ceiling and are read in chunks with an early over-limit abort (the single-read form raised MemoryError at that limit).
- Copy follows the «С именами / Обезличенный» choice, export button labels no longer change width with the kind, and the document search takes a full row on narrow windows.

### Fixed

- Changing the UI language during a transcription no longer reloads the window and discards the run; the saved language applies on the next boot.
- A finished transcription no longer drags the person off the screen they moved to — a ready notice with an Open button waits instead.
- Product documents brought current with the code (upload ceiling, six summary modes, answer language, measured WER/PII/DER figures).

## [1.3.6] - 2026-12-11

### Fixed

- The Windows build now passes on a stock machine: npm 12's git-dependency refusal is answered in `web/.npmrc`, `verify.ps1` carries a UTF-8 BOM for PowerShell 5.1, and the PyInstaller probe in `build.ps1` no longer aborts the script on its own traceback.
- The Windows title bar overlay takes the canvas colour of the app's own theme instead of a mismatched slab keyed to the OS theme, and the bars pad for the caption buttons so nothing sits underneath them.

### Changed

- The theme switch moved from the top bar to the bottom-left corner.
- Dictation defaults to hold-to-talk on a single right-hand key: Right Alt on Windows, Right ⌘ on macOS (the Windows hold helper detects the real key edges, verified on Windows). Inserted dictation now ends with a space so the next word does not grow onto it.

## [1.3.5] - 2026-12-10

### Fixed

- Clicking an MCP client that is already connected no longer starts a second installation or makes the client buttons flicker.

## [1.3.4] - 2026-12-09

### Windows

- Added native hold-to-talk through the bundled sidecar and `pywin32`; Windows no longer falls back to toggle mode when a working helper is available.
- Replaced PowerShell `SendKeys` with native Ctrl+V delivery that waits for held modifiers and function keys, preserves the person's Ctrl, and refuses Paste Special shortcuts.
- File hand-off now rejects UNC and Windows device paths and keeps files queued until the renderer acknowledges them.
- The sidecar starts hidden with unbuffered UTF-8 output and telemetry disabled; Windows uses a themed title bar and an auto-hiding menu bar.
- Login items pass `--hidden`; Electron fuses disable Node-as-Node, inspection and unsigned ASAR loading.
- Builds smoke-test the sidecar before packaging, register Protokol in "Open with" without changing defaults, and lower sidecar priority with `BELOW_NORMAL_PRIORITY_CLASS`.
- Releases include SHA-256 checksums and Sigstore build attestations for unsigned installers.

## [1.3.3] - 2026-12-09

### Changed

- The product is named **Protokol** in the app, window, menu, tray, installer, reports,
  documentation and release metadata.
- The interface is English by default. Russian remains an explicit optional choice in
  Settings; the old `system` language value falls back to English.
- Windows 10/11 x64 is now a supported desktop target: `build.ps1` creates an NSIS
  installer and `verify.ps1` checks the bundled sidecar, models, masking and OpenAPI.
- The Python sidecar uses Windows file locks and Windows working-set diagnostics;
  decoded PCM files are cleaned up safely on every platform.
- Windows dictation uses `Ctrl+Shift+Space` as the default toggle shortcut and pastes
  through PowerShell. Hold-to-talk and macOS output muting remain macOS-only.
- Update checks select the asset for the running platform, and CI tests and builds the
  Windows app on a Windows runner.

## [1.3.2] - 2026-12-09

### Security and privacy

- “Ask” now re-masks saved transcripts, summaries, notes, titles, questions and glossary
  entries with the current PII layer before sending them to the model. Recordings made
  while masking was disabled can no longer leak when masking is enabled later.
- Re-masking preserves existing placeholder tokens and their reverse map instead of
  letting the NER model classify the inside of `[PERSON_1]`.
- Licence enforcement is enabled by default and centralised for every STT/LLM route,
  including “Ask”, dictation and live captions. Development can opt out with
  `PROTOKOL_LICENSING=0`.
- Dictation always uses the on-device recogniser, even when meeting files are configured
  for remote recognition.
- Audio is stored only after a successful analysis. Unreferenced recordings left by a
  crash are removed after an hour, and failed or cancelled analyses leave no raw file.
- Audio uploads are capped before they are read into memory (200 MB for meetings, 10 MB
  for live chunks, 25 MB for dictation), and decoded audio is capped at four hours.
- Long audio is decoded to a disk-backed memmap, STT chunking converts only the search
  window to float32, and diarization materialises one 10-second window at a time.
- History writes use an interprocess lock and revision token. Stale browser snapshots are
  refused and merged against newer MCP edits instead of silently overwriting them.
- Added an append-only audit trail for settings, licences, history saves, remote STT,
  LLM calls, S3 exports and MCP writes. It stores actions and numeric metadata only.

### Reliability and release

- STT and LLM now share a provider-neutral pipeline contract. LLM calls accept a typed
  `MaskedDocument`, so raw text cannot accidentally cross the provider boundary.
- OpenRouter-only `provider` and `reasoning` fields are no longer sent to strict generic
  OpenAI-compatible providers.
- Docker publishes both ports on loopback by default; the unauthenticated sidecar is no
  longer exposed to the LAN by a default `docker compose up`.
- CI now installs dependencies, runs the API tests, checks translations, builds the web
  app and audits production packages. The release workflow builds, verifies and publishes
  a signed/notarised macOS artefact from an Apple Silicon self-hosted runner.
- Signed/notarised builds can download and install updates through `electron-updater`;
  ad-hoc development builds keep the manual update link. The release publishes the
  `latest-mac.yml` feed required by the updater.

## [1.3.1] - 2026-12-01

### Added

- Speaker count can be corrected after analysis. “Изменить” next to the document’s
  speaker count reruns diarization over the saved audio without transcribing the words
  again, then redistributes the existing text between 1 and 10 voices. Names on the
  redistributed voices are reset, and existing summaries are kept but marked stale per
  mode until regenerated.

### Fixed

- The speaker editor preserves the saved audio key, so playback and future operations
  still find the recording after redistribution.
- Summarising prefers the document's current masked text over an older cache entry, so a
  corrected or redistributed transcript is the one sent to the model.
- Speaker redistribution no longer rewrites the whole history from a slow request, which
  could otherwise remove audio for recordings added while it ran.

## [1.3.0] - 2026-11-30

### Security and privacy

- Provider credentials now live in macOS Keychain, with an owner-only fallback file on
  other systems. The settings file keeps non-secret preferences only, and secrets are never
  returned to the renderer.
- The local HTTP MCP endpoint now requires the same per-launch token as the rest of the API.
  Navigation and permission handlers compare exact origins instead of string prefixes.
- The privacy claim on the home screen follows the actual recognition and masking settings.
  Remote recognition and disabling masking require explicit confirmation.
- “Ask” and summary actions now require a verified model key, not merely a stored one.
  A rejected key is marked invalid, the action is disabled, and Settings explains what to do.
- Added a privacy policy inside the app and a bundled privacy manifest. Screen/system-audio
  capture uses the macOS system picker instead of silently selecting a source.

### macOS and accessibility

- Settings open in a separate native window from Command-Comma and the application menu.
  The native menu follows the interface language and exposes Print, Find, Export and sidebar
  commands.
- File import no longer requires microphone or Accessibility permission. Permissions are
  requested when recording or dictation starts, and screen recording is reported separately.
- The `keymon` dictation helper now requests its own Accessibility grant, so holding the
  dictation key and auto-paste work after the permission is granted.
- Return no longer steals activation from focused controls; Find next/previous use Command-G.
  Escape closes only the topmost dialog, focus returns to its invoker, and view/stage/recording
  changes are announced to assistive technology.
- The reverse substitution map is separated from the outbound masked text. Exports can be
  chosen with names or masked, and print output no longer contains interactive controls.
- S3 has an explicit save action with dirty, saving, saved and error states.
- The 175% interface scale no longer overflows common desktop widths; reduced-motion and
  increased-contrast handling are completed.

### Reliability and release

- Electron was updated from the end-of-life 33.x line to 45.5.0.
- The web stack moved to Svelte 5, Vite 6, `@monos/ui` 3.4.0 and `@lucide/svelte`; the dependency audit is clean.
- Renderer and GPU crashes restore the main window without logging transcript content.
- Verification uses synthetic data in a private temporary profile and cleans up its browser
  and files. The release pipeline is prepared for Developer ID signing and notarization.

## [1.2.2] - 2026-11-30

### Added

- **Recognition can run at a remote service.** Settings grew «Распознавание речи»:
  `На этом Mac` (the GigaAM head, unchanged default) or `Удалённый сервис` — any
  OpenAI-compatible `/audio/transcriptions`, with its own address, key and model
  (`api/remote_stt.py`). Speakers are still separated here, on this machine, when the
  service returns word timings; a service that returns none gives one voice and says
  nothing it cannot know. «Проверить сервис» asks for the model catalogue and uploads no
  audio, because an upload is the thing the person has not agreed to yet. Live captions
  during a recording stay on this Mac: a stream of two-second pieces out of the room is
  not the same decision as one file. `allow_remote_stt: false` in the organisation policy
  removes the switch entirely. This is the one setting whose price is privacy, not
  money: the recording, names and all, leaves before any masking, because masking works
  on the text this step produces. The interface says exactly that in the section, on the
  review screen and on the document; `docs/PRODUCT.md` §7 lists it in the table of what
  goes out, and README and the site no longer promise that the recording never leaves.

- **Five ready-made speech services now come as a list.** «Распознавание речи» has «Сервис
  распознавания»: choosing one fills in its address and a model id, and both stay editable.
  OpenAI (`whisper-1`), Groq and Together AI (`whisper-large-v3`) share one
  OpenAI-compatible request, so they are addresses under one dialect; Deepgram (`nova-3`)
  takes the audio as the raw body with its settings in the query string; ElevenLabs
  (`scribe_v3`) wants its own header and parameter names. `api/remote_stt.py` keeps a
  profile per dialect (`PROVIDERS`) instead of one hardcoded request, and each profile says
  where that service puts its words and its sentence. A hand-typed address that matches
  none of them selects «Другой адрес» and speaks the OpenAI dialect. Added because the
  choice until now required knowing the address, the model id and the dialect by heart.
  Every service in the list was checked against its own documentation for three things at
  once: the endpoint answers, the request fields exist, and Russian is supported. Four
  candidates failed that check and are reachable only through «Другой адрес»: Mistral
  Voxtral transcribes eight languages and Russian is not among them, Fireworks'
  `/audio/transcriptions` is no longer in its documentation, and Yandex SpeechKit and
  AssemblyAI make the client upload to object storage and poll — a second address to trust
  and a second copy of the recording. If a service rejects the fields that ask for word
  times, the upload is repeated without them and the transcript arrives with one voice
  instead of an error. «Проверить сервис» also stopped failing on services that answer the
  catalogue in their own shape: ElevenLabs returns a bare array and Deepgram lists projects
  rather than models, and both now end in a sentence a person can act on instead of a 500.


### Changed

- **Settings save themselves; there is no save button.** A button at the bottom of a
  two-thousand-pixel page asks the person to remember a step they cannot see, and it sat
  after four sections that were not even inside the form. Now changing a field sends it:
  text fields when focus leaves, switches and lists at once, with «Сохраняем…»,
  «Сохранено» or the reason in the rail. The sections that write somewhere else — S3, the
  model catalogue, the licence file — keep their own buttons.
- **A recognition service without a key says so instead of doing nothing.** The server
  refuses to switch recognition to a remote service until a key exists, which was one
  sentence in a dialog while someone pressed Save. With autosave that refusal would look
  like a switch that snaps back: the address and the model are saved, the engine stays
  local, and the section says what is missing until the key arrives.
- **Settings are a rail and a page, not one long form.** Eleven sections in a single
  column meant every setting was behind a scroll past the seven before it, and the
  paragraph of links at the top stopped being a map three screens down. The section
  list is a rail now: it holds the search, sticks below the window's own bar, and marks
  the section on screen. Below 1024 px it folds back into a row above the form.
- **The save bar was in the middle of the page.** `</form>` closed right after it, so
  the last four sections — S3, models, diagnostics and the licence — were outside the
  form entirely and the bar looked like it belonged to whatever sat under it. Every
  section is inside the form and the bar is last.
- **The rail lists only the sections the page has.** «Лицензия» was in the list while its
  block renders only when licensing is on, which is off in the build by default: a rail
  entry that jumps nowhere is worse than no entry.
- **A long wait can be stopped.** Analysing a recording, writing a summary and asking a
  question all show a cancel button now, plus the seconds already spent; `api.ts` takes an
  `AbortSignal` and `isCancelled` keeps a cancellation from being reported as a broken
  connection. The summary card sticks to the top of the window and the same button sits in
  the compose panel, because the panel is at the bottom of a long document and a control
  that scrolls out of sight is not a control. Cancelling a summary stops the wait, not the
  bill: the provider may already be generating, and the card says so.
- **A summary mode says whether it is free.** Modes whose summary exists carry a tick and
  switch between finished texts without a request; a mode without a tick sends the text to
  the model again, and the hint beside the chips and the warning in the compose panel say
  so before the money is spent.
- **Settings can be navigated.** Eleven sections on one page grew a list of their names at
  the top (scrolls and moves the focus) and a save bar that sticks to the bottom of the
  window; the key is edited in the first section and saving used to be two thousand pixels
  below it.
- **«Спросить» without a model is a working button, not a dead one.** It stays focusable,
  gives its reason in a toast and opens the settings where the reason is fixed — a
  `disabled` button has no focus, so its `title` never reached the keyboard.

### Fixed

- **A history row opens where it is clicked.** The hover highlight covered the whole row
  and only the title did anything, so a click on the date read as "the app is broken". The
  row's padding, the date and the free space now open the meeting; buttons, the folder
  field and the context menu keep their own clicks, and the three copies of the open logic
  became one `openSession`.
- **Correcting a turn no longer loses the correction.** The editor used to close before the
  request and send the text afterwards: a failure left nothing to retry, and the same turn
  could be edited twice with the later answer winning at random. It now stays open, says
  «Сохраняем…», blocks a second edit, and shows the reason in place when the API refuses.

## [1.1.0] - 2026-11-30

### Added

- **The interface speaks English as well as Russian.** The language follows the system
  and can be pinned in Settings, next to the theme; the choice is saved at once and
  reloads the window, because the language is read before the first frame. The Russian
  string is the key and `web/src/lib/i18n/en.ts` is the map beside it, so a line nobody
  has translated shows Russian instead of a blank, and a new language is one more map.
- **The sidecar speaks the same language as the window.** The error text, the problem
  hints, the model titles, the sound-set names and the summary-mode labels are written by
  the API, so it is the API that translates them (`api/messages.py`, `api/messages_en.py`).
  The window names its language in `X-UI-Language`: `system` is `navigator.language`'s
  answer to give, and a sidecar guessing from the machine's locale would answer a Russian
  window in English.
- **The exported files follow the interface.** `.txt` and `.md` carry their headings, the
  speaker labels and the dates in the language on screen, and the dates are formatted for
  it: `en-GB`, because `en-US` reads the third of April as the fourth of March.
- **Every screenshot on the site opens whole.** The app is dense, and a card 360 px wide
  hides the turn labels the caption talks about; a click opens the picture over the page,
  Escape or the ground closes it, and the link is the file itself when the script does not
  run. The pictures themselves are now taken from the English interface
  (`SHOTS_LANGUAGE=en npm run shots`), since the page is in English.

### Fixed

- **`/` stopped reaching the search field.** The shortcut found the field by its
  `aria-label`, which is a translated string now; the selector is built from the
  dictionary.
- **A renamed speaker kept the words of the interface, not of the API.** The identity a
  rename compares against stays as the API wrote it; only what reaches the screen is
  translated.
- **Numbers, durations and the cost estimate were Russian in an English window.**
  `format.ts` groups digits, pluralises and names the units for the language on screen.

### Changed

- The prompts sent to the model stay Russian: they read Russian transcripts, and the
  safety prefix is not editable.

## [1.0.1] - 2026-11-30

### Fixed

- **The release files are named in Latin.** GitHub drops the Cyrillic part of an
  uploaded asset name, so the 1.0.0 download arrived as `-1.0.0-arm64.dmg` and the
  release page read like a broken upload. `build.artifactName` now names every build
  `protokol-<version>-<arch>.<ext>`. The application is still «Protokol».

### Changed

- Releases before 1.0.0 are gone from the repository, with their tags: the changelog
  below keeps the history and the code keeps it in git.

## [1.0.0] - 2026-11-30

First release the owner can hand to someone else without a list of caveats. The
number is about the promise, not the feature count: the privacy path is the whole
product, and this release is the first one where every exit from it is closed.

### Added

- **Diagnostics that name the cause.** `api/diagnostics.py` records a problem with
  its stage (`stt`, `masking`, `llm`, `storage`…), a hint and the run it belongs to,
  redacted on the way in and out, in a rotated JSON-lines file written 0600.
  «Показать проблемы» lists them; «Скопировать отчёт» gives support a text they can
  paste. The raw log tail is gone from the interface: it told the reader nothing and
  put whichever line came last at the centre of attention.
- **Own summary focuses** (`api/presets.py`, `presets.json`): name a focus, say what
  to pull out of the recording, preview every word that will be sent, save. Built-in
  focuses stay read-only, and a copy of one is editable. The body is appended to the
  safety prefix, never in place of it.
- **Correcting the transcript.** Every turn has «править»; the correction is rebuilt
  and masked again by `POST /api/retranscript`, so a name typed by hand is masked by
  the same rules as a name the model heard. A summary made earlier is not rewritten.
- **File queue:** drop several recordings, they wait their turn and run one at a time.
- **Interface scale** 85–175%, kept in the settings file (the port changes on every
  launch, so the browser's storage cannot hold it).
- **Dictation limit:** five minutes by default, `0` for none.
- **Hotkey conflict** is reported on the dictation screen instead of leaving a key
  that looks chosen and does nothing.
- **The window survives the engine:** when the sidecar stops, the app keeps the
  history and the open transcript, says what happened and offers a restart.
- **Whole-history export** as one `.md` or `.json`.
- **Live provider-address check** with a «локальный сервер / внешний сервис» badge.
- **Machine load and footprint** in the diagnostics block, and the sidecar runs a
  little lower (`nice 5`) so the window keeps its turn during a long file.
- **Sound sets for dictation:** seven pairs, sounds from the reference app, and a WAV
  of one's own for each cue.
- **Permissions step that cannot be skipped** in onboarding, with the theme following
  macOS by default.

### Changed

- A file the decoder refuses is explained in one sentence with the formats that work
  and the step that fixes the usual case, instead of the decoder's own words.

### Fixed

- Paths that carried personal data out: the export the policy forbids, the glossary
  entry that named a person, the erased record that could be restored without asking.
- A caption break inside an initial written with a full stop.
- Enter in the transcript search switched matches again.

## [0.4.2] - 2026-11-29

### Added

- **MCP without system Python:** `--mcp` flag in the bundled `sttshka-api` binary and `GET /api/mcp/config` returning the exact executable path for Claude Desktop / Cursor.
- **Built-in local LLM runner** (`api/local_llm_runner.py`): detects `llama-server`, downloads `Qwen2.5-3B-Instruct-Q4_K_M.gguf` into `models/llm/`, and starts/stops the local OpenAI-compatible server directly from Settings.
- **Update checker** (`GET /api/app/update`): checks GitHub Releases for newer versions and shows a non-intrusive update banner with a direct download link.
- **In-app Help guide** («Справка» in the left sidebar).

## [0.4.1] - 2026-11-29

### Added

- Dedicated **«Спросить»** screen in the left navigation sidebar with folder filtering, Q&A history, and clickable source links.
- **«Ближайшие встречи»** card on the Home screen powered by `.ics` calendar feeds, plus calendar URL configuration in Settings.

## [0.4.0] - 2026-11-29

### Added

- **Ask across meetings** (`POST /api/ask` + «Спросить по встречам» in History): BM25-ranked cross-meeting retrieval with numbered `[1]`, `[2]` source links, preserving PII masking when sending context to an external LLM and restoring names locally.
- **Local LLM support & auto-detection** (`GET /api/local-llm/probe` + «Найти локальную LLM» in Settings): keyless inference against local OpenAI-compatible servers (Ollama `:11434`, LM Studio `:1234`, llama.cpp/MLX `:8080`).
- **Call-end detection**: detects when Zoom / Teams / FaceTime / Webex / Discord / Telegram ends during a recording and offers a one-click prompt to stop and transcribe.
- **Inline speaker renaming & `.ics` calendar parser**: click any speaker label in the transcript to rename it across the recording, plus `GET /api/calendar/upcoming` for iCalendar events and attendees.
- **Local MCP server** (`POST /mcp` + `api/mcp_server.py` stdio): read-only JSON-RPC 2.0 tools (`list_folders`, `list_meetings`, `get_meeting`, `get_transcript`, `search_meetings`, `ask_meetings`, `upcoming_meetings`).

## [0.3.2] - 2026-11-29

### Changed

- Replaced native `<input type="number">` fields (participants count and retention days in Settings) with `@monos/ui` `NumberField` with themed `−`/`+` steppers and underline styling.
- Enabled Gruvbox dark theme by default (both backend and frontend pre-paint) with seamless toggling to light mode.
- Integrated macOS `hiddenInset` titlebar (`trafficLightPosition`) with draggable `TopBar` styling in the desktop app.

## [0.3.1] - 2026-11-29

### Added

- Real-time live meeting transcription (`POST /api/transcribe/live`) emitting ~6 s chunks during recording with a collapsible «Живая расшифровка» feed in the recording bar (#16).

### Changed

- Replaced deprecated `ScriptProcessorNode` with an `AudioWorkletProcessor` (`pcm-capture-processor`) with `ScriptProcessorNode` fallback in the meeting recorder (#18).
- Split `Diarizer` ONNX locks (`_vad_lock` and `_emb_lock`) and released locks before clustering; switched `Stt._decode_samples` to streaming `bytearray` accumulation without `np.concatenate` peak memory duplication (#17).
- Updated Playwright E2E selectors in `web/e2e/run.mjs` for `@monos/ui` components.

## [0.3.0] - 2026-11-29

### Added

- Svelte 4 + `@monos/ui 3.0.0` UI with Gruvbox light/dark theme persisted on disk, warm-yellow navigation sidebar (`Главная`, `История`, `Настройки`), and custom themed `AudioPlayer` with click-to-seek on transcript timestamps and call notes.
- `tl.dv`-style live meeting recording: microphone + macOS system audio (`loopback`) into stereo channels (`Вы` / `Собеседник`), microphone device selector, optional local-mic diarization, `IndexedDB` crash recovery, timestamped notes, macOS Tray controls, and call auto-detection.
- Lossless `WAV → FLAC` archival audio storage (`GET /api/audio/{cache_key}`) with automatic cleanup on deletion.
- Dedicated **История** screen with full-text & title search, status filters, sorting, inline renaming, persistent folders (`/api/folders`), and Trash with restore/permanent delete.
- Optional LLM workflow: local transcription («Оригинал встречи») works out of the box without an API key; 6 summarization presets (`decisions`, `summary`, `agreements`, `protocol`, `followup`, `interview`), storage retention presets, and an optional NER/PII masking toggle (`MASK_PII`).
- S3 backup integration (`/api/s3`, `/api/s3/test`, `/api/s3/upload`) with AWS SigV4.
- Markdown (`.md`) report export alongside `.txt`, and `/` keyboard shortcut to focus transcript search.
- Rule recognizer for 20-digit Russian bank accounts (`р/с`, `к/с`, `л/с`, `расчётный/корреспондентский счёт`).
- Electron hardening: `requestSingleInstanceLock`, `will-navigate`/`setWindowOpenHandler` protection, and macOS `activate` window lifecycle.

### Changed

- Licensing enforcement is disabled by default (`PROTOKOL_LICENSING=1` to enable); licensing code and `tools/license_tool.py` are preserved.

### Fixed

- Partial NER spans on spoken passport numbers (`Серия 4508 номер 123456`) now have their uncovered digits completed by `fill_gaps` without masking the word `номер`, and commas/colons before `номер` are supported.
- Corrected Tailwind `translate-y` utility typos in the transcript search input and button component, and fixed Russian pluralization for masked entity counts.
- Updated model size note in `api/Dockerfile` (`~0.7 GB`).

## 0.2.0 — 2026-10

### Added

- Optional speaker diarization toggle and participant count hint (`1–10`) in the upload screen.
- On-first-run model download manager (`api/model_store.py`) so the desktop bundle stays small without baked-in weights.
- Speaker order alignment across segmentation windows (`diarization._stitch`) using CAM++ embeddings.

## 0.1.0 — 2026

### Added

- The first release. What it does, in one paragraph, and what a user can
  do with it that they could not do before.
