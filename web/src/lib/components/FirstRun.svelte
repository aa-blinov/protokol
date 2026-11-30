<script lang="ts">
  import { t } from "../i18n";
  import { Badge, Button, Card, Notice, Progress } from "@monos/ui";
  import { Download, Mic, ShieldCheck, SlidersHorizontal, Users } from "lucide-svelte";
  import {
    cancelLocalModels,
    downloadLocalModels,
    selectSttModel,
    type LocalModelsState,
  } from "../../api";
  import SttCatalogModal from "./SttCatalogModal.svelte";

  export let state: LocalModelsState;
  export let onDone: () => void = () => {};

  let busy = false;
  let pct = 0;
  let statusLine = "";
  let error = "";
  let selectedStt = state.active_stt || "stt";
  let catalogOpen = false;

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

  /* One key for the notice: `{folder}` marks the spot where the path sits, so the code
     element keeps its place in either language. */
  const manual = t('Положите модели вручную в папку {folder}.').split('{folder}');

  $: sttModels = state.models.filter((m) => m.group === "stt");
  $: baseModels = state.models.filter((m) => m.group !== "stt");
  $: activeSttModel = sttModels.find((m) => m.id === selectedStt) ?? sttModels[0];
  $: toDownload = [
    ...(activeSttModel && !activeSttModel.installed ? [activeSttModel] : []),
    ...baseModels.filter((m) => m.required && !m.installed),
  ];
  $: totalMissingBytes = toDownload.reduce((sum, m) => sum + (m.missing || m.size), 0);
  $: totalMb = Math.max(1, Math.round(totalMissingBytes / (1024 * 1024)));

  function formatSize(bytes: number): string {
    const mb = bytes / (1024 * 1024);
    if (mb >= 1024) return `${(mb / 1024).toFixed(2)} ${t('ГБ')}`;
    return `${Math.max(1, Math.round(mb))} ${t('МБ')}`;
  }

  async function start() {
    busy = true;
    error = "";
    pct = 0;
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
            } else if (event.stage === "done") {
              pct = 100;
              statusLine = t('Модели загружены');
            }
          },
        );
      }
      if (activeSttModel) {
        await selectSttModel(activeSttModel.id);
      }
      onDone();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      busy = false;
    }
  }
</script>

<div class="mx-auto w-full max-w-4xl space-y-6 py-4">
  <header class="space-y-2">
    <div class="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-accent-text">
      <ShieldCheck class="h-4 w-4" />
      <span>{t('Первый запуск')}</span>
    </div>
    <h1 class="text-2xl font-bold tracking-tight text-ink">
      {t('Скачайте локальные модели для работы без облака')}
    </h1>
    <p class="text-sm leading-relaxed text-ink-soft">
      {t('Запись звонков, расшифровка речи и скрытие личных данных работают прямо на этом компьютере. Модели загружаются один раз — после этого сервис работает даже без интернета.')}
    </p>
  </header>

  <Card padding="lg" class="space-y-5">
    <div class="space-y-3">
      <div class="flex items-baseline justify-between gap-2">
        <h2 class="text-xs font-semibold uppercase tracking-wider text-ink-faint">
          {t('Что будет загружено')}
        </h2>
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
                <div class="flex flex-wrap items-center gap-2">
                  <span class="text-sm font-semibold text-ink">{t('Распознавание речи')}</span>
                  <button
                    type="button"
                    disabled={busy}
                    class="inline-flex items-center gap-1 rounded border border-line bg-canvas px-2 py-0.5 text-[11px] text-ink-soft transition-colors hover:border-ink-faint hover:text-ink disabled:opacity-50"
                    on:click={() => (catalogOpen = true)}
                  >
                    <SlidersHorizontal class="h-3 w-3" />
                    <span>{t('Выбрать модель')}</span>
                  </button>
                </div>
                <div class="text-xs text-ink-soft">
                  {activeSttModel.title} — {activeSttModel.description || activeSttModel.title}
                </div>
              </div>
            </div>
            <div class="shrink-0">
              {#if activeSttModel.installed}
                <Badge tone="success">{t('Готово')}</Badge>
              {:else}
                <span class="text-xs tabular-nums text-ink-soft">
                  {formatSize(activeSttModel.missing || activeSttModel.size)}
                </span>
              {/if}
            </div>
          </li>
        {/if}

        {#each baseModels as model (model.id)}
          {@const meta = BASE_META[model.id]}
          <li class="flex items-center justify-between gap-4 py-3 last:pb-1">
            <div class="flex min-w-0 items-start gap-3">
              <div class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-canvas text-ink-soft">
                {#if meta?.icon === "users"}
                  <Users class="h-4 w-4" />
                {:else}
                  <ShieldCheck class="h-4 w-4" />
                {/if}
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
                <span class="text-xs tabular-nums text-ink-soft">
                  {formatSize(model.missing || model.size)}
                </span>
              {/if}
            </div>
          </li>
        {/each}
      </ul>
    </div>

    {#if error}
      <Notice tone="danger" title={t('Не удалось скачать')}>{error}</Notice>
    {/if}

    {#if !state.allowed}
      <Notice tone="warning" title={t('Загрузка отключена политикой')}>
        {manual[0]}<code class="text-xs">{state.folder}</code>{manual[1]}
      </Notice>
    {:else if busy}
      <div class="space-y-3 border-t border-line pt-4">
        <Progress value={pct} max={100} label={`${statusLine} (${pct}%)`} />
        <div class="flex justify-end">
          <Button variant="quiet" size="sm" on:click={() => void cancelLocalModels()}>
            {t('Остановить')}
          </Button>
        </div>
      </div>
    {:else}
      <div class="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
        <span class="text-xs text-ink-soft">
          {t('Выжимка через LLM подключается позже по желанию')}
        </span>
        <Button variant="primary" size="lg" on:click={() => void start()}>
          <Download class="h-4 w-4" />
          <span>{t('Скачать модели ({size} МБ)', { size: totalMb })}</span>
        </Button>
      </div>
    {/if}
  </Card>
</div>

<SttCatalogModal
  bind:open={catalogOpen}
  models={sttModels}
  selectedId={selectedStt}
  allowed={state.allowed}
  {busy}
  mode="pick"
  onPick={(id) => {
    selectedStt = id;
  }}
/>
