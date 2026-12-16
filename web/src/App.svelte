<script lang="ts">
  import { t, tn } from "./lib/i18n";
  import {
    Badge,
    Button,
    Card,
    Checkbox,
    ContextMenu,
    EmptyState,
    FilterChip,
    IconButton,
    Modal,
    Notice,
    NumberField,
    Progress,
    SearchField,
    Section,
    Select,
    Separator,
    Sidebar,
    SidebarItem,
    TextField,
    Toaster,
    TopBar,
    toast,
  } from "@monos/ui";
  import {
    BookOpen,
    Calendar,
    Check,
    ChevronDown,
    ChevronLeft,
    FileAudio,
    Folder,
    FolderPlus,
    HelpCircle,
    History,
    Home,
    MessageSquare,
    Mic,
    Moon,
    Pencil,
    Plus,
    RefreshCw,
    RotateCcw,
    Settings as SettingsIcon,
    Sun,
    Trash2,
    Monitor,
    X,
  } from "@lucide/svelte";
  import { onDestroy, onMount, tick } from "svelte";
  import {
    acceptHistorySnapshot,
    analyseAudio,
    askMeetings,
    clearDictations,
    deleteDictation,
    estimateCost,
    getAppUpdate,
    getDictations,
    getFolders,
    getFormats,
    getLocalModels,
    getS3,
    getSessions,
    getSettings,
    getUpcomingCalendar,
    isCancelled,
    rediarize,
    restoreDictation,
    retranscript,
    saveFolders,
    saveSessions,
    saveTheme,
    type ThemeMode,
    summarize,
    transcribeLiveChunk,
    sendByEmail,
    uploadToS3,
    type AnalysisProgress,
    type AnalysisResult,
    type AppUpdateInfo,
    type AskResponse,
    type CalendarEvent,
    type DictationItem,
    type EstimateResult,
    type LocalModelsState,
    type MeetingNote,
    type S3State,
    type Session,
    type SettingsState,
  } from "./api";
  import AudioPlayer from "./lib/components/AudioPlayer.svelte";
  import ComposeGate from "./lib/components/ComposeGate.svelte";
  import DictationOverlay from "./lib/components/DictationOverlay.svelte";
  import DictationScreen from "./lib/components/DictationScreen.svelte";
  import FirstRun from "./lib/components/FirstRun.svelte";
  import FirstRunWizard from "./lib/components/FirstRunWizard.svelte";
  import HelpPanel from "./lib/components/Help.svelte";
  import Highlight from "./lib/components/Highlight.svelte";
  import Markdown from "./lib/components/Markdown.svelte";
  import Onboarding from "./lib/components/Onboarding.svelte";
  import PrivacyBadge from "./lib/components/PrivacyBadge.svelte";
  import Recorder from "./lib/components/Recorder.svelte";
  import Review from "./lib/components/Review.svelte";
  import SettingsPanel from "./lib/components/Settings.svelte";
  import VocabularyPanel from "./lib/components/Vocabulary.svelte";
  import Transcript from "./lib/components/Transcript.svelte";
  import {
    PRODUCT_NAME,
    THEME_KEY,
    buildMarkdownReport,
    buildReport,
    cleanSessionTitle,
    clock,
    downloadText,
    formatActualCost,
    formatCount,
    humanDuration,
    localeCode,
    transcriptText,
    type ExportKind,
  } from "./lib/format";
  import { announce, announcement, focusHeading, modalOpen, rememberFocus } from "./lib/a11y";
  import { privacyMode } from "./lib/privacy";
  import { chipClass, findHits } from "./lib/highlight";
  import { canReachModel } from "./lib/llm";
  import { clearDraft, loadDraft, type RecoverableDraft } from "./lib/recStore";
  import { startMeetingRecorder, type MeetingRecorder, type RecorderLevels } from "./lib/recorder";

  type View = "empty" | "ask" | "history" | "review" | "document" | "dictation" | "vocabulary" | "help";
  type Busy = "none" | "analysing" | "summarising";

  const isDictationOverlay =
    typeof window !== "undefined" && new URLSearchParams(window.location.search).get("dictation_overlay") === "1";
  // The desktop shell opens Settings as its own window at `?settings=1`: the form alone,
  // no sidebar and no app bar, closed through the bridge. Without the bridge (a plain
  // browser) the close button falls back to the app itself.
  const isStandaloneSettings =
    typeof window !== "undefined" && new URLSearchParams(window.location.search).get("settings") === "1";

  // Two windows show the same settings: the one that saved tells the other, so the
  // privacy line on the home screen never describes the settings from before.
  const settingsChannel: BroadcastChannel | null =
    typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("protokol-settings") : null;

  let sessions: Session[] = [];
  let dictations: DictationItem[] = [];
  let dictationQuery = "";
  let showRawIds: Record<string, boolean> = {};
  let undoDictation: DictationItem | null = null;
  let undoDictationTimer: ReturnType<typeof setTimeout> | null = null;
  let historyTab: "meetings" | "dictations" = "meetings";

  function formatDictationHotkey(accel: string | undefined): string {
    const raw = (accel || (isDesktopMac ? "RightCmd" : isDesktopWin ? "RightAlt" : "CommandOrControl+Shift+Space")).trim();
    if (raw === "RightCmd") return t('Правый ⌘');
    if (raw === "RightAlt") return t('Правый Alt');
    if (raw === "RightOption") return t('Правый ⌥');
    return raw
      .replace(/CommandOrControl\+/g, "⌘")
      .replace(/Shift\+/g, "⇧")
      .replace(/Alt\+/g, "⌥")
      .replace(/Control\+/g, "⌃");
  }

  $: filteredDictations = dictationQuery.trim()
    ? dictations.filter((item) => {
        const q = dictationQuery.trim().toLowerCase();
        return (
          item.text.toLowerCase().includes(q) ||
          (item.raw_text || "").toLowerCase().includes(q)
        );
      })
    : dictations;

  async function removeDictationWithUndo(item: DictationItem) {
    await deleteDictation(item.id);
    dictations = dictations.filter((d) => d.id !== item.id);
    undoDictation = item;
    if (undoDictationTimer) clearTimeout(undoDictationTimer);
    undoDictationTimer = setTimeout(() => {
      undoDictation = null;
    }, 7000);
  }

  async function handleUndoDictation() {
    if (!undoDictation) return;
    const item = undoDictation;
    undoDictation = null;
    if (undoDictationTimer) clearTimeout(undoDictationTimer);
    await restoreDictation(item);
    await refreshDictations();
    toast({ title: t('Диктовка восстановлена'), tone: "success" });
  }

  /** Every meeting in one file: the archive someone keeps, not one card at a time. */
  function exportSessions(format: "md" | "json") {
    const items = sessions.filter((session) => session.id);
    if (items.length === 0) return;
    const labels = Object.fromEntries((settings?.presets ?? []).map((item) => [item.key, item.label]));
    const content =
      format === "json"
        ? JSON.stringify(items, null, 2)
        : items.map((session) => buildMarkdownReport(session, labels)).join("\n\n---\n\n");
    const blob = new Blob([content], {
      type: format === "json" ? "application/json;charset=utf-8" : "text/markdown;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `protokol-history-${new Date().toISOString().slice(0, 10)}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function exportDictations(format: "txt" | "json") {
    if (dictations.length === 0) return;
    const content =
      format === "json"
        ? JSON.stringify(dictations, null, 2)
        : dictations
            .map((d) => `[${new Date(d.created_at).toLocaleString(localeCode())}] (${humanDuration(d.duration)})\n${d.text}`)
            .join("\n\n---\n\n");
    const blob = new Blob([content], {
      type: format === "json" ? "application/json;charset=utf-8" : "text/plain;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `dictations-${new Date().toISOString().slice(0, 10)}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  }
  let showOnboarding =
    typeof window !== "undefined" && window.localStorage?.getItem("protokol.onboarded") !== "1";
  /** A transcription finished while the wizard was open: its last step can say so. */
  let firstResultDone = false;
  /** The first-run wizard holds its own step state until it hands over or is
   *  skipped: once the models land, the parent refresh would otherwise swap
   *  the wizard for the older onboarding screen mid-flow. */
  let wizardActive = false;

  function finishOnboarding() {
    showOnboarding = false;
    if (!wizardActive) {
      try {
        window.localStorage?.setItem("protokol.onboarded", "1");
      } catch {
        /* ignore */
      }
    }
  }

  /** Leave the wizard for good: record completion and drop its hold on the screen. */
  function finishWizard() {
    wizardActive = false;
    finishOnboarding();
  }

  /** «Только файлы»: no microphone, no Accessibility, straight to the file picker
   *  on the home screen. Permissions are asked for when a feature needs them. */
  function continueWithFiles() {
    // The keyboard goes to the file picker, not to the heading the view change would pick.
    skipNextViewFocus = true;
    if (!wizardActive) finishOnboarding();
    settingsOpen = false;
    view = "empty";
    void tick().then(() => document.querySelector<HTMLElement>("[data-pick-files]")?.focus());
  }
  let current: Session | null = null;
  let view: View = "empty";
  let busy: Busy = "none";
  let progress: AnalysisProgress | null = null;
  let error = "";

  // Отмена. Один контроллер на одну долгую операцию: разбор файла, выжимка,
  // вопрос по встречам. Раньше остановить ожидание было нельзя ничем, кроме
  // закрытия окна, и человек с часовой записью смотрел на неподвижную полосу.
  let analysisAbort: AbortController | null = null;
  let summaryAbort: AbortController | null = null;
  let askAbort: AbortController | null = null;
  // Сколько уже ждём: полоса выжимки не знает процентов, но знает время.
  let busySince = 0;
  let busySeconds = 0;
  let busyClock: ReturnType<typeof setInterval> | null = null;

  function startBusyClock() {
    stopBusyClock();
    busySince = Date.now();
    busySeconds = 0;
    busyClock = setInterval(() => {
      busySeconds = Math.max(0, Math.round((Date.now() - busySince) / 1000));
    }, 1000);
  }

  /** «12 с», «1 мин 05 с»: полоса выжимки не знает процентов, зато знает время. */
  function elapsedLabel(seconds: number): string {
    return seconds >= 60 ? `${Math.floor(seconds / 60)} ${t('мин')} ${String(seconds % 60).padStart(2, "0")} ${t('с')}` : `${seconds} ${t('с')}`;
  }

  function stopBusyClock() {
    if (busyClock) clearInterval(busyClock);
    busyClock = null;
    busySeconds = 0;
  }

  function cancelAnalysis() {
    analysisAbort?.abort();
  }

  function cancelSummary() {
    summaryAbort?.abort();
  }

  function cancelAsk() {
    askAbort?.abort();
  }
  let dragging = false;
  let dragDepth = 0;

  let settings: SettingsState | null = null;

  // The interface scale is a zoom, not a font size: half the type here is laid out
  // in rem and half in pixels, and growing only the rem half leaves the small
  // labels behind at every size above the baseline.
  // Previewed at once and saved with the rest, so the choice is visible before it
  // is committed: `pendingScale` is what the chips set, the settings value is what
  // the file holds.
  let pendingScale: number | null = null;
  // The list of accepted formats comes from the decoder, so the hint cannot claim
  // something the API then refuses.
  let audioFormats: string[] = ["WAV", "MP3", "M4A", "OGG", "FLAC", "MP4"];
  $: applyTextScale(pendingScale ?? settings?.text_scale ?? 1);
  let appliedScale = 1;
  function applyTextScale(scale: number) {
    if (typeof document === "undefined") return;
    const clean = Math.min(1.75, Math.max(0.85, Number(scale) || 1));
    appliedScale = clean;
    document.documentElement.style.setProperty("zoom", String(clean));
    applyEffectiveWidth();
  }

  // Media queries do not see `zoom`: at 175 % a 1280-pixel window lays out about 730
  // CSS pixels, but `min-[900px]` and `lg:` still match, so the sidebar and the settings
  // index kept their desktop widths and the content was pushed off the side. These
  // classes describe the width the layout actually has, and app.css narrows the grids
  // by them.
  function applyEffectiveWidth() {
    if (typeof window === "undefined") return;
    const width = window.innerWidth / (appliedScale || 1);
    const root = document.documentElement;
    root.classList.toggle("eff-lt-1024", width < 1024);
    root.classList.toggle("eff-lt-900", width < 900);
    root.classList.toggle("eff-lt-700", width < 700);
    root.dataset.effectiveWidth = String(Math.round(width));
  }

  // The engine under the window stopped. The window stays: the history and the
  // open transcript are already on screen, and quitting took them down with it.
  let engineDown: { message: string; detail: string } | null = null;
  let engineRestarting = false;
  let preset = "";
  let shownMode: string | null = null;
  // A transcription finished while the person was on another screen: the result
  // waits here instead of hijacking the view they moved to.
  let readyNotice: { id: string; name: string } | null = null;
  let settingsOpen = isStandaloneSettings;
  let settingsFrom: "empty" | "document" = "empty";
  let restoreSettingsFocus: (() => void) | null = null;
  let mainEl: HTMLElement | null = null;
  let exportKind: ExportKind = "names";
  let railHidden = false;
  let helpTopic: "all" | "dictation" | "meetings" | "ai" | "mcp" = "all";
  $: privacy = privacyMode(settings);
  $: windowTitle = isStandaloneSettings
    ? t('Настройки')
    : current?.name || (settingsOpen ? t('Настройки') : view === "history" ? t('История') : t('Новая встреча'));
  $: if (!isDictationOverlay && !isStandaloneSettings) {
    window.protokolDesktop?.setWindowTitle?.(windowTitle.slice(0, 15));
  }

  let localModels: LocalModelsState | null = null;
  let separate = true;
  let participants: number | null = null;

  let query = "";
  let historyFilter: "all" | "summary" | "transcript" = "all";
  let historySort: "newest" | "oldest" | "duration" | "name" = "newest";
  let folders: string[] = [];
  let selectedFolder = "__all__";
  let newFolderOpen = false;
  let newFolderName = "";
  let docRenaming = false;
  let docRenameDraft = "";
  let docQuery = "";
  let docCursor = 0;
  let audioPlayer: AudioPlayer | null = null;
  let hasAudio = true;
  let audioTime = -1;
  let audioPlaying = false;
  let editingId: string | null = null;
  let draftName = "";
  // Одна правка за раз: два одновременных переобезличивания одного текста
  // возвращались в непредсказуемом порядке.
  let turnEditBusy = false;
  // Перераспределение спикеров после разбора: число голосов задаёт человек,
  // когда автоматическое разделение ошиблось.
  let rediarizeOpen = false;
  let rediarizeBusy = false;
  let rediarizeCount: number | null = null;
  let rediarizeError = "";
  let confirmDeleteId: string | null = null;
  let workingOn = "";
  let redoOpen = false;
  // The reverse map is its own section and starts folded: it is the one block on the
  // page that holds the real names next to their placeholders.
  let folded: Record<string, boolean> = { masked: true, reverse: true };
  let copiedKey = "";

  let recMic = true;
  let recSystem = true;
  let recMicDeviceId = "";
  let recDiarizeMic = false;
  let recording = false;
  // Set before the first await of `startRecording`, cleared when it settles either
  // way: it is what keeps a second click from opening a second microphone.
  let starting = false;
  let recPaused = false;
  let recSeconds = 0;
  let recLevels: RecorderLevels = { mic: 0, system: 0 };
  let recNotes: MeetingNote[] = [];
  let pendingNotes: MeetingNote[] = [];
  let pendingCalendarEvent: CalendarEvent | null = null;
  let liveTurns: Array<{ timeSec: number; speaker: string; text: string }> = [];
  let liveQueue: Promise<void> = Promise.resolve();
  let liveSessionSeq = 0;
  let detectedCallApp = "";
  let callEndedApp = "";
  let s3State: S3State | null = null;
  let s3Uploading = false;
  let emailSending = false;
  let emailOpen = false;
  let emailTo = "";
  let emailKind: ExportKind | null = null;
  let draftRecording: RecoverableDraft | null = null;
  let recorderHandle: MeetingRecorder | null = null;
  let recTimer: number | undefined;

  function systemTheme(): "light" | "dark" {
    if (typeof window === "undefined" || !window.matchMedia) return "dark";
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  // Three states, and `system` is the default: the app follows macOS until someone
  // pins a theme, and it can be unpinned again. The port changes on every launch,
  // which is why the choice is kept in the settings file as well as here.
  function readThemeMode(): ThemeMode {
    try {
      const stored = localStorage.getItem(THEME_KEY);
      if (stored === "light" || stored === "dark" || stored === "system") return stored;
    } catch {
      /* private mode */
    }
    return "system";
  }

  let themeMode: ThemeMode = readThemeMode();
  let systemPrefersDark = systemTheme() === "dark";
  let theme: "light" | "dark" = themeMode === "system" ? (systemPrefersDark ? "dark" : "light") : themeMode;
  $: theme = themeMode === "system" ? (systemPrefersDark ? "dark" : "light") : themeMode;
  const isDesktopMac =
    typeof navigator !== "undefined" &&
    typeof window !== "undefined" &&
    Boolean(window.protokolDesktop) &&
    /Mac/i.test(navigator.platform || navigator.userAgent);
  // Windows draws its caption buttons as an overlay in the top-right corner;
  // the bars pad for that width the way the macOS one pads for the traffic
  // lights on the left (see --ui-safe-right on the main wrapper below).
  const isDesktopWin =
    typeof navigator !== "undefined" &&
    typeof window !== "undefined" &&
    Boolean(window.protokolDesktop) &&
    /Win/i.test(navigator.platform || navigator.userAgent);

  let fileInput: HTMLInputElement | null = null;
  let listEl: HTMLUListElement | null = null;
  let estimate: EstimateResult | null = null;
  let estimateTimer: number | undefined;
  let askQuestion = "";
  let askFolder = "__all__";
  let askBusy = false;
  let askHistory: Array<{ question: string; result: AskResponse }> = [];
  let askError = "";
  let upcomingEvents: CalendarEvent[] = [];
  let appUpdate: AppUpdateInfo | null = null;
  let updateDismissed = false;
  let sessionsLoaded = false;
  let booted = false;

  $: applyTheme(theme);
  function applyTheme(mode: "light" | "dark") {
    if (typeof document === "undefined") return;
    document.documentElement.setAttribute("data-theme", "gruvbox");
    document.documentElement.setAttribute("data-mode", mode);
    document.documentElement.classList.toggle("dark", mode === "dark");
    window.protokolDesktop?.setTitlebarTheme?.(mode === "dark");
  }

  /** Темная → светлая → системная → снова тёмная: три состояния по кругу. */
  function cycleTheme() {
    const order: ThemeMode[] = ["system", "light", "dark"];
    setTheme(order[(order.indexOf(themeMode) + 1) % order.length]);
  }

  function setTheme(mode: ThemeMode) {
    themeMode = mode;
    try {
      localStorage.setItem(THEME_KEY, mode);
    } catch {
      /* ignore */
    }
    void saveTheme(mode).catch(() => {});
  }

  function themeLabel(mode: ThemeMode): string {
    if (mode === "system") return t('Тема: системная');
    return mode === "dark" ? t('Тема: тёмная') : t('Тема: светлая');
  }

  // The settings window never records, and telling the shell «not recording» from it
  // would contradict the main window in the middle of a call.
  $: if (!isStandaloneSettings) window.protokolDesktop?.setRecording(recording);

  $: speakersReady = localModels?.models.some((m) => m.id === "diarization" && m.installed) ?? false;
  $: modelsMissing = localModels !== null && !localModels.ready;
  $: separating = speakersReady && separate;
  $: activeSessions = sessions.filter((s) => !s.deletedAt);
  $: trashedSessions = sessions.filter((s) => Boolean(s.deletedAt));
  $: visibleSessions = (() => {
    const needle = query.trim().toLowerCase();
    const base = selectedFolder === "__trash__" ? trashedSessions : activeSessions;
    const filtered = base.filter((s) => {
      if (selectedFolder !== "__all__" && selectedFolder !== "__trash__") {
        if (selectedFolder === "__none__") {
          if (s.folder) return false;
        } else if (s.folder !== selectedFolder) {
          return false;
        }
      }
      const hasSum = Object.keys(s.summaries).length > 0;
      if (historyFilter === "summary" && !hasSum) return false;
      if (historyFilter === "transcript" && hasSum) return false;
      if (!needle) return true;
      return (
        s.name.toLowerCase().includes(needle) ||
        s.analysis.transcript.toLowerCase().includes(needle) ||
        (s.notes?.some((n) => n.text.toLowerCase().includes(needle)) ?? false)
      );
    });
    if (historySort === "newest") return filtered;
    const copy = [...filtered];
    if (historySort === "oldest") {
      copy.sort((a, b) => new Date(a.createdAt).getTime() - new Date(b.createdAt).getTime());
    } else if (historySort === "duration") {
      copy.sort((a, b) => b.analysis.duration_sec - a.analysis.duration_sec);
    } else if (historySort === "name") {
      copy.sort((a, b) => a.name.localeCompare(b.name, "ru"));
    }
    return copy;
  })();

  let lastSessionId: string | null = null;
  $: if ((current?.id ?? null) !== lastSessionId) {
    lastSessionId = current?.id ?? null;
    hasAudio = true;
    audioTime = -1;
    audioPlaying = false;
  }

  function seekTo(seconds: number) {
    if (!audioPlayer || !hasAudio) return;
    audioPlayer.seekTo(seconds);
  }

  function goHome() {
    settingsOpen = false;
    view = "empty";
    current = null;
    error = "";
  }

  function goHistory() {
    settingsOpen = false;
    view = "history";
    error = "";
  }

  $: showDocument = view === "document" && current !== null;
  $: showReview = view === "review" && current !== null;

  function isMicSegment(segment: AnalysisResult["segments"][number], dual = false): boolean {
    const label = segment.label || "";
    return segment.speaker >= 100 || label === "Вы" || label.startsWith("У микрофона") || (dual && segment.speaker === 0);
  }

  $: currentAnalysis = current?.analysis ?? null;
  $: currentSummaries = current?.summaries ?? {};
  $: madeModes = Object.keys(currentSummaries);
  $: shown =
    shownMode && madeModes.includes(shownMode)
      ? shownMode
      : madeModes.includes(preset)
        ? preset
        : (madeModes[madeModes.length - 1] ?? preset);
  $: activeSummary = currentSummaries[shown] ?? null;
  $: docSpeakers = currentAnalysis ? Math.max(1, new Set(currentAnalysis.segments.map((s) => s.speaker)).size) : 0;
  $: analysisDualChannel = currentAnalysis
    ? currentAnalysis.dual_channel ?? currentAnalysis.segments.some((segment) => isMicSegment(segment))
    : false;
  $: docInterlocutors = currentAnalysis
    ? new Set(currentAnalysis.segments.filter((segment) => !isMicSegment(segment, analysisDualChannel)).map((segment) => segment.speaker)).size
    : 0;
  $: canRediarize = Boolean(
    currentAnalysis?.cache_key && speakersReady && (!analysisDualChannel || docInterlocutors > 0),
  );
  $: staleSummaryModes = current?.stale_summary_modes
    ?? (current?.summary_stale ? madeModes : []);
  $: activeSummaryStale = staleSummaryModes.includes(shown);
  $: docTokens = currentAnalysis ? Object.keys(currentAnalysis.entity_map).length : 0;
  $: docHits = currentAnalysis ? findHits(currentAnalysis.transcript, docQuery) : [];
  // «Развернуть всё» leaves the substitution table alone: it opens on its own click.
  $: anyFolded = Object.entries(folded).some(([key, value]) => key !== "reverse" && value);
  $: llmConfigured = canReachModel(settings);
  $: canResummarise = Boolean(currentAnalysis?.masked_text.trim() && llmConfigured);

  $: {
    const chars = currentAnalysis?.masked_text.length ?? 0;
    const model = settings?.model ?? "";
    clearTimeout(estimateTimer);
    if (!chars || !model) {
      estimate = null;
    } else {
      estimateTimer = window.setTimeout(() => {
        void estimateCost(chars, model).then((res) => (estimate = res)).catch(() => (estimate = null));
      }, 150);
    }
  }

  // The history is written whole, so two writes racing means the older one can
  // land last and undo the newer. Coalesce the burst and keep one write in flight.
  let saveTimer: ReturnType<typeof setTimeout> | null = null;
  let writing: Promise<void> = Promise.resolve();
  let savePending = false;

  function scheduleHistoryWrite() {
    if (!sessionsLoaded) return;
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = null;
      savePending = true;
      writing = writing
        .then(async () => {
          if (!savePending) return;
          savePending = false;
          await saveSessions(sessions).catch((caught) => {
            fail(caught instanceof Error ? caught.message : t('История не сохранилась.'));
          });
        })
        .catch(() => undefined);
    }, 250);
  }

  $: if (sessionsLoaded) {
    sessions;
    scheduleHistoryWrite();
  }

  function fail(message: string) {
    error = message;
  }

  async function refreshModels() {
    try {
      localModels = await getLocalModels();
    } catch {
      localModels = null;
    }
  }

  // Dropped files wait their turn instead of being dropped on the floor: dropping
  // two recordings quickly is the normal way to use this, and the second one used
  // to be thrown away by the `busy` check below.
  let fileQueue: Array<{ file: File; dualChannel: boolean; diarizeMic: boolean }> = [];
  let queueRunning = false;

  function enqueue(file: File, dualChannel = false, diarizeMic = false) {
    // A file dropped on the welcome screen is the answer to it: importing never waits
    // for the onboarding, or for any permission. The wizard keeps its place so
    // its last step can acknowledge the result when the run finishes.
    if (showOnboarding && !wizardActive) finishOnboarding();
    fileQueue = [...fileQueue, { file, dualChannel, diarizeMic }];
    void runQueue();
  }

  function cancelQueued(index: number) {
    fileQueue = fileQueue.filter((_, i) => i !== index);
  }

  async function runQueue() {
    if (queueRunning) return;
    queueRunning = true;
    try {
      while (fileQueue.length > 0) {
        if (recording) break;
        const [next, ...rest] = fileQueue;
        fileQueue = rest;
        await analyse(next.file, next.dualChannel, next.diarizeMic);
      }
    } finally {
      queueRunning = false;
    }
  }

  async function analyse(file: File, dualChannel = false, diarizeMic = false) {
    const previousView = view;
    error = "";
    workingOn = file.name;
    busy = "analysing";
    view = "empty";
    progress = { stage: "transcribe", pct: 0, message: t('Загрузка файла') };
    analysisAbort = new AbortController();
    startBusyClock();
    try {
      const count = participants !== null && participants > 0 ? participants : null;
      const result: AnalysisResult = await analyseAudio(
        file,
        (event) => (progress = event),
        separating ? count : null,
        separating,
        dualChannel,
        diarizeMic,
        analysisAbort.signal,
      );
      const linkedEvent = pendingCalendarEvent;
      pendingCalendarEvent = null;
      let finalResult = result;
      if (linkedEvent && dualChannel && linkedEvent.attendees?.length === 1) {
        const peerName = linkedEvent.attendees[0].name;
        if (peerName) {
          finalResult = {
            ...result,
            segments: result.segments.map((seg) =>
              seg.label === "Собеседник" ? { ...seg, label: peerName } : seg,
            ),
          };
        }
      }
      const session: Session = {
        id: crypto.randomUUID(),
        name: linkedEvent?.title?.trim() || cleanSessionTitle(file.name),
        createdAt: new Date().toISOString(),
        analysis: finalResult,
        summaries: {},
        ...(pendingNotes.length ? { notes: pendingNotes } : {}),
        ...(linkedEvent?.attendees?.length ? { attendees: linkedEvent.attendees } : {}),
      };
      pendingNotes = [];
      sessions = [session, ...sessions].slice(0, 50);
      current = session;
      shownMode = null;
      docQuery = "";
      docCursor = 0;
      draftRecording = null;
      void clearDraft();
      if (view === "empty" && !settingsOpen) {
        view = llmConfigured ? "review" : "document";
      } else {
        readyNotice = { id: session.id, name: session.name };
      }
      firstResultDone = true;
      announce(t('Расшифровка готова: {name}', { name: session.name }));
    } catch (caught) {
      // Отмена — не отказ: человек сам попросил остановиться, и красная плашка
      // «Связь с внутренним сервисом прервалась» здесь была бы ложью.
      if (!isCancelled(caught)) {
        const msg = caught instanceof Error ? caught.message : String(caught);
        fail(msg);
        if (/не распознано речи|пуст/i.test(msg)) {
          draftRecording = null;
          void clearDraft();
        } else {
          void loadDraft().then((d) => (draftRecording = d));
        }
      }
      view = previousView;
    } finally {
      busy = "none";
      progress = null;
      analysisAbort = null;
      stopBusyClock();
    }
  }

  async function runSummary(target: Session): Promise<boolean> {
    if (!settings || rediarizeBusy) return false;
    const activePreset = preset || settings.preset;
    error = "";
    workingOn = target.name;
    busy = "summarising";
    summaryAbort = new AbortController();
    startBusyClock();
    try {
      const result = await summarize(
        target.analysis.cache_key,
        settings.model,
        activePreset,
        settings.extra,
        target.analysis.masked_text,
        target.analysis.entity_map,
        summaryAbort.signal,
      );
      // Merged into the record as it is now, not as it was when the request went
      // out: a rename or a note typed while the model was thinking is later than
      // `target` and has to survive.
      const latest = sessions.find((s) => s.id === target.id) ?? target;
      // Only this mode is fresh now. Other modes made before the speaker split
      // changed still describe the old one, so their warning stays until each is
      // regenerated. Sessions saved before per-mode tracking treat all modes as
      // stale when the warning is present.
      const previouslyStale = latest.stale_summary_modes
        ?? (latest.summary_stale ? Object.keys(latest.summaries) : []);
      const staleModes = previouslyStale.filter((mode) => mode !== activePreset);
      const updated: Session = {
        ...latest,
        summaries: { ...latest.summaries, [activePreset]: result },
        summary_stale: staleModes.length > 0,
        stale_summary_modes: staleModes,
      };
      sessions = sessions.map((s) => (s.id === updated.id ? updated : s));
      if (current?.id === updated.id) current = updated;
      shownMode = activePreset;
      view = "document";
      announce(t('Выжимка готова'));
      return true;
    } catch (caught) {
      // Отменённая выжимка не оставляет ни ошибки, ни выжимки: панель остаётся
      // открытой, чтобы можно было нажать ещё раз.
      if (!isCancelled(caught)) fail(caught instanceof Error ? caught.message : String(caught));
      return false;
    } finally {
      busy = "none";
      summaryAbort = null;
      stopBusyClock();
    }
  }

  async function runAsk() {
    const q = askQuestion.trim();
    if (!q || askBusy) return;
    askBusy = true;
    askError = "";
    askAbort = new AbortController();
    try {
      const folderFilter = askFolder !== "__all__" ? askFolder : undefined;
      const res = await askMeetings(q, undefined, folderFilter, askAbort.signal);
      askHistory = [{ question: q, result: res }, ...askHistory];
      askQuestion = "";
    } catch (caught) {
      if (!isCancelled(caught)) {
        askError = caught instanceof Error ? caught.message : String(caught);
        // A 401/403 marks the key invalid on the server. Pull that state back so
        // the form does not keep offering a request that cannot succeed.
        const latest = await getSettings().catch(() => null);
        if (latest) settings = latest;
      }
    } finally {
      askBusy = false;
      askAbort = null;
    }
  }

  /** Asks macOS for what this recording needs, at the moment it is needed.
   *
   *  The onboarding used to demand the microphone and Accessibility before anything
   *  else worked, which blocked a person who only wanted to transcribe a file. Now the
   *  microphone is asked for when a recording starts, and the computer-audio channel
   *  checks Screen & System Audio Recording first: without it macOS hands over silence,
   *  and the «Собеседник» channel came out empty with no error at all.
   *  Returns false when the recording cannot start; the reason is already on screen. */
  async function ensureCapturePermissions(): Promise<boolean> {
    const bridge = window.protokolDesktop;
    if (!bridge?.getPermissionsStatus) return true;
    let status: { microphone: string; accessibility: boolean; screen?: string };
    try {
      status = await bridge.getPermissionsStatus();
    } catch {
      return true;
    }
    if (recMic && status.microphone !== "granted") {
      let granted = false;
      if (status.microphone === "not-determined" && bridge.requestMicrophonePermission) {
        granted = await bridge.requestMicrophonePermission().catch(() => false);
      }
      if (!granted) {
        fail(t('Нет доступа к микрофону. Разрешите его в Системных настройках → Конфиденциальность и безопасность → Микрофон.'));
        toast({
          title: t('Нужен доступ к микрофону'),
          tone: "danger",
          duration: 0,
          action: { label: t('Открыть настройки macOS'), onClick: () => bridge.openMicrophoneSettings?.() },
        });
        return false;
      }
    }
    if (recSystem && status.screen && status.screen !== "granted" && status.screen !== "not-determined") {
      fail(t('Нет доступа к записи экрана и системного звука — без него звук собеседников не записывается. Разрешите его в Системных настройках → Конфиденциальность и безопасность → Запись экрана и системного звука.'));
      toast({
        title: t('Нужен доступ к записи системного звука'),
        tone: "danger",
        duration: 0,
        action: bridge.openScreenRecordingSettings
          ? { label: t('Открыть настройки macOS'), onClick: () => bridge.openScreenRecordingSettings?.() }
          : null,
      });
      return false;
    }
    return true;
  }

  async function startRecording(calendarEvent: CalendarEvent | null = null) {
    // `recording` turns true only after the recorder is up, so the guard has to be
    // a flag set before the first await -- otherwise a second click during that
    // await opens a second microphone and the first stream is never released.
    if (recording || starting || busy !== "none") return;
    starting = true;
    error = "";
    try {
      if (!(await ensureCapturePermissions())) {
        starting = false;
        return;
      }
      pendingCalendarEvent = calendarEvent;
      liveSessionSeq += 1;
      const seq = liveSessionSeq;
      liveTurns = [];
      liveQueue = Promise.resolve();
      recorderHandle = await startMeetingRecorder({
        mic: recMic,
        system: recSystem,
        micDeviceId: recMicDeviceId || undefined,
        onLevels: (lv) => (recLevels = lv),
        onTrackEnded: (source) => {
          toast({
            title:
              source === "mic"
                ? t('Микрофон отключился во время записи.')
                : t('Захват звука компьютера прервался.'),
            tone: "danger",
            duration: 0,
          });
        },
        onLiveChunk: (blob, dualChannel, timeSec) => {
          liveQueue = liveQueue.then(async () => {
            if (seq !== liveSessionSeq || !recording) return;
            try {
              const res = await transcribeLiveChunk(blob, dualChannel);
              if (seq !== liveSessionSeq || !recording || !res.turns.length) return;
              liveTurns = [
                ...liveTurns,
                ...res.turns.map((t) => ({ timeSec, speaker: t.speaker, text: t.text })),
              ];
            } catch {
              // Live preview is best-effort; full local transcription runs on stop.
            }
          });
        },
      });
      draftRecording = null;
      detectedCallApp = "";
      recNotes = [];
      pendingNotes = [];
      recSeconds = 0;
      recPaused = false;
      recording = true;
      starting = false;
      settingsOpen = false;
      announce(t('Запись началась'));
      clearInterval(recTimer);
      recTimer = window.setInterval(() => {
        if (!recPaused) recSeconds += 1;
      }, 1000);
    } catch (caught) {
      starting = false;
      fail(caught instanceof Error ? caught.message : String(caught));
    }
  }

  function togglePauseRecording() {
    if (!recorderHandle) return;
    if (recPaused) {
      recorderHandle.resume();
      recPaused = false;
      announce(t('Запись продолжается'));
    } else {
      recorderHandle.pause();
      recPaused = true;
      announce(t('Запись на паузе'));
    }
  }

  function addRecordingNote(text: string) {
    recNotes = [...recNotes, { timeSec: recSeconds, text }];
  }

  function stopRecording() {
    if (!recorderHandle) return;
    const handle = recorderHandle;
    recorderHandle = null;
    liveSessionSeq += 1;
    liveTurns = [];
    callEndedApp = "";
    clearInterval(recTimer);
    recording = false;
    recPaused = false;
    recLevels = { mic: 0, system: 0 };
    pendingNotes = recNotes;
    recNotes = [];
    const { file, dualChannel } = handle.stop();
    announce(t('Запись остановлена, начинаем расшифровку'));
    void analyse(file, dualChannel, recDiarizeMic);
  }

  function cancelRecording() {
    recorderHandle?.cancel();
    recorderHandle = null;
    liveSessionSeq += 1;
    liveTurns = [];
    callEndedApp = "";
    clearInterval(recTimer);
    recording = false;
    recPaused = false;
    recSeconds = 0;
    recNotes = [];
    pendingNotes = [];
    recLevels = { mic: 0, system: 0 };
    announce(t('Запись удалена'));
  }

  function renameSpeaker(oldLabel: string, newLabel: string) {
    if (!current || !oldLabel || !newLabel || oldLabel === newLabel) return;
    const segments = current.analysis.segments.map((seg) =>
      (seg.label || `Спикер ${seg.speaker + 1}`) === oldLabel ? { ...seg, label: newLabel } : seg,
    );
    const updated: Session = {
      ...current,
      analysis: {
        ...current.analysis,
        segments,
      },
    };
    sessions = sessions.map((s) => (s.id === updated.id ? updated : s));
    current = updated;
  }

  /**
   * A corrected turn, masked again from the correction.
   *
   * The masked text is rebuilt by the API from the edited turns rather than patched
   * here: a name typed into a turn has to be masked exactly like a name the model
   * heard, and doing that in the browser would mean trusting the browser to run the
   * privacy rules.
   */
  async function editTurn(index: number, text: string): Promise<boolean> {
    if (!current || turnEditBusy || rediarizeBusy) return false;
    turnEditBusy = true;
    const edited = current.analysis.segments.map((segment, position) =>
      position === index ? { ...segment, text } : segment,
    );
    try {
      const rebuilt = await retranscript(
        edited.map((segment) => ({
          speaker: segment.speaker,
          start: segment.start,
          end: segment.end,
          label: segment.label ?? null,
          text: segment.text,
        })),
      );
      const updated: Session = {
        ...current,
        analysis: {
          ...current.analysis,
          transcript: rebuilt.transcript,
          masked_text: rebuilt.masked_text,
          entity_map: rebuilt.entity_map,
          entities: rebuilt.entities,
          segments: rebuilt.segments,
        },
      };
      sessions = sessions.map((item) => (item.id === updated.id ? updated : item));
      current = updated;
      // The summary was made from the text before the correction, and it stays as it
      // is: silently rewriting it would put words in the model's mouth.
      toast({
        title: t('Реплика исправлена'),
        description: Object.keys(current.summaries).length
          ? t('Выжимка не переписана — её можно сделать заново.')
          : t('Текст заново обезличен.'),
        tone: "success",
      });
      return true;
    } catch (e) {
      // Редактор остаётся открытым с тем, что человек напечатал: закрыть его на
      // ошибке значило бы потерять правку и просить набрать её заново.
      toast({ title: e instanceof Error ? e.message : String(e), tone: "danger", duration: 0 });
      return false;
    } finally {
      turnEditBusy = false;
    }
  }

  function openRediarize() {
    if (!current || !canRediarize || rediarizeBusy || busy === "summarising" || turnEditBusy) return;
    rediarizeCount = Math.min(10, Math.max(1, (analysisDualChannel ? docInterlocutors : docSpeakers) || 1));
    rediarizeError = "";
    rediarizeOpen = true;
  }

  /** Before submission the editor can be closed without touching the recording. */
  function cancelRediarize() {
    if (rediarizeBusy) return;
    rediarizeOpen = false;
    rediarizeError = "";
  }

  /**
   * The same words, split between the number of voices the person names.
   *
   * The text is not recognised again, so only the turns change. The summaries were
   * made from the old turns; they are kept and marked as describing them.
   */
  async function runRediarize() {
    if (!current || rediarizeBusy) return;
    const speakers = Math.round(Number(rediarizeCount));
    if (!Number.isFinite(speakers) || speakers < 1 || speakers > 10) {
      rediarizeError = t('Укажите число от 1 до 10.');
      return;
    }
    const targetId = current.id;
    const source = current.analysis;
    rediarizeBusy = true;
    rediarizeError = "";
    try {
      const result = await rediarize(targetId, speakers, source);
      // Merged into the record as it is now: a rename or a note made while the
      // request ran is later than the copy the request started from.
      const latest = sessions.find((s) => s.id === targetId);
      if (!latest) {
        // The meeting was deleted while the request ran: nothing left to update.
        rediarizeOpen = false;
        return;
      }
      const staleModes = Object.keys(latest.summaries);
      const updated: Session = {
        ...latest,
        analysis: result.analysis,
        summary_stale: staleModes.length > 0,
        stale_summary_modes: staleModes,
      };
      sessions = sessions.map((s) => (s.id === targetId ? updated : s));
      if (current?.id === targetId) current = updated;
      rediarizeOpen = false;
      const count = new Set(result.analysis.segments.map((s) => s.speaker)).size;
      const done = t('Спикеры перераспределены: {count}', { count: String(count) });
      announce(done);
      toast({
        title: done,
        description: Object.keys(updated.summaries).length ? t('Выжимку нужно сделать заново.') : undefined,
        tone: "success",
      });
    } catch (caught) {
      // Ошибка остаётся в окне, а прежнее разделение не тронуто.
      rediarizeError = caught instanceof Error ? caught.message : String(caught);
    } finally {
      rediarizeBusy = false;
    }
  }

  function renameSession(id: string, name: string) {
    const trimmed = name.trim();
    sessions = sessions.map((s) => (s.id === id ? { ...s, name: trimmed || s.name } : s));
    if (current?.id === id && trimmed) current = { ...current, name: trimmed };
    editingId = null;
    docRenaming = false;
  }

  // Выход из документа обратно к списку: в шапке встречи его не было вовсе, и
  // единственными путями оставались «Protokol» (уводил на Главную) и Esc, который
  // документ не закрывает.
  function backToHistory() {
    settingsOpen = false;
    historyTab = "meetings";
    view = "history";
  }

  // Меню строки истории: одно и то же для правого клика и для Shift+F10 на
  // выделенной строке. Папка и переименование раньше жили только в трёх иконках,
  // которые видны всегда, а правый клик не делал ничего.
  $: rowMenuItems = [
    { value: "open", label: t('Открыть'), shortcut: "↵" },
    { value: "rename", label: t('Переименовать'), shortcut: "F2" },
    { value: "trash", label: t('В корзину'), shortcut: "⌫", danger: true },
  ];

  /** Открыть встречу. Один путь для строки, для меню строки и для клавиатуры:
   *  раньше этот блок был скопирован в двух местах, и правку в одном из них
   *  второй не замечал. */
  function openSession(session: Session) {
    if (session.deletedAt) return;
    readyNotice = null;
    current = session;
    shownMode = null;
    docQuery = "";
    docCursor = 0;
    view = "document";
    error = "";
  }

  /** The finished transcription the person was told about from another screen. */
  function openReady(id: string) {
    const session = sessions.find((s) => s.id === id);
    if (!session) {
      readyNotice = null;
      return;
    }
    readyNotice = null;
    settingsOpen = false;
    current = session;
    shownMode = null;
    docQuery = "";
    docCursor = 0;
    view = llmConfigured ? "review" : "document";
    error = "";
  }

  /** Клик по строке истории открывает встречу в любом её месте.
   *
   *  Подсветка при наведении красила всю строку, а открывало только название:
   *  клик по дате или по пустому месту справа молчал, и это читалось как
   *  «приложение не работает». Клики по своим кнопкам, полю папки и меню
   *  остаются за ними. */
  function onRowClick(event: MouseEvent, session: Session) {
    const target = event.target as HTMLElement | null;
    if (target?.closest("button, a, input, select, textarea, label, [role=menu]")) return;
    if (selectedFolder === "__trash__") return;
    openSession(session);
  }

  function onRowMenu(event: CustomEvent, session: Session) {
    const value = (event.detail as { value?: string } | undefined)?.value;
    if (value === "open") {
      openSession(session);
    } else if (value === "rename") {
      editingId = session.id;
      draftName = session.name;
    } else if (value === "trash") {
      removeSession(session.id);
    }
  }

  function removeSession(id: string) {
    const now = new Date().toISOString();
    sessions = sessions.map((s) => (s.id === id ? { ...s, deletedAt: now } : s));
    if (current?.id === id) {
      current = null;
      view = "history";
    }
    confirmDeleteId = null;
    toast({
      title: t('Запись перемещена в корзину'),
      tone: "info",
      duration: 6000,
      action: { label: t('Отменить'), onClick: () => restoreSession(id) },
    });
  }

  function restoreSession(id: string) {
    sessions = sessions.map((s) => {
      if (s.id !== id) return s;
      const copy = { ...s };
      delete copy.deletedAt;
      return copy;
    });
  }

  function deleteForever(id: string) {
    sessions = sessions.filter((s) => s.id !== id);
    if (current?.id === id) {
      current = null;
      view = "history";
    }
    confirmDeleteId = null;
  }

  // Two steps, because both of these erase recordings from the disk and neither
  // can be undone. The first click only asks.
  let confirmEmptyTrash = false;
  let confirmClearDictations = false;

  function askEmptyTrash() {
    if (!confirmEmptyTrash) {
      confirmEmptyTrash = true;
      setTimeout(() => (confirmEmptyTrash = false), 5000);
      return;
    }
    confirmEmptyTrash = false;
    emptyTrash();
  }

  async function askClearDictations() {
    if (!confirmClearDictations) {
      confirmClearDictations = true;
      setTimeout(() => (confirmClearDictations = false), 5000);
      return;
    }
    confirmClearDictations = false;
    await clearDictations();
    dictations = [];
  }

  function emptyTrash() {
    sessions = sessions.filter((s) => !s.deletedAt);
    confirmDeleteId = null;
  }

  function setSessionFolder(id: string, folder: string) {
    const clean = folder.trim();
    sessions = sessions.map((s) => (s.id === id ? { ...s, folder: clean || undefined } : s));
    if (current?.id === id) current = { ...current, folder: clean || undefined };
  }

  function createFolder() {
    const name = newFolderName.trim();
    if (!name) return;
    if (!folders.includes(name)) {
      folders = [...folders, name];
      void saveFolders(folders).catch(() => {});
    }
    selectedFolder = name;
    newFolderName = "";
    newFolderOpen = false;
  }

  function deleteFolder(name: string) {
    folders = folders.filter((f) => f !== name);
    sessions = sessions.map((s) => (s.folder === name ? { ...s, folder: undefined } : s));
    if (current?.folder === name) current = { ...current, folder: undefined };
    if (selectedFolder === name) selectedFolder = "__all__";
    void saveFolders(folders).catch(() => {});
  }

  function stepDocSearch(dir: 1 | -1) {
    if (!docHits.length) return;
    docCursor = (docCursor + dir + docHits.length) % docHits.length;
  }

  function copyText(key: string, text: string) {
    void navigator.clipboard.writeText(text).then(() => {
      copiedKey = key;
      window.setTimeout(() => {
        if (copiedKey === key) copiedKey = "";
      }, 1500);
    });
  }

  function openSettings() {
    settingsFrom = view === "document" && current ? "document" : "empty";
    if (!settingsOpen) restoreSettingsFocus = rememberFocus();
    settingsOpen = true;
  }

  /** Leaves Settings the way it was entered: the keyboard goes back to the control
   *  that opened it, not to the top of the window. */
  function closeSettings() {
    if (isStandaloneSettings) {
      closeStandaloneSettings();
      return;
    }
    settingsOpen = false;
    const back = restoreSettingsFocus;
    restoreSettingsFocus = null;
    if (back) {
      skipNextViewFocus = true;
      back();
    }
  }

  function closeStandaloneSettings() {
    if (window.protokolDesktop?.closeSettingsWindow) {
      window.protokolDesktop.closeSettingsWindow();
      return;
    }
    // No shell to close the window: open the app itself in its place.
    window.location.search = "";
  }

  function onSettingsSaved(saved: SettingsState) {
    settings = saved;
    preset = saved.preset;
    pendingScale = null;
    try {
      settingsChannel?.postMessage({ type: "saved" });
    } catch {
      /* a closed channel only means no second window to tell */
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    dragDepth = 0;
    dragging = false;
    if (recording) return;
    const files = Array.from(event.dataTransfer?.files ?? []);
    for (const file of files) enqueue(file);
  }

  function onFileSelected(event: Event) {
    const input = event.currentTarget as HTMLInputElement;
    const files = Array.from(input.files ?? []);
    input.value = "";
    if (recording || files.length === 0) return;
    for (const file of files) enqueue(file);
  }

  function onRenameKey(id: string, event: KeyboardEvent) {
    if (event.key === "Enter") renameSession(id, draftName);
    if (event.key === "Escape") editingId = null;
  }

  function onBeforeUnload(event: BeforeUnloadEvent) {
    if (!recording) return;
    event.preventDefault();
    event.returnValue = "";
  }

  function onGlobalKey(event: KeyboardEvent) {
    // A dialog, a field or a menu that already handled the key owns it.
    if (event.defaultPrevented) return;
    const target = event.target as HTMLElement | null;
    const inField =
      target instanceof HTMLInputElement ||
      target instanceof HTMLTextAreaElement ||
      target instanceof HTMLSelectElement ||
      Boolean(target?.isContentEditable);

    if (event.key === "Escape") {
      // The topmost layer takes Escape, one layer per press. A modal on screen closes
      // itself; Settings behind it used to close in the same keystroke.
      if (engineDown) {
        engineDown = null;
        return;
      }
      if (modalOpen()) return;
      if (redoOpen) redoOpen = false;
      else if (settingsOpen && !isStandaloneSettings) closeSettings();
      else if (confirmDeleteId) confirmDeleteId = null;
      else if (query) query = "";
      return;
    }
    if (isStandaloneSettings) return;
    // Find next / previous, the macOS way. Return used to do this from anywhere on the
    // page, which took Return away from every focused button and link in the document.
    if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === "g") {
      if (showDocument && docHits.length) {
        event.preventDefault();
        stepDocSearch(event.shiftKey ? -1 : 1);
      }
      return;
    }
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "o") {
      event.preventDefault();
      if (busy === "none" && !recording) fileInput?.click();
      return;
    }
    if ((event.metaKey || event.ctrlKey) && event.key === "[") {
      event.preventDefault();
      if (showDocument) backToHistory();
      return;
    }
    if (event.key === "/" && !inField && showDocument && !settingsOpen) {
      // Built from the dictionary, not written out: in an English window the label
      // is "Search the transcript", and a literal selector stopped finding it.
      const el = document.querySelector<HTMLInputElement>(
        `input[aria-label="${t('Поиск по расшифровке')}"]`,
      );
      if (el) {
        event.preventDefault();
        el.focus();
        el.select();
      }
      return;
    }
    // Return is deliberately not handled here: in the search field it steps through
    // the matches (Transcript.svelte), and everywhere else it belongs to the control
    // that has the focus.
  }

  // ------------------------------------------------------------ focus and voice
  // A view that changes moves the keyboard to its heading, so a screen reader reads
  // where the person now is and the next Tab starts inside the new view rather than
  // at the button that left the old one.
  let lastViewKey = "";
  let skipNextViewFocus = false;
  $: viewKey = settingsOpen
    ? "settings"
    : modelsMissing
      ? "models"
      : showOnboarding
        ? "onboarding"
        : `${view}:${current?.id ?? ""}`;
  $: if (booted) onViewKey(viewKey);

  function onViewKey(key: string) {
    if (key === lastViewKey) return;
    const first = lastViewKey === "";
    lastViewKey = key;
    if (first) return;
    if (skipNextViewFocus) {
      skipNextViewFocus = false;
      return;
    }
    void tick().then(() => focusHeading(mainEl));
  }

  // Analysis stages are announced when the stage changes, not on every percent.
  let lastStage = "";
  $: if (busy === "analysing" && progress && progress.stage !== lastStage) {
    lastStage = progress.stage;
    if (progress.message) announce(progress.message);
  }
  $: if (busy !== "analysing") lastStage = "";

  // Переименование из строки: F2 и карандаш раньше открывали поле, но фокус
  // оставался на body, и Esc поле не закрывал — клавиатурой переименовать было
  // нельзя. Курсор ставим в само поле и выделяем старое название.
  function startRename(id: string, name: string) {
    editingId = id;
    draftName = name;
    void tick().then(() => {
      const input = listEl?.querySelector<HTMLInputElement>(`li[data-id="${id}"] input`);
      input?.focus();
      input?.select();
    });
  }

  function onHistoryKey(event: KeyboardEvent) {
    if (!listEl) return;
    const items = Array.from(listEl.querySelectorAll<HTMLElement>("[data-item]"));
    const activeEl = document.activeElement as HTMLElement | null;
    const at = activeEl ? items.indexOf(activeEl.closest<HTMLElement>("[data-item]") as HTMLElement) : -1;
    const stepTo = (idx: number) => items[idx]?.querySelector<HTMLElement>("button, a")?.focus();
    if (event.key === "ArrowDown" && at > -1 && at < items.length - 1) {
      event.preventDefault();
      stepTo(at + 1);
    } else if (event.key === "ArrowUp" && at > 0) {
      event.preventDefault();
      stepTo(at - 1);
    } else if (event.key === "F2" && at > -1) {
      event.preventDefault();
      const id = items[at].dataset.id ?? "";
      startRename(id, items[at].dataset.name ?? "");
    } else if ((event.key === "Delete" || event.key === "Backspace") && at > -1 && editingId === null) {
      event.preventDefault();
      confirmDeleteId = items[at].dataset.id ?? null;
    }
  }

  let unsubTray: (() => void) | undefined;
  let unsubCall: (() => void) | undefined;

  let unsubSystemTheme: (() => void) | undefined;

  async function refreshDictations() {
    dictations = await getDictations().catch(() => []);
  }

  let unsubDictation: (() => void) | undefined;
  let unsubOpenFile: (() => void) | undefined;
  let unsubSidecarDown: (() => void) | undefined;

  async function reloadSettings() {
    try {
      const loaded = await getSettings();
      settings = loaded;
      if (!preset) preset = loaded.preset;
    } catch {
      /* the window keeps what it had */
    }
  }

  let unsubSettingsSync: (() => void) | undefined;

  onMount(async () => {
    if (isDictationOverlay) return;
    if (isStandaloneSettings) {
      // The settings window is the form and nothing else: no tray, no call detection,
      // no file opening. Two windows listening to the tray would start two recorders.
      await Promise.allSettled([
        refreshModels(),
        getS3().then((s) => (s3State = s)).catch(() => (s3State = null)),
        getSettings()
          .then((loaded) => {
            settings = loaded;
            preset = loaded.preset;
            if (loaded.theme === "dark" || loaded.theme === "light" || loaded.theme === "system") {
              themeMode = loaded.theme;
            }
          })
          .catch(() => (settings = null)),
      ]);
      booted = true;
      return;
    }
    // Settings saved in the other window, or anywhere while this one was in the
    // background: read them again so the privacy line and the review screen are current.
    const onSettingsMessage = () => void reloadSettings();
    settingsChannel?.addEventListener("message", onSettingsMessage);
    window.addEventListener("focus", onSettingsMessage);
    unsubSettingsSync = () => {
      settingsChannel?.removeEventListener("message", onSettingsMessage);
      window.removeEventListener("focus", onSettingsMessage);
    };
    void refreshDictations();
    unsubDictation = window.protokolDesktop?.onDictationUpdated?.(() => {
      void refreshDictations();
    });
    unsubSidecarDown = window.protokolDesktop?.onSidecarDown?.((payload) => {
      engineDown = payload;
      engineRestarting = false;
    });
    unsubOpenFile = window.protokolDesktop?.onOpenAudioFile?.((payload) => {
      if (!payload?.name || !payload?.bytes) return;
      const file = new File([new Uint8Array(payload.bytes)], payload.name);
      if (!recording) enqueue(file);
      window.protokolDesktop?.ackOpenAudioFile?.(payload.path || payload.name);
    });
    if (typeof window !== "undefined" && window.matchMedia) {
      const mq = window.matchMedia("(prefers-color-scheme: dark)");
      const onMqChange = (e: MediaQueryListEvent) => {
        systemPrefersDark = e.matches;
      };
      mq.addEventListener?.("change", onMqChange);
      unsubSystemTheme = () => mq.removeEventListener?.("change", onMqChange);
    }
    unsubTray = window.protokolDesktop?.onTrayAction((action) => {
      if (action === "start") void startRecording();
      else if (action === "stop") stopRecording();
      // Пункты меню приложения приходят тем же каналом: «Настройки…» на ⌘,
      // и «Открыть аудио…» на ⌘O, которые иначе живут только в окне.
      else if (action === "settings") openSettings();
      else if (action === "open-file") {
        if (busy === "none" && !recording) fileInput?.click();
      } else if (action === "history") backToHistory();
      else if (action === "home") goHome();
      else if (action === "print") {
        if (current) window.print();
      } else if (action === "find") {
        if (showDocument) focusTranscriptSearch();
      } else if (action === "export-txt") {
        exportCurrent("txt");
      } else if (action === "export-md") {
        exportCurrent("md");
      } else if (action === "toggle-sidebar") {
        toggleRail();
      } else if (action === "help") {
        settingsOpen = false;
        view = "help";
      }
    });
    unsubCall = window.protokolDesktop?.onCallDetected?.((appName) => {
      if (!recording && busy === "none") detectedCallApp = appName;
    });
    const unsubCallEnded = window.protokolDesktop?.onCallEnded?.((appName) => {
      if (recording) callEndedApp = appName;
    });

    await Promise.allSettled([
      refreshModels(),
      loadDraft().then((d) => (draftRecording = d)),
      getS3().then((s) => (s3State = s)).catch(() => (s3State = null)),
      getFolders().then((f) => (folders = f)).catch(() => (folders = [])),
      getFormats()
        .then((f) => (audioFormats = f.audio))
        .catch(() => {}),
      getUpcomingCalendar()
        .then((res) => (upcomingEvents = res.events ?? []))
        .catch(() => (upcomingEvents = [])),
      getAppUpdate()
        .then((u) => (appUpdate = u.update_available ? u : null))
        .catch(() => (appUpdate = null)),
      getSettings()
        .then((loaded) => {
          settings = loaded;
          preset = loaded.preset;
          if (loaded.theme === "dark" || loaded.theme === "light" || loaded.theme === "system") {
            themeMode = loaded.theme;
          }
        })
        .catch(() => (settings = null)),
      getSessions()
        .then((loaded) => {
          sessions = loaded.map((s) => ({ ...s, name: cleanSessionTitle(s.name) }));
          acceptHistorySnapshot(sessions);
          sessionsLoaded = true;
        })
        .catch(() => {
          sessions = [];
          sessionsLoaded = true;
        }),
    ]);
    booted = true;
  });

  onDestroy(() => {
    clearInterval(recTimer);
    clearTimeout(estimateTimer);
    stopBusyClock();
    analysisAbort?.abort();
    summaryAbort?.abort();
    askAbort?.abort();
    unsubTray?.();
    unsubCall?.();
    unsubSystemTheme?.();
    unsubDictation?.();
    unsubOpenFile?.();
    unsubSidecarDown?.();
    unsubSettingsSync?.();
    settingsChannel?.close();
  });

  function restartEngine() {
    engineRestarting = true;
    window.protokolDesktop?.restartSidecar?.();
    // No reply means no shell to ask: say so rather than spin forever.
    if (!window.protokolDesktop?.restartSidecar) {
      engineRestarting = false;
      engineDown = { message: t('Перезапуск доступен только в приложении'), detail: "" };
    }
  }

  function presetLabels(): Record<string, string> {
    return Object.fromEntries((settings?.presets ?? []).map((item) => [item.key, item.label]));
  }

  /** Short human label for the dictation history badge; the stored value is a key. */
  function dictationPresetLabel(preset: string): string {
    switch (preset) {
      case "none":
        return t('Без обработки');
      case "clean":
        return t('Почищено');
      case "message":
        return t('Сообщение');
      case "task":
        return t('Задача');
      case "custom":
        return t('Свой промпт');
      default:
        return preset;
    }
  }

  /** The base of an exported file name, marked when the file holds placeholders only,
   *  so the two variants cannot be mistaken for each other in Finder. */
  function exportBase(kind: ExportKind): string {
    const base = (current?.name ?? "").replace(/\.[^.]+$/, "");
    return kind === "masked" ? `${base} (${t('обезличено')})` : base;
  }

  function focusTranscriptSearch() {
    const el = document.querySelector<HTMLInputElement>(
      `input[aria-label="${t('Поиск по расшифровке')}"]`,
    );
    el?.focus();
    el?.select();
  }

  function exportCurrent(kind: "txt" | "md") {
    if (!current) return;
    if (kind === "txt") {
      downloadText(
        `${exportBase(exportKind)} (${t('расшифровка')}).txt`,
        buildReport(current, presetLabels(), exportKind),
      );
    } else {
      downloadText(
        `${exportBase(exportKind)} (${t('протокол')}).md`,
        buildMarkdownReport(current, presetLabels(), exportKind),
      );
    }
  }

  function toggleRail() {
    railHidden = !railHidden;
    announce(railHidden ? t('Боковая панель скрыта') : t('Боковая панель показана'));
  }

  async function pushToS3() {
    if (!current || !settings) return;
    s3Uploading = true;
    try {
      const md = buildMarkdownReport(current, presetLabels(), exportKind);
      const name = `${exportBase(exportKind)}.md`;
      const res = await uploadToS3(name, md);
      toast({ title: t('Сохранено в S3: {uri}', { uri: res.uri }), tone: "success" });
    } catch (e) {
      toast({ title: e instanceof Error ? e.message : String(e), tone: "danger", duration: 0 });
    } finally {
      s3Uploading = false;
    }
  }

  function openEmailDialog() {
    if (!current) return;
    emailTo = "";
    emailKind = exportKind;
    emailOpen = true;
  }

  async function sendProtocolEmail() {
    if (!current) return;
    const to = emailTo.trim();
    if (!to.includes("@")) {
      toast({ title: t('Укажите адрес получателя'), tone: "danger" });
      return;
    }
    emailSending = true;
    try {
      const kind = emailKind ?? exportKind;
      const subject = `${t(PRODUCT_NAME)}: ${current.name}`;
      const res = await sendByEmail(to, subject, buildMarkdownReport(current, presetLabels(), kind));
      emailOpen = false;
      toast({ title: t('Письмо отправлено: {to}', { to: res.to }), tone: "success" });
    } catch (e) {
      toast({ title: e instanceof Error ? e.message : String(e), tone: "danger", duration: 0 });
    } finally {
      emailSending = false;
    }
  }

  async function shareProtocol() {
    if (!current) return;
    const kind = exportKind;
    const title = `${t(PRODUCT_NAME)}: ${current.name}`;
    const text = buildMarkdownReport(current, presetLabels(), kind);
    const filename = `${exportBase(kind)}.md`;
    // Desktop: the shell's share handoff (temp file + system dialog).
    const desktop = window.protokolDesktop?.shareText;
    if (desktop) {
      try {
        const res = await desktop({ title, text, filename });
        if (res.ok) {
          toast({ title: t('Готово к отправке'), tone: "success" });
          return;
        }
      } catch {
        /* fall through to the browser paths below */
      }
    }
    // Browser / no shell: Web Share API where it exists, otherwise mailto.
    const navShare = (navigator as Navigator & { share?: (d: ShareData) => Promise<void> }).share;
    if (navShare) {
      try {
        await navShare.call(navigator, { title, text });
        return;
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") return;
      }
    }
    const mailto = `mailto:?subject=${encodeURIComponent(title)}&body=${encodeURIComponent(text.slice(0, 1800))}`;
    window.location.href = mailto;
  }
</script>

<svelte:window on:keydown={onGlobalKey} on:beforeunload={onBeforeUnload} on:resize={applyEffectiveWidth} />

<!-- One polite region for the whole window: views, stages, recording, completion. -->
<div class="sr-only" role="status" aria-live="polite" aria-atomic="true" data-announcer>{$announcement}</div>

{#if isDictationOverlay}
  <DictationOverlay />
{:else if isStandaloneSettings}
  <div class="standalone-settings flex min-h-screen flex-col bg-canvas text-ink">
    <!-- The window's own title bar carries the traffic lights; this strip is the drag
         area under them and the one way out that does not need the mouse on a corner. -->
    <div class={`macos-titlebar no-print sticky top-0 z-10 flex items-center justify-between gap-3 border-b border-line bg-canvas/95 py-2 backdrop-blur ${isDesktopMac ? "pl-[80px]" : "pl-4"} ${isDesktopWin ? "pr-[146px]" : "pr-3"}`}>
      <h1 class="text-[15px] font-semibold text-ink">{t('Настройки')}</h1>
      <Button variant="secondary" size="sm" on:click={closeStandaloneSettings}>
        {t('Закрыть')}
      </Button>
    </div>
    <main bind:this={mainEl} class="min-w-0 flex-1 px-4 py-5 lg:px-8">
      <div class="mx-auto max-w-4xl">
        {#if booted}
          <section id="settings-panel" aria-label={t('Настройки')} class="space-y-4">
            <SettingsPanel
              standalone
              initialState={settings}
              initialS3={s3State}
              onSaved={onSettingsSaved}
              onTextScaleChange={(scale) => (pendingScale = scale)}
              onModelsChanged={() => void refreshModels()}
              onS3Saved={(saved) => (s3State = saved)}
              {themeMode}
              onThemeChange={setTheme}
            />
          </section>
        {/if}
      </div>
    </main>
  </div>
  <Toaster />
{:else}
<div class="flex min-h-screen flex-col bg-canvas text-ink" style={isDesktopWin ? "--ui-safe-right: 146px;" : undefined}>
  <TopBar title="" sticky bordered class="macos-titlebar no-print">
    <div slot="leading" class={`flex min-w-0 items-center gap-2 ${isDesktopMac ? "pl-[72px]" : "pl-2"}`}>
      <button
        type="button"
        class="flex shrink-0 items-center gap-2.5 rounded-ui text-left transition-opacity hover:opacity-80"
        on:click={goHome}
      >
        <svg viewBox="0 0 32 32" class="h-6 w-6 shrink-0" role="img" aria-label={t(PRODUCT_NAME)}>
          <rect width="32" height="32" rx="7" fill="#141414" />
          <rect x="8" y="6" width="16" height="20" rx="2.5" fill="#ebdbb2" />
          <rect x="11" y="11" width="10" height="2" rx="1" fill="#7c6f64" />
          <rect x="11" y="15" width="7" height="2" rx="1" fill="#7c6f64" />
          <rect x="11" y="19" width="10" height="3" rx="0.75" fill="#141414" />
        </svg>
        <span class="whitespace-nowrap text-sm font-bold tracking-tight text-ink">{t(PRODUCT_NAME)}</span>
      </button>
      {#if settingsOpen}
        <span class="hidden text-xs text-ink-faint sm:inline">/</span>
        <span class="hidden truncate text-xs text-ink-soft sm:inline">{t('Настройки')}</span>
      {:else if view === "history"}
        <span class="hidden text-xs text-ink-faint sm:inline">/</span>
        <span class="hidden truncate text-xs text-ink-soft sm:inline">{t('История')}</span>
      {:else if showDocument && current}
        <span class="hidden text-xs text-ink-faint sm:inline">/</span>
        <span class="hidden max-w-[16rem] truncate text-xs text-ink-soft sm:inline">{current.name}</span>
      {:else if showReview && current}
        <span class="hidden text-xs text-ink-faint sm:inline">/</span>
        <span class="hidden max-w-[16rem] truncate text-xs text-ink-soft sm:inline">{t('Проверка перед отправкой')}</span>
      {/if}
    </div>
    <svelte:fragment slot="actions">
      <div class="no-print flex items-center gap-1.5">
        {#if (showDocument || showReview) && !settingsOpen}
          <Button
            variant="secondary"
            size="sm"
            aria-label={t('Новая встреча')}
            title={t('Новая встреча')}
            disabled={busy !== "none" || recording}
            on:click={goHome}
          >
            <Plus class="mr-1 inline h-3.5 w-3.5" />
            <span class="hidden sm:inline">{t('Новая встреча')}</span>
          </Button>
        {/if}
      </div>
    </svelte:fragment>
  </TopBar>

  <!-- The theme switch sits in the bottom-left corner: it is used rarely, and
       up in the bar it competed with the window controls on Windows. -->
  <div
    class="no-print fixed z-40"
    style="bottom: calc(0.75rem + env(safe-area-inset-bottom, 0px)); left: calc(0.75rem + env(safe-area-inset-left, 0px));"
  >
    <IconButton
      label={t('{theme}. Переключить', { theme: themeLabel(themeMode) })}
      title={t('{theme}. Переключить: тёмная, светлая, системная', { theme: themeLabel(themeMode) })}
      size="sm"
      on:click={cycleTheme}
    >
      {#if themeMode === "system"}
        <Monitor class="h-4 w-4" />
      {:else if theme === "dark"}
        <Sun class="h-4 w-4" />
      {:else}
        <Moon class="h-4 w-4" />
      {/if}
    </IconButton>
  </div>

  {#if booted}
  <div
    class={(modelsMissing || wizardActive || showOnboarding) && !settingsOpen
      ? "mx-auto flex w-full max-w-6xl flex-1 flex-col justify-center px-4 py-6"
      : `app-grid grid flex-1 grid-cols-1 print:grid-cols-1 ${railHidden ? "" : "min-[900px]:grid-cols-[270px_minmax(0,1fr)]"}`}
  >
    {#if !((modelsMissing || wizardActive || showOnboarding) && !settingsOpen)}
    <div class={`rail no-print border-b border-line bg-surface min-[900px]:border-b-0 min-[900px]:border-r ${railHidden ? "hidden" : ""}`}>
      <Sidebar label={t('Навигация')} width="100%" bordered={false} scroll={false} class="!bg-surface">
        <div class="rail-inner px-2 py-3">
          <nav aria-label={t('Разделы')} class="rail-nav space-y-1">
            <SidebarItem
              active={!settingsOpen && view === "empty"}
              label={t('Главная')}
              on:click={goHome}
            >
              <div class="flex items-center gap-2.5 text-sm font-medium">
                <Home class="h-4 w-4 shrink-0" />
                <span>{t('Главная')}</span>
              </div>
            </SidebarItem>
            <!-- Пункт остаётся рабочей кнопкой, а не `disabled` и не `aria-disabled`:
                 у выключенной кнопки нет фокуса, объяснение в `title` не доходит ни до
                 клавиатуры, ни до тех, кто не держит курсор над пунктом, а `aria-disabled`
                 обещает, что нажатие ничего не сделает — здесь оно ведёт в настройки. -->
            <SidebarItem
              active={!settingsOpen && view === "ask"}
              class={llmConfigured ? "" : "opacity-60"}
              label={t('Спросить')}
              title={llmConfigured ? undefined : t('Для ответов нужна модель: ключ или локальная LLM в настройках')}
              on:click={() => {
                if (!llmConfigured) {
                  openSettings();
                  toast({
                    title: t('Сначала подключите модель'),
                    description: t('«Спросить» отвечает через модель. Укажите ключ API или адрес локальной LLM — расшифровки и выжимки работают и без неё.'),
                    tone: "info",
                    duration: 5000,
                  });
                  return;
                }
                settingsOpen = false;
                view = "ask";
                error = "";
              }}
            >
              <div class="flex items-center gap-2.5 text-sm font-medium">
                <MessageSquare class="h-4 w-4 shrink-0" />
                <span>{t('Спросить')}</span>
              </div>
            </SidebarItem>
            <SidebarItem
              active={!settingsOpen && (view === "history" || showDocument || showReview)}
              label={t('История')}
              on:click={goHistory}
            >
              <div class="flex items-center justify-between gap-2 text-sm font-medium">
                <span class="flex items-center gap-2.5">
                  <History class="h-4 w-4 shrink-0" />
                  <span>{t('История')}</span>
                </span>
                {#if activeSessions.length > 0}
                  <span class="text-xs tabular-nums text-ink-faint">{activeSessions.length}</span>
                {/if}
              </div>
            </SidebarItem>
            <SidebarItem
              active={!settingsOpen && view === "dictation"}
              label={t('Диктовка')}
              on:click={() => {
                settingsOpen = false;
                view = "dictation";
                error = "";
              }}
            >
              <div class="flex items-center gap-2.5 text-sm font-medium">
                <Mic class="h-4 w-4 shrink-0" />
                <span>{t('Диктовка')}</span>
              </div>
            </SidebarItem>
            <SidebarItem
              active={!settingsOpen && view === "vocabulary"}
              label={t('Словарь')}
              on:click={() => {
                settingsOpen = false;
                view = "vocabulary";
                error = "";
              }}
            >
              <div class="flex items-center justify-between gap-2 text-sm font-medium">
                <span class="flex items-center gap-2.5">
                  <BookOpen class="h-4 w-4 shrink-0" />
                  <span>{t('Словарь')}</span>
                </span>
                {#if (settings?.jargon?.length ?? 0) > 0}
                  <span class="text-xs tabular-nums text-ink-faint">{settings?.jargon?.length}</span>
                {/if}
              </div>
            </SidebarItem>
            <SidebarItem
              active={settingsOpen}
              label={t('Настройки')}
              on:click={openSettings}
            >
              <div class="flex items-center gap-2.5 text-sm font-medium">
                <SettingsIcon class="h-4 w-4 shrink-0" />
                <span>{t('Настройки')}</span>
              </div>
            </SidebarItem>
            <SidebarItem
              active={!settingsOpen && view === "help"}
              label={t('Справка')}
              on:click={() => {
                settingsOpen = false;
                view = "help";
                error = "";
              }}
            >
              <div class="flex items-center gap-2.5 text-sm font-medium">
                <HelpCircle class="h-4 w-4 shrink-0" />
                <span>{t('Справка')}</span>
              </div>
            </SidebarItem>
          </nav>
        </div>
      </Sidebar>
    </div>
    {/if}

    <!-- svelte-ignore a11y-no-noninteractive-element-interactions -->
    <main
      bind:this={mainEl}
      class={`min-w-0 px-4 py-6 lg:px-10 ${dragging ? "rounded-md ring-2 ring-accent" : ""}`}
      on:dragenter|preventDefault={() => {
        dragDepth += 1;
        dragging = true;
      }}
      on:dragover|preventDefault={(e) => {
        if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
      }}
      on:dragleave|preventDefault={() => {
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0) dragging = false;
      }}
      on:drop={onDrop}
    >
      <input
        bind:this={fileInput}
        type="file"
        accept="audio/*,.wav,.mp3,.m4a,.ogg,.flac,.mp4"
        multiple
        class="hidden"
        on:change={onFileSelected}
      />

      <div class="mx-auto max-w-4xl">

      <!-- Above the view chain, settings included: opening Настройки mid-task
           used to hide the only progress indicator (and its Cancel) outright. -->
      {#if readyNotice}
        <Notice
          tone="success"
          class="no-print mb-6"
          title={t('Расшифровка готова: {name}', { name: readyNotice.name })}
          dismissible
          dismissLabel={t('Скрыть')}
          on:dismiss={() => (readyNotice = null)}
        >
          <div class="no-print mt-2">
            <Button variant="secondary" size="sm" on:click={() => readyNotice && openReady(readyNotice.id)}>
              {t('Открыть')}
            </Button>
          </div>
        </Notice>
      {/if}
      {#if busy === "analysing" && progress && (view !== "history" || settingsOpen)}
        <Card padding="lg" class="no-print mb-6 space-y-3">
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <h2 class="text-base font-bold text-ink">{t('Обрабатываем запись')}</h2>
            <span class="text-xs tabular-nums text-ink-faint">{elapsedLabel(busySeconds)}</span>
          </div>
          <Progress value={progress.pct} max={100} label={progress.message} />
          <div class="flex flex-wrap items-center justify-between gap-3">
            {#if workingOn}
              <p class="min-w-0 truncate text-xs text-ink-soft">{workingOn}</p>
            {:else}
              <span></span>
            {/if}
            <Button variant="secondary" size="sm" on:click={cancelAnalysis}>
              {t('Отменить')}
            </Button>
          </div>
          <p class="text-xs text-ink-faint">
            {t('Распознавание уже сделанной части сохранится в кеше: загрузите файл снова, и повторный разбор пойдёт быстрее.')}
          </p>
        </Card>
      {:else if busy === "summarising"}
        <!-- Липнет к верху окна: выжимку запускают из панели внизу документа, и
             карточка, уехавшая вместе с прокруткой, оставляла человека без
             единого способа остановить ожидание. -->
        <Card padding="lg" class="no-print sticky top-0 z-20 mb-6 space-y-3 bg-surface/95 backdrop-blur">
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <h2 class="text-base font-bold text-ink">{t('Составляем выжимку')}</h2>
            <span class="text-xs tabular-nums text-ink-faint">{elapsedLabel(busySeconds)}</span>
          </div>
          <Progress value={0} max={100} indeterminate label={t('Модель читает текст и пишет выжимку')} />
          <div class="flex flex-wrap items-center justify-between gap-3">
            {#if workingOn}
              <p class="min-w-0 truncate text-xs text-ink-soft">{workingOn}</p>
            {:else}
              <span></span>
            {/if}
            <Button variant="secondary" size="sm" on:click={cancelSummary}>
              {t('Отменить')}
            </Button>
          </div>
          <p class="text-xs text-ink-faint">
            {t('Отмена прекращает ожидание. Провайдер может успеть посчитать запрос — тогда он будет оплачен, а ответ не покажется.')}
          </p>
        </Card>
      {/if}

      {#if settingsOpen}
        <section id="settings-panel" aria-label={t('Настройки')} class="space-y-4">
          <div>
            <h2 class="text-xl font-bold text-ink">{t('Настройки')}</h2>
            <p class="mt-1 text-sm text-ink-soft">
              {t('Сервис выжимки, ключ и локальные модели. Всё хранится на этом компьютере — кроме самой записи, если вы включите удалённое распознавание.')}
            </p>
          </div>
          <SettingsPanel
            initialState={settings}
            initialS3={s3State}
            busy={busy !== "none" || recording}
            onSaved={onSettingsSaved}
            onTextScaleChange={(scale) => (pendingScale = scale)}
            onModelsChanged={() => void refreshModels()}
            onS3Saved={(saved) => (s3State = saved)}
            {themeMode}
            onThemeChange={setTheme}
          />
        </section>
      {:else if (modelsMissing && localModels) || wizardActive}
        <FirstRunWizard
          state={localModels ?? { ready: false, allowed: true, folder: "", models: [] }}
          {firstResultDone}
          onStart={() => (wizardActive = true)}
          onDone={() => void refreshModels()}
          onPickFile={continueWithFiles}
          onOpenDictation={() => {
            settingsOpen = false;
            view = "dictation";
          }}
          onFinish={finishWizard}
        />
      {:else if showOnboarding}
        <Onboarding
          onFinish={finishOnboarding}
          onFilesOnly={continueWithFiles}
          onOpenSettings={() => {
            finishOnboarding();
            openSettings();
          }}
          onOpenDictation={() => {
            finishOnboarding();
            settingsOpen = false;
            view = "dictation";
          }}
        />
      {:else}
        {#if !recording && draftRecording && busy === "none"}
          <div class="no-print mb-6">
            <Notice tone="warning" title={t('Найдена незавершённая запись ({duration})', { duration: humanDuration(draftRecording.durationSec) })}>
              <p class="mb-2 text-xs">{t('Осталась в локальном хранилище после прошлого закрытия.')}</p>
              <div class="flex flex-wrap items-center justify-end gap-2">
                <Button
                  variant="quiet"
                  size="sm"
                  on:click={() => {
                    draftRecording = null;
                    void clearDraft();
                  }}
                >
                  {t('Удалить')}
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  on:click={() => {
                    if (!draftRecording) return;
                    const { file, dualChannel } = draftRecording.buildFile();
                    draftRecording = null;
                    void analyse(file, dualChannel);
                  }}
                >
                  {t('Восстановить и расшифровать')}
                </Button>
              </div>
            </Notice>
          </div>
        {/if}

        {#if appUpdate?.update_available && !updateDismissed}
          <div class="no-print mb-4">
            <Notice
              tone="info"
              title={t('Доступна новая версия Protokol ({version})', { version: appUpdate.latest_version ?? '' })}
              dismissible
              dismissLabel={t('Скрыть')}
              on:dismiss={() => (updateDismissed = true)}
            >
              <div class="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
                <span>{t('Текущая версия: {version}', { version: appUpdate.current_version })}</span>
                {#if appUpdate.download_url}
                  <a
                    href={appUpdate.download_url}
                    target="_blank"
                    rel="noreferrer"
                    class="font-semibold underline hover:text-ink"
                  >
                    {t('Скачать обновление')}
                  </a>
                {/if}
              </div>
            </Notice>
          </div>
        {/if}

        {#if !recording && detectedCallApp && busy === "none"}
          <div class="no-print mb-6">
            <Notice tone="info" title={t('Обнаружен звонок ({app})', { app: detectedCallApp })}>
              <div class="mt-2 flex flex-wrap items-center justify-end gap-2">
                <Button variant="quiet" size="sm" on:click={() => (detectedCallApp = "")}>
                  {t('Скрыть')}
                </Button>
                <Button variant="primary" size="sm" on:click={() => void startRecording()}>
                  {t('Начать запись')}
                </Button>
              </div>
            </Notice>
          </div>
        {/if}

        {#if recording && callEndedApp}
          <div class="no-print mb-4">
            <Notice tone="info" title={t('Звонок ({app}) завершился', { app: callEndedApp })}>
              <div class="mt-2 flex flex-wrap items-center justify-end gap-2">
                <Button variant="quiet" size="sm" on:click={() => (callEndedApp = "")}>
                  {t('Продолжить запись')}
                </Button>
                <Button variant="primary" size="sm" on:click={stopRecording}>
                  {t('Стоп и расшифровать')}
                </Button>
              </div>
            </Notice>
          </div>
        {/if}

        {#if recording}
          <Recorder
            mode="bar"
            seconds={recSeconds}
            paused={recPaused}
            mic={recMic}
            system={recSystem}
            levels={recLevels}
            notes={recNotes}
            {liveTurns}
            onPauseToggle={togglePauseRecording}
            onStop={stopRecording}
            onCancel={cancelRecording}
            onAddNote={addRecordingNote}
          />
        {/if}

        {#if error}
          <div class="mb-6">
            <Notice tone="danger" title={t('Не получилось')} dismissible dismissLabel={t('Скрыть')} on:dismiss={() => (error = "")}>
              {error}
            </Notice>
          </div>
        {/if}

        {#if view === "empty" && busy !== "analysing"}
          <div class="no-print space-y-6">
            <div class="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
              <div>
                <h2 class="text-xl font-bold tracking-tight text-ink">{t('Новая встреча')}</h2>
                <p class="mt-1 text-sm text-ink-soft">
                  {privacy === "remote-stt" || privacy === "remote-stt-unmasked"
                    ? t('Запишите звонок или загрузите файл. Распознавание сейчас идёт в удалённом сервисе — это меняется в настройках.')
                    : t('Запишите звонок или загрузите файл — расшифровка работает на этом компьютере.')}
                </p>
              </div>
              <!-- The claim follows the settings: local and masked, the recording sent to a
                   remote recogniser, or masking off. It used to say «ПДн не покидают
                   устройство» in all three. -->
              <PrivacyBadge
                {settings}
                onExplain={() => {
                  settingsOpen = false;
                  view = "help";
                  error = "";
                  helpTopic = "meetings";
                }}
              />
            </div>

            <div class="home-grid grid gap-5 md:grid-cols-2">
              <Card padding="lg" class="flex flex-col justify-between gap-5">
                <div class="space-y-2">
                  <h3 class="text-base font-bold text-ink">{t('Записать звонок')}</h3>
                  <p class="text-xs leading-relaxed text-ink-soft">
                    {t('Пишет ваш микрофон и звук компьютера в два отдельных канала: реплики разделятся на «Вы» и «Собеседник».')}
                  </p>
                </div>

                <Recorder
                  mode="controls"
                  bind:mic={recMic}
                  bind:system={recSystem}
                  bind:micDeviceId={recMicDeviceId}
                  bind:diarizeMic={recDiarizeMic}
                  bind:separate
                  {speakersReady}
                  disabled={busy !== "none" || recording}
                  onStart={() => void startRecording()}
                />
              </Card>

              <Card padding="lg" class="flex flex-col justify-between gap-4">
                <div class="space-y-3">
                  <div class="flex items-center justify-between gap-2">
                    <h3 class="text-base font-bold text-ink">{t('Готовая запись')}</h3>
                    <FileAudio class="h-4 w-4 text-ink-faint" />
                  </div>
                  <button
                    type="button"
                    data-pick-files
                    disabled={recording}
                    on:click={() => fileInput?.click()}
                    class="flex w-full flex-col items-center justify-center gap-1.5 rounded-md border border-dashed border-line-strong bg-canvas/50 px-4 py-6 text-center transition-colors hover:border-ink-soft hover:bg-canvas disabled:opacity-50"
                  >
                    <span class="text-sm font-bold text-ink">{t('Выбрать аудиофайлы')}</span>
                    <span class="text-xs text-ink-soft">
                      {t('или перетащите {formats} сюда — можно несколько сразу', { formats: audioFormats.join(", ") })}
                    </span>
                  </button>

                  {#if fileQueue.length > 0}
                    <div class="rounded-md border border-line bg-canvas px-3 py-2">
                      <p class="text-xs font-semibold uppercase tracking-wider text-ink-faint">
                        {t('В очереди: {count}', { count: fileQueue.length })}
                      </p>
                      <ul class="mt-1 space-y-1">
                        {#each fileQueue as item, index (item.file.name + index)}
                          <li class="flex items-center justify-between gap-2 text-xs text-ink-soft">
                            <span class="min-w-0 flex-1 truncate">{item.file.name}</span>
                            <button
                              type="button"
                              aria-label={t('Убрать из очереди: {name}', { name: item.file.name })}
                              class="inline-flex min-h-7 items-center rounded-ui px-1.5 text-ink-faint transition-colors hover:text-ink"
                              on:click={() => cancelQueued(index)}
                            >
                              {t('Убрать')}
                            </button>
                          </li>
                        {/each}
                      </ul>
                      <p class="mt-1 text-[11px] text-ink-faint">
                        {t('Разбор идёт по одному файлу; следующие начнутся сами.')}
                      </p>
                    </div>
                  {/if}
                  <div class="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs text-ink-soft">
                    <Checkbox id="diarize-cb" bind:checked={separate} disabled={!speakersReady}>
                      <span class="text-xs text-ink-soft">{t('Разделять говорящих')}</span>
                    </Checkbox>
                    <div class="flex items-center gap-2">
                      <span>{t('Участников:')}</span>
                      <div class="w-28">
                        <NumberField
                          bind:value={participants}
                          min={1}
                          max={50}
                          size="sm"
                          name="participants"
                          placeholder={t('авто')}
                          disabled={!separating}
                          decrementLabel={t('Убрать участника')}
                          incrementLabel={t('Добавить участника')}
                        />
                      </div>
                    </div>
                  </div>
                </div>
              </Card>
            </div>

            {#if upcomingEvents.length > 0}
              <Card padding="lg" class="space-y-3">
                <div class="flex items-center justify-between gap-2">
                  <div class="flex items-center gap-2">
                    <Calendar class="h-4 w-4 text-ink-faint" />
                    <h3 class="text-sm font-bold text-ink">{t('Ближайшие встречи')}</h3>
                  </div>
                  <span class="text-xs text-ink-faint">{t('из календаря')}</span>
                </div>
                <ul class="divide-y divide-line">
                  {#each upcomingEvents.slice(0, 3) as ev (ev.uid || ev.start + ev.title)}
                    <li class="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
                      <div class="min-w-0 flex-1">
                        <div class="truncate text-sm font-semibold text-ink">{ev.title}</div>
                        <div class="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-ink-soft">
                          <span class="tabular-nums">
                            {new Date(ev.start).toLocaleString(localeCode(), { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}
                          </span>
                          {#if ev.attendees?.length}
                            <span class="truncate">
                              · {ev.attendees.slice(0, 3).map((a) => a.name).join(", ")}{ev.attendees.length > 3 ? ` +${ev.attendees.length - 3}` : ""}
                            </span>
                          {/if}
                        </div>
                      </div>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={busy !== "none" || recording}
                        on:click={() => void startRecording(ev)}
                      >
                        <Mic class="mr-1 inline h-3.5 w-3.5" />
                        {t('Записать')}
                      </Button>
                    </li>
                  {/each}
                </ul>
              </Card>
            {/if}
          </div>
        {:else if view === "dictation"}
          <section aria-label={t('Диктовка')} class="space-y-5">
            <header class="border-b border-line pb-4">
              <h2 class="text-xl font-bold tracking-tight text-ink">{t('Диктовка')}</h2>
              <p class="mt-1 text-sm text-ink-soft">
                {t('Голосовой ввод по горячей клавише поверх любых приложений.')}
              </p>
            </header>
            <DictationScreen
              initialState={settings}
              onSaved={(next) => {
                settings = next;
              }}
              onOpenHistory={() => {
                settingsOpen = false;
                view = "history";
                historyTab = "dictations";
                void refreshDictations();
              }}
              onOpenSettings={openSettings}
            />
          </section>
        {:else if view === "vocabulary"}
          <section aria-label={t('Словарь')} class="space-y-5">
            <header class="border-b border-line pb-4">
              <h2 class="text-xl font-bold tracking-tight text-ink">{t('Словарь')}</h2>
              <p class="mt-1 text-sm text-ink-soft">
                {t('Термины, названия продуктов и имена, которые модель должна писать точно.')}
              </p>
            </header>
            <VocabularyPanel
              initialState={settings}
              onSaved={(next) => {
                settings = next;
              }}
            />
          </section>
        {:else if view === "help"}
          <section aria-label={t('Справка')} class="space-y-5">
            <header class="border-b border-line pb-4">
              <h2 class="text-xl font-bold tracking-tight text-ink">{t('Справка')}</h2>
              <p class="mt-1 text-sm text-ink-soft">
                {t('Как работают приватность, запись звонков, календарь, локальные LLM и MCP-сервер.')}
              </p>
            </header>
            <HelpPanel
              bind:topic={helpTopic}
              {settings}
              onOpenSettings={openSettings}
              onStartOnboarding={() => {
                showOnboarding = true;
                settingsOpen = false;
                view = "empty";
              }}
            />
          </section>
        {:else if view === "ask"}
          <section aria-label={t('Спросить по встречам')} class="space-y-5">
            <header class="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-4">
              <div>
                <h2 class="text-xl font-bold tracking-tight text-ink">{t('Спросить по встречам')}</h2>
                <p class="mt-1 text-sm text-ink-soft">
                  {t('Ответы по вашим расшифровкам, заметкам и выжимкам со ссылками на источники.')}
                </p>
              </div>
              {#if folders.length > 0}
                <div class="w-48">
                  <Select
                    size="sm"
                    bind:value={askFolder}
                    options={[
                      { value: "__all__", label: t('Все встречи ({count})', { count: activeSessions.length }) },
                      ...folders.map((f) => ({
                        value: f,
                        label: t('{folder} ({count})', { folder: f, count: activeSessions.filter((s) => s.folder === f).length }),
                      })),
                    ]}
                  />
                </div>
              {/if}
            </header>

            {#if activeSessions.length === 0}
              <EmptyState
                title={t('Пока нет записей')}
                description={t('Запишите звонок или загрузите аудиофайл, чтобы задавать вопросы по встречам.')}
              >
                <Button variant="primary" size="md" on:click={goHome}>{t('Перейти к записи')}</Button>
              </EmptyState>
            {:else}
              {#if !llmConfigured}
                <Notice tone="warning" title={t('Нужна рабочая модель')}>
                  <p>
                    {#if settings?.key_state === "invalid"}
                      {t('Ключ API отклонён. Обновите его в настройках.')}
                    {:else if settings?.key_state === "unverified"}
                      {t('Ключ API сохранён, но не подтверждён. Проверьте подключение в настройках.')}
                    {:else}
                      {t('Ключ API не задан и локальная LLM не настроена.')}
                    {/if}
                  </p>
                  <Button variant="secondary" size="sm" on:click={openSettings}>{t('Открыть настройки')}</Button>
                </Notice>
              {:else}
              <Card padding="lg" class="space-y-3">
                <form class="flex flex-wrap items-center gap-2" on:submit|preventDefault={() => void runAsk()}>
                  <div class="min-w-[16rem] flex-1">
                    <TextField
                      bind:value={askQuestion}
                      variant="boxed"
                      size="md"
                      placeholder={t('Например: что решили по срокам и кто отвечает?')}
                      disabled={askBusy}
                    />
                  </div>
                  <Button type="submit" variant="primary" size="md" loading={askBusy} disabled={askBusy || !askQuestion.trim()}>
                    {askBusy ? t('Ищу…') : t('Спросить')}
                  </Button>
                  {#if askBusy}
                    <Button variant="secondary" size="md" on:click={cancelAsk}>{t('Отменить')}</Button>
                  {/if}
                </form>
                {#if askError}
                  <Notice tone="danger" title={t('Не удалось ответить')} dismissible dismissLabel={t('Скрыть')} on:dismiss={() => (askError = "")}>
                    {askError}
                  </Notice>
                {/if}
              </Card>
              {/if}

              {#each askHistory as entry, idx (idx)}
                <Card padding="lg" class="space-y-3">
                  <div class="text-sm font-semibold">
                    <span class="text-ink">{t('Вопрос: {question}', { question: entry.question })}</span>
                  </div>
                  <div class="text-sm leading-relaxed text-ink">
                    <Markdown text={entry.result.answer} />
                  </div>
                  {#if entry.result.sources.length > 0}
                    <div class="space-y-1.5 border-t border-line pt-3">
                      <div class="text-xs font-semibold text-ink-soft">{t('Источники')}</div>
                      <ul class="space-y-1.5">
                        {#each entry.result.sources as src (src.session_id)}
                          <li class="rounded-md border border-line bg-canvas px-3 py-2 text-xs">
                            <button
                              type="button"
                              class="break-words text-left font-semibold text-ink underline decoration-ink-faint hover:text-accent"
                              on:click={() => {
                                const found = sessions.find((s) => s.id === src.session_id);
                                if (found) {
                                  current = found;
                                  shownMode = null;
                                  docQuery = "";
                                  docCursor = 0;
                                  view = "document";
                                  error = "";
                                }
                              }}
                            >
                              [{src.index}] {src.name}
                            </button>
                            {#if src.excerpt}
                              <p class="mt-1 line-clamp-2 text-ink-soft">{src.excerpt}</p>
                            {/if}
                          </li>
                        {/each}
                      </ul>
                    </div>
                  {/if}
                </Card>
              {/each}
            {/if}
          </section>
        {:else if view === "history"}
          <section aria-label={t('История')} class="space-y-5">
            <header class="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h2 class="text-xl font-bold tracking-tight text-ink">
                  {selectedFolder === "__trash__" ? t('Корзина') : t('История')}
                </h2>
                <p class="mt-1 text-sm text-ink-soft">
                  {selectedFolder === "__trash__"
                    ? t('Удалённые записи можно восстановить или стереть с диска навсегда.')
                    : t('Все обработанные встречи и записи с локальным аудио и расшифровкой.')}
                </p>
              </div>
              <div class="flex max-w-full flex-wrap items-center gap-2">
                {#if selectedFolder === "__trash__" && trashedSessions.length > 0}
                  <Button variant="danger" size="sm" on:click={askEmptyTrash}>
                    {confirmEmptyTrash ? t('Стереть навсегда?') : t('Очистить корзину')}
                  </Button>
                {:else if historyTab === "dictations" && dictations.length > 0}
                  <Button variant="secondary" size="sm" on:click={() => exportDictations("txt")}>
                    {t('Экспорт .txt')}
                  </Button>
                  <Button variant="secondary" size="sm" on:click={() => exportDictations("json")}>
                    JSON
                  </Button>
                  <Button variant="danger" size="sm" on:click={askClearDictations}>
                    {confirmClearDictations ? t('Стереть навсегда?') : t('Очистить диктовки')}
                  </Button>
                {:else if visibleSessions.length > 0}
                  <span class="whitespace-nowrap text-xs tabular-nums text-ink-faint">
                    {visibleSessions.length}
                    {tn(visibleSessions.length, ["запись", "записи", "записей"], ["record", "records"])}
                  </span>
                  <Button
                    variant="secondary"
                    size="sm"
                    title={t('Файл содержит имена и номера в открытом виде')}
                    on:click={() => exportSessions("md")}
                  >
                    {t('Экспорт всех .md (с именами)')}
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    title={t('Файл содержит имена и номера в открытом виде')}
                    on:click={() => exportSessions("json")}
                  >
                    {t('JSON (с именами)')}
                  </Button>
                {/if}
              </div>
            </header>

            {#if selectedFolder !== "__trash__"}
              <div class="flex flex-wrap items-center gap-1.5">
                <FilterChip
                  class="!text-xs py-1"
                  active={historyTab === "meetings"}
                  on:click={() => (historyTab = "meetings")}
                >
                  {t('Встречи ({count})', { count: activeSessions.length })}
                </FilterChip>
                <FilterChip
                  class="!text-xs py-1"
                  active={historyTab === "dictations"}
                  on:click={() => {
                    historyTab = "dictations";
                    void refreshDictations();
                  }}
                >
                  {t('Диктовки ({count})', { count: dictations.length })}
                </FilterChip>
              </div>
            {/if}

            {#if historyTab === "meetings" && selectedFolder !== "__trash__" && (busy === "analysing" || fileQueue.length > 0)}
              <section aria-label={t('Текущие задачи')} class="space-y-2">
                <h3 class="text-sm font-semibold text-ink">{t('Текущие задачи')}</h3>
                {#if busy === "analysing" && progress}
                  <div class="space-y-2 rounded-md border border-line bg-surface px-4 py-3">
                    <div class="flex flex-wrap items-baseline justify-between gap-2">
                      <span class="min-w-0 truncate text-sm font-medium text-ink">{workingOn}</span>
                      <span class="text-xs tabular-nums text-ink-faint">{elapsedLabel(busySeconds)}</span>
                    </div>
                    <Progress value={progress.pct} max={100} label={progress.message} />
                    <div class="flex items-center justify-between gap-3">
                      <span class="text-xs text-ink-faint">{progress.message}</span>
                      <Button variant="secondary" size="sm" on:click={cancelAnalysis}>{t('Отменить')}</Button>
                    </div>
                  </div>
                {/if}
                {#each fileQueue as item, index (item.file.name + index)}
                  <div class="flex items-center justify-between gap-3 rounded-md border border-line bg-surface px-4 py-2.5">
                    <span class="min-w-0 truncate text-sm text-ink-soft">{item.file.name}</span>
                    <span class="flex shrink-0 items-center gap-2">
                      <span class="text-xs text-ink-faint">{t('В очереди')}</span>
                      <button
                        type="button"
                        aria-label={t('Убрать из очереди: {name}', { name: item.file.name })}
                        class="inline-flex min-h-7 items-center rounded-ui px-1.5 text-xs text-ink-faint transition-colors hover:text-ink"
                        on:click={() => cancelQueued(index)}
                      >
                        {t('Убрать')}
                      </button>
                    </span>
                  </div>
                {/each}
              </section>
            {/if}

            {#if historyTab === "dictations" && selectedFolder !== "__trash__"}
              {#if undoDictation}
                <div class="flex items-center justify-between gap-3 rounded-md border border-accent/40 bg-accent/10 px-4 py-2.5 text-sm">
                  <span class="text-ink">{t('Диктовка удалена')}</span>
                  <Button variant="secondary" size="sm" on:click={handleUndoDictation}>{t('Отменить')}</Button>
                </div>
              {/if}

              {#if dictations.length === 0}
                <EmptyState
                  title={t('Диктовок пока нет')}
                  description={t('Нажмите {hotkey} в любом приложении, чтобы продиктовать текст.', { hotkey: formatDictationHotkey(settings?.dictation_hotkey) })}
                />
              {:else}
                <div class="flex flex-wrap items-center justify-between gap-2">
                  <input
                    type="search"
                    bind:value={dictationQuery}
                    placeholder={t('Поиск по диктовкам…')}
                    class="w-full max-w-sm rounded-md border border-line bg-surface px-3 py-1.5 text-sm text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none"
                  />
                  <span class="text-xs tabular-nums text-ink-faint">
                    {t('Показано {shown} из {total}', { shown: filteredDictations.length, total: dictations.length })}
                  </span>
                </div>

                {#if filteredDictations.length === 0}
                  <EmptyState
                    title={t('Ничего не найдено')}
                    description={t('Попробуйте другой запрос для поиска по диктовкам.')}
                  />
                {:else}
                  <ul class="divide-y divide-line rounded-md border border-line bg-surface">
                    {#each filteredDictations as item (item.id)}
                      {@const hasRawDiff = Boolean(item.raw_text && item.raw_text !== item.text)}
                      {@const showingRaw = Boolean(showRawIds[item.id])}
                      <li class="flex items-start justify-between gap-4 p-4">
                        <div class="min-w-0 flex-1 space-y-1.5">
                          <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-faint">
                            <span>{new Date(item.created_at).toLocaleString(localeCode(), { dateStyle: "short", timeStyle: "short" })}</span>
                            <span class="tabular-nums">{humanDuration(item.duration)}</span>
                            {#if item.preset && item.preset !== "none"}
                              <Badge tone="neutral">{dictationPresetLabel(item.preset)}</Badge>
                            {/if}
                            {#if hasRawDiff}
                              <button
                                type="button"
                                class="rounded border border-line px-1.5 py-0.5 text-[11px] text-ink-soft hover:border-accent/50 hover:text-ink"
                                on:click={() => {
                                  showRawIds = { ...showRawIds, [item.id]: !showingRaw };
                                }}
                              >
                                {showingRaw ? t('Показать итог') : t('Как сказано')}
                              </button>
                            {/if}
                          </div>
                          <p class="whitespace-pre-wrap text-sm leading-relaxed text-ink">
                            {showingRaw ? item.raw_text : item.text}
                          </p>
                        </div>
                        <div class="flex shrink-0 items-center gap-1.5">
                          <Button
                            variant="secondary"
                            size="sm"
                            on:click={async () => {
                              await navigator.clipboard.writeText(showingRaw ? item.raw_text || item.text : item.text);
                              toast({ title: t('Скопировано'), tone: "success" });
                            }}
                          >
                            {t('Копировать')}
                          </Button>
                          <IconButton
                            label={t('Удалить диктовку')}
                            size="sm"
                            on:click={() => removeDictationWithUndo(item)}
                          >
                            <Trash2 class="h-3.5 w-3.5" />
                          </IconButton>
                        </div>
                      </li>
                    {/each}
                  </ul>
                {/if}
              {/if}
            {:else}

            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="flex flex-wrap items-center gap-2">
                {#if folders.length > 0 && selectedFolder !== "__trash__"}
                  <div class="w-48">
                    <Select
                      placeholder={t('Все папки')}
                      size="sm"
                      bind:value={selectedFolder}
                      options={[
                        { value: "__all__", label: t('Все папки ({count})', { count: activeSessions.length }) },
                        ...folders.map((f) => ({
                          value: f,
                          label: t('{folder} ({count})', { folder: f, count: activeSessions.filter((s) => s.folder === f).length }),
                        })),
                        {
                          value: "__none__",
                          label: t('Без папки ({count})', { count: activeSessions.filter((s) => !s.folder).length }),
                        },
                      ]}
                    />
                  </div>
                  {#if selectedFolder !== "__all__" && selectedFolder !== "__none__"}
                    <IconButton
                      label={t('Удалить папку {name}', { name: selectedFolder })}
                      size="sm"
                      on:click={() => deleteFolder(selectedFolder)}
                    >
                      <X class="h-3.5 w-3.5" />
                    </IconButton>
                  {/if}
                {:else if selectedFolder === "__trash__"}
                  <Button variant="secondary" size="sm" on:click={() => (selectedFolder = "__all__")}>
                    {t('Ко всем записям')}
                  </Button>
                {/if}
                {#if selectedFolder !== "__trash__"}
                  {#if newFolderOpen}
                    <form
                      class="inline-flex items-center gap-1.5"
                      on:submit|preventDefault={createFolder}
                    >
                      <div class="w-36">
                        <TextField
                          bind:value={newFolderName}
                          size="sm"
                          maxlength={60}
                          placeholder={t('Имя папки')}
                        />
                      </div>
                      <IconButton label={t('Создать папку')} size="sm" type="submit">
                        <Check class="h-3.5 w-3.5" />
                      </IconButton>
                      <IconButton
                        label={t('Отмена')}
                        size="sm"
                        on:click={() => {
                          newFolderOpen = false;
                          newFolderName = "";
                        }}
                      >
                        <X class="h-3.5 w-3.5" />
                      </IconButton>
                    </form>
                  {:else}
                    <Button
                      variant="quiet"
                      size="sm"
                      on:click={() => (newFolderOpen = true)}
                    >
                      <FolderPlus class="mr-1 inline h-3.5 w-3.5" />
                      {t('Новая папка')}
                    </Button>
                  {/if}
                {/if}
              </div>

              <FilterChip
                class="!text-xs py-1"
                active={selectedFolder === "__trash__"}
                on:click={() =>
                  (selectedFolder = selectedFolder === "__trash__" ? "__all__" : "__trash__")}
              >
                <Trash2 class="h-3 w-3" />
                <span>{t('Корзина ({count})', { count: trashedSessions.length })}</span>
              </FilterChip>
            </div>

            {#if (selectedFolder === "__trash__" ? trashedSessions.length : activeSessions.length) > 0}
              <div class="flex flex-wrap items-center gap-2 border-b border-line pb-4">
                <div class="min-w-[14rem] flex-1">
                  <SearchField
                    bind:value={query}
                    placeholder={t('Поиск по названию и тексту')}
                    label={t('Поиск по истории')}
                    clearLabel={t('Очистить')}
                  />
                </div>
                <div class="w-36">
                  <Select
                    placeholder={t('Фильтр')}
                    size="sm"
                    bind:value={historyFilter}
                    options={[
                      { value: "all", label: t('Все') },
                      { value: "summary", label: t('С выжимкой') },
                      { value: "transcript", label: t('Оригинал') },
                    ]}
                  />
                </div>
                <div class="w-36">
                  <Select
                    placeholder={t('Сортировка')}
                    size="sm"
                    bind:value={historySort}
                    options={[
                      { value: "newest", label: t('Сначала новые') },
                      { value: "oldest", label: t('Сначала старые') },
                      { value: "duration", label: t('По длительности') },
                      { value: "name", label: t('По названию') },
                    ]}
                  />
                </div>
              </div>
            {/if}

            {#if selectedFolder === "__trash__" && trashedSessions.length === 0}
              <EmptyState title={t('Корзина пуста')} description={t('Удалённые записи появятся здесь.')} />
            {:else if activeSessions.length === 0 && selectedFolder !== "__trash__"}
              <EmptyState
                title={t('Записей пока нет')}
                description={t('Здесь появятся обработанные встречи и расшифровки.')}
              >
                <Button variant="primary" size="md" on:click={goHome}>{t('Перейти к записи')}</Button>
              </EmptyState>
            {:else if visibleSessions.length === 0}
              <EmptyState title={t('Ничего не найдено')} description={t('Попробуйте изменить запрос или фильтр.')} />
            {:else}
              <!-- svelte-ignore a11y-no-noninteractive-element-interactions -->
              <ul
                bind:this={listEl}
                aria-label={t('Обработанные записи')}
                class="divide-y divide-line border-y border-line"
                on:keydown={onHistoryKey}
              >
                {#each visibleSessions as session (session.id)}
                  {@const hasSummary = Object.keys(session.summaries).length > 0}
                  {@const dateLabel = new Date(session.createdAt).toLocaleString(localeCode(), {
                    dateStyle: "short",
                    timeStyle: "short",
                  })}
                  <!-- Строка целиком — цель клика, поэтому обработчик стоит на ней,
                       а не на названии. Клавиатура идёт через кнопку названия и
                       стрелки/F2 на списке, так что клавиши здесь не нужны. -->
                  <!-- svelte-ignore a11y-click-events-have-key-events a11y-no-noninteractive-element-interactions -->
                  <li
                    data-item
                    data-id={session.id}
                    data-name={session.name}
                    data-active={current?.id === session.id && !showReview}
                    class="group px-4 py-3 transition-colors hover:bg-surface/80 {selectedFolder ===
                    '__trash__'
                      ? ''
                      : 'cursor-pointer'}"
                    on:click={(event) => onRowClick(event, session)}
                  >
                    <!-- Строка собрана внутри ContextMenu: его обёртка и держит
                         раскладку, иначе правый клик в промежутке между названием
                         и иконками уходит мимо и меню не открывается. -->
                    <ContextMenu
                      class="history-row-menu flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between sm:gap-3"
                      items={rowMenuItems}
                      label={t('Действия с записью {name}', { name: session.name })}
                      on:select={(event) => onRowMenu(event, session)}
                    >
                    {#if editingId === session.id}
                      <div class="flex min-w-0 flex-1 items-center gap-2">
                        <div class="min-w-0 flex-1">
                          <TextField
                            bind:value={draftName}
                            size="sm"
                            on:keydown={(event) => {
                              if (event.key === "Escape") {
                                event.stopPropagation();
                                editingId = null;
                              } else if (event.key === "Enter") {
                                event.stopPropagation();
                                renameSession(session.id, draftName);
                              }
                            }}
                            placeholder={t('Название записи')}
                            on:keydown={(e) => onRenameKey(session.id, e)}
                          />
                        </div>
                        <IconButton
                          label={t('Сохранить название')}
                          size="sm"
                          on:click={() => renameSession(session.id, draftName)}
                        >
                          <Check class="h-4 w-4" />
                        </IconButton>
                        <IconButton
                          label={t('Отмена')}
                          size="sm"
                          on:click={() => (editingId = null)}
                        >
                          <X class="h-4 w-4" />
                        </IconButton>
                      </div>
                    {:else}
                      <button
                        type="button"
                        class="min-w-0 flex-1 text-left"
                        on:click={() => {
                          if (selectedFolder === "__trash__") return;
                          openSession(session);
                        }}
                      >
                        <div class="truncate text-sm font-semibold text-ink">{session.name}</div>
                        <div class="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs tabular-nums text-ink-soft">
                          <span>{dateLabel}</span>
                          <span>{humanDuration(session.analysis.duration_sec)}</span>
                          <span class={hasSummary ? "font-medium text-accent-text" : "text-ink-faint"}>
                            {hasSummary ? t('С выжимкой') : t('Оригинал')}
                          </span>
                          {#if session.folder}
                            <span class="inline-flex items-center gap-1 text-ink-faint">
                              <Folder class="h-3 w-3 shrink-0" />
                              {session.folder}
                            </span>
                          {/if}
                        </div>
                      </button>
                      <div class="history-row-actions flex shrink-0 items-center gap-2 self-end sm:self-auto">
                        {#if selectedFolder === "__trash__"}
                          <Button variant="secondary" size="sm" on:click={() => restoreSession(session.id)}>
                            <RotateCcw class="mr-1 inline h-3.5 w-3.5" />
                            {t('Восстановить')}
                          </Button>
                          {#if confirmDeleteId === session.id}
                            <Button variant="danger" size="sm" on:click={() => deleteForever(session.id)}>
                              {t('Стереть')}
                            </Button>
                            <Button variant="quiet" size="sm" on:click={() => (confirmDeleteId = null)}>
                              {t('Нет')}
                            </Button>
                          {:else}
                            <IconButton
                              label={t('Удалить навсегда {name}', { name: session.name })}
                              size="sm"
                              on:click={() => (confirmDeleteId = session.id)}
                            >
                              <Trash2 class="h-3.5 w-3.5" />
                            </IconButton>
                          {/if}
                        {:else}
                          {#if folders.length > 0}
                            <div class="w-32">
                              <Select
                                placeholder={t('Без папки')}
                                size="sm"
                                value={session.folder ?? ""}
                                options={[
                                  { value: "", label: t('Без папки') },
                                  ...folders.map((f) => ({ value: f, label: f })),
                                ]}
                                on:change={(e) => setSessionFolder(session.id, e.detail.value)}
                              />
                            </div>
                          {/if}
                          <IconButton
                            label={t('Переименовать {name}', { name: session.name })}
                            size="sm"
                            on:click={() => startRename(session.id, session.name)}
                          >
                            <Pencil class="h-3.5 w-3.5" />
                          </IconButton>
                          <IconButton
                            label={t('В корзину: {name}', { name: session.name })}
                            size="sm"
                            on:click={() => removeSession(session.id)}
                          >
                            <Trash2 class="h-3.5 w-3.5" />
                          </IconButton>
                        {/if}
                      </div>
                    {/if}
                    </ContextMenu>
                  </li>
                {/each}
              </ul>
            {/if}
            {/if}
          </section>
        {:else if showReview && current && settings}
          <Review
            name={current.name}
            analysis={current.analysis}
            {settings}
            preset={preset || settings.preset}
            busy={busy === "summarising"}
            onPreset={(p) => (preset = p)}
            onSend={() => current && void runSummary(current)}
            onSkip={() => (view = "document")}
            onOpenSettings={openSettings}
          />
        {:else if showDocument && current && currentAnalysis && settings}
          <article class="space-y-4">
            <header>
              {#if docRenaming}
                <form
                  class="flex items-center gap-2"
                  on:submit|preventDefault={() => current && renameSession(current.id, docRenameDraft)}
                >
                  <div class="min-w-0 flex-1">
                    <TextField bind:value={docRenameDraft} placeholder={t('Название встречи')} />
                  </div>
                  <IconButton label={t('Сохранить название')} size="sm" type="submit">
                    <Check class="h-4 w-4" />
                  </IconButton>
                  <IconButton label={t('Отмена')} size="sm" on:click={() => (docRenaming = false)}>
                    <X class="h-4 w-4" />
                  </IconButton>
                </form>
              {:else}
                <button
                  type="button"
                  class="no-print mb-2 inline-flex min-h-7 items-center gap-1 rounded-ui px-1.5 text-xs text-ink-soft transition-colors hover:bg-surface hover:text-ink"
                  on:click={() => backToHistory()}
                >
                  <ChevronLeft class="h-3.5 w-3.5" />
                  {t('История')}
                </button>
                <div class="flex items-start justify-between gap-3">
                  <h2 class="min-w-0 break-words text-xl font-bold tracking-tight text-ink">{current.name}</h2>
                  <span class="no-print shrink-0">
                    <IconButton
                      label={t('Переименовать встречу')}
                      size="sm"
                      on:click={() => {
                        if (!current) return;
                        docRenameDraft = current.name;
                        docRenaming = true;
                      }}
                    >
                      <Pencil class="h-4 w-4" />
                    </IconButton>
                  </span>
                </div>
              {/if}
              <div class="mt-2 flex flex-wrap items-center justify-between gap-2">
                <p class="flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs tabular-nums text-ink-soft">
                <span class={activeSummary ? "font-semibold text-accent-text" : ""}>
                  {madeModes.length
                    ? activeSummary
                      ? t('С выжимкой')
                      : t('Выжимка в другом режиме')
                    : t('Оригинал встречи')}
                </span>
                <time datetime={current.createdAt}>
                  {new Date(current.createdAt).toLocaleString(localeCode(), {
                    dateStyle: "short",
                    timeStyle: "short",
                  })}
                </time>
                <span>{humanDuration(currentAnalysis.duration_sec)}</span>
                <span>
                  {currentAnalysis.entities.length}{" "}
                  {tn(
                    currentAnalysis.entities.length,
                    ["скрытое значение", "скрытых значения", "скрытых значений"],
                    ["masked value", "masked values"],
                  )}
                </span>
                {#if currentAnalysis}
                  <span data-speaker-count>{docSpeakers} {tn(docSpeakers, ["спикер", "спикера", "спикеров"], ["speaker", "speakers"])}</span>
                  <button
                    type="button"
                    class="no-print rounded-ui px-1 text-accent-text underline-offset-2 hover:underline disabled:opacity-50"
                    aria-label={t('Изменить число спикеров')}
                    aria-haspopup="dialog"
                    disabled={!canRediarize || rediarizeBusy || busy === "summarising" || turnEditBusy}
                    data-rediarize-open
                    on:click={openRediarize}
                  >
                    {t('Изменить')}
                  </button>
                {/if}
                {#if currentAnalysis.stt_engine === "remote"}
                  <!-- The recording left the machine to become this text. Stated on
                       the document itself, not only on the screen that once asked. -->
                  <span class="text-danger" title={t('Аудио распознано в удалённом сервисе, до обезличивания')}>
                    {t('распознано вне компьютера')}{currentAnalysis.stt_model ? `: ${currentAnalysis.stt_model}` : ""}
                  </span>
                {/if}
              </p>
              {#if folders.length > 0}
                <div class="no-print w-36">
                  <Select
                    placeholder={t('Без папки')}
                    size="sm"
                    value={current.folder ?? ""}
                    options={[
                      { value: "", label: t('Без папки') },
                      ...folders.map((f) => ({ value: f, label: f })),
                    ]}
                    on:change={(e) => current && setSessionFolder(current.id, e.detail.value)}
                  />
                </div>
              {/if}
              </div>
            </header>

            {#if currentAnalysis.cache_key && hasAudio}
              <div class="no-print">
                <AudioPlayer
                  bind:this={audioPlayer}
                  src={`/api/audio/${encodeURIComponent(currentAnalysis.cache_key)}`}
                  durationHint={currentAnalysis.duration_sec}
                  onTimeUpdate={(t, p) => {
                    audioTime = t;
                    audioPlaying = p;
                  }}
                  onError={() => (hasAudio = false)}
                />
              </div>
            {/if}

            <div class="doc-toolbar no-print sticky top-[var(--ui-bar-height,52px)] z-[5] flex flex-wrap items-center gap-2 border-b border-line bg-canvas py-3">
              <div class="min-w-[13rem] flex-1 basis-full min-[1200px]:basis-auto">
                <Transcript
                  analysis={currentAnalysis}
                  bind:query={docQuery}
                  hits={docHits}
                  cursor={docCursor}
                  showSearch={true}
                  onStep={stepDocSearch}
                />
              </div>
              {#if settings.policy?.allow_export !== false}
                <!-- Exports say what they hold. «С именами» is the document as on screen,
                     real names and the substitution table included; «Обезличенный» is the
                     text the model saw. Copy follows the same choice. Print is the
                     screen, so it always has names. The button labels stay constant:
                     rewording them with the kind changed their widths and the whole
                     sticky bar re-wrapped on every toggle. -->
                <div class="export-kind flex items-center gap-1" role="group" aria-label={t('Что выгружать')}>
                  <FilterChip
                    class="!text-xs py-1"
                    active={exportKind === "names"}
                    on:click={() => (exportKind = "names")}
                  >
                    {t('С именами')}
                  </FilterChip>
                  <FilterChip
                    class="!text-xs py-1"
                    active={exportKind === "masked"}
                    on:click={() => (exportKind = "masked")}
                  >
                    {t('Обезличенный')}
                  </FilterChip>
                </div>
                <Button
                  variant="secondary"
                  size="sm"
                  title={exportKind === "names" ? t('Файл содержит имена и номера в открытом виде') : t('Файл содержит только метки')}
                  on:click={() =>
                    current &&
                    downloadText(
                      `${exportBase(exportKind)} (${t('расшифровка')}).txt`,
                      buildReport(current, presetLabels(), exportKind),
                    )}
                >
                  {t('Скачать .txt')}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  title={exportKind === "names" ? t('Файл содержит имена и номера в открытом виде') : t('Файл содержит только метки')}
                  on:click={() =>
                    current &&
                    downloadText(
                      `${exportBase(exportKind)} (${t('протокол')}).md`,
                      buildMarkdownReport(current, presetLabels(), exportKind),
                    )}
                >
                  {t('Скачать .md')}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  title={t('Печатается то, что на экране, — с именами')}
                  on:click={() => window.print()}
                >
                  {t('Печать / PDF (с именами)')}
                </Button>
                {#if s3State?.configured}
                  <Button variant="secondary" size="sm" disabled={s3Uploading} loading={s3Uploading} on:click={() => void pushToS3()}>
                    {t('В S3')}
                  </Button>
                {/if}
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={emailSending}
                  loading={emailSending}
                  title={exportKind === "names" ? t('Файл содержит имена и номера в открытом виде') : t('Файл содержит только метки')}
                  on:click={openEmailDialog}
                >
                  {t('По почте')}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={emailSending}
                  title={exportKind === "names" ? t('Файл содержит имена и номера в открытом виде') : t('Файл содержит только метки')}
                  on:click={() => void shareProtocol()}
                >
                  {t('Поделиться')}
                </Button>
              {/if}
              <Button
                variant="quiet"
                size="sm"
                on:click={() =>
                  (folded = anyFolded
                    ? { reverse: true }
                    : { summary: true, transcript: true, masked: true, reverse: true })}
              >
                {anyFolded ? t('Развернуть всё') : t('Свернуть всё')}
              </Button>
            </div>

            {#if madeModes.length > 0}
              <Section spacing="sm">
                <div class="mb-3 flex items-baseline justify-between gap-4">
                  <button
                    type="button"
                    class="fold-toggle inline-flex min-h-7 items-center gap-1.5 rounded-ui px-1 text-sm font-semibold text-ink-soft hover:text-ink"
                    aria-expanded={!folded.summary}
                    on:click={() => (folded = { ...folded, summary: !folded.summary })}
                  >
                    <ChevronDown class={`h-3.5 w-3.5 transition-transform ${folded.summary ? "-rotate-90" : ""}`} />
                    {t('Выжимка')}
                    {#if activeSummaryStale}
                      <Badge tone="warning">{t('устарела')}</Badge>
                    {/if}
                  </button>
                  {#if activeSummary && settings.policy?.allow_export !== false}
                    <Button
                      variant="quiet"
                      size="sm"
                      on:click={() => activeSummary && copyText("summary", exportKind === "masked" ? activeSummary.reply : activeSummary.reply_unmasked)}
                    >
                      {copiedKey === "summary" ? t('Скопировано') : t('Скопировать')}
                    </Button>
                  {/if}
                </div>

                {#if activeSummaryStale}
                  <div class="mb-4" data-summary-stale>
                    <Notice tone="warning" title={t('Распределение спикеров изменилось')}>
                      <p class="text-xs">
                        {t('Эта выжимка сделана по прежнему разделению на спикеров. Сделайте её заново, чтобы она совпадала с расшифровкой.')}
                      </p>
                      <div class="no-print mt-2">
                        <Button
                          variant="secondary"
                          size="sm"
                          on:click={() => {
                            folded = { ...folded, summary: false };
                            preset = shown;
                            redoOpen = true;
                          }}
                        >
                          <RefreshCw class="mr-1.5 inline h-3.5 w-3.5" />
                          {t('Сделать выжимку заново')}
                        </Button>
                      </div>
                    </Notice>
                  </div>
                {/if}

                {#if !folded.summary}
                  {#if settings.presets.length > 0}
                    <div class="no-print mb-4 flex flex-wrap items-center gap-2">
                      <span class="text-xs text-ink-soft">{t('Режимы:')}</span>
                      {#each settings.presets as item (item.key)}
                        <FilterChip
                          active={item.key === shown}
                          on:click={() => {
                            if (madeModes.includes(item.key)) {
                              shownMode = item.key;
                            } else {
                              preset = item.key;
                              redoOpen = true;
                            }
                          }}
                        >
                          {#if madeModes.includes(item.key)}
                            <Check class="mr-1 inline h-3 w-3" />
                          {/if}
                          {item.label}
                          {#if staleSummaryModes.includes(item.key)}
                            <span class="ms-1 text-[10px] font-normal text-warning-text" data-summary-stale-mode={item.key}>
                              {t('устарела')}
                            </span>
                          {/if}
                        </FilterChip>
                      {/each}
                    </div>
                    <p class="no-print mb-4 text-xs text-ink-faint">
                      {t('С галочкой — эта выжимка уже есть, переключение ничего не стоит. Режим без галочки отправит текст модели ещё раз: это новая выжимка и новые деньги.')}
                    </p>
                  {/if}

                  {#if activeSummary}
                    {#if activeSummary.warnings?.length}
                      <div class="mb-4">
                        <Notice tone="warning" title={t('Проверьте метки')}>
                          {#each activeSummary.warnings as w (w)}
                            <p class="text-xs">{w}</p>
                          {/each}
                        </Notice>
                      </div>
                    {/if}
                    <Markdown text={activeSummary.reply_unmasked} />
                    <div class="no-print mt-4 flex flex-wrap items-center gap-4 border-t border-line pt-3">
                      <Button variant="text" size="sm" on:click={() => (redoOpen = !redoOpen)}>
                        <RefreshCw class="mr-1.5 inline h-3.5 w-3.5" />
                        {t('Изменить выжимку')}
                      </Button>
                      <span class="text-xs text-ink-faint">
                        {formatActualCost(activeSummary.cost, activeSummary.tokens_in, activeSummary.tokens_out)}
                      </span>
                    </div>
                  {/if}
                  {#if redoOpen}
                    <ComposeGate
                      {settings}
                      {preset}
                      {estimate}
                      {madeModes}
                      busy={busy === "summarising"}
                      canRun={canResummarise}
                      onPreset={(p) => (preset = p)}
                      onRun={async () => {
                        if (current && (await runSummary(current))) redoOpen = false;
                      }}
                      onCancel={cancelSummary}
                      onOpenSettings={openSettings}
                      onClose={() => (redoOpen = false)}
                    />
                  {/if}
                {/if}
              </Section>
            {/if}

            {#if madeModes.length > 0}
              <Separator />
            {/if}

            <Section spacing="sm">
              <div class="mb-3 flex items-baseline justify-between gap-4">
                <button
                  type="button"
                  class="fold-toggle inline-flex min-h-7 items-center gap-1.5 rounded-ui px-1 text-sm font-semibold text-ink-soft hover:text-ink"
                  aria-expanded={!folded.transcript}
                    on:click={() => (folded = { ...folded, transcript: !folded.transcript })}
                >
                  <ChevronDown
                    class={`h-3.5 w-3.5 transition-transform ${folded.transcript && !docQuery.trim() ? "-rotate-90" : ""}`}
                  />
                  {t('Оригинал встречи')}
                </button>
                {#if settings.policy?.allow_export !== false}
                  <Button
                    variant="quiet"
                    size="sm"
                    on:click={() => currentAnalysis && copyText("transcript", exportKind === "masked" ? currentAnalysis.masked_text : transcriptText(currentAnalysis))}
                  >
                    {copiedKey === "transcript" ? t('Скопировано') : t('Скопировать')}
                  </Button>
                {/if}
              </div>

              {#if !folded.transcript || docQuery.trim() !== ""}
                <Transcript
                  analysis={currentAnalysis}
                  query={docQuery}
                  hits={docHits}
                  cursor={docCursor}
                  showSearch={false}
                  onSeek={hasAudio ? seekTo : null}
                  onRenameSpeaker={renameSpeaker}
                  suggestedSpeakers={(current.attendees ?? []).map((a) => a.name).filter(Boolean)}
                  onEditTurn={editTurn}
                  turnEditBusy={turnEditBusy || rediarizeBusy}
                  currentTime={audioPlaying ? audioTime : -1}
                />
              {/if}
            </Section>

            {#if current.notes?.length}
              <Separator />
              <Section spacing="sm">
                <h3 class="mb-3 text-sm font-semibold text-ink-soft">
                  {t('Пометки со звонка')}
                </h3>
                <ul class="space-y-2">
                  {#each current.notes as note, idx (idx)}
                    <li class="flex items-baseline gap-3 text-sm">
                      {#if hasAudio}
                        <button
                          type="button"
                          data-print-keep
                          title={t('Перемотать к пометке')}
                          class="min-h-7 w-12 shrink-0 text-left tabular-nums text-xs text-ink-faint hover:text-accent-text hover:underline"
                          on:click={() => seekTo(note.timeSec)}
                        >
                          {clock(note.timeSec)}
                        </button>
                      {:else}
                        <span class="w-12 shrink-0 tabular-nums text-xs text-ink-faint">{clock(note.timeSec)}</span>
                      {/if}
                      <span class="text-ink">{note.text}</span>
                    </li>
                  {/each}
                </ul>
              </Section>
            {/if}

            {#if madeModes.length === 0}
              <Separator class="no-print" />
              <Section spacing="sm" class="no-print">
                <div class="mb-3 flex items-baseline justify-between gap-4">
                  <button
                    type="button"
                    class="fold-toggle inline-flex min-h-7 items-center gap-1.5 rounded-ui px-1 text-sm font-semibold text-ink-soft hover:text-ink"
                    aria-expanded={!folded.summary}
                    on:click={() => (folded = { ...folded, summary: !folded.summary })}
                  >
                    <ChevronDown class={`h-3.5 w-3.5 transition-transform ${folded.summary ? "-rotate-90" : ""}`} />
                    {t('Выжимка (необязательно)')}
                  </button>
                </div>

                {#if !folded.summary}
                  {#if settings.has_key}
                    {#if settings.presets.length > 0}
                      <div class="mb-4 flex flex-wrap items-center gap-2">
                        <span class="text-xs text-ink-soft">{t('Режимы:')}</span>
                        {#each settings.presets as item (item.key)}
                          <FilterChip
                            active={item.key === preset}
                            on:click={() => {
                              preset = item.key;
                              redoOpen = true;
                            }}
                          >
                            {item.label}
                          </FilterChip>
                        {/each}
                      </div>
                    {/if}
                    {#if redoOpen}
                      <ComposeGate
                        {settings}
                        {preset}
                        {estimate}
                        {madeModes}
                        busy={busy === "summarising"}
                        canRun={canResummarise}
                        closeLabel={t('Оставить только оригинал')}
                        onPreset={(p) => (preset = p)}
                        onRun={async () => {
                          if (current && (await runSummary(current))) redoOpen = false;
                        }}
                        onCancel={cancelSummary}
                        onOpenSettings={openSettings}
                        onClose={() => (redoOpen = false)}
                      />
                    {:else}
                      <div class="flex flex-wrap items-center justify-between gap-3">
                        <p class="text-sm text-ink-soft">
                          {t('При желании можно сделать краткую выжимку по расшифровке.')}
                        </p>
                        <Button variant="primary" size="md" on:click={() => (redoOpen = true)}>
                          {t('Составить выжимку')}
                        </Button>
                      </div>
                    {/if}
                  {:else}
                    <div class="flex flex-wrap items-center justify-between gap-3">
                      <p class="text-sm text-ink-soft">
                        {t('Модель не подключена — выжимку можно добавить позже, указав ключ в настройках.')}
                      </p>
                      <Button variant="secondary" size="sm" on:click={openSettings}>
                        {t('Настроить модель')}
                      </Button>
                    </div>
                  {/if}
                {/if}
              </Section>
            {/if}

            <Separator />

            <Section spacing="sm">
              <div class="mb-3 flex items-baseline justify-between gap-4">
                <button
                  type="button"
                  class="fold-toggle inline-flex min-h-7 items-center gap-1.5 rounded-ui px-1 text-sm font-semibold text-ink-soft hover:text-ink"
                  aria-expanded={!folded.masked}
                    on:click={() => (folded = { ...folded, masked: !folded.masked })}
                >
                  <ChevronDown class={`h-3.5 w-3.5 transition-transform ${folded.masked ? "-rotate-90" : ""}`} />
                  {t('{title} ({count} {placeholders})', {
                    title: settings.has_key ? t('Что уходит в модель') : t('Обезличенный текст'),
                    count: docTokens,
                    placeholders: tn(docTokens, ["подстановка", "подстановки", "подстановок"], ["substitution", "substitutions"]),
                  })}
                </button>
              </div>
              {#if !folded.masked}
                <!-- Only the placeholders: this block is what the model is sent, so the
                     real values have no place in it. They live in the section below. -->
                <Card padding="md" class="max-h-[28rem] overflow-y-auto text-sm leading-relaxed">
                  <Highlight text={currentAnalysis.masked_text} mode="masked" entityMap={currentAnalysis.entity_map} />
                </Card>
              {/if}
            </Section>

            {#if docTokens > 0}
              <Separator />
              <Section spacing="sm">
                <div class="mb-3 flex items-baseline justify-between gap-4">
                  <button
                    type="button"
                    class="fold-toggle inline-flex min-h-7 items-center gap-1.5 rounded-ui px-1 text-sm font-semibold text-ink-soft hover:text-ink"
                    aria-expanded={!folded.reverse}
                    aria-controls="reverse-map"
                    on:click={() => (folded = { ...folded, reverse: !folded.reverse })}
                  >
                    <ChevronDown class={`no-print h-3.5 w-3.5 transition-transform ${folded.reverse ? "-rotate-90" : ""}`} />
                    {t('Таблица замен — только на этом компьютере')}
                  </button>
                </div>
                <p class="mb-3 text-xs text-ink-soft">
                  {t('Какие настоящие значения стоят за метками. Хранится здесь и в модель никогда не отправляется: по ней ответ модели возвращается к именам.')}
                </p>
                {#if !folded.reverse}
                  <ul id="reverse-map" class="grid gap-1.5 sm:grid-cols-2" data-reverse-map>
                    {#each Object.entries(currentAnalysis.entity_map) as [token, value] (token)}
                      <li class="flex items-baseline gap-2 text-xs">
                        <span class={chipClass(token.replace(/_\d+$/, ""))}>{token}</span>
                        <span class="text-ink-soft">{value}</span>
                      </li>
                    {/each}
                  </ul>
                {/if}
              </Section>
            {/if}
          </article>
        {/if}
      {/if}
      </div>
    </main>
  </div>
  {/if}
</div>

<Modal
  open={rediarizeOpen}
  title={t('Число спикеров')}
  closeLabel={t('Закрыть')}
  closeOnBackdrop={!rediarizeBusy}
  closeOnEscape={!rediarizeBusy}
  showClose={!rediarizeBusy}
  on:close={cancelRediarize}
>
  <form
    class="space-y-3"
    data-rediarize
    aria-busy={rediarizeBusy}
    on:submit|preventDefault={() => void runRediarize()}
  >
    <p class="text-sm text-ink-soft">
      {t('Слова расшифровки заново распределяются между указанным числом голосов. Текст не распознаётся повторно — меняется только то, кто что сказал. У перераспределённых голосов имена сбросятся, их можно будет задать заново.')}
    </p>
    {#if current && Object.keys(current.summaries).length > 0}
      <p class="text-sm text-ink-soft">
        {t('Готовые выжимки останутся, но будут помечены как устаревшие: их нужно сделать заново.')}
      </p>
    {/if}
    {#if analysisDualChannel}
      <p class="text-sm text-ink-soft">
        {t('В двуканальной записи меняется только сторона собеседников. Речь у микрофона остаётся вашей.')}
      </p>
    {/if}
    <div class="w-28">
      <NumberField
        bind:value={rediarizeCount}
        label={analysisDualChannel ? t('Собеседников:') : t('Спикеров:')}
        min={1}
        max={10}
        size="sm"
        name="rediarize-speakers"
        disabled={rediarizeBusy}
        decrementLabel={t('Убрать спикера')}
        incrementLabel={t('Добавить спикера')}
      />
    </div>
    {#if rediarizeBusy}
      <p class="text-xs text-ink-soft" role="status">{t('Перераспределяем спикеров…')}</p>
    {/if}
    {#if rediarizeError}
      <Notice tone="danger" title={t('Не удалось перераспределить спикеров')}>
        <p class="text-xs" data-rediarize-error>{rediarizeError}</p>
        <p class="text-xs">{t('Расшифровка осталась прежней.')}</p>
      </Notice>
    {/if}
    <div class="flex justify-end gap-2 pt-1">
      <Button variant="secondary" size="sm" type="button" disabled={rediarizeBusy} on:click={cancelRediarize}>{t('Отмена')}</Button>
      <Button
        variant="primary"
        size="sm"
        type="submit"
        loading={rediarizeBusy}
        disabled={rediarizeBusy}
      >
        {t('Перераспределить')}
      </Button>
    </div>
  </form>
</Modal>

<Modal
  open={emailOpen}
  title={t('Протокол по эл. почте')}
  closeLabel={t('Закрыть')}
  closeOnBackdrop={!emailSending}
  closeOnEscape={!emailSending}
  showClose={!emailSending}
  on:close={() => (emailOpen = false)}
>
  <form class="space-y-3" data-email-send on:submit|preventDefault={() => void sendProtocolEmail()}>
    <p class="text-sm text-ink-soft">
      {emailKind === "masked"
        ? t('Файл содержит только метки')
        : t('Файл содержит имена и номера в открытом виде')}
    </p>
    <TextField
      label={t('Адрес получателя')}
      type="email"
      bind:value={emailTo}
      placeholder="colleague@example.com"
      disabled={emailSending}
    />
    <div class="flex justify-end gap-2 pt-1">
      <Button variant="secondary" size="sm" type="button" disabled={emailSending} on:click={() => (emailOpen = false)}>{t('Отмена')}</Button>
      <Button variant="primary" size="sm" type="submit" loading={emailSending} disabled={emailSending || !emailTo.trim()}>
        {t('Отправить')}
      </Button>
    </div>
  </form>
</Modal>

{#if engineDown && !isDictationOverlay}
  <div
    class="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
    role="alertdialog"
    aria-modal="true"
    aria-labelledby="engine-down-title"
    data-engine-down
  >
    <Card padding="lg" class="w-full max-w-lg space-y-4">
      <div class="space-y-1">
        <h2 id="engine-down-title" class="text-lg font-bold text-ink">{t('Движок обработки остановился')}</h2>
        <p class="text-sm text-ink-soft">
          {engineDown.message}
        </p>
        <p class="text-sm text-ink-soft">
          {t('Записи и расшифровки на диске целы. Перезапуск поднимает обработку снова — на том же месте, с теми же настройками.')}
        </p>
      </div>
      {#if engineDown.detail}
        <details class="rounded-md border border-line bg-canvas px-3 py-2">
          <summary class="min-h-7 cursor-pointer py-1 text-xs font-semibold text-ink-soft">
            {t('Что сказал движок')}
          </summary>
          <pre class="mt-2 max-h-40 overflow-auto whitespace-pre-wrap text-[11px] leading-relaxed text-ink-soft">{engineDown.detail}</pre>
        </details>
      {/if}
      <div class="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" size="md" on:click={() => (engineDown = null)}>
          {t('Позже')}
        </Button>
        <Button
          variant="primary"
          size="md"
          loading={engineRestarting}
          disabled={engineRestarting}
          on:click={restartEngine}
        >
          {engineRestarting ? t('Перезапускаем…') : t('Перезапустить')}
        </Button>
      </div>
    </Card>
  </div>
{/if}

<Toaster />
{/if}
