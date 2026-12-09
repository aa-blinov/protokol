<script lang="ts">
  import { t } from "../i18n";
  import { Button, Card } from "@monos/ui";
  import { ArrowRight, Command, FileAudio, Mic, Sparkles } from "@lucide/svelte";
  import PermissionsStatus from "./PermissionsStatus.svelte";
  import { isMacPlatform } from "../platform";

  export let onFinish: () => void = () => {};
  /** «Только файлы»: leaves the welcome screen for the file picker, with no permission
   *  asked for. Transcribing a file needs neither the microphone nor Accessibility. */
  export let onFilesOnly: () => void = () => {};
  export let onOpenSettings: () => void = () => {};
  export let onOpenDictation: () => void = () => {};

  let step = 0;
  const isMac = isMacPlatform();

  /* A sentence that an inline element cuts in two stays one key: `{key}`, `{keys}` and the
     section names mark where the element sits, and the translated text is split at those
     marks, so the element keeps its place in either language. */
  const hold = (isMac
    ? t('Зажмите {key} в любом приложении, продиктуйте текст и отпустите — он сразу вставится к курсору.')
    : t('Нажмите {key} в любом приложении, продиктуйте текст и нажмите ещё раз — он вставится к курсору.')).split('{key}');
  const later = t('Позже вы можете настроить горячую клавишу в разделе {dict}, а ключ LLM, календарь и MCP для Claude/Codex/Cursor — в {settings} и {help}.').split(/\{\w+\}/);
</script>

<!-- Экран занимает оставшуюся высоту окна, а не считает её сам: прежняя
     min-h-[calc(100vh-8rem)] прибавляла к высоте окна шапку и отступы и
     давала лишние 21px прокрутки, а max-w-2xl сжимал блок до 672px на
     широком окне, отчего текст переносился и содержимое не влезало. -->
<div class="mx-auto flex w-full max-w-4xl flex-col space-y-6 py-4" data-onboarding>
  <header class="space-y-2">
    <div class="inline-flex items-center gap-2 text-xs font-medium text-accent-text">
      <Sparkles class="h-4 w-4" aria-hidden="true" />
      <span>{t('Быстрый старт, шаг {step} из 3', { step: step + 1 })}</span>
    </div>
    <h1 class="text-2xl font-bold tracking-tight text-ink">
      {#if step === 0}
        {t('Два режима работы на одном устройстве')}
      {:else if step === 1}
        {isMac ? t('Разрешения macOS — когда понадобятся') : t('Разрешения — когда понадобятся')}
      {:else}
        {t('Где обрабатываются данные')}
      {/if}
    </h1>
  </header>

  <Card padding="lg" class="space-y-5">
    {#if step === 0}
      <div class="grid gap-3 sm:grid-cols-2">
        <div class="space-y-2 rounded-md border border-line bg-canvas p-4">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <FileAudio class="h-4 w-4 text-accent" aria-hidden="true" />
            <span>{t('Встречи и созвоны')}</span>
          </div>
          <p class="text-sm leading-relaxed text-ink-soft">
            {t('Перетащите аудиофайл или запишите звонок без бота (микрофон + звук собеседников). Protokol разделит спикеров и скроет личные данные перед отправкой в модель.')}
          </p>
        </div>
        <div class="space-y-2 rounded-md border border-line bg-canvas p-4">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <Mic class="h-4 w-4 text-accent" aria-hidden="true" />
            <span>{t('Быстрая диктовка')}</span>
          </div>
          <p class="text-sm leading-relaxed text-ink-soft">
            {hold[0]}<kbd class="mx-0.5 inline-flex items-center gap-1 rounded border border-line bg-surface px-1.5 py-0.5 text-[11px] text-ink">
              {#if isMac}
                {t('Правый')} <Command class="h-3 w-3" aria-hidden="true" />
              {:else}
                Ctrl + Shift + Space
              {/if}
            </kbd>{hold[1]}
          </p>
        </div>
      </div>
      <p class="text-sm text-ink-soft">
        {t('Чтобы расшифровать готовый файл, не нужно ни одного разрешения — можно начать прямо сейчас.')}
      </p>
    {:else if step === 1}
      <p class="text-sm leading-relaxed text-ink-soft">
        {isMac
          ? t('Ничего из этого не нужно для расшифровки файлов. Protokol спросит доступ сам, когда он понадобится: микрофон — при первой записи, запись экрана и системного звука — перед записью звука компьютера, Универсальный доступ — при первой диктовке.')
          : t('Для расшифровки файлов разрешения не нужны. Protokol спросит доступ к микрофону при первой записи и к системному звуку перед записью звука компьютера.')}
      </p>
      {#if typeof window !== "undefined" && window.protokolDesktop?.getPermissionsStatus}
        <PermissionsStatus embedded />
      {/if}
    {:else}
      <div class="space-y-3 text-sm leading-relaxed text-ink-soft">
        <p>
          <strong class="text-ink">{t('Запись и расшифровка работают без интернета.')}</strong>
          {t('Если вы подключите удалённую LLM (например, OpenRouter) для выжимок и анализа, имена, телефоны, паспорта и карты предварительно маскируются локально моделью ruBERT. Удалённое распознавание и отключение маскирования включаются только в настройках и только после подтверждения.')}
        </p>
        <p>
          {later[0]}<strong class="text-ink">{t('«Диктовка»')}</strong>{later[1]}<strong class="text-ink">{t('«Настройках»')}</strong>{later[2]}<strong class="text-ink">{t('«Справке»')}</strong>{later[3]}
        </p>
      </div>
    {/if}

    <div class="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
      <div class="flex flex-wrap items-center gap-2">
        {#if step > 0}
          <Button variant="secondary" size="md" on:click={() => (step -= 1)}>{t('Назад')}</Button>
        {/if}
        <Button variant="quiet" size="md" on:click={onFinish}>{t('Настроить позже')}</Button>
      </div>

      <div class="flex flex-wrap items-center justify-end gap-2">
        {#if step < 2}
          <Button variant="secondary" size="md" on:click={onFilesOnly}>
            {t('Продолжить только с файлами')}
          </Button>
          <Button variant="primary" size="md" on:click={() => (step += 1)}>
            <span>{t('Далее')}</span>
            <ArrowRight class="ml-1 inline h-4 w-4" aria-hidden="true" />
          </Button>
        {:else}
          <Button variant="secondary" size="md" on:click={() => { onFinish(); onOpenDictation(); }}>
            {t('Диктовка')}
          </Button>
          <Button variant="secondary" size="md" on:click={() => { onFinish(); onOpenSettings(); }}>
            {t('Настройки')}
          </Button>
          <Button variant="primary" size="md" on:click={onFilesOnly}>{t('Начать работу')}</Button>
        {/if}
      </div>
    </div>
  </Card>
</div>
