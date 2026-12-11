<script lang="ts">
  import { t } from "../i18n";
  import { Badge, Button, Card, Notice, Progress } from "@monos/ui";
  import { ArrowRight, Download, FileAudio, Mic, ShieldCheck, Sparkles, Users } from "@lucide/svelte";
  import { onDestroy } from "svelte";
  import {
    cancelLocalModels,
    downloadLocalModels,
    getLocalModels,
    getSettings,
    selectSttModel,
    type LocalModelsState,
    type SettingsState,
  } from "../../api";
  import { defaultDictationHotkey } from "../../lib/platform";
  import { isLocalAddress } from "../../lib/llm";

  /** First-run path to a first result: models → optional LLM → pick a file or dictate. */
  export let state: LocalModelsState;
  export let onDone: () => void = () => {};
  /** The wizard just became the visible first-run screen. */
  export let onStart: () => void = () => {};
  /** True once a first transcription has finished since the wizard opened. */
  export let firstResultDone = false;
  /** Ask the shell to open the file picker on the home screen. */
  export let onPickFile: () => void = () => {};
  /** Ask the shell to open the dictation screen. */
  export let onOpenDictation: () => void = () => {};
  /** Leave the wizard for good (the shell records completion). */
  export let onFinish: () => void = () => {};

  let step = 0;
  const STEPS = 4;
  // Local copy we can refresh after a download: the prop only changes when the
  // parent re-fetches, and the parent's refresh lands after this child is gone.
  let localState = state;
  $: localState = state;
  onStart();

  // --- Step 1: local models (download with speed + ETA) ---
  let busy = false;
  let pct = 0;
  let statusLine = "";
  let error = "";
  let selectedStt = localState.active_stt || "stt";
  let lastProgressAt = 0;
  let lastDoneBytes = 0;
  let speedText = "";
  let etaText = "";

  $: sttModels = localState.models.filter((m) => m.group === "stt");
  $: baseModels = localState.models.filter((m) => m.group !== "stt");
  $: activeSttModel = sttModels.find((m) => m.id === selectedStt) ?? sttModels[0];
  $: toDownload = [
    ...(activeSttModel && !activeSttModel.installed ? [activeSttModel] : []),
    ...baseModels.filter((m) => m.required && !m.installed),
  ];
  $: totalMissingBytes = toDownload.reduce((sum, m) => sum + (m.missing || m.size), 0);
  $: totalMb = Math.max(1, Math.round(totalMissingBytes / (1024 * 1024)));
  $: modelsReady = localState.ready;

  // --- Step 2: optional LLM ---
  let llmSettings: SettingsState | null = null;
  $: llmConnected = Boolean(llmSettings && (llmSettings.key_state === "valid" || llmSettings.key_state === "local" || isLocalAddress(llmSettings.base_url)));

  const BASE_META: Record<string, { title: string; desc: string; icon: "users" | "shield" }> = {
    diarization: {
      title: t('Разделение спикеров'),
      desc: t('Определение реплик участников в одноканальных записях'),
      icon: "users",
    },
    pii: {
      title: t('Защита личных данных'),
      desc: t('RuBERT PII — скрытие имён, телефонов, паспортов и карт'),
      icon: "shield",
    },
  };
  const manual = t('Положите модели вручную в папку {folder}.').split('{folder}');

  function formatBytes(bytes: number): string {
    if (bytes >= 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} ${t('ГБ')}`;
    return `${Math.max(1, Math.round(bytes / (1024 * 1024)))} ${t('МБ')}`;
  }

  function formatSpeed(bytesPerSecond: number): string {
    if (bytesPerSecond >= 1024 * 1024) return `${(bytesPerSecond / (1024 * 1024)).toFixed(1)} ${t('МБ/с')}`;
    if (bytesPerSecond >= 1024) return `${Math.round(bytesPerSecond / 1024)} ${t('КБ/с')}`;
    return `${Math.round(bytesPerSecond)} ${t('Б/с')}`;
  }

  function formatEta(seconds: number): string {
    if (!Number.isFinite(seconds) || seconds <= 0) return "";
    const total = Math.round(seconds);
    const minutes = Math.floor(total / 60);
    const rest = total % 60;
    if (minutes === 0) return t('осталось ~{sec} с', { sec: rest });
    return t('осталось ~{min} мин {sec} с', { min: minutes, sec: rest });
  }

  function trackSpeed(doneBytes: number, totalBytes: number) {
    const now = Date.now();
    if (lastProgressAt > 0 && doneBytes > lastDoneBytes) {
      const dt = (now - lastProgressAt) / 1000;
      if (dt >= 0.2) {
        const bps = (doneBytes - lastDoneBytes) / dt;
        speedText = formatSpeed(bps);
        etaText = bps > 0 ? formatEta((totalBytes - doneBytes) / bps) : "";
      }
    }
    lastProgressAt = now;
    lastDoneBytes = doneBytes;
  }

  async function downloadModels() {
    busy = true;
    error = "";
    pct = 0;
    speedText = "";
    etaText = "";
    lastProgressAt = 0;
    lastDoneBytes = 0;
    statusLine = t('Подготовка загрузки…');
    try {
      if (toDownload.length > 0) {
        await downloadLocalModels(
          toDownload.map((m) => m.id),
          (event) => {
            if (event.stage === "progress") {
              const total = event.total ?? 0;
              const done = event.done ?? 0;
              pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;
              statusLine = event.file ?? t('Загрузка…');
              trackSpeed(done, total);
            } else if (event.stage === "done") {
              pct = 100;
              speedText = "";
              etaText = "";
              statusLine = t('Модели загружены');
            }
          },
        );
      }
      if (activeSttModel) await selectSttModel(activeSttModel.id);
      try {
        localState = await getLocalModels();
      } catch {
        /* the parent refresh below still runs; keep the last known state */
      }
      onDone();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      busy = false;
    }
  }

  async function loadLlmStep() {
    if (step === 1 && !llmSettings) {
      try {
        llmSettings = await getSettings();
      } catch {
        llmSettings = null;
      }
    }
  }

  function goNext() {
    step = Math.min(STEPS - 1, step + 1);
    void loadLlmStep();
  }

  onDestroy(() => {
    if (busy) void cancelLocalModels();
  });

  $: hotkeyHint = defaultDictationHotkey();
  // The first finished transcription advances the wizard to its last step.
  $: if (firstResultDone && step === 2) step = 3;
</script>

<div class="mx-auto w-full max-w-4xl space-y-6 py-4" data-onboarding>
  <header class="space-y-2">
    <div class="inline-flex items-center gap-2 text-xs font-medium text-accent-text">
      <Sparkles class="h-4 w-4" aria-hidden="true" />
      <span>{t('Быстрый старт, шаг {step} из {total}', { step: step + 1, total: STEPS })}</span>
    </div>
    <h1 class="text-2xl font-bold tracking-tight text-ink">
      {#if step === 0}
        {t('Локальные модели для работы без облака')}
      {:else if step === 1}
        {t('Модель для выжимок — по желанию')}
      {:else if step === 2}
        {t('Первый результат за минуту')}
      {:else}
        {firstResultDone ? t('Готово — расшифровка на экране') : t('Что дальше')}
      {/if}
    </h1>
    <div class="flex flex-wrap gap-1.5" aria-hidden="true">
      {#each Array(STEPS) as _, i (i)}
        <span class={`h-1.5 rounded-full ${i === step ? "w-8 bg-accent" : i < step ? "w-8 bg-accent/50" : "w-8 bg-line"}`}></span>
      {/each}
    </div>
  </header>

  <Card padding="lg" class="space-y-5">
    {#if step === 0}
      <p class="text-sm leading-relaxed text-ink-soft">
        {t('Распознавание речи, разделение спикеров и скрытие личных данных работают прямо на этом компьютере. Модели загружаются один раз — после этого всё работает даже без интернета.')}
      </p>

      <div class="space-y-3">
        <div class="flex items-baseline justify-between gap-2">
          <h2 class="text-[15px] font-semibold text-ink">{t('Что будет загружено')}</h2>
          <span class="text-xs tabular-nums text-ink-soft">{t('Всего {size} МБ', { size: totalMb })}</span>
        </div>

        <ul class="divide-y divide-line">
          {#if activeSttModel}
            <li class="flex items-center justify-between gap-4 py-3 first:pt-1">
              <div class="flex min-w-0 items-start gap-3">
                <div class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-ink-soft">
                  <Mic class="h-4 w-4" />
                </div>
                <div class="min-w-0">
                  <div class="text-sm font-semibold text-ink">{t('Распознавание речи')}</div>
                  <div class="text-xs text-ink-soft">{activeSttModel.title} — {activeSttModel.description || activeSttModel.title}</div>
                </div>
              </div>
              <div class="shrink-0">
                {#if activeSttModel.installed}
                  <Badge tone="success">{t('Готово')}</Badge>
                {:else}
                  <span class="text-xs tabular-nums text-ink-soft">{formatBytes(activeSttModel.missing || activeSttModel.size)}</span>
                {/if}
              </div>
            </li>
          {/if}
          {#each baseModels as model (model.id)}
            {@const meta = BASE_META[model.id]}
            <li class="flex items-center justify-between gap-4 py-3 last:pb-1">
              <div class="flex min-w-0 items-start gap-3">
                <div class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-ink-soft">
                  {#if meta?.icon === "users"}<Users class="h-4 w-4" />{:else}<ShieldCheck class="h-4 w-4" />{/if}
                </div>
                <div class="min-w-0">
                  <div class="text-sm font-semibold text-ink">{meta?.title ?? model.title}</div>
                  <div class="text-xs text-ink-soft">{meta?.desc ?? model.title}</div>
                </div>
              </div>
              <div class="shrink-0">
                {#if model.installed}
                  <Badge tone="success">{t('Готово')}</Badge>
                {:else}
                  <span class="text-xs tabular-nums text-ink-soft">{formatBytes(model.missing || model.size)}</span>
                {/if}
              </div>
            </li>
          {/each}
        </ul>
      </div>

      {#if error}
        <Notice tone="danger" title={t('Не удалось скачать')}>{error}</Notice>
      {/if}

      {#if !localState.allowed}
        <Notice tone="warning" title={t('Загрузка отключена политикой')}>
          {manual[0]}<code class="text-xs">{localState.folder}</code>{manual[1]}
        </Notice>
      {:else if busy}
        <div class="space-y-3 border-t border-line pt-4">
          <Progress value={pct} max={100} label={`${statusLine} (${pct}%)`} />
          <div class="flex flex-wrap items-center justify-between gap-3 text-xs text-ink-faint">
            <span>
              {#if speedText}<span class="tabular-nums">{speedText}</span>{/if}
              {#if speedText && etaText} · {/if}
              {#if etaText}<span>{etaText}</span>{/if}
            </span>
            <Button variant="quiet" size="sm" on:click={() => void cancelLocalModels()}>{t('Остановить')}</Button>
          </div>
        </div>
      {/if}
    {:else if step === 1}
      <div class="space-y-3 text-sm leading-relaxed text-ink-soft">
        <p>
          {t('Выжимки и ответы на вопросы делает языковая модель — это необязательный шаг. Расшифровка, маскирование и экспорт работают и без неё: просто не будет кнопки выжимки.')}
        </p>
        {#if llmConnected}
          <Notice tone="success" title={t('Модель подключена')}>
            {llmSettings?.model || ""} — {llmSettings?.base_url || ""}
          </Notice>
        {:else}
          <p>
            {t('Подключить можно сейчас или позже в «Настройках»: ключ API, локальный сервер (например, LM Studio или Ollama) или OpenRouter. Имена всё равно будут скрыты локально до отправки.')}
          </p>
        {/if}
      </div>
    {:else if step === 2}
      <div class="grid gap-3 sm:grid-cols-2">
        <button
          type="button"
          class="space-y-2 rounded-md border border-line bg-canvas p-4 text-left transition-colors hover:border-accent"
          on:click={onPickFile}
        >
          <span class="flex items-center gap-2 text-sm font-semibold text-ink">
            <FileAudio class="h-4 w-4 text-accent" aria-hidden="true" />
            {t('Загрузить аудиофайл')}
          </span>
          <span class="block text-sm leading-relaxed text-ink-soft">
            {t('Перетащите запись звонка сюда или выберите файл — расшифровка начнётся сразу, без разрешений.')}
          </span>
        </button>
        <button
          type="button"
          class="space-y-2 rounded-md border border-line bg-canvas p-4 text-left transition-colors hover:border-accent"
          on:click={onOpenDictation}
        >
          <span class="flex items-center gap-2 text-sm font-semibold text-ink">
            <Mic class="h-4 w-4 text-accent" aria-hidden="true" />
            {t('Попробовать диктовку')}
          </span>
          <span class="block text-sm leading-relaxed text-ink-soft">
            {t('Зажмите {hotkey} в любом приложении и продиктуйте текст — он вставится к курсору.', { hotkey: hotkeyHint === "RightCmd" ? t('Правый ⌘') : hotkeyHint === "RightAlt" ? t('Правый Alt') : "Ctrl + Shift + Space" })}
          </span>
        </button>
      </div>
      <p class="text-sm text-ink-soft">
        {t('Готовую расшифровку можно сразу проверить на экране «Что уйдёт в модель» — имена там будут заменены метками.')}
      </p>
    {:else}
      <div class="space-y-3 text-sm leading-relaxed text-ink-soft">
        {#if firstResultDone}
          <Notice tone="success" title={t('Первая расшифровка готова')}>
            {t('Она уже в Истории: откройте её, чтобы прочитать текст, проверить маскирование и сделать выжимку. Кнопка «Новая встреча» в шапке всегда ведёт к загрузке следующего файла.')}
          </Notice>
        {:else}
          <p>
            {t('Вы всегда можете вернуться сюда позже: раздел «Диктовка» в левом меню настраивает горячую клавишу, а «Настройки» — ключ модели, календарь и MCP.')}
          </p>
        {/if}
        <p>
          {t('Запись и расшифровка работают без интернета. Если вы подключите удалённую LLM для выжимок, имена, телефоны, паспорта и карты предварительно маскируются локально моделью ruBERT.')}
        </p>
      </div>
    {/if}

    <div class="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
      <div class="flex flex-wrap items-center gap-2">
        {#if step > 0}
          <Button variant="secondary" size="md" on:click={() => (step -= 1)}>{t('Назад')}</Button>
        {/if}
        <Button variant="quiet" size="md" on:click={onFinish}>{t('Настроить позже')}</Button>
      </div>

      <div class="flex flex-wrap items-center justify-end gap-2">
        {#if step === 0}
          {#if !localState.allowed}
            <span class="text-xs text-ink-faint">{t('Загрузка отключена политикой организации')}</span>
          {:else if modelsReady}
            <Button variant="primary" size="md" on:click={goNext}>
              <span>{t('Далее')}</span>
              <ArrowRight class="ml-1 inline h-4 w-4" aria-hidden="true" />
            </Button>
          {:else if busy}
            <span class="text-xs tabular-nums text-ink-faint">{pct}%</span>
          {:else}
            <Button variant="primary" size="lg" on:click={() => void downloadModels()}>
              <Download class="h-4 w-4" />
              <span>{t('Скачать модели ({size} МБ)', { size: totalMb })}</span>
            </Button>
          {/if}
        {:else if step === 1}
          <Button variant="secondary" size="md" on:click={goNext}>{t('Пропустить')}</Button>
          <Button variant="primary" size="md" on:click={goNext}>
            <span>{t('Далее')}</span>
            <ArrowRight class="ml-1 inline h-4 w-4" aria-hidden="true" />
          </Button>
        {:else if step === 2}
          <Button variant="secondary" size="md" on:click={onPickFile}>{t('Выбрать файл')}</Button>
          <Button variant="primary" size="md" on:click={goNext}>
            <span>{t('Далее')}</span>
            <ArrowRight class="ml-1 inline h-4 w-4" aria-hidden="true" />
          </Button>
        {:else}
          <Button variant="secondary" size="md" on:click={onOpenDictation}>{t('Диктовка')}</Button>
          <Button variant="primary" size="md" on:click={onPickFile}>{t('Начать работу')}</Button>
        {/if}
      </div>
    </div>
  </Card>
</div>
