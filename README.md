# Protokol

Transcribe a meeting recording on your own machine, mask the personal data in the transcript, and send only the tokenized text to a language model. The reply comes back with the names restored locally, and the original recording never leaves the computer — unless you switch recognition to a remote service, which says what that means before it does it.

![The finished result: a transcript with highlighted entities, the summary and the masked text](docs/screenshots/app-results.png)

| What the model receives | What stays on the computer |
| --- | --- |
| ![Masked text with placeholders](docs/screenshots/app-review.png) | ![The original transcript with highlighted personal data](docs/screenshots/app-diarization.png) |

[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**Download:** macOS and Windows builds are on the [releases page](https://github.com/aa-blinov/protokol/releases/latest). The app runs without a licence for 14 days from the first launch. See [docs/INSTALL.md](docs/INSTALL.md) for SmartScreen/Gatekeeper notes, SHA-256 checksums and build attestations.

Product documentation: [docs/PRODUCT.md](docs/PRODUCT.md). Verify the claims yourself: [docs/VERIFICATION.md](docs/VERIFICATION.md). For administrators: [docs/ADMIN.md](docs/ADMIN.md). Issuing licences: [docs/LICENSING.md](docs/LICENSING.md). Commercial release gates: [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md).

---

## Quick start

The DMG carries the interface and the sidecar; the models are downloaded on the first
launch from sources pinned by commit, 696 MiB once, into the app's own folder — every file
checked against its size and its SHA-256 before it is used. A build from source can fetch
them before the first run instead:

```bash
./download_models.sh      # the ONNX models, about 0.7 GB, once
./desktop/build.sh        # macOS or Linux; the target follows the platform
./desktop/verify.sh       # the bundle, the models and a real inference
```

On Windows, use PowerShell:

```powershell
./desktop/build.ps1       # NSIS x64 installer
./desktop/verify.ps1      # the bundle, the models and a real inference
```

| Platform | Command | Artefact |
| --- | --- | --- |
| macOS 13 or newer, Apple Silicon | `./desktop/build.sh --mac` | `protokol-<version>-arm64.dmg` and `.zip` |
| Windows 10/11 x64 | `./desktop/build.ps1` | `protokol-<version>-x64.exe` |
| Linux | `./desktop/build.sh --linux` | `AppImage` and `.deb` |

Linux packages are built from source; the release page currently hosts macOS and Windows artefacts.

Nothing is cross-compiled. Each bundle is built on its own platform, because PyInstaller and `onnxruntime` produce a binary only for the machine that builds them.

Docker, for development on any machine:

```bash
./download_models.sh
docker compose up --build
```

The interface is on http://localhost:3000 and the API on http://localhost:8000/docs. Both
published ports bind to `127.0.0.1` by default because the sidecar has no user authentication.
For a hosted deployment, put an authenticated reverse proxy in front and set `API_BIND` /
`WEB_BIND` explicitly; do not expose the sidecar directly.

The app runs without a licence for 14 days from the first launch. After that it needs a signed licence file, installed in Settings.

## What it does

- **Transcribe on the CPU, locally.** The audio is decoded in process and recognised by GigaAM v3 (ONNX, int8). There is no limit on the length of a recording: a 75-minute file, 137 MB, was recognised in 1 minute 25 seconds. Nineteen speech models can be swapped in from the on-device catalogue — GigaAM, Whisper, NeMo, Vosk — and a model that writes dictated digits as words is marked as such, because a spoken phone number would then reach the provider unmasked.
- **Choose where recognition runs.** “On this computer”, the default, keeps the audio here. «Удалённый сервис» sends it to one of the services whose address and model are filled in for you — OpenAI, Groq, Together AI, Deepgram, ElevenLabs Scribe (all of them take Russian) — or to any compatible address of your own. That is the only setting whose price is privacy: the file leaves before masking, and the app says so in the section, on the review screen and on the document.
- **Mask personal data before anything is sent.** Names, phones, passports, tax and insurance numbers, cards, addresses and access tokens become tokens such as `[PERSON_1]` and `[PHONE_1]`.
- **Split a recording by speaker.** Turns carry a speaker label and a timecode. The labels are relative: the app never tells you who spoke.
- **Read what the model will get, and what it costs.** The whole masked text and a cost estimate are on screen before the request, and a transcript with no summary is a legitimate outcome.
- **Summarise in six built-in modes, in a mode of your own, or with your own requirements.** Decisions and tasks, a short retelling, agreements, a formal protocol, a follow-up letter, an interview breakdown. Your own mode is a name and a description of what to pull out; «Показать, что уйдёт» shows every word that will be sent, the uneditable safety rules included. Personal data named in a requirement is masked as well, and a requirement that names data this recording does not hold is refused instead of guessed at.
- **Run the summary again without listening again.** A second mode costs one model call and no transcription: 0.025 s against 1.29 s on the same file.
- **Correct the transcript.** Recognition gets names and numbers wrong; every turn has «править», and the corrected text is masked again by the same rules, so a name typed by hand still reaches the provider as a token. A summary made earlier is never rewritten behind your back.
- **Keep a history on this machine.** Up to 50 recordings in a file next to the settings, with search by name, rename, delete, and a whole-archive export as one `.md` or `.json`.
- **Queue several files.** Drop them all; they wait their turn and are processed one at a time, with a progress line and a cancel.
- **Dictate into any application.** Hold a hotkey, speak, let go: the text is pasted at the cursor. Seven sound sets or your own WAV for the start and stop cues, quiet hours when they stay silent, a chosen microphone, and a limit — five minutes by default, because a key held under a palm records the room. If another application owns the hotkey, the dictation screen says so instead of showing a key that does nothing.
- **Ask across meetings.** «Спросить» answers over the whole history with numbered sources; the context is masked like everything else.
- **Run a model on this machine.** Ollama, LM Studio and llama.cpp are found on their usual ports, and a built-in `llama-server` can be started from Settings with a downloaded GGUF. No key, and nothing leaves the computer.
- **Connect an agent.** The bundle carries an MCP server (`protokol-api --mcp`): read-only tools over the same history, for Claude Desktop, Cursor and the like.
- **Calendar and upcoming calls.** An `.ics` feed puts the next meetings on the home screen and suggests attendee names.
- **Record the meeting.** The microphone and the system audio are captured together, so a
  call is recorded without a bot joining it; a call detected starting or ending offers to
  begin or stop. Captions appear while it runs, split into sentences, and the recording is
  analysed when it stops.
- **Export the result.** Copy the transcript or the reply, download `.txt` or `.md`, or print to PDF.
- **Search inside a transcript.** Matches are highlighted and Enter steps through them.
- **Light and dark themes, and an interface scale** from 85% to 175% for a display further away.
- **English by default, Russian optional.** The interface starts in English and can be switched to Russian in Settings: the labels, the API's own errors, the problem hints and the exported files all follow the selected language. The English lives in `web/src/lib/i18n/en.ts` (keyed by the Russian string) and in `api/messages.py` for what the sidecar writes. The prompts sent to the model stay Russian: they work on Russian transcripts.
- **Diagnostics that name the cause.** «Показать проблемы» lists what failed, in which stage, and what to do about it; «Скопировать отчёт» gives support a text with keys and URLs redacted. A raw log tail is deliberately not shown.
- **The window survives the engine.** If the sidecar stops, the history and the open transcript stay on screen with a restart button.
- **An update checker** that reads this repository's releases. Signed/notarised builds also
  download updates automatically and ask before installing them; ad-hoc builds keep the manual link.
- **An append-only audit trail** for settings, licences, history, remote STT, LLM calls, S3
  exports and MCP writes. It records actions and numeric metadata, never transcript content or keys.

## Screenshots

| The empty state | The result |
| :---: | :---: |
| ![The empty state explains what happens to the data](docs/screenshots/app-empty.png) | ![A document with a summary and collapsible sections](docs/screenshots/app-results.png) |

| A meeting with several speakers | Search inside the transcript |
| :---: | :---: |
| ![Turns with speaker labels and timecodes](docs/screenshots/app-diarization.png) | ![Matches highlighted in the transcript](docs/screenshots/app-search.png) |

| The settings panel | The history |
| :---: | :---: |
| ![The provider and the state of the key](docs/screenshots/app-settings.png) | ![Renaming a session in the history](docs/screenshots/app-history.png) |

![The same document in the dark theme](docs/screenshots/app-dark-results.png)

![The empty state on a 375 px screen](docs/screenshots/app-empty-mobile.png)

The screenshots are taken from the current build by `npm --prefix web run shots`. The meeting in them is invented: the names, the phone number, the passport and the address are made up.

## How it works

```
recording -> decode -> transcript -> speakers -> mask -> provider -> restore
             local     local, CPU    local      local    one call    local
```

The desktop app is one process tree. An Electron window loads a page from a Python sidecar that listens on `127.0.0.1`; the sidecar serves the built web interface and the API from the same origin, so there is no proxy and no CORS. Under Docker the same sidecar sits behind nginx, with the interface in a container of its own.

The recording is decoded to 16 kHz mono by PyAV, whose wheel carries the FFmpeg libraries, so the app needs no `ffmpeg` on the machine. GigaAM v3 recognises the speech in chunks of at most 20 seconds, each cut at the quietest frame near the limit so a cut rarely lands inside a word. Speaker turns come from pyannote segmentation plus a CAM++ voice embedding, grouped by cosine clustering. Both diarization models are optional: without them the app still transcribes, it just cannot name the turns. The recognising model itself can be swapped from the catalogue, in which case the chosen one is loaded and chunked the same way; the default stays GigaAM v3 because its `e2e` head writes a dictated number as digits, which is what makes the masking rules able to see it.

Masking has two layers. A ruBERT PII model finds the entities that depend on meaning, in windows of 512 tokens that overlap by 128, with a confidence threshold of 0.3. A rule layer covers the identifiers whose format can be checked mechanically: the tax id, the social insurance number, a card number by the Luhn algorithm, the passport, the phone, the insurance policy number, one-time codes and access tokens. The rule layer only fills the gaps the model left, because a rule that argues with the model costs accuracy on the cases the model already gets right.

A person is one token whatever the case. "Ольга Николаевна", "Ольги Николаевны Смирновой" and "Ольге Николаевне" all become `[PERSON_1]`, and the reply is restored with the case the model asks for, using the Russian morphology dictionaries.

Only masked text reaches the provider. The model returns a protocol in which the tokens are still there, the tokens are replaced by the original values on the machine, and the restored text is never sent anywhere.

The pipeline is split in two on purpose. Transcription takes about 30 s for a 20-minute recording and costs nothing, because nothing leaves the machine. The summary is one call to the provider and it costs money. `/api/analyse` produces the transcript, the speakers and the masked text; `/api/summarize` produces the summary over an already analysed recording, so a second mode costs one call and no transcription. The analysed transcript is cached under a digest of the audio bytes, the file format, the model directory and a pipeline version, and the cache holds the eight most recent recordings.

## Configuration

Non-secret settings live in one file next to the settings, `.env` by default, or the file `PROTOKOL_ENV_FILE` points at (`STTSHKA_ENV_FILE` is still read as the old name). The settings panel writes that file directly, so a change works without a restart. Provider credentials are stored in macOS Keychain on macOS and in an owner-only `secrets.json` fallback on other systems; they are never returned to the interface or bundled into the app.

| Variable | Default | What it does |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | none | The provider key. A value already in the environment wins over the file. |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | The provider address. Any service with an OpenAI-compatible API works. |
| `LLM_MODEL` | `deepseek/deepseek-v4.1-flash` | The model that writes the summary. |
| `LLM_PRESET` | `decisions` | The default summary mode. |
| `LLM_EXTRA` | none | Extra requirements for the summary. |
| `LLM_PROVIDER_KEYS` | none | The keys of several providers, as one JSON object keyed by address. |
| `LLM_DATA_COLLECTION` | `deny` | OpenRouter-only: what the provider may do with the prompt. `deny` keeps requests away from providers that store prompts or train on them. |
| `LLM_ZDR` | `0` | OpenRouter-only: `1` allows only endpoints with a zero data retention policy. Some models have none, and the request then fails. |
| `LLM_REASONING_EFFORT` | none | OpenRouter-only: how hard the model reasons: `low`, `medium` or `high`. Generic OpenAI-compatible endpoints do not receive these extension fields. |
| `INFERENCE_THREADS` | `4` | The ONNX Runtime threads. |
| `USE_COREML` | `0` | The CoreML execution provider on Apple Silicon. Off, because it measured slower on these models. |
| `MODELS_DIR` | `models/` beside `api/` | Where the ONNX models are. |
| `WEB_DIST_DIR` | `web/dist` | The built interface the sidecar serves. |
| `RETENTION_DAYS` | `0` | How many days of history to keep. `0` keeps everything. |
| `PROTOKOL_POLICY_FILE` | `/Library/Application Support/Protokol/policy.json` | The organisation's policy file. |
| `HOST`, `PORT` | `127.0.0.1`, `8000` | The address the sidecar listens on. |
| `PROTOKOL_API_TOKEN` | none | When set, every `/api` call must carry it in `X-Protokol-Token`. The desktop shell generates one per launch and hands it to the window. |
| `PROTOKOL_NICE` | `0` | `1` runs the sidecar at a lower priority, so the window keeps its turn while a long file pins a core. The shell sets it. |
| `UI_TEXT_SCALE` | `1` | The interface scale, 0.85 to 1.75. Written by the settings panel. |
| `UI_LANGUAGE` | `en` | `en` by default, or `ru`. Written by the settings panel; the window also names its resolved language in `X-UI-Language` on every call. |
| `DICTATION_HOTKEY` | `RightCmd` on macOS, `RightAlt` on Windows, `CommandOrControl+Shift+Space` elsewhere | The dictation key. |
| `DICTATION_MAX_SECONDS` | `300` | A dictation stops itself after this long. `0` is no limit. |
| `PROTOKOL_LICENSING` | `1` | Enforce the 14-day trial and signed licence. Set `0` only for development. |
| `PROTOKOL_MAX_AUDIO_MB` | `10240` (10 GiB) | Maximum meeting upload read into memory. |
| `PROTOKOL_MAX_LIVE_CHUNK_MB` | `10` | Maximum live-caption chunk. |
| `PROTOKOL_MAX_DICTATION_MB` | `25` | Maximum dictation upload. |
| `PROTOKOL_MAX_AUDIO_SECONDS` | `14400` | Maximum decoded recording length (four hours). |

An administrator can fix the rules of the machine with one JSON file, read at start and applied after a restart. A key that is left out is not enforced, and a bad value is reported in the interface and skipped rather than stopping the app.

| Key | What it does |
| --- | --- |
| `base_url` | Fixes the provider address; the interface cannot change it. |
| `lock_settings` | Locks every setting in the interface. |
| `retention_days` | Deletes recordings older than that, with their transcripts. |
| `allow_export` | `false` hides the `.txt` export, the print and the copy buttons. |
| `zdr` | `true` allows only providers with a zero data retention policy. |
| `data_collection` | `deny` or `allow`, the same switch as `LLM_DATA_COLLECTION`. |

The example file is [docs/policy.example.json](docs/policy.example.json), and the guide for administrators is [docs/ADMIN.md](docs/ADMIN.md). The interface is English by default; Russian can be selected in Settings.

## Development

```bash
./download_models.sh                       # the ONNX models, about 0.7 GB, once
cd api && python3.12 -m venv .venv         # not bare python3: on macOS that is Xcode's 3.9 or 3.10
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install pytest               # for the tests; requirements.txt does not carry it
.venv/bin/python -m pytest tests -q        # no network and no model files
cd ../web && npm install && npm run dev    # the interface on :3000, /api is proxied
cd ../web && npm run build                 # the interface the desktop app ships
cd ../desktop && STTSHKA_PYTHON=python3 npx electron .
./desktop/build.sh && ./desktop/verify.sh  # the bundle, then the check that runs on it
```

Python 3.11 or newer, Node 18 or newer. The browser checks need Google Chrome and a recording:

```bash
cd web && E2E_AUDIO=/path/to/call.wav npm run e2e
cd web && SHOTS_LANGUAGE=en npm run shots  # docs/screenshots/, the English window
cd web && SHOTS_OUT=../docs/screenshots/ru npm run shots  # the Russian window
```

The external PII-Bench set is not in the repository. Fetch the two parquet files from the `data` folder of `hivetrace/pii-bench` into one directory, install `pyarrow`, and run:

```bash
api/.venv/bin/python benchmarks/run_pii_bench_ru.py <folder with the parquet files>
```

| Path | What it holds |
| --- | --- |
| `api/main.py` | The FastAPI app and every route. |
| `api/stt.py` | Audio decoding and speech recognition. |
| `api/diarization.py` | Speaker turns: segmentation, embeddings, clustering. |
| `api/ner.py` | The PII model and the windowing it runs in. |
| `api/rules.py` | The deterministic recognizers for identifiers. |
| `api/masking.py` | The tokens, the reverse map and the requirement binding. |
| `api/names.py` | Russian person names: one person, one token. |
| `api/llm.py` | The provider client, the prompts and the cost estimate. |
| `api/pipeline.py` | The provider-neutral STT/mask/LLM contract and orchestrator. |
| `api/pii.py` | The shared local PII service used by the standalone MCP server. |
| `api/settings.py` | The key, the model and the address. |
| `api/policy.py` | The organisation's policy file. |
| `api/licensing.py`, `api/ed25519.py` | The trial and the licence signature. |
| `api/analysis_cache.py` | The eight cached analyses and the digest that keys them. |
| `api/diagnostics.py` | Problems with a stage and a hint, the redacted log file, the report, the machine figures. |
| `api/presets.py` | The person's own summary modes, in `presets.json` beside the settings. |
| `api/dialogue.py` | Speaker turns joined into the labelled transcript the model reads. |
| `api/model_store.py` | The on-device models: pinned sources, the verified download, delete. |
| `api/ask.py`, `api/mcp_server.py` | Questions across the history, and the MCP server over the same data. |
| `api/local_llm_runner.py` | The built-in `llama-server`: detect, download a GGUF, start and stop. |
| `api/sounds.py`, `api/s3_store.py` | The dictation cues, and the optional S3 copy. |
| `api/storage.py` | The files written 0600, and the FileVault check. |
| `desktop/main.js` | The shell: a free port, the sidecar, the window. |
| `desktop/build.sh`, `desktop/verify.sh` | The bundle for this platform, and its check. |
| `web/src/` | The Svelte interface (`App.svelte` is the shell and the document). |
| `web/e2e/` | The browser checks and the screenshot script. |
| `benchmarks/` | The measurement scripts and the corpus builders. |
| `tools/license_tool.py` | The vendor-side tool that issues licences. |
| `docs/` | The product, administrator and licence documents. |

## License

MIT, © Alexander Blinov. See [LICENSE](LICENSE).

The third-party parts of the bundle carry their own terms, listed in [desktop/THIRD_PARTY_NOTICES.txt](desktop/THIRD_PARTY_NOTICES.txt): GigaAM (MIT), ruBERT-base-pii-ner and CAM++ (Apache-2.0), the pymorphy3 dictionaries (MIT code, CC BY-SA data) and Electron (MIT). That file also lists what the bundle does not settle: the FFmpeg libraries PyAV carries are GPL, and the access terms of the pyannote segmentation model have not been checked.
