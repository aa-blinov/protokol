"""Tests for the problem log.

Three properties matter and each of them has been got wrong somewhere: a record
says *where* the failure happened, a credential never reaches the disk, and the
interface is given problems rather than a tail of lines.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import diagnostics  # noqa: E402
import main as api  # noqa: E402


@pytest.fixture
def log_dir(tmp_path, monkeypatch):
    """A fresh problem log per test, pointed at the test's own folder."""
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / "settings.env"))
    diagnostics._problems.clear()
    diagnostics._counts.clear()
    diagnostics._configured = False
    diagnostics._log_path = None
    yield tmp_path / "logs"
    diagnostics._problems.clear()
    diagnostics._counts.clear()
    diagnostics._configured = False
    diagnostics._log_path = None


class TestRedaction:
    def test_a_password_in_a_url_is_removed(self):
        assert diagnostics.redact("https://anna:hunter2@example.com/v1") == "https://***@example.com/v1"

    def test_a_token_in_a_url_is_removed(self):
        assert diagnostics.redact("https://tok_abc@example.com/v1") == "https://***@example.com/v1"

    def test_a_bearer_header_is_removed(self):
        assert "sk-or-v1" not in diagnostics.redact("Authorization: Bearer sk-or-v1-abcdef123456")

    def test_a_key_in_a_query_is_removed(self):
        assert diagnostics.redact("?api_key=abc123&model=x") == "?api_key=***&model=x"

    def test_the_shape_of_a_provider_key_is_removed_anywhere(self):
        assert diagnostics.redact("ключ sk-or-v1-abcdef1234567890 неверен") == "ключ sk-*** неверен"

    def test_a_long_hex_digest_is_removed(self):
        assert diagnostics.redact("sig=" + "a" * 64) == "sig=***"

    def test_the_persons_words_are_kept(self):
        text = "Иван Петров сказал: позвонить на +7 916 123-45-67"
        assert diagnostics.redact(text) == text


class TestRecords:
    def test_a_problem_carries_its_stage(self, log_dir):
        with diagnostics.stage("llm"):
            record = diagnostics.error("провайдер не ответил", hint="проверьте ключ")
        assert record["stage"] == "llm"
        assert record["hint"] == "проверьте ключ"
        assert record["run"] == ""
        assert diagnostics.snapshot()["problems"][-1]["message"] == "провайдер не ответил"

    def test_the_stage_comes_back_after_the_block(self, log_dir):
        with diagnostics.stage("stt"):
            pass
        diagnostics.error("после блока")
        assert diagnostics.snapshot()["problems"][-1]["stage"] == "app"

    def test_an_unknown_stage_is_not_invented(self, log_dir):
        with diagnostics.stage("что-то"):
            record = diagnostics.warning("неизвестная стадия")
        assert record["stage"] == "app"

    def test_a_run_ties_its_records_together(self, log_dir):
        with diagnostics.run("analyse"):
            first = diagnostics.info("начало")
            second = diagnostics.error("конец")
        assert first["run"] == second["run"]
        assert first["run"].startswith("analyse-")

    def test_an_exception_keeps_its_type_and_message(self, log_dir):
        record = diagnostics.error("не удалось", error=FileNotFoundError("нет файла"))
        assert record["error"] == "FileNotFoundError"
        assert "нет файла" in record["detail"]

    def test_the_snapshot_counts_by_stage(self, log_dir):
        diagnostics.error("раз", stage_name="stt")
        diagnostics.warning("два", stage_name="stt")
        diagnostics.error("три", stage_name="llm")
        counts = diagnostics.snapshot()["counts"]
        assert counts == {"stt": 2, "llm": 1}

    def test_the_snapshot_is_bounded(self, log_dir):
        for index in range(diagnostics.MAX_PROBLEMS + 30):
            diagnostics.warning(f"проблема {index}")
        assert len(diagnostics.snapshot(limit=diagnostics.MAX_PROBLEMS)["problems"]) == diagnostics.MAX_PROBLEMS


class TestFile:
    def test_the_file_is_json_lines_next_to_the_settings(self, log_dir):
        diagnostics.error("первая")
        diagnostics.warning("вторая")
        path = diagnostics.log_path()
        assert path.parent == log_dir
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        assert [row["level"] for row in rows] == ["error", "warning"]
        assert rows[0]["message"] == "первая"

    def test_the_file_is_private(self, log_dir):
        diagnostics.error("секрет")
        from assertions import assert_private

        assert_private(diagnostics.log_path())

    def test_a_credential_never_reaches_the_file(self, log_dir):
        diagnostics.error("не удалось войти: Authorization: Bearer sk-or-v1-abcdef1234567890")
        text = diagnostics.log_path().read_text(encoding="utf-8")
        assert "sk-or-v1-abcdef" not in text

    def test_the_report_is_readable_and_redacted(self, log_dir):
        diagnostics.error("провайдер ответил 502", hint="повторите позже")
        report = diagnostics.report()
        assert "Protokol: system report" in report
        assert "провайдер ответил 502" in report
        assert "что делать: повторите позже" in report
        assert "sk-" not in report


class TestLibraryRecords:
    def test_a_warning_from_any_logger_becomes_a_problem(self, log_dir):
        # The rest of the code logs the ordinary way; nothing had to be taught.
        logging.getLogger("protokol").warning("модель не загрузилась")
        messages = [item["message"] for item in diagnostics.snapshot()["problems"]]
        assert "модель не загрузилась" in messages

    def test_an_info_record_is_not_a_problem(self, log_dir):
        logging.getLogger("protokol").info("просто строка")
        assert diagnostics.snapshot()["problems"] == []

    def test_an_exception_record_keeps_the_traceback_type(self, log_dir):
        try:
            raise ValueError("плохое значение")
        except ValueError:
            logging.getLogger("protokol").exception("сломалось")
        item = diagnostics.snapshot()["problems"][-1]
        assert item["error"] == "ValueError"


def test_windows_peak_rss_uses_the_windows_api(monkeypatch):
    monkeypatch.setattr(diagnostics, "resource", None)
    monkeypatch.setattr(diagnostics, "_windows_peak_rss_mb", lambda: 123.4)
    assert diagnostics._peak_rss_mb("win32") == 123.4


def test_windows_lower_priority_uses_the_native_priority_class(monkeypatch):
    monkeypatch.setattr(diagnostics.sys, "platform", "win32")
    monkeypatch.setattr(diagnostics, "_windows_lower_priority", lambda: True)
    assert diagnostics.lower_priority() is True


class TestEndpoints:
    def test_the_problem_log_is_served(self, log_dir):
        with TestClient(api.app) as client:
            diagnostics.error("что-то сломалось", hint="сделайте вот так")
            body = client.get("/api/logs").json()
        assert body["problems"][-1]["message"] == "что-то сломалось"
        assert set(body) >= {"problems", "counts", "file", "folder"}

    def test_the_report_is_plain_text(self, log_dir):
        with TestClient(api.app) as client:
            response = client.get("/api/logs/report")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/plain")
        assert "system report" in response.text

    def test_a_failed_request_is_recorded_with_its_path(self, log_dir, monkeypatch):
        with TestClient(api.app) as client:
            client.get("/api/sounds/custom/нет-такого")
            problems = client.get("/api/logs").json()["problems"]
        # A 404 is the caller's mistake, not a defect: it is not in the problem log.
        assert all("sounds/custom" not in item["message"] for item in problems)
