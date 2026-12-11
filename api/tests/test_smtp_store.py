"""SMTP store: a saved config round-trips, and a mail is composed correctly."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import settings
import smtp_store


class _FakeSMTP:
    instances: list["_FakeSMTP"] = []

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.starttls_calls = 0
        self.logins: list[tuple] = []
        self.sent: list = []
        self.closed = False
        _FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.closed = True

    def starttls(self, context=None):
        self.starttls_calls += 1

    def login(self, username, password):
        self.logins.append((username, password))

    def noop(self):
        return (250, b"OK")

    def send_message(self, msg):
        self.sent.append(msg)


def test_send_mail_composes_and_logs_in(monkeypatch):
    _FakeSMTP.instances.clear()
    monkeypatch.setattr(smtp_store.smtplib, "SMTP", _FakeSMTP)
    cfg = smtp_store.SmtpConfig(
        host="smtp.example.com",
        port=587,
        username="protokol@example.com",
        password="secret",
        from_addr="protokol@example.com",
        use_starttls=True,
    )
    recipient = smtp_store.send_mail(cfg, "colleague@example.com", "Protokol: встреча", "Текст [PERSON_1]")
    assert recipient == "colleague@example.com"
    smtp = _FakeSMTP.instances[-1]
    assert smtp.starttls_calls == 1
    assert smtp.logins == [("protokol@example.com", "secret")]
    assert len(smtp.sent) == 1
    msg = smtp.sent[0]
    assert str(msg["To"]) == "colleague@example.com"
    assert "Protokol" in str(msg["From"])
    assert "[PERSON_1]" in msg.get_payload(decode=True).decode("utf-8")


def test_plain_connection_without_starttls(monkeypatch):
    _FakeSMTP.instances.clear()
    monkeypatch.setattr(smtp_store.smtplib, "SMTP", _FakeSMTP)
    cfg = smtp_store.SmtpConfig(
        host="127.0.0.1",
        port=2525,
        username="",
        password="",
        from_addr="protokol@example.com",
    )
    ok, _detail = smtp_store.test_connection(cfg)
    assert ok is True
    smtp = _FakeSMTP.instances[-1]
    assert smtp.starttls_calls == 0
    assert smtp.logins == []


def test_smtp_settings_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    monkeypatch.setattr(settings, "settings_path", lambda: tmp_path / "settings.env")
    saved = settings.write_smtp(" smtp.example.com ", "587", " user ", " pw ", " from@example.com ", False, True)
    assert saved["SMTP_HOST"] == "smtp.example.com"
    back = settings.read_smtp()
    assert back["SMTP_PORT"] == "587"
    assert back["SMTP_PASSWORD"] == "pw"
    # An empty password on re-save keeps the stored one.
    settings.write_smtp("smtp.example.com", "2525", "user", "", "from@example.com", False, False)
    assert settings.read_smtp()["SMTP_PASSWORD"] == "pw"
