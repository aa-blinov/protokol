"""Pydantic contracts for the API.

``ProcessRequest.audio_url`` from the design sketch is intentionally not kept:
the UI uploads a local recording through drag & drop, so ``/api/process`` takes
multipart audio instead. Fetching a remote URL would also be an SSRF footgun for
no benefit in a single-user tool.
"""

from __future__ import annotations

from llm import DEFAULT_MODEL
from pydantic import BaseModel, Field


class Entity(BaseModel):
    token: str = Field(description="Placeholder token, e.g. PERSON_1")
    type: str = Field(description="Display type, e.g. PERSON")
    label: str = Field(description="Raw model label, e.g. LAST_NAME")
    start: int
    end: int
    text: str = Field(description="Original surface string")
    score: float


class MaskRequest(BaseModel):
    text: str


class MaskResponse(BaseModel):
    masked_text: str
    entity_map: dict[str, str]
    entities: list[Entity] = Field(default_factory=list, description="Spans for UI highlighting")


class TranscribeResponse(BaseModel):
    text: str
    duration_sec: float


class SpeakerSegment(BaseModel):
    speaker: int = Field(description="Speaker index, 0-based")
    label: str | None = Field(default=None, description="Optional speaker label, e.g. 'Вы' or 'Собеседник'")
    start: float = Field(description="Turn start, seconds")
    end: float = Field(description="Turn end, seconds")
    text: str = Field(description="Transcript of this turn")
    offset: int = Field(default=0, description="Char offset of this turn's text in the full transcript")


class DialogueTurn(BaseModel):
    """One speaker turn as the person edited it."""

    speaker: int = 0
    start: float = 0.0
    end: float = 0.0
    label: str | None = None
    text: str = ""


class RetranscriptRequest(BaseModel):
    turns: list[DialogueTurn]


class RetranscriptResponse(BaseModel):
    """The rebuilt transcript, masked again from the edited turns."""

    transcript: str
    masked_text: str
    entity_map: dict[str, str]
    entities: list[Entity] = Field(default_factory=list)
    segments: list[SpeakerSegment] = Field(default_factory=list)


class RediarizeRequest(BaseModel):
    session_id: str = Field(min_length=1)
    speakers: int = Field(ge=1, le=10)
    # The browser sends the document it is showing, so a rename or a turn correction
    # saved in the last history-write debounce cannot be redistributed from an older
    # copy. The server still owns the audio lookup and the masking.
    segments: list[SpeakerSegment] | None = None
    transcript: str | None = None
    duration_sec: float | None = None
    dual_channel: bool | None = None


class ProcessResult(BaseModel):
    transcript: str
    masked_text: str
    entity_map: dict[str, str]
    entities: list[Entity]
    llm_model: str
    reply: str
    reply_unmasked: str
    duration_sec: float
    segments: list[SpeakerSegment] = Field(
        default_factory=list,
        description="Speaker turns with their text; empty when diarization is unavailable or the audio is single-speaker",
    )
    timings: dict[str, float] = Field(default_factory=dict, description="Stage timings in seconds")


class ProcessProgress(BaseModel):
    """One line of the ``/api/process`` NDJSON stream."""

    stage: str = Field(description="transcribe | mask | llm | done | error")
    pct: int = Field(ge=0, le=100)
    message: str = ""
    result: ProcessResult | None = None


class PolicyState(BaseModel):
    """What the organisation fixed on this computer. A field that is off means nothing is fixed."""

    managed: bool = Field(default=False, description="A policy file is present")
    lock_settings: bool = Field(default=False, description="No setting can be changed in the app")
    base_url_locked: bool = Field(default=False, description="The service address is fixed")
    allow_remote_stt: bool = Field(
        default=True, description="False keeps recognition on this computer; the policy forbids remote"
    )
    allow_export: bool = Field(default=True, description="The .txt export, copy and print are offered")
    retention_days: int | None = Field(default=None, description="History is kept this many days")
    errors: list[str] = Field(default_factory=list, description="Problems in the policy file, reported and skipped")


class SettingsState(BaseModel):
    """What the settings dialog needs to render itself.

    ``key_hint`` is a masked prefix/suffix, never the key itself -- the browser
    gets enough to say "sk-or-v1-…3709a" and nothing more.
    """

    has_key: bool = Field(description="Whether a key is currently set")
    key_state: str = Field(default="missing", description="missing, unverified, valid, invalid, or local")
    key_hint: str = Field(description="Masked key for display, e.g. sk-or-v1-…3709a")
    model: str = Field(description="Selected chat model id")
    base_url: str = Field(description="OpenAI-compatible API base URL; OpenRouter by default")
    key_page: str = Field(description="Where to obtain a key")
    models_page: str = Field(description="OpenRouter model catalogue")
    preset: str = Field(default="decisions", description="What to pull out of the recording")
    extra: str = Field(default="", description="Extra requirement appended to the prompt")
    presets: list[dict] = Field(default_factory=list, description="Available presets with labels")
    saved_keys: dict[str, str] = Field(
        default_factory=dict,
        description="Masked keys per API address, so switching service and back keeps each one",
    )
    retention_days: int = Field(default=0, description="Days of history to keep; 0 keeps everything")
    mask_pii: bool = Field(default=True, description="Whether NER and rule-based PII masking is enabled")
    theme: str = Field(default="system", description="UI theme: system, light, or dark")
    calendar_ics_url: str = Field(default="", description="Optional iCalendar (.ics) feed URL")
    jargon: list[str] = Field(default_factory=list, description="Custom terms and proper names")
    mcp_allow_write: bool = Field(default=False, description="Allow MCP clients to edit meeting titles/notes")
    dictation_hotkey: str = Field(default="RightCmd", description="Global hotkey for quick dictation; the server supplies a platform-specific default")
    dictation_auto_paste: bool = Field(default=True, description="Auto-paste dictated text into the active window")
    dictation_mode: str = Field(default="hold", description="Dictation stop mode: hold, toggle, or silence")
    dictation_preset: str = Field(default="none", description="Optional LLM post-processing preset for dictation")
    dictation_sound: str = Field(default="warm", description="The id of the sound set, custom, or none")
    dictation_mic_id: str = Field(default="", description="Preferred microphone deviceId; empty uses system default")
    dictation_custom_prompt: str = Field(default="", description="Custom LLM prompt for dictation when preset=custom")
    dictation_vad: bool = Field(default=False, description="Trim silence with VAD before dictation recognition")
    dictation_mute_output: bool = Field(default=False, description="Mute macOS system output while dictating")
    dictation_min_hold_ms: int = Field(default=200, description="Minimum hold duration (ms) for push-to-talk")
    dictation_cancel_key: str = Field(default="Escape", description="Hotkey to cancel active dictation")
    dictation_quiet_hours_enabled: bool = Field(default=False, description="Silence dictation sound cues during quiet hours")
    dictation_quiet_hours_start: str = Field(default="22:00", description="Quiet hours start (HH:MM)")
    dictation_quiet_hours_end: str = Field(default="08:00", description="Quiet hours end (HH:MM)")
    dictation_paste_delay_ms: int = Field(default=50, description="Delay before paste simulation (ms)")
    start_at_login: bool = Field(default=False, description="Launch app at login")
    ui_language: str = Field(default="en", description="Interface language: en by default, or ru")
    text_scale: float = Field(default=1.0, description="Interface scale, 1.0 is the design baseline")
    # Recognition. `local` keeps the recording on this computer; `remote` sends it, in
    # the clear, to an OpenAI-compatible service -- the one setting in the product
    # whose cost is privacy rather than money, which is why the interface states it
    # in words before it can be switched on.
    stt_engine: str = Field(default="local", description="Recognition: local (on this computer) or remote")
    stt_remote_provider: str = Field(default="openai", description="Service dialect: openai, deepgram, elevenlabs")
    stt_remote_url: str = Field(default="", description="Base URL of the remote transcription service")
    stt_remote_model: str = Field(default="", description="Model id at that service, e.g. whisper-1")
    stt_remote_has_key: bool = Field(default=False, description="Whether a remote key is stored")
    stt_remote_key_hint: str = Field(default="", description="Masked remote key, e.g. sk-a…3709a")
    dictation_max_seconds: int = Field(default=300, description="A dictation stops itself after this long; 0 is no limit")
    policy: PolicyState = Field(default_factory=PolicyState, description="What the organisation fixed")


class SettingsUpdate(BaseModel):
    """Save the key and/or the model. An empty ``key`` keeps the stored one."""

    key: str = Field(default="", description="New API key; empty means keep the current one")
    base_url: str = Field(default="", description="New API address; empty means keep the current one")
    model: str = Field(default="", description="New model id; empty means keep the current one")
    verify: bool = Field(default=True, description="Check the key against that address before saving")
    preset: str = Field(default="", description="Preset key; empty means keep the current one")
    extra: str | None = Field(default=None, description="Extra requirement; null means keep, empty string clears")
    retention_days: int | None = Field(
        default=None, ge=0, le=3650, description="Days of history to keep; null keeps the stored value"
    )
    mask_pii: bool | None = Field(default=None, description="Enable or disable NER/rule PII masking")
    theme: str | None = Field(default=None, description="UI theme: system, light or dark")
    calendar_ics_url: str | None = Field(default=None, description="Optional iCalendar (.ics) feed URL; empty clears")
    jargon: list[str] | None = Field(default=None, description="Custom terms and proper names")
    mcp_allow_write: bool | None = Field(default=None, description="Allow MCP clients to edit meeting titles/notes")
    dictation_hotkey: str | None = Field(default=None, description="Global hotkey for quick dictation")
    dictation_auto_paste: bool | None = Field(default=None, description="Auto-paste dictated text into active window")
    dictation_mode: str | None = Field(default=None, description="Dictation stop mode: toggle or silence")
    dictation_preset: str | None = Field(default=None, description="Optional LLM post-processing preset for dictation")
    dictation_sound: str | None = Field(default=None, description="The id of the sound set, custom, or none")
    dictation_mic_id: str | None = Field(default=None, description="Preferred microphone deviceId")
    dictation_custom_prompt: str | None = Field(default=None, description="Custom LLM prompt for dictation")
    dictation_vad: bool | None = Field(default=None, description="Trim silence with VAD before dictation recognition")
    dictation_mute_output: bool | None = Field(default=None, description="Mute macOS system output while dictating")
    dictation_min_hold_ms: int | None = Field(default=None, ge=0, le=2000, description="Minimum hold duration (ms)")
    dictation_cancel_key: str | None = Field(default=None, description="Hotkey to cancel active dictation")
    dictation_quiet_hours_enabled: bool | None = Field(default=None, description="Silence dictation sound cues during quiet hours")
    dictation_quiet_hours_start: str | None = Field(default=None, description="Quiet hours start (HH:MM)")
    dictation_quiet_hours_end: str | None = Field(default=None, description="Quiet hours end (HH:MM)")
    dictation_paste_delay_ms: int | None = Field(default=None, ge=0, le=1000, description="Delay before paste (ms)")
    start_at_login: bool | None = Field(default=None, description="Launch app at login")
    ui_language: str | None = Field(default=None, description="Interface language: en or ru")
    text_scale: float | None = Field(default=None, ge=0.85, le=1.75, description="Interface scale, 1.0 is the design baseline")
    dictation_max_seconds: int | None = Field(default=None, ge=0, le=3600, description="A dictation stops itself after this long; 0 is no limit")
    stt_engine: str | None = Field(default=None, description="Recognition: local (on this computer) or remote")
    stt_remote_provider: str | None = Field(default=None, description="Service dialect: openai, deepgram, elevenlabs")
    stt_remote_url: str | None = Field(default=None, description="Base URL of the remote transcription service")
    stt_remote_key: str | None = Field(default=None, description="Key for that service; empty keeps the stored one")
    stt_remote_model: str | None = Field(default=None, description="Model id at that service")


class PresetItem(BaseModel):
    """One focus the summary can be asked for."""

    key: str
    label: str
    body: str
    builtin: bool = False


class PresetWrite(BaseModel):
    """A new focus, or an edit of one the person made."""

    label: str = Field(description="Shown in the settings dialog")
    body: str = Field(description="What to pull out of the recording")


class PresetPreview(BaseModel):
    """The prompt as it will be sent, safety rules included."""

    prompt: str


class SettingsResult(BaseModel):
    ok: bool
    detail: str = ""
    settings: SettingsState


class KeyCheck(BaseModel):
    key: str
    base_url: str = Field(default="", description="Address to check against; empty means the current one")
    remember: bool = Field(default=False, description="Save the key when it turns out to work")


class KeyCheckResult(BaseModel):
    ok: bool
    detail: str = ""
    settings: SettingsState | None = None


class ModelInfo(BaseModel):
    id: str
    name: str
    context: int | None = None
    prompt_price: float | None = Field(default=None, description="USD per million prompt tokens")
    completion_price: float | None = Field(default=None, description="USD per million completion tokens")


class AnalysisResult(BaseModel):
    """Audio turned into text, speakers and masks -- but no summary yet."""

    cache_key: str
    transcript: str
    masked_text: str
    entity_map: dict[str, str]
    entities: list[Entity]
    segments: list[SpeakerSegment] = Field(default_factory=list)
    duration_sec: float
    timings: dict[str, float] = Field(default_factory=dict)
    cached: bool = Field(default=False, description="True when the transcript was reused from a previous run")
    # Where the recording was recognised. `remote` means the audio itself left the
    # machine before any masking -- the interface says so on the document, because
    # a screen that claims otherwise would be the one lie this product cannot tell.
    stt_engine: str = Field(default="local", description="Recognition engine: local or remote")
    stt_model: str = Field(default="", description="Model id that recognised the recording")
    dual_channel: bool | None = Field(default=None, description="Microphone and system audio were analysed separately")


class RediarizeResponse(BaseModel):
    analysis: AnalysisResult
    summary_stale: bool = True


class AnalysisProgress(BaseModel):
    """One line of the ``/api/analyse`` NDJSON stream.

    Same shape as ``ProcessProgress`` so the browser can share one reader, but
    without an ``llm`` stage: this half of the pipeline never calls a model.
    """

    stage: str = Field(description="transcribe | diarize | mask | done | error")
    pct: int = Field(ge=0, le=100)
    message: str = ""
    result: AnalysisResult | None = None


class SummarizeRequest(BaseModel):
    cache_key: str
    model: str = DEFAULT_MODEL
    preset: str = ""
    extra: str | None = None
    # Fallback for a recording whose cache entry has been evicted. The masked
    # text already lives in the session file on this machine, so re-running a
    # summary should never depend on a bounded cache still holding it.
    masked_text: str = ""
    # The map that puts the names back arrives with it. Without it a re-run over
    # a recording whose cache entry is gone comes back full of [PERSON_1] where
    # the names should be -- and that is exactly the recording most likely to
    # need a re-run, because it is the one with no cache to read from.
    entity_map: dict[str, str] = Field(default_factory=dict)


class SummarizeResult(BaseModel):
    reply: str
    reply_unmasked: str
    llm_model: str
    preset: str = Field(default="", description="Which focus was applied, echoed back for the UI")
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost: dict[str, float | None] = Field(default_factory=dict)
    timings: dict[str, float] = Field(default_factory=dict)
    # Things the user should look at before trusting the summary, e.g. a placeholder
    # the model invented. Empty when the reply checks out.
    warnings: list[str] = Field(default_factory=list)


class EstimateRequest(BaseModel):
    chars: int = Field(description="Length of the text that would be sent, in characters")
    model: str = DEFAULT_MODEL


class EstimateResult(BaseModel):
    """Pre-flight figures for one summary. All money fields are null when the
    provider quotes no fixed price for the model, rather than rounded to zero."""

    tokens_in: int
    tokens_out: int
    requests: int = Field(description="How many provider requests this summary takes")
    input: float | None = Field(default=None, description="USD for the incoming text")
    output: float | None = Field(default=None, description="USD for the reply")
    total: float | None = None
    currency: str = "USD"


class LocalModelsRequest(BaseModel):
    """Which on-device models to fetch. Empty means the required ones."""

    ids: list[str] | None = None


class LicenceActivate(BaseModel):
    """A licence file as the customer received it."""

    text: str


class S3State(BaseModel):
    endpoint: str = ""
    region: str = ""
    bucket: str = ""
    key_id: str = ""
    has_secret: bool = False
    secret_hint: str = ""
    configured: bool = False


class S3Update(BaseModel):
    endpoint: str = ""
    region: str = ""
    bucket: str = ""
    key_id: str = ""
    secret_key: str = ""


class S3UploadRequest(BaseModel):
    filename: str
    content: str = Field(description="The licence document: JSON with payload and signature")


class SmtpState(BaseModel):
    host: str = ""
    port: int = 587
    username: str = ""
    has_password: bool = False
    password_hint: str = ""
    from_addr: str = ""
    use_tls: bool = True
    use_starttls: bool = False
    configured: bool = False


class SmtpUpdate(BaseModel):
    host: str = ""
    port: int = 587
    username: str = ""
    password: str = ""
    from_addr: str = ""
    use_tls: bool = True
    use_starttls: bool = False


class SmtpSendRequest(BaseModel):
    to: str
    subject: str = ""
    content: str


class AskRequest(BaseModel):
    question: str
    session_ids: list[str] | None = None
    folder: str | None = None
    model: str = ""


class AskSource(BaseModel):
    index: int
    session_id: str
    name: str
    created_at: str = ""
    excerpt: str = ""


class AskResponse(BaseModel):
    answer: str
    sources: list[AskSource] = Field(default_factory=list)
    model: str = ""
    tokens_in: int | None = None
    tokens_out: int | None = None


class LocalLlmProvider(BaseModel):
    name: str
    base_url: str
    models: list[str] = Field(default_factory=list)
