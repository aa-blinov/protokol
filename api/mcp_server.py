"""Local MCP (Model Context Protocol) JSON-RPC 2.0 server for Protokol meetings.

Exposes read-only tools over saved meetings, transcripts, folders, search,
cross-meeting Q&A, and optional iCalendar upcoming events. Can be mounted at
``POST /mcp`` in FastAPI or invoked directly over stdio by Claude / Cursor.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Callable

import ask as ask_mod
import audit
import calendar_ics
import config
import pii
import settings
import storage
from storage import write_private

SUPPORTED_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_folders",
        "description": "List meeting folders with meeting counts.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_meetings",
        "description": "List saved meetings (newest first) with optional query, folder, and limit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "folder": {"type": "string"},
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "get_meeting",
        "description": "Get one meeting's metadata, notes, and generated summaries.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
    {
        "name": "get_transcript",
        "description": "Get the speaker-labelled transcript for a meeting.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "format": {"type": "string", "enum": ["text", "lines"], "default": "text"},
            },
            "required": ["id"],
        },
    },
    {
        "name": "search_meetings",
        "description": "Search words across meeting titles, transcripts, notes, and summaries.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "folder": {"type": "string"},
                "limit": {"type": "integer", "default": 20},
            },
            "required": ["query"],
        },
    },
    {
        "name": "ask_meetings",
        "description": "Answer a question across meetings using the configured LLM and cite sources.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "folder": {"type": "string"},
                "meeting_ids": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["question"],
        },
    },
    {
        "name": "upcoming_meetings",
        "description": "List upcoming calendar meetings from ICS feed and/or macOS Calendar.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "calendar_day",
        "description": "List calendar events for a specific day (YYYY-MM-DD).",
        "inputSchema": {
            "type": "object",
            "properties": {"date": {"type": "string", "description": "Date like 2026-11-29"}},
            "required": ["date"],
        },
    },
]

WRITE_TOOLS: list[dict[str, Any]] = [
    {
        "name": "rename_meeting",
        "description": "Rename a saved meeting.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}, "title": {"type": "string"}},
            "required": ["id", "title"],
        },
    },
    {
        "name": "add_meeting_note",
        "description": "Add a timestamped note to a saved meeting.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "text": {"type": "string"},
                "time_sec": {"type": "integer", "default": 0},
            },
            "required": ["id", "text"],
        },
    },
    {
        "name": "trash_meeting",
        "description": "Move a meeting to the Trash (recoverable).",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
    {
        "name": "restore_meeting",
        "description": "Restore a meeting from the Trash.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
    {
        "name": "set_jargon",
        "description": "Save custom terms and proper names used in summaries and Ask.",
        "inputSchema": {
            "type": "object",
            "properties": {"terms": {"type": "array", "items": {"type": "string"}}},
            "required": ["terms"],
        },
    },
]


def _default_load_sessions() -> list[dict[str, Any]]:
    path = settings.settings_path().parent / "sessions.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _default_save_sessions(sessions: list[dict[str, Any]]) -> None:
    # The same file the app writes, so the same rules: 0600 and a rename into
    # place. `write_text` created it 0644 when the file was new and could leave a
    # half-written history behind if the process died mid-write.
    path = settings.settings_path().parent / "sessions.json"
    write_private(path, json.dumps(sessions, ensure_ascii=False))


def _default_mutate_sessions(mutator: Callable[[list[dict[str, Any]]], Any]) -> Any:
    """Run one MCP edit against a fresh, interprocess-locked history snapshot."""
    path = settings.settings_path().parent / "sessions.json"
    with storage.file_lock(path):
        sessions = _default_load_sessions()
        result = mutator(sessions)
        _default_save_sessions(sessions)
        return result


def _default_load_folders() -> list[str]:
    path = settings.settings_path().parent / "folders.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [str(x) for x in data] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _active_sessions(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in sessions if isinstance(s, dict) and not s.get("deletedAt")]


def _format_clock(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def _filter_sessions(
    sessions: list[dict[str, Any]],
    *,
    query: str = "",
    folder: str = "",
) -> list[dict[str, Any]]:
    needle = query.strip().lower()
    out: list[dict[str, Any]] = []
    for item in _active_sessions(sessions):
        if folder and folder != "__all__":
            if folder == "__none__":
                if item.get("folder"):
                    continue
            elif item.get("folder") != folder:
                continue
        if needle:
            analysis = item.get("analysis") or {}
            blob_parts = [
                item.get("name") or "",
                analysis.get("transcript") or "",
                " ".join(
                    s.get("reply_unmasked") or s.get("reply") or ""
                    for s in (item.get("summaries") or {}).values()
                    if isinstance(s, dict)
                ),
                " ".join(
                    n.get("text") or ""
                    for n in (item.get("notes") or [])
                    if isinstance(n, dict)
                ),
            ]
            if needle not in "\n".join(blob_parts).lower():
                continue
        out.append(item)
    return out


def _call_tool(
    name: str,
    arguments: dict[str, Any],
    *,
    load_sessions: Callable[[], list[dict[str, Any]]],
    save_sessions: Callable[[list[dict[str, Any]]], Any],
    load_folders: Callable[[], list[str]],
    mutate_sessions: Callable[[Callable[[list[dict[str, Any]]], Any]], Any] | None = None,
) -> tuple[Any, bool]:
    sessions = load_sessions()

    if name == "list_folders":
        active = _active_sessions(sessions)
        names = list(dict.fromkeys([*load_folders(), *(s.get("folder") for s in active if s.get("folder"))]))
        return [
            {"name": folder_name, "count": sum(1 for s in active if s.get("folder") == folder_name)}
            for folder_name in names
        ], False

    if name == "list_meetings":
        limit = max(1, min(100, int(arguments.get("limit") or 20)))
        items = _filter_sessions(
            sessions,
            query=str(arguments.get("query") or ""),
            folder=str(arguments.get("folder") or ""),
        )
        items.sort(key=lambda s: s.get("createdAt") or "", reverse=True)
        return [
            {
                "id": s.get("id"),
                "name": s.get("name"),
                "createdAt": s.get("createdAt"),
                "folder": s.get("folder") or None,
                "duration_sec": (s.get("analysis") or {}).get("duration_sec", 0),
                "summary_modes": list((s.get("summaries") or {}).keys()),
            }
            for s in items[:limit]
        ], False

    if name == "get_meeting":
        target_id = str(arguments.get("id") or "")
        match = next((s for s in _active_sessions(sessions) if s.get("id") == target_id), None)
        if not match:
            return {"error": f"Meeting not found: {target_id}"}, True
        summaries = {
            mode: (val.get("reply_unmasked") or val.get("reply") or "")
            for mode, val in (match.get("summaries") or {}).items()
            if isinstance(val, dict)
        }
        return {
            "id": match.get("id"),
            "name": match.get("name"),
            "createdAt": match.get("createdAt"),
            "folder": match.get("folder") or None,
            "duration_sec": (match.get("analysis") or {}).get("duration_sec", 0),
            "notes": match.get("notes") or [],
            "summaries": summaries,
        }, False

    if name == "get_transcript":
        target_id = str(arguments.get("id") or "")
        fmt = str(arguments.get("format") or "text")
        match = next((s for s in _active_sessions(sessions) if s.get("id") == target_id), None)
        if not match:
            return {"error": f"Meeting not found: {target_id}"}, True
        analysis = match.get("analysis") or {}
        segments = analysis.get("segments") or []
        if fmt == "lines":
            return [
                {
                    "start": seg.get("start", 0.0),
                    "end": seg.get("end", 0.0),
                    "speaker": seg.get("label") or f"Спикер {int(seg.get('speaker', 0)) + 1}",
                    "text": seg.get("text", ""),
                }
                for seg in segments
            ], False
        if segments:
            lines = []
            for seg in segments:
                speaker = seg.get("label") or f"Спикер {int(seg.get('speaker', 0)) + 1}"
                lines.append(f"[{_format_clock(seg.get('start', 0.0))}] {speaker}: {seg.get('text', '')}")
            return "\n".join(lines), False
        return analysis.get("transcript") or "", False

    if name == "search_meetings":
        query = str(arguments.get("query") or "").strip()
        if not query:
            return {"error": "query is required"}, True
        limit = max(1, min(100, int(arguments.get("limit") or 20)))
        items = _filter_sessions(sessions, query=query, folder=str(arguments.get("folder") or ""))
        needle = query.lower()
        results = []
        for s in items[:limit]:
            transcript = (s.get("analysis") or {}).get("transcript") or ""
            pos = transcript.lower().find(needle)
            snippet = ""
            if pos >= 0:
                start = max(0, pos - 80)
                end = min(len(transcript), pos + len(query) + 120)
                snippet = transcript[start:end].strip()
            results.append(
                {
                    "id": s.get("id"),
                    "name": s.get("name"),
                    "createdAt": s.get("createdAt"),
                    "snippet": snippet,
                }
            )
        return results, False

    if name == "ask_meetings":
        question = str(arguments.get("question") or "").strip()
        if not question:
            return {"error": "question is required"}, True
        key = settings.current_key()
        base_url = settings.current_base_url()
        if not key and not settings.is_local_llm(base_url):
            return {"error": "LLM API key or local LLM server is not configured"}, True
        return (
            ask_mod.ask_meetings(
                question,
                sessions,
                api_key=key,
                model=settings.current_model(),
                base_url=base_url,
                session_ids=arguments.get("meeting_ids"),
                folder=arguments.get("folder"),
                mask_pii=settings.mask_pii() or config.POLICY.mask_pii is True,
                masker=pii.mask_text,
            ),
            False,
        )

    if name == "upcoming_meetings":
        ics_url = settings.calendar_ics_url()
        source, events = calendar_ics.combined_upcoming(ics_url)
        return {"status": "ok" if (ics_url or events) else "unconfigured", "source": source, "events": events}, False

    if name == "calendar_day":
        day_str = str(arguments.get("date") or "").strip()
        if not day_str:
            return {"error": "date is required"}, True
        ics_url = settings.calendar_ics_url()
        return {"date": day_str[:10], "events": calendar_ics.events_for_day(day_str, ics_url)}, False

    if name in {"rename_meeting", "add_meeting_note", "trash_meeting", "restore_meeting", "set_jargon"}:
        if not settings.mcp_allow_write():
            return {"error": "MCP write tools are disabled in Settings (MCP_ALLOW_WRITE=0)"}, True

        if name == "set_jargon":
            terms = [str(t).strip() for t in (arguments.get("terms") or []) if str(t).strip()]
            settings.save_jargon(terms)
            audit.record("mcp.set_jargon", count=len(terms))
            return {"ok": True, "jargon": settings.current_jargon()}, False

        target_id = str(arguments.get("id") or "")

        def apply(current: list[dict[str, Any]]) -> tuple[Any, bool]:
            updated = False
            for item in current:
                if not isinstance(item, dict) or item.get("id") != target_id:
                    continue
                if name == "rename_meeting":
                    title = str(arguments.get("title") or "").strip()
                    if not title:
                        return {"error": "title is required"}, True
                    item["name"] = title
                    updated = True
                elif name == "add_meeting_note":
                    text = str(arguments.get("text") or "").strip()
                    if not text:
                        return {"error": "text is required"}, True
                    notes = item.setdefault("notes", [])
                    notes.append({"timeSec": max(0, int(arguments.get("time_sec") or 0)), "text": text})
                    updated = True
                elif name == "trash_meeting":
                    from datetime import datetime, timezone

                    item["deletedAt"] = datetime.now(timezone.utc).isoformat()
                    updated = True
                elif name == "restore_meeting":
                    item.pop("deletedAt", None)
                    updated = True
                break
            if not updated:
                return {"error": f"Meeting not found: {target_id}"}, True
            audit.record(f"mcp.{name}")
            return {"ok": True, "id": target_id}, False

        if mutate_sessions is not None:
            return mutate_sessions(apply)
        payload, is_error = apply(sessions)
        if not is_error:
            save_sessions(sessions)
        return payload, is_error

    return {"error": f"Unknown tool: {name}"}, True


def handle_jsonrpc(
    message: Any,
    *,
    load_sessions: Callable[[], list[dict[str, Any]]] = _default_load_sessions,
    save_sessions: Callable[[list[dict[str, Any]]], Any] = _default_save_sessions,
    load_folders: Callable[[], list[str]] = _default_load_folders,
    mutate_sessions: Callable[[Callable[[list[dict[str, Any]]], Any]], Any] | None = _default_mutate_sessions,
) -> dict[str, Any] | None:
    """Handle one JSON-RPC 2.0 MCP message. Returns ``None`` for notifications."""
    if not isinstance(message, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}

    req_id = message.get("id")
    method = message.get("method")
    params = message.get("params") if isinstance(message.get("params"), dict) else {}

    if req_id is None and isinstance(method, str) and method.startswith("notifications/"):
        return None

    if method == "initialize":
        asked = params.get("protocolVersion")
        version = asked if asked in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "protokol", "version": "1.3.5"},
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        tools = [*TOOLS, *WRITE_TOOLS] if settings.mcp_allow_write() else TOOLS
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        payload, is_error = _call_tool(
            tool_name,
            args,
            load_sessions=load_sessions,
            save_sessions=save_sessions,
            load_folders=load_folders,
            mutate_sessions=mutate_sessions,
        )
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"content": [{"type": "text", "text": text}], "isError": is_error},
        }

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def _desktop_support_dir() -> Path:
    """Electron's userData parent on each desktop platform."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support"
    if sys.platform == "win32":
        return Path(os.getenv("APPDATA") or (Path.home() / "AppData" / "Roaming"))
    return Path(os.getenv("XDG_CONFIG_HOME") or (Path.home() / ".config"))


def _ensure_frozen_env_file() -> None:
    """When invoked standalone (e.g. ``protokol-api --mcp``), point to Electron's userData/.env."""
    if os.getenv("PROTOKOL_ENV_FILE") or os.getenv("STTSHKA_ENV_FILE"):
        return
    if not getattr(sys, "frozen", False):
        return
    support = _desktop_support_dir()
    for folder_name in ("protokol-desktop", "sttshka-desktop", "Протокол"):
        candidate_dir = support / folder_name
        if (candidate_dir / "sessions.json").is_file() or (candidate_dir / ".env").is_file():
            os.environ["PROTOKOL_ENV_FILE"] = str(candidate_dir / ".env")
            return
    os.environ["PROTOKOL_ENV_FILE"] = str(support / "protokol-desktop" / ".env")


def main() -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    _ensure_frozen_env_file()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except ValueError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            resp = handle_jsonrpc(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
