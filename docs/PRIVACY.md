# Privacy

This document describes the current Protokol desktop application. The owner must replace the contact and submission placeholders before publishing a release.

## What stays on this computer

With local recognition selected, audio is decoded and transcribed on this computer using bundled/downloaded models. The transcript is masked locally before it is sent to a language model. The original recording, unmasked transcript, and reverse mapping remain in local application storage. User settings and history are stored locally; provider credentials are stored in macOS Keychain on macOS and in a private 0600 file on other systems.

## Network flows

- **Remote speech recognition:** only when explicitly selected, the recording itself is uploaded to the configured recognition provider before masking. The resulting transcript is then masked locally.
- **Language model:** masked transcript text and the selected summary instructions are sent to the configured provider. The app requests that the provider not retain prompts; provider handling is governed by that provider's terms.
- **S3:** when configured and invoked, selected user content is uploaded to the configured bucket using the configured credentials.
- **Calendar:** an optional configured calendar feed is fetched, or macOS Calendar may be queried when the user invokes calendar features. Calendar events can contain names and meeting details.
- **Updates and models:** release metadata, update packages, and model files are fetched from their configured project/model hosts. These requests disclose ordinary network metadata such as IP address and request timing.
- **Diagnostics:** diagnostic reports contain stage, timing, and error information with redaction. They are kept locally unless the user chooses to share them.

Protokol does not run advertising or tracking analytics.

## Retention and deletion

Recordings and transcripts remain in local history until the user deletes them or the configured retention policy removes them. Deleting an item removes its local stored content. Provider-side retention is controlled by the provider and its settings/terms; S3 objects remain until removed from that bucket. Keychain credentials can be removed by clearing the corresponding provider settings or deleting the app's `protokol` generic-password entries in Keychain Access.

## User controls

Users choose local or remote recognition, the language-model provider, optional S3 and calendar connections, history retention, and whether to share diagnostics. Screen/system audio capture is requested only after the user starts recording; macOS's system picker is preferred where available. Permissions can be revoked in System Settings.

## Contact and privacy requests

Privacy contact: **[OWNER: add a monitored privacy contact email or address]**.

To submit a privacy request, contact **[OWNER: add the request channel and response process]** and include the app version and a description of the request. Do not include recordings or transcripts unless necessary and explicitly intended.
