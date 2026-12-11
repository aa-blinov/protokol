"""Minimal SMTP client over smtplib (stdlib only, no new dependency).

 Sends one protocol as a single text/plain mail. The caller decides the kind
 (``names`` or ``masked``); this module only moves bytes.
"""

from __future__ import annotations

import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    username: str
    password: str
    from_addr: str
    use_tls: bool = True
    use_starttls: bool = False

    @property
    def configured(self) -> bool:
        return bool(self.host and self.from_addr)


def _open(cfg: SmtpConfig) -> smtplib.SMTP:
    # Plain by default; STARTTLS is opt-in. (Implicit TLS on 465 is a different
    # handshake smtplib does plainly — not offered here.)
    smtp = smtplib.SMTP(cfg.host, cfg.port, timeout=20)
    try:
        if cfg.use_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if cfg.username:
            smtp.login(cfg.username, cfg.password)
        return smtp
    except Exception:
        smtp.close()
        raise


def test_connection(cfg: SmtpConfig) -> tuple[bool, str]:
    """Open a session and prove the server answers (EHLO + optional login)."""
    if not cfg.configured:
        return False, "Заполните адрес SMTP-сервера и адрес отправителя."
    try:
        with _open(cfg) as smtp:
            smtp.noop()
        return True, "Подключение к SMTP работает."
    except Exception as exc:
        return False, f"Не удалось подключиться к SMTP: {exc}"


def send_mail(cfg: SmtpConfig, to_addr: str, subject: str, body: str) -> str:
    """Send one text/plain mail and return the recipient (audit-safe)."""
    if not cfg.configured:
        raise ValueError("SMTP не настроен. Укажите параметры в Настройках.")
    to_addr = (to_addr or "").strip()
    if "@" not in to_addr:
        raise ValueError("Укажите адрес получателя.")
    msg = EmailMessage()
    msg["From"] = formataddr(("Protokol", cfg.from_addr))
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(body, charset="utf-8")
    with _open(cfg) as smtp:
        smtp.send_message(msg)
    return to_addr
