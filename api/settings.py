"""Runtime settings the user can change from the app: the OpenRouter key and the
chat model.

Both live in the same file the desktop shell already pointed PROTOKOL_ENV_FILE at
(userData/.env), because that is what `config._load_env_file` reads on start.
Keeping one file means an app that starts from the settings dialog and an app
that starts from a shell behave the same.

Saving takes effect without a restart: the values are written to the file *and*
pushed into os.environ and onto `config`, so `get_llm()` picks up a key that was
typed a second ago.

The key is never sent back to the browser. Callers get a hint -- first and last
few characters -- which is enough to tell two keys apart and useless if the
response is intercepted.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

import config
from storage import write_private

KEY_ENV = "OPENROUTER_API_KEY"
KEY_STATE_ENV = "LLM_KEY_STATE"
MODEL_ENV = "LLM_MODEL"
BASE_URL_ENV = "OPENROUTER_BASE_URL"
PRESET_ENV = "LLM_PRESET"
EXTRA_ENV = "LLM_EXTRA"
KEYS_ENV = "LLM_PROVIDER_KEYS"
CALENDAR_ICS_ENV = "CALENDAR_ICS_URL"
JARGON_ENV = "LLM_JARGON"
MCP_WRITE_ENV = "MCP_ALLOW_WRITE"

KEY_PAGE = "https://openrouter.ai/keys"
CREDITS_PAGE = "https://openrouter.ai/credits"
DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"


def settings_path() -> Path:
    """Where the key, the model and the API address live on disk."""
    raw = os.getenv("PROTOKOL_ENV_FILE") or os.getenv("STTSHKA_ENV_FILE")
    return Path(raw) if raw else (Path(__file__).resolve().parents[1] / ".env")


def current_base_url() -> str:
    """API address in force. OpenRouter unless the user pointed it elsewhere."""
    return (os.getenv(BASE_URL_ENV) or config.OPENROUTER_BASE_URL or DEFAULT_BASE_URL).strip()


def is_openrouter(base_url: str | None = None) -> bool:
    """OpenRouter is the default provider; it is also the only one whose balance
    can be read, which is why the credits call is provider-specific."""
    return "openrouter.ai" in (base_url or current_base_url()).lower()


@dataclass(frozen=True)
class KeyHint:
    """Enough to recognise a key without disclosing it."""

    masked: str
    tail: str

    @classmethod
    def of(cls, key: str) -> "KeyHint":
        key = (key or "").strip()
        if not key:
            return cls("", "")
        head = key[: min(11, len(key) - 4)] if len(key) > 15 else key[:4]
        return cls(f"{head}…{key[-4:]}" if len(key) > 15 else key, key[-4:])


def current_key() -> str:
    """The key in force right now: the environment wins over Keychain."""
    from keychain import get, set
    legacy = _take_secret_from_settings(KEY_ENV)
    if legacy:
        set("llm:" + current_base_url().rstrip("/"), legacy)
    env_key = (os.getenv(KEY_ENV) or config.OPENROUTER_API_KEY or "").strip()
    return env_key or legacy or get("llm:" + current_base_url().rstrip("/"))


def current_key_state() -> str:
    """Whether the configured model can be used without another settings step.

    A stored key is not a working key. Older installations have no state marker,
    so they start as unverified and the interface asks for a connection check
    instead of sending a request that is already known to be unwanted.
    """
    if is_local_llm():
        return "local"
    if not current_key():
        return "missing"
    state = os.getenv(KEY_STATE_ENV, "").strip().lower()
    return state if state in ("valid", "invalid", "unverified") else "unverified"


def save_key_state(state: str) -> None:
    clean = state if state in ("valid", "invalid", "unverified") else "unverified"
    _save_env_value(KEY_STATE_ENV, clean)


def _take_secret_from_settings(name: str) -> str:
    """Remove one legacy plaintext secret and return it for Keychain migration."""
    path = settings_path()
    if not path.is_file():
        return ""
    value = ""
    kept: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() == name:
            value = stripped.partition("=")[2].strip().strip("'\"")
        else:
            kept.append(line)
    if value:
        write_private(path, "\n".join(kept).rstrip() + ("\n" if kept else ""))
    return value


def _remove_secret_from_settings(name: str) -> None:
    _take_secret_from_settings(name)


def provider_keys() -> dict[str, str]:
    """Keys kept per address, so switching service and back costs nothing.

    One JSON line rather than a file per provider: the settings file already
    exists, already ships with the app, and is already the thing someone may
    edit by hand.
    """
    raw = (os.getenv(KEYS_ENV) or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    if not isinstance(data, dict):
        return {}
    addresses = [str(address).strip().rstrip("/") for address in data if str(address).strip()]
    from keychain import get, set
    values = {address: str(data.get(address, "")).strip() for address in addresses}
    for address, secret in values.items():
        if secret: set("llm:" + address, secret)
    if any(values.values()):
        os.environ[KEYS_ENV] = json.dumps({address: "" for address in addresses})
        _remove_secret_from_settings(KEYS_ENV)
    return {address: get("llm:" + address) for address in addresses if get("llm:" + address)}


def key_for(base_url: str = "") -> str:
    """The key saved for this address, if there is one.

    Falls back to the key in force when the address is the one already in force.
    That is what makes a settings file written before this map existed keep
    working: the single key belongs to whatever address is configured, and only
    the map needs filling in from the next save onwards.
    """
    address = (base_url.strip() or current_base_url()).rstrip("/")
    saved = provider_keys()
    if address in saved:
        return saved[address]
    return current_key() if address == current_base_url().rstrip("/") else ""


def current_model() -> str:
    return (os.getenv(MODEL_ENV) or config.DEFAULT_LLM_MODEL).strip()


def write_pair(
    key: str,
    model: str,
    base_url: str = "",
    preset: str = "",
    extra: str | None = None,
    keys_json: str = "",
    keep_key: bool = True,
) -> Path:
    """Persist the three values, leaving any other line in the file untouched.

    An empty argument means "keep what is stored", not "erase it". The dialog
    sends an empty key whenever the user only changes the model, and writing the
    file from the arguments alone would silently drop a key that is still valid.
    """
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    kept: list[str] = []
    stored: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            name = stripped.partition("=")[0].strip()
            if name in (KEY_ENV, MODEL_ENV, BASE_URL_ENV, PRESET_ENV, EXTRA_ENV, KEYS_ENV):
                stored[name] = stripped.partition("=")[2].strip().strip("'\"")
                continue
            kept.append(stripped)
    resolved = {
        MODEL_ENV: model.strip() or stored.get(MODEL_ENV, ""),
        BASE_URL_ENV: base_url.strip() or stored.get(BASE_URL_ENV, ""),
        PRESET_ENV: preset.strip() or stored.get(PRESET_ENV, ""),
        # `extra` is the one field where empty means "erase", not "keep": it is
        # a free-text box the user clears when the requirement no longer applies.
        # Everything else is a key or a value they are unlikely to blank.
        EXTRA_ENV: (extra or "").strip() if extra is not None else stored.get(EXTRA_ENV, ""),
    }
    from keychain import set
    if key.strip(): set("llm:" + (base_url.strip() or current_base_url()).rstrip("/"), key.strip())
    if not keep_key: set("llm:" + (base_url.strip() or current_base_url()).rstrip("/"), "")
    if keys_json.strip():
        try:
            values = json.loads(keys_json)
            for address, secret in values.items():
                if secret: set("llm:" + address.rstrip("/"), secret)
            resolved[KEYS_ENV] = json.dumps({address.rstrip("/"): "" for address in values}, sort_keys=True)
        except (ValueError, AttributeError): pass
    resolved[KEY_ENV] = ""
    for name, value in resolved.items():
        if value:
            kept.append(f"{name}={value}")
    write_private(path, "\n".join(kept) + "\n")
    return path


def apply(
    key: str,
    model: str,
    base_url: str = "",
    preset: str = "",
    extra: str | None = None,
    keys_json: str = "",
    keep_key: bool = True,
) -> None:
    """Push the values into the live process so no restart is needed."""
    if key:
        os.environ[KEY_ENV] = key
        config.OPENROUTER_API_KEY = key
    if model:
        os.environ[MODEL_ENV] = model
        config.DEFAULT_LLM_MODEL = model
    if base_url:
        os.environ[BASE_URL_ENV] = base_url
        config.OPENROUTER_BASE_URL = base_url
    if preset:
        os.environ[PRESET_ENV] = preset
    if extra is not None:
        os.environ[EXTRA_ENV] = extra
    if keys_json:
        try:
            os.environ[KEYS_ENV] = json.dumps({address.rstrip("/"): "" for address in json.loads(keys_json)}, sort_keys=True)
        except (ValueError, AttributeError):
            os.environ.pop(KEYS_ENV, None)
    if not keep_key:
        os.environ.pop(KEY_ENV, None)
        config.OPENROUTER_API_KEY = ""


def save(
    key: str,
    model: str,
    base_url: str = "",
    preset: str = "",
    extra: str | None = None,
) -> None:
    address = (base_url.strip() or current_base_url()).rstrip("/")
    switching = address != current_base_url().rstrip("/")

    # The key in force belongs to the address in force. When the address changes
    # and nothing was typed, what belongs in force is that address's own key --
    # including none at all, rather than the previous service's key offered to a
    # service it was never issued by. Every key stays in the map either way, so
    # coming back is a matter of picking the service again.
    active = key.strip() or (key_for(address) if switching else "")
    keep = not switching or bool(active)

    merged = dict(provider_keys())
    # File the key in force under the address in force *before* the address
    # changes. A settings file written before this map existed holds one key and
    # no map, and moving away from its service would drop that key for good,
    # with nothing left to come back to.
    current_address = current_base_url().rstrip("/")
    if current_key() and current_address not in merged:
        merged[current_address] = current_key()
    if active:
        merged[address] = active
    keys_json = json.dumps(merged, ensure_ascii=False, sort_keys=True) if merged else ""

    write_pair(active, model, base_url, preset, extra, keys_json, keep_key=keep)
    apply(active, model, base_url, preset, extra, keys_json, keep_key=keep)
    if active:
        save_key_state("unverified")
    elif not keep:
        save_key_state("missing")


def current_preset() -> str:
    from llm import DEFAULT_PRESET

    return (os.getenv(PRESET_ENV) or DEFAULT_PRESET).strip()


def current_extra() -> str:
    return (os.getenv(EXTRA_ENV) or "").strip()


RETENTION_ENV = "RETENTION_DAYS"
MASK_PII_ENV = "MASK_PII"
THEME_ENV = "UI_THEME"
STT_MODEL_ENV = "STT_MODEL"
# Remote recognition, the one path that sends the recording itself out. Kept under
# its own names so that switching the engine never overwrites the on-device model
# choice, and so a stray STT_MODEL from an old file cannot be read as a remote one.
STT_ENGINE_ENV = "STT_ENGINE"
STT_REMOTE_URL_ENV = "STT_REMOTE_BASE_URL"
STT_REMOTE_KEY_ENV = "STT_REMOTE_API_KEY"
STT_REMOTE_MODEL_ENV = "STT_REMOTE_MODEL"
STT_REMOTE_LANGUAGE_ENV = "STT_REMOTE_LANGUAGE"
STT_REMOTE_PROVIDER_ENV = "STT_REMOTE_PROVIDER"
# The dialects `api/remote_stt.py` knows. The first is the default: it covers every
# service that speaks the OpenAI transcription shape.
STT_REMOTE_PROVIDERS = ("openai", "deepgram", "elevenlabs")
STT_ENGINES = ("local", "remote")
DICTATION_HOTKEY_ENV = "DICTATION_HOTKEY"
DICTATION_PASTE_ENV = "DICTATION_AUTO_PASTE"
DICTATION_MODE_ENV = "DICTATION_MODE"
DICTATION_PRESET_ENV = "DICTATION_PRESET"
DICTATION_SOUND_ENV = "DICTATION_SOUND"
DICTATION_MIC_ID_ENV = "DICTATION_MIC_ID"
DICTATION_CUSTOM_PROMPT_ENV = "DICTATION_CUSTOM_PROMPT"
DICTATION_VAD_ENV = "DICTATION_VAD"
DICTATION_MUTE_OUTPUT_ENV = "DICTATION_MUTE_OUTPUT"
DICTATION_MIN_HOLD_MS_ENV = "DICTATION_MIN_HOLD_MS"
DICTATION_CANCEL_KEY_ENV = "DICTATION_CANCEL_KEY"
DICTATION_QUIET_HOURS_ENABLED_ENV = "DICTATION_QUIET_HOURS_ENABLED"
DICTATION_QUIET_HOURS_START_ENV = "DICTATION_QUIET_HOURS_START"
DICTATION_QUIET_HOURS_END_ENV = "DICTATION_QUIET_HOURS_END"
DICTATION_PASTE_DELAY_MS_ENV = "DICTATION_PASTE_DELAY_MS"
START_AT_LOGIN_ENV = "START_AT_LOGIN"
TEXT_SCALE_ENV = "UI_TEXT_SCALE"
UI_LANGUAGE_ENV = "UI_LANGUAGE"

#: English is the product default; Russian remains an explicit optional choice.
#: Anything unrecognised in an old settings file falls back to English.
UI_LANGUAGES = ("en", "ru")
DICTATION_MAX_SECONDS_ENV = "DICTATION_MAX_SECONDS"

#: The interface scale. 1.0 is the design baseline: below it the small labels
#: stop being legible, and above 1.75 the type scale no longer fits the cards.
TEXT_SCALE_MIN = 0.85
TEXT_SCALE_MAX = 1.75

#: A dictation that runs longer than this was forgotten, not spoken into. Five
#: minutes is far past any single dictation and short enough that a key stuck
#: under a palm does not leave an hour of the room on disk.
DICTATION_MAX_SECONDS_DEFAULT = 300


def _save_env_value(env_name: str, value: str) -> None:
    path = settings_path()
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() != env_name:
                kept.append(stripped)
    kept.append(f"{env_name}={value}")
    os.environ[env_name] = value
    write_private(path, "\n".join(kept) + "\n")


def default_dictation_hotkey() -> str:
    # A single right-hand modifier held down is the gesture dictation keys are
    # reached for; both platforms have a native hold helper that sees it.
    if sys.platform == "darwin":
        return "RightCmd"
    if sys.platform == "win32":
        return "RightAlt"
    return "CommandOrControl+Shift+Space"


def current_dictation_hotkey() -> str:
    return (os.getenv(DICTATION_HOTKEY_ENV, default_dictation_hotkey()) or default_dictation_hotkey()).strip()


def save_dictation_hotkey(hotkey: str) -> None:
    clean = (hotkey or default_dictation_hotkey()).strip() or default_dictation_hotkey()
    _save_env_value(DICTATION_HOTKEY_ENV, clean)


def dictation_auto_paste() -> bool:
    raw = os.getenv(DICTATION_PASTE_ENV, "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def save_dictation_auto_paste(enabled: bool) -> None:
    _save_env_value(DICTATION_PASTE_ENV, "1" if enabled else "0")


def default_dictation_mode() -> str:
    return "hold" if sys.platform in ("darwin", "win32") else "toggle"


def current_dictation_mode() -> str:
    fallback = default_dictation_mode()
    val = (os.getenv(DICTATION_MODE_ENV, fallback) or fallback).strip().lower()
    return val if val in ("toggle", "hold", "silence") else fallback


def save_dictation_mode(mode: str) -> None:
    clean = mode if mode in ("toggle", "hold", "silence") else default_dictation_mode()
    _save_env_value(DICTATION_MODE_ENV, clean)


def current_dictation_preset() -> str:
    val = (os.getenv(DICTATION_PRESET_ENV, "none") or "none").strip().lower()
    return val if val in ("none", "clean", "message", "task", "custom") else "none"


def save_dictation_preset(preset: str) -> None:
    clean = preset if preset in ("none", "clean", "message", "task", "custom") else "none"
    _save_env_value(DICTATION_PRESET_ENV, clean)


#: The id of a sound set, `custom` for a pair the person made, or `none`. `soft`
#: and `click` are what earlier builds wrote; they are still read, and
#: `sounds.py` maps them onto a set.
SOUND_VALUES = ("none", "custom", "warm", "wood", "droplet", "chime", "chord", "tick", "glass", "soft", "click")


def current_dictation_sound() -> str:
    val = (os.getenv(DICTATION_SOUND_ENV, "warm") or "warm").strip().lower()
    return val if val in SOUND_VALUES else "warm"


def save_dictation_sound(sound: str) -> None:
    clean = sound if sound in SOUND_VALUES else "warm"
    _save_env_value(DICTATION_SOUND_ENV, clean)


def current_ui_language() -> str:
    """Which language the interface speaks: `en` by default, or `ru`."""
    raw = (os.getenv(UI_LANGUAGE_ENV, "en") or "en").strip().lower()
    return raw if raw in UI_LANGUAGES else "en"


def save_ui_language(value: str) -> None:
    clean = (value or "en").strip().lower()
    _save_env_value(UI_LANGUAGE_ENV, clean if clean in UI_LANGUAGES else "en")


def current_text_scale() -> float:
    """The interface scale the person chose, clamped to something usable."""
    try:
        value = float(os.getenv(TEXT_SCALE_ENV, "1"))
    except (TypeError, ValueError):
        return 1.0
    return round(min(TEXT_SCALE_MAX, max(TEXT_SCALE_MIN, value)), 2)


def save_text_scale(value: float) -> None:
    clean = round(min(TEXT_SCALE_MAX, max(TEXT_SCALE_MIN, float(value or 1))), 2)
    _save_env_value(TEXT_SCALE_ENV, f"{clean:g}")


def current_dictation_max_seconds() -> int:
    """How long a dictation may run before it stops itself. Zero means no limit."""
    raw = (os.getenv(DICTATION_MAX_SECONDS_ENV, str(DICTATION_MAX_SECONDS_DEFAULT)) or "").strip()
    try:
        value = int(raw)
    except ValueError:
        return DICTATION_MAX_SECONDS_DEFAULT
    return value if 0 <= value <= 3600 else DICTATION_MAX_SECONDS_DEFAULT


def save_dictation_max_seconds(seconds: int) -> None:
    _save_env_value(DICTATION_MAX_SECONDS_ENV, str(max(0, min(3600, int(seconds or 0)))))


def save_dictation_mic_id(mic_id: str) -> None:
    _save_env_value(DICTATION_MIC_ID_ENV, (mic_id or "").strip())


def current_dictation_mic_id() -> str:
    return (os.getenv(DICTATION_MIC_ID_ENV, "") or "").strip()


def current_dictation_custom_prompt() -> str:
    return (os.getenv(DICTATION_CUSTOM_PROMPT_ENV, "") or "").strip()


def save_dictation_custom_prompt(prompt: str) -> None:
    # Keep single-line in .env by escaping newlines.
    clean = (prompt or "").strip().replace("\r\n", "\n").replace("\n", "\\n")
    _save_env_value(DICTATION_CUSTOM_PROMPT_ENV, clean)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    try:
        val = int((os.getenv(name) or str(default)).strip())
    except ValueError:
        return default
    return max(lo, min(hi, val))


def dictation_vad() -> bool:
    return _env_bool(DICTATION_VAD_ENV, False)


def save_dictation_vad(enabled: bool) -> None:
    _save_env_value(DICTATION_VAD_ENV, "1" if enabled else "0")


def dictation_mute_output() -> bool:
    return _env_bool(DICTATION_MUTE_OUTPUT_ENV, False)


def save_dictation_mute_output(enabled: bool) -> None:
    _save_env_value(DICTATION_MUTE_OUTPUT_ENV, "1" if enabled else "0")


def dictation_min_hold_ms() -> int:
    return _env_int(DICTATION_MIN_HOLD_MS_ENV, 200, 0, 2000)


def save_dictation_min_hold_ms(ms: int) -> None:
    _save_env_value(DICTATION_MIN_HOLD_MS_ENV, str(max(0, min(2000, int(ms)))))


def dictation_cancel_key() -> str:
    val = os.getenv(DICTATION_CANCEL_KEY_ENV)
    if val is None:
        return "Escape"
    return val.strip()


def save_dictation_cancel_key(key: str) -> None:
    _save_env_value(DICTATION_CANCEL_KEY_ENV, (key or "").strip())


def dictation_quiet_hours_enabled() -> bool:
    return _env_bool(DICTATION_QUIET_HOURS_ENABLED_ENV, False)


def save_dictation_quiet_hours_enabled(enabled: bool) -> None:
    _save_env_value(DICTATION_QUIET_HOURS_ENABLED_ENV, "1" if enabled else "0")


def dictation_quiet_hours_start() -> str:
    return (os.getenv(DICTATION_QUIET_HOURS_START_ENV, "22:00") or "22:00").strip()


def save_dictation_quiet_hours_start(value: str) -> None:
    _save_env_value(DICTATION_QUIET_HOURS_START_ENV, (value or "22:00").strip() or "22:00")


def dictation_quiet_hours_end() -> str:
    return (os.getenv(DICTATION_QUIET_HOURS_END_ENV, "08:00") or "08:00").strip()


def save_dictation_quiet_hours_end(value: str) -> None:
    _save_env_value(DICTATION_QUIET_HOURS_END_ENV, (value or "08:00").strip() or "08:00")


def dictation_paste_delay_ms() -> int:
    return _env_int(DICTATION_PASTE_DELAY_MS_ENV, 50, 0, 1000)


def save_dictation_paste_delay_ms(ms: int) -> None:
    _save_env_value(DICTATION_PASTE_DELAY_MS_ENV, str(max(0, min(1000, int(ms)))))


def start_at_login() -> bool:
    raw = os.getenv(START_AT_LOGIN_ENV, "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def save_start_at_login(enabled: bool) -> None:
    _save_env_value(START_AT_LOGIN_ENV, "1" if enabled else "0")


def current_stt_model() -> str:
    return (os.getenv(STT_MODEL_ENV, "stt") or "stt").strip() or "stt"


def save_stt_model(model_id: str) -> None:
    clean = (model_id or "stt").strip() or "stt"
    path = settings_path()
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() != STT_MODEL_ENV:
                kept.append(stripped)
    kept.append(f"{STT_MODEL_ENV}={clean}")
    os.environ[STT_MODEL_ENV] = clean
    write_private(path, "\n".join(kept) + "\n")


def current_stt_engine() -> str:
    """`local` (on this Mac) or `remote` (an OpenAI-compatible service).

    Anything unrecognised is `local`: a typo in a file must not start sending
    recordings to a service nobody chose.
    """
    raw = (os.getenv(STT_ENGINE_ENV, "local") or "local").strip().lower()
    return raw if raw in STT_ENGINES else "local"


def save_stt_engine(engine: str) -> None:
    clean = engine.strip().lower()
    _save_env_value(STT_ENGINE_ENV, clean if clean in STT_ENGINES else "local")


def current_stt_remote_url() -> str:
    return (os.getenv(STT_REMOTE_URL_ENV, "") or "").strip()


def current_stt_remote_key() -> str:
    from keychain import get, set
    legacy = _take_secret_from_settings(STT_REMOTE_KEY_ENV)
    if legacy:
        set("stt:remote", legacy)
    env_key = (os.getenv(STT_REMOTE_KEY_ENV, "") or "").strip()
    return env_key or legacy or get("stt:remote")


def current_stt_remote_provider() -> str:
    """Which dialect the remote service speaks; anything unknown means OpenAI."""
    raw = (os.getenv(STT_REMOTE_PROVIDER_ENV, "openai") or "openai").strip().lower()
    return raw if raw in STT_REMOTE_PROVIDERS else "openai"


def save_stt_remote_provider(provider: str) -> None:
    clean = provider.strip().lower()
    _save_env_value(
        STT_REMOTE_PROVIDER_ENV, clean if clean in STT_REMOTE_PROVIDERS else "openai"
    )


def current_stt_remote_model() -> str:
    return (os.getenv(STT_REMOTE_MODEL_ENV, "") or "").strip()


def current_stt_remote_language() -> str:
    """The language hint sent to the service; `ru` unless the file says otherwise.

    Whisper-style models autodetect, and one misdetected minute costs the whole
    transcript, so the language is named rather than guessed.
    """
    return (os.getenv(STT_REMOTE_LANGUAGE_ENV, "ru") or "").strip()


def stt_remote_key_hint() -> str:
    """First and last four characters, like the summary key's hint."""
    key = current_stt_remote_key()
    if not key:
        return ""
    if len(key) <= 10:
        return "…"
    return f"{key[:4]}…{key[-4:]}"


def save_stt_remote(url: str, key: str, model: str, keep_key: bool = True) -> None:
    """Store the service, its key and its model.

    An empty key keeps the stored one, exactly like the summary key: the dialog
    sends an empty field when only the model changed.
    """
    if url.strip():
        _save_env_value(STT_REMOTE_URL_ENV, url.strip().rstrip("/"))
    if model.strip():
        _save_env_value(STT_REMOTE_MODEL_ENV, model.strip())
    if key.strip():
        from keychain import set
        set("stt:remote", key.strip())
        os.environ.pop(STT_REMOTE_KEY_ENV, None)
        _remove_secret_from_settings(STT_REMOTE_KEY_ENV)
    elif not keep_key:
        from keychain import set
        set("stt:remote", "")
        os.environ.pop(STT_REMOTE_KEY_ENV, None)
        _remove_secret_from_settings(STT_REMOTE_KEY_ENV)


def current_theme() -> str:
    val = (os.getenv(THEME_ENV, "system") or "system").strip().lower()
    if val in ("light", "dark"):
        return val
    return "system"


def save_theme(mode: str) -> None:
    """Store the choice: `system` follows macOS, the other two pin it.

    `system` is not "no value": it is the default, and it has to survive the next
    launch, which is why it is written down rather than left out.
    """
    clean = mode if mode in ("light", "dark", "system") else "system"
    path = settings_path()
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() != THEME_ENV:
                kept.append(stripped)
    kept.append(f"{THEME_ENV}={clean}")
    os.environ[THEME_ENV] = clean
    write_private(path, "\n".join(kept) + "\n")


def calendar_ics_url() -> str:
    return (os.getenv(CALENDAR_ICS_ENV, "") or "").strip()


def save_calendar_ics_url(url: str) -> None:
    clean = (url or "").strip()
    path = settings_path()
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() != CALENDAR_ICS_ENV:
                kept.append(stripped)
    if clean:
        kept.append(f"{CALENDAR_ICS_ENV}={clean}")
        os.environ[CALENDAR_ICS_ENV] = clean
    else:
        os.environ.pop(CALENDAR_ICS_ENV, None)
    write_private(path, "\n".join(kept) + "\n")


def current_jargon() -> list[str]:
    raw = (os.getenv(JARGON_ENV, "") or "").strip()
    if not raw:
        return []
    return [part.strip() for part in raw.replace("\n", ",").split(",") if part.strip()]


def save_jargon(terms: list[str]) -> None:
    cleaned = [t.strip() for t in terms if isinstance(t, str) and t.strip()]
    joined = ", ".join(dict.fromkeys(cleaned))
    path = settings_path()
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() != JARGON_ENV:
                kept.append(stripped)
    if joined:
        kept.append(f"{JARGON_ENV}={joined}")
        os.environ[JARGON_ENV] = joined
    else:
        os.environ.pop(JARGON_ENV, None)
    write_private(path, "\n".join(kept) + "\n")


def mcp_allow_write() -> bool:
    raw = (os.getenv(MCP_WRITE_ENV, "0") or "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def save_mcp_allow_write(enabled: bool) -> None:
    path = settings_path()
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() != MCP_WRITE_ENV:
                kept.append(stripped)
    val = "1" if enabled else "0"
    kept.append(f"{MCP_WRITE_ENV}={val}")
    os.environ[MCP_WRITE_ENV] = val
    write_private(path, "\n".join(kept) + "\n")


def mask_pii() -> bool:
    """Whether NER and rule-based PII masking is enabled (enabled by default)."""
    raw = (os.getenv(MASK_PII_ENV, "1") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def save_mask_pii(enabled: bool) -> None:
    """Persist PII masking toggle in the settings file."""
    path = settings_path()
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() != MASK_PII_ENV:
                kept.append(stripped)
    value = "1" if enabled else "0"
    kept.append(f"{MASK_PII_ENV}={value}")
    os.environ[MASK_PII_ENV] = value
    write_private(path, "\n".join(kept) + "\n")


def retention_days() -> int:
    """Days of history to keep. The organisation's number wins; then the user's own; 0 keeps all."""
    if config.POLICY.retention_days:
        return config.POLICY.retention_days
    try:
        return max(0, int(os.getenv(RETENTION_ENV, "0") or 0))
    except ValueError:
        return 0


def save_retention(days: int) -> None:
    """Keep the user's own retention in the settings file. Zero keeps everything."""
    path = settings_path()
    kept: list[str] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and stripped.partition("=")[0].strip() != RETENTION_ENV:
                kept.append(stripped)
    if days > 0:
        kept.append(f"{RETENTION_ENV}={days}")
        os.environ[RETENTION_ENV] = str(days)
    else:
        os.environ.pop(RETENTION_ENV, None)
    write_private(path, "\n".join(kept) + "\n")


LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})


def is_local_llm(base_url: str = "") -> bool:
    """Whether the address is a server on this machine.

    Parsed, not searched: `https://localhost.example.com` contains `//localhost`
    and a substring test called it local, which skipped the request for a key and
    the instruction not to keep the prompt.
    """
    raw = (base_url or "").strip() or current_base_url()
    try:
        host = urlparse(raw if "//" in raw else f"//{raw}").hostname
    except ValueError:
        return False
    return (host or "").lower() in LOCAL_HOSTS


def probe_local_llm() -> list[dict]:
    """Detect running local OpenAI-compatible LLM servers (Ollama, LM Studio, llama.cpp)."""
    candidates = [
        ("Ollama", "http://127.0.0.1:11434/v1"),
        ("LM Studio", "http://127.0.0.1:1234/v1"),
        ("llama.cpp / MLX", "http://127.0.0.1:8080/v1"),
    ]
    found: list[dict] = []
    for name, url in candidates:
        try:
            resp = httpx.get(f"{url}/models", timeout=1.2)
            if resp.status_code != 200:
                continue
            models = [
                item.get("id")
                for item in (resp.json().get("data") or [])
                if isinstance(item, dict) and item.get("id")
            ]
            found.append({"name": name, "base_url": url, "models": models})
        except (httpx.HTTPError, ValueError):
            continue
    return found


def pull_ollama_model(model_name: str) -> dict:
    """Pull a local model via running Ollama daemon (non-streaming)."""
    name = (model_name or "").strip()
    if not name:
        raise ValueError("Укажите имя модели, например qwen2.5:3b")
    resp = httpx.post(
        "http://127.0.0.1:11434/api/pull",
        json={"name": name, "stream": False},
        timeout=300.0,
    )
    resp.raise_for_status()
    return {"ok": True, "model": name, "status": resp.json().get("status", "success")}


def verify(key: str, base_url: str = "") -> dict:
    """Check a key against whatever provider the user pointed us at.

    Every OpenAI-compatible provider answers ``GET /models`` and returns 401 for a
    bad key, so that is the check used everywhere. OpenRouter additionally
    exposes the balance, which makes for a more useful message, but it is not
    available elsewhere and is not required.
    """
    key = (key or "").strip()
    root = (base_url.strip() or current_base_url()).rstrip("/")
    local = is_local_llm(root)
    if not key and not local:
        return {"ok": False, "detail": "Ключ пустой"}
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        response = httpx.get(f"{root}/models", headers=headers, timeout=15.0)
    except httpx.HTTPError as error:
        return {"ok": False, "detail": f"Не удалось связаться с {root}: {error}"}
    if response.status_code == 401:
        return {"ok": False, "detail": "Ключ отклонён (401)"}
    if response.status_code == 403:
        return {"ok": False, "detail": "Ключ отклонён (403)"}
    if response.status_code != 200:
        return {"ok": False, "detail": f"Провайдер ответил {response.status_code}"}

    detail = "Ключ рабочий"
    if "openrouter.ai" in root.lower():
        try:
            credits = httpx.get(f"{root}/credits", headers=headers, timeout=15.0)
            if credits.status_code == 200:
                data = credits.json().get("data") or {}
                total, used = data.get("total_credits"), data.get("total_usage")
                if isinstance(total, (int, float)):
                    detail += f", осталось {total - (used or 0):.2f} из {total:.2f}"
        except (httpx.HTTPError, ValueError):
            pass
    return {"ok": True, "detail": detail}


def list_models(key: str, base_url: str = "") -> list[dict]:
    """The provider's catalogue, for the model picker.

    Requires the address to be in force: the list comes from the provider the
    user configured, not from a hardcoded host.
    """
    root = (base_url.strip() or current_base_url()).rstrip("/")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        response = httpx.get(f"{root}/models", headers=headers, timeout=20.0)
    except httpx.HTTPError as error:
        raise RuntimeError(f"Не удалось получить список моделей: {error}") from error
    if response.status_code != 200:
        raise RuntimeError(f"Провайдер ответил {response.status_code}")
    models = []
    for item in response.json().get("data") or []:
        identifier = item.get("id")
        if not identifier:
            continue
        pricing = item.get("pricing") or {}
        models.append(
            {
                "id": identifier,
                "name": item.get("name") or identifier,
                "context": item.get("context_length"),
                "prompt_price": _price(pricing.get("prompt")),
                "completion_price": _price(pricing.get("completion")),
            }
        )
    # Cheapest first, because that is what most people are after; models with no
    # quoted price go last rather than pretending to be free.
    return _sort_models(models)


def _sort_models(models: list[dict]) -> list[dict]:
    return sorted(models, key=lambda m: (m["prompt_price"] is None, m["prompt_price"] or 0.0, m["id"]))


def _price(value: object) -> float | None:
    """OpenRouter quotes USD per token; the UI shows USD per million.

    Free and variable-price models carry a negative sentinel instead of a real
    number. Treating that as a price would sort them to the front of the list as
    the cheapest things in the catalogue, so it becomes "unknown" and they sort
    last.
    """
    try:
        amount = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return round(amount * 1_000_000, 4) if amount >= 0 else None


S3_KEYS = ("S3_ENDPOINT", "S3_REGION", "S3_BUCKET", "S3_KEY_ID", "S3_SECRET_KEY")


SMTP_KEYS = (
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "SMTP_USE_TLS",
    "SMTP_USE_STARTTLS",
)


def read_smtp() -> dict[str, str]:
    values = {k: (os.getenv(k) or "").strip() for k in SMTP_KEYS if k != "SMTP_PASSWORD"}
    from keychain import get, set

    legacy = _take_secret_from_settings("SMTP_PASSWORD")
    if legacy:
        set("smtp:password", legacy)
    secret = (os.getenv("SMTP_PASSWORD") or "").strip()
    values["SMTP_PASSWORD"] = secret or legacy or get("smtp:password")
    return values


def write_smtp(
    host: str,
    port: str,
    username: str,
    password: str,
    from_addr: str,
    use_tls: bool,
    use_starttls: bool,
) -> dict[str, str]:
    """Persist SMTP settings in the .env file; empty password keeps the stored one."""
    current = read_smtp()
    next_vals = {
        "SMTP_HOST": host.strip(),
        "SMTP_PORT": port.strip(),
        "SMTP_USERNAME": username.strip(),
        "SMTP_PASSWORD": password.strip() or current["SMTP_PASSWORD"],
        "SMTP_FROM": from_addr.strip(),
        "SMTP_USE_TLS": "1" if use_tls else "0",
        "SMTP_USE_STARTTLS": "1" if use_starttls else "0",
    }
    path = settings_path()
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    from keychain import set

    set("smtp:password", next_vals["SMTP_PASSWORD"])
    os.environ.pop("SMTP_PASSWORD", None)
    kept = [line for line in lines if not any(line.startswith(f"{k}=") for k in SMTP_KEYS)]
    for k, v in next_vals.items():
        if v and k != "SMTP_PASSWORD":
            kept.append(f"{k}={v}")
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    write_private(path, "\n".join(kept).strip() + ("\n" if kept else ""))
    return next_vals


def read_s3() -> dict[str, str]:
    values = {k: (os.getenv(k) or "").strip() for k in S3_KEYS if k != "S3_SECRET_KEY"}
    from keychain import get, set
    legacy = _take_secret_from_settings("S3_SECRET_KEY")
    if legacy:
        set("s3:secret", legacy)
    secret = (os.getenv("S3_SECRET_KEY") or "").strip()
    values["S3_SECRET_KEY"] = secret or legacy or get("s3:secret")
    return values


def write_s3(endpoint: str, region: str, bucket: str, key_id: str, secret_key: str) -> dict[str, str]:
    """Persist S3 settings in the .env file; empty secret_key keeps the stored one."""
    current = read_s3()
    next_vals = {
        "S3_ENDPOINT": endpoint.strip().rstrip("/"),
        "S3_REGION": region.strip(),
        "S3_BUCKET": bucket.strip(),
        "S3_KEY_ID": key_id.strip(),
        "S3_SECRET_KEY": secret_key.strip() or current["S3_SECRET_KEY"],
    }
    path = settings_path()
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    from keychain import set
    set("s3:secret", next_vals["S3_SECRET_KEY"])
    os.environ.pop("S3_SECRET_KEY", None)
    kept = [line for line in lines if not any(line.startswith(f"{k}=") for k in S3_KEYS)]
    for k, v in next_vals.items():
        if v and k != "S3_SECRET_KEY":
            kept.append(f"{k}={v}")
            os.environ[k] = v
        else:
            os.environ.pop(k, None)
    write_private(path, "\n".join(kept).strip() + ("\n" if kept else ""))
    return next_vals
