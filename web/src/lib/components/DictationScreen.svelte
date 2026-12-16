<script lang="ts">
  import { t } from "../i18n";
  import { Button, Card, Checkbox, Select } from "@monos/ui";
  import { ArrowBigUp, ArrowRight, Command, Mic, Option, Play, Volume2 } from "@lucide/svelte";
  import { onDestroy, onMount } from "svelte";
  import { getSettings, saveSettingsPatch, type SettingsState } from "../../api";
  import PermissionsStatus from "./PermissionsStatus.svelte";
  import { defaultDictationHotkey, defaultDictationMode, isMacPlatform, isWindowsPlatform, supportsHoldMode } from "../platform";
  import {
    chooseCue,
    chooseTheme,
    loadSounds,
    playUrl,
    prefetchSounds,
    removeSound,
    soundsState,
    uploadSound,
    type SoundSet,
    type SoundsState,
  } from "../sounds";

  export let initialState: SettingsState | null = null;
  export let onSaved: (next: SettingsState) => void = () => {};
  export let onOpenHistory: () => void = () => {};
  export let onOpenSettings: () => void = () => {};

  const isMac = isMacPlatform();
  const isWin = isWindowsPlatform();
  const canHold = supportsHoldMode();
  const HOTKEY_OPTIONS = [
    ...(isMac ? [
      { value: "RightCmd", keys: [t('Правый ⌘')], hint: t('по умолчанию') },
      { value: "RightOption", keys: [t('Правый ⌥')], hint: t('удержание') },
    ] : []),
    ...(isWin ? [
      { value: "RightAlt", keys: [t('Правый Alt')], hint: t('по умолчанию') },
    ] : []),
    { value: "CommandOrControl+Shift+Space", keys: [isMac ? "⌘" : "Ctrl", "⇧", "Space"], hint: t('переключатель') },
    { value: "Alt+Space", keys: ["⌥", "Space"], hint: t('быстро') },
  ];

  let state: SettingsState | null = initialState;
  let hotkey = initialState?.dictation_hotkey ?? defaultDictationHotkey();
  let mode = initialState?.dictation_mode ?? defaultDictationMode();
  let minHoldMs = initialState?.dictation_min_hold_ms ?? 200;
  let cancelKey = initialState?.dictation_cancel_key ?? "Escape";
  let micId = initialState?.dictation_mic_id ?? "";
  let vad = initialState?.dictation_vad ?? false;
  let muteOutput = initialState?.dictation_mute_output ?? false;
  let soundError = "";
  let quietHoursEnabled = initialState?.dictation_quiet_hours_enabled ?? false;
  let quietHoursStart = initialState?.dictation_quiet_hours_start ?? "22:00";
  let quietHoursEnd = initialState?.dictation_quiet_hours_end ?? "08:00";
  let preset = initialState?.dictation_preset ?? "none";
  let customPrompt = initialState?.dictation_custom_prompt ?? "";
  let autoPaste = initialState?.dictation_auto_paste ?? true;
  let pasteDelayMs = initialState?.dictation_paste_delay_ms ?? 50;
  // Zero is no limit. A dictation is seconds of speech; anything near the limit is
  // a key that stayed down, and an hour of the room on disk helps nobody.
  let maxSeconds = initialState?.dictation_max_seconds ?? 300;
  // Set by the shell when another application already owns the accelerator. The
  // chips used to show a key as chosen whether or not it could be registered.
  let hotkeyConflict = "";
  let modeFallbackNote = "";
  const unsubs: Array<() => void> = [];

  let capturingHotkey = false;
  let captureError = "";
  let saving = false;
  let savedNote = "";
  let error = "";

  let mics: Array<{ deviceId: string; label: string }> = [];
  let testingMic = false;
  let micLevel = 0;
  let micTestError = "";
  let micTestStream: MediaStream | null = null;
  let micTestCtx: AudioContext | null = null;
  let micTestTimer: ReturnType<typeof setInterval> | null = null;

  const MODE_OPTIONS = [
    ...(canHold ? [{ value: "hold", label: t('По удержанию (держите клавишу — отпустите, чтобы вставить)') }] : []),
    { value: "toggle", label: t('Переключатель (нажал — говорю — нажал)') },
    { value: "silence", label: t('Автостоп по паузе (1,6 с тишины)') },
  ];

  const CANCEL_OPTIONS = [
    { value: "Escape", label: t('Esc (отменить текущую диктовку)') },
    { value: "", label: t('Отключено') },
  ];

  const PRESET_OPTIONS = [
    { value: "none", label: t('Без обработки (как сказано)') },
    { value: "clean", label: t('Почистить текст (убрать слова-паразиты)') },
    { value: "message", label: t('Оформить как сообщение') },
    { value: "task", label: t('Оформить как задачу') },
    { value: "custom", label: t('Свой промпт…') },
  ];

  const CUES: Array<{ slot: "start" | "stop"; label: string }> = [
    { slot: "start", label: t('Звук старта') },
    { slot: "stop", label: t('Звук остановки') },
  ];

  $: locked = state?.policy?.lock_settings ?? false;
  $: micOptions = [
    { value: "", label: t('Системный микрофон по умолчанию') },
    ...mics.map((m, i) => ({ value: m.deviceId, label: m.label || t('Микрофон {n}', { n: i + 1 }) })),
  ];

  function hotkeyParts(accel: string): string[] {
    if (accel === "RightCmd") return [t('Правый ⌘')];
    if (accel === "RightAlt") return [t('Правый Alt')];
    if (accel === "RightOption") return [t('Правый ⌥')];
    return accel
      .split("+")
      .map((part) => {
        if (part === "CommandOrControl" || part === "Command") return isMac ? "⌘" : "Ctrl";
        if (part === "Shift") return "⇧";
        if (part === "Alt" || part === "Option") return "⌥";
        if (part === "Control" || part === "Ctrl") return "⌃";
        return part;
      });
  }

  function eventToAccelerator(e: KeyboardEvent): string | null {
    const modKeys = new Set(["Meta", "Shift", "Alt", "Control", "OS"]);
    if (modKeys.has(e.key)) return null;
    const mods: string[] = [];
    if (e.metaKey || e.ctrlKey) mods.push("CommandOrControl");
    if (e.altKey) mods.push("Alt");
    if (e.shiftKey) mods.push("Shift");
    if (mods.length === 0) return null;
    let key = e.key;
    if (key === " ") key = "Space";
    else if (key.length === 1) key = key.toUpperCase();
    else if (key === "ArrowUp") key = "Up";
    else if (key === "ArrowDown") key = "Down";
    else if (key === "ArrowLeft") key = "Left";
    else if (key === "ArrowRight") key = "Right";
    return [...mods, key].join("+");
  }

  function onCaptureKeydown(e: KeyboardEvent) {
    if (!capturingHotkey) return;
    e.preventDefault();
    e.stopPropagation();
    if (e.key === "Escape") {
      capturingHotkey = false;
      captureError = "";
      return;
    }
    const accel = eventToAccelerator(e);
    if (!accel) {
      captureError = t('Нажмите комбинацию с ⌘, ⌥, ⌃ или ⇧.');
      return;
    }
    hotkey = accel;
    capturingHotkey = false;
    captureError = "";
  }

  function stopMicTest() {
    testingMic = false;
    micLevel = 0;
    if (micTestTimer) {
      clearInterval(micTestTimer);
      micTestTimer = null;
    }
    if (micTestCtx) {
      void micTestCtx.close().catch(() => {});
      micTestCtx = null;
    }
    if (micTestStream) {
      for (const track of micTestStream.getTracks()) track.stop();
      micTestStream = null;
    }
  }

  async function toggleMicTest() {
    if (testingMic) {
      stopMicTest();
      return;
    }
    micTestError = "";
    try {
      micTestStream = await navigator.mediaDevices.getUserMedia(
        micId ? { audio: { deviceId: { exact: micId } } } : { audio: true },
      );
      await loadMics();
      micTestCtx = new AudioContext();
      const source = micTestCtx.createMediaStreamSource(micTestStream);
      const analyser = micTestCtx.createAnalyser();
      analyser.fftSize = 256;
      source.connect(analyser);
      const data = new Uint8Array(analyser.fftSize);
      testingMic = true;
      micTestTimer = setInterval(() => {
        analyser.getByteTimeDomainData(data);
        let peak = 0;
        for (let i = 0; i < data.length; i += 1) {
          const amp = Math.abs(data[i] - 128) / 128;
          if (amp > peak) peak = amp;
        }
        micLevel = Math.min(1, peak * 2.2);
      }, 60);
    } catch {
      stopMicTest();
      micTestError = t('Нет доступа к микрофону. Разрешите доступ в настройках системы.');
    }
  }

  async function loadMics() {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      mics = devices
        .filter((d) => d.kind === "audioinput")
        .map((d) => ({ deviceId: d.deviceId, label: d.label }));
    } catch {
      mics = [];
    }
  }

  function syncFromState(loaded: SettingsState) {
    state = loaded;
    hotkey = loaded.dictation_hotkey ?? defaultDictationHotkey();
    mode = loaded.dictation_mode ?? defaultDictationMode();
    minHoldMs = loaded.dictation_min_hold_ms ?? 200;
    cancelKey = loaded.dictation_cancel_key ?? "Escape";
    micId = loaded.dictation_mic_id ?? "";
    vad = loaded.dictation_vad ?? false;
    muteOutput = loaded.dictation_mute_output ?? false;
    quietHoursEnabled = loaded.dictation_quiet_hours_enabled ?? false;
    quietHoursStart = loaded.dictation_quiet_hours_start ?? "22:00";
    quietHoursEnd = loaded.dictation_quiet_hours_end ?? "08:00";
    preset = loaded.dictation_preset ?? "none";
    customPrompt = loaded.dictation_custom_prompt ?? "";
    autoPaste = loaded.dictation_auto_paste ?? true;
    pasteDelayMs = loaded.dictation_paste_delay_ms ?? 50;
    maxSeconds = loaded.dictation_max_seconds ?? 300;
  }

  // --- sounds -------------------------------------------------------------
  // Choosing a sound applies at once, like the rest of the cues: it is heard on
  // the next key press, so a "save" button would be a step between the choice
  // and the only way to judge it.

  function cueOf(slot: "start" | "stop") {
    return slot === "start" ? $soundsState.start : $soundsState.stop;
  }

  function soundFail(e: unknown) {
    soundError = e instanceof Error ? e.message : String(e);
  }

  function previewPair(state: SoundsState) {
    playUrl(state.start.url);
    if (state.stop.url) setTimeout(() => playUrl(state.stop.url), 700);
  }

  function previewSet(set: SoundSet) {
    playUrl(set.start_url);
    setTimeout(() => playUrl(set.stop_url), 700);
  }

  async function pickSet(theme: string) {
    if (locked) return;
    soundError = "";
    try {
      previewPair(await chooseTheme(theme));
    } catch (e) {
      soundFail(e);
    }
  }

  async function useFile(slot: "start" | "stop", event: Event) {
    const input = event.currentTarget as HTMLInputElement | null;
    const file = input?.files?.[0];
    if (!file) return;
    soundError = "";
    try {
      const added = await uploadSound(file);
      await chooseCue(slot, added.value);
      playUrl(added.url);
    } catch (e) {
      soundFail(e);
    } finally {
      if (input) input.value = "";
    }
  }

  async function removeOwn(slot: "start" | "stop") {
    const name = cueOf(slot).value.replace(/^custom:/, "");
    if (!name) return;
    soundError = "";
    try {
      await removeSound(name);
    } catch (e) {
      soundFail(e);
    }
  }

  async function save() {
    saving = true;
    error = "";
    savedNote = "";
    try {
      const clampedHold = Math.max(0, Math.min(2000, Math.round(Number(minHoldMs) || 0)));
      const clampedDelay = Math.max(0, Math.min(1000, Math.round(Number(pasteDelayMs) || 0)));
      const clampedMax = Math.max(0, Math.min(3600, Math.round(Number(maxSeconds) || 0)));
      minHoldMs = clampedHold;
      pasteDelayMs = clampedDelay;
      maxSeconds = clampedMax;

      const res = await saveSettingsPatch({
        dictation_hotkey: hotkey,
        dictation_mode: mode,
        dictation_min_hold_ms: clampedHold,
        dictation_cancel_key: cancelKey,
        dictation_mic_id: micId,
        dictation_vad: vad,
        dictation_mute_output: muteOutput,
        dictation_quiet_hours_enabled: quietHoursEnabled,
        dictation_quiet_hours_start: quietHoursStart,
        dictation_quiet_hours_end: quietHoursEnd,
        dictation_preset: preset,
        dictation_custom_prompt: customPrompt,
        dictation_auto_paste: autoPaste,
        dictation_paste_delay_ms: clampedDelay,
        dictation_max_seconds: clampedMax,
      });
      syncFromState(res.settings);
      onSaved(res.settings);
      window.protokolDesktop?.setDictationConfig?.({
        hotkey,
        mode,
        autoPaste,
        muteOutput,
        minHoldMs: clampedHold,
        cancelKey,
        pasteDelayMs: clampedDelay,
      });
      savedNote = t('Настройки диктовки сохранены.');
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      saving = false;
    }
  }

  onMount(async () => {
    const unsubConflict = window.protokolDesktop?.onDictationHotkeyConflict?.((payload) => {
      // The key is chosen but nobody owns it: another app took it first, and the
      // press goes there instead of here.
      hotkeyConflict = payload.registered
        ? ""
        : t('Клавишу {keys} уже заняло другое приложение — диктовка по ней не сработает. Выберите другую.', {
            keys: hotkeyParts(payload.hotkey).join(" + "),
          });
    });
    unsubs.push(() => unsubConflict?.());
    const unsubMode = window.protokolDesktop?.onDictationModeFallback?.((payload) => {
      if (payload.requested === "hold" && payload.effective === "toggle") {
        mode = "toggle";
        modeFallbackNote = t('На этой платформе удержание клавиши недоступно: диктовка работает переключателем.');
      }
    });
    unsubs.push(() => unsubMode?.());
    void loadMics();
    void loadSounds()
      .then(prefetchSounds)
      .catch(() => {});
    try {
      const loaded = await getSettings();
      syncFromState(loaded);
    } catch {
      /* keep initial */
    }
  });

  onDestroy(() => {
    stopMicTest();
    for (const off of unsubs) off();
  });
</script>

<svelte:window on:keydown={onCaptureKeydown} />

<div class="space-y-5">
  <PermissionsStatus compact />

  <Card padding="lg" class="space-y-4">
    <h3 class="text-[15px] font-semibold text-ink">{t('Клавиша и срабатывание')}</h3>

    <div class="space-y-2">
      <div class="text-xs font-medium text-ink-soft">{t('Горячая клавиша')}</div>
      <div class="flex flex-wrap gap-2">
        {#each HOTKEY_OPTIONS as opt (opt.value)}
          <button
            type="button"
            disabled={locked}
            on:click={() => {
              hotkey = opt.value;
              capturingHotkey = false;
              captureError = "";
            }}
            class="flex items-center gap-2 rounded-md border px-3 py-2 text-xs transition-colors {hotkey === opt.value
              ? 'border-accent bg-accent/15 text-ink'
              : 'border-line bg-canvas text-ink-soft hover:border-accent/50'}"
          >
            <span class="flex items-center gap-1">
              {#each opt.keys as key}
                <kbd class="inline-flex items-center gap-1 rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] font-medium text-ink">
                  {#if key === "⌘"}
                    <Command class="h-3 w-3" />
                  {:else if key === "⌥"}
                    <Option class="h-3 w-3" />
                  {:else if key === "⇧"}
                    <ArrowBigUp class="h-3 w-3" />
                  {:else if key === "Правый ⌘"}
                    {t('Правый')} <Command class="h-3 w-3" />
                  {:else if key === "Правый ⌥"}
                    {t('Правый')} <Option class="h-3 w-3" />
                  {:else}
                    {key}
                  {/if}
                </kbd>
              {/each}
            </span>
            <span class="text-[11px] text-ink-faint">{opt.hint}</span>
          </button>
        {/each}
        <button
          type="button"
          disabled={locked}
          on:click={() => {
            capturingHotkey = !capturingHotkey;
            captureError = "";
          }}
          class="flex items-center gap-2 rounded-md border px-3 py-2 text-xs transition-colors {capturingHotkey
            ? 'border-accent bg-accent/15 text-ink'
            : 'border-dashed border-line bg-canvas text-ink-soft hover:border-accent/50'}"
        >
          {#if capturingHotkey}
            <span class="font-medium text-accent">{t('Нажмите комбинацию (Esc — отмена)…')}</span>
          {:else}
            <span>{t('Записать свою…')}</span>
          {/if}
        </button>
      </div>
      {#if captureError}
        <p class="text-xs text-danger">{captureError}</p>
      {/if}
      {#if hotkeyConflict}
        <p class="text-xs text-danger">{hotkeyConflict}</p>
      {/if}
      <p class="text-xs text-ink-faint">
        {t('Сейчас выбрано:')}
        <span class="ml-1 inline-flex items-center gap-1">
          {#each hotkeyParts(hotkey) as key}
            <kbd class="inline-flex items-center gap-1 rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-ink">
              {#if key === "⌘"}
                <Command class="h-3 w-3" />
              {:else if key === "⌥"}
                <Option class="h-3 w-3" />
              {:else if key === "⇧"}
                <ArrowBigUp class="h-3 w-3" />
              {:else if key === "Правый ⌘"}
                {t('Правый')} <Command class="h-3 w-3" />
              {:else if key === "Правый ⌥"}
                {t('Правый')} <Option class="h-3 w-3" />
              {:else}
                {key}
              {/if}
            </kbd>
          {/each}
        </span>
      </p>
    </div>

    <div class="grid gap-4 sm:grid-cols-2">
      <div class="min-w-0 space-y-1.5">
        <span class="block text-xs font-medium text-ink-soft">{t('Режим остановки')}</span>
        <Select bind:value={mode} options={MODE_OPTIONS} disabled={locked} />
        {#if modeFallbackNote}
          <p class="text-xs text-ink-faint">{modeFallbackNote}</p>
        {/if}
      </div>

      <div class="min-w-0 space-y-1.5">
        <span class="block text-xs font-medium text-ink-soft">{t('Отмена записи')}</span>
        <Select bind:value={cancelKey} options={CANCEL_OPTIONS} disabled={locked} />
      </div>
    </div>

    {#if mode === "hold"}
      <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas px-3.5 py-2.5">
        <div class="min-w-0 flex-1">
          <div class="text-xs font-medium text-ink">{t('Минимальное удержание (защита от случайного нажатия)')}</div>
          <p class="text-[11px] text-ink-faint">
            {t('Короткие касания быстрее этого порога сбрасываются без распознавания.')}
          </p>
        </div>
        <div class="flex items-center gap-1.5">
          <input
            type="number"
            min="0"
            max="2000"
            step="50"
            bind:value={minHoldMs}
            disabled={locked}
            class="w-20 rounded border border-line bg-surface px-2 py-1 text-right text-xs tabular-nums text-ink focus:border-accent focus:outline-none"
          />
          <span class="text-xs text-ink-faint">{t('мс')}</span>
        </div>
      </div>
    {/if}

    <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas px-3.5 py-2.5">
      <div class="min-w-0 flex-1">
        <div class="text-xs font-medium text-ink">{t('Останавливать диктовку через')}</div>
        <p class="text-[11px] text-ink-faint">
          {maxSeconds === 0
            ? t('Без предела: диктовка идёт, пока не отпустите клавишу. 0 — предела нет.')
            : t('Забытая клавиша не запишет комнату на час: запись останавливается сама, сказанное распознаётся.')}
        </p>
      </div>
      <div class="flex items-center gap-1.5">
        <input
          type="number"
          min="0"
          max="3600"
          step="30"
          bind:value={maxSeconds}
          disabled={locked}
          class="w-20 rounded border border-line bg-surface px-2 py-1 text-right text-xs tabular-nums text-ink focus:border-accent focus:outline-none"
        />
        <span class="text-xs text-ink-faint">{maxSeconds === 0 ? t('без предела') : t('с')}</span>
      </div>
    </div>
  </Card>

  <Card padding="lg" class="space-y-4">
    <h3 class="text-[15px] font-semibold text-ink">{t('Микрофон, звук и тишина')}</h3>

    <div class="space-y-2">
      <div class="flex items-center justify-between">
        <span class="block text-xs font-medium text-ink-soft">{t('Микрофон')}</span>
        <button
          type="button"
          class="inline-flex min-h-7 items-center gap-1 rounded-ui px-1 text-xs text-ink-faint hover:text-ink"
          on:click={toggleMicTest}
        >
          <Mic class="h-3.5 w-3.5" />
          {testingMic ? t('Остановить тест') : t('Проверить микрофон')}
        </button>
      </div>
      <Select bind:value={micId} options={micOptions} disabled={locked} />
      {#if testingMic}
        <div class="space-y-1 rounded-md border border-line bg-canvas px-3 py-2">
          <div class="flex items-center justify-between text-[11px] text-ink-soft">
            <span>{t('Уровень сигнала')}</span>
            <span class="tabular-nums">{Math.round(micLevel * 100)}%</span>
          </div>
          <div class="h-2 w-full overflow-hidden rounded-full bg-surface-2">
            <div
              class="h-full rounded-full bg-accent transition-[width] duration-75"
              style="width: {Math.max(4, Math.round(micLevel * 100))}%"
            ></div>
          </div>
        </div>
      {/if}
      {#if micTestError}
        <p class="text-xs text-danger">{micTestError}</p>
      {/if}
    </div>

    <div class="space-y-2.5 border-t border-line pt-3">
      <Checkbox bind:checked={vad} disabled={locked}>
        <span class="text-sm text-ink">{t('Вырезать тишину до распознавания (VAD)')}</span>
        <span class="block text-xs text-ink-faint">
          {t('Убирает длинные паузы и снижает риск лишних слов на тишине.')}
        </span>
      </Checkbox>

      {#if isMac}
        <Checkbox bind:checked={muteOutput} disabled={locked}>
          <span class="text-sm text-ink">{t('Приглушать системный звук на время диктовки')}</span>
          <span class="block text-xs text-ink-faint">
            {t('На macOS временно отключает звук, пока вы удерживаете клавишу, чтобы музыка не попадала в микрофон.')}
          </span>
        </Checkbox>
      {/if}
    </div>

    <div class="space-y-3 border-t border-line pt-3">
      <div class="flex items-baseline justify-between gap-2">
        <h3 class="text-[15px] font-semibold text-ink">{t('Звук')}</h3>
        <span class="text-[11px] text-ink-faint">{t('выбирается сразу')}</span>
      </div>

      <p class="text-xs text-ink-faint">
        {t('Набор — это пара: сигнал на старте и его окончание. Оба из одного семейства, чтобы не звучали как из разных мест.')}
      </p>

      <div class="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {#each $soundsState.sets as set (set.id)}
          <div
            class="flex items-center gap-1 rounded-md border px-2 py-1.5 transition-colors {$soundsState.theme === set.id
              ? 'border-accent bg-accent/15'
              : 'border-line bg-canvas hover:border-accent/50'}"
          >
            <button
              type="button"
              disabled={locked}
              on:click={() => pickSet(set.id)}
              aria-pressed={$soundsState.theme === set.id}
              class="min-w-0 flex-1 text-left disabled:opacity-50"
            >
              <span class="block truncate text-sm text-ink">{set.label}</span>
              <span class="block text-[11px] text-ink-faint">{t('старт и стоп')}</span>
            </button>
            <button
              type="button"
              disabled={locked}
              aria-label={t('Послушать: {name}', { name: set.label })}
              title={t('Послушать')}
              on:click={() => previewSet(set)}
              class="rounded p-2 text-ink-soft transition-colors hover:bg-surface-2 hover:text-ink disabled:opacity-40"
            >
              <Play class="h-3.5 w-3.5" />
            </button>
          </div>
        {/each}

        {#if $soundsState.theme === "custom"}
          <div class="flex items-center rounded-md border border-accent bg-accent/15 px-2 py-1.5">
            <span class="min-w-0 flex-1">
              <span class="block truncate text-sm text-ink">{t('Свои звуки')}</span>
              <span class="block text-[11px] text-ink-faint">{t('пара выбрана ниже')}</span>
            </span>
          </div>
        {/if}

        <div
          class="flex items-center rounded-md border px-2 py-1.5 transition-colors {$soundsState.theme === 'none'
            ? 'border-accent bg-accent/15'
            : 'border-line bg-canvas hover:border-accent/50'}"
        >
          <button
            type="button"
            disabled={locked}
            on:click={() => pickSet("none")}
            aria-pressed={$soundsState.theme === "none"}
            class="min-w-0 flex-1 text-left disabled:opacity-50"
          >
            <span class="block truncate text-sm text-ink">{t('Без звука')}</span>
            <span class="block text-[11px] text-ink-faint">{t('тишина')}</span>
          </button>
        </div>
      </div>

      <div class="grid gap-2 sm:grid-cols-2">
        {#each CUES as cue (cue.slot)}
          {@const current = cue.slot === "start" ? $soundsState.start : $soundsState.stop}
          <div class="rounded-md border border-line bg-canvas px-3 py-2">
            <div class="flex items-center justify-between gap-2">
              <span class="text-[11px] font-semibold uppercase tracking-wider text-ink-faint">{cue.label}</span>
              <button
                type="button"
                disabled={locked || !current.url}
                aria-label={t('Послушать: {name}', { name: cue.label })}
                title={t('Послушать')}
                on:click={() => playUrl(current.url)}
                class="rounded p-1.5 text-ink-soft transition-colors hover:text-ink disabled:opacity-40"
              >
                <Play class="h-3.5 w-3.5" />
              </button>
            </div>
            <p class="truncate text-sm text-ink" title={current.name}>{current.name}</p>
            <div class="mt-1 flex items-center gap-3">
              <label
                class="cursor-pointer text-xs text-ink-soft transition-colors hover:text-ink {locked
                  ? 'pointer-events-none opacity-40'
                  : ''}"
              >
                {t('Свой WAV…')}
                <input
                  type="file"
                  accept=".wav,audio/wav"
                  class="hidden"
                  disabled={locked}
                  on:change={(e) => useFile(cue.slot, e)}
                />
              </label>
              {#if current.value.startsWith("custom:")}
                <button
                  type="button"
                  disabled={locked}
                  on:click={() => removeOwn(cue.slot)}
                  class="text-xs text-danger transition-colors hover:underline disabled:opacity-40"
                >
                  {t('Удалить')}
                </button>
              {/if}
            </div>
          </div>
        {/each}
      </div>

      {#if soundError}
        <p class="text-xs text-danger">{soundError}</p>
      {/if}
      <p class="text-[11px] text-ink-faint">
        {t('Свой файл: WAV без сжатия до 8 секунд. Копия хранится рядом с настройками приложения.')}
      </p>

      {#if $soundsState.theme !== "none"}
        <div class="space-y-2 border-t border-line pt-3">
          <Checkbox bind:checked={quietHoursEnabled} disabled={locked}>
            <span class="text-sm text-ink">{t('Тихие часы')}</span>
            <span class="block text-xs text-ink-faint">{t('Не играть сигналы в указанное время.')}</span>
          </Checkbox>
          {#if quietHoursEnabled}
            <div class="flex items-center gap-2 text-xs text-ink-soft">
              <Volume2 class="h-3.5 w-3.5 text-ink-faint" />
              <span>{t('с')}</span>
              <input
                type="time"
                bind:value={quietHoursStart}
                disabled={locked}
                class="rounded border border-line bg-canvas px-2 py-1 text-xs text-ink focus:border-accent focus:outline-none"
              />
              <span>{t('до')}</span>
              <input
                type="time"
                bind:value={quietHoursEnd}
                disabled={locked}
                class="rounded border border-line bg-canvas px-2 py-1 text-xs text-ink focus:border-accent focus:outline-none"
              />
            </div>
          {/if}
        </div>
      {/if}
    </div>

  </Card>

  <Card padding="lg" class="space-y-4">
    <h3 class="text-[15px] font-semibold text-ink">{t('Текст и автовставка')}</h3>

    <div class="space-y-1.5">
      <span class="block text-xs font-medium text-ink-soft">{t('Обработка текста (LLM)')}</span>
      <Select bind:value={preset} options={PRESET_OPTIONS} disabled={locked} />
    </div>

    {#if preset === "custom"}
      <label class="block space-y-1.5">
        <span class="block text-xs font-medium text-ink-soft">{t('Свой промпт')}</span>
        <textarea
          bind:value={customPrompt}
          rows="2"
          disabled={locked}
          placeholder={t('Например: Переведи на деловой английский, сохраняя имена.')}
          class="w-full rounded-md border border-line bg-canvas px-3 py-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none"
        ></textarea>
      </label>
    {/if}

    <div class="space-y-2.5 border-t border-line pt-3">
      <Checkbox bind:checked={autoPaste} disabled={locked}>
        <span class="inline-flex items-center gap-1 text-sm text-ink">
          {t('Автоматически вставлять текст в активное окно')} (<Command class="inline h-3.5 w-3.5" />V)
        </span>
      </Checkbox>

      {#if autoPaste}
        <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas px-3.5 py-2">
          <span class="text-xs text-ink-soft">{t('Задержка перед вставкой (если фокус переключается медленно)')}</span>
          <div class="flex items-center gap-1.5">
            <input
              type="number"
              min="0"
              max="1000"
              step="10"
              bind:value={pasteDelayMs}
              disabled={locked}
              class="w-20 rounded border border-line bg-surface px-2 py-1 text-right text-xs tabular-nums text-ink focus:border-accent focus:outline-none"
            />
            <span class="text-xs text-ink-faint">{t('мс')}</span>
          </div>
        </div>
      {/if}
    </div>

    {#if state && !state.start_at_login}
      <div class="flex items-center justify-between border-t border-line pt-3 text-xs text-ink-faint">
        <span>{t('Чтобы диктовка работала сразу после включения компьютера, включите автозапуск.')}</span>
        <button
          type="button"
          class="inline-flex min-h-7 shrink-0 items-center gap-1 rounded-ui px-1 font-medium text-accent-text hover:underline"
          on:click={onOpenSettings}
        >
          <span>{t('В Настройках')}</span>
          <ArrowRight class="h-3.5 w-3.5" />
        </button>
      </div>
    {/if}
  </Card>

  <div class="flex flex-wrap items-center justify-between gap-3">
    <div class="flex flex-wrap items-center gap-3">
      <Button variant="primary" size="md" loading={saving} disabled={locked} on:click={save}>{t('Сохранить')}</Button>
      {#if savedNote}
        <span class="text-xs text-accent-text">{savedNote}</span>
      {/if}
      {#if error}
        <span class="text-xs text-danger">{error}</span>
      {/if}
    </div>

    <button
      type="button"
      class="inline-flex min-h-7 items-center gap-1.5 rounded-ui px-1 text-xs font-medium text-ink-soft hover:text-ink"
      on:click={onOpenHistory}
    >
      <span>{t('Вся история диктовок')}</span>
      <ArrowRight class="h-3.5 w-3.5" />
    </button>
  </div>
</div>
