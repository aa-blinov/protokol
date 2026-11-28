<script lang="ts">
  import { Badge, Button, Card, Notice, Progress } from "@monos/ui";
  import { Check, Download, Mic, ShieldCheck, Users } from "lucide-svelte";
  import {
    cancelLocalModels,
    downloadLocalModels,
    type LocalModelsState,
  } from "../../api";

  export let state: LocalModelsState;
  export let onDone: () => void = () => {};

  let busy = false;
  let pct = 0;
  let statusLine = "";
  let error = "";

  const MODEL_META: Record<string, { title: string; desc: string; icon: "mic" | "users" | "shield" }> = {
    stt: {
      title: "Распознавание речи",
      desc: "GigaAM v3 — расшифровка русской речи с пунктуацией",
      icon: "mic",
    },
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

  $: missingRequired = state.models.filter((m) => m.required && !m.installed);
  $: totalMissingBytes = missingRequired.reduce((sum, m) => sum + (m.missing || m.size), 0);
  $: totalMb = Math.max(1, Math.round(totalMissingBytes / (1024 * 1024)));

  function formatMb(bytes: number): string {
    return `${Math.max(1, Math.round(bytes / (1024 * 1024)))} МБ`;
  }

  async function start() {
    busy = true;
    error = "";
    pct = 0;
    statusLine = "Подготовка загрузки…";
    try {
      await downloadLocalModels(
        missingRequired.map((m) => m.id),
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
        {#each state.models as model (model.id)}
          {@const meta = MODEL_META[model.id]}
          <li class="flex items-center justify-between gap-4 py-3 first:pt-1 last:pb-1">
            <div class="flex min-w-0 items-start gap-3">
              <div class="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-line bg-bg text-ink-soft">
                {#if meta?.icon === "users"}
                  <Users class="h-4 w-4" />
                {:else if meta?.icon === "shield"}
                  <ShieldCheck class="h-4 w-4" />
                {:else}
                  <Mic class="h-4 w-4" />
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
                  {formatMb(model.missing || model.size)}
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
