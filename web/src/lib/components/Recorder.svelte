<script lang="ts">
  import { t } from "../i18n";
  import { Button, Card, Checkbox, Progress, Select, TextField } from "@monos/ui";
  import { BookmarkPlus, Mic, Pause, Play, Square, X } from "lucide-svelte";
  import { onDestroy, onMount, afterUpdate } from "svelte";
  import type { MeetingNote } from "../../api";
  import { captionLines } from "../format";
  import { listMicrophones, type AudioDeviceOption, type RecorderLevels } from "../recorder";

  export let mode: "bar" | "controls" = "bar";
  export let seconds = 0;
  export let paused = false;
  export let mic = true;
  export let system = true;
  export let micDeviceId = "";
  export let diarizeMic = false;
  export let separate = true;
  export let speakersReady = true;
  export let levels: RecorderLevels = { mic: 0, system: 0 };
  export let notes: MeetingNote[] = [];
  export let liveTurns: Array<{ timeSec: number; speaker: string; text: string }> = [];
  export let disabled = false;
  export let onPauseToggle: () => void = () => {};
  export let onStop: () => void = () => {};
  export let onCancel: () => void = () => {};
  export let onStart: () => void = () => {};
  export let onAddNote: (text: string) => void = () => {};

  let noteDraft = "";
  let notesOpen = false;
  let liveOpen = true;
  let confirmCancel = false;
  let micOptions: AudioDeviceOption[] = [];

  // The captions grow downward inside a fixed-height list, and each new sentence
  // makes the list taller: without following the tail, the phrase a person is
  // speaking right now scrolls out of the panel. Following stops as soon as they
  // scroll up to reread something, so the view never fights the hand.
  let liveList: HTMLUListElement | null = null;
  let liveAtBottom = true;
  let liveSeen = 0;
  let liveOpenSeen = true;

  function trackLiveScroll(event: Event) {
    const list = event.currentTarget as HTMLUListElement;
    liveAtBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 48;
  }

  afterUpdate(() => {
    if (!liveList) return;
    const grew = liveTurns.length !== liveSeen || liveOpen !== liveOpenSeen;
    liveSeen = liveTurns.length;
    liveOpenSeen = liveOpen;
    if (!grew || !liveOpen) return;
    if (liveAtBottom) {
      liveList.scrollTop = liveList.scrollHeight;
    }
  });

  async function refreshDevices() {
    micOptions = await listMicrophones();
  }

  onMount(() => {
    if (mode !== "controls") return;
    void refreshDevices();
    navigator.mediaDevices?.addEventListener("devicechange", refreshDevices);
  });

  onDestroy(() => {
    if (mode === "controls") {
      navigator.mediaDevices?.removeEventListener("devicechange", refreshDevices);
    }
  });

  $: selectOptions = [
    { value: "", label: t('Микрофон по умолчанию') },
    ...micOptions.map((d) => ({ value: d.id, label: d.label })),
  ];

  function formatClock(sec: number): string {
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }

  function submitNote(text?: string) {
    const val = (text ?? noteDraft).trim();
    if (!val) return;
    onAddNote(val);
    if (!text) noteDraft = "";
  }

  function onNoteKey(event: KeyboardEvent) {
    if (event.key === "Enter") {
      event.preventDefault();
      submitNote();
    }
  }
</script>

{#if mode === "bar"}
  <Card padding="lg" class="no-print mb-6">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div class="flex items-center gap-3.5">
        <span
          aria-hidden="true"
          class={`inline-block h-3 w-3 rounded-full ${paused ? "bg-ink-muted" : "animate-pulse bg-danger"}`}
        />
        <div>
          <div class="text-xs uppercase tracking-wider text-ink-faint">
            {paused ? t('Запись на паузе') : t('Идёт запись встречи')}
          </div>
          <div class="text-2xl font-bold tabular-nums leading-tight text-ink">
            {formatClock(seconds)}
          </div>
        </div>
      </div>

      <div class="flex flex-wrap items-center gap-2">
        {#if confirmCancel}
          <span class="text-xs text-ink-soft">{t('Удалить запись?')}</span>
          <Button
            variant="danger"
            size="md"
            on:click={() => {
              confirmCancel = false;
              onCancel();
            }}
          >
            {t('Да, удалить')}
          </Button>
          <Button variant="secondary" size="md" on:click={() => (confirmCancel = false)}>{t('Нет')}</Button>
        {:else}
          <Button variant="secondary" size="md" on:click={() => (confirmCancel = true)}>
            <X class="h-3.5 w-3.5" />
            {t('Отмена')}
          </Button>
          <Button variant="secondary" size="md" on:click={() => (notesOpen = !notesOpen)}>
            <BookmarkPlus class="h-3.5 w-3.5" />
            {t('Пометка')}
          </Button>
          <Button variant="secondary" size="md" on:click={onPauseToggle}>
            {#if paused}
              <Play class="h-3.5 w-3.5" />
              {t('Продолжить')}
            {:else}
              <Pause class="h-3.5 w-3.5" />
              {t('Пауза')}
            {/if}
          </Button>
          <Button variant="primary" size="md" on:click={onStop}>
            <Square class="h-3.5 w-3.5 fill-current" />
            {t('Стоп и расшифровать')}
          </Button>
        {/if}
      </div>
    </div>

    <div class="mt-4 grid gap-4 border-t border-line pt-3 sm:grid-cols-2">
      {#if mic}
        <Progress value={Math.round(levels.mic * 100)} max={100} size="sm" label={t('Микрофон')} />
      {/if}
      {#if system}
        <Progress value={Math.round(levels.system * 100)} max={100} size="sm" label={t('Звук компьютера')} />
      {/if}
    </div>

    {#if notesOpen || notes.length > 0}
      <div class="mt-4 space-y-2 border-t border-line pt-3">
        {#if notesOpen}
          <div class="flex flex-wrap items-center gap-2">
            <div class="min-w-[14rem] flex-1">
              <TextField
                bind:value={noteDraft}
                variant="boxed"
                size="sm"
                placeholder={t('Пометка к текущей минуте (Enter)…')}
                on:keydown={onNoteKey}
              />
            </div>
            {#each ["Важно", "Задача", "Решение"] as tag (tag)}
              <Button variant="secondary" size="sm" on:click={() => submitNote(tag)}>
                {t(tag)}
              </Button>
            {/each}
          </div>
        {/if}
        {#if notes.length > 0}
          <ul class="flex flex-wrap gap-2 text-xs text-ink-soft">
            {#each notes as item, idx (idx)}
              <li class="rounded-md border border-line bg-canvas px-2 py-0.5 tabular-nums">
                <span class="font-semibold text-ink">{formatClock(item.timeSec)}</span> {item.text}
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    {/if}

    {#if liveTurns.length > 0}
      <div class="mt-4 space-y-2 border-t border-line pt-3">
        <div class="flex items-center justify-between gap-2">
          <button
            type="button"
            class="text-xs font-semibold uppercase tracking-wider text-ink-faint hover:text-ink"
            on:click={() => (liveOpen = !liveOpen)}
          >
            {liveOpen ? "▾" : "▸"} {t('Живая расшифровка ({count})', { count: liveTurns.length })}
          </button>
        </div>
        {#if liveOpen}
          <ul
            bind:this={liveList}
            on:scroll={trackLiveScroll}
            class="max-h-40 space-y-1.5 overflow-y-auto pr-1 text-xs leading-relaxed text-ink-soft"
          >
            {#each liveTurns as item, idx (idx)}
              <li class="flex gap-2">
                <span class="shrink-0 tabular-nums text-ink-faint">{formatClock(item.timeSec)}</span>
                <span class="shrink-0 font-semibold text-ink">{item.speaker}:</span>
                <span class="min-w-0 space-y-1 text-ink">
                  {#each captionLines(item.text) as line, lineIdx (lineIdx)}
                    <span class="block">{line}</span>
                  {/each}
                </span>
              </li>
            {/each}
          </ul>
        {/if}
      </div>
    {/if}
  </Card>
{:else}
  <div class="flex flex-col gap-4">
    <div class="flex flex-col gap-2.5 text-xs text-ink-soft">
      <label for="rec-mic" class="flex cursor-pointer items-center gap-2">
        <Checkbox id="rec-mic" bind:checked={mic} {disabled} ariaLabel={t('Микрофон (ваш голос)')} />
        <span>{t('Микрофон (ваш голос)')}</span>
      </label>
      {#if mic}
        <div class="pl-6 space-y-2">
          <Select
            placeholder={t('Микрофон по умолчанию')}
            size="sm"
            {disabled}
            bind:value={micDeviceId}
            options={selectOptions}
          />
          {#if speakersReady}
            {#if system}
              <label for="rec-diarize-mic" class="flex cursor-pointer items-center gap-2 text-ink-soft">
                <Checkbox
                  id="rec-diarize-mic"
                  bind:checked={diarizeMic}
                  {disabled}
                  ariaLabel={t('Несколько человек у микрофона')}
                />
                <span>{t('Несколько человек у микрофона')}</span>
              </label>
            {:else}
              <label for="rec-diarize-local" class="flex cursor-pointer items-center gap-2 text-ink-soft">
                <Checkbox
                  id="rec-diarize-local"
                  bind:checked={separate}
                  {disabled}
                  ariaLabel={t('Разделять говорящих')}
                />
                <span>{t('Разделять говорящих')}</span>
              </label>
            {/if}
          {/if}
        </div>
      {/if}
      <label for="rec-system" class="flex cursor-pointer items-center gap-2">
        <Checkbox id="rec-system" bind:checked={system} {disabled} ariaLabel={t('Звук компьютера (собеседники)')} />
        <span>{t('Звук компьютера (собеседники)')}</span>
      </label>
    </div>
    <div class="flex justify-end pt-1">
      <Button variant="primary" size="md" disabled={disabled || (!mic && !system)} on:click={onStart}>
        <Mic class="mr-1.5 inline h-4 w-4" />
        {t('Начать запись')}
      </Button>
    </div>
  </div>
{/if}
