"""Windows keyboard helper behaviour, exercised with a fake Win32 API."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import windows_input


class Keyboard:
    def __init__(self, down=(), releases=None):
        self.down = set(down)
        self.releases = releases or {}
        self.events = []

    def GetAsyncKeyState(self, code):
        if code in self.releases:
            self.releases[code] -= 1
            if self.releases[code] <= 0:
                self.down.discard(code)
        return 0x8000 if code in self.down else 0

    def keybd_event(self, code, _scan, flags, _extra):
        self.events.append(("up" if flags else "down", code))


@pytest.fixture
def win32(monkeypatch):
    board = Keyboard()
    con = SimpleNamespace(VK_CONTROL=0x11, VK_RETURN=0x0D, KEYEVENTF_KEYUP=2)
    monkeypatch.setattr(windows_input, "_win32", lambda: (board, con))
    monkeypatch.setattr(windows_input.time, "sleep", lambda _seconds: None)
    return board


def test_hotkey_parser_accepts_electron_and_named_keys():
    assert windows_input.parse_hotkey("CommandOrControl+Shift+Space") == [0x11, 0x10, 0x20]
    assert windows_input.parse_hotkey("RightCmd") == [0x5C]
    assert windows_input.parse_hotkey("RightAlt") == [0xA5]
    assert windows_input.parse_hotkey("RightOption") == [0xA5]


def test_paste_presses_and_releases_ctrl_when_it_was_not_held(win32):
    assert windows_input.send_paste() is True
    assert win32.events == [("down", 0x11), ("down", ord("V")), ("up", ord("V")), ("up", 0x11)]


def test_paste_leaves_the_persons_ctrl_alone(win32):
    win32.down.add(0x11)
    assert windows_input.send_paste() is True
    assert win32.events == [("down", ord("V")), ("up", ord("V"))]


def test_paste_refuses_while_alt_is_held(win32):
    win32.down.add(0x12)
    assert windows_input.send_paste() is False
    assert win32.events == []


def test_paste_waits_for_a_repeating_function_key(win32):
    win32.down.update({0x11, 0x72})
    win32.releases[0x72] = 2
    assert windows_input.send_paste() is True
    assert 0x72 not in win32.down
    assert win32.events == [("down", ord("V")), ("up", ord("V"))]
