<script lang="ts">
  import { Badge, Button, Card, Checkbox, EmptyState, FilterChip, IconButton, Select, TextArea } from "@monos/ui";
  import { Mic, Trash2 } from "lucide-svelte";
  import { onDestroy, onMount } from "svelte";
  import {
    clearDictations,
    deleteDictation,
    getDictations,
    getSettings,
    saveSettings,
    type DictationItem,
    type SettingsState,
  } from "../../api";
  import { humanDuration } from "../../lib/format";

  export let initialState: SettingsState | null = null;
  export let onSaved: (next: SettingsState) => void = () => {};

  let state: SettingsState | null = initialState;
  let hotkey = initialState?.dictation_hotkey ?? "RightCmd";
  let mode = initialState?.dictation_mode ?? "hold";
  let preset = initialState?.dictation_preset ?? "none";
  let sound = initialState?.dictation_sound ?? "soft";
  let micId = initialState?.dictation_mic_id ?? "";
  let customPrompt = initialState?.dictation_custom_prompt ?? "";
  let autoPaste = initialState?.dictation_auto_paste ?? true;

  let recordingHotkey = false;
  let hotkeyWarning = "";
  let saving = false;
  let status = "";
  let error = "";

  let micDevices: { value: string; label: string }[] = [{ value: "", label: "Системный микрофон по умолчанию" }];
  let micTesting = false;
  let micLevel = 0;
  let micStream: MediaStream | null = null;
  let micCtx: AudioContext | null = null;
  let micTimer: ReturnType<typeof setInterval> | null = null;

  let dictations: DictationItem[] = [];
  let unsubUpdated: (() => void) | undefined;

  const HOTKEYS = [
    { value: "RightCmd", keys: ["Правый ⌘"], hint: "по умолчанию" },
    { value: "CommandOrControl+Shift+Space", keys: ["⌘", "⇧", "Space"], hint: "" },
    { value: "Alt+Space", keys: ["⌥", "Space"], hint: "" },
    { value: "CommandOrControl+Shift+D", keys: ["⌘", "⇧", "D"], hint: "" },
  ];

  const MODES: { value: "hold" | "toggle" | "silence"; label: string; desc: string }[] = [
    { value: "hold", label: "По удержанию", desc: "Держите клавишу — отпустили, текст вставился" },
    { value: "toggle", label: "Переключатель", desc: "Нажали старт — сказали — нажали стоп" },
    { value: "silence", label: "Автостоп по паузе", desc: "Останавливается сам через 1,6 с тишины" },
  ];

  const SOUNDS = [
    { value: "soft", label: "Мягкий сигнал" },
    { value: "click", label: "Чёткий клик" },
    { value: "none", label: "Без звука" },
  ];

  const PRESETS = [
    { value: "none", label: "Без обработки (как сказано)" },
    { value: "clean", label: "Исправить пунктуацию и опечатки (LLM)" },
    { value: "message", label: "Оформить сообщением (LLM)" },
    { value: "task", label: "Оформить задачей (LLM)" },
    { value: "custom", label: "Свой промпт (LLM)" },
  ];

  const RESERVED_HOTKEYS = new Set([
    "CommandOrControl+C",
    "CommandOrControl+V",
    "CommandOrControl+X",
    "CommandOrControl+A",
    "CommandOrControl+Z",
    "CommandOrControl+Q",
    "CommandOrControl+W",
    "CommandOrControl+Space",
  ]);

  $: locked = state?.policy?.lock_settings ?? false;

  function hotkeyParts(acc: string): string[] {
    if (acc === "RightCmd") return ["Правый ⌘"];
    if (acc === "RightOption") return ["Правый ⌥"];
    return acc.split("+").map((p) => {
      const low = p.trim().toLowerCase();
      if (low === "commandorcontrol" || low === "command" || low === "cmd") return "⌘";
      if (low === "shift") return "⇧";
      if (low === "alt" || low === "option") return "⌥";
      if (low === "control" || low === "ctrl") return "⌃";
      if (low === "space") return "Space";
      return p.trim().toUpperCase();
    });
  }

  function onCaptureHotkey(event: KeyboardEvent) {
    if (!recordingHotkey) return;
    event.preventDefault();
    event.stopPropagation();
    if (event.key === "Escape") {
      recordingHotkey = false;
      return;
    }
    if (["Meta", "Shift", "Alt", "Control"].includes(event.key)) return;
    const mods: string[] = [];
    if (event.metaKey) mods.push("CommandOrControl");
    if (event.ctrlKey) mods.push("Control");
    if (event.altKey) mods.push("Alt");
    if (event.shiftKey) mods.push("Shift");
    if (mods.length === 0) {
      hotkeyWarning = "Добавьте модификатор (⌘, ⌥, ⌃ или ⇧).";
      return;
    }
    const keyName = event.code.startsWith("Key")
      ? event.code.slice(3).toUpperCase()
      : event.code.startsWith("Digit")
        ? event.code.slice(5)
        : event.key === " " || event.code === "Space"
          ? "Space"
          : event.key.length === 1
            ? event.key.toUpperCase()
            : event.key;
    const acc = `${mods.join("+")}+${keyName}`;
    hotkeyWarning = RESERVED_HOTKEYS.has(acc) ? `Сочетание ${hotkeyParts(acc).join(" ")} занято системой.` : "";
    if (!RESERVED_HOTKEYS.has(acc)) {
      hotkey = acc;
      recordingHotkey = false;
    }
  }

  async function refreshMics() {
    if (!navigator.mediaDevices?.enumerateDevices) return;
    const devs = await navigator.mediaDevices.enumerateDevices().catch(() => []);
    const inputs = devs.filter((d) => d.kind === "audioinput");
    micDevices = [
      { value: "", label: "Системный микрофон по умолчанию" },
      ...inputs.map((d, idx) => ({ value: d.deviceId, label: d.label || `Микрофон ${idx + 1}` })),
    ];
  }

  function stopMicTest() {
    micTesting = false;
    micLevel = 0;
    if (micTimer) {
      clearInterval(micTimer);
      micTimer = null;
    }
    if (micCtx) {
      void micCtx.close().catch(() => {});
      micCtx = null;
    }
    if (micStream) {
      for (const t of micStream.getTracks()) t.stop();
      micStream = null;
    }
  }

  async function toggleMicTest() {
    if (micTesting) {
      stopMicTest();
      return;
    }
    try {
      micStream = await navigator.mediaDevices.getUserMedia(
        micId ? { audio: { deviceId: { exact: micId } } } : { audio: true },
      );
      await refreshMics();
      micCtx = new AudioContext();
      const src = micCtx.createMediaStreamSource(micStream);
      const analyser = micCtx.createAnalyser();
      analyser.fftSize = 512;
      src.connect(analyser);
      const buf = new Uint8Array(analyser.fftSize);
      micTesting = true;
      micTimer = setInterval(() => {
        analyser.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i += 1) {
          const v = (buf[i] - 128) / 128;
          sum += v * v;
        }
        micLevel = Math.min(100, Math.round(Math.sqrt(sum / buf.length) * 350));
      }, 70);
    } catch {
      stopMicTest();
    }
  }

  async function refreshHistory() {
    dictations = await getDictations().catch(() => []);
  }

  async function save() {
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
        null,
        null,
        hotkey,
        autoPaste,
        mode,
        preset,
        null,
        sound,
        micId,
        customPrompt,
      );
      state = res.settings;
      onSaved(res.settings);
      window.protokolDesktop?.setDictationConfig?.({
        hotkey,
        mode,
        autoPaste,
      });
      status = "Настройки диктовки сохранены";
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    } finally {
      saving = false;
    }
  }

  onMount(async () => {
    void refreshHistory();
    void refreshMics();
    unsubUpdated = window.protokolDesktop?.onDictationUpdated?.(() => void refreshHistory());
    try {
      const loaded = await getSettings();
      state = loaded;
      hotkey = loaded.dictation_hotkey ?? "RightCmd";
      mode = loaded.dictation_mode ?? "hold";
      preset = loaded.dictation_preset ?? "none";
      sound = loaded.dictation_sound ?? "soft";
      micId = loaded.dictation_mic_id ?? "";
      customPrompt = loaded.dictation_custom_prompt ?? "";
      autoPaste = loaded.dictation_auto_paste ?? true;
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
    }
  });

  onDestroy(() => {
    stopMicTest();
    unsubUpdated?.();
  });
</script>

<svelte:window on:keydown={onCaptureHotkey} />

<div class="space-y-6">
  <Card padding="lg" class="space-y-5">
    <div class="space-y-2">
      <div class="text-xs font-semibold uppercase tracking-wider text-ink-faint">Горячая клавиша</div>
      <div class="flex flex-wrap gap-2">
        {#each HOTKEYS as hk (hk.value)}
          {@const active = hotkey === hk.value}
          <button
            type="button"
            disabled={locked}
            on:click={() => {
              recordingHotkey = false;
              hotkeyWarning = "";
              hotkey = hk.value;
            }}
            class="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs transition-colors {active
              ? 'border-accent bg-surface-2 text-ink'
              : 'border-line bg-bg text-ink-soft hover:border-ink-faint hover:text-ink'}"
          >
            <span class="inline-flex items-center gap-1">
              {#each hk.keys as k (k)}
                <kbd class="inline-flex min-h-6 items-center rounded border border-line bg-surface px-1.5 text-[11px] font-medium text-ink">
                  {k}
                </kbd>
              {/each}
            </span>
            {#if hk.hint}
              <span class="pl-1 text-[11px] text-ink-faint">{hk.hint}</span>
            {/if}
          </button>
        {/each}
        {#if !HOTKEYS.some((h) => h.value === hotkey)}
          <span class="inline-flex items-center gap-1 rounded-md border border-accent bg-surface-2 px-2.5 py-1.5 text-xs text-ink">
            {#each hotkeyParts(hotkey) as k (k)}
              <kbd class="inline-flex min-h-6 items-center rounded border border-line bg-surface px-1.5 text-[11px] font-medium text-ink">
                {k}
              </kbd>
            {/each}
          </span>
        {/if}
        <Button
          variant={recordingHotkey ? "primary" : "secondary"}
          size="sm"
          disabled={locked}
          on:click={() => {
            hotkeyWarning = "";
            recordingHotkey = !recordingHotkey;
          }}
        >
          {recordingHotkey ? "Нажмите клавиши… (Esc отмена)" : "Записать свою…"}
        </Button>
      </div>
      {#if hotkeyWarning}
        <p class="text-xs text-warning">{hotkeyWarning}</p>
      {/if}
    </div>

    <div class="space-y-2">
      <div class="text-xs font-semibold uppercase tracking-wider text-ink-faint">Режим работы</div>
      <div class="grid gap-2 sm:grid-cols-3">
        {#each MODES as item (item.value)}
          {@const active = mode === item.value}
          <button
            type="button"
            disabled={locked}
            on:click={() => (mode = item.value)}
            class="rounded-md border p-3 text-left transition-colors {active
              ? 'border-accent bg-surface-2 text-ink'
              : 'border-line bg-bg text-ink-soft hover:border-ink-faint hover:text-ink'}"
          >
            <div class="text-sm font-semibold text-ink">{item.label}</div>
            <div class="mt-0.5 text-xs text-ink-soft">{item.desc}</div>
          </button>
        {/each}
      </div>
    </div>

    <div class="grid gap-4 sm:grid-cols-2">
      <Select label="Звуковой отклик" bind:value={sound} options={SOUNDS} disabled={locked} />
      <Select label="Обработка текста (LLM)" bind:value={preset} options={PRESETS} disabled={locked} />
    </div>

    {#if preset === "custom"}
      <TextArea
        label="Свой промпт постобработки"
        bind:value={customPrompt}
        rows={2}
        placeholder="Например: перепиши в деловом стиле и исправь опечатки."
        disabled={locked}
      />
    {/if}

    <div class="space-y-2">
      <div class="flex flex-col gap-2 sm:flex-row sm:items-end">
        <div class="min-w-0 flex-1">
          <Select label="Микрофон" bind:value={micId} options={micDevices} disabled={locked} />
        </div>
        <Button variant="secondary" size="sm" on:click={() => void toggleMicTest()}>
          <Mic class="mr-1 inline h-3.5 w-3.5" />
          {micTesting ? "Остановить тест" : "Проверить микрофон"}
        </Button>
      </div>
      {#if micTesting}
        <div class="h-2 w-full overflow-hidden rounded-full bg-surface-2">
          <div class="h-full rounded-full bg-accent transition-all duration-75" style="width: {micLevel}%"></div>
        </div>
      {/if}
    </div>

    <div class="space-y-2">
      <label for="dict-autopaste-cb" class="flex cursor-pointer items-center gap-2.5 text-sm text-ink">
        <Checkbox
          id="dict-autopaste-cb"
          bind:checked={autoPaste}
          disabled={locked}
          ariaLabel="Автоматически вставлять текст в активное окно"
        />
        <span>Автоматически вставлять распознанный текст в активное окно (⌘V)</span>
      </label>
      <p class="pl-6 text-xs text-ink-soft">
        Для режима удержания и автовставки нужен доступ в Настройках macOS → Конфиденциальность → Универсальный доступ.
      </p>
    </div>

    <div class="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
      <div class="flex items-center gap-3">
        {#if mode === "hold" && window.protokolDesktop?.openAccessibilitySettings}
          <Button variant="secondary" size="sm" on:click={() => window.protokolDesktop?.openAccessibilitySettings?.()}>
            Универсальный доступ macOS
          </Button>
        {/if}
        {#if error}
          <span class="text-xs text-danger">{error}</span>
        {:else if status}
          <span class="text-xs text-accent">{status}</span>
        {/if}
      </div>
      <Button variant="primary" size="md" disabled={saving || locked} loading={saving} on:click={() => void save()}>
        {saving ? "Сохраняем…" : "Сохранить"}
      </Button>
    </div>
  </Card>

  <Card padding="lg" class="space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="flex items-center gap-2">
        <h3 class="text-xs font-semibold uppercase tracking-wider text-ink-faint">Последние диктовки</h3>
        <span class="text-xs tabular-nums text-ink-faint">{dictations.length}</span>
      </div>
      {#if dictations.length > 0}
        <Button
          variant="danger"
          size="sm"
          on:click={async () => {
            await clearDictations();
            dictations = [];
          }}
        >
          Очистить всё
        </Button>
      {/if}
    </div>

    {#if dictations.length === 0}
      <EmptyState
        title="Диктовок пока нет"
        description="Зажмите выбранное сочетание клавиш в любом приложении, продиктуйте текст и отпустите."
      />
    {:else}
      <ul class="divide-y divide-line">
        {#each dictations as item (item.id)}
          <li class="flex items-start justify-between gap-4 py-3 first:pt-1 last:pb-1">
            <div class="min-w-0 flex-1 space-y-1">
              <div class="flex flex-wrap items-center gap-2 text-xs text-ink-faint">
                <span>{new Date(item.created_at).toLocaleString("ru-RU")}</span>
                <span class="tabular-nums">{humanDuration(item.duration)}</span>
                {#if item.preset && item.preset !== "none"}
                  <Badge tone="neutral">{item.preset}</Badge>
                {/if}
              </div>
              <p class="whitespace-pre-wrap text-sm leading-relaxed text-ink">{item.text}</p>
            </div>
            <div class="flex shrink-0 items-center gap-1.5">
              <Button
                variant="secondary"
                size="sm"
                on:click={async () => {
                  await navigator.clipboard.writeText(item.text);
                  status = "Скопировано в буфер";
                }}
              >
                Копировать
              </Button>
              <IconButton
                label="Удалить диктовку"
                size="sm"
                on:click={async () => {
                  await deleteDictation(item.id);
                  dictations = dictations.filter((d) => d.id !== item.id);
                }}
              >
                <Trash2 class="h-3.5 w-3.5" />
              </IconButton>
            </div>
          </li>
        {/each}
      </ul>
    {/if}
  </Card>
</div>
