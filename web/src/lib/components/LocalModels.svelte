<script lang="ts">
  import { Button, Notice, Progress } from "@monos/ui";
  import { onMount } from "svelte";
  import {
    cancelLocalModels,
    deleteLocalModel,
    downloadLocalModels,
    getLocalModels,
    type LocalModelsState,
  } from "../../api";

  export let onChanged: () => void = () => {};

  let state: LocalModelsState | null = null;
  let busy = false;
  let pct = 0;
  let statusLine = "";
  let error = "";

  function mb(bytes: number): string {
    return `${Math.round(bytes / (1024 * 1024))} МБ`;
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
  $: listItems =
    state?.models.map((m) => ({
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

    <ul class="divide-y divide-line border-y border-line">
      {#each listItems as item (item.id)}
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
