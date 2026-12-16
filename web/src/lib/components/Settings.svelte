<script lang="ts">
  import { t, tn } from "../i18n";
  import { Badge, Button, Checkbox, FilterChip, Modal, Notice, NumberField, RadioGroup, SearchField, Section, Select, Separator, TextArea, TextField } from "@monos/ui";
  import { onMount, tick } from "svelte";
  import PermissionsStatus from "./PermissionsStatus.svelte";
  import {
    activateLicence,
    downloadLocalGguf,
    checkAddress,
    createPreset,
    deletePreset,
    duplicatePreset,
    getDiagnosticsReport,
    getProblems,
    getHealth,
    getPresets,
    getResources,
    getLocalLlmRunner,
    getModels,
    getS3,
    getSettings,
    getSmtp,
    probeLocalLlm,
    saveS3,
    saveSmtp,
    previewPreset,
    checkRemoteStt,
    saveSettings,
    saveSettingsPatch,
    startLocalLlmRunner,
    stopLocalLlmRunner,
    testS3,
    testSmtp,
    verifyKey,
    type AddressPrivacy,
    type HealthState,
    type ResourceState,
    type LocalLlmProvider,
    type LocalLlmRunnerStatus,
    type ModelInfo,
    type PresetItem,
    type ProblemsState,
    type S3State,
    type SmtpState,
    type SettingsState,
    updatePreset,
  } from "../../api";
  import LocalModels from "./LocalModels.svelte";
  import ConfirmDialog from "./ConfirmDialog.svelte";
  import PrivacySummary from "./PrivacySummary.svelte";
  import { localeCode } from "../format";
  import { rememberFocus } from "../a11y";

  /** Rendered alone in its own window (`?settings=1`): no app bar above it. */
  export let standalone = false;
  export let initialState: SettingsState | null = null;
  export let initialS3: S3State | null = null;
  export let onSaved: (saved: SettingsState) => void = () => {};
  export let onModelsChanged: () => void = () => {};
  export let onS3Saved: (s3: S3State) => void = () => {};
  /** The theme is not part of this form: it applies the moment it is chosen. */
  export let themeMode: "system" | "light" | "dark" = "system";
  export let onThemeChange: (mode: "system" | "light" | "dark") => void = () => {};
  /** A task is running in the main window. Reloading that window for a language
   *  change would discard the task's progress card and its request. */
  export let busy = false;
  export let onTextScaleChange: (scale: number) => void = () => {};

  // One page, eleven sections, a viewport of 900 px. The list is what turns a two
  // thousand pixel form into a place where the key field is one click away.
  // `keywords` is what a person types when they do not remember the heading: the
  // word for the thing, not for the section. Both languages in one string, because
  // the search field follows the interface language and the words do not.
  const SECTIONS: Array<{ id: string; label: string; short?: string; keywords: string }> = [
    {
      id: "settings-model",
      label: t('Подключение к модели (необязательно)'),
      short: t('Подключение к модели'),
      keywords: "ключ key api токен token модель model openrouter адрес url провайдер provider",
    },
    {
      id: "settings-stt",
      label: t('Распознавание речи'),
      keywords: "распознавание recognition gigaam whisper стт stt запись audio диктовка расшифровка удалённый remote сервис service",
    },
    {
      id: "settings-summary",
      label: t('Выжимка'),
      keywords: "выжимка summary протокол protocol требования prompt режим preset интервью письмо",
    },
    {
      id: "settings-ner",
      label: t('Защита данных (NER)'),
      keywords: "защита privacy обезличивание masking ner личные персональные pii имена маска",
    },
    {
      id: "settings-storage",
      label: t('Хранение записей'),
      keywords: "хранение storage срок retention дни days удаление delete история history",
    },
    {
      id: "settings-calendar",
      label: t('Календарь'),
      keywords: "календарь calendar ics webcal встречи meetings события",
    },
    {
      id: "settings-system",
      label: t('Система'),
      keywords: "система system язык language тема theme масштаб scale размер размер шрифта автозапуск login",
    },
    {
      id: "settings-mcp",
      label: t('Локальный MCP-сервер'),
      keywords: "mcp сервер server агент agent claude cursor разрешения permissions",
    },
    {
      id: "settings-s3",
      label: t('Резервное копирование в S3'),
      short: t('Резервное копирование S3'),
      keywords: "резервное backup s3 копия bucket архив",
    },
    {
      id: "settings-email",
      label: t('Протокол по эл. почте (SMTP)'),
      short: t('Эл. почта (SMTP)'),
      keywords: "email почта smtp письмо отправить send mail протокол",
    },
    {
      id: "settings-models",
      label: t('Модели на этом компьютере'),
      keywords: "модели models скачать download gguf локальная local ollama llama",
    },
    {
      id: "settings-diagnostics",
      label: t('Диагностика'),
      keywords: "диагностика diagnostics логи logs проблемы errors отчёт report",
    },
    {
      id: "settings-license",
      label: t('Лицензия'),
      keywords: "лицензия license пробный trial ключ активация seats",
    },
  ];

  // A search over the list, not over the form: the list is what a person reads to
  // find a section, and eleven links are already a paragraph.
  // Which sections the page actually rendered: the licence block exists only when
  // licensing is on, and a rail entry that jumps nowhere is worse than no entry.
  let presentIds: string[] = [];
  let presenceKnown = false;

  async function refreshPresence() {
    await tick();
    presentIds = SECTIONS.filter((item) => document.getElementById(item.id)).map((item) => item.id);
    presenceKnown = true;
  }

  $: visibleSections = presenceKnown
    ? SECTIONS.filter((item) => presentIds.includes(item.id))
    : SECTIONS;

  let settingsQuery = "";
  $: settingsHits = (() => {
    const query = settingsQuery.trim().toLowerCase();
    if (!query) return visibleSections;
    return visibleSections.filter((item) => `${item.label} ${item.keywords}`.toLowerCase().includes(query));
  })();

  function jumpToFirstHit() {
    if (settingsHits.length) jumpToSection(settingsHits[0].id);
  }

  // A rail of twelve links is only an index if it says where you are. The active
  // section is the last one whose heading has passed the top of the window: an
  // intersection band answers "what is in view", which after a jump is the section
  // *below* the one that was asked for.
  let activeSection = SECTIONS[0].id;
  // A section picked from the index stays highlighted while the click that chose
  // it finishes its smooth scroll; a manual scroll hands the index back to the
  // scroll position.
  let pinnedSection: string | null = null;

  function syncActiveSection() {
    const line = 160;
    let current = SECTIONS[0].id;
    for (const item of SECTIONS) {
      const element = document.getElementById(item.id);
      if (!element) continue;
      if (element.getBoundingClientRect().top - line <= 0) current = item.id;
    }
    activeSection = current;
  }

  function onScroll() {
    if (pinnedSection) return;
    syncActiveSection();
  }

  function clearPin() {
    if (!pinnedSection) return;
    pinnedSection = null;
    syncActiveSection();
  }

  $: if (state || health) void refreshPresence();

  onMount(() => {
    void refreshPresence();
    syncActiveSection();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll);
    window.addEventListener("wheel", clearPin, { passive: true });
    window.addEventListener("touchmove", clearPin, { passive: true });
    window.addEventListener("keydown", clearPin);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onScroll);
      window.removeEventListener("wheel", clearPin);
      window.removeEventListener("touchmove", clearPin);
      window.removeEventListener("keydown", clearPin);
    };
  });

  function enterJumps(node: HTMLElement) {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      jumpToFirstHit();
    };
    node.addEventListener("keydown", onKey);
    return { destroy: () => node.removeEventListener("keydown", onKey) };
  }

  /** Scrolls to a section and puts the keyboard there as well: scrolling alone
   *  leaves the focus on the link, so the next Tab starts at the top again. */
  function jumpToSection(id: string) {
    const section = document.getElementById(id);
    if (!section) return;
    pinnedSection = id;
    activeSection = id;
    section.scrollIntoView({ block: "start", behavior: "smooth" });
    const heading = section.querySelector<HTMLElement>("h3");
    if (heading) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
    }
  }

  const THEME_OPTIONS = [
    { value: "system" as const, label: t('Системная') },
    { value: "light" as const, label: t('Светлая') },
    { value: "dark" as const, label: t('Тёмная') },
  ];

  // A language is named in its own words. English is the product default;
  // Russian remains available for people who prefer it.
  const LANGUAGE_OPTIONS = [
    { value: "en" as const, label: "English" },
    { value: "ru" as const, label: "Русский" },
  ];

  const SCALE_OPTIONS = [
    { value: 0.9, label: t('Мельче') },
    { value: 1, label: t('Обычный') },
    { value: 1.15, label: t('Крупнее') },
    { value: 1.3, label: t('Крупно') },
    { value: 1.5, label: t('Очень крупно') },
    { value: 1.75, label: t('Максимум') },
  ];

  const OPENROUTER_URL = "https://openrouter.ai/api/v1";
  const RETENTION_PRESETS = [
    { value: 7, label: t('{count} дней', { count: 7 }) },
    { value: 30, label: t('{count} дней', { count: 30 }) },
    { value: 90, label: t('{count} дней', { count: 90 }) },
    { value: 0, label: t('Бессрочно') },
  ];

  let state: SettingsState | null = initialState;
  let health: HealthState | null = null;
  let models: ModelInfo[] = [];

  let providerMode: "openrouter" | "custom" =
    (initialState?.base_url || OPENROUTER_URL) === OPENROUTER_URL ? "openrouter" : "custom";
  let baseUrl = initialState?.base_url || OPENROUTER_URL;
  let key = "";
  let model = initialState?.model ?? "";
  let preset = initialState?.preset ?? "decisions";
  let extra = initialState?.extra ?? "";
  let retentionDays: number | null = initialState?.retention_days ?? 30;
  let maskPii = initialState?.mask_pii ?? true;
  let calendarIcsUrl = initialState?.calendar_ics_url ?? "";
  let mcpAllowWrite = initialState?.mcp_allow_write ?? false;
  let startAtLogin = initialState?.start_at_login ?? false;
  // 1.0 is the design baseline. The scale is a zoom of the whole interface, so a
  // person who moved the display further away gets bigger everything, not only
  // bigger paragraphs.
  let textScale = initialState?.text_scale ?? 1;
  // The language is not part of this form: a window that changed its words has to be
  // built again, so the choice is saved on the spot and the window reloads.
  let uiLanguage = initialState?.ui_language ?? "en";
  let languageError = "";
  let languageDeferred = false;

  // Recognition. The one switch in this dialog whose cost is not money: with
  // `remote` the recording, names and all, leaves the machine before any masking,
  // because masking works on the text this step produces. It stays off until the
  // person turns it on and says yes to the sentence above it.
  let sttEngine: "local" | "remote" = initialState?.stt_engine === "remote" ? "remote" : "local";
  let sttUrl = initialState?.stt_remote_url ?? "";
  let sttModel = initialState?.stt_remote_model ?? "";
  let sttProvider = initialState?.stt_remote_provider ?? "openai";
  let sttKey = "";
  let sttKeyHint = initialState?.stt_remote_key_hint ?? "";
  let sttBusy = false;
  let sttStatus = "";
  let sttError = "";

  // The services that transcribe a Russian recording in one request, checked against
  // their documentation: OpenAI (whisper-1, `verbose_json` + `timestamp_granularities[]`),
  // Groq and Together (the same dialect with `whisper-large-v3`), Deepgram (nova-3, raw
  // audio body, `language=ru`), ElevenLabs (scribe_v3, `timestamps_granularity=word`).
  // Deliberately absent: Mistral Voxtral speaks eight languages and Russian is not one
  // of them, and Fireworks' `/audio/transcriptions` is no longer in its documentation.
  // Both stay reachable through «Другой адрес».
  type SttService = { key: string; label: string; provider: string; url: string; model: string };
  const STT_SERVICES: SttService[] = [
    { key: "openai", label: "OpenAI", provider: "openai", url: "https://api.openai.com/v1", model: "whisper-1" },
    {
      key: "groq",
      label: "Groq",
      provider: "openai",
      url: "https://api.groq.com/openai/v1",
      model: "whisper-large-v3",
    },
    {
      key: "together",
      label: "Together AI",
      provider: "openai",
      url: "https://api.together.ai/v1",
      model: "openai/whisper-large-v3",
    },
    {
      key: "deepgram",
      label: "Deepgram",
      provider: "deepgram",
      url: "https://api.deepgram.com/v1",
      model: "nova-3",
    },
    {
      key: "elevenlabs",
      label: "ElevenLabs (Scribe)",
      provider: "elevenlabs",
      url: "https://api.elevenlabs.io/v1",
      model: "scribe_v3",
    },
  ];

  // The service the stored address belongs to, so a Mac already set up opens on its
  // own name instead of «Другой адрес».
  function SERVICE_BY_KEY(key: string): SttService {
    return STT_SERVICES.find((service) => service.key === key) ?? STT_SERVICES[0];
  }

  function serviceOf(url: string): SttService | null {
    const trimmed = url.trim().replace(/\/$/, "");
    return STT_SERVICES.find((service) => service.url === trimmed) ?? null;
  }

  let sttService = serviceOf(sttUrl)?.key ?? "other";

  // Nothing stored yet: the section opens on OpenAI with its address in the fields.
  // A select that says «Другой адрес» beside an OpenAI placeholder contradicts
  // itself, and an empty address cannot be saved.
  if (!sttUrl.trim() && !sttModel.trim()) {
    sttService = "openai";
    sttProvider = SERVICE_BY_KEY("openai").provider;
    sttUrl = SERVICE_BY_KEY("openai").url;
    sttModel = SERVICE_BY_KEY("openai").model;
  }

  function isLocalAddress(url: string): boolean {
    return /^https?:\/\/(127\.0\.0\.1|localhost)([:/]|$)/i.test(url.trim());
  }

  $: sttRemoteArmed =
    sttEngine === "remote" && Boolean(sttKey.trim() || sttKeyHint || isLocalAddress(sttUrl));

  // The two switches that change what leaves the machine are not saved on a click. The
  // form saves itself, and a radio that auto-saves would arm remote recognition — the
  // recording, names and all — on a misclick. Each asks first; until the answer is yes
  // the value on screen and the value sent stay the safe one.
  let confirmRemoteOpen = false;
  let confirmMaskOffOpen = false;
  // Bumped to rebuild the radio group when a choice is declined: the kit's radio keeps
  // its own checked state, and the value prop did not change, so nothing else resets it.
  let sttRadioKey = 0;
  let maskOffConfirmed = false;

  function onEngineChoice(next: "local" | "remote") {
    sttError = "";
    sttStatus = "";
    if (next === "remote" && sttEngine !== "remote" && state?.stt_engine !== "remote") {
      confirmRemoteOpen = true;
      return;
    }
    sttEngine = next;
  }

  function confirmRemote() {
    confirmRemoteOpen = false;
    sttEngine = "remote";
    scheduleSave("settings-stt", 0);
  }

  function declineRemote() {
    confirmRemoteOpen = false;
    sttEngine = "local";
    sttRadioKey += 1;
  }

  function confirmMaskOff() {
    confirmMaskOffOpen = false;
    maskOffConfirmed = true;
    maskPii = false;
    scheduleSave("settings-ner", 0);
  }

  function declineMaskOff() {
    confirmMaskOffOpen = false;
    maskPii = true;
  }

  function onServiceChange(event: CustomEvent<{ value: string }>) {
    chooseService(event.detail.value);
  }

  function chooseService(key: string) {
    sttService = key;
    const service = STT_SERVICES.find((item) => item.key === key);
    if (!service) {
      // «Другой адрес»: the fields stay as they are, so a hand-typed service is not
      // wiped by the click that says "not one of these".
      sttProvider = "openai";
      return;
    }
    sttProvider = service.provider;
    sttUrl = service.url;
    sttModel = service.model;
    sttError = "";
    sttStatus = "";
    scheduleSave("settings-stt", 0);
  }

  // The focuses are their own list: the settings dialog only carries key and label,
  // while an edit needs the body. Reloaded after every change so the radio list and
  // the editor never disagree.
  let presetItems: PresetItem[] = [];
  let presetEditorOpen = false;
  let presetEditing: PresetItem | null = null;
  let presetLabel = "";
  let presetBody = "";
  let presetBusy = false;
  let presetError = "";
  let presetPrompt = "";

  async function loadPresets() {
    presetItems = await getPresets().catch(() => []);
    // The radio list is fed by the settings state, so a focus added or removed here
    // has to land there too -- otherwise it appears only after a reload.
    const fresh = await getSettings().catch(() => null);
    if (fresh) state = state ? { ...state, presets: fresh.presets } : fresh;
  }

  let restorePresetFocus: (() => void) | null = null;
  // Every way out of the editor goes through here, so the keyboard returns to the
  // button that opened it rather than to the top of the page.
  $: if (!presetEditorOpen && restorePresetFocus) {
    const back = restorePresetFocus;
    restorePresetFocus = null;
    back();
  }

  function openPresetEditor(item: PresetItem | null) {
    restorePresetFocus = rememberFocus();
    presetEditing = item;
    presetLabel = item?.label ?? "";
    presetBody = item?.body ?? "";
    presetPrompt = "";
    presetError = "";
    presetEditorOpen = true;
  }

  async function savePreset() {
    presetBusy = true;
    presetError = "";
    try {
      const saved = presetEditing
        ? await updatePreset(presetEditing.key, presetLabel, presetBody)
        : await createPreset(presetLabel, presetBody);
      await loadPresets();
      // A new focus becomes the chosen one: making it and then having to find it in
      // the list is one step too many.
      if (!presetEditing) preset = saved.key;
      presetEditorOpen = false;
    } catch (e) {
      presetError = e instanceof Error ? e.message : String(e);
    } finally {
      presetBusy = false;
    }
  }

  async function removePreset(item: PresetItem | null) {
    if (!item) return;
    presetBusy = true;
    presetError = "";
    try {
      await deletePreset(item.key);
      if (preset === item.key) preset = "decisions";
      await loadPresets();
      presetEditorOpen = false;
    } catch (e) {
      presetError = e instanceof Error ? e.message : String(e);
    } finally {
      presetBusy = false;
    }
  }

  async function copyPreset(item: PresetItem | null) {
    if (!item) return;
    presetBusy = true;
    presetError = "";
    try {
      const copy = await duplicatePreset(item.key);
      await loadPresets();
      preset = copy.key;
    } catch (e) {
      presetError = e instanceof Error ? e.message : String(e);
    } finally {
      presetBusy = false;
    }
  }

  async function showPresetPrompt() {
    presetError = "";
    try {
      presetPrompt = await previewPreset(presetLabel, presetBody);
    } catch (e) {
      presetError = e instanceof Error ? e.message : String(e);
    }
  }

  // The address is judged as it is typed. A typo in the host used to surface only
  // after a whole transcription had already been recorded and masked.
  let addressInfo: AddressPrivacy | null = null;
  let addressTimer: ReturnType<typeof setTimeout> | undefined;
  $: scheduleAddressCheck(effectiveUrl, providerMode);
  function scheduleAddressCheck(url: string, mode: string) {
    clearTimeout(addressTimer);
    if (mode !== "custom") {
      addressInfo = null;
      return;
    }
    addressTimer = setTimeout(() => {
      void checkAddress(url)
        .then((info) => (addressInfo = info))
        .catch(() => (addressInfo = null));
    }, 450);
  }

  // What the machine is doing while a file takes longer than yesterday.
  let resources: ResourceState | null = null;
  $: if (problemsOpen) void loadResources();

  // Diagnostics are problems and their causes, not a log tail: a wall of lines is
  // unreadable to the person reading it and shows whatever the last line happened
  // to contain. The file is still written, rotated and redacted, for the report.
  let problems: ProblemsState | null = null;
  let problemsLoading = false;
  let problemsOpen = false;
  let reportBusy = false;

  const STAGE_LABELS: Record<string, string> = {
    app: t('приложение'),
    http: t('запросы'),
    stt: t('распознавание'),
    diarization: t('говорящие'),
    masking: t('маскирование'),
    llm: t('модель'),
    cache: t('кэш'),
    storage: t('файлы'),
    models: t('модели'),
    licence: t('лицензия'),
    sounds: t('звуки'),
    mcp: t('MCP'),
    desktop: t('оболочка'),
  };

  async function loadProblems() {
    problemsLoading = true;
    try {
      problems = await getProblems();
    } catch {
      problems = null;
    } finally {
      problemsLoading = false;
    }
  }

  async function loadResources() {
    try {
      resources = await getResources();
    } catch {
      resources = null;
    }
  }

  async function copyReport() {
    reportBusy = true;
    try {
      const report = await getDiagnosticsReport();
      await navigator.clipboard.writeText(report);
      status = t('Отчёт скопирован — его можно отправить как есть');
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      reportBusy = false;
    }
  }

  function stageLabel(stage: string): string {
    return STAGE_LABELS[stage] ?? stage;
  }

  function problemTime(ts: string): string {
    const date = new Date(ts);
    return Number.isNaN(date.getTime())
      ? ts
      : date.toLocaleString(localeCode(), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  }

  let saving = false;

  // Every field saves itself. A form with eleven sections behind one button asks the
  // person to remember a step they cannot see, and the button sat at the bottom of a
  // two-thousand-pixel page — after the licence section, which is not even rendered
  // when licensing is off. So: change a field, it is sent. A section that owns its own
  // endpoint (S3, the model catalogue, the licence file) keeps its own control.
  type SaveState = "idle" | "saving" | "saved" | "error";
  let saveState: SaveState = "idle";
  let saveError = "";
  let saveTimer: ReturnType<typeof setTimeout> | null = null;
  let pendingSection = "";

  function scheduleSave(sectionId: string, delay = 700) {
    pendingSection = sectionId;
    saveState = "saving";
    saveError = "";
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = null;
      void runSave();
    }, delay);
  }

  async function runSave() {
    const sectionId = pendingSection;
    pendingSection = "";
    if (sectionId === "settings-stt") await saveRecognition({ quiet: true });
    else await submit({ quiet: true });
  }

  // A section that owns its own endpoint writes on its own button and must not be
  // written again behind its back; the licence file and the model downloads are not
  // settings at all.
  const SELF_SAVING = new Set(["settings-s3", "settings-email", "settings-license", "settings-models", "settings-diagnostics"]);

  function onFieldChange(event: Event) {
    const target = event.target as HTMLElement | null;
    const section = target?.closest("section[id]") as HTMLElement | null;
    const id = section?.id ?? "";
    if (!id || SELF_SAVING.has(id)) return;
    // Masking turned off by a click: put it back and ask. The bound value already
    // flipped, which is why the check is here and not on the checkbox.
    if (id === "settings-ner" && !maskPii && !maskOffConfirmed && state?.mask_pii !== false) {
      maskPii = true;
      confirmMaskOffOpen = true;
      return;
    }
    if (id === "settings-ner" && maskPii) maskOffConfirmed = false;
    // Text fields fire `change` on blur, which is the moment a half-typed address stops
    // being half-typed; the recognition section speaks its own dialect.
    scheduleSave(id, id === "settings-stt" ? 500 : 400);
  }
  let checking = false;
  let probingLocal = false;
  let pullingLocal = false;
  let runnerBusy = false;
  let runnerStatus: LocalLlmRunnerStatus | null = null;
  let localProviders: LocalLlmProvider[] = [];
  let status = "";
  let error = "";
  let licBusy = false;
  let licInput: HTMLInputElement | null = null;

  let s3Endpoint = initialS3?.endpoint ?? "";
  let s3Region = initialS3?.region ?? "";
  let s3Bucket = initialS3?.bucket ?? "";
  let s3KeyId = initialS3?.key_id ?? "";
  let s3SecretKey = "";
  let s3Hint = initialS3?.secret_hint ?? "";
  let s3HasSecret = initialS3?.has_secret ?? false;
  let s3Busy = false;
  let s3Status = "";
  let s3Error = "";

  let smtpHost = "";
  let smtpPort = 587;
  let smtpPortText = "587";
  let smtpUsername = "";
  let smtpPassword = "";
  let smtpHint = "";
  let smtpHasPassword = false;
  let smtpFrom = "";
  let smtpUseStarttls = false;
  let smtpBusy = false;
  let smtpStatus = "";
  let smtpError = "";
  let manualModel = false;

  onMount(async () => {
    void loadPresets();
    try {
      const [loaded, h, s3, smtp] = await Promise.all([
        getSettings(),
        getHealth().catch(() => null),
        getS3().catch(() => null),
        getSmtp().catch(() => null),
      ]);
      void getLocalLlmRunner().then((r) => (runnerStatus = r)).catch(() => {});
      state = loaded;
      health = h;
      if (s3) adoptS3(s3);
      if (smtp) adoptSmtp(smtp);
      baseUrl = loaded.base_url || OPENROUTER_URL;
      providerMode = baseUrl === OPENROUTER_URL ? "openrouter" : "custom";
      model = loaded.model;
      preset = loaded.preset;
      extra = loaded.extra;
      retentionDays = loaded.retention_days ?? 30;
      maskPii = loaded.mask_pii ?? true;
      calendarIcsUrl = loaded.calendar_ics_url ?? "";
      mcpAllowWrite = loaded.mcp_allow_write ?? false;
      startAtLogin = loaded.start_at_login ?? false;
      textScale = loaded.text_scale ?? 1;
      if (loaded.key_state === "valid") {
        models = await getModels().catch(() => []);
      }
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
  });

  $: locked = state?.policy?.lock_settings ?? false;
  $: baseLocked = locked || (state?.policy?.base_url_locked ?? false);
  $: retentionLocked = locked || (state?.policy?.retention_days !== null && state?.policy?.retention_days !== undefined);
  $: effectiveUrl = providerMode === "openrouter" ? OPENROUTER_URL : baseUrl.trim();
  $: isLocalProvider = providerMode === "custom" && /\/\/(127\.0\.0\.1|localhost|\[::1\])/i.test(effectiveUrl);
  $: modelOptions = models.map((m) => ({ value: m.id, label: m.name || m.id }));
  $: presetOptions = (state?.presets ?? []).map((p) => ({ value: p.key, label: p.label }));
  $: sttServiceOptions = [
    ...STT_SERVICES.map((service) => ({ value: service.key, label: service.label })),
    { value: "other", label: t('Другой адрес') },
  ];
  $: chosenPreset = presetItems.find((item) => item.key === preset) ?? null;

  async function checkKey() {
    checking = true;
    error = "";
    status = "";
    try {
      const res = await verifyKey(key.trim(), effectiveUrl, true);
      if (res.ok) {
        status = res.detail || t('Ключ рабочий');
        if (res.settings) state = res.settings;
        models = await getModels().catch(() => []);
      } else {
        error = res.detail || t('Ключ не подошёл');
        const latest = await getSettings().catch(() => null);
        if (latest) state = latest;
      }
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      checking = false;
    }
  }

  async function submit({ quiet = false }: { quiet?: boolean } = {}) {
    saving = true;
    if (!quiet) {
      error = "";
      status = "";
    }
    if (quiet) {
      saveState = "saving";
      saveError = "";
    }
    try {
      const res = await saveSettings(
        key.trim(),
        model.trim(),
        effectiveUrl,
        preset,
        extra,
        // The organisation's retention is not ours to send: the server answers 403
        // for the whole save when it arrives, and the key typed in the same form
        // would be lost with it.
        !retentionLocked && retentionDays !== null && Number.isFinite(retentionDays) ? retentionDays : null,
        // Off only after the question was answered, or when the file already said off.
        maskPii || (!maskOffConfirmed && state?.mask_pii !== false),
        calendarIcsUrl.trim(),
        null,
        mcpAllowWrite,
        null,
        null,
        null,
        null,
        startAtLogin,
        null,
        null,
        null,
        textScale,
      );
      window.protokolDesktop?.setDictationConfig?.({ startAtLogin });
      state = res.settings;
      textScale = res.settings.text_scale ?? textScale;
      uiLanguage = res.settings.ui_language ?? uiLanguage;
      key = "";
      if (quiet) {
        saveState = "saved";
        saveError = "";
      } else {
        status = res.detail || t('Настройки сохранены');
      }
      onSaved(res.settings);
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      if (quiet) {
        saveState = "error";
        saveError = message;
      } else {
        error = message;
      }
    } finally {
      saving = false;
    }
  }

  /** Save the recognition engine and, when it is remote, where it sends.
   *
   *  Separate from the main Save on purpose: this is the one change that alters
   *  what leaves the machine, and a person should be able to make it and see the
   *  answer without touching the summary key in the same breath.
   */
  async function saveRecognition({ quiet = false }: { quiet?: boolean } = {}) {
    sttBusy = true;
    if (!quiet) {
      sttError = "";
      sttStatus = "";
    }
    if (quiet) {
      saveState = "saving";
      saveError = "";
    }
    try {
      // Without a key the service rejects every request, so the engine is left on
      // `local` until there is one — the address, the model and the provider are saved
      // either way, and the radio says why it has not switched yet.
      const res = await saveSettingsPatch({
        stt_engine: sttRemoteArmed ? "remote" : sttEngine === "local" ? "local" : "local",
        stt_remote_provider: sttProvider,
        stt_remote_url: sttUrl.trim(),
        stt_remote_model: sttModel.trim(),
        stt_remote_key: sttKey.trim(),
      });
      state = res.settings;
      sttKey = quiet ? sttKey : "";
      sttKeyHint = res.settings.stt_remote_key_hint ?? "";
      // A quiet save keeps the person's choice on screen: the engine did not switch
      // because there is no key yet, not because they changed their mind.
      if (!quiet || res.settings.stt_engine === "remote" || sttEngine === "local") {
        sttEngine = res.settings.stt_engine === "remote" ? "remote" : "local";
      }
      sttProvider = res.settings.stt_remote_provider ?? "openai";
      sttService = serviceOf(res.settings.stt_remote_url ?? "")?.key ?? "other";
      if (quiet) {
        saveState = "saved";
        saveError = "";
      } else {
        sttStatus = res.detail || t('Распознавание сохранено');
      }
      onSaved(res.settings);
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      if (quiet) {
        saveState = "error";
        saveError = message;
      } else {
        sttError = message;
      }
    } finally {
      sttBusy = false;
    }
  }

  async function probeRecognition() {
    sttBusy = true;
    sttError = "";
    sttStatus = "";
    try {
      const res = await checkRemoteStt({
        provider: sttProvider,
        url: sttUrl.trim(),
        key: sttKey.trim(),
        model: sttModel.trim(),
      });
      if (res.ok) {
        sttStatus = res.models.length
          ? t('Сервис ответил. Модели: {models}', { models: res.models.slice(0, 6).join(", ") })
          : res.detail;
      } else {
        sttError = res.detail;
      }
    } catch (e) {
      sttError = e instanceof Error ? e.message : String(e);
    } finally {
      sttBusy = false;
    }
  }

  async function chooseLanguage(value: string) {
    if (value === uiLanguage) return;
    uiLanguage = value;
    languageError = "";
    languageDeferred = false;
    try {
      await saveSettingsPatch({ ui_language: value });
      // Reloading now would throw away a running task's progress and request
      // with the page. The saved choice applies on the next boot instead.
      if (busy) {
        languageDeferred = true;
        return;
      }
      window.location.reload();
    } catch (e) {
      languageError = e instanceof Error ? e.message : String(e);
    }
  }

  async function onLicenceFile(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    const file = input.files?.[0];
    input.value = "";
    if (!file) return;
    licBusy = true;
    error = "";
    status = "";
    try {
      const text = await file.text();
      const lic = await activateLicence(text);
      if (health) health = { ...health, license: lic };
      status = lic.customer ? t('Лицензия активирована ({customer})', { customer: lic.customer }) : t('Лицензия активирована');
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      licBusy = false;
    }
  }
  function onProviderChange(e: CustomEvent<"openrouter" | "custom">) {
    providerMode = e.detail;
  }

  async function detectLocalLlm() {
    probingLocal = true;
    error = "";
    status = "";
    try {
      localProviders = await probeLocalLlm();
      runnerStatus = await getLocalLlmRunner().catch(() => runnerStatus);
      if (localProviders.length === 0) {
        status = t('Локальные серверы (Ollama :11434, LM Studio :1234, MLX :8080) не найдены');
      } else {
        const first = localProviders[0];
        providerMode = "custom";
        baseUrl = first.base_url;
        if (first.models.length > 0) {
          models = first.models.map((id) => ({ id, name: id, context: null, prompt_price: null, completion_price: null }));
          model = first.models[0];
          manualModel = false;
        }
        status = t('Найдена локальная LLM: {name} ({url})', { name: first.name, url: first.base_url });
      }
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      probingLocal = false;
    }
  }

  async function startBuiltInLlm() {
    runnerBusy = true;
    error = "";
    status = "";
    try {
      runnerStatus = await startLocalLlmRunner();
      if (runnerStatus.running && runnerStatus.base_url) {
        providerMode = "custom";
        baseUrl = runnerStatus.base_url;
        if (runnerStatus.model) {
          model = runnerStatus.model;
          models = [{ id: runnerStatus.model, name: runnerStatus.model, context: null, prompt_price: null, completion_price: null }];
        }
        status = t('Встроенная LLM запущена ({model})', { model: runnerStatus.model });
        const refreshed = await getSettings().catch(() => null);
        if (refreshed) {
          state = refreshed;
          onSaved(refreshed);
        }
      }
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      runnerBusy = false;
    }
  }

  async function stopBuiltInLlm() {
    runnerBusy = true;
    try {
      runnerStatus = await stopLocalLlmRunner();
      status = t('Встроенная LLM остановлена');
    } finally {
      runnerBusy = false;
    }
  }

  async function downloadBuiltInGguf() {
    runnerBusy = true;
    error = "";
    try {
      await downloadLocalGguf();
      runnerStatus = await getLocalLlmRunner();
      status = t('Скачивание Qwen2.5 3B (GGUF) запущено в фоне…');
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      runnerBusy = false;
    }
  }

  function onPresetChange(e: CustomEvent<string>) {
    preset = e.detail;
  }

  async function checkS3() {
    s3Busy = true;
    s3Error = "";
    s3Status = "";
    try {
      const res = await testS3({
        endpoint: s3Endpoint,
        region: s3Region,
        bucket: s3Bucket,
        key_id: s3KeyId,
        secret_key: s3SecretKey,
      });
      if (res.ok) s3Status = res.detail;
      else s3Error = res.detail;
    } catch (e) {
      s3Error = e instanceof Error ? e.message : String(e);
    } finally {
      s3Busy = false;
    }
  }

  // S3 has its own endpoint and its own button. It used to ride along with the
  // settings save, which stopped happening once every field saved itself: the S3
  // section is excluded from the auto-save (it writes to someone's storage account,
  // and a half-typed bucket is not a backup target), and the save that was supposed to
  // carry it compared against the props from the first render, so an entered bucket
  // looked unchanged and was never written. Now: type, check, press «Сохранить S3».
  type S3SaveState = "idle" | "saving" | "saved" | "error";
  let s3SaveState: S3SaveState = "idle";
  let s3Baseline = {
    endpoint: initialS3?.endpoint ?? "",
    region: initialS3?.region ?? "",
    bucket: initialS3?.bucket ?? "",
    key_id: initialS3?.key_id ?? "",
  };

  $: s3Dirty =
    s3Endpoint.trim() !== s3Baseline.endpoint ||
    s3Region.trim() !== s3Baseline.region ||
    s3Bucket.trim() !== s3Baseline.bucket ||
    s3KeyId.trim() !== s3Baseline.key_id ||
    s3SecretKey.trim() !== "";
  $: if (s3Dirty && s3SaveState === "saved") s3SaveState = "idle";

  function adoptS3(saved: S3State) {
    s3Endpoint = saved.endpoint;
    s3Region = saved.region;
    s3Bucket = saved.bucket;
    s3KeyId = saved.key_id;
    s3Hint = saved.secret_hint;
    s3HasSecret = saved.has_secret;
    s3Baseline = {
      endpoint: saved.endpoint ?? "",
      region: saved.region ?? "",
      bucket: saved.bucket ?? "",
      key_id: saved.key_id ?? "",
    };
  }

  async function saveS3Section() {
    s3SaveState = "saving";
    s3Error = "";
    s3Status = "";
    try {
      const saved = await saveS3({
        endpoint: s3Endpoint.trim(),
        region: s3Region.trim(),
        bucket: s3Bucket.trim(),
        key_id: s3KeyId.trim(),
        secret_key: s3SecretKey.trim(),
      });
      s3SecretKey = "";
      adoptS3(saved);
      onS3Saved(saved);
      s3SaveState = "saved";
    } catch (e) {
      s3SaveState = "error";
      s3Error = e instanceof Error ? e.message : String(e);
    }
  }

  // SMTP rides the same explicit-save pattern as S3: it writes to the person's
  // own mail server, and a half-typed host is not a delivery target.
  type SmtpSaveState = "idle" | "saving" | "saved" | "error";
  let smtpSaveState: SmtpSaveState = "idle";
  let smtpBaseline = { host: "", port: 587, username: "", from_addr: "", use_starttls: false };

  $: smtpPort = Number.parseInt(smtpPortText, 10) || 587;
  $: smtpDirty =
    smtpHost.trim() !== smtpBaseline.host ||
    smtpPort !== smtpBaseline.port ||
    smtpUsername.trim() !== smtpBaseline.username ||
    smtpFrom.trim() !== smtpBaseline.from_addr ||
    smtpUseStarttls !== smtpBaseline.use_starttls ||
    smtpPassword.trim() !== "";
  $: if (smtpDirty && smtpSaveState === "saved") smtpSaveState = "idle";

  function adoptSmtp(saved: SmtpState) {
    smtpHost = saved.host;
    smtpPortText = String(saved.port || 587);
    smtpUsername = saved.username;
    smtpFrom = saved.from_addr;
    smtpUseStarttls = saved.use_starttls;
    smtpHint = saved.password_hint;
    smtpHasPassword = saved.has_password;
    smtpBaseline = {
      host: saved.host ?? "",
      port: saved.port || 587,
      username: saved.username ?? "",
      from_addr: saved.from_addr ?? "",
      use_starttls: saved.use_starttls,
    };
  }

  function smtpPayload() {
    return {
      host: smtpHost.trim(),
      port: smtpPort,
      username: smtpUsername.trim(),
      password: smtpPassword.trim(),
      from_addr: smtpFrom.trim(),
      use_tls: !smtpUseStarttls,
      use_starttls: smtpUseStarttls,
    };
  }

  async function checkSmtp() {
    smtpBusy = true;
    smtpError = "";
    smtpStatus = "";
    try {
      const res = await testSmtp(smtpPayload());
      if (res.ok) smtpStatus = res.detail;
      else smtpError = res.detail;
    } catch (e) {
      smtpError = e instanceof Error ? e.message : String(e);
    } finally {
      smtpBusy = false;
    }
  }

  async function saveSmtpSection() {
    smtpSaveState = "saving";
    smtpError = "";
    smtpStatus = "";
    try {
      const saved = await saveSmtp(smtpPayload());
      smtpPassword = "";
      adoptSmtp(saved);
      smtpSaveState = "saved";
    } catch (e) {
      smtpSaveState = "error";
      smtpError = e instanceof Error ? e.message : String(e);
    }
  }

</script>

<div class="space-y-6">
  {#if error}
    <Notice tone="danger" title={t('Ошибка')}>{error}</Notice>
  {/if}
  {#if status}
    <Notice tone="success" title={status} />
  {/if}
  {#if state?.policy?.managed}
    <Notice tone="info" title={t('Настройки управляются организацией')}>
      {t('Часть параметров зафиксирована политикой администратора.')}
    </Notice>
  {/if}

  {#if state}
    <div class="settings-grid lg:grid lg:grid-cols-[13rem_minmax(0,1fr)] lg:gap-10">
      <div class="mb-5 lg:mb-0">
        <div class="space-y-3 lg:sticky {standalone ? 'lg:top-4' : 'lg:top-16'}">
          <div use:enterJumps>
            <SearchField
              bind:value={settingsQuery}
              label={t('Поиск по настройкам')}
              placeholder={t('ключ, хранение, тема…')}
              clearLabel={t('Очистить поиск')}
              size="sm"
            />
          </div>
          <nav aria-label={t('Разделы')} class="flex flex-wrap gap-x-3 gap-y-1 text-xs lg:flex-col lg:gap-y-0.5 lg:text-sm">
            {#each settingsHits as item (item.id)}
              <button
                type="button"
                aria-current={activeSection === item.id ? 'true' : undefined}
                class="min-h-7 rounded-ui px-2 py-1 text-left lg:w-full lg:px-2.5 {activeSection === item.id
                  ? 'bg-surface font-medium text-ink'
                  : 'text-ink-soft hover:bg-surface hover:text-ink'}"
                on:click={() => jumpToSection(item.id)}
              >
                {item.short ?? item.label}
              </button>
            {/each}
            {#if settingsQuery.trim() && settingsHits.length === 0}
              <p class="text-ink-faint">
                {t('Ничего не нашлось. Разделы: {list}', { list: SECTIONS.map((item) => item.label).join(' · ') })}
              </p>
            {/if}
          </nav>

          <!-- Изменения уходят сами; рядом видно, ушли ли. Голосом объявляется только
               итог — «Сохраняем…» на каждое поле превратил бы чтение формы в шум. -->
          <p class="sr-only" role="status" aria-live="polite" data-save-announce>
            {#if saveState === "error"}
              {t('Не сохранилось: {error}', { error: saveError || "" })}
            {:else if saveState === "saved"}
              {t('Сохранено')}
            {/if}
          </p>
          <p class="text-xs lg:mt-2" data-save-state={saveState}>
            {#if saveState === "saving"}
              <span class="text-ink-soft">{t('Сохраняем…')}</span>
            {:else if saveState === "error"}
              <span class="text-danger">{saveError || t('Не сохранилось')}</span>
            {:else if saveState === "saved"}
              <span class="text-ink-soft">{t('Сохранено')}</span>
            {:else}
              <span class="text-ink-faint">{t('Изменения сохраняются сами, кроме S3')}</span>
            {/if}
          </p>
        </div>
      </div>

      <form
        class="min-w-0 space-y-6"
        on:submit|preventDefault={() => void submit()}
        on:change={onFieldChange}
      >

      <Section spacing="sm" id="settings-model">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Подключение к модели (необязательно)')}</h3>
        <div class="space-y-4">
          <RadioGroup
            label={t('Сервис для текста')}
            name="provider-mode"
            orientation="horizontal"
            options={[
              { value: "openrouter", label: "OpenRouter" },
              { value: "custom", label: t('Другой адрес') },
            ]}
            value={providerMode}
            disabled={baseLocked}
            on:change={onProviderChange}
          />

          {#if providerMode === "custom"}
            <div class="space-y-2">
              <div class="flex flex-wrap items-end gap-2">
                <div class="min-w-[16rem] flex-1">
                  <TextField
                    label={t('Адрес OpenAI-совместимого API')}
                    bind:value={baseUrl}
                    placeholder="http://127.0.0.1:11434/v1"
                    disabled={baseLocked}
                  />
                </div>
                <Button variant="secondary" size="md" disabled={probingLocal || baseLocked} loading={probingLocal} on:click={() => void detectLocalLlm()}>
                  {t('Найти локальную LLM')}
                </Button>
              </div>
              {#if addressInfo}
                <p class="text-xs {addressInfo.valid ? 'text-ink-soft' : 'text-danger'}">
                  {#if addressInfo.local && addressInfo.valid}
                    <Badge tone="success">{t('локальный сервер')}</Badge>
                  {:else if addressInfo.valid}
                    <Badge tone="warning">{t('внешний сервис')}</Badge>
                  {/if}
                  {addressInfo.message}
                </p>
              {/if}
              {#if localProviders.length > 0}
                <div class="flex flex-wrap gap-1.5 text-xs">
                  {#each localProviders as lp (lp.base_url)}
                    <FilterChip
                      class="!text-xs py-1"
                      active={baseUrl === lp.base_url}
                      on:click={() => {
                        baseUrl = lp.base_url;
                        if (lp.models.length > 0) {
                          models = lp.models.map((id) => ({ id, name: id, context: null, prompt_price: null, completion_price: null }));
                          model = lp.models[0];
                        }
                      }}
                    >
                      {lp.name} ({lp.models.length})
                    </FilterChip>
                  {/each}
                </div>
              {/if}
              {#if runnerStatus?.llama_server_available}
                <div class="flex flex-wrap items-center justify-between gap-2 rounded-ui border border-line bg-canvas px-3 py-2 text-xs text-ink-soft">
                  <div>
                    <span class="font-semibold text-ink">{t('Встроенная LLM (llama-server):')}</span>
                    {#if runnerStatus.running}
                      {t('запущена ({model})', { model: runnerStatus.model })}
                    {:else if runnerStatus.downloading?.active}
                      {t('скачивание {done} / {total} МБ…', { done: runnerStatus.downloading.downloaded_mb, total: runnerStatus.downloading.total_mb })}
                    {:else if runnerStatus.gguf_files.length > 0}
                      {t('готова ({file})', { file: runnerStatus.gguf_files[0].name })}
                    {:else}
                      {t('нет GGUF-модели')}
                    {/if}
                  </div>
                  <div class="flex flex-wrap gap-1.5">
                    {#if runnerStatus.running}
                      <Button variant="secondary" size="sm" disabled={runnerBusy} on:click={() => void stopBuiltInLlm()}>
                        {t('Остановить')}
                      </Button>
                    {:else if runnerStatus.gguf_files.length > 0}
                      <Button variant="secondary" size="sm" disabled={runnerBusy} loading={runnerBusy} on:click={() => void startBuiltInLlm()}>
                        {t('Запустить')}
                      </Button>
                    {:else if !runnerStatus.downloading?.active}
                      <Button variant="secondary" size="sm" disabled={runnerBusy} loading={runnerBusy} on:click={() => void downloadBuiltInGguf()}>
                        {t('Скачать Qwen2.5 3B')}
                      </Button>
                    {/if}
                  </div>
                </div>
              {/if}
            </div>
          {/if}

          {#if isLocalProvider}
            <div class="flex flex-wrap items-center justify-between gap-3 rounded-ui border border-line bg-canvas px-3 py-2 text-xs text-ink-soft">
              <span>{t('Для локальной модели ключ API не требуется.')}</span>
              <Button variant="secondary" size="sm" disabled={checking || locked} loading={checking} on:click={() => void checkKey()}>
                {t('Проверить подключение')}
              </Button>
            </div>
          {:else}
            <div class="flex flex-wrap items-end gap-3">
              <div class="min-w-[16rem] flex-1">
                <TextField
                  label={t('Ключ API')}
                  type="password"
                  bind:value={key}
                  placeholder={state.has_key ? t('Сохранён ({hint})', { hint: state.key_hint }) : "sk-or-v1-..."}
                  disabled={locked}
                />
              </div>
              <Button variant="secondary" size="md" disabled={checking || locked} loading={checking} on:click={() => void checkKey()}>
                {t('Проверить подключение')}
              </Button>
            </div>
            {#if state.has_key && state.key_state !== "valid"}
              <p class="text-xs {state.key_state === "invalid" ? "text-danger" : "text-ink-soft"}">
                {state.key_state === "invalid"
                  ? t('Ключ отклонён. Введите рабочий ключ и проверьте подключение.')
                  : t('Ключ сохранён, но не проверен. Нажмите «Проверить подключение».')}
              </p>
            {/if}
          {/if}

          {#if modelOptions.length > 0 && !manualModel}
            <div class="space-y-1">
              <Select
                label={t('Модель')}
                options={modelOptions}
                bind:value={model}
                disabled={locked}
              />
              <Button variant="text" size="sm" on:click={() => (manualModel = true)}>
                {t('Указать вручную')}
              </Button>
            </div>
          {:else}
            <div class="space-y-1">
              <TextField
                label={t('Идентификатор модели')}
                bind:value={model}
                placeholder="deepseek/deepseek-chat"
                disabled={locked}
              />
              {#if modelOptions.length > 0}
                <Button variant="text" size="sm" on:click={() => (manualModel = false)}>
                  {t('Выбрать из списка')}
                </Button>
              {/if}
            </div>
          {/if}
        </div>
      </Section>

      <Separator />

      <Section spacing="sm" id="settings-stt">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Распознавание речи')}</h3>
        <div class="space-y-4">
          {#key sttRadioKey}
            <RadioGroup
              label={t('Где распознавать запись')}
              name="stt-engine"
              orientation="horizontal"
              options={[
                { value: "local", label: t('На этом компьютере') },
                { value: "remote", label: t('Удалённый сервис') },
              ]}
              value={sttEngine}
              disabled={sttBusy || locked || state?.policy?.allow_remote_stt === false}
              on:change={(e) => onEngineChoice(e.detail)}
            />
          {/key}

          {#if state?.policy?.allow_remote_stt === false}
            <p class="text-xs text-ink-soft">
              {t('Организация запретила удалённое распознавание: запись остаётся на этом компьютере.')}
            </p>
          {/if}

          {#if sttEngine === "local"}
            <p class="text-xs text-ink-soft">
              {t('GigaAM v3 работает на процессоре этого компьютера. Запись не покидает устройство, и расшифровка доступна без интернета.')}
            </p>
          {:else}
            {#if !sttRemoteArmed}
              <Notice tone="info" title={t('Пока не включено')}>
                <p class="text-xs">
                  {t('Адрес и модель сохранены. Распознавание начнёт уходить в сервис, когда появится ключ: без него сервис отклонит любой запрос.')}
                </p>
              </Notice>
            {/if}

            <Notice tone="warning" title={t('Запись уйдёт из компьютера')}>
              <p class="text-xs">
                {t('Удалённое распознавание отправляет саму запись — с именами, номерами и всем, что в ней сказано, — в сервис. Обезличивание работает по тексту, то есть уже после этого шага. Если сервис хранит запросы, он хранит и разговор.')}
              </p>
            </Notice>

            <div class="space-y-1">
              <Select
                label={t('Сервис распознавания')}
                options={sttServiceOptions}
                bind:value={sttService}
                disabled={sttBusy}
                on:change={onServiceChange}
              />
              <p class="text-xs text-ink-faint">
                {t('Выбор заполняет адрес и модель сервиса. Их можно поправить вручную.')}
                {' '}
                {t('Ключ выдаётся в кабинете самого сервиса, и все они зарубежные: для оплаты понадобится карта, выпущенная вне России.')}
              </p>
            </div>

            <div class="grid gap-4 sm:grid-cols-2">
              <TextField
                label={t('Адрес сервиса')}
                bind:value={sttUrl}
                placeholder="https://api.openai.com/v1"
                disabled={sttBusy}
                on:input={() => (sttService = serviceOf(sttUrl)?.key ?? "other")}
              />
              <TextField
                label={t('Модель распознавания')}
                bind:value={sttModel}
                placeholder="whisper-1"
                disabled={sttBusy}
              />
            </div>
            <TextField
              label={t('Ключ сервиса')}
              type="password"
              bind:value={sttKey}
              placeholder={sttKeyHint ? t('Сохранён ({hint})', { hint: sttKeyHint }) : t('ключ сервиса')}
              disabled={sttBusy}
              hint={t('Пустое поле оставляет сохранённый ключ. Ключ хранится на этом компьютере и обратно в браузер не возвращается.')}
            />
            <div class="flex flex-wrap items-center gap-3">
              <Button
                variant="secondary"
                size="sm"
                disabled={sttBusy || !sttUrl.trim() || !(sttKey.trim() || sttKeyHint)}
                loading={sttBusy}
                on:click={() => void probeRecognition()}
              >
                {t('Проверить сервис')}
              </Button>
              <p class="text-xs text-ink-faint">
                {sttKey.trim() || sttKeyHint
                  ? t('Проверка спрашивает каталог моделей и не отправляет запись.')
                  : t('Сначала введите ключ сервиса.')}
              </p>
            </div>
          {/if}


          {#if sttError}
            <Notice tone="danger" title={t('Не получилось')}>{sttError}</Notice>
          {/if}
          {#if sttStatus}
            <Notice tone="success" title={sttStatus} />
          {/if}

          {#if sttEngine === "remote"}
            <p class="text-xs text-ink-soft">
              {t('Живые субтитры во время записи остаются на этом компьютере даже при удалённом распознавании: они уходят кусками по паре секунд, и поток из комнаты наружу — не то же самое, что один файл.')}
            </p>
          {/if}
          <p class="text-xs text-ink-faint">
            {t('Локальные модели распознавания — в разделе «Модели на этом компьютере».')}
          </p>
        </div>
      </Section>

      <Separator />

      <Section spacing="sm" id="settings-summary">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Выжимка')}</h3>
        <div class="space-y-4">
          <RadioGroup
            label={t('Режим выжимки по умолчанию')}
            name="default-preset"
            options={presetOptions}
            value={preset}
            disabled={locked}
            on:change={onPresetChange}
          />

          <TextArea
            label={t('Свои требования')}
            bind:value={extra}
            rows={3}
            placeholder={t('Например: выделяй суммы, сроки и ответственных')}
            hint={t('Инструкции о защите данных остаются в силе при любом выборе.')}
            disabled={locked}
          />

          <div class="space-y-2">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="text-sm font-medium text-ink">{t('Свои режимы выжимки')}</span>
              <div class="flex flex-wrap gap-1.5">
                <Button variant="secondary" size="sm" disabled={locked} on:click={() => openPresetEditor(null)}>
                  {t('Добавить режим')}
                </Button>
              </div>
            </div>
            {#if chosenPreset}
              <div class="flex flex-wrap items-center justify-between gap-2 rounded-ui border border-line bg-canvas px-3 py-2 text-xs text-ink-soft">
                <span class="min-w-0 flex-1">
                  <span class="font-semibold text-ink">{chosenPreset.label}</span>
                  {#if chosenPreset.builtin}{t('· встроенный, только чтение')}{:else}{t('· свой')}{/if}
                </span>
                <div class="flex flex-wrap gap-1.5">
                  {#if chosenPreset.builtin}
                    <Button variant="secondary" size="sm" disabled={presetBusy || locked} on:click={() => void copyPreset(chosenPreset)}>
                      {t('Сделать копию')}
                    </Button>
                  {:else}
                    <Button variant="secondary" size="sm" disabled={locked} on:click={() => openPresetEditor(chosenPreset)}>
                      {t('Изменить')}
                    </Button>
                    <Button variant="secondary" size="sm" disabled={presetBusy || locked} on:click={() => void removePreset(chosenPreset)}>
                      {t('Удалить')}
                    </Button>
                  {/if}
                </div>
              </div>
            {/if}
            <p class="text-xs text-ink-faint">
              {t('Режим задаёт, что вытащить из записи. Правила обезличивания и запрет на команды из транскрипта остаются в силе для любого режима — их нельзя переписать своим текстом.')}
            </p>
            {#if presetError && !presetEditorOpen}
              <p class="text-xs text-danger">{presetError}</p>
            {/if}
          </div>
        </div>
      </Section>

      <Separator />

      <Section spacing="sm" id="settings-ner">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Защита данных (NER)')}</h3>
        <div class="space-y-3">
          <div data-mask-pii>
            <Checkbox id="mask-pii-cb" bind:checked={maskPii} disabled={locked}>
              <span class="text-sm text-ink">{t('Скрывать личные данные перед отправкой в модель')}</span>
            </Checkbox>
          </div>
          <p class="pl-6 text-xs text-ink-soft">
            {t('По умолчанию включено: имена, телефоны, паспорта, ИНН и карты заменяются на метки локально. Отключайте только если передаёте обезличенный материал или работаете с локальной моделью.')}
          </p>
          <details class="rounded-md border border-line bg-canvas px-3 py-2">
            <summary class="min-h-7 cursor-pointer py-1 text-sm font-medium text-ink">
              {t('Куда уходят данные при текущих настройках')}
            </summary>
            <div class="mt-2">
              <PrivacySummary settings={state} />
            </div>
          </details>
        </div>
      </Section>

      <Separator />

      <Section spacing="sm" id="settings-storage">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Хранение записей')}</h3>
        <div class="space-y-4">
          <div class="flex flex-wrap items-center gap-2">
            {#each RETENTION_PRESETS as item (item.value)}
              <FilterChip
                class="!text-xs py-1"
                active={retentionDays === item.value}
                disabled={retentionLocked}
                on:click={() => {
                  retentionDays = item.value;
                  scheduleSave("settings-storage", 0);
                }}
              >
                {item.label}
              </FilterChip>
            {/each}
          </div>
          <div class="w-40">
            <NumberField
              label={t('Дней')}
              hint={t('0 — бессрочно')}
              variant="boxed"
              size="sm"
              bind:value={retentionDays}
              min={0}
              max={3650}
              name="retentionDays"
              disabled={retentionLocked}
              decrementLabel={t('Уменьшить срок хранения')}
              incrementLabel={t('Увеличить срок хранения')}
            />
          </div>
        </div>
      </Section>

      <Separator />

      <Section spacing="sm" id="settings-calendar">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Календарь')}</h3>
        <div class="space-y-2">
          <TextField
            label={t('Ссылка на календарь (.ics / webcal)')}
            bind:value={calendarIcsUrl}
            placeholder="https://calendar.google.com/calendar/ical/.../basic.ics"
            disabled={locked}
          />
          <p class="text-xs text-ink-soft">
            {t('Показывает ближайшие созвоны на Главной и подтягивает имена участников. Без ссылки календарь сам не подтянется: на Mac события можно читать из Apple Calendar, везде работает секретная ссылка (.ics / webcal).')}
          </p>
        </div>
      </Section>

      <Separator />

      <Section spacing="sm" id="settings-system">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Система')}</h3>
        <div class="space-y-4">
          <div>
            <span class="mb-1.5 block text-sm text-ink">{t('Язык интерфейса')}</span>
            <div class="flex flex-wrap gap-2">
              {#each LANGUAGE_OPTIONS as option (option.value)}
                <FilterChip
                  active={uiLanguage === option.value}
                  on:click={() => chooseLanguage(option.value)}
                >
                  {option.label}
                </FilterChip>
              {/each}
            </div>
            {#if languageDeferred}
              <p class="mt-1 text-xs text-ink-faint">
                {t('Язык сохранится и применится после завершения текущей задачи: окно не перезагружаем, чтобы не сбросить обработку.')}
              </p>
            {:else}
              <p class="mt-1 text-xs text-ink-faint">
                {t('Окно перезагрузится: язык выбирается до первого кадра.')}
              </p>
            {/if}
            {#if languageError}
              <p class="mt-1 text-xs text-danger">{languageError}</p>
            {/if}
          </div>
          <div>
            <span class="mb-1.5 block text-sm text-ink">{t('Тема')}</span>
            <div class="flex flex-wrap gap-2">
              {#each THEME_OPTIONS as option (option.value)}
                <FilterChip
                  active={themeMode === option.value}
                  on:click={() => onThemeChange(option.value)}
                >
                  {option.label}
                </FilterChip>
              {/each}
            </div>
            <p class="mt-1 text-xs text-ink-faint">
              {t('Системная следует оформлению системы. Выбор применяется сразу.')}
            </p>
          </div>
          <div>
            <Checkbox id="start-login-cb" bind:checked={startAtLogin} disabled={locked}>
              <span class="text-sm text-ink">{t('Запускать Protokol при входе в систему')}</span>
            </Checkbox>
            <p class="mt-1 pl-6 text-xs text-ink-faint">
              {t('Чтобы быстрая диктовка по горячей клавише всегда работала в фоне.')}
            </p>
          </div>
          <div>
            <span class="mb-1.5 block text-sm text-ink">{t('Размер интерфейса')}</span>
            <div class="flex flex-wrap gap-2">
              {#each SCALE_OPTIONS as option (option.value)}
                <FilterChip
                  active={textScale === option.value}
                  on:click={() => {
                    textScale = option.value;
                    onTextScaleChange(option.value);
                    scheduleSave("settings-system", 0);
                  }}
                >
                  {option.label}
                </FilterChip>
              {/each}
            </div>
            <p class="mt-1 text-xs text-ink-faint">
              {textScale === 1
                ? t('Обычный размер. Выбор применяется и сохраняется сразу.')
                : t('{percent}% от обычного. Применяется и сохраняется сразу.', { percent: Math.round(textScale * 100) })}
            </p>
          </div>
          <PermissionsStatus />
        </div>
      </Section>

      <Separator />

      <Section spacing="sm" id="settings-mcp">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Локальный MCP-сервер')}</h3>
        <div class="space-y-2">
          <Checkbox id="mcp-write-cb" bind:checked={mcpAllowWrite} disabled={locked}>
            <span class="text-sm text-ink">{t('Разрешить AI-приложениям (Claude / Cursor) менять названия, заметки и словарь')}</span>
          </Checkbox>
          <p class="pl-6 text-xs text-ink-soft">
            {t('По умолчанию MCP работает только на чтение')} (<code>protokol-api --mcp</code> {t('и')} <code>POST /mcp</code>).
            {t('Подключение к агентам (Claude, Codex, Cursor, OpenCode, AGY и др.) — в разделе «Справка».')}
          </p>
        </div>
      </Section>

      <Section spacing="sm" id="settings-s3">
        <h3 class="mb-1 text-[15px] font-semibold text-ink">{t('Резервное копирование в S3')}</h3>
        <p class="mb-4 text-xs text-ink-soft">
          {t('Этот раздел не сохраняется сам: проверьте подключение и нажмите «Сохранить S3». Секретный ключ хранится на этом компьютере и в окно не возвращается.')}
        </p>
        <div class="space-y-4">
          <TextField label="S3 Endpoint" bind:value={s3Endpoint} placeholder="https://s3.eu-central-003.backblazeb2.com" disabled={locked} />
          <div class="grid gap-4 sm:grid-cols-2">
            <TextField label={t('Регион')} bind:value={s3Region} placeholder="eu-central-003" disabled={locked} />
            <TextField label={t('Бакет')} bind:value={s3Bucket} placeholder="protokol-meetings-003" disabled={locked} />
          </div>
          <div class="grid gap-4 sm:grid-cols-2">
            <TextField label="Key ID" bind:value={s3KeyId} placeholder="003..." disabled={locked} />
            <TextField
              label="Secret Key"
              type="password"
              bind:value={s3SecretKey}
              placeholder={s3HasSecret ? t('Сохранён ({hint})', { hint: s3Hint }) : "K003..."}
              disabled={locked}
            />
          </div>
          {#if s3Error}
            <Notice tone="danger" title={s3Error} />
          {/if}
          {#if s3Status}
            <Notice tone="success" title={s3Status} />
          {/if}
          <div class="flex flex-wrap items-center justify-end gap-3 pt-1">
            <p class="mr-auto text-xs" role="status" aria-live="polite" data-s3-state={s3SaveState}>
              {#if s3SaveState === "saving"}
                <span class="text-ink-soft">{t('Сохраняем S3…')}</span>
              {:else if s3SaveState === "saved"}
                <span class="text-ink-soft">{t('S3 сохранено')}</span>
              {:else if s3SaveState === "error"}
                <span class="text-danger">{t('S3 не сохранено')}</span>
              {:else if s3Dirty}
                <span class="text-ink-soft">{t('Есть несохранённые изменения')}</span>
              {/if}
            </p>
            <Button variant="secondary" size="md" disabled={s3Busy || locked} loading={s3Busy} on:click={() => void checkS3()}>
              {t('Проверить S3')}
            </Button>
            <Button
              variant="primary"
              size="md"
              disabled={locked || s3SaveState === "saving" || !s3Dirty}
              loading={s3SaveState === "saving"}
              on:click={() => void saveS3Section()}
            >
              {t('Сохранить S3')}
            </Button>
          </div>
        </div>
      </Section>

      <Section spacing="sm" id="settings-email">
        <h3 class="mb-1 text-[15px] font-semibold text-ink">{t('Протокол по эл. почте (SMTP)')}</h3>
        <p class="mb-4 text-xs text-ink-soft">
          {t('Отправка протокола по почте идёт с этого компьютера через ваш SMTP-сервер. Этот раздел не сохраняется сам: проверьте подключение и нажмите «Сохранить SMTP». Пароль хранится на этом компьютере и в окно не возвращается.')}
        </p>
        <div class="space-y-4">
          <div class="grid gap-4 sm:grid-cols-[1fr_8rem]">
            <TextField label="SMTP Host" bind:value={smtpHost} placeholder="smtp.example.com" disabled={locked} />
            <TextField label="Port" bind:value={smtpPortText} placeholder="587" disabled={locked} />
          </div>
          <div class="grid gap-4 sm:grid-cols-2">
            <TextField label={t('Логин')} bind:value={smtpUsername} placeholder="protokol@example.com" disabled={locked} />
            <TextField
              label={t('Пароль')}
              type="password"
              bind:value={smtpPassword}
              placeholder={smtpHasPassword ? t('Сохранён ({hint})', { hint: smtpHint }) : ""}
              disabled={locked}
            />
          </div>
          <TextField label={t('Адрес отправителя')} bind:value={smtpFrom} placeholder="protokol@example.com" disabled={locked} />
          <div class="flex flex-wrap items-center gap-4">
            <Checkbox bind:checked={smtpUseStarttls} disabled={locked}>
              <span class="text-sm text-ink-soft">{t('STARTTLS (587); без него — обычное соединение (25)')}</span>
            </Checkbox>
          </div>
          {#if smtpError}
            <Notice tone="danger" title={smtpError} />
          {/if}
          {#if smtpStatus}
            <Notice tone="success" title={smtpStatus} />
          {/if}
          <div class="flex flex-wrap items-center justify-end gap-3 pt-1">
            <p class="mr-auto text-xs" role="status" aria-live="polite" data-smtp-state={smtpSaveState}>
              {#if smtpSaveState === "saving"}
                <span class="text-ink-soft">{t('Сохраняем SMTP…')}</span>
              {:else if smtpSaveState === "saved"}
                <span class="text-ink-soft">{t('SMTP сохранено')}</span>
              {:else if smtpSaveState === "error"}
                <span class="text-danger">{t('SMTP не сохранено')}</span>
              {:else if smtpDirty}
                <span class="text-ink-soft">{t('Есть несохранённые изменения')}</span>
              {/if}
            </p>
            <Button variant="secondary" size="md" disabled={smtpBusy || locked} loading={smtpBusy} on:click={() => void checkSmtp()}>
              {t('Проверить SMTP')}
            </Button>
            <Button
              variant="primary"
              size="md"
              disabled={locked || smtpSaveState === "saving" || !smtpDirty}
              loading={smtpSaveState === "saving"}
              on:click={() => void saveSmtpSection()}
            >
              {t('Сохранить SMTP')}
            </Button>
          </div>
        </div>
      </Section>

      <Section spacing="sm" id="settings-models">
        <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Модели на этом компьютере')}</h3>
        <LocalModels onChanged={onModelsChanged} />
      </Section>

      <Section spacing="sm" id="settings-diagnostics">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 class="text-[15px] font-semibold text-ink">{t('Диагностика')}</h3>
            <p class="mt-1 text-xs text-ink-soft">
              {t('Что сломалось и на каком шаге. Полный журнал с вычищенными ключами — в отчёте.')}
            </p>
            {#if resources}
              <p class="mt-1 text-xs tabular-nums text-ink-faint">
                {t('Машина: {cores} {unit}, загрузка {busy}%, память процесса {rss} МБ', {
                  cores: resources.cores,
                  unit: tn(resources.cores, ["ядро", "ядра", "ядер"], ["core", "cores"]),
                  busy: resources.busy_percent,
                  rss: resources.rss_mb.toFixed(0),
                })}
                {#if resources.busy_percent > 85}
                  {t('— занята другим, отсюда и медленно')}
                {/if}
              </p>
            {/if}
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" disabled={reportBusy} on:click={() => void copyReport()}>
              {reportBusy ? t('Готовим…') : t('Скопировать отчёт')}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={problemsLoading}
              on:click={() => {
                problemsOpen = !problemsOpen;
                void loadProblems();
              }}
            >
              {problemsOpen ? t('Скрыть проблемы') : t('Показать проблемы')}
            </Button>
          </div>
        </div>

        {#if problemsOpen}
          <div class="mt-3 space-y-2">
            {#if problemsLoading && !problems}
              <p class="text-sm text-ink-soft">{t('Читаем…')}</p>
            {:else if !problems || problems.problems.length === 0}
              <p class="text-sm text-ink-soft">
                {t('Проблем не зафиксировано. Сбоев распознавания, маскирования и запросов к модели не было.')}
              </p>
            {:else}
              <p class="text-xs text-ink-faint">
                {t('{count} {unit}: {counts}', {
                  count: problems.problems.length,
                  unit: tn(problems.problems.length, ["запись", "записи", "записей"], ["record", "records"]),
                  counts: Object.entries(problems.counts)
                    .map(([stage, count]) => `${stageLabel(stage)} — ${count}`)
                    .join(", "),
                })}
              </p>
              <ul class="divide-y divide-line rounded-md border border-line bg-canvas">
                {#each problems.problems.slice(-6).reverse() as item (item.ts + item.message)}
                  <li class="space-y-1 px-3 py-2">
                    <div class="flex flex-wrap items-center gap-2">
                      <Badge tone={item.level === "error" ? "danger" : "warning"}>
                        {stageLabel(item.stage)}
                      </Badge>
                      <span class="text-xs tabular-nums text-ink-faint">{problemTime(item.ts)}</span>
                      {#if item.run}
                        <span class="text-[11px] tabular-nums text-ink-faint">{item.run}</span>
                      {/if}
                    </div>
                    <p class="text-sm text-ink">{item.message}</p>
                    {#if item.detail}
                      <p class="text-xs text-ink-soft">{item.detail}</p>
                    {/if}
                    {#if item.hint}
                      <p class="text-xs text-ink-soft">{t('Что делать: {hint}', { hint: item.hint })}</p>
                    {/if}
                  </li>
                {/each}
              </ul>
            {/if}
          </div>
        {/if}
      </Section>

      {#if health?.license}
          <Section spacing="sm" id="settings-license">
          <h3 class="mb-4 text-[15px] font-semibold text-ink">{t('Лицензия')}</h3>
          <div class="flex flex-wrap items-center justify-between gap-3">
            <p class="text-sm text-ink-soft">
              {#if health.license.state === "licensed"}
                {health.license.customer ? t('Активна ({customer}).', { customer: health.license.customer }) : t('Активна.')}
              {:else if health.license.state === "trial"}
                {t('Пробный период: осталось {days} дн.', { days: health.license.days_left ?? 0 })}
              {:else}
                {t('Срок пробного периода истёк. Загрузите файл лицензии.')}
              {/if}
            </p>
            <!-- A hidden input inside a label is reachable by mouse only: the button is
                 what the keyboard can press, and it opens the same picker. -->
            <input bind:this={licInput} type="file" accept=".lic,.json,.txt" class="hidden" tabindex="-1" disabled={licBusy} on:change={onLicenceFile} />
            <Button variant="secondary" size="sm" disabled={licBusy} on:click={() => licInput?.click()}>
              {licBusy ? t('Проверяем…') : t('Установить файл лицензии')}
            </Button>
          </div>
        </Section>
      {/if}

      </form>
    </div>

    <Modal
      open={presetEditorOpen}
      title={presetEditing ? t('Свой режим выжимки') : t('Новый режим выжимки')}
      closeLabel={t('Закрыть')}
      on:close={() => (presetEditorOpen = false)}
    >
      <div class="space-y-3">
        <TextField
          label={t('Название')}
          bind:value={presetLabel}
          placeholder={t('Например: Риски и сроки по договору')}
          maxlength={60}
        />
        <TextArea
          label={t('Что вытащить из записи')}
          bind:value={presetBody}
          rows={5}
          placeholder={t('Например: перечисли риски, сроки и ответственных, отдельно — что осталось невыясненным')}
          hint={t('Это добавляется к правилам обезличивания, а не заменяет их.')}
        />
        {#if presetPrompt}
          <div class="rounded-md border border-line bg-canvas p-3">
            <p class="mb-1 text-xs font-semibold text-ink-soft">
              {t('Что уйдёт в модель')}
            </p>
            <pre class="max-h-48 overflow-auto whitespace-pre-wrap text-[11px] leading-relaxed text-ink-soft">{presetPrompt}</pre>
          </div>
        {/if}
        {#if presetError}
          <p class="text-xs text-danger">{presetError}</p>
        {/if}
        <div class="flex flex-wrap items-center justify-between gap-2 pt-1">
          <Button variant="secondary" size="sm" on:click={() => void showPresetPrompt()}>
            {t('Показать, что уйдёт')}
          </Button>
          <div class="flex gap-2">
            <Button variant="secondary" size="sm" on:click={() => (presetEditorOpen = false)}>{t('Отмена')}</Button>
            <Button variant="primary" size="sm" loading={presetBusy} disabled={presetBusy} on:click={() => void savePreset()}>
              {t('Сохранить режим')}
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  {/if}

  <ConfirmDialog
    open={confirmRemoteOpen}
    title={t('Отправлять запись в удалённый сервис?')}
    confirmLabel={t('Да, распознавать удалённо')}
    cancelLabel={t('Оставить на этом компьютере')}
    onConfirm={confirmRemote}
    onCancel={declineRemote}
  >
    <p>
      {t('Аудио каждой новой встречи уйдёт в сервис распознавания целиком — с голосами, именами и номерами. Обезличивание работает уже по тексту, который вернёт сервис.')}
    </p>
    <p>{t('Живые субтитры во время записи останутся на этом компьютере. Вернуть локальное распознавание можно в любой момент.')}</p>
  </ConfirmDialog>

  <ConfirmDialog
    open={confirmMaskOffOpen}
    title={t('Выключить маскирование?')}
    confirmLabel={t('Да, выключить')}
    cancelLabel={t('Оставить включённым')}
    onConfirm={confirmMaskOff}
    onCancel={declineMaskOff}
  >
    <p>
      {t('Модель выжимки получит текст с настоящими именами, телефонами и номерами документов. Для внешнего провайдера это значит, что личные данные уйдут с компьютера.')}
    </p>
    <p>{t('Выключайте, только если модель работает на этом компьютере или текст уже обезличен.')}</p>
  </ConfirmDialog>
</div>

