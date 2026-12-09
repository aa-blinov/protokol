"""Tests for Ask across meetings, local LLM support, ICS calendar, and local MCP server."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import calendar_ics  # noqa: E402
import llm  # noqa: E402
import main as api  # noqa: E402
import mcp_server  # noqa: E402


SAMPLE_SESSIONS = [
    {
        "id": "s1",
        "name": "Планирование релиза",
        "createdAt": "2026-11-28T10:00:00+00:00",
        "folder": "Работа",
        "notes": [{"timeSec": 12, "text": "Дедлайн 5 декабря"}],
        "analysis": {
            "transcript": "Иван Петров сказал, что релиз выйдет 5 декабря.",
            "masked_text": "[PERSON_1] сказал, что релиз выйдет 5 декабря.",
            "entity_map": {"[PERSON_1]": "Иван Петров"},
            "segments": [
                {"speaker": 0, "label": "Иван", "start": 0.0, "end": 4.2, "offset": 0, "text": "Релиз выйдет 5 декабря."}
            ],
            "duration_sec": 12.0,
        },
        "summaries": {
            "decisions": {"reply": "Релиз 5 декабря, отвечает [PERSON_1].", "reply_unmasked": "Релиз 5 декабря, отвечает Иван Петров."}
        },
    },
    {
        "id": "s2",
        "name": "Обед с командой",
        "createdAt": "2026-11-27T10:00:00+00:00",
        "folder": "Личное",
        "analysis": {
            "transcript": "Обсудили пиццу и кофе.",
            "masked_text": "Обсудили пиццу и кофе.",
            "entity_map": {},
            "segments": [],
            "duration_sec": 5.0,
        },
        "summaries": {},
    },
]


class _NoNer:
    def predict(self, text):
        return []


def test_ask_across_meetings_masks_and_restores(monkeypatch):
    monkeypatch.setattr(api, "read_sessions", lambda: SAMPLE_SESSIONS)
    monkeypatch.setattr(api, "get_ner", lambda: _NoNer())
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")

    captured_prompts: list[str] = []

    def fake_complete(self, masked_text, model="", prompt=None, system="", **kwargs):
        captured_prompts.append(prompt or "")
        return llm.LlmResult(
            reply="По итогам встречи [1] за релиз отвечает [PERSON_1] (5 декабря).",
            model="test-model",
            tokens_in=100,
            tokens_out=20,
        )

    monkeypatch.setattr(llm.OpenRouterClient, "complete", fake_complete)

    with TestClient(api.app) as client:
        resp = client.post("/api/ask", json={"question": "Кто отвечает за релиз и когда дедлайн?"})

    assert resp.status_code == 200
    data = resp.json()
    assert "Иван Петров" in data["answer"]
    assert "[PERSON_1]" not in data["answer"]
    assert data["sources"][0]["session_id"] == "s1"
    # Raw PII must never be sent to the LLM prompt when mask_pii is enabled.
    assert "Иван Петров" not in captured_prompts[0]
    assert "[PERSON_1]" in captured_prompts[0]


def test_local_llm_client_allows_empty_key():
    assert llm.is_local_url("http://127.0.0.1:11434/v1")
    assert llm.is_local_url("http://localhost:1234/v1")
    assert not llm.is_local_url("https://openrouter.ai/api/v1")
    client = llm.OpenRouterClient("", "http://127.0.0.1:11434/v1")
    assert client.base_url == "http://127.0.0.1:11434/v1"


def test_calendar_ics_parser_extracts_events_and_attendees():
    ics = (
        "BEGIN:VCALENDAR\r\n"
        "BEGIN:VEVENT\r\n"
        "UID:ev-1\r\n"
        "SUMMARY:Синк по Protokolу\r\n"
        "DTSTART:20261129T100000Z\r\n"
        "DTEND:20261129T110000Z\r\n"
        'ATTENDEE;CN="Анна Смирнова":mailto:anna@example.com\r\n'
        "DESCRIPTION:Ссылка: https://meet.google.com/abc-defg-hij\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    events = calendar_ics.parse_ics(ics, now=datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc))
    assert len(events) == 1
    ev = events[0]
    assert ev["title"] == "Синк по Protokolу"
    assert ev["attendees"] == [{"name": "Анна Смирнова", "email": "anna@example.com"}]
    assert ev["meeting_link"] == "https://meet.google.com/abc-defg-hij"


def test_mcp_endpoint_lists_and_reads_meetings(monkeypatch):
    monkeypatch.setattr(api, "read_sessions", lambda: SAMPLE_SESSIONS)
    monkeypatch.setattr(api, "read_folders", lambda: ["Работа", "Личное"])

    with TestClient(api.app) as client:
        init = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}})
        assert init.status_code == 200
        assert init.json()["result"]["serverInfo"]["name"] == "protokol"

        tools = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = {t["name"] for t in tools.json()["result"]["tools"]}
        assert {"list_folders", "list_meetings", "get_meeting", "get_transcript", "search_meetings", "ask_meetings"} <= names

        folders_res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_folders", "arguments": {}}})
        folders = json.loads(folders_res.json()["result"]["content"][0]["text"])
        assert folders[0] == {"name": "Работа", "count": 1}

        tr_res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "get_transcript", "arguments": {"id": "s1"}}})
        assert "[00:00] Иван: Релиз выйдет 5 декабря." in tr_res.json()["result"]["content"][0]["text"]


def test_mcp_requires_api_token_for_transcript_access(monkeypatch):
    monkeypatch.setattr(api, "API_TOKEN", "launch-secret")
    monkeypatch.setattr(api, "read_sessions", lambda: SAMPLE_SESSIONS)
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_transcript", "arguments": {"id": "s1"}}}
    with TestClient(api.app) as client:
        denied = client.post("/mcp", json=payload)
        accepted = client.post("/mcp", json=payload, headers={"x-protokol-token": "launch-secret"})
        api_denied = client.get("/api/sessions")
        api_accepted = client.get("/api/sessions", headers={"x-protokol-token": "launch-secret"})
    assert denied.status_code == 401
    assert accepted.status_code == 200
    assert "Иван" in accepted.text
    assert api_denied.status_code == 401
    assert api_accepted.status_code == 200


def test_jargon_persists_and_enters_ask_prompt(monkeypatch):
    import settings as st_mod

    monkeypatch.setenv("LLM_JARGON", "Protokol, GigaAM")
    assert st_mod.current_jargon() == ["Protokol", "GigaAM"]

    monkeypatch.setattr(api, "read_sessions", lambda: SAMPLE_SESSIONS)
    monkeypatch.setattr(api, "get_ner", lambda: _NoNer())
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")

    captured: list[str] = []

    def fake_complete(self, masked_text, model="", prompt=None, system="", **kwargs):
        captured.append(prompt or "")
        return llm.LlmResult(reply="Ок [1]", model="m", tokens_in=10, tokens_out=5)

    monkeypatch.setattr(llm.OpenRouterClient, "complete", fake_complete)
    with TestClient(api.app) as client:
        resp = client.post("/api/ask", json={"question": "Что по релизу?"})
    assert resp.status_code == 200
    assert "Protokol, GigaAM" in captured[0]


def test_mcp_write_tools_require_opt_in(monkeypatch, tmp_path):
    sessions_box = [json.loads(json.dumps(SAMPLE_SESSIONS[0]))]
    api.storage.write_private(api._sessions_path(), json.dumps(sessions_box, ensure_ascii=False))
    monkeypatch.setenv("MCP_ALLOW_WRITE", "0")

    with TestClient(api.app) as client:
        denied = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "rename_meeting", "arguments": {"id": "s1", "title": "Новое"}}},
        )
        assert denied.json()["result"]["isError"] is True

        monkeypatch.setenv("MCP_ALLOW_WRITE", "1")
        ok = client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "rename_meeting", "arguments": {"id": "s1", "title": "Новое название"}}},
        )
        assert ok.json()["result"]["isError"] is False
        stored = json.loads(api._sessions_path().read_text(encoding="utf-8"))
        assert stored[0]["name"] == "Новое название"


def test_mcp_config_uses_current_executable_and_no_system_python():
    with TestClient(api.app) as client:
        resp = client.get("/api/mcp/config")
    assert resp.status_code == 200
    body = resp.json()
    cfg = body["mcpServers"]["protokol"]
    assert cfg["command"] == sys.executable
    assert cfg["args"]
    assert "[mcp_servers.protokol]" in body["codex_toml"]
    assert body["opencode_json"]["mcp"]["protokol"]["type"] == "local"
    assert "agy mcp add protokol" in body["agy_cli"]
    assert "codex mcp add protokol" in body["codex_cli"]


def test_mcp_install_for_all_agents(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    opencode_dir = tmp_path / ".config" / "opencode"
    opencode_dir.mkdir(parents=True)
    (opencode_dir / "opencode.jsonc").write_text('{\n  // comment\n  "theme": "dark",\n}\n', encoding="utf-8")
    codex_dir = tmp_path / ".codex"
    codex_dir.mkdir(parents=True)
    (codex_dir / "config.toml").write_text('model = "gpt-5"\n', encoding="utf-8")

    with TestClient(api.app) as client:
        for target in ("claude-code", "cursor", "codex", "opencode", "agy", "windsurf", "gemini-cli", "vscode"):
            resp = client.post("/api/mcp/install", json={"target": target})
            assert resp.status_code == 200, (target, resp.text)
        status = client.get("/api/mcp/install").json()
    for target in ("claude-code", "cursor", "codex", "opencode", "agy", "windsurf", "gemini-cli", "vscode"):
        assert status[target] is True
    assert "[mcp_servers.protokol]" in (codex_dir / "config.toml").read_text(encoding="utf-8")
    assert '"protokol"' in (opencode_dir / "opencode.jsonc").read_text(encoding="utf-8")
    assert '"protokol"' in (tmp_path / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8")
    assert '"servers"' in api._mcp_target_paths()["vscode"].read_text(encoding="utf-8")


def test_local_llm_runner_status_and_update_semver():
    assert api._parse_semver("v0.4.2") > api._parse_semver("0.4.1")
    with TestClient(api.app) as client:
        resp = client.get("/api/local-llm/runner")
    assert resp.status_code == 200
    body = resp.json()
    assert "llama_server_available" in body
    assert body["default_gguf"].endswith(".gguf")
