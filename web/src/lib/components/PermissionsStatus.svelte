<script lang="ts">
  import { Button } from "@monos/ui";
  import { CheckCircle2, AlertTriangle } from "lucide-svelte";
  import { onDestroy, onMount } from "svelte";

  export let compact = false;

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
    class="rounded-md border px-4 py-3 text-sm {allOk
      ? 'border-line bg-surface-2/40'
      : 'border-accent/35 bg-accent/10'}"
  >
    <div class="flex flex-wrap items-center justify-between gap-2 mb-2.5">
      <div class="flex items-center gap-2 font-medium text-ink">
        {#if allOk}
          <CheckCircle2 class="h-4 w-4 text-accent shrink-0" />
          <span>Права macOS выданы</span>
        {:else}
          <AlertTriangle class="h-4 w-4 text-accent shrink-0" />
          <span>Для работы диктовки нужны права macOS</span>
        {/if}
      </div>
      <Button variant="quiet" size="sm" disabled={checking} on:click={refresh}>Обновить</Button>
    </div>

    <div class="space-y-2 text-xs">
      <div class="flex flex-wrap items-center justify-between gap-2 rounded border border-line/70 bg-surface px-3 py-2">
        <div class="flex items-center gap-2">
          <span class="h-2 w-2 rounded-full {micOk ? 'bg-accent' : 'bg-danger'}"></span>
          <span class="font-medium text-ink">Микрофон</span>
          <span class="text-ink-faint">{micOk ? "доступ выдан" : "нет доступа"}</span>
        </div>
        {#if !micOk}
          <div class="flex items-center gap-1.5">
            {#if micStatus === "not-determined"}
              <Button variant="secondary" size="sm" on:click={requestMic}>Запросить</Button>
            {:else}
              <Button
                variant="secondary"
                size="sm"
                on:click={() => window.protokolDesktop?.openMicrophoneSettings?.()}
              >
                Открыть настройки
              </Button>
            {/if}
          </div>
        {/if}
      </div>

      <div class="flex flex-wrap items-center justify-between gap-2 rounded border border-line/70 bg-surface px-3 py-2">
        <div class="flex items-center gap-2">
          <span class="h-2 w-2 rounded-full {axOk ? 'bg-accent' : 'bg-danger'}"></span>
          <span class="font-medium text-ink">Универсальный доступ (Accessibility)</span>
          <span class="text-ink-faint">{axOk ? "доступ выдан" : "нужен для Правый ⌘ и вставки ⌘V"}</span>
        </div>
        {#if !axOk}
          <Button
            variant="secondary"
            size="sm"
            on:click={() => window.protokolDesktop?.openAccessibilitySettings?.()}
          >
            Открыть настройки
          </Button>
        {/if}
      </div>
    </div>
  </div>
{/if}
