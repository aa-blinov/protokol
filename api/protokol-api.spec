# Build the Python sidecar for the desktop app: `pyinstaller protokol-api.spec`
#
# onedir, not onefile: a one-file bundle unpacks ~200 MB of native libraries to
# a temp dir on every launch, which would add seconds to an app the user opens
# all day. Models stay outside the bundle either way.
import sys  # noqa: F401  (kept: PyInstaller spec files are exec'd with it available)
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
_spec_path = Path(SPECPATH).resolve()
_spec_dir = _spec_path if _spec_path.is_dir() else _spec_path.parent
datas.append((str(_spec_dir.parent / "docs" / "PRIVACY.md"), "."))

# onnxruntime ships native libraries and transformer/tokenizer data files that
# static analysis of our imports cannot see; collect them wholesale.
for package in ("onnxruntime", "onnx_asr", "transformers", "tokenizers", "av", "pymorphy3", "pymorphy3_dicts_ru"):
    package_datas, package_binaries, package_hidden = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_hidden

# uvicorn launches via programmatic API in main.py's __main__ block.
hiddenimports += ["uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.lifespan.on"]

# The Windows input helper imports these only when the packaged sidecar is run
# with --paste or --monitor, so the normal API start path cannot reveal them.
import importlib.util

for module in ("win32api", "win32con", "win32event", "win32gui", "win32timezone"):
    if importlib.util.find_spec(module) is not None:
        hiddenimports.append(module)

a = Analysis(
    ["launcher.py"],
    pathex=[str(_spec_dir)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # pyarrow (119 MB) comes in with the dev venv, and nothing the app imports needs it. hf_xet (7 MB)
    # is huggingface_hub's optional transfer backend; the app fetches its own models over httpx.
    excludes=["torch", "tensorflow", "PIL", "matplotlib", "tkinter", "pyarrow", "hf_xet"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="protokol-api",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    # The Windows input helper speaks JSON lines over stdout. Electron starts
    # the child with windowsHide, so a console-enabled bundle shows no window.
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="protokol-api",
)
# No BUNDLE: Electron owns the .app, this only needs to be a plain executable
# directory that gets copied into the app's Resources.
