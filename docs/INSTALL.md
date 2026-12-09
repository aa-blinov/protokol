# Installing Protokol

The release page hosts macOS and Windows builds. They are not signed with a paid
certificate, so the operating system may warn on the first launch. The files are
built by GitHub Actions from the tagged source.

## Check the download

Every release includes `SHA256SUMS.txt`.

macOS:

```bash
shasum -a 256 protokol-<version>-arm64.dmg
```

Windows PowerShell:

```powershell
Get-FileHash .\protokol-<version>-x64.exe -Algorithm SHA256
```

Compare the hexadecimal digest with the matching line in `SHA256SUMS.txt`.

To prove the file was built by this repository's workflow from this tag, use the
GitHub CLI:

```bash
gh attestation verify protokol-<version>-x64.exe --repo aa-blinov/protokol
```

## macOS

1. Open the DMG and drag **Protokol** to Applications.
2. If macOS says the developer cannot be verified, open **System Settings →
   Privacy & Security** and click **Open Anyway**.
3. Allow Microphone when recording starts. Accessibility is needed only for
   hold-to-talk and auto-paste.

The macOS build is ad-hoc signed and is not notarized.

## Windows 10/11 x64

1. Run `protokol-<version>-x64.exe`.
2. If Microsoft Defender SmartScreen shows **Unknown publisher**, choose **More
   info → Run anyway**.
3. If recording is silent, open **Settings → Privacy & security → Microphone** and
   allow desktop apps.

The Windows installer is unsigned. It registers Protokol in **Open with** for
supported media files without changing the default player.

## Linux

Build from source with `./desktop/build.sh --linux`; the output is an AppImage and
a `.deb`. See the README for the required build tools.
