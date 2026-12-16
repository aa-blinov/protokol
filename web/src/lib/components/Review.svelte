<script lang="ts">
  import { t, tn } from "../i18n";
  import { Button, Card, Notice, RadioGroup, Section } from "@monos/ui";
  import { onDestroy } from "svelte";
  import { estimateCost, type AnalysisResult, type EstimateResult, type SettingsState } from "../../api";
  import { formatCount, formatEstimateLine, humanDuration } from "../format";
  import { canReachModel } from "../llm";
  import Highlight from "./Highlight.svelte";

  export let name = "";
  export let analysis: AnalysisResult;
  export let settings: SettingsState;
  export let preset = "";
  export let busy = false;
  export let onPreset: (preset: string) => void = () => {};
  export let onSend: () => void = () => {};
  export let onSkip: () => void = () => {};
  export let onOpenSettings: () => void = () => {};

  const PREVIEW_LIMIT = 3000;
  let full = false;
  let estimate: EstimateResult | null = null;
  let timer: number | undefined;

  $: {
    const chars = analysis.masked_text.length;
    const model = settings.model;
    clearTimeout(timer);
    if (!chars || !model) {
      estimate = null;
    } else {
      timer = window.setTimeout(() => {
        void estimateCost(chars, model).then((res) => (estimate = res)).catch(() => (estimate = null));
      }, 150);
    }
  }
  onDestroy(() => clearTimeout(timer));

  $: hidden = analysis.entities.length || Object.keys(analysis.entity_map).length;
  $: hiddenSummary = Object.entries(
    analysis.entities.reduce<Record<string, number>>((acc, e) => {
      acc[e.type] = (acc[e.type] ?? 0) + 1;
      return acc;
    }, {}),
  );
  $: long = analysis.masked_text.length > PREVIEW_LIMIT;
  $: speakers = new Set(analysis.segments.map((s) => s.speaker)).size;
  $: canSend = !busy && canReachModel(settings);
  // With masking off the text below is the recording itself, so the notice cannot
  // keep saying that nothing personal leaves the machine.
  $: masked = settings.mask_pii !== false;
  $: focusLabel = settings.presets.find((p) => p.key === preset)?.label ?? "";
  $: radioOptions = settings.presets.map((p) => ({ value: p.key, label: p.label }));
  $: previewText = long && !full ? analysis.masked_text.slice(0, PREVIEW_LIMIT) : analysis.masked_text;

  function handlePresetChange(e: CustomEvent<string>) {
    onPreset(e.detail);
  }
</script>

<article class="space-y-6">
  <header>
    <h2 class="break-words text-xl font-bold tracking-tight text-ink">{name}</h2>
    <p class="mt-2 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-xs tabular-nums text-ink-soft">
      <span>{humanDuration(analysis.duration_sec)}</span>
      {#if speakers > 1}
        <span>{speakers} {tn(speakers, ["спикер", "спикера", "спикеров"], ["speaker", "speakers"])}</span>
      {/if}
    </p>
  </header>

  {#if analysis.stt_engine === "remote"}
    <!-- The recording itself was uploaded before this screen existed: the masking
         below applies to the text, and the text came back from the service. Saying
         "ничего не отправлено" here would be the one lie that matters. -->
    <Notice tone="warning" title={t('Запись распознана в удалённом сервисе')}>
      <p class="text-xs">
        {t('Аудио этой встречи ушло в сервис распознавания{model} — до обезличивания, вместе с именами и номерами. В модель выжимки ниже уйдёт только обезличенный текст.', {
          model: analysis.stt_model ? ` (${analysis.stt_model})` : "",
        })}
      </p>
    </Notice>
  {/if}

  <!-- «Ничего не отправлено» was false after remote recognition, which had already sent
       the audio; what is true on this screen is that the summary model has seen nothing. -->
  <Notice tone={masked ? "success" : "warning"} title={masked ? t('В модель выжимки ещё ничего не отправлено') : t('Отправка идёт без маскирования')}>
    {#if hidden > 0}
      <p>
        {t('Скрыто {count} {unit}. Это весь текст, который увидит модель.', {
          count: formatCount(hidden),
          unit: tn(hidden, ["значение", "значения", "значений"], ["value", "values"]),
        })}
      </p>
      {#if hiddenSummary.length > 0}
        <p class="mt-1 text-xs opacity-90">
          {t('Типы: {types}', { types: hiddenSummary.map(([type, count]) => `${type} (${count})`).join(", ") })}
        </p>
      {/if}
    {:else}
      {#if masked}
        {t('Личных данных не найдено. Это весь текст, который увидит модель.')}
      {:else}
        {t('Маскирование выключено: модель получит запись целиком, вместе с именами и номерами. Это весь текст, который она увидит.')}
      {/if}
    {/if}
  </Notice>

  <Section spacing="md">
    <div class="mb-2 flex items-baseline justify-between gap-4">
      <h3 class="text-[15px] font-semibold text-ink">{t('Что уйдёт в модель')}</h3>
      {#if long && !full}
        <Button variant="text" size="sm" on:click={() => (full = true)}>{t('Показать целиком')}</Button>
      {/if}
    </div>
    <Card padding="md" class="max-h-[26rem] overflow-y-auto text-sm leading-relaxed">
      <Highlight text={previewText} mode="masked" entityMap={analysis.entity_map} />
      {#if long && !full}
        <p class="mt-2 text-xs text-ink-faint">
          {t('…и ещё {count} знаков', { count: formatCount(analysis.masked_text.length - PREVIEW_LIMIT) })}
        </p>
      {/if}
    </Card>
  </Section>

  <Section spacing="md">
    <div class="max-w-xl space-y-3">
      <RadioGroup
        label={t('Что выделить в выжимке')}
        name="review-preset"
        options={radioOptions}
        value={preset}
        disabled={busy}
        on:change={handlePresetChange}
      />
      {#if settings.extra}
        <p class="border-l-2 border-line pl-3 text-xs text-ink-soft">
          {t('Плюс ваше требование: «{extra}»', { extra: settings.extra })}
        </p>
      {/if}
    </div>
  </Section>

  <div class="no-print sticky bottom-0 border-t border-line bg-canvas py-3 max-md:static">
    <div class="flex flex-col gap-3 md:flex-row md:flex-wrap md:items-center md:justify-between">
      <p class="text-xs text-ink-soft">
        {#if canReachModel(settings)}
          <span class="font-semibold text-ink">{focusLabel}</span>
          {", "}
          {busy ? t('Считаем…') : formatEstimateLine(estimate)}
        {:else}
          {t('Без ключа модель не ответит. Расшифровка от этого не пострадает.')}
        {/if}
      </p>
      <div class="flex flex-wrap items-center gap-3">
        <Button variant="quiet" on:click={onSkip} disabled={busy}>{t('Только оригинал')}</Button>
        {#if canReachModel(settings)}
          <Button variant="primary" size="lg" on:click={onSend} disabled={!canSend} loading={busy}>
            {busy ? t('Составляем…') : t('Составить выжимку')}
          </Button>
        {:else}
          <Button variant="primary" size="lg" on:click={onOpenSettings}>{t('Открыть настройки')}</Button>
        {/if}
      </div>
    </div>
  </div>
</article>
