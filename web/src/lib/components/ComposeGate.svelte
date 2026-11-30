<script lang="ts">
  import { t } from "../i18n";
  import { Button, Card, RadioGroup } from "@monos/ui";
  import type { EstimateResult, SettingsState } from "../../api";
  import { formatEstimateLine } from "../format";
  import { canReachModel } from "../llm";

  export let settings: SettingsState;
  export let preset = "";
  export let estimate: EstimateResult | null = null;
  /** Modes this recording already has a summary for. */
  export let madeModes: string[] = [];
  export let busy = false;
  export let canRun = true;
  export let runLabel = t('Составить выжимку');
  export let closeLabel = t('Оставить как есть');
  export let onPreset: (preset: string) => void = () => {};
  export let onRun: () => void = () => {};
  /** Stops the wait. Beside the button that started it, not only at the top of the page. */
  export let onCancel: () => void = () => {};
  export let onOpenSettings: () => void = () => {};
  export let onClose: () => void = () => {};

  $: radioOptions = settings.presets.map((p) => ({ value: p.key, label: p.label }));
  // The chips above the summary switch between finished summaries for free; this
  // card is the paid path. Saying which is which is the difference between a
  // person choosing and a person discovering the bill.
  $: alreadyMade = madeModes.includes(preset);

  function handlePresetChange(e: CustomEvent<string>) {
    onPreset(e.detail);
  }
</script>

<Card padding="md" class="mt-4 max-w-xl space-y-4">
  <p class="text-xs text-ink-soft">
    {t('Запись заново не слушается — используется уже расшифрованный и маскированный текст.')}
  </p>

  <RadioGroup
    label={t('Режим выжимки')}
    name="compose-preset"
    options={radioOptions}
    value={preset}
    disabled={busy}
    on:change={handlePresetChange}
  />

  {#if alreadyMade}
    <p class="border-l-2 border-accent/60 pl-3 text-xs text-ink-soft">
      {t('У этой встречи такой режим уже есть. Запуск заменит его новой выжимкой и снова отправит текст модели.')}
    </p>
  {/if}

  {#if settings.extra}
    <p class="border-l-2 border-line pl-3 text-xs text-ink-soft">
      {t('Плюс ваше требование: «{extra}»', { extra: settings.extra })}
    </p>
  {/if}

  <div class="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
    <span class="text-xs text-ink-soft">
      {#if canReachModel(settings)}
        {formatEstimateLine(estimate)}
      {:else}
        {t('Нужен ключ в настройках')}
      {/if}
    </span>
    <div class="flex flex-wrap items-center gap-2">
      <Button variant="quiet" size="sm" on:click={onClose} disabled={busy}>{closeLabel}</Button>
      {#if canReachModel(settings)}
        {#if busy}
          <Button variant="secondary" size="sm" on:click={onCancel}>{t('Отменить')}</Button>
        {/if}
        <Button variant="primary" size="sm" on:click={onRun} disabled={busy || !canRun} loading={busy}>
          {busy ? t('Составляем…') : runLabel}
        </Button>
      {:else}
        <Button variant="primary" size="sm" on:click={onOpenSettings}>{t('Открыть настройки')}</Button>
      {/if}
    </div>
  </div>
</Card>
