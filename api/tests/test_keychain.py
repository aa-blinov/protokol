from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import keychain
import settings


def test_secret_writes_go_to_keychain_not_settings_file(monkeypatch, tmp_path):
    values = {}
    monkeypatch.setattr(keychain, "set", lambda name, value: values.__setitem__(name, value) if value else values.pop(name, None))
    monkeypatch.setattr(keychain, "get", lambda name: values.get(name, ""))
    monkeypatch.setattr(settings, "settings_path", lambda: tmp_path / ".env")
    settings.write_pair("secret-llm", "model", "https://provider.test/v1")
    settings.save_stt_remote("https://stt.test", "secret-stt", "whisper")
    settings.write_s3("https://s3.test", "auto", "bucket", "id", "secret-s3")
    text = (tmp_path / ".env").read_text()
    assert "secret-" not in text
    assert values["llm:https://provider.test/v1"] == "secret-llm"
    assert settings.current_stt_remote_key() == "secret-stt"
    assert settings.read_s3()["S3_SECRET_KEY"] == "secret-s3"


def test_keychain_fallback_round_trip_and_private_file(monkeypatch, tmp_path):
    monkeypatch.setattr(keychain, "_fallback_path", lambda: tmp_path / "secrets.json")
    monkeypatch.setattr(keychain, "_on_macos", lambda: False, raising=False)
    keychain.set("provider", "secret")
    assert keychain.get("provider") == "secret"
    from assertions import assert_private

    assert_private(tmp_path / "secrets.json")


def test_key_state_requires_verification(monkeypatch, tmp_path):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("PROTOKOL_KEYCHAIN_DISABLE", "1")
    settings.save("secret-llm", "model", "https://provider.test/v1")
    assert settings.current_key_state() == "unverified"
    settings.save_key_state("valid")
    assert settings.current_key_state() == "valid"
    settings.save_key_state("invalid")
    assert settings.current_key_state() == "invalid"
