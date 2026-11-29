"""Lightweight iCalendar (.ics) parser for upcoming meetings and attendee names."""

from __future__ import annotations

import json
import re
import subprocess
import sys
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


def fetch_upcoming(ics_url: str, window_hours: int = 36) -> list[dict[str, Any]]:
    url = (ics_url or "").strip()
    if not url:
        return []
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://") :]
    resp = httpx.get(url, timeout=10.0, follow_redirects=True)
    resp.raise_for_status()
    return parse_ics(resp.text, window_hours=window_hours)


def fetch_apple_calendar(window_hours: int = 36) -> list[dict[str, Any]]:
    """Best-effort read of upcoming macOS Calendar.app events via JXA (no extra deps)."""
    if sys.platform != "darwin":
        return []
    script = f"""
const app = Application("Calendar");
const now = new Date();
const floor = new Date(now.getTime() - 2 * 3600 * 1000);
const horizon = new Date(now.getTime() + {int(window_hours)} * 3600 * 1000);
const out = [];
for (const cal of app.calendars()) {{
  let evs = [];
  try {{ evs = cal.events.whose({{ _and: [{{ startDate: {{ _lessThan: horizon }} }}, {{ endDate: {{ _greaterThan: floor }} }}] }})(); }} catch (e) {{ continue; }}
  for (const ev of evs) {{
    try {{
      const s = ev.startDate();
      const e = ev.endDate();
      const loc = (ev.location() || "") + " " + (ev.description() || "");
      const attendees = [];
      try {{
        for (const a of ev.attendees()) {{
          attendees.push({{ name: a.displayName() || "", email: a.email() || "" }});
        }}
      }} catch (err) {{}}
      out.push({{
        uid: ev.uid() || "",
        title: ev.summary() || "Встреча",
        start: s.toISOString(),
        end: e.toISOString(),
        attendees,
        blob: loc,
        calendar: cal.name() || ""
      }});
    }} catch (err) {{}}
  }}
}}
JSON.stringify(out);
"""
    try:
        proc = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", script],
            capture_output=True,
            text=True,
            timeout=2.5,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        raw = json.loads(proc.stdout.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return []

    events: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        match = _URL_RE.search(item.get("blob") or "")
        events.append(
            {
                "uid": item.get("uid") or "",
                "title": item.get("title") or "Встреча",
                "start": item.get("start") or "",
                "end": item.get("end") or "",
                "attendees": [
                    a for a in (item.get("attendees") or []) if isinstance(a, dict) and (a.get("name") or a.get("email"))
                ],
                "meeting_link": match.group(0) if match else None,
            }
        )
    events.sort(key=lambda e: e["start"])
    return events


def combined_upcoming(ics_url: str = "", window_hours: int = 36) -> tuple[str, list[dict[str, Any]]]:
    """Return ``(source, events)`` combining configured ICS feed and macOS Calendar."""
    events: list[dict[str, Any]] = []
    source = "none"
    if (ics_url or "").strip():
        events.extend(fetch_upcoming(ics_url, window_hours=window_hours))
        source = "ics"
    apple = fetch_apple_calendar(window_hours=window_hours)
    if apple:
        seen = {(e.get("title", ""), str(e.get("start", ""))[:16]) for e in events}
        for ev in apple:
            key = (ev.get("title", ""), str(ev.get("start", ""))[:16])
            if key not in seen:
                events.append(ev)
                seen.add(key)
        source = "ics+apple" if source == "ics" else "apple"
    events.sort(key=lambda e: e.get("start") or "")
    return source, events


def events_for_day(day_str: str, ics_url: str = "") -> list[dict[str, Any]]:
    """Return events whose start date matches ``YYYY-MM-DD``."""
    target = day_str.strip()[:10]
    _, all_events = combined_upcoming(ics_url=ics_url, window_hours=24 * 14)
    return [ev for ev in all_events if str(ev.get("start") or "").startswith(target)]
