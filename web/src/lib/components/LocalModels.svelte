<script lang="ts">
  import { Badge, Button, Notice, Progress } from "@monos/ui";
  import { Check } from "lucide-svelte";
  import { onMount } from "svelte";
  import {
    cancelLocalModels,
    deleteLocalModel,
    downloadLocalModels,
    getLocalModels,
    selectSttModel,
    type LocalModelsState,
  } from "../../api";

  export let onChanged: () => void = () => {};

  let state: LocalModelsState | null = null;
  let busy = false;
  let pct = 0;
  let statusLine = "";
  let error = "";

  function mb(bytes: number): string {
    const val = bytes / (1024 * 1024);
    if (val >= 1024) return `${(val / 1024).toFixed(2)} ГБ`;
    return `${Math.max(1, Math.round(val))} МБ`;
  }

  async function chooseStt(id: string) {
    busy = true;
    error = "";
    try {
      await selectSttModel(id);
      await refresh();
      onChanged();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      busy = false;
    }
  }

  async function refresh() {
    try {
      state = await getLocalModels();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
  }

  async function install(ids: string[]) {
    busy = true;
    error = "";
    pct = 0;
    statusLine = "Подготовка загрузки…";
    try {
      await downloadLocalModels(ids, (event) => {
        if (event.stage === "progress") {
          const total = event.total ?? 0;
          const done = event.done ?? 0;
          pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;
          statusLine = event.file ? `${event.file}: ${mb(done)} из ${mb(total)}` : "Загрузка…";
        } else if (event.stage === "done") {
          pct = 100;
          statusLine = "Готово";
        } else if (event.stage === "cancelled") {
          statusLine = "Загрузка остановлена";
        }
      });
      await refresh();
      onChanged();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      busy = false;
    }
  }

  async function remove(id: string) {
    busy = true;
    error = "";
    try {
      await deleteLocalModel(id);
      await refresh();
      onChanged();
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      busy = false;
    }
  }

  onMount(() => {
    void refresh();
  });
  $: activeStt = state?.active_stt || "stt";
  $: sttModels = state?.models.filter((m) => m.group === "stt") ?? [];
  $: otherModels =
    state?.models
      .filter((m) => m.group !== "stt")
      .map((m) => ({
        id: m.id,
        label: m.title,
        description: `${m.installed ? "Скачана" : "Не скачана"}, ${mb(m.size)}, ${m.required ? "обязательная" : "по желанию"}`,
        model: m,
      })) ?? [];
</script>

<div class="space-y-3">
  {#if error}
    <Notice tone="danger" title="Ошибка моделей">{error}</Notice>
  {/if}

  {#if state}
    {#if !state.allowed}
      <Notice tone="warning" title="Загрузка запрещена политикой">
        Положите файлы моделей вручную в <code class="text-xs">{state.folder}</code>.
      </Notice>
    {/if}

    <div class="space-y-2">
      <div class="text-xs font-semibold uppercase tracking-wider text-ink-faint">Каталог моделей STT</div>
      <ul class="divide-y divide-line border-y border-line">
        {#each sttModels as model (model.id)}
          {@const isActive = model.id === activeStt}
          <li class="flex min-h-9 items-start justify-between gap-3 px-3 py-2.5">
            <span class="min-w-0 flex-1">
              <span class="flex flex-wrap items-center gap-1.5 text-sm text-ink">
                <span>{model.title}</span>
                {#if isActive}
                  <Badge tone="success">
                    <Check class="mr-1 inline h-3 w-3" />
                    Активна
                  </Badge>
                {/if}
                {#if model.source_label}
                  <span class="rounded border border-line px-1.5 py-0.5 text-[10px] text-ink-faint">
                    {model.source_label}
                  </span>
                {/if}
                {#if model.digits_safe === false}
                  <span class="rounded border border-warning/40 px-1.5 py-0.5 text-[10px] text-warning">
                    числа словами
                  </span>
                {/if}
              </span>
              <span class="mt-0.5 block text-xs leading-relaxed text-ink-faint">
                {model.description ? `${model.description} · ` : ""}{mb(model.size)}
              </span>
            </span>
            <div class="flex shrink-0 items-center gap-2">
              {#if !model.installed && state.allowed}
                <Button variant="primary" size="sm" disabled={busy} on:click={() => void install([model.id])}>
                  Скачать
                </Button>
              {:else if model.installed && !isActive}
                <Button variant="secondary" size="sm" disabled={busy} on:click={() => void chooseStt(model.id)}>
                  Выбрать
                </Button>
                <Button variant="danger" size="sm" disabled={busy} on:click={() => void remove(model.id)}>
                  Удалить
                </Button>
              {/if}
            </div>
          </li>
        {/each}
      </ul>
    </div>

    <ul class="divide-y divide-line border-y border-line">
      {#each otherModels as item (item.id)}
        <li class="flex min-h-9 items-start justify-between gap-3 px-3 py-2.5">
          <span class="min-w-0 flex-1">
            <span class="block text-sm text-ink">{item.label}</span>
            <span class="mt-0.5 block text-xs leading-relaxed text-ink-faint">{item.description}</span>
          </span>
          <div class="flex shrink-0 items-center gap-2">
            {#if !item.model.installed && state.allowed}
              <Button variant="primary" size="sm" disabled={busy} on:click={() => void install([item.model.id])}>
                Скачать
              </Button>
            {/if}
            {#if item.model.installed && !item.model.required}
              <Button variant="danger" size="sm" disabled={busy} on:click={() => void remove(item.model.id)}>
                Удалить
              </Button>
            {/if}
          </div>
        </li>
      {/each}
    </ul>

    {#if busy}
      <div class="space-y-2 pt-2">
        <Progress value={pct} max={100} label={statusLine} />
        <Button variant="quiet" size="sm" on:click={() => void cancelLocalModels()}>Остановить</Button>
      </div>
    {/if}
  {:else}
    <p class="text-xs text-ink-soft">Проверяем модели на диске…</p>
  {/if}
</div>
