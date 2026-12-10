"""Native Windows keyboard helper used by the Electron shell.

The packaged sidecar is also the helper executable, so Windows builds need no
second binary. stdout is a JSON-lines protocol; diagnostics go to stderr.
"""

from __future__ import annotations

import json
import sys
import time

_MODIFIERS_SPOILING_PASTE = (0x10, 0x12, 0x5B, 0x5C)  # Shift, Alt, left/right Win
_FUNCTION_KEYS = tuple(range(0x70, 0x88))
_KEY_RELEASE_WAIT_S = 0.6

_KEY_CODES = {
    "ctrl": 0x11,
    "control": 0x11,
    "left_ctrl": 0xA2,
    "right_ctrl": 0xA3,
    "shift": 0x10,
    "left_shift": 0xA0,
    "right_shift": 0xA1,
    "alt": 0x12,
    "option": 0x12,
    "left_alt": 0xA4,
    "right_alt": 0xA5,
    "win": 0x5B,
    "windows": 0x5B,
    "left_win": 0x5B,
    "right_win": 0x5C,
    "space": 0x20,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "tab": 0x09,
    "backspace": 0x08,
    "delete": 0x2E,
    "insert": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "page_up": 0x21,
    "pagedown": 0x22,
    "page_down": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
}
for _number in range(1, 25):
    _KEY_CODES[f"f{_number}"] = 0x6F + _number


def _win32():
    import win32api
    import win32con

    return win32api, win32con


def parse_hotkey(spec: str) -> list[int]:
    """Translate an Electron accelerator or a named PTT key to virtual-key codes."""
    raw = (spec or "").strip()
    if not raw:
        raise ValueError("empty hotkey")
    aliases = {
        "RightCmd": "right_win",
        "RightAlt": "right_alt",
        "RightOption": "right_alt",
        "CommandOrControl": "ctrl",
        "Command": "win",
        "Option": "alt",
    }
    codes: list[int] = []
    for part in raw.split("+"):
        token = part.strip()
        token = aliases.get(token, token)
        code = _KEY_CODES.get(token.lower())
        if code is None and len(token) == 1:
            code = ord(token.upper())
        if code is None:
            raise ValueError(f"unsupported key: {part}")
        if code not in codes:
            codes.append(code)
    if not codes:
        raise ValueError("empty hotkey")
    return codes


def _is_down(win32api, code: int) -> bool:
    return bool(win32api.GetAsyncKeyState(code) & 0x8000)


def _wait_for_keys_up(win32api, codes: tuple[int, ...], timeout: float) -> list[int]:
    deadline = time.monotonic() + timeout
    while True:
        held = [code for code in codes if _is_down(win32api, code)]
        if not held or time.monotonic() >= deadline:
            return held
        time.sleep(0.01)


def _key_down(win32api, code: int) -> None:
    win32api.keybd_event(code, 0, 0, 0)


def _key_up(win32api, win32con, code: int) -> None:
    win32api.keybd_event(code, 0, win32con.KEYEVENTF_KEYUP, 0)


def send_paste() -> bool:
    """Send Ctrl+V without stealing modifiers from the person's own hotkey."""
    win32api, win32con = _win32()
    held = _wait_for_keys_up(win32api, _MODIFIERS_SPOILING_PASTE, _KEY_RELEASE_WAIT_S)
    if held:
        return False
    # A function key from the stop shortcut may still be repeating. Let it go
    # before the paste so it cannot arrive as a bare F3 in the focused app.
    _wait_for_keys_up(win32api, _FUNCTION_KEYS, _KEY_RELEASE_WAIT_S)
    ctrl_was_down = _is_down(win32api, win32con.VK_CONTROL)
    if not ctrl_was_down:
        _key_down(win32api, win32con.VK_CONTROL)
        time.sleep(0.01)
    _key_down(win32api, ord("V"))
    time.sleep(0.01)
    _key_up(win32api, win32con, ord("V"))
    if not ctrl_was_down:
        time.sleep(0.005)
        _key_up(win32api, win32con, win32con.VK_CONTROL)
    return True


def send_enter() -> bool:
    win32api, win32con = _win32()
    _key_down(win32api, win32con.VK_RETURN)
    time.sleep(0.01)
    _key_up(win32api, win32con, win32con.VK_RETURN)
    return True


def monitor_hotkey(spec: str, interval: float = 0.01) -> None:
    """Print one JSON line on each press/release edge of the requested combo."""
    win32api, _ = _win32()
    codes = parse_hotkey(spec)
    was_pressed = all(_is_down(win32api, code) for code in codes)
    while True:
        pressed = all(_is_down(win32api, code) for code in codes)
        if pressed != was_pressed:
            was_pressed = pressed
            print(json.dumps({"event": "down" if pressed else "up"}), flush=True)
        time.sleep(interval)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if sys.platform != "win32":
        print("windows_input is only available on Windows", file=sys.stderr)
        return 2
    try:
        if argv[:1] == ["--paste"]:
            ok = send_paste()
            print(json.dumps({"sent": ok}), flush=True)
            return 0 if ok else 1
        if argv[:1] == ["--enter"]:
            ok = send_enter()
            print(json.dumps({"sent": ok}), flush=True)
            return 0 if ok else 1
        if argv[:1] == ["--monitor"] and len(argv) == 2:
            monitor_hotkey(argv[1])
            return 0
        print("usage: protokol-api --paste | --enter | --monitor <hotkey>", file=sys.stderr)
        return 2
    except Exception as error:
        print(json.dumps({"error": str(error)}), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
