<script lang="ts">
  import { t } from "../i18n";
  import { IconButton } from "@monos/ui";
  import { Pause, Play, Volume2, VolumeX } from "@lucide/svelte";
  import { clock } from "../format";

  export let src = "";
  export let durationHint = 0;
  export let onTimeUpdate: (time: number, playing: boolean) => void = () => {};
  export let onError: () => void = () => {};

  let audioEl: HTMLAudioElement | null = null;
  let playing = false;
  let muted = false;
  let currentTime = 0;
  let duration = 0;
  let rateIndex = 0;
  const RATES = [1, 1.25, 1.5, 2];

  $: effectiveDuration = Number.isFinite(duration) && duration > 0 ? duration : durationHint;
  $: progressPct =
    effectiveDuration > 0 ? Math.min(100, Math.max(0, (currentTime / effectiveDuration) * 100)) : 0;

  export function seekTo(seconds: number) {
    if (!audioEl) return;
    audioEl.currentTime = Math.max(0, seconds);
    currentTime = audioEl.currentTime;
    void audioEl.play().catch(() => {});
  }

  function togglePlay() {
    if (!audioEl) return;
    if (audioEl.paused) {
      void audioEl.play().catch(() => {});
    } else {
      audioEl.pause();
    }
  }

  function toggleMute() {
    if (!audioEl) return;
    audioEl.muted = !audioEl.muted;
    muted = audioEl.muted;
  }

  function cycleRate() {
    rateIndex = (rateIndex + 1) % RATES.length;
    if (audioEl) audioEl.playbackRate = RATES[rateIndex];
  }

  function onSeekInput(event: Event) {
    const val = Number((event.currentTarget as HTMLInputElement).value);
    if (!audioEl || !Number.isFinite(val)) return;
    audioEl.currentTime = val;
    currentTime = val;
    onTimeUpdate(currentTime, playing);
  }
</script>

<div class="flex items-center gap-3 rounded-ui border border-line bg-surface px-3 py-2">
  <audio
    bind:this={audioEl}
    {src}
    preload="metadata"
    class="hidden"
    on:loadedmetadata={() => {
      if (audioEl && Number.isFinite(audioEl.duration)) duration = audioEl.duration;
    }}
    on:play={() => {
      playing = true;
      onTimeUpdate(currentTime, true);
    }}
    on:pause={() => {
      playing = false;
      onTimeUpdate(currentTime, false);
    }}
    on:ended={() => {
      playing = false;
      currentTime = 0;
      onTimeUpdate(-1, false);
    }}
    on:timeupdate={() => {
      if (!audioEl) return;
      currentTime = audioEl.currentTime;
      onTimeUpdate(currentTime, playing);
    }}
    on:error={onError}
  ></audio>

  <IconButton
    label={playing ? t('Пауза') : t('Воспроизвести')}
    size="sm"
    on:click={togglePlay}
  >
    {#if playing}
      <Pause class="h-4 w-4" />
    {:else}
      <Play class="h-4 w-4" />
    {/if}
  </IconButton>

  <span class="shrink-0 tabular-nums text-xs text-ink-soft">
    {clock(currentTime)} / {clock(effectiveDuration)}
  </span>

  <input
    type="range"
    aria-label={t('Позиция воспроизведения')}
    min={0}
    max={Math.max(0.1, effectiveDuration)}
    step={0.1}
    value={currentTime}
    style="--fill: {progressPct}%"
    class="player-range min-w-0 flex-1"
    on:input={onSeekInput}
  />

  <button
    type="button"
    title={t('Скорость воспроизведения')}
    aria-label={t('Скорость воспроизведения {rate}×, нажмите, чтобы сменить', { rate: RATES[rateIndex] })}
    class="inline-flex min-h-7 shrink-0 items-center rounded-ui px-1.5 tabular-nums text-xs font-medium text-ink-soft transition-colors hover:bg-canvas hover:text-ink"
    on:click={cycleRate}
  >
    {RATES[rateIndex]}×
  </button>

  <IconButton
    label={muted ? t('Включить звук') : t('Выключить звук')}
    size="sm"
    bare
    class="!h-7 !w-7"
    on:click={toggleMute}
  >
    {#if muted}
      <VolumeX class="h-4 w-4" />
    {:else}
      <Volume2 class="h-4 w-4" />
    {/if}
  </IconButton>
</div>

<style>
  .player-range {
    -webkit-appearance: none;
    appearance: none;
    height: 4px;
    border-radius: 9999px;
    background: linear-gradient(
      to right,
      var(--text-primary) 0%,
      var(--text-primary) var(--fill, 0%),
      var(--border-default) var(--fill, 0%),
      var(--border-default) 100%
    );
    cursor: pointer;
  }

  .player-range::-webkit-slider-thumb {
    -webkit-appearance: none;
    appearance: none;
    width: 12px;
    height: 12px;
    border-radius: 9999px;
    background: var(--text-primary);
    border: 2px solid var(--bg-surface);
    cursor: pointer;
  }

  .player-range::-moz-range-thumb {
    width: 12px;
    height: 12px;
    border-radius: 9999px;
    background: var(--text-primary);
    border: 2px solid var(--bg-surface);
    cursor: pointer;
  }
</style>
