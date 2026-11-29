"""Lightweight iCalendar (.ics) parser for upcoming meetings and attendee names."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

_URL_RE = re.compile(
    r"https?://(?:[\w.-]*\.)?(?:zoom\.us|meet\.google\.com|teams\.microsoft\.com|telemost\.yandex\.ru)/[^\s<>\"']*",
    re.IGNORECASE,
)


def _unfold_ics(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if (raw.startswith(" ") or raw.startswith("\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _parse_ics_dt(value: str) -> datetime | None:
    clean = value.strip()
    if not clean:
        return None
    for fmt, is_utc in (
        ("%Y%m%dT%H%M%SZ", True),
        ("%Y%m%dT%H%M%S", False),
        ("%Y%m%d", False),
    ):
        try:
            dt = datetime.strptime(clean, fmt)
            return dt.replace(tzinfo=timezone.utc) if is_utc else dt.astimezone()
        except ValueError:
            continue
    return None


def parse_ics(ics_text: str, now: datetime | None = None, window_hours: int = 36) -> list[dict[str, Any]]:
    """Return upcoming/ongoing events from an ``.ics`` feed within ``window_hours``."""
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    horizon = ref + timedelta(hours=window_hours)
    floor = ref - timedelta(hours=2)

    events: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for line in _unfold_ics(ics_text):
        if line == "BEGIN:VEVENT":
            current = {"attendees": [], "description": "", "location": ""}
            continue
        if line == "END:VEVENT":
            if current and current.get("start"):
                start_dt: datetime = current["start"]
                end_dt: datetime = current.get("end") or (start_dt + timedelta(hours=1))
                if end_dt >= floor and start_dt <= horizon:
                    blob = " ".join([current.get("location", ""), current.get("description", "")])
                    match = _URL_RE.search(blob)
                    events.append(
                        {
                            "uid": current.get("uid", ""),
                            "title": current.get("title", "Встреча"),
                            "start": start_dt.isoformat(),
                            "end": end_dt.isoformat(),
                            "attendees": current["attendees"],
                            "meeting_link": match.group(0) if match else None,
                        }
                    )
            current = None
            continue
        if current is None or ":" not in line:
            continue

        key_part, val = line.split(":", 1)
        prop, *params = key_part.split(";")
        prop = prop.upper()
        val = val.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").strip()

        if prop == "UID":
            current["uid"] = val
        elif prop == "SUMMARY":
            current["title"] = val
        elif prop == "DTSTART":
            current["start"] = _parse_ics_dt(val)
        elif prop == "DTEND":
            current["end"] = _parse_ics_dt(val)
        elif prop == "LOCATION":
            current["location"] = val
        elif prop == "DESCRIPTION":
            current["description"] = val
        elif prop == "ATTENDEE":
            email = val.replace("mailto:", "").replace("MAILTO:", "").strip()
            name = ""
            for p in params:
                if p.upper().startswith("CN="):
                    name = p.split("=", 1)[1].strip().strip('"')
                    break
            if name or email:
                current["attendees"].append({"name": name or email.split("@")[0], "email": email})

    events.sort(key=lambda e: e["start"])
    return events


def fetch_upcoming(ics_url: str) -> list[dict[str, Any]]:
    url = (ics_url or "").strip()
    if not url:
        return []
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://") :]
    resp = httpx.get(url, timeout=10.0, follow_redirects=True)
    resp.raise_for_status()
    return parse_ics(resp.text)
