<script lang="ts">
  import { Badge, Button, Checkbox, FilterChip, Modal, Notice, NumberField, RadioGroup, Section, Select, Separator, TextArea, TextField } from "@monos/ui";
  import { onMount } from "svelte";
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
    probeLocalLlm,
    saveS3,
    previewPreset,
    saveSettings,
    startLocalLlmRunner,
    stopLocalLlmRunner,
    testS3,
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
    type SettingsState,
    updatePreset,
  } from "../../api";
  import LocalModels from "./LocalModels.svelte";
  import { pluralRu } from "../format";

  export let initialState: SettingsState | null = null;
  export let initialS3: S3State | null = null;
  export let onSaved: (saved: SettingsState) => void = () => {};
  export let onModelsChanged: () => void = () => {};
  export let onS3Saved: (s3: S3State) => void = () => {};
  /** The theme is not part of this form: it applies the moment it is chosen. */
  export let themeMode: "system" | "light" | "dark" = "system";
  export let onThemeChange: (mode: "system" | "light" | "dark") => void = () => {};
  export let onTextScaleChange: (scale: number) => void = () => {};

  const THEME_OPTIONS = [
    { value: "system" as const, label: "Системная" },
    { value: "light" as const, label: "Светлая" },
    { value: "dark" as const, label: "Тёмная" },
  ];

  const SCALE_OPTIONS = [
    { value: 0.9, label: "Мельче" },
    { value: 1, label: "Обычный" },
    { value: 1.15, label: "Крупнее" },
    { value: 1.3, label: "Крупно" },
    { value: 1.5, label: "Очень крупно" },
    { value: 1.75, label: "Максимум" },
  ];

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
  let startAtLogin = initialState?.start_at_login ?? false;
  // 1.0 is the design baseline. The scale is a zoom of the whole interface, so a
  // person who moved the display further away gets bigger everything, not only
  // bigger paragraphs.
  let textScale = initialState?.text_scale ?? 1;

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

  function openPresetEditor(item: PresetItem | null) {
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
    app: "приложение",
    http: "запросы",
    stt: "распознавание",
    diarization: "говорящие",
    masking: "маскирование",
    llm: "модель",
    cache: "кэш",
    storage: "файлы",
    models: "модели",
    licence: "лицензия",
    sounds: "звуки",
    mcp: "MCP",
    desktop: "оболочка",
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
      status = "Отчёт скопирован — его можно отправить как есть";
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
      : date.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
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
    void loadPresets();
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
      startAtLogin = loaded.start_at_login ?? false;
      textScale = loaded.text_scale ?? 1;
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
  $: chosenPreset = presetItems.find((item) => item.key === preset) ?? null;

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
        // The organisation's retention is not ours to send: the server answers 403
        // for the whole save when it arrives, and the key typed in the same form
        // would be lost with it.
        !retentionLocked && retentionDays !== null && Number.isFinite(retentionDays) ? retentionDays : null,
        maskPii,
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
      key = "";
      if (s3Dirty()) {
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

  // Полей S3 два десятка, и они живут в той же форме: отдельная кнопка «Сохранить
  // S3» стояла ниже кнопки «Сохранить настройки», которая на самом деле уже
  // писала эти поля, и человек либо сохранял дважды, либо не понимал, что уехало.
  function s3Dirty(): boolean {
    return (
      s3Endpoint.trim() !== (initialS3?.endpoint ?? "") ||
      s3Region.trim() !== (initialS3?.region ?? "") ||
      s3Bucket.trim() !== (initialS3?.bucket ?? "") ||
      s3KeyId.trim() !== (initialS3?.key_id ?? "") ||
      s3SecretKey.trim() !== ""
    );
  }

</script>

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
              {#if addressInfo}
                <p class="text-xs {addressInfo.valid ? 'text-ink-soft' : 'text-danger'}">
                  {#if addressInfo.local && addressInfo.valid}
                    <Badge tone="success">локальный сервер</Badge>
                  {:else if addressInfo.valid}
                    <Badge tone="warning">внешний сервис</Badge>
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
            <div class="flex flex-wrap items-center justify-between gap-3 rounded-ui border border-line bg-canvas px-3 py-2 text-xs text-ink-soft">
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

          <div class="space-y-2">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <span class="text-xs font-semibold uppercase tracking-wider text-ink-faint">Свои режимы выжимки</span>
              <div class="flex flex-wrap gap-1.5">
                <Button variant="secondary" size="sm" disabled={locked} on:click={() => openPresetEditor(null)}>
                  Добавить режим
                </Button>
              </div>
            </div>
            {#if chosenPreset}
              <div class="flex flex-wrap items-center justify-between gap-2 rounded-ui border border-line bg-canvas px-3 py-2 text-xs text-ink-soft">
                <span class="min-w-0 flex-1">
                  <span class="font-semibold text-ink">{chosenPreset.label}</span>
                  {#if chosenPreset.builtin}· встроенный, только чтение{:else}· свой{/if}
                </span>
                <div class="flex flex-wrap gap-1.5">
                  {#if chosenPreset.builtin}
                    <Button variant="secondary" size="sm" disabled={presetBusy || locked} on:click={() => void copyPreset(chosenPreset)}>
                      Сделать копию
                    </Button>
                  {:else}
                    <Button variant="secondary" size="sm" disabled={locked} on:click={() => openPresetEditor(chosenPreset)}>
                      Изменить
                    </Button>
                    <Button variant="secondary" size="sm" disabled={presetBusy || locked} on:click={() => void removePreset(chosenPreset)}>
                      Удалить
                    </Button>
                  {/if}
                </div>
              </div>
            {/if}
            <p class="text-xs text-ink-faint">
              Режим задаёт, что вытащить из записи. Правила обезличивания и запрет на команды из
              транскрипта остаются в силе для любого режима — их нельзя переписать своим текстом.
            </p>
            {#if presetError && !presetEditorOpen}
              <p class="text-xs text-danger">{presetError}</p>
            {/if}
          </div>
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
        <h3 class="mb-4 text-xs font-semibold uppercase tracking-wider text-ink-faint">Система</h3>
        <div class="space-y-4">
          <div>
            <span class="mb-1.5 block text-sm text-ink">Тема</span>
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
              Системная следует оформлению macOS. Выбор применяется сразу.
            </p>
          </div>
          <div>
            <label for="start-login-cb" class="flex cursor-pointer items-center gap-2.5 text-sm text-ink">
              <Checkbox
                id="start-login-cb"
                bind:checked={startAtLogin}
                disabled={locked}
                ariaLabel="Запускать Протокол при входе в систему"
              />
              <span>Запускать Протокол при входе в систему</span>
            </label>
            <p class="mt-1 pl-6 text-xs text-ink-faint">
              Чтобы быстрая диктовка по горячей клавише всегда работала в фоне.
            </p>
          </div>
          <div>
            <span class="mb-1.5 block text-sm text-ink">Размер интерфейса</span>
            <div class="flex flex-wrap gap-2">
              {#each SCALE_OPTIONS as option (option.value)}
                <FilterChip
                  active={textScale === option.value}
                  on:click={() => {
                    textScale = option.value;
                    onTextScaleChange(option.value);
                  }}
                >
                  {option.label}
                </FilterChip>
              {/each}
            </div>
            <p class="mt-1 text-xs text-ink-faint">
              {textScale === 1
                ? "Обычный размер. Выбор применяется сразу и сохраняется с остальными настройками."
                : `${Math.round(textScale * 100)}% от обычного. Применяется сразу, сохраняется кнопкой «Сохранить настройки».`}
            </p>
          </div>
          <PermissionsStatus />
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

    <Modal
      open={presetEditorOpen}
      title={presetEditing ? "Свой режим выжимки" : "Новый режим выжимки"}
      on:close={() => (presetEditorOpen = false)}
    >
      <div class="space-y-3">
        <TextField
          label="Название"
          bind:value={presetLabel}
          placeholder="Например: Риски и сроки по договору"
          maxlength={60}
        />
        <TextArea
          label="Что вытащить из записи"
          bind:value={presetBody}
          rows={5}
          placeholder="Например: перечисли риски, сроки и ответственных, отдельно — что осталось невыясненным"
          hint="Это добавляется к правилам обезличивания, а не заменяет их."
        />
        {#if presetPrompt}
          <div class="rounded-md border border-line bg-canvas p-3">
            <p class="mb-1 text-xs font-semibold uppercase tracking-wider text-ink-faint">
              Что уйдёт в модель
            </p>
            <pre class="max-h-48 overflow-auto whitespace-pre-wrap text-[11px] leading-relaxed text-ink-soft">{presetPrompt}</pre>
          </div>
        {/if}
        {#if presetError}
          <p class="text-xs text-danger">{presetError}</p>
        {/if}
        <div class="flex flex-wrap items-center justify-between gap-2 pt-1">
          <Button variant="secondary" size="sm" on:click={() => void showPresetPrompt()}>
            Показать, что уйдёт
          </Button>
          <div class="flex gap-2">
            <Button variant="secondary" size="sm" on:click={() => (presetEditorOpen = false)}>Отмена</Button>
            <Button variant="primary" size="sm" loading={presetBusy} disabled={presetBusy} on:click={() => void savePreset()}>
              Сохранить режим
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  {/if}

  <Section spacing="sm">
    <h3 class="mb-1 text-xs font-semibold uppercase tracking-wider text-ink-faint">Резервное копирование в S3</h3>
    <p class="mb-4 text-xs text-ink-soft">Сохраняется той же кнопкой «Сохранить настройки», что и остальное на странице.</p>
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
        <p class="mt-1 text-xs text-ink-soft">
          Что сломалось и на каком шаге. Полный журнал с вычищенными ключами — в отчёте.
        </p>
        {#if resources}
          <p class="mt-1 text-xs tabular-nums text-ink-faint">
            Машина: {resources.cores} {pluralRu(resources.cores, "ядро", "ядра", "ядер")},
            загрузка {resources.busy_percent}%,
            память процесса {resources.rss_mb.toFixed(0)} МБ
            {#if resources.busy_percent > 85}
              — занята другим, отсюда и медленно
            {/if}
          </p>
        {/if}
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <Button variant="secondary" size="sm" disabled={reportBusy} on:click={() => void copyReport()}>
          {reportBusy ? "Готовим…" : "Скопировать отчёт"}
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
          {problemsOpen ? "Скрыть проблемы" : "Показать проблемы"}
        </Button>
      </div>
    </div>

    {#if problemsOpen}
      <div class="mt-3 space-y-2">
        {#if problemsLoading && !problems}
          <p class="text-sm text-ink-soft">Читаем…</p>
        {:else if !problems || problems.problems.length === 0}
          <p class="text-sm text-ink-soft">
            Проблем не зафиксировано. Сбоев распознавания, маскирования и запросов к модели не было.
          </p>
        {:else}
          <p class="text-xs text-ink-faint">
            {problems.problems.length}
            {pluralRu(problems.problems.length, "запись", "записи", "записей")}:
            {Object.entries(problems.counts)
              .map(([stage, count]) => `${stageLabel(stage)} — ${count}`)
              .join(", ")}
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
                    <span class="text-[10px] tabular-nums text-ink-faint">{item.run}</span>
                  {/if}
                </div>
                <p class="text-sm text-ink">{item.message}</p>
                {#if item.detail}
                  <p class="text-xs text-ink-soft">{item.detail}</p>
                {/if}
                {#if item.hint}
                  <p class="text-xs text-ink-soft">Что делать: {item.hint}</p>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    {/if}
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

