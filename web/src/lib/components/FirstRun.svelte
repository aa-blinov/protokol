<script lang="ts">
  import { Badge, Button, Card, Notice, Progress } from "@monos/ui";
  import { Check, ChevronDown, ChevronRight, Download, Mic, ShieldCheck, Users } from "lucide-svelte";
  import {
    cancelLocalModels,
    downloadLocalModels,
    selectSttModel,
    type LocalModelsState,
  } from "../../api";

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
      title: "Разделение спикеров",
      desc: "Определение реплик участников в одноканальных записях",
      icon: "users",
    },
    pii: {
      title: "Защита личных данных",
      desc: "RuBERT PII — скрытие имён, телефонов, паспортов и карт",
      icon: "shield",
    },
  };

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
    if (mb >= 1024) return `${(mb / 1024).toFixed(2)} ГБ`;
    return `${Math.max(1, Math.round(mb))} МБ`;
  }

  async function start() {
    busy = true;
    error = "";
    pct = 0;
    statusLine = "Подготовка загрузки…";
    try {
      if (toDownload.length > 0) {
        await downloadLocalModels(
          toDownload.map((m) => m.id),
          (event) => {
            if (event.stage === "progress") {
              const total = event.total ?? 0;
              const done = event.done ?? 0;
              pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;
              statusLine = event.file ?? "Загрузка…";
            } else if (event.stage === "done") {
              pct = 100;
              statusLine = "Модели загружены";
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

<div class="mx-auto max-w-2xl space-y-6 py-4">
  <header class="space-y-2">
    <div class="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-accent-text">
      <ShieldCheck class="h-4 w-4" />
      <span>Первый запуск</span>
    </div>
    <h1 class="text-2xl font-bold tracking-tight text-ink">
      Скачайте локальные модели для работы без облака
    </h1>
    <p class="text-sm leading-relaxed text-ink-soft">
      Запись звонков, расшифровка речи и скрытие личных данных работают прямо на этом компьютере.
      Модели загружаются один раз — после этого сервис работает даже без интернета.
    </p>
  </header>

  <Card padding="lg" class="space-y-5">
    <div class="space-y-3">
      <div class="flex items-baseline justify-between gap-2">
        <h2 class="text-xs font-semibold uppercase tracking-wider text-ink-faint">
          Что будет загружено
        </h2>
        <span class="text-xs tabular-nums text-ink-soft">Всего {totalMb} МБ</span>
      </div>

      <ul class="divide-y divide-line">
        {#if activeSttModel}
          <li class="py-3 first:pt-1">
            <div class="flex items-center justify-between gap-4">
              <div class="flex min-w-0 items-start gap-3">
                <div class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-bg text-ink-soft">
                  <Mic class="h-4 w-4" />
                </div>
                <div class="min-w-0">
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="text-sm font-semibold text-ink">Распознавание речи</span>
                    <button
                      type="button"
                      disabled={busy}
                      class="inline-flex items-center gap-1 rounded border border-line bg-bg px-2 py-0.5 text-[11px] text-ink-soft transition-colors hover:border-ink-faint hover:text-ink disabled:opacity-50"
                      on:click={() => (catalogOpen = !catalogOpen)}
                    >
                      {#if catalogOpen}
                        <ChevronDown class="h-3 w-3" />
                      {:else}
                        <ChevronRight class="h-3 w-3" />
                      {/if}
                      <span>Каталог моделей ({sttModels.length})</span>
                    </button>
                  </div>
                  <div class="text-xs text-ink-soft">
                    {activeSttModel.title} — {activeSttModel.description || activeSttModel.title}
                  </div>
                </div>
              </div>
              <div class="shrink-0">
                {#if activeSttModel.installed}
                  <Badge tone="success">
                    <Check class="mr-1 inline h-3 w-3" />
                    Готово
                  </Badge>
                {:else}
                  <span class="text-xs tabular-nums text-ink-soft">
                    {formatSize(activeSttModel.missing || activeSttModel.size)}
                  </span>
                {/if}
              </div>
            </div>

            {#if catalogOpen}
              <div class="mt-3 ml-11 space-y-1.5 rounded-md border border-line bg-bg p-2.5">
                {#each sttModels as option (option.id)}
                  {@const picked = option.id === activeSttModel.id}
                  <button
                    type="button"
                    disabled={busy}
                    on:click={() => (selectedStt = option.id)}
                    class="flex w-full items-start justify-between gap-3 rounded px-2.5 py-2 text-left transition-colors {picked
                      ? 'bg-surface-2 ring-1 ring-accent'
                      : 'hover:bg-surface-2/60'}"
                  >
                    <div class="min-w-0">
                      <div class="flex flex-wrap items-center gap-1.5">
                        <span class="text-xs font-semibold text-ink">{option.title}</span>
                        {#if option.source_label}
                          <span class="rounded border border-line px-1.5 py-0.5 text-[10px] text-ink-faint">
                            {option.source_label}
                          </span>
                        {/if}
                        {#if option.digits_safe === false}
                          <span class="rounded border border-warning/40 px-1.5 py-0.5 text-[10px] text-warning">
                            числа словами
                          </span>
                        {/if}
                      </div>
                      {#if option.description}
                        <div class="mt-0.5 text-[11px] text-ink-soft">{option.description}</div>
                      {/if}
                    </div>
                    <div class="shrink-0 text-right text-[11px] tabular-nums text-ink-soft">
                      {#if option.installed}
                        <span class="text-accent">Готово</span>
                      {:else}
                        {formatSize(option.missing || option.size)}
                      {/if}
                    </div>
                  </button>
                {/each}
              </div>
            {/if}
          </li>
        {/if}

        {#each baseModels as model (model.id)}
          {@const meta = BASE_META[model.id]}
          <li class="flex items-center justify-between gap-4 py-3 last:pb-1">
            <div class="flex min-w-0 items-start gap-3">
              <div class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-bg text-ink-soft">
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
                <Badge tone="success">
                  <Check class="mr-1 inline h-3 w-3" />
                  Готово
                </Badge>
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
      <Notice tone="danger" title="Не удалось скачать">{error}</Notice>
    {/if}

    {#if !state.allowed}
      <Notice tone="warning" title="Загрузка отключена политикой">
        Положите модели вручную в папку <code class="text-xs">{state.folder}</code>.
      </Notice>
    {:else if busy}
      <div class="space-y-3 border-t border-line pt-4">
        <Progress value={pct} max={100} label={`${statusLine} (${pct}%)`} />
        <div class="flex justify-end">
          <Button variant="quiet" size="sm" on:click={() => void cancelLocalModels()}>
            Остановить
          </Button>
        </div>
      </div>
    {:else}
      <div class="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
        <span class="text-xs text-ink-soft">
          Выжимка через LLM подключается позже по желанию
        </span>
        <Button variant="primary" size="lg" on:click={() => void start()}>
          <Download class="h-4 w-4" />
          <span>Скачать модели ({totalMb} МБ)</span>
        </Button>
      </div>
    {/if}
  </Card>
</div>
