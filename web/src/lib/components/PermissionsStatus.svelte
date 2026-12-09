<script lang="ts">
  import { t } from "../i18n";
  import { Button } from "@monos/ui";
  import { AlertTriangle, CheckCircle2, Command, RefreshCw } from "@lucide/svelte";
  import { onMount } from "svelte";

  export let compact = false;
  export let embedded = false;
  /** Told `true`/`false` when the verdict is known, `null` where it cannot be read
   *  (a browser without the desktop shell). Informational only: nothing in the app
   *  waits on it, because importing a file needs no permission at all. */
  export let onStatusChange: ((ok: boolean | null) => void) | null = null;

  let micStatus: string = "unknown";
  let axGranted: boolean | null = null;
  // `undefined` while the shell does not report it (older builds): the row is not shown
  // rather than shown as missing.
  let screenStatus: string | undefined = undefined;
  let platform = "";
  let checking = false;

  async function refresh() {
    if (!window.protokolDesktop?.getPermissionsStatus) return;
    checking = true;
    try {
      const res = await window.protokolDesktop.getPermissionsStatus();
      platform = res.platform || "";
      micStatus = res.microphone;
      axGranted = res.accessibility;
      screenStatus = res.screen;
    } catch {
      /* ignore */
    } finally {
      checking = false;
    }
  }

  async function requestMic() {
    await window.protokolDesktop?.requestMicrophonePermission?.();
    await refresh();
  }

  $: micOk = micStatus === "granted";
  $: axOk = axGranted === true;
  $: screenKnown = typeof screenStatus === "string";
  $: screenOk = !screenKnown || screenStatus === "granted";
  $: allOk = micOk && axOk && screenOk;
  $: isMac = platform ? platform === "darwin" : typeof navigator !== "undefined" && /Mac/i.test(navigator.platform || navigator.userAgent);
  $: available = typeof window !== "undefined" && Boolean(window.protokolDesktop?.getPermissionsStatus) && isMac;
  $: onStatusChange?.(available ? allOk : null);

  /* One key for the hint: `{cmd}` marks where each ⌘ glyph sits, so both stay in place in
     either language. */
  const axHint = t('для Правый {cmd} и вставки {cmd}V').split(/\{\w+\}/);

  onMount(() => {
    void refresh();
    const onFocus = () => void refresh();
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  });
</script>

{#if available && (!compact || !allOk)}
  <div
    class={embedded
      ? "space-y-3 text-sm"
      : `space-y-3 rounded-md border px-4 py-3 text-sm ${
          allOk ? "border-line bg-surface-2/40" : "border-accent/35 bg-accent/10"
        }`}
    data-permissions
  >
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex items-center gap-2 font-medium text-ink">
        {#if allOk}
          <CheckCircle2 class="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
          <span>{t('Права macOS выданы')}</span>
        {:else}
          <AlertTriangle class="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
          <span>{t('Разрешения macOS')}</span>
        {/if}
      </div>
      <Button variant="secondary" size="sm" disabled={checking} on:click={refresh}>
        <RefreshCw class="mr-1.5 inline h-3.5 w-3.5 {checking ? 'animate-spin' : ''}" aria-hidden="true" />
        <span>{checking ? t('Проверяем…') : t('Обновить')}</span>
      </Button>
    </div>

    <ul class="divide-y divide-line rounded-md border border-line bg-surface text-sm">
      <li class="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5">
        <div class="flex min-w-0 flex-1 items-center gap-2">
          <span class="h-2 w-2 shrink-0 rounded-full {micOk ? 'bg-accent' : 'bg-danger'}" aria-hidden="true"></span>
          <span class="font-medium text-ink">{t('Микрофон')}</span>
          <span class="text-ink-soft">
            {micOk
              ? t('доступ выдан')
              : micStatus === "not-determined"
                ? t('спросим при первой записи')
                : t('нет доступа — для записи вашего голоса')}
          </span>
        </div>
        {#if !micOk}
          <div class="shrink-0">
            {#if micStatus === "not-determined"}
              <Button variant="secondary" size="sm" on:click={requestMic}>
                {t('Запросить сейчас')}
              </Button>
            {:else}
              <Button variant="secondary" size="sm" on:click={() => window.protokolDesktop?.openMicrophoneSettings?.()}>
                {t('Открыть настройки')}
              </Button>
            {/if}
          </div>
        {/if}
      </li>

      {#if screenKnown}
        <li class="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5" data-permission="screen">
          <div class="flex min-w-0 flex-1 items-center gap-2">
            <span class="h-2 w-2 shrink-0 rounded-full {screenOk ? 'bg-accent' : 'bg-danger'}" aria-hidden="true"></span>
            <span class="font-medium text-ink">{t('Запись экрана и системного звука')}</span>
            <span class="text-ink-soft">
              {screenOk
                ? t('доступ выдан')
                : screenStatus === "not-determined"
                  ? t('спросим перед записью звука компьютера')
                  : t('нет доступа — без него не слышно собеседников')}
            </span>
          </div>
          {#if !screenOk && window.protokolDesktop?.openScreenRecordingSettings}
            <div class="shrink-0">
              <Button variant="secondary" size="sm" on:click={() => window.protokolDesktop?.openScreenRecordingSettings?.()}>
                {t('Открыть настройки')}
              </Button>
            </div>
          {/if}
        </li>
      {/if}

      <li class="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5">
        <div class="flex min-w-0 flex-1 items-center gap-2">
          <span class="h-2 w-2 shrink-0 rounded-full {axOk ? 'bg-accent' : 'bg-danger'}" aria-hidden="true"></span>
          <span class="font-medium text-ink">{t('Универсальный доступ')}</span>
          <span class="inline-flex items-center gap-1 text-ink-soft">
            {#if axOk}
              {t('доступ выдан')}
            {:else}
              {axHint[0]}<Command class="inline h-3 w-3 shrink-0" aria-hidden="true" />{axHint[1]}<Command class="inline h-3 w-3 shrink-0" aria-hidden="true" />{axHint[2]}
            {/if}
          </span>
        </div>
        {#if !axOk}
          <div class="shrink-0">
            <Button variant="secondary" size="sm" on:click={() => window.protokolDesktop?.openAccessibilitySettings?.()}>
              {t('Открыть настройки')}
            </Button>
          </div>
        {/if}
      </li>
    </ul>
    <p class="text-xs leading-relaxed text-ink-soft">
      {t('Для удержания Правый ⌘ macOS может отдельно спросить доступ для helper keymon. Это тот же процесс, который ловит клавишу и вставляет текст; разрешение нужно выдать ему.')}
    </p>
  </div>
{/if}
