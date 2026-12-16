<script lang="ts">
  import { t } from "../i18n";
  import { Badge, Button, Modal } from "@monos/ui";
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

  // A model that writes numbers as words cannot be masked: the PII model does not
  // read "восемь девятьсот" as a phone number, and the number reaches the provider
  // in the clear. The badge said so, but a badge is not a decision. Choosing one
  // takes a second, explicit click.
  let confirming: string | null = null;

  function pick(id: string, digitsSafe: boolean | undefined) {
    if (digitsSafe === false && confirming !== id) {
      confirming = id;
      return;
    }
    confirming = null;
    onPick(id);
    open = false;
  }

  function formatSize(bytes: number): string {
    const mb = bytes / (1024 * 1024);
    if (mb >= 1024) return `${(mb / 1024).toFixed(2)} ${t('ГБ')}`;
    return `${Math.max(1, Math.round(mb))} ${t('МБ')}`;
  }
</script>

<Modal
  bind:open
  title={t('Модель распознавания речи')}
  description={t('Выберите подходящую модель: все они работают локально на вашем устройстве.')}
  size="lg"
  closeLabel={t('Закрыть')}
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
            on:click={() => pick(option.id, option.digits_safe)}
            class="flex w-full items-start justify-between gap-4 rounded-md px-2.5 py-2 text-left transition-colors {isSelected
              ? 'bg-surface-2 ring-1 ring-accent'
              : 'hover:bg-surface-2/60'}"
          >
            <div class="min-w-0 flex-1">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-sm font-semibold text-ink">{option.title}</span>
                {#if option.digits_safe === false}
                  <Badge tone="warning">{t('числа словами')}</Badge>
                {/if}
              </div>
              {#if option.digits_safe === false}
                <p class="mt-1 text-xs text-warning-text">
                  {t('Эта модель пишет числа словами. Телефоны, счета и паспорта в расшифровке перестанут распознаваться как числа, и часть личных данных уйдёт провайдеру открытой.')}{#if confirming === option.id}{' '}{t('Нажмите ещё раз, если это приемлемо.')}{/if}
                </p>
              {/if}
              {#if option.description}
                <p class="mt-0.5 text-xs text-ink-soft">{option.description}</p>
              {/if}
            </div>
            <div class="flex shrink-0 items-center gap-2 pt-0.5">
              {#if option.installed}
                <Badge tone="success">{t('Готово')}</Badge>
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
                <Badge tone="success">{t('Активна')}</Badge>
              {/if}
              {#if option.digits_safe === false}
                <Badge tone="warning">{t('числа словами')}</Badge>
              {/if}
            </div>
            <p class="mt-0.5 text-xs text-ink-soft">
              {option.description ? `${option.description}, ` : ""}{formatSize(option.size)}
            </p>
          </div>
          <div class="flex shrink-0 items-center gap-2">
            {#if !option.installed && allowed}
              <Button variant="primary" size="sm" disabled={busy} on:click={() => onDownload(option.id)}>
                {t('Скачать')}
              </Button>
            {:else if option.installed && !isSelected}
              <Button variant="secondary" size="sm" disabled={busy} on:click={() => pick(option.id, option.digits_safe)}>
                {confirming === option.id ? t('Всё равно выбрать') : t('Выбрать')}
              </Button>
              <Button variant="danger" size="sm" disabled={busy} on:click={() => onDelete(option.id)}>
                {t('Удалить')}
              </Button>
            {/if}
          </div>
        {/if}
      </li>
    {/each}
  </ul>

  <div slot="footer" class="flex justify-end">
    <Button variant="secondary" size="sm" on:click={() => (open = false)}>{t('Готово')}</Button>
  </div>
</Modal>
