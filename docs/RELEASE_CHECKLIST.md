# Commercial release checklist

The code can be built and verified locally, but a commercial release is not complete
until the owner signs off on the external items below.

Owner decision, 2026-12-08: keep developing with the current decoder while the legal
question is deferred; do not publish a commercial build yet. Local verification uses
the ad-hoc signed bundle. Developer ID/notarisation remains a future release gate.

## 1. Legal and dependency review

`desktop/THIRD_PARTY_NOTICES.txt` records the current state. Before publishing a
closed/commercial build, resolve these items with qualified counsel:

- PyAV ships FFmpeg libraries built with GPL components such as `libx264` and
  `libx265`. Replace the decoder/build or obtain a legal distribution decision.
- Confirm the accepted access terms for `pyannote/segmentation-3.0`; the model card
  requires acceptance and the terms have not been reviewed here.
- Confirm the exact CC BY-SA version and attribution obligations for the
  OpenCorpora-derived pymorphy3 dictionaries.
- Confirm the CAM++ upstream notice/attribution requirements.

Do not remove the unresolved-items section from the bundled notices until each item
is actually closed.

## 2. Apple signing and notarisation

Required for a public macOS download:

- Apple Developer Program membership and a `Developer ID Application` certificate.
- A `notarytool` keychain profile on the build machine.
- Repository secrets `PROTOKOL_SIGN_IDENTITY` and `PROTOKOL_NOTARY_PROFILE`.
- A self-hosted Apple Silicon runner labelled `macOS` and `ARM64` for
  `.github/workflows/release.yml`.

The release workflow builds, verifies the signature, notarises the DMG, staples the
ticket, checks Gatekeeper, downloads the models and runs `desktop/verify.sh` before
publishing. Test the full path once on a clean runner and record the result.

## 3. Privacy and support contacts

Replace the owner placeholders in `docs/PRIVACY.md` with a monitored contact and a
request process before shipping.

## 4. Release integrity

The release workflow publishes `SHA256SUMS.txt` and a Sigstore build attestation for
every installer. Verify a downloaded file with:

```bash
gh attestation verify <file> --repo aa-blinov/protokol
```

The install notes live in [INSTALL.md](INSTALL.md).

## 5. Release verification

Run locally on the target platform:

```bash
./desktop/build.sh --mac
./download_models.sh
MODELS_DIR="$PWD/models" ./desktop/verify.sh
```

Windows verification runs on a clean Windows 10/11 x64 machine:

```powershell
./desktop/build.ps1
./desktop/verify.ps1
```

Then verify on a clean Mac that has never run a development build:

1. Install from the DMG without `xattr` or Gatekeeper overrides.
2. Complete first-run model download.
3. Confirm the trial appears and expires after 14 days.
4. Confirm every paid route returns the licence screen after expiry.
5. Confirm local transcription and masking work offline.
6. Confirm “Ask” sends only tokens for a recording created with masking disabled.
7. Confirm dictation stays local when remote meeting recognition is selected.
