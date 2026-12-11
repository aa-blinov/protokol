# Privacy

This document describes the current Protokol desktop application. The owner must replace the contact and submission placeholders before publishing a release.

## What stays on this computer

With local recognition selected, audio is decoded and transcribed on this computer using bundled/downloaded models. The transcript is masked locally before it is sent to a language model. The original recording, unmasked transcript, and reverse mapping remain in local application storage. User settings and history are stored locally; provider credentials are stored in macOS Keychain on macOS and in a private 0600 file on other systems.

## Network flows

- **Remote speech recognition:** only when explicitly selected for meeting files, the recording itself is uploaded to the configured recognition provider before masking. The resulting transcript is then masked locally. Dictation and live captions always use the on-device recogniser.
- **Language model:** masked transcript text and the selected summary instructions are sent to the configured provider. “Ask” re-masks saved transcripts, summaries, notes, titles, questions and glossary entries with the current PII layer before sending them, including recordings created while masking was disabled. OpenRouter requests also carry `data_collection: deny` by default; generic OpenAI-compatible providers do not receive OpenRouter-only extension fields, and their handling is governed by their own terms.
- **S3:** when configured and invoked, selected user content is uploaded to the configured bucket using the configured credentials.
- **Calendar:** an optional configured calendar feed is fetched, or macOS Calendar may be queried when the user invokes calendar features. Calendar events can contain names and meeting details.
- **Updates and models:** release metadata, update packages, and model files are fetched from their configured project/model hosts. Signed builds can download updates automatically and ask before installing them; ad-hoc builds use a manual download link. These requests disclose ordinary network metadata such as IP address and request timing.
- **Diagnostics and audit:** diagnostic reports contain stage, timing, and error information with redaction. The audit trail records action types and numeric metadata only; it never stores transcript text, names, provider keys or request bodies. Both stay local unless the user chooses to share them.

Protokol does not run advertising or tracking analytics.

## Retention and deletion

Recordings and transcripts remain in local history until the user deletes them or the configured retention policy removes them. Audio is written only after a successful analysis; failed or cancelled analyses do not leave a raw recording, and unreferenced audio older than one hour is cleaned up. Deleting an item removes its local stored content. Provider-side retention is controlled by the provider and its settings/terms; S3 objects remain until removed from that bucket. Keychain credentials can be removed by clearing the corresponding provider settings or deleting the app's `protokol` generic-password entries in Keychain Access.

Meeting uploads are limited to 10 GiB (`PROTOKOL_MAX_AUDIO_MB`, default 10240) and four hours of decoded audio by default; live chunks and dictation have smaller limits. Uploads are read in 8 MiB chunks with an early over-limit abort. These ceilings prevent a malformed or enormous file from exhausting the sidecar's memory before an error can be shown.

## User controls

Users choose local or remote recognition, the language-model provider, optional S3 and calendar connections, history retention, and whether to share diagnostics. Screen/system audio capture is requested only after the user starts recording; macOS's system picker is preferred where available. Permissions can be revoked in System Settings.

## Contact and privacy requests

Privacy contact: **[OWNER: add a monitored privacy contact email or address]**.

To submit a privacy request, contact **[OWNER: add the request channel and response process]** and include the app version and a description of the request. Do not include recordings or transcripts unless necessary and explicitly intended.
