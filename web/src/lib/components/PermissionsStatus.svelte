<script lang="ts">
  import { t } from "../i18n";
  import { Button } from "@monos/ui";
  import { AlertTriangle, CheckCircle2, Command, RefreshCw } from "lucide-svelte";
  import { onDestroy, onMount } from "svelte";

  export let compact = false;
  export let embedded = false;
  /** Told `true`/`false` when the verdict is known, `null` where it cannot be read
   *  (a browser without the desktop shell). The onboarding uses it to keep the
   *  "Далее" button shut while a permission is missing. */
  export let onStatusChange: ((ok: boolean | null) => void) | null = null;

  let micStatus: string = "unknown";
  let axGranted: boolean | null = null;
  let checking = false;

  async function refresh() {
    if (!window.protokolDesktop?.getPermissionsStatus) return;
    checking = true;
    try {
      const res = await window.protokolDesktop.getPermissionsStatus();
      micStatus = res.microphone;
      axGranted = res.accessibility;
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
  $: allOk = micOk && axOk;
  $: available = typeof window !== "undefined" && Boolean(window.protokolDesktop?.getPermissionsStatus);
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

  onDestroy(() => {});
</script>

{#if available && (!compact || !allOk)}
  <div
    class={embedded
      ? "space-y-3 text-sm"
      : `rounded-md border px-4 py-3 text-sm ${
          allOk ? "border-line bg-surface-2/40" : "border-accent/35 bg-accent/10"
        }`}
  >
    <div class="flex items-center justify-between gap-2">
      <div class="flex items-center gap-2 font-medium text-ink">
        {#if allOk}
          <CheckCircle2 class="h-4 w-4 shrink-0 text-accent" />
          <span>{t('Права macOS выданы')}</span>
        {:else}
          <AlertTriangle class="h-4 w-4 shrink-0 text-accent" />
          <span>{t('Для работы диктовки нужны права macOS')}</span>
        {/if}
      </div>
      <Button variant="secondary" size="sm" disabled={checking} on:click={refresh}>
        <RefreshCw class="mr-1.5 inline h-3.5 w-3.5 {checking ? 'animate-spin' : ''}" />
        <span>{checking ? t('Проверяем…') : t('Обновить')}</span>
      </Button>
    </div>

    <div class="divide-y divide-line rounded-md border border-line bg-surface text-xs">
      <div class="flex items-center justify-between gap-3 px-3.5 py-2.5">
        <div class="min-w-0 flex-1 flex items-center gap-2">
          <span class="h-2 w-2 shrink-0 rounded-full {micOk ? 'bg-accent' : 'bg-danger'}"></span>
          <span class="font-medium text-ink">{t('Микрофон')}</span>
          <span class="truncate text-ink-faint">{micOk ? t('доступ выдан') : t('нет доступа')}</span>
        </div>
        {#if !micOk}
          <div class="shrink-0">
            {#if micStatus === "not-determined"}
              <Button variant="secondary" size="sm" class="w-48 justify-center" on:click={requestMic}>
                {t('Запросить')}
              </Button>
            {:else}
              <Button
                variant="secondary"
                size="sm"
                class="w-48 justify-center"
                on:click={() => window.protokolDesktop?.openMicrophoneSettings?.()}
              >
                {t('Открыть настройки')}
              </Button>
            {/if}
          </div>
        {/if}
      </div>

      <div class="flex items-center justify-between gap-3 px-3.5 py-2.5">
        <div class="min-w-0 flex-1 flex items-center gap-2">
          <span class="h-2 w-2 shrink-0 rounded-full {axOk ? 'bg-accent' : 'bg-danger'}"></span>
          <span class="font-medium text-ink">{t('Универсальный доступ')}</span>
          <span class="truncate text-ink-faint inline-flex items-center gap-1">
            {#if axOk}
              {t('доступ выдан')}
            {:else}
              {axHint[0]}<Command class="inline h-3 w-3 shrink-0" />{axHint[1]}<Command class="inline h-3 w-3 shrink-0" />{axHint[2]}
            {/if}
          </span>
        </div>
        {#if !axOk}
          <div class="shrink-0">
            <Button
              variant="secondary"
              size="sm"
              class="w-48 justify-center"
              on:click={() => window.protokolDesktop?.openAccessibilitySettings?.()}
            >
              {t('Открыть настройки')}
            </Button>
          </div>
        {/if}
      </div>
    </div>
  </div>
{/if}
