"""Small secret store: macOS Keychain, with a private-file fallback elsewhere."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _on_macos() -> bool:
    return (
        os.getenv("PROTOKOL_KEYCHAIN_DISABLE") != "1"
        and sys.platform == "darwin"
        and Path("/usr/bin/security").is_file()
    )


def _fallback_path() -> Path:
    from settings import settings_path
    return settings_path().with_name("secrets.json")


def get(name: str) -> str:
    if _on_macos():
        result = subprocess.run(
            ["/usr/bin/security", "find-generic-password", "-s", "protokol", "-a", name, "-w"],
            capture_output=True,
            text=True,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    import json
    try:
        return str(json.loads(_fallback_path().read_text()).get(name, ""))
    except (OSError, ValueError, AttributeError):
        return ""


def set(name: str, value: str) -> None:
    if _on_macos():
        if value:
            subprocess.run(
                ["/usr/bin/security", "add-generic-password", "-U", "-s", "protokol", "-a", name, "-w", value],
                check=True,
                capture_output=True,
            )
        else:
            subprocess.run(["/usr/bin/security", "delete-generic-password", "-s", "protokol", "-a", name], capture_output=True)
        return
    import json
    from storage import write_private
    path = _fallback_path()
    try:
        values = json.loads(path.read_text())
    except (OSError, ValueError):
        values = {}
    if value:
        values[name] = value
    else:
        values.pop(name, None)
    write_private(path, json.dumps(values))
