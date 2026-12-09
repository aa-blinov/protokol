<script lang="ts">
  import { t } from "../i18n";
  import { Badge } from "@monos/ui";
  import { ShieldAlert, ShieldCheck } from "@lucide/svelte";
  import type { SettingsState } from "../../api";
  import { privacyMode, privacyTone } from "../privacy";

  export let settings: SettingsState | null = null;
  /** Opens the explanation; the badge is a claim, and a claim should lead to its terms. */
  export let onExplain: (() => void) | null = null;

  $: mode = privacyMode(settings);
  $: tone = privacyTone(mode);
  // Each sentence says what is true in that state and nothing more: the safe default
  // does not promise that nothing ever leaves (a summary does), only that names do not.
  $: label =
    mode === "local-masked"
      ? t('Распознавание на этом компьютере, имена скрываются перед отправкой')
      : mode === "remote-stt"
        ? t('Запись распознаётся во внешнем сервисе')
        : mode === "unmasked"
          ? t('Маскирование выключено: имена уйдут в модель')
          : mode === "remote-stt-unmasked"
            ? t('Запись уходит наружу, маскирование выключено')
            : "";
</script>

{#if label}
  <div class="privacy-badge inline-flex max-w-full items-center gap-2" data-privacy={mode}>
    <Badge {tone} class="normal-case tracking-normal">
      {#if mode === "local-masked"}
        <ShieldCheck class="mr-1 inline h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {:else}
        <ShieldAlert class="mr-1 inline h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {/if}
      <span class="whitespace-normal">{label}</span>
    </Badge>
    {#if onExplain}
      <button
        type="button"
        class="no-print inline-flex min-h-7 items-center rounded-ui px-1.5 text-xs text-ink-soft underline decoration-ink-faint underline-offset-2 hover:text-ink"
        on:click={onExplain}
      >
        {t('Подробнее')}
      </button>
    {/if}
  </div>
{/if}
