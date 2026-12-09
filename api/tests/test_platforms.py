"""Platform selection that must not depend on the developer's operating system."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as api  # noqa: E402
import mcp_server  # noqa: E402
import policy  # noqa: E402
import settings  # noqa: E402


def test_update_asset_follows_the_running_platform():
    assets = [
        {"name": "protokol-1.3.3-arm64.dmg", "browser_download_url": "https://example.test/mac"},
        {"name": "protokol-1.3.3-x64.exe", "browser_download_url": "https://example.test/win"},
        {"name": "protokol-1.3.3-x86_64.AppImage", "browser_download_url": "https://example.test/linux"},
    ]
    assert api._preferred_update_asset(assets, "darwin") == "https://example.test/mac"
    assert api._preferred_update_asset(assets, "win32") == "https://example.test/win"
    assert api._preferred_update_asset(assets, "linux") == "https://example.test/linux"


def test_mcp_support_dir_uses_windows_roaming(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_server.sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert mcp_server._desktop_support_dir() == tmp_path / "Roaming"


def test_windows_dictation_defaults_are_supported(monkeypatch):
    monkeypatch.setattr(settings.sys, "platform", "win32")
    monkeypatch.delenv(settings.DICTATION_HOTKEY_ENV, raising=False)
    monkeypatch.delenv(settings.DICTATION_MODE_ENV, raising=False)
    assert settings.current_dictation_hotkey() == "CommandOrControl+Shift+Space"
    assert settings.current_dictation_mode() == "toggle"


def test_windows_policy_and_mcp_paths_use_programdata_and_roaming(monkeypatch, tmp_path):
    monkeypatch.setattr(policy.sys, "platform", "win32")
    monkeypatch.setattr(api.sys, "platform", "win32")
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path / "ProgramData"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    assert policy.default_path() == tmp_path / "ProgramData" / "Protokol" / "policy.json"
    assert api._mcp_target_paths()["vscode"] == tmp_path / "Roaming" / "Code" / "User" / "mcp.json"
