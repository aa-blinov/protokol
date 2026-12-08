"""Shared test set-up: every test gets its own settings folder.

The settings folder holds the key, the history, the licence and the trial marker.
Without this, a test that reaches the health check would write those files next to
the repository's .env, and a test run could touch the user's own data.
"""

import pytest


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("PROTOKOL_ENV_FILE", str(tmp_path / ".env"))
    # Never touch the developer's real Keychain from a test run. The production
    # path is exercised through a fake backend in test_keychain.py.
    monkeypatch.setenv("PROTOKOL_KEYCHAIN_DISABLE", "1")
    # Commercial builds enforce licences by default. Individual licence tests turn
    # this back on explicitly; the rest of the suite exercises behaviour, not sales.
    import config
    monkeypatch.setattr(config, "LICENSING_ENABLED", False)
    yield tmp_path
