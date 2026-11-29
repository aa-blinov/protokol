<script lang="ts">
  import { Button, Checkbox, FilterChip, Modal, Notice, NumberField, RadioGroup, Section, Select, Separator, TextArea, TextField } from "@monos/ui";
  import { onDestroy, onMount } from "svelte";
  import {
    activateLicence,
    downloadLocalGguf,
    getBackendLogs,
    getHealth,
    getLocalLlmRunner,
    getModels,
    getS3,
    getSettings,
    probeLocalLlm,
    saveS3,
    saveSettings,
    startLocalLlmRunner,
    stopLocalLlmRunner,
    testS3,
    verifyKey,
    type HealthState,
    type LocalLlmProvider,
    type LocalLlmRunnerStatus,
    type ModelInfo,
    type S3State,
    type SettingsState,
  } from "../../api";
  import LocalModels from "./LocalModels.svelte";

  export let initialState: SettingsState | null = null;
  export let initialS3: S3State | null = null;
  export let onSaved: (saved: SettingsState) => void = () => {};
  export let onModelsChanged: () => void = () => {};
  export let onS3Saved: (s3: S3State) => void = () => {};

  const OPENROUTER_URL = "https://openrouter.ai/api/v1";
  const RETENTION_PRESETS = [
    { value: 7, label: "7 дней" },
    { value: 30, label: "30 дней" },
    { value: 90, label: "90 дней" },
    { value: 0, label: "Бессрочно" },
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
  let dictationHotkey = initialState?.dictation_hotkey ?? "CommandOrControl+Shift+Space";
  let dictationAutoPaste = initialState?.dictation_auto_paste ?? true;
  let dictationMode = initialState?.dictation_mode ?? "hold";
  let dictationPreset = initialState?.dictation_preset ?? "none";
  let dictationSound = initialState?.dictation_sound ?? "soft";
  let dictationMicId = initialState?.dictation_mic_id ?? "";
  let dictationCustomPrompt = initialState?.dictation_custom_prompt ?? "";
  let startAtLogin = initialState?.start_at_login ?? false;

  let recordingHotkey = false;
  let hotkeyWarning = "";
  let micDevices: { value: string; label: string }[] = [{ value: "", label: "Системный микрофон по умолчанию" }];
  let micTesting = false;
  let micLevel = 0;
  let micStream: MediaStream | null = null;
  let micCtx: AudioContext | null = null;
  let micTimer: ReturnType<typeof setInterval> | null = null;

  let logsOpen = false;
  let logsLoading = false;
  let logsText = "";

  const DICTATION_HOTKEYS = [
    { value: "CommandOrControl+Shift+Space", keys: ["⌘", "⇧", "Space"], hint: "по умолчанию" },
    { value: "Alt+Space", keys: ["⌥", "Space"], hint: "" },
    { value: "CommandOrControl+Shift+D", keys: ["⌘", "⇧", "D"], hint: "" },
    { value: "Control+Shift+Space", keys: ["⌃", "⇧", "Space"], hint: "" },
  ];

  const DICTATION_MODES = [
    { value: "toggle", label: "Переключатель (нажал — говорю — нажал)" },
    { value: "hold", label: "По удержанию (держите клавишу — отпустили и вставилось)" },
    { value: "silence", label: "Автостоп по паузе (1,6 с тишины)" },
  ];

  const DICTATION_PRESETS = [
    { value: "none", label: "Без обработки (как сказано)" },
    { value: "clean", label: "Исправить пунктуацию и опечатки (LLM)" },
    { value: "message", label: "Оформить сообщением (LLM)" },
    { value: "task", label: "Оформить задачей (LLM)" },
    { value: "custom", label: "Свой промпт (LLM)" },
  ];

  const DICTATION_SOUNDS = [
    { value: "soft", label: "Мягкий сигнал" },
    { value: "click", label: "Чёткий клик" },
    { value: "none", label: "Без звука" },
  ];

  const RESERVED_HOTKEYS = new Set([
    "CommandOrControl+C",
    "CommandOrControl+V",
    "CommandOrControl+X",
    "CommandOrControl+A",
    "CommandOrControl+Z",
    "CommandOrControl+Q",
    "CommandOrControl+W",
    "CommandOrControl+Space",
  ]);

  function hotkeyParts(acc: string): string[] {
    return acc.split("+").map((p) => {
      const low = p.trim().toLowerCase();
      if (low === "commandorcontrol" || low === "command" || low === "cmd") return "⌘";
      if (low === "shift") return "⇧";
      if (low === "alt" || low === "option") return "⌥";
      if (low === "control" || low === "ctrl") return "⌃";
      if (low === "space") return "Space";
      return p.trim().toUpperCase();
    });
  }

  function onCaptureHotkey(event: KeyboardEvent) {
    if (!recordingHotkey) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.key === "Escape") {
      recordingHotkey = false;
      return;
    }
    if (["Meta", "Shift", "Alt", "Control"].includes(event.key)) return;
    const mods: string[] = [];
    if (event.metaKey) mods.push("CommandOrControl");
    if (event.ctrlKey) mods.push("Control");
    if (event.altKey) mods.push("Alt");
    if (event.shiftKey) mods.push("Shift");
    if (mods.length === 0) {
      hotkeyWarning = "Добавьте хотя бы один модификатор (⌘, ⌥, ⌃ или ⇧).";
      return;
    }
    let keyName = event.code.startsWith("Key")
      ? event.code.slice(3).toUpperCase()
      : event.code.startsWith("Digit")
        ? event.code.slice(5)
        : event.key === " " || event.code === "Space"
          ? "Space"
          : event.key.length === 1
            ? event.key.toUpperCase()
            : event.key;
    const acc = `${mods.join("+")}+${keyName}`;
    hotkeyWarning = RESERVED_HOTKEYS.has(acc) ? `Сочетание ${hotkeyParts(acc).join(" ")} занято системой.` : "";
    if (!RESERVED_HOTKEYS.has(acc)) {
      dictationHotkey = acc;
      recordingHotkey = false;
    }
  }

  async function refreshMics() {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    const devs = await navigator.mediaDevices.enumerateDevices().catch(() => []);
    const inputs = devs.filter((d) => d.kind === "audioinput");
    micDevices = [
      { value: "", label: "Системный микрофон по умолчанию" },
      ...inputs.map((d, idx) => ({
        value: d.deviceId,
        label: d.label || `Микрофон ${idx + 1}`,
      })),
    ];
  }

  function stopMicTest() {
    micTesting = false;
    micLevel = 0;
    if (micTimer) {
      clearInterval(micTimer);
      micTimer = null;
    }
    if (micCtx) {
      void micCtx.close().catch(() => {});
      micCtx = null;
    }
    if (micStream) {
      for (const t of micStream.getTracks()) t.stop();
      micStream = null;
    }
  }

  async function toggleMicTest() {
    if (micTesting) {
      stopMicTest();
      return;
    }
    try {
      micStream = await navigator.mediaDevices.getUserMedia(
        dictationMicId ? { audio: { deviceId: { exact: dictationMicId } } } : { audio: true },
      );
      await refreshMics();
      micCtx = new AudioContext();
      const src = micCtx.createMediaStreamSource(micStream);
      const analyser = micCtx.createAnalyser();
      analyser.fftSize = 512;
      src.connect(analyser);
      const buf = new Uint8Array(analyser.fftSize);
      micTesting = true;
      micTimer = setInterval(() => {
        analyser.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i += 1) {
          const v = (buf[i] - 128) / 128;
          sum += v * v;
        }
        micLevel = Math.min(100, Math.round(Math.sqrt(sum / buf.length) * 350));
      }, 70);
    } catch {
      stopMicTest();
    }
  }

  async function openLogs() {
    logsOpen = true;
    logsLoading = true;
    try {
      const [backend, desktop] = await Promise.all([
        getBackendLogs().catch(() => []),
        window.protokolDesktop?.getDesktopLogs?.().catch(() => "") ?? Promise.resolve(""),
      ]);
      const parts: string[] = [];
      if (backend.length) parts.push("=== Backend API ===\n" + backend.join("\n"));
      if (desktop && desktop.trim()) parts.push("=== Desktop / Sidecar ===\n" + desktop.trim());
      logsText = parts.join("\n\n") || "Логов пока нет.";
    } finally {
      logsLoading = false;
    }
  }

  let saving = false;
  let checking = false;
  let probingLocal = false;
  let pullingLocal = false;
  let runnerBusy = false;
  let runnerStatus: LocalLlmRunnerStatus | null = null;
  let localProviders: LocalLlmProvider[] = [];
  let status = "";
  let error = "";
  let licBusy = false;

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
  let manualModel = false;

  onMount(async () => {
    try {
      const [loaded, h, s3] = await Promise.all([
        getSettings(),
        getHealth().catch(() => null),
        getS3().catch(() => null),
      ]);
      void getLocalLlmRunner().then((r) => (runnerStatus = r)).catch(() => {});
      state = loaded;
      health = h;
      if (s3) {
        s3Endpoint = s3.endpoint;
        s3Region = s3.region;
        s3Bucket = s3.bucket;
        s3KeyId = s3.key_id;
        s3Hint = s3.secret_hint;
        s3HasSecret = s3.has_secret;
      }
      baseUrl = loaded.base_url || OPENROUTER_URL;
      providerMode = baseUrl === OPENROUTER_URL ? "openrouter" : "custom";
      model = loaded.model;
      preset = loaded.preset;
      extra = loaded.extra;
      retentionDays = loaded.retention_days ?? 30;
      maskPii = loaded.mask_pii ?? true;
      calendarIcsUrl = loaded.calendar_ics_url ?? "";
      mcpAllowWrite = loaded.mcp_allow_write ?? false;
      dictationHotkey = loaded.dictation_hotkey ?? "CommandOrControl+Shift+Space";
      dictationAutoPaste = loaded.dictation_auto_paste ?? true;
      dictationMode = loaded.dictation_mode ?? "hold";
      dictationPreset = loaded.dictation_preset ?? "none";
      dictationSound = loaded.dictation_sound ?? "soft";
      dictationMicId = loaded.dictation_mic_id ?? "";
      dictationCustomPrompt = loaded.dictation_custom_prompt ?? "";
      startAtLogin = loaded.start_at_login ?? false;
      void refreshMics();
      if (loaded.has_key) {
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

  async function checkKey() {
    checking = true;
    error = "";
    status = "";
    try {
      const res = await verifyKey(key.trim(), effectiveUrl, true);
      if (res.ok) {
        status = res.detail || "Ключ рабочий";
        if (res.settings) state = res.settings;
        models = await getModels().catch(() => []);
      } else {
        error = res.detail || "Ключ не подошёл";
      }
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      checking = false;
    }
  }

  async function submit() {
    saving = true;
    error = "";
    status = "";
    try {
      const res = await saveSettings(
        key.trim(),
        model.trim(),
        effectiveUrl,
        preset,
        extra,
        retentionDays !== null && Number.isFinite(retentionDays) ? retentionDays : null,
        maskPii,
        calendarIcsUrl.trim(),
        null,
        mcpAllowWrite,
        dictationHotkey,
        dictationAutoPaste,
        dictationMode,
        dictationPreset,
        startAtLogin,
        dictationSound,
        dictationMicId,
        dictationCustomPrompt,
      );
      window.protokolDesktop?.setDictationConfig?.({
        hotkey: dictationHotkey,
        mode: dictationMode,
        autoPaste: dictationAutoPaste,
        startAtLogin,
      });
      state = res.settings;
      key = "";
      if (s3Endpoint.trim() || s3Bucket.trim() || s3KeyId.trim() || s3SecretKey.trim()) {
        const savedS3 = await saveS3({
          endpoint: s3Endpoint,
          region: s3Region,
          bucket: s3Bucket,
          key_id: s3KeyId,
          secret_key: s3SecretKey,
        });
        s3SecretKey = "";
        s3Hint = savedS3.secret_hint;
        s3HasSecret = savedS3.has_secret;
        onS3Saved(savedS3);
      }
      status = res.detail || "Настройки сохранены";
      onSaved(res.settings);
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      saving = false;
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
      status = lic.customer ? `Лицензия активирована (${lic.customer})` : "Лицензия активирована";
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
        status = "Локальные серверы (Ollama :11434, LM Studio :1234, MLX :8080) не найдены";
      } else {
        const first = localProviders[0];
        providerMode = "custom";
        baseUrl = first.base_url;
        if (first.models.length > 0) {
          models = first.models.map((id) => ({ id, name: id, context: null, prompt_price: null, completion_price: null }));
          model = first.models[0];
          manualModel = false;
        }
        status = `Найдена локальная LLM: ${first.name} (${first.base_url})`;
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
        status = `Встроенная LLM запущена (${runnerStatus.model})`;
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
      status = "Встроенная LLM остановлена";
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
      status = "Скачивание Qwen2.5 3B (GGUF) запущено в фоне…";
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

  async function submitS3() {
    s3Busy = true;
    s3Error = "";
    s3Status = "";
    try {
      const saved = await saveS3({
        endpoint: s3Endpoint,
        region: s3Region,
        bucket: s3Bucket,
        key_id: s3KeyId,
        secret_key: s3SecretKey,
      });
      s3SecretKey = "";
      s3Hint = saved.secret_hint;
      s3HasSecret = saved.has_secret;
      s3Status = "Настройки S3 сохранены";
      onS3Saved(saved);
    } catch (e) {
      s3Error = e instanceof Error ? e.message : String(e);
    } finally {
      s3Busy = false;
    }
  }
  onDestroy(() => {
    stopMicTest();
  });
</script>

<svelte:window on:keydown={onCaptureHotkey} />

<div class="space-y-6">
  {#if error}
    <Notice tone="danger" title="Ошибка">{error}</Notice>
  {/if}
  {#if status}
    <Notice tone="success" title={status} />
  {/if}
  {#if state?.policy?.managed}
    <Notice tone="info" title="Настройки управляются организацией">
      Часть параметров зафиксирована политикой администратора.
    </Notice>
  {/if}

  {#if state}
    <form class="space-y-6" on:submit|preventDefault={() => void submit()}>
      <Section spacing="sm">
        <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Подключение к модели (необязательно)</h3>
        <div class="space-y-4">
          <RadioGroup
            label="Сервис для текста"
            name="provider-mode"
            orientation="horizontal"
            options={[
              { value: "openrouter", label: "OpenRouter" },
              { value: "custom", label: "Другой адрес" },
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
                    label="Адрес OpenAI-совместимого API"
                    bind:value={baseUrl}
                    placeholder="http://127.0.0.1:11434/v1"
                    disabled={baseLocked}
                  />
                </div>
                <Button variant="secondary" size="md" disabled={probingLocal || baseLocked} loading={probingLocal} on:click={() => void detectLocalLlm()}>
                  Найти локальную LLM
                </Button>
              </div>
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
                <div class="flex flex-wrap items-center justify-between gap-2 rounded-ui border border-line bg-bg px-3 py-2 text-xs text-ink-soft">
                  <div>
                    <span class="font-semibold text-ink">Встроенная LLM (llama-server):</span>
                    {#if runnerStatus.running}
                      запущена ({runnerStatus.model})
                    {:else if runnerStatus.downloading?.active}
                      скачивание {runnerStatus.downloading.downloaded_mb} / {runnerStatus.downloading.total_mb} МБ…
                    {:else if runnerStatus.gguf_files.length > 0}
                      готова ({runnerStatus.gguf_files[0].name})
                    {:else}
                      нет GGUF-модели
                    {/if}
                  </div>
                  <div class="flex flex-wrap gap-1.5">
                    {#if runnerStatus.running}
                      <Button variant="secondary" size="sm" disabled={runnerBusy} on:click={() => void stopBuiltInLlm()}>
                        Остановить
                      </Button>
                    {:else if runnerStatus.gguf_files.length > 0}
                      <Button variant="secondary" size="sm" disabled={runnerBusy} loading={runnerBusy} on:click={() => void startBuiltInLlm()}>
                        Запустить
                      </Button>
                    {:else if !runnerStatus.downloading?.active}
                      <Button variant="secondary" size="sm" disabled={runnerBusy} loading={runnerBusy} on:click={() => void downloadBuiltInGguf()}>
                        Скачать Qwen2.5 3B
                      </Button>
                    {/if}
                  </div>
                </div>
              {/if}
            </div>
          {/if}

          {#if isLocalProvider}
            <div class="flex flex-wrap items-center justify-between gap-3 rounded-ui border border-line bg-bg px-3 py-2 text-xs text-ink-soft">
              <span>Для локальной модели ключ API не требуется.</span>
              <Button variant="secondary" size="sm" disabled={checking || locked} loading={checking} on:click={() => void checkKey()}>
                Проверить подключение
              </Button>
            </div>
          {:else}
            <div class="flex flex-wrap items-end gap-3">
              <div class="min-w-[16rem] flex-1">
                <TextField
                  label="Ключ API"
                  type="password"
                  bind:value={key}
                  placeholder={state.has_key ? `Сохранён (${state.key_hint})` : "sk-or-v1-..."}
                  disabled={locked}
                />
              </div>
              <Button variant="secondary" size="md" disabled={checking || locked} loading={checking} on:click={() => void checkKey()}>
                Проверить подключение
              </Button>
            </div>
          {/if}

          {#if modelOptions.length > 0 && !manualModel}
            <div class="space-y-1">
              <Select
                label="Модель"
                options={modelOptions}
                bind:value={model}
                disabled={locked}
              />
              <Button variant="text" size="sm" on:click={() => (manualModel = true)}>
                Указать вручную
              </Button>
            </div>
          {:else}
            <div class="space-y-1">
              <TextField
                label="Идентификатор модели"
                bind:value={model}
                placeholder="deepseek/deepseek-chat"
                disabled={locked}
              />
              {#if modelOptions.length > 0}
                <Button variant="text" size="sm" on:click={() => (manualModel = false)}>
                  Выбрать из списка
                </Button>
              {/if}
            </div>
          {/if}
        </div>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Выжимка</h3>
        <div class="space-y-4">
          <RadioGroup
            label="Режим выжимки по умолчанию"
            name="default-preset"
            options={presetOptions}
            value={preset}
            disabled={locked}
            on:change={onPresetChange}
          />

          <TextArea
            label="Свои требования"
            bind:value={extra}
            rows={3}
            placeholder="Например: выделяй суммы, сроки и ответственных"
            hint="Инструкции о защите данных остаются в силе при любом выборе."
            disabled={locked}
          />
        </div>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Защита данных (NER)</h3>
        <div class="space-y-2">
          <label for="mask-pii-cb" class="flex cursor-pointer items-center gap-2.5 text-sm text-ink">
            <Checkbox
              id="mask-pii-cb"
              bind:checked={maskPii}
              disabled={locked}
              ariaLabel="Скрывать личные данные (NER и правила)"
            />
            <span>Скрывать личные данные перед отправкой в модель</span>
          </label>
          <p class="pl-6 text-xs text-ink-soft">
            По умолчанию включено: имена, телефоны, паспорта, ИНН и карты заменяются на метки локально.
            Отключайте только если передаёте обезличенный материал или работаете с локальной моделью.
          </p>
        </div>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Хранение записей</h3>
        <div class="space-y-4">
          <div class="flex flex-wrap items-center gap-2">
            {#each RETENTION_PRESETS as item (item.value)}
              <FilterChip
                class="!text-xs py-1"
                active={retentionDays === item.value}
                disabled={retentionLocked}
                on:click={() => (retentionDays = item.value)}
              >
                {item.label}
              </FilterChip>
            {/each}
          </div>
          <div class="max-w-md">
            <NumberField
              label="Срок хранения в днях (0 — бессрочно)"
              bind:value={retentionDays}
              min={0}
              max={3650}
              name="retentionDays"
              disabled={retentionLocked}
              decrementLabel="Уменьшить срок хранения"
              incrementLabel="Увеличить срок хранения"
            />
          </div>
        </div>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Календарь</h3>
        <div class="space-y-2">
          <TextField
            label="Ссылка на календарь (.ics / webcal)"
            bind:value={calendarIcsUrl}
            placeholder="https://calendar.google.com/calendar/ical/.../basic.ics"
            disabled={locked}
          />
          <p class="text-xs text-ink-soft">
            Показывает ближайшие созвоны на Главной и подтягивает имена участников. Без ссылки на Mac читает Apple Calendar.
          </p>
        </div>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Быстрая диктовка и запуск</h3>
        <div class="space-y-3">
          <div class="space-y-1.5">
            <div class="text-xs font-medium text-ink-soft">Глобальная горячая клавиша</div>
            <div class="flex flex-wrap gap-2">
              {#each DICTATION_HOTKEYS as hk (hk.value)}
                {@const active = dictationHotkey === hk.value}
                <button
                  type="button"
                  disabled={locked}
                  on:click={() => {
                    recordingHotkey = false;
                    hotkeyWarning = "";
                    dictationHotkey = hk.value;
                  }}
                  class="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs transition-colors {active
                    ? 'border-accent bg-surface-2 text-ink'
                    : 'border-line bg-bg text-ink-soft hover:border-ink-faint hover:text-ink'}"
                >
                  <span class="inline-flex items-center gap-1">
                    {#each hk.keys as k (k)}
                      <kbd class="inline-flex min-h-6 items-center rounded border border-line bg-surface px-1.5 text-[11px] font-medium text-ink">
                        {k}
                      </kbd>
                    {/each}
                  </span>
                  {#if hk.hint}
                    <span class="pl-1 text-[11px] text-ink-faint">{hk.hint}</span>
                  {/if}
                </button>
              {/each}
              {#if !DICTATION_HOTKEYS.some((h) => h.value === dictationHotkey)}
                <span class="inline-flex items-center gap-1 rounded-md border border-accent bg-surface-2 px-2.5 py-1.5 text-xs text-ink">
                  {#each hotkeyParts(dictationHotkey) as k (k)}
                    <kbd class="inline-flex min-h-6 items-center rounded border border-line bg-surface px-1.5 text-[11px] font-medium text-ink">
                      {k}
                    </kbd>
                  {/each}
                </span>
              {/if}
              <Button
                variant={recordingHotkey ? "primary" : "secondary"}
                size="sm"
                disabled={locked}
                on:click={() => {
                  hotkeyWarning = "";
                  recordingHotkey = !recordingHotkey;
                }}
              >
                {recordingHotkey ? "Нажмите клавиши… (Esc отмена)" : "Записать свою…"}
              </Button>
            </div>
            {#if hotkeyWarning}
              <p class="text-xs text-warning">{hotkeyWarning}</p>
            {/if}
          </div>
          <div class="grid gap-3 sm:grid-cols-2">
            <Select
              label="Режим остановки записи"
              bind:value={dictationMode}
              options={DICTATION_MODES}
              disabled={locked}
            />
            <Select
              label="Звуковой отклик"
              bind:value={dictationSound}
              options={DICTATION_SOUNDS}
              disabled={locked}
            />
          </div>
          <div class="space-y-2">
            <div class="flex flex-col gap-2 sm:flex-row sm:items-end">
              <div class="min-w-0 flex-1">
                <Select
                  label="Микрофон для диктовки"
                  bind:value={dictationMicId}
                  options={micDevices}
                  disabled={locked}
                />
              </div>
              <Button variant="secondary" size="sm" on:click={() => void toggleMicTest()}>
                {micTesting ? "Остановить тест" : "Проверить микрофон"}
              </Button>
            </div>
            {#if micTesting}
              <div class="h-2 w-full overflow-hidden rounded-full bg-surface-2">
                <div
                  class="h-full rounded-full bg-accent transition-all duration-75"
                  style="width: {micLevel}%"
                ></div>
              </div>
            {/if}
          </div>
          <Select
            label="Обработка текста после диктовки"
            bind:value={dictationPreset}
            options={DICTATION_PRESETS}
            disabled={locked}
          />
          {#if dictationPreset === "custom"}
            <TextArea
              label="Свой промпт постобработки"
              bind:value={dictationCustomPrompt}
              rows={2}
              placeholder="Например: перепиши в деловом стиле и исправь опечатки."
              disabled={locked}
            />
          {/if}
          <label for="dictation-paste-cb" class="flex cursor-pointer items-center gap-2.5 text-sm text-ink">
            <Checkbox
              id="dictation-paste-cb"
              bind:checked={dictationAutoPaste}
              disabled={locked}
              ariaLabel="Автоматически вставлять текст в активное окно"
            />
            <span>Автоматически вставлять распознанный текст в активное окно (⌘V)</span>
          </label>
          <label for="start-login-cb" class="flex cursor-pointer items-center gap-2.5 text-sm text-ink">
            <Checkbox
              id="start-login-cb"
              bind:checked={startAtLogin}
              disabled={locked}
              ariaLabel="Запускать Протокол при входе в систему"
            />
            <span>Запускать Протокол при входе в систему</span>
          </label>
          <p class="pl-6 text-xs text-ink-soft">
            LLM-обработка диктовки тоже проходит через локальное маскирование личных данных (если оно включено).
            Для режима удержания и автовставки нужен доступ в Настройках macOS → Конфиденциальность → Универсальный доступ.
          </p>
          {#if dictationMode === "hold" && window.protokolDesktop?.openAccessibilitySettings}
            <div class="pl-6">
              <Button
                variant="secondary"
                size="sm"
                on:click={() => window.protokolDesktop?.openAccessibilitySettings?.()}
              >
                Открыть Универсальный доступ macOS
              </Button>
            </div>
          {/if}
        </div>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Локальный MCP-сервер</h3>
        <div class="space-y-2">
          <label for="mcp-write-cb" class="flex cursor-pointer items-center gap-2.5 text-sm text-ink">
            <Checkbox
              id="mcp-write-cb"
              bind:checked={mcpAllowWrite}
              disabled={locked}
              ariaLabel="Разрешить внешним AI-приложениям изменять встречи"
            />
            <span>Разрешить AI-приложениям (Claude / Cursor) менять названия, заметки и словарь</span>
          </label>
          <p class="pl-6 text-xs text-ink-soft">
            По умолчанию MCP работает только на чтение (<code>protokol-api --mcp</code> и <code>POST /mcp</code>).
            Подключение к агентам (Claude, Codex, Cursor, OpenCode, AGY и др.) — в разделе «Справка».
          </p>
        </div>
      </Section>

      <div class="flex justify-end pt-2">
        <Button type="submit" variant="primary" size="md" disabled={saving || locked} loading={saving}>
          {saving ? "Сохраняем…" : "Сохранить настройки"}
        </Button>
      </div>
    </form>
  {/if}

  <Section spacing="sm">
    <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Резервное копирование в S3</h3>
    <div class="space-y-4">
      <TextField label="S3 Endpoint" bind:value={s3Endpoint} placeholder="https://s3.eu-central-003.backblazeb2.com" disabled={locked} />
      <div class="grid gap-4 sm:grid-cols-2">
        <TextField label="Регион" bind:value={s3Region} placeholder="eu-central-003" disabled={locked} />
        <TextField label="Бакет" bind:value={s3Bucket} placeholder="protokol-meetings-003" disabled={locked} />
      </div>
      <div class="grid gap-4 sm:grid-cols-2">
        <TextField label="Key ID" bind:value={s3KeyId} placeholder="003..." disabled={locked} />
        <TextField
          label="Secret Key"
          type="password"
          bind:value={s3SecretKey}
          placeholder={s3HasSecret ? `Сохранён (${s3Hint})` : "K003..."}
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
        <Button variant="secondary" size="md" disabled={s3Busy || locked} loading={s3Busy} on:click={() => void checkS3()}>
          Проверить S3
        </Button>
        <Button variant="primary" size="md" disabled={s3Busy || locked} loading={s3Busy} on:click={() => void submitS3()}>
          Сохранить S3
        </Button>
      </div>
    </div>
  </Section>

  <Section spacing="sm">
    <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Модели на этом Mac</h3>
    <LocalModels onChanged={onModelsChanged} />
  </Section>

  <Section spacing="sm">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h3 class="text-xs font-semibold uppercase tracking-wider text-ink-faint">Диагностика</h3>
        <p class="mt-1 text-xs text-ink-soft">Журнал работы сайдкара и локального API.</p>
      </div>
      <Button variant="secondary" size="sm" on:click={() => void openLogs()}>Показать логи</Button>
    </div>
  </Section>

  {#if health?.license}
      <Section spacing="sm">
      <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Лицензия</h3>
      <div class="flex flex-wrap items-center justify-between gap-3">
        <p class="text-sm text-ink-soft">
          {#if health.license.state === "licensed"}
            Активна{health.license.customer ? ` (${health.license.customer})` : ""}.
          {:else if health.license.state === "trial"}
            Пробный период: осталось {health.license.days_left ?? 0} дн.
          {:else}
            Срок пробного периода истёк. Загрузите файл лицензии.
          {/if}
        </p>
        <label class="inline-block">
          <input type="file" accept=".lic,.json,.txt" class="hidden" disabled={licBusy} on:change={onLicenceFile} />
          <span class="cursor-pointer text-sm font-bold text-ink underline hover:opacity-75">
            {licBusy ? "Проверяем…" : "Установить файл лицензии"}
          </span>
        </label>
      </div>
    </Section>
  {/if}
</div>

<Modal bind:open={logsOpen} title="Логи Протокола" size="lg" closeLabel="Закрыть">
  {#if logsLoading}
    <p class="text-sm text-ink-soft">Загружаем логи…</p>
  {:else}
    <pre class="max-h-96 overflow-auto rounded-md border border-line bg-bg p-3 text-[11px] leading-relaxed text-ink">{logsText}</pre>
  {/if}
  <div slot="footer" class="flex justify-end gap-2">
    <Button
      variant="secondary"
      size="sm"
      on:click={async () => {
        await navigator.clipboard.writeText(logsText);
        status = "Логи скопированы в буфер";
      }}
    >
      Копировать
    </Button>
    <Button variant="primary" size="sm" on:click={() => (logsOpen = false)}>Закрыть</Button>
  </div>
</Modal>
