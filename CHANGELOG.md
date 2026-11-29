# Changelog

All notable changes to protokol. Versions are ordered newest first.

<!--
  The format is Keep a Changelog. Each entry says what changed and why it
  was worth changing.

  The traps do not go here. They go in AGENTS.md, because the changelog is
  read by the people who use the software and the traps are read by whoever
  works on the code next.
-->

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
