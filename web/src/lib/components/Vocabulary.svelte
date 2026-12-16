<script lang="ts">
  import { t } from "../i18n";
  import { Button, Card, TextField } from "@monos/ui";
  import { Plus, X } from "@lucide/svelte";
  import { onMount } from "svelte";
  import { getSettings, saveSettings, type SettingsState } from "../../api";

  export let initialState: SettingsState | null = null;
  export let onSaved: (next: SettingsState) => void = () => {};

  let state: SettingsState | null = initialState;
  let terms: string[] = [...(initialState?.jargon ?? [])];
  let draft = "";
  let saving = false;
  let error = "";
  let status = "";

  $: locked = state?.policy?.lock_settings ?? false;

  onMount(async () => {
    try {
      const loaded = await getSettings();
      state = loaded;
      terms = [...(loaded.jargon ?? [])];
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
  });

  async function persist(nextTerms: string[]) {
    saving = true;
    error = "";
    status = "";
    try {
      const current = state ?? (await getSettings());
      const res = await saveSettings(
        "",
        current.model,
        current.base_url,
        current.preset,
        current.extra,
        null,
        null,
        null,
        nextTerms,
      );
      state = res.settings;
      terms = [...(res.settings.jargon ?? nextTerms)];
      onSaved(res.settings);
      status = t('Словарь сохранён');
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      saving = false;
    }
  }

  async function addTerms() {
    const incoming = draft
      .split(/[,\n]/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (incoming.length === 0) return;
    const seen = new Set(terms.map((t) => t.toLowerCase()));
    const next = [...terms];
    for (const item of incoming) {
      if (!seen.has(item.toLowerCase())) {
        seen.add(item.toLowerCase());
        next.push(item);
      }
    }
    draft = "";
    await persist(next);
  }

  async function removeTerm(index: number) {
    const next = terms.filter((_, i) => i !== index);
    await persist(next);
  }
</script>

<div class="space-y-5">
  <Card padding="lg" class="space-y-4">
    <form
      class="flex flex-col gap-2 sm:flex-row sm:items-end"
      on:submit|preventDefault={() => void addTerms()}
    >
      <div class="min-w-0 flex-1">
        <TextField
          label={t('Добавить термин или имя')}
          bind:value={draft}
          placeholder={t('Protokol, GigaAM, Иван Петров, СБП')}
          disabled={locked || saving}
        />
      </div>
      <Button type="submit" variant="primary" size="md" disabled={locked || saving || !draft.trim()} loading={saving}>
        <Plus class="mr-1 inline h-4 w-4" />
        {t('Добавить')}
      </Button>
    </form>

    <p class="text-xs text-ink-soft">
      {t('Можно ввести несколько значений через запятую или с новой строки. Словарь помогает модели писать названия продуктов, аббревиатуры и имена коллег без искажений.')}
    </p>

    {#if error}
      <p class="text-xs text-danger">{error}</p>
    {:else if status}
      <p class="text-xs text-accent-text">{status}</p>
    {/if}
  </Card>

  <Card padding="lg">
    <div class="mb-3 flex items-center justify-between">
      <h3 class="text-[15px] font-semibold text-ink">{t('Сохранённые термины')}</h3>
      <span class="text-xs tabular-nums text-ink-faint">{terms.length}</span>
    </div>

    {#if terms.length === 0}
      <p class="text-sm text-ink-soft">
        {t('Словарь пока пуст. Добавьте специфические термины или имена участников, чтобы выжимки были точнее.')}
      </p>
    {:else}
      <div class="flex flex-wrap gap-2">
        {#each terms as term, i (term)}
          <span
            class="inline-flex max-w-full items-center gap-1.5 rounded-full border border-line bg-canvas px-3 py-1 text-xs text-ink"
          >
            <span class="min-w-0 break-words">{term}</span>
            {#if !locked}
              <button
                type="button"
                class="shrink-0 rounded-full p-0.5 text-ink-faint transition-colors hover:bg-surface-2 hover:text-ink"
                aria-label={t('Удалить {term}', { term })}
                disabled={saving}
                on:click={() => void removeTerm(i)}
              >
                <X class="h-3 w-3" />
              </button>
            {/if}
          </span>
        {/each}
      </div>
    {/if}
  </Card>
</div>
