# AGENTS.md — agent context for `protokol`

Protokol transcribes meeting recordings on the owner's machine, masks the personal data in the transcript, and sends only the masked text to a language model. The desktop app is an Electron window over a Python sidecar that runs three ONNX models on the CPU.

This file is what you need to work on the project without reading all of it.

## Run / build / test

```bash
./download_models.sh                    # the ONNX models, about 0.7 GB, once
cd api && python3.12 -m venv .venv      # not bare python3: on macOS that is Xcode's 3.9 or 3.10
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install pytest            # the tests; requirements.txt does not carry it
.venv/bin/python -m pytest tests -q     # 654 tests, no network and no model files
cd ../web && npm install && npm run dev # the interface on :3000, /api is proxied
cd ../web && npm run build              # the interface the desktop app ships
cd ../desktop && STTSHKA_PYTHON=python3 npx electron .
./desktop/build.sh                      # macOS/Linux bundle for this platform
./desktop/verify.sh                     # macOS/Linux bundle, models, real inference
# Windows PowerShell: ./desktop/build.ps1 ; ./desktop/verify.ps1
cd ../web && E2E_AUDIO=/path/call.wav npm run e2e
```

Python 3.11 or newer, Node 18 or newer. Always work inside a venv: pip refuses to write into the system interpreter, and on macOS `python3` is the Xcode build of 3.9 or 3.10, so use `python3.12` from Homebrew. `desktop/build.sh` picks the interpreter itself and refuses a venv built on an older one.

## Where things live

| Path | What it holds |
| --- | --- |
| `api/main.py` | The FastAPI app and every route. Mounts the built interface at the root, last, so the API routes win. |
| `api/stt.py` | Audio decoding and speech recognition. Knows about the model, nothing about masking. |
| `api/remote_stt.py` | The same interface over a remote transcription service: one profile per dialect (`openai`, `deepgram`, `elevenlabs`). The only path that sends the recording itself out; off unless the settings say `remote`. |
| `api/diarization.py` | Speaker turns: segmentation, embeddings, clustering. |
| `api/ner.py` | The PII model and the windowing it runs in. |
| `api/rules.py` | The deterministic recognizers for identifiers. |
| `api/masking.py` | The tokens, the reverse map and the binding of the user's requirement. |
| `api/names.py` | Russian person names: one person, one token, whatever the case. |
| `api/llm.py` | The provider client, the prompts and the cost estimate. |
| `api/settings.py` | The key, the model and the address, and the settings file itself. |
| `api/policy.py` | The organisation's policy file, read once at start. |
| `api/licensing.py`, `api/ed25519.py` | The trial, the licence file and its signature. |
| `api/analysis_cache.py` | The eight cached analyses and the digest that keys them. |
| `api/diagnostics.py` | Problems with a stage, a hint and redaction; the JSON-lines file, the report, and the resource figures. |
| `api/presets.py` | The person's own summary focuses, in `presets.json` beside the settings file. |
| `api/model_store.py` | The on-device models: pinned Hugging Face sources, the verified and resumable download, and delete. |
| `api/storage.py` | The files written 0600, and the FileVault check. |
| `api/tests/` | 612 tests in 45 files. Each test gets its own settings folder. |
| `desktop/main.js` | The shell: a free port, the sidecar, the window. |
| `desktop/build.sh`, `desktop/verify.sh` | The bundle for this platform, and the check that runs on it. |
| `web/src/` | The Svelte interface (`App.svelte` is the shell and the document). |
| `web/e2e/` | The browser checks against a stub provider, and the screenshot script. |
| `benchmarks/` | The measurement scripts and the corpus builders. The corpora are downloaded, not committed. |
| `tools/license_tool.py` | The vendor-side tool that issues licence files. The signing key never goes in the repository. |
| `docs/` | The product, administrator and licence documents. |

## Traps

- **The `e2e` head of GigaAM is a privacy requirement.** `api/stt.py` loads `gigaam-v3-e2e-rnnt`. The plain head writes dictated digits as words, the PII model does not read "восемь девятьсот..." as a phone number, and the number reaches the provider unmasked. Do not switch the head for a quality reason.
- **Bump `analysis_cache.PIPELINE_VERSION` when the transcript changes.** The cache digest covers the audio bytes, the file suffix, the model directory, whether the speaker models are installed, and that version, and nothing else. A change in recognition or diarization that does not bump it returns the old transcript for the same audio.
- **The saved audio key is not a transcript revision.** `/api/rediarize` keeps `cache_key` so playback still finds the file, but the transcript has changed. `/api/summarize` must prefer the current document's masked text over that cache entry. Rediarization returns the rebuilt analysis; the browser saves history through its serialized queue, because a slow server-side whole-history write can purge audio for a recording added while it ran.
- **Remote recognition is the one thing that puts the recording on the wire.** `STT_ENGINE=remote`
  uploads the audio *before* masking — masking works on text, and this step produces the text —
  so the switch lives in a section that says so, the review screen repeats it, and the document
  carries «распознано вне компьютера». Live captions go through `get_local_stt` on purpose: a
  stream of two-second pieces out of the room is not the same decision as one file. `allow_remote_stt`
  in the policy file beats the setting, and `analysis_cache.key_for` includes the engine and its
  model: without that, switching engines serves the other engine's transcript for the same audio.
  Dictation also goes through `get_local_stt`: the remote switch is a decision about meeting
  files, not permission to stream a global hotkey.
- **History is not a privacy boundary.** A recording made while masking was off can hold raw
  text in `masked_text`. `/api/summarize` and `ask.py` run the current masker again before any
  provider call. `masking.mask_preserving_tokens` keeps existing placeholders out of the NER
  model; without it a re-mask can corrupt `[PERSON_1]` and its reverse map.
- **The LLM accepts a `MaskedDocument`, not a string.** `api/pipeline.py` is the provider-neutral
  boundary for STT, masking and completion. New LLM paths must go through it or reproduce the
  same invariant explicitly.
- **Licence enforcement is centralised.** `LICENSED_PATHS` in `api/main.py` is the fail-closed
  list for STT/LLM routes. A new paid endpoint must be added there; a local `_licensed()` call
  in one route is not enough.
- **History is a locked, revisioned file.** HTTP and MCP mutate `sessions.json` under
  `storage.file_lock`; the browser sends `If-Match` and merges on 412. Do not replace it with
  an unlocked whole-file write or a read-modify-write outside the lock.
- **Decoded audio is a memmap, not a bytes object.** `Stt._decode_samples` writes PCM to a
  temporary file and returns a read-only `np.memmap`. Chunk energy and diarization convert only
  a bounded window to float32; converting the whole recording recreates the memory peak.
- **Audit events carry no content.** `api/audit.py` keeps only action names and numeric/boolean
  metadata. Never pass transcripts, names, filenames, keys or request bodies to `audit.record`.
- **Auto-update is signed-build only.** `desktop/build.sh` sets the metadata flag only when a
  Developer ID identity is present. Ad-hoc builds must keep the manual update path.
- **A service keeps its words and its sentence in different places.** `remote_stt.PROVIDERS`
  holds one profile per dialect: OpenAI-compatible (also Groq, Together, LM Studio,
  whisper.cpp), Deepgram and ElevenLabs Scribe. Deepgram takes the audio as the raw body
  with the model and language in the query string and answers under
  `results.channels[0].alternatives[0]`, where the readable word is `punctuated_word` and
  the sentence is `transcript`. Reading only the top-level `text` produced an empty
  transcript and the analysis reported «В аудио не распознано речи» for a recording the
  service had transcribed word for word — `_text_from_body` is the one reader for both
  shapes. ElevenLabs wants `xi-api-key`, `model_id`, `language_code` and
  `timestamps_granularity=word`, and its `/models` answers a **bare array**, not OpenAI's
  `{"data": [...]}`; `_catalogue` reads both, and a service whose check call returns no
  models (Deepgram lists projects) answers «ключ принят» instead of a 500.
- **A field another service does not know rejects the whole upload, not the field.**
  `Provider.timings` carries the request for word times (`response_format=verbose_json` +
  `timestamp_granularities[]` at OpenAI and Groq, `timestamps_granularity` at ElevenLabs).
  Mistral has no `response_format` in its schema at all and answers 422, so `_transcribe`
  repeats the upload without the timings: the transcript arrives with one voice instead of
  failing. Text is the product; speaker turns are the bonus.
- **A preset is a promise about three things at once.** Before adding a service to
  `STT_SERVICES` in `Settings.svelte`, check its documentation for the endpoint, the exact
  request field names **and** Russian support. Mistral Voxtral transcribes eight languages
  and Russian is not one of them; Fireworks' `/audio/transcriptions` still answers but is no
  longer in its docs. Both were in the list and were taken out for that reason, not for
  taste — they stay reachable through «Другой адрес».
- **A cancelled request is not a broken connection.** `api.request` wraps `fetch` and turns
  every throw into «Связь с внутренним сервисом прервалась», which is right for a dead
  sidecar and wrong for an `AbortError`. `isCancelled` rethrows the abort before that
  catch, and the callers in `App.svelte` silence it: remove the branch and every «Отменить»
  reports a failure instead of going quiet.
- **The rule layer may only fill gaps.** `rules.fill_gaps` keeps the parts of a rule span the model did not cover. The layer used to run over the model, and on the redmadrobot benchmark it cost the card 6.2 F1 and the phone 2.2, because a rule span and a model span over the same number counted as a hit and a miss at once.
- **The NER windows are computed by hand.** `ner.window_starts` builds the sliding windows from the full token list. The tokenizer's own `return_overflowing_tokens` returned a short tail on transformers 5.19, and everything past about 1976 characters was never classified, so personal data reached the model in the clear.
- **A Russian case ending belongs inside the person span.** `masking._extend_over_ending` extends the span over the ending. Left alone, the token appears glued to it, as `[PERSON_6]у`, and the model copies the broken shape into the reply.
- **A word joins the turn it starts in.** `dialogue.assign_words_to_turns` assigns by the start of the word, not by its midpoint: the diarization boundaries and the ASR word times come from different models and jitter by tens of milliseconds.
- **The audio is cut at 20 seconds.** `stt.SEGMENT_MAX_SECONDS` is 20.0, and the cut lands on the quietest frame in the last 40% of the window. On a real interview, 120-second chunks recognised 904 words where 20-second chunks recognised 1051. Longer chunks lose speech without an error.
- **CoreML is off by default.** `config.USE_COREML` is `0`. On the three models of this project CoreML was 11% slower than the CPU provider, with 13% more CPU time and 33% more memory.
- **The segmentation windows need their speaker order matched before they are averaged.** onnx_asr's pyannote decoder defines a `reorder` and never calls it, so each 5-second seam mixed two speakers. `diarization._stitch` matches the order over the shared frames. On the AMI meetings this was the cause of the extra speakers: the count went from 6 of 8 right to 8 of 8.
- **The diarizer's lock covers the models, not the whole call.** Embedding and clustering were separated, so two diarizations no longer queue behind each other for the entire run. Re-measure before making them run in parallel anyway.
- **Empty means "keep" in the settings file, except for the extra requirements.** `settings.write_pair` keeps the stored value when an argument is empty, because the dialog sends an empty key when only the model changed. `LLM_EXTRA` is the one field where empty means "erase". Provider secrets do not live in that file: they go through `api/keychain.py` to macOS Keychain, with an owner-only fallback file on other systems.
- **The port changes on every launch.** `desktop/main.js` takes a free port, and Chromium scopes localStorage to the origin including the port. That is why the history lives in `sessions.json` beside the settings file and not in the browser.
- **`ditto` into an existing bundle appends.** Installing over an old copy leaves files of the previous build inside, and the signature stops passing `codesign --verify`. Remove the old application first.
- **PyInstaller onedir, not onefile.** A one-file bundle unpacks about 200 MB of native libraries into a temporary directory on every launch.
- **An edited turn is masked by the API, never by the browser.** `POST /api/retranscript`
  rebuilds the dialogue from the corrected turns and runs the same rule and model layer over
  it. Patching the old masked text in the interface would put a hand-typed name on the wire
  unmasked, which is the one defect this product exists to prevent.
- **The interface scale is `zoom` on the document, not a larger font size.** Half the type in
  `web/src` is in rem and half in pixels, and growing only the rem half left the small labels
  behind at every size above the baseline.
- **A summary is not rewritten when the transcript is corrected.** The reply came from the
  text that was sent; the interface says so and offers to run it again.
- **GitHub drops the Cyrillic part of an uploaded asset name.** A build named
  «Protokol-1.0.0-arm64.dmg» lands as `-1.0.0-arm64.dmg` and the release page looks
  broken. `build.artifactName` keeps the files ASCII; the app itself is still
  «Protokol».
- **Do not rename `await fetch(` to `await request(` in `web/src/api.ts`.** A bulk rename once made the wrapper call itself, every request failed, the errors were swallowed and the history came out empty.
- **The dictation sounds are two values, and `DICTATION_SOUND` is a mirror.**
  The pair lives in `sounds.json` beside the settings file (`api/sounds.py`); the env
  key is written from it as the set id, `custom` or `none`. Authoring the env key from
  the settings dialog makes the two disagree, and the pair wins — the switch would then
  look broken. The presets are files in `web/public/sounds`, served from `/sounds/...`;
  a set that names a file the bundle does not carry fails as silence and nothing else.
- **The Russian string is the translation key, so a typo fails silently.** `t('Диктовков
  пока нет')` where the markup says `Диктовок` compiles, renders Russian in an English
  window and breaks no test. When a wrapped string changes, the key in
  `web/src/lib/i18n/en.ts` changes with it; `python3` extraction of `t('…')` against the
  dictionary finds the keys nothing uses and the keys nothing answers.
- **A selector written from the visible text breaks in the other language.** The `/`
  shortcut found the search field by `aria-label="Поиск по расшифровке"` and stopped
  working once the label was translated; the selector is built from `t(...)` now. Anything
  that queries the DOM by a word on screen goes through the dictionary too.
- **The API's words are translated in `api/messages.py`, not in the frontend.** The
  sidecar writes the error text, the problem hints, the model titles, the sound-set names
  and the summary-mode labels, so it translates them: `messages.translate` for one string,
  `messages.translated` for a payload, FIELDS only — a transcript, a summary or a meeting
  name that happens to read «Готово» must pass through untouched. The window names its
  language in `X-UI-Language`; English is the default and Russian is an explicit optional
  choice. The sidecar never guesses from the machine's locale.
- **Prompts are not translated.** `llm.SAFETY_PREFIX`, `PRESET_BODIES` and the dictation
  prompts read Russian transcripts; they stay Russian whatever the interface speaks.
- **The models are 696 MiB on disk.** gigaam 214 MB, rubert-pii 448 MB, diarization 33 MB. The figure of about 0.9 GB in `download_models.sh`, in the API Dockerfile and in `desktop/build.sh` is out of date.

## Style / safety rails

- **Personal data must not reach the provider, and must not leave the machine.** Mask first, send the masked text, restore the reply locally. Anything that would put a raw value on the wire is a defect, whatever it gains.
- **The safety prefix in `api/llm.py` is not editable.** The user's requirement is appended to it and never replaces it. The recording is framed as data inside `<transcript>` tags, so that a request inside the transcript is read as content.
- **A requirement that names personal data the recording does not hold is refused**, with the offending values named in the error. Two candidates for one name is a refusal, not a guess.
- **The outbound requests carry masked text only, and there are as few as possible.** One request for a summary that fits, one per part plus one for the composing when it does not, and one more if the reply hit the token cap. A 5xx or a refused connection is retried; a timeout is not — the provider may already be generating, and a retry pays for the same summary twice. Transcription and masking work with the network off. The provider is asked not to keep the prompt, and every call says so.
- **The interface is English by default.** Russian remains an explicit optional language in Settings. Copy, pluralisation and speaker labels follow the selected language; the documents in the repository are in English.
- **Comments explain why, never what.** The comments here carry the reasoning and the measurements, and they are the reason several of the traps above exist.
- **Where a rule and the model disagree about a number, the longer span wins.** Masking something harmless is safe; missing it is not.

## Where the product truth lives

`PRODUCT.md` holds the product record: the platform, the users, the constraints, the evidence and the principles. `docs/PRODUCT.md` holds the behaviour of the current build for the person who uses it, and `HYPOTHESES.md` holds the open questions with the measurements behind them. Read them before changing behaviour, and write the change there when the behaviour changes.
