<script lang="ts">
  import { Badge, Button, Modal } from "@monos/ui";
  import { Check } from "lucide-svelte";
  import type { LocalModel } from "../../api";

  export let open = false;
  export let models: LocalModel[] = [];
  export let selectedId = "stt";
  export let allowed = true;
  export let busy = false;
  /** In FirstRun mode, picking selects the model without immediate download; in Settings mode, actions trigger download/select/delete. */
  export let mode: "pick" | "manage" = "pick";
  export let onPick: (id: string) => void = () => {};
  export let onDownload: (id: string) => void = () => {};
  export let onDelete: (id: string) => void = () => {};

  function formatSize(bytes: number): string {
    const mb = bytes / (1024 * 1024);
    if (mb >= 1024) return `${(mb / 1024).toFixed(2)} ГБ`;
    return `${Math.max(1, Math.round(mb))} МБ`;
  }
</script>

<Modal
  bind:open
  title="Модель распознавания речи"
  description="Выберите подходящую модель: все они работают локально на вашем устройстве."
  size="lg"
  closeLabel="Закрыть"
>
  <ul class="divide-y divide-line">
    {#each models as option (option.id)}
      {@const isSelected = option.id === selectedId}
      <li
        class="flex items-start justify-between gap-4 py-3 first:pt-1 last:pb-1"
      >
        {#if mode === "pick"}
          <button
            type="button"
            disabled={busy}
            on:click={() => {
              onPick(option.id);
              open = false;
            }}
            class="flex w-full items-start justify-between gap-4 rounded-md px-2.5 py-2 text-left transition-colors {isSelected
              ? 'bg-surface-2 ring-1 ring-accent'
              : 'hover:bg-surface-2/60'}"
          >
            <div class="min-w-0 flex-1">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-sm font-semibold text-ink">{option.title}</span>
                {#if option.digits_safe === false}
                  <span class="rounded border border-warning/40 px-1.5 py-0.5 text-[10px] text-warning">
                    числа словами
                  </span>
                {/if}
              </div>
              {#if option.description}
                <p class="mt-0.5 text-xs text-ink-soft">{option.description}</p>
              {/if}
            </div>
            <div class="flex shrink-0 items-center gap-2 pt-0.5">
              {#if option.installed}
                <Badge tone="success">
                  <Check class="mr-1 inline h-3 w-3" />
                  Готово
                </Badge>
              {:else}
                <span class="text-xs tabular-nums text-ink-soft">
                  {formatSize(option.missing || option.size)}
                </span>
              {/if}
            </div>
          </button>
        {:else}
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center gap-2">
              <span class="text-sm font-semibold text-ink">{option.title}</span>
              {#if isSelected}
                <Badge tone="success">
                  <Check class="mr-1 inline h-3 w-3" />
                  Активна
                </Badge>
              {/if}
              {#if option.digits_safe === false}
                <span class="rounded border border-warning/40 px-1.5 py-0.5 text-[10px] text-warning">
                  числа словами
                </span>
              {/if}
            </div>
            <p class="mt-0.5 text-xs text-ink-soft">
              {option.description ? `${option.description} · ` : ""}{formatSize(option.size)}
            </p>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            {#if !option.installed && allowed}
              <Button variant="primary" size="sm" disabled={busy} on:click={() => onDownload(option.id)}>
                Скачать
              </Button>
            {:else if option.installed && !isSelected}
              <Button variant="secondary" size="sm" disabled={busy} on:click={() => onPick(option.id)}>
                Выбрать
              </Button>
              <Button variant="danger" size="sm" disabled={busy} on:click={() => onDelete(option.id)}>
                Удалить
              </Button>
            {/if}
          </div>
        {/if}
      </li>
    {/each}
  </ul>

  <div slot="footer" class="flex justify-end">
    <Button variant="secondary" size="sm" on:click={() => (open = false)}>Готово</Button>
  </div>
</Modal>
