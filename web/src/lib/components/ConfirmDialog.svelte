<script lang="ts">
  import { t } from "../i18n";
  import { Button } from "@monos/ui";
  import { onDestroy, tick } from "svelte";
  import { rememberFocus } from "../a11y";

  /** A question that has to be answered before an unsafe setting takes effect.
   *
   *  Its own element rather than the kit's Modal, because the three behaviours that matter
   *  here are the ones this file has to guarantee: Escape closes this layer and nothing
   *  behind it, Tab stays inside, and the keyboard goes back to the control that asked. */
  export let open = false;
  export let title = "";
  export let confirmLabel = t('Подтвердить');
  export let cancelLabel = t('Отмена');
  /** `danger` for the choices that send data out. */
  export let tone: "danger" | "primary" = "danger";
  export let onConfirm: () => void = () => {};
  export let onCancel: () => void = () => {};

  let panel: HTMLDivElement | null = null;
  let restore: (() => void) | null = null;
  const titleId = `confirm-title-${Math.random().toString(36).slice(2, 8)}`;
  const bodyId = `${titleId}-body`;

  $: if (open) void opened();
  $: if (!open && restore) closed();

  async function opened() {
    if (!restore) restore = rememberFocus();
    await tick();
    // The safe answer gets the keyboard first: Return on a dialog that just appeared
    // should not be the thing that sends a recording out of the machine.
    panel?.querySelector<HTMLElement>("[data-cancel] button, button[data-cancel]")?.focus();
    if (panel && !panel.contains(document.activeElement)) panel.focus();
  }

  function closed() {
    const back = restore;
    restore = null;
    back?.();
  }

  function cancel() {
    onCancel();
  }

  function onKey(event: KeyboardEvent) {
    if (!open) return;
    if (event.key === "Escape") {
      // Consumed here, so the window-level handler does not also close Settings.
      event.preventDefault();
      event.stopPropagation();
      cancel();
      return;
    }
    if (event.key === "Tab" && panel) {
      const focusable = Array.from(
        panel.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'),
      );
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
  }

  onDestroy(() => {
    if (restore) closed();
  });
</script>

<svelte:window on:keydown|capture={onKey} />

{#if open}
  <div class="confirm-backdrop fixed inset-0 z-[60] flex items-center justify-center bg-black/50 p-4">
    <div
      bind:this={panel}
      role="alertdialog"
      aria-modal="true"
      aria-labelledby={titleId}
      aria-describedby={bodyId}
      tabindex="-1"
      class="w-full max-w-md space-y-4 rounded-lg border border-line bg-surface p-5 text-ink shadow-xl outline-none"
    >
      <h2 id={titleId} class="text-base font-bold text-ink">{title}</h2>
      <div id={bodyId} class="space-y-2 text-sm leading-relaxed text-ink-soft">
        <slot />
      </div>
      <div class="flex flex-wrap justify-end gap-2 pt-1">
        <span data-cancel>
          <Button variant="secondary" size="md" on:click={cancel}>{cancelLabel}</Button>
        </span>
        <Button variant={tone === "danger" ? "danger" : "primary"} size="md" on:click={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
    </div>
  </div>
{/if}
