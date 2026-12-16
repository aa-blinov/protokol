<script lang="ts">
  import { t } from "../i18n";
  import { IconButton, SearchField } from "@monos/ui";
  import { ChevronDown, ChevronUp } from "@lucide/svelte";
  import { afterUpdate } from "svelte";
  import type { AnalysisResult } from "../../api";
  import { clock, speakerIdentity, speakerLabel } from "../format";
  import { MAX_HITS, type Hit } from "../highlight";
  import Highlight from "./Highlight.svelte";

  export let analysis: AnalysisResult;
  export let query = "";
  export let hits: Hit[] = [];
  export let cursor = 0;
  export let showSearch = false;
  export let onStep: (direction: 1 | -1) => void = () => {};
  export let onSeek: ((seconds: number) => void) | null = null;
  export let onRenameSpeaker: ((oldLabel: string, newLabel: string) => void) | null = null;
  // A correction the person knows is right: recognition gets names and numbers
  // wrong, and the one reading the transcript is the one who was in the room.
  // Returns whether the API took it: the editor stays open until it answers, so a
  // failure does not swallow what was typed.
  export let onEditTurn: ((index: number, text: string) => Promise<boolean>) | null = null;
  /** A correction is on its way to the API; a second one would race the first. */
  export let turnEditBusy = false;
  export let suggestedSpeakers: string[] = [];
  export let currentTime = -1;

  let editingSpeaker: string | null = null;
  let speakerDraft = "";
  let editingTurn: number | null = null;
  let turnDraft = "";
  let savingTurn = false;
  let turnFailed = false;

  function startTurnEdit(index: number, text: string) {
    if (!onEditTurn || savingTurn) return;
    editingTurn = index;
    turnDraft = text;
    turnFailed = false;
  }

  /** Closes the editor only after the API answered.
   *
   *  It used to close first and send afterwards: the text vanished from the screen
   *  while the masking ran, a failure left no way back to the words, and the same
   *  turn could be edited twice at once with the later answer winning at random. */
  async function commitTurnEdit(index: number, before: string) {
    const next = turnDraft.trim();
    if (savingTurn) return;
    if (!next || next === before.trim()) {
      editingTurn = null;
      return;
    }
    savingTurn = true;
    turnFailed = false;
    try {
      const ok = (await onEditTurn?.(index, next)) ?? false;
      if (ok) editingTurn = null;
      else turnFailed = true;
    } finally {
      savingTurn = false;
    }
  }

  function startSpeakerEdit(label: string) {
    if (!onRenameSpeaker) return;
    editingSpeaker = label;
    speakerDraft = label;
  }

  function commitSpeakerEdit(oldLabel: string) {
    const next = speakerDraft.trim();
    editingSpeaker = null;
    if (next && next !== oldLabel) {
      onRenameSpeaker?.(oldLabel, next);
    }
  }

  let root: HTMLDivElement | null = null;

  afterUpdate(() => {
    if (!hits.length || !root) return;
    const node = root.querySelector(`[data-hit="${cursor}"]`);
    node?.scrollIntoView({ block: "center", behavior: "auto" });
  });

  function onSearchKeydown(event: KeyboardEvent) {
    if (event.key === "Enter" && hits.length) {
      onStep(event.shiftKey ? -1 : 1);
    }
  }
</script>

{#if showSearch}
  <!-- keydown вешаем на обёртку, а не на сам SearchField: набор не пробрасывает
       наружу событие поля, поэтому Enter в поиске раньше ничего не делал, хотя
       кнопки «Предыдущее/Следующее совпадение» рядом работали. keydown
       всплывает от input к этой строке. -->
  <!-- svelte-ignore a11y-no-noninteractive-element-interactions -->
  <div class="flex flex-wrap items-center gap-2" role="search" aria-label={t('Поиск по расшифровке')} on:keydown={onSearchKeydown}>
    <div class="min-w-[12rem] flex-1">
      <SearchField
        bind:value={query}
        placeholder={t('Поиск по расшифровке')}
        label={t('Поиск по расшифровке')}
        clearLabel={t('Очистить поиск')}
      />
    </div>
    {#if query}
      <div class="flex items-center gap-1">
        <span class="tabular-nums text-xs text-ink-soft">
          {hits.length ? t('{current} из {total}', { current: cursor + 1, total: hits.length }) : t('не найдено')}
        </span>
        <IconButton
          label={t('Предыдущее совпадение')}
          size="sm"
          disabled={!hits.length}
          on:click={() => onStep(-1)}
        >
          <ChevronUp class="h-4 w-4" />
        </IconButton>
        <IconButton
          label={t('Следующее совпадение')}
          size="sm"
          disabled={!hits.length}
          on:click={() => onStep(1)}
        >
          <ChevronDown class="h-4 w-4" />
        </IconButton>
      </div>
    {/if}
  </div>
{:else}
  <div bind:this={root}>
    {#if query && hits.length >= MAX_HITS}
      <p class="mb-3 text-xs text-ink-soft">
        {t('Показаны первые {count} совпадений. Дополните запрос, чтобы сузить поиск.', { count: MAX_HITS })}
      </p>
    {/if}
    {#if analysis.segments.length === 0}
      <div class="max-w-[68ch] text-sm leading-relaxed text-ink">
        <Highlight text={analysis.transcript} entities={analysis.entities} {hits} current={cursor} />
      </div>
    {:else}
      <ul class="space-y-3">
        {#each analysis.segments as segment, index (index)}
          {@const from = segment.offset}
          {@const to = segment.offset + segment.text.length}
          {@const inside = hits
            .map((hit, pos) => ({ ...hit, index: pos }))
            .filter((hit) => hit.start >= from && hit.end <= to)
            .map((hit) => ({ start: hit.start - from, end: hit.end - from, index: hit.index }))}
          {@const segEntities = analysis.entities
            .filter((ent) => ent.start >= from && ent.end <= to)
            .map((ent) => ({ ...ent, start: ent.start - from, end: ent.end - from }))}
          {@const isActive = currentTime >= 0 && currentTime >= segment.start && currentTime <= segment.end}
          <li class={`grid grid-cols-[76px_1fr] gap-2 rounded-md px-1.5 py-0.5 transition-colors sm:grid-cols-[96px_1fr] sm:gap-3 ${isActive ? "bg-surface/70" : ""}`}>
            <div class="pt-0.5 leading-tight">
              {#if onRenameSpeaker && editingSpeaker === speakerIdentity(segment)}
                <div class="space-y-1">
                  <input
                    type="text"
                    class="w-full rounded border border-line bg-canvas px-1 py-0.5 text-xs font-semibold text-ink focus:outline-none"
                    bind:value={speakerDraft}
                    on:blur={() => commitSpeakerEdit(speakerIdentity(segment))}
                    on:keydown={(e) => {
                      if (e.key === "Enter") commitSpeakerEdit(speakerIdentity(segment));
                      if (e.key === "Escape") editingSpeaker = null;
                    }}
                  />
                  {#if suggestedSpeakers.length > 0}
                    <div class="flex flex-wrap gap-1">
                      {#each suggestedSpeakers as name (name)}
                        <button
                          type="button"
                          class="inline-flex min-h-7 items-center rounded border border-line bg-surface px-1.5 text-[11px] text-ink-soft hover:text-ink"
                          on:mousedown|preventDefault={() => {
                            speakerDraft = name;
                            commitSpeakerEdit(speakerIdentity(segment));
                          }}
                        >
                          {name}
                        </button>
                      {/each}
                    </div>
                  {/if}
                </div>
              {:else if onRenameSpeaker}
                <button
                  type="button"
                  data-print-keep
                  title={t('Переименовать спикера')}
                  class={`inline-flex min-h-7 items-center text-left text-xs font-semibold hover:underline ${segment.label === "Вы" ? "text-accent-text" : "text-ink-soft"}`}
                  on:click={() => startSpeakerEdit(speakerIdentity(segment))}
                >
                  {speakerLabel(segment.label, segment.speaker)}
                </button>
              {:else}
                <div class={`text-xs font-semibold ${segment.label === "Вы" ? "text-accent-text" : "text-ink-soft"}`}>
                  {speakerLabel(segment.label, segment.speaker)}
                </div>
              {/if}
              {#if onSeek}
                <button
                  type="button"
                  data-print-keep
                  title={t('Перемотать к этой реплике')}
                  aria-label={t('Перемотать к {time}, {speaker}', {
                    time: clock(segment.start),
                    speaker: speakerLabel(segment.label, segment.speaker),
                  })}
                  class={`mt-0.5 inline-flex min-h-7 items-center text-xs tabular-nums transition-colors hover:text-accent-text hover:underline ${isActive ? "font-semibold text-accent-text" : "text-ink-faint"}`}
                  on:click={() => onSeek?.(segment.start)}
                >
                  {clock(segment.start)}
                </button>
              {:else}
                <div class="mt-0.5 text-xs tabular-nums text-ink-faint">
                  {clock(segment.start)}
                </div>
              {/if}
            </div>
            <div class="max-w-[68ch] text-sm leading-relaxed text-ink">
              {#if editingTurn === index}
                <div class="space-y-1">
                  <textarea
                    class="w-full rounded border border-line bg-canvas px-2 py-1 text-sm leading-relaxed text-ink focus:border-accent focus:outline-none disabled:opacity-70"
                    rows="3"
                    bind:value={turnDraft}
                    disabled={savingTurn}
                    on:keydown={(e) => {
                      if (e.key === "Escape" && !savingTurn) editingTurn = null;
                      if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) void commitTurnEdit(index, segment.text);
                    }}
                  ></textarea>
                  <div class="flex flex-wrap items-center gap-2 text-[11px] text-ink-faint">
                    <button
                      type="button"
                      class="rounded border border-line bg-surface px-2 py-0.5 text-ink hover:border-accent/50 disabled:cursor-not-allowed disabled:opacity-50"
                      disabled={savingTurn}
                      on:click={() => void commitTurnEdit(index, segment.text)}
                    >
                      {savingTurn ? t('Сохраняем…') : t('Сохранить правку')}
                    </button>
                    <button
                      type="button"
                      class="hover:text-ink disabled:cursor-not-allowed disabled:opacity-50"
                      disabled={savingTurn}
                      on:click={() => (editingTurn = null)}
                    >
                      {t('Отмена')}
                    </button>
                    <span>
                      {#if savingTurn}
                        {t('Заново обезличиваем текст — это несколько секунд.')}
                      {:else}
                        {t('⌘↵ — сохранить, Esc — отмена. Текст заново обезличивается.')}
                      {/if}
                    </span>
                  </div>
                  {#if turnFailed}
                    <p class="text-[11px] text-danger">
                      {t('Правка не сохранилась. Текст остался в поле — попробуйте ещё раз.')}
                    </p>
                  {/if}
                </div>
              {:else}
                <div class="flex items-start gap-2">
                  <div class="min-w-0 flex-1">
                    <Highlight text={segment.text} entities={segEntities} hits={inside} current={cursor} />
                  </div>
                  {#if onEditTurn}
                    <button
                      type="button"
                      title={turnEditBusy ? t('Дождитесь, пока сохранится предыдущая правка') : t('Поправить реплику')}
                      aria-label={t('Поправить реплику')}
                      class="no-print inline-flex min-h-7 shrink-0 items-center rounded px-1.5 text-xs text-ink-faint hover:text-ink disabled:cursor-not-allowed disabled:opacity-40"
                      disabled={turnEditBusy}
                      on:click={() => startTurnEdit(index, segment.text)}
                    >
                      {t('править')}
                    </button>
                  {/if}
                </div>
              {/if}
            </div>
          </li>
        {/each}
      </ul>
    {/if}
  </div>
{/if}
