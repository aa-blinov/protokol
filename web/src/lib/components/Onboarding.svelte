<script lang="ts">
  import { t } from "../i18n";
  import { Button, Card } from "@monos/ui";
  import { ArrowRight, Check, Command, Mic, ShieldCheck, Sparkles } from "lucide-svelte";
  import PermissionsStatus from "./PermissionsStatus.svelte";

  export let onFinish: () => void = () => {};
  export let onOpenSettings: () => void = () => {};
  export let onOpenDictation: () => void = () => {};

  let step = 0;
  let micGranted: boolean | null = null;
  let micBusy = false;
  // `null` while unknown: a browser without the desktop shell never reports, and
  // blocking there would make the screen unusable for no reason.
  let permissionsOk: boolean | null = null;
  $: canAdvance = step !== 1 || permissionsOk !== false;

  /* A sentence that an inline element cuts in two stays one key: `{key}`, `{keys}` and the
     section names mark where the element sits, and the translated text is split at those
     marks, so the element keeps its place in either language. */
  const hold = t('Зажмите {key} в любом приложении, продиктуйте текст и отпустите — он сразу вставится к курсору.').split('{key}');
  const paste = t('Нужен, чтобы диктовка по удержанию и автовставка ({keys}) работали поверх любых приложений.').split('{keys}');
  const later = t('Позже вы можете настроить горячую клавишу в разделе {dict}, а ключ LLM, календарь и MCP для Claude/Codex/Cursor — в {settings} и {help}.').split(/\{\w+\}/);

  async function checkMic() {
    micBusy = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      for (const track of stream.getTracks()) track.stop();
      micGranted = true;
    } catch {
      micGranted = false;
    } finally {
      micBusy = false;
    }
  }
</script>

<!-- Экран занимает оставшуюся высоту окна, а не считает её сам: прежняя
     min-h-[calc(100vh-8rem)] прибавляла к высоте окна шапку и отступы и
     давала лишние 21px прокрутки, а max-w-2xl сжимал блок до 672px на
     широком окне, отчего текст переносился и содержимое не влезало. -->
<div class="mx-auto flex w-full max-w-4xl flex-col space-y-6 py-4">
  <header class="space-y-2">
    <div class="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-accent-text">
      <Sparkles class="h-4 w-4" />
      <span>{t('Быстрый старт, шаг {step} из 3', { step: step + 1 })}</span>
    </div>
    <h1 class="text-2xl font-bold tracking-tight text-ink">
      {#if step === 0}
        {t('Два режима работы на одном устройстве')}
      {:else if step === 1}
        {t('Разрешения macOS для записи и диктовки')}
      {:else}
        {t('Локальная приватность и готово к работе')}
      {/if}
    </h1>
  </header>

  <Card padding="lg" class="space-y-5">
    {#if step === 0}
      <div class="grid gap-3 sm:grid-cols-2">
        <div class="rounded-md border border-line bg-canvas p-4 space-y-2">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <Mic class="h-4 w-4 text-accent" />
            <span>{t('Быстрая диктовка')}</span>
          </div>
          <p class="text-xs leading-relaxed text-ink-soft">
            {hold[0]}<kbd class="mx-0.5 inline-flex items-center gap-1 rounded border border-line bg-surface px-1.5 py-0.5 text-[10px] text-ink">
              {t('Правый')} <Command class="h-3 w-3" />
            </kbd>{hold[1]}
          </p>
        </div>
        <div class="rounded-md border border-line bg-canvas p-4 space-y-2">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <ShieldCheck class="h-4 w-4 text-accent" />
            <span>{t('Встречи и созвоны')}</span>
          </div>
          <p class="text-xs leading-relaxed text-ink-soft">
            {t('Пишите звонки без бота (микрофон + звук собеседников) или перетаскивайте файлы. Протокол разделит спикеров и скроет личные данные.')}
          </p>
        </div>
      </div>
    {:else if step === 1}
      {#if typeof window !== "undefined" && window.protokolDesktop?.getPermissionsStatus}
        <PermissionsStatus embedded onStatusChange={(ok) => (permissionsOk = ok)} />
      {:else}
        <div class="space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas p-3.5">
            <div class="min-w-0 flex-1">
              <div class="text-sm font-semibold text-ink">{t('1. Доступ к микрофону')}</div>
              <p class="text-xs text-ink-soft">{t('Нужен для диктовки и записи вашего голоса на встречах.')}</p>
            </div>
            {#if micGranted === true}
              <span class="inline-flex items-center gap-1 text-xs font-medium text-accent">
                <Check class="h-3.5 w-3.5" />
                {t('Разрешён')}
              </span>
            {:else}
              <Button variant="secondary" size="sm" loading={micBusy} on:click={() => void checkMic()}>
                {micGranted === false ? t('Повторить запрос') : t('Проверить доступ')}
              </Button>
            {/if}
          </div>

          <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas p-3.5">
            <div class="min-w-0 flex-1">
              <div class="text-sm font-semibold text-ink">{t('2. Универсальный доступ macOS')}</div>
              <p class="text-xs text-ink-soft">
                {paste[0]}<kbd class="inline-flex items-center gap-0.5 text-[10px]"><Command class="h-3 w-3" />V</kbd>{paste[1]}
              </p>
            </div>
            {#if window.protokolDesktop?.openAccessibilitySettings}
              <Button
                variant="secondary"
                size="sm"
                on:click={() => window.protokolDesktop?.openAccessibilitySettings?.()}
              >
                {t('Открыть настройки')}
              </Button>
            {/if}
          </div>
        </div>
      {/if}
    {:else}
      <div class="space-y-3 text-sm leading-relaxed text-ink-soft">
        <p>
          <strong class="text-ink">{t('Запись и расшифровка работают без интернета.')}</strong> {t('Если вы подключите удалённую LLM (например, OpenRouter) для выжимок и анализа, имена, телефоны, паспорта и карты предварительно маскируются локально моделью ruBERT (для локальных LLM маскирование не обязательно и его можно отключить в настройках).')}
        </p>
        <p class="text-xs">
          {later[0]}<strong class="text-ink">{t('«Диктовка»')}</strong>{later[1]}<strong class="text-ink">{t('«Настройках»')}</strong>{later[2]}<strong class="text-ink">{t('«Справке»')}</strong>{later[3]}
        </p>
      </div>
    {/if}

    {#if step === 1 && permissionsOk === false}
      <p class="text-xs text-ink-soft">
        {t('Пока хотя бы одно разрешение не выдано, дальше не пойдём: без микрофона нечего записывать, а без Универсального доступа не работают Правый ⌘ и вставка.')}
      </p>
    {/if}

    <div class="flex items-center justify-between gap-3 border-t border-line pt-4">
      <div class="shrink-0">
        {#if step > 0}
          <Button variant="secondary" size="md" on:click={() => (step -= 1)}>{t('Назад')}</Button>
        {:else}
          <Button variant="secondary" size="md" on:click={onFinish}>{t('Пропустить')}</Button>
        {/if}
      </div>

      <div class="flex flex-wrap items-center justify-end gap-2">
        {#if step < 2}
          <Button
            variant="primary"
            size="md"
            disabled={!canAdvance}
            title={canAdvance ? undefined : t('Выдайте оба разрешения, чтобы продолжить')}
            on:click={() => {
              if (canAdvance) step += 1;
            }}
          >
            <span>{t('Далее')}</span>
            <ArrowRight class="ml-1 inline h-4 w-4" />
          </Button>
        {:else}
          <Button variant="secondary" size="md" on:click={() => { onFinish(); onOpenDictation(); }}>
            {t('Диктовка')}
          </Button>
          <Button variant="secondary" size="md" on:click={() => { onFinish(); onOpenSettings(); }}>
            {t('Настройки')}
          </Button>
          <Button variant="primary" size="md" on:click={onFinish}>{t('Начать работу')}</Button>
        {/if}
      </div>
    </div>
  </Card>
</div>
