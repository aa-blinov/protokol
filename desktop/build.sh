#!/usr/bin/env bash
# Build the desktop app for the current platform (macOS or Linux).
#
#   ./desktop/build.sh          # auto-detect the platform
#   ./desktop/build.sh --mac    # force macOS targets (must run on a Mac)
#   ./desktop/build.sh --linux  # force Linux targets
#
# Models are NOT bundled: the app fetches them on first launch (api/model_store.py),
# so a build needs no model files and the installer stays small.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP_NAME="Protokol"

say()  { printf '\n\033[1m== %s\033[0m\n' "$*"; }
fail() { printf '\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

# --------------------------------------------------------------------- target
case "${1:-auto}" in
  auto)      case "$(uname -s)" in
               Darwin) TARGET=mac ;;
               Linux)  TARGET=linux ;;
               *) fail "Неподдерживаемая ОС: $(uname -s)" ;;
             esac ;;
  --mac|mac) TARGET=mac ;;
  --linux|linux) TARGET=linux ;;
  *) fail "Неизвестная цель: $1 (ожидается --mac, --linux или ничего)" ;;
esac

# ------------------------------------------------------------------ preflight
say "Preflight ($TARGET)"
command -v node >/dev/null || fail "Нужен Node.js: brew install node"
command -v npm  >/dev/null || fail "Нужен npm"
command -v python3 >/dev/null || fail "Нужен Python 3.11+"

# Prefer an explicit interpreter (PROTOKOL_PYTHON). Otherwise probe versioned
# names first, newest ahead: on macOS `python3` is Xcode's 3.9/3.10, while
# `brew install python@3.12` installs `python3.12` — so taking bare `python3`
# would pick a Python that is too old. And pip into system/Homebrew Python fails
# with PEP 668 "externally-managed-environment", which is why we always build
# inside a venv.
pick_python() {
  for candidate in "$@"; do
    # Probe stdout is discarded on purpose: anything the candidate prints would
    # otherwise be captured into PYTHON along with its name.
    if command -v "$candidate" >/dev/null 2>&1 \
      && "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

if [ -n "${PROTOKOL_PYTHON:-}" ]; then
  PYTHON="$PROTOKOL_PYTHON"
  command -v "$PYTHON" >/dev/null 2>&1 \
    || fail "PROTOKOL_PYTHON=$PYTHON не найден — проверьте путь к интерпретатору."
  "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1 \
    || fail "PROTOKOL_PYTHON=$PYTHON слишком старый: нужен Python 3.11+, а там $("$PYTHON" -V 2>&1 | head -1)"
else
  PYTHON="$(pick_python python3.14 python3.13 python3.12 python3.11 python3)" \
    || fail "Не найден Python 3.11+. Под macOS поставьте Homebrew-питон и повторите:
    brew install python@3.12
Сборка сама найдёт python3.12. Либо укажите интерпретатор явно:
    PROTOKOL_PYTHON=/путь/к/python ./desktop/build.sh"
fi

VENV="$ROOT/api/.venv"
if [ ! -x "$VENV/bin/python" ]; then
  echo "создаю venv: $VENV (через $PYTHON)"
  "$PYTHON" -m venv "$VENV"
fi
PYTHON="$VENV/bin/python"
# Guards a pre-existing api/.venv built by an older interpreter (for instance by
# earlier manual instructions, before this script picked the version itself).
# Reusing it would fail later with an obscure error deep inside the build.
"$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1 \
  || fail "api/.venv собран на слишком старом питоне: $("$PYTHON" -V 2>&1 | head -1)
Удалите его и повторите — скрипт создаст venv заново:
    rm -rf $VENV"

if [ "$TARGET" = mac ]; then
  [ "$(uname -s)" = "Darwin" ] \
    || fail "Цель mac собирается только на macOS: PyInstaller и electron-builder не кросс-компилируются."
  [ "$(uname -m)" = "arm64" ] \
    || fail "Ожидался Apple Silicon (arm64), сейчас $(uname -m). Для Intel соберите с --arch x64."
fi

echo "node:   $(node -v)"
echo "python: $("$PYTHON" -V 2>&1)"
echo "arch:   $(uname -m)"

# Nothing to check here: the models are not part of the bundle. The app downloads them
# on first launch, and a development run reads ./models (download_models.sh).
echo "модели: не вшиваются, приложение скачает их при первом запуске"

# ------------------------------------------------------------- web frontend
say "1/4  Веб-интерфейс"
cd "$ROOT/web"
[ -d node_modules ] || npm install --no-audit --no-fund
npm run build

# ------------------------------------------------------------ python sidecar
say "2/4  Python sidecar (PyInstaller)"
cd "$ROOT/api"
# Installing on the target machine is what puts the right onnxruntime there — on
# Apple Silicon that is what makes the CoreML execution provider available.
"$PYTHON" -m pip install -q -r requirements.txt
"$PYTHON" -c 'import PyInstaller' 2>/dev/null || "$PYTHON" -m pip install -q pyinstaller

rm -rf dist build
"$PYTHON" -m PyInstaller --noconfirm --clean protokol-api.spec
[ -x "dist/protokol-api/protokol-api" ] || fail "PyInstaller не собрал бинарь sidecar"
  node "$ROOT/desktop/smoke-sidecar.mjs" "$ROOT/api/dist/protokol-api/protokol-api" "$ROOT/web/dist" \
    || fail "Собранный sidecar не прошёл стартовую проверку"

# ----------------------------------------------------------- desktop bundle
say "3/4  Сборка приложения (electron-builder)"
cd "$ROOT/desktop"
# fpm/xz stages the whole ~2.2G payload inside TMPDIR while packing the deb.
# Where /tmp is a small tmpfs that fails with a cryptic `tar failed (exit code
# 2)`. Point staging at disk so the deb build never depends on tmpfs size.
BUILD_TMPDIR="${XDG_CACHE_HOME:-$HOME/.cache}/protokol-build-tmp"
mkdir -p "$BUILD_TMPDIR"
export TMPDIR="$BUILD_TMPDIR"
[ -d node_modules ] || npm install --no-audit --no-fund
if [ "$TARGET" = mac ]; then
  # Do not let electron-builder pick up whatever certificate happens to sit in the
  # keychain: osx-sign then walks the whole 1.4 GB bundle (the ONNX models are
  # hundreds of MB each) and dies with "RangeError: Invalid array length" inside
  # isbinaryfile, leaving a half-signed .app behind. Auto-discovery stays off; the
  # identity is named explicitly below, so nothing is picked up by accident.
  export CSC_IDENTITY_AUTO_DISCOVERY=false
  # A distributable build names a Developer ID Application certificate and a notarytool
  # keychain profile (see DESKTOP.md). Without them the build is ad-hoc signed and runs
  # on this Mac only. The notarisation password never passes through this script.
  IDENTITY="${PROTOKOL_SIGN_IDENTITY:-}"
  NOTARY_PROFILE="${PROTOKOL_NOTARY_PROFILE:-}"
  if [ -n "$IDENTITY" ]; then
    export CSC_NAME="$IDENTITY"
    say "подпись: $IDENTITY, hardened runtime"
  fi
  # The unpacked app is built first. The DMG and ZIP are cut from it only after it is
  # signed below: packing all three at once put an unsigned bundle inside the images,
  # and the checks that followed looked only at the unpacked copy.
  if [ "$TARGET" = mac ] && command -v swiftc >/dev/null 2>&1; then
    mkdir -p "$ROOT/desktop/bin"
    swiftc -O "$ROOT/desktop/keymon.swift" -o "$ROOT/desktop/bin/keymon"
  fi
  if [ -n "$IDENTITY" ]; then
    npx electron-builder --mac dir --arm64 --publish never --config.extraMetadata.protokol.autoUpdate=true
  else
    npx electron-builder --mac dir --arm64 --publish never
  fi

  APP_DIR="$ROOT/desktop/release/mac-arm64/protokol.app"
  [ -d "$APP_DIR" ] || fail "electron-builder не собрал $APP_DIR"
  # electron-builder's electronLanguages trims only the app's own Resources on macOS, so the
  # Chromium locale packs inside the framework (~41 MB, 55 languages) would stay. The window
  # ships in English and Russian, so only those two are kept.
  FRAMEWORK_RES="$APP_DIR/Contents/Frameworks/Electron Framework.framework/Resources"
  for pack in "$FRAMEWORK_RES"/*.lproj; do
    case "$(basename "$pack" .lproj)" in
      en|ru) ;;
      *) rm -rf "$pack" ;;
    esac
  done
  # Notices for the third-party parts of the app (models, dictionaries, web UI packages,
  # Electron). They go in before the signing below, so the signature covers them.
  RES="$APP_DIR/Contents/Resources"
  cp "$ROOT/desktop/PrivacyInfo.xcprivacy" "$RES/PrivacyInfo.xcprivacy"
  cp "$ROOT/desktop/bin/keymon" "$RES/keymon"
  chmod +x "$RES/keymon"
  cp "$ROOT/desktop/THIRD_PARTY_NOTICES.txt" "$ROOT/desktop/THIRD_PARTY_NOTICES-npm.txt" "$RES/"
  ELECTRON_VERSION="$(node -p "require('$ROOT/desktop/node_modules/electron/package.json').version")"
  ELECTRON_ZIP="$(find "$HOME/Library/Caches/electron" -name "electron-v${ELECTRON_VERSION}-darwin-arm64.zip" 2>/dev/null | head -n 1)"
  [ -n "$ELECTRON_ZIP" ] || fail "нет zip Electron $ELECTRON_VERSION в кэше: тексты его лицензий не скопированы"
  unzip -p "$ELECTRON_ZIP" LICENSE > "$RES/LICENSE-Electron.txt"
  unzip -p "$ELECTRON_ZIP" LICENSES.chromium.html > "$RES/LICENSES.chromium.html"
  # electron-builder enables arbitrary ATS loads for its localhost helper. The
  # app only needs loopback HTTP; external providers must stay on HTTPS.
  /usr/libexec/PlistBuddy -c "Set :NSAppTransportSecurity:NSAllowsArbitraryLoads false" \
    "$APP_DIR/Contents/Info.plist" >/dev/null
  if [ -n "$IDENTITY" ]; then
    # electron-builder signed the unpacked app with the identity above. Check it independently.
    codesign --verify --deep --strict "$APP_DIR" || fail "подпись $IDENTITY не проходит проверку"
    echo "подпись $IDENTITY на месте"
  else
    say "подпись приложения (ad-hoc)"
    # Skipping signing entirely is not enough: Apple Silicon refuses to execute an
    # unsigned bundle. Signing ad-hoc is what a local build needs, and it also
    # replaces any stale signature left by an earlier interrupted run.
    codesign --remove-signature "$APP_DIR" 2>/dev/null || true
    find "$APP_DIR" -name "._*" -delete 2>/dev/null || true
    codesign --force --deep --sign - --options runtime \
      --entitlements "$ROOT/desktop/entitlements.mac.plist" "$APP_DIR" \
      || fail "не удалось подписать приложение ad-hoc с hardened runtime"
    # Never trust the build's exit status alone here: a bundle can carry a stale or
    # partial signature and still "succeed". Verify it independently.
    codesign --verify --deep --strict "$APP_DIR" \
      || fail "подпись приложения не проходит проверку"
    echo "подпись ad-hoc на месте и проходит проверку"
  fi

  # electron-builder does not repack a prepackaged app, so the signature survives into the images.
  npx electron-builder --mac dmg zip --arm64 --prepackaged "$APP_DIR" --publish never

  DMG="$(ls -t "$ROOT"/desktop/release/*.dmg | head -n 1)"
  if [ -n "$IDENTITY" ] && [ -n "$NOTARY_PROFILE" ]; then
    say "нотаризация у Apple (несколько минут)"
    xcrun notarytool submit "$DMG" --keychain-profile "$NOTARY_PROFILE" --wait \
      || fail "нотаризация не прошла: xcrun notarytool log <id> --keychain-profile $NOTARY_PROFILE"
    xcrun stapler staple "$DMG" || fail "stapler не приклеил билет нотаризации"
    spctl --assess --type open --context context:primary-signature -vv "$DMG" \
      || fail "Gatekeeper не принимает DMG"
    echo "DMG нотаризован и принимается Gatekeeper"
  elif [ -n "$IDENTITY" ]; then
    echo "нотаризация пропущена: задайте PROTOKOL_NOTARY_PROFILE (см. DESKTOP.md)"
  fi

  # Check the image itself: the signature above was made on the unpacked copy only.
  MNT="$(mktemp -d)"
  hdiutil attach -nobrowse -readonly -mountpoint "$MNT" "$DMG" >/dev/null || fail "не смонтировался $DMG"
  SIGNED=0
  codesign --verify --deep --strict "$MNT/$(basename "$APP_DIR")" >/dev/null 2>&1 && SIGNED=1
  hdiutil detach "$MNT" >/dev/null || true
  rmdir "$MNT" 2>/dev/null || true
  [ "$SIGNED" -eq 1 ] || fail "подпись приложения внутри $(basename "$DMG") не проходит проверку"
  echo "подпись приложения внутри DMG проходит проверку"
else
  npx electron-builder --linux AppImage deb
fi

# ---------------------------------------------------------------------- done
say "4/4  Готово"
ls -la release/*.dmg release/*.AppImage release/*.deb 2>/dev/null || ls -la release/

echo
echo "Установка:"
if [ "$TARGET" = mac ]; then
  echo "  1. Откройте release/*.dmg и перетащите '$APP_NAME' в Applications."
else
  echo "  1. Установите release/*.deb (или запустите release/*.AppImage)."
fi
echo "  2. При первом запуске приложение предложит скачать модели (696 МиБ, один раз)."
echo "  3. Проверка: ./desktop/verify.sh"
if [ "$TARGET" = mac ]; then
  echo "  4. При первом запуске macOS может попросить подтвердить приложение,"
  echo "     если оно не нотариально заверено (см. DESKTOP.md)."
fi
