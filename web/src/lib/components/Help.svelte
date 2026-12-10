<script lang="ts">
  import { t } from "../i18n";
  import { withToken } from "../token";
  import { Button, Card, FilterChip, Section, Separator } from "@monos/ui";
  import { Check, Copy } from "@lucide/svelte";
  import { onMount } from "svelte";
  import McpClientIcon from "./McpClientIcon.svelte";
  import PrivacySummary from "./PrivacySummary.svelte";
  import type { SettingsState } from "../../api";
  import { isMacPlatform, isWindowsPlatform, supportsHoldMode } from "../platform";

  export let onStartOnboarding: () => void = () => {};
  export let onOpenSettings: () => void = () => {};
  /** The settings as they are, so the privacy section describes this machine. */
  export let settings: SettingsState | null = null;
  const isMac = isMacPlatform();
  const isWin = isWindowsPlatform();
  const canHold = supportsHoldMode();

  type McpTarget =
    | "claude-code"
    | "claude-desktop"
    | "codex"
    | "cursor"
    | "opencode"
    | "agy"
    | "windsurf"
    | "gemini-cli"
    | "vscode";
  type ConfigTab = "standard" | "codex" | "opencode" | "vscode";
  type HelpTopic = "all" | "dictation" | "meetings" | "ai" | "mcp";

  const DEFAULT_CMD = "/Applications/Protokol.app/Contents/Resources/sidecar/protokol-api/protokol-api";

  let copiedMcp = false;
  export let topic: HelpTopic = "all";
  let activeTab: ConfigTab = "standard";
  let claudeCli = `claude mcp add --scope user protokol -- "${DEFAULT_CMD}" --mcp`;
  let codexCli = `codex mcp add protokol -- "${DEFAULT_CMD}" --mcp`;
  let agyCli = `agy mcp add protokol -- "${DEFAULT_CMD}" --mcp`;
  let geminiCli = `gemini mcp add -s user protokol "${DEFAULT_CMD}" --mcp`;
  let mcpInstalled: Record<string, boolean> = {};
  let mcpBusy = "";
  let mcpError = "";
  let mcpSnippet = JSON.stringify(
    {
      mcpServers: {
        protokol: {
          command: DEFAULT_CMD,
          args: ["--mcp"],
        },
      },
    },
    null,
    2,
  );
  let codexSnippet = `[mcp_servers.protokol]\ncommand = "${DEFAULT_CMD}"\nargs = ["--mcp"]`;
  let opencodeSnippet = JSON.stringify(
    {
      mcp: {
        protokol: {
          type: "local",
          command: [DEFAULT_CMD, "--mcp"],
          enabled: true,
        },
      },
    },
    null,
    2,
  );
  let vscodeSnippet = JSON.stringify(
    {
      servers: {
        protokol: {
          type: "stdio",
          command: DEFAULT_CMD,
          args: ["--mcp"],
        },
      },
    },
    null,
    2,
  );

  const MCP_CLIENTS: { id: McpTarget; label: string }[] = [
    { id: "claude-code", label: "Claude Code" },
    { id: "claude-desktop", label: "Claude Desktop" },
    { id: "codex", label: "Codex" },
    { id: "cursor", label: "Cursor" },
    { id: "opencode", label: "OpenCode" },
    { id: "agy", label: "Antigravity (agy)" },
    { id: "windsurf", label: "Windsurf" },
    { id: "gemini-cli", label: "Gemini CLI" },
    { id: "vscode", label: "VS Code" },
  ];

  async function refreshMcpStatus() {
    try {
      const resp = await fetch("/api/mcp/install", withToken());
      if (resp.ok) mcpInstalled = await resp.json();
    } catch {
      /* ignore */
    }
  }

  async function installMcp(target: McpTarget) {
    // The check mark is the installed state: clicking it again must not start a
    // second write and make the whole client row flash through its busy state.
    if (mcpInstalled[target] || mcpBusy) return;
    mcpBusy = target;
    mcpError = "";
    try {
      const resp = await fetch(
        "/api/mcp/install",
        withToken({
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ target }),
        }),
      );
      if (resp.ok) {
        await refreshMcpStatus();
      } else {
        const err = await resp.json().catch(() => null);
        mcpError = err?.detail ?? t('Не удалось записать конфиг');
      }
    } finally {
      mcpBusy = "";
    }
  }

  onMount(async () => {
    void refreshMcpStatus();
    try {
      const resp = await fetch("/api/mcp/config", withToken());
      if (resp.ok) {
        const data = await resp.json();
        if (data.claude_cli) claudeCli = data.claude_cli;
        if (data.codex_cli) codexCli = data.codex_cli;
        if (data.agy_cli) agyCli = data.agy_cli;
        if (data.gemini_cli) geminiCli = data.gemini_cli;
        if (data.mcpServers) mcpSnippet = JSON.stringify({ mcpServers: data.mcpServers }, null, 2);
        if (data.codex_toml) codexSnippet = data.codex_toml;
        if (data.opencode_json) opencodeSnippet = JSON.stringify(data.opencode_json, null, 2);
        if (data.vscode_json) vscodeSnippet = JSON.stringify(data.vscode_json, null, 2);
      }
    } catch {
      /* keep default bundle snippet */
    }
  });

  $: currentSnippet =
    activeTab === "codex"
      ? codexSnippet
      : activeTab === "opencode"
        ? opencodeSnippet
        : activeTab === "vscode"
          ? vscodeSnippet
          : mcpSnippet;

  async function copyMcp() {
    try {
      await navigator.clipboard.writeText(currentSnippet);
      copiedMcp = true;
      setTimeout(() => (copiedMcp = false), 2000);
    } catch {
      /* ignore */
    }
  }
</script>

<div class="space-y-5">
  <div class="flex flex-wrap items-center justify-between gap-3">
    <div class="flex flex-wrap gap-1.5">
      <FilterChip class="!text-xs py-1" active={topic === "all"} on:click={() => (topic = "all")}>
        {t('Всё сразу')}
      </FilterChip>
      <FilterChip class="!text-xs py-1" active={topic === "dictation"} on:click={() => (topic = "dictation")}>
        {t('Быстрая диктовка')}
      </FilterChip>
      <FilterChip class="!text-xs py-1" active={topic === "meetings"} on:click={() => (topic = "meetings")}>
        {t('Встречи и приватность')}
      </FilterChip>
      <FilterChip class="!text-xs py-1" active={topic === "ai"} on:click={() => (topic = "ai")}>
        {t('LLM, словарь и календарь')}
      </FilterChip>
      <FilterChip class="!text-xs py-1" active={topic === "mcp"} on:click={() => (topic = "mcp")}>
        {t('MCP-сервер')}
      </FilterChip>
    </div>
    <Button variant="secondary" size="sm" on:click={onStartOnboarding}>{t('Открыть быстрый старт')}</Button>
  </div>

  {#if topic === "all" || topic === "dictation"}
    <Card padding="lg" class="space-y-3 text-sm leading-relaxed text-ink-soft">
      <h3 class="text-[15px] font-semibold text-ink">
        {t('Быстрая диктовка (поверх любых приложений)')}
      </h3>
      <ul class="list-disc space-y-1.5 pl-5">
        <li>
          <strong class="text-ink">{t('Как диктовать:')}</strong>
          {isMac
            ? t('по умолчанию зажмите Правый ⌘, продиктуйте текст и отпустите — он сразу скопируется и вставится к курсору (⌘V) на любой раскладке.')
            : isWin
              ? t('по умолчанию зажмите Правый Alt, продиктуйте текст и отпустите — он сразу скопируется и вставится к курсору (Ctrl+V) на любой раскладке.')
              : t('по умолчанию нажмите Ctrl+Shift+Space, продиктуйте текст и нажмите ещё раз — он скопируется и вставится к курсору.')}
          {t('Для отмены нажмите Esc.')}
        </li>
        <li>
          <strong class="text-ink">{t('Режимы и защита:')}</strong>
          {canHold
            ? t('в разделе «Диктовка» можно выбрать режим (удержание, переключатель, автостоп по паузе) и порог минимального удержания (200 мс), чтобы случайные касания не запускали запись.')
            : t('в разделе «Диктовка» можно выбрать переключатель или автостоп по паузе.')}
        </li>
        <li>
          <strong class="text-ink">{t('Звук, VAD и комфорт:')}</strong>
          {isMac
            ? t('доступен тест микрофона со шкалой громкости, VAD (вырезает тишину до распознавания), приглушение системного звука на время записи, тихие часы для звуковых сигналов и задержка автовставки.')
            : t('доступен тест микрофона со шкалой громкости, VAD (вырезает тишину до распознавания), тихие часы для звуковых сигналов и задержка автовставки.')}
        </li>
        <li>
          <strong class="text-ink">{isMac ? t('Права macOS и история:') : t('Права и история:')}</strong>
          {isMac
            ? t('для удержания Правый ⌘ и автовставки нужны Микрофон и Универсальный доступ.')
            : t('микрофон запрашивается при первом использовании, а автовставка использует системное сочетание Ctrl+V.')}
          {t('Все диктовки (до 1000 записей) сохраняются в «История → Диктовки» с поиском, сравнением «Как сказано / Итог», отменой удаления и экспортом.')}
        </li>
      </ul>
    </Card>
  {/if}

  {#if topic === "all" || topic === "meetings"}
    <Card padding="lg" class="space-y-4 text-sm leading-relaxed text-ink-soft">
      <Section spacing="sm">
        <div id="help-privacy" class="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-[15px] font-semibold text-ink">
            {t('Приватность и защита данных')}
          </h3>
          <div class="flex flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" on:click={onOpenSettings}>{t('Открыть настройки')}</Button>
            <a
              href="/api/privacy"
              target="_blank"
              rel="noreferrer"
              class="inline-flex min-h-7 items-center rounded-ui px-1 text-sm text-ink-soft underline decoration-ink-faint underline-offset-2 hover:text-ink"
            >
              {t('Политика конфиденциальности')}
            </a>
          </div>
        </div>
        <p class="mb-3">
          {t('По умолчанию распознавание речи (GigaAM v3), разделение по говорящим и поиск персональных данных (ruBERT + правила для ФИО, телефонов, паспортов, ИНН, СНИЛС, карт и счетов) работают локально на вашем компьютере. Ниже — как это устроено при ваших текущих настройках.')}
        </p>
        <PrivacySummary {settings} />
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-2 text-[15px] font-semibold text-ink">
          {t('Запись встреч и работа с расшифровкой')}
        </h3>
        <ul class="list-disc space-y-1.5 pl-5">
          <li>
            <strong class="text-ink">{t('Запись без бота:')}</strong> {t('микрофон и системный звук пишутся в 2 канала («Вы» и «Собеседник»), во время звонка идёт живая расшифровка и можно ставить пометки по времени.')}
          </li>
          <li>
            <strong class="text-ink">{t('Авто-детект звонка:')}</strong> {t('при старте или завершении Zoom, Teams, FaceTime, Webex, Discord и Telegram появляется уведомление с быстрым стартом или остановкой записи.')}
          </li>
          <li>
            <strong class="text-ink">{t('Навигация в документе:')}</strong> {t('клик по таймкоду перематывает плеер; клик по имени спикера переименовывает его по всей встрече; клавиша {key} открывает поиск по расшифровке, {next} и {prev} переходят к следующему и предыдущему совпадению.', { key: '/', next: '⌘G', prev: '⇧⌘G' })}
          </li>
        </ul>
      </Section>
    </Card>
  {/if}

  {#if topic === "all" || topic === "ai"}
    <Card padding="lg" class="space-y-4 text-sm leading-relaxed text-ink-soft">
      <Section spacing="sm">
        <h3 class="mb-2 text-[15px] font-semibold text-ink">
          {t('Выжимки, «Спросить», Словарь и локальные LLM')}
        </h3>
        <ul class="list-disc space-y-1.5 pl-5">
          <li>
            <strong class="text-ink">{t('Работа без ключа:')}</strong> {t('запись, диктовка, расшифровка и маскирование работают без API-ключа.')}
          </li>
          <li>
            <strong class="text-ink">{t('LLM для выжимок и диктовки:')}</strong> {t('для итогов встреч, раздела «Спросить» и постобработки диктовки укажите ключ OpenRouter/API или подключите локальную модель (Ollama, LM Studio, llama.cpp/MLX) в Настройках.')}
          </li>
          <li>
            <strong class="text-ink">{t('Общий словарь:')}</strong> {t('в разделе «Словарь» хранятся термины, бренды и имена — они помогают точнее оформлять и протоколы, и быстрые диктовки.')}
          </li>
        </ul>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-2 text-[15px] font-semibold text-ink">
          {t('Календарь и автозапуск')}
        </h3>
        <p>
          {t('На Mac Protokol читает события из Apple Calendar, а для Google Calendar, Яндекс Календаря или iCloud вставьте секретную {ics} / {webcal}-ссылку в Настройках. Ближайшие созвоны появятся на Главной. Автозапуск при входе в систему включается в Настройках → Система, чтобы горячая клавиша диктовки работала сразу после старта Mac.', { ics: '.ics', webcal: 'webcal' })}
        </p>
      </Section>
    </Card>
  {/if}

  {#if topic === "all" || topic === "mcp"}
    <Card padding="lg" class="space-y-4 text-sm leading-relaxed text-ink-soft">
      <Section spacing="sm">
        <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-[15px] font-semibold text-ink">
            {t('MCP-сервер для AI-агентов')}
          </h3>
          <Button variant="secondary" size="sm" on:click={() => void copyMcp()}>
            {#if copiedMcp}
              <Check class="mr-1 inline h-3.5 w-3.5" />
              {t('Скопировано')}
            {:else}
              <Copy class="mr-1 inline h-3.5 w-3.5" />
              {t('Копировать конфиг')}
            {/if}
          </Button>
        </div>
        <p class="mb-3">
          {t('Подключите Claude Code, Claude Desktop, Codex, Cursor, OpenCode, Antigravity (agy), Windsurf, Gemini CLI или VS Code кнопкой ниже (без системного Python). Сам Protokol ничего не подключает: конфиг клиента меняется только по вашему нажатию.')}
        </p>
        <div class="mb-3 flex flex-wrap gap-2">
          {#each MCP_CLIENTS as client (client.id)}
            <Button
              variant={mcpInstalled[client.id] ? "secondary" : "primary"}
              size="sm"
              loading={mcpBusy === client.id}
              disabled={mcpBusy !== ""}
              on:click={() => void installMcp(client.id)}
            >
              <span class="inline-flex items-center gap-1.5">
                <McpClientIcon client={client.id} />
                <span>{client.label}</span>
                {#if mcpInstalled[client.id]}
                  <Check class="h-3.5 w-3.5 text-accent" />
                {/if}
              </span>
            </Button>
          {/each}
        </div>
        {#if mcpError}
          <p class="mb-3 text-xs text-danger">{mcpError}</p>
        {/if}
        <div class="mb-3 flex flex-wrap gap-1.5 border-b border-line pb-2">
          <FilterChip class="!text-xs py-1" active={activeTab === "standard"} on:click={() => (activeTab = "standard")}>
            Claude / Cursor / AGY / Windsurf / Gemini
          </FilterChip>
          <FilterChip class="!text-xs py-1" active={activeTab === "codex"} on:click={() => (activeTab = "codex")}>
            Codex
          </FilterChip>
          <FilterChip class="!text-xs py-1" active={activeTab === "opencode"} on:click={() => (activeTab = "opencode")}>
            OpenCode
          </FilterChip>
          <FilterChip class="!text-xs py-1" active={activeTab === "vscode"} on:click={() => (activeTab = "vscode")}>
            VS Code
          </FilterChip>
        </div>
        {#if activeTab === "standard"}
          <div class="mb-1.5 text-[11px] text-ink-faint">{t('Команда для Claude Code CLI:')}</div>
          <pre class="mb-2.5 overflow-x-auto rounded-md border border-line bg-canvas p-2.5 text-[11px] text-ink">{claudeCli}</pre>
          <div class="mb-1.5 text-[11px] text-ink-faint">{t('Команда для Antigravity (agy) CLI:')}</div>
          <pre class="mb-2.5 overflow-x-auto rounded-md border border-line bg-canvas p-2.5 text-[11px] text-ink">{agyCli}</pre>
          <div class="mb-1.5 text-[11px] text-ink-faint">{t('Команда для Gemini CLI:')}</div>
          <pre class="mb-2.5 overflow-x-auto rounded-md border border-line bg-canvas p-2.5 text-[11px] text-ink">{geminiCli}</pre>
          <div class="mb-1.5 text-[11px] text-ink-faint">
            {t('Конфиг для {paths} или Claude Desktop:', { paths: '~/.claude.json, ~/.cursor/mcp.json, ~/.gemini/config/mcp_config.json, ~/.codeium/windsurf/mcp_config.json, ~/.gemini/settings.json' })}
          </div>
          <pre class="overflow-x-auto rounded-md border border-line bg-canvas p-3 text-xs text-ink">{mcpSnippet}</pre>
        {:else if activeTab === "codex"}
          <div class="mb-1.5 text-[11px] text-ink-faint">{t('Команда для Codex CLI:')}</div>
          <pre class="mb-2.5 overflow-x-auto rounded-md border border-line bg-canvas p-2.5 text-[11px] text-ink">{codexCli}</pre>
          <div class="mb-1.5 text-[11px] text-ink-faint">{t('Блок для {path}:', { path: '~/.codex/config.toml' })}</div>
          <pre class="overflow-x-auto rounded-md border border-line bg-canvas p-3 text-xs text-ink">{codexSnippet}</pre>
        {:else if activeTab === "opencode"}
          <div class="mb-1.5 text-[11px] text-ink-faint">
            {t('Блок для {path} (или {alt}):', { path: '~/.config/opencode/opencode.json', alt: 'opencode.jsonc' })}
          </div>
          <pre class="overflow-x-auto rounded-md border border-line bg-canvas p-3 text-xs text-ink">{opencodeSnippet}</pre>
        {:else}
          <div class="mb-1.5 text-[11px] text-ink-faint">
            {t('Блок для {path} (или {alt}):', { path: '~/Library/Application Support/Code/User/mcp.json', alt: '.vscode/mcp.json' })}
          </div>
          <pre class="overflow-x-auto rounded-md border border-line bg-canvas p-3 text-xs text-ink">{vscodeSnippet}</pre>
        {/if}
      </Section>
    </Card>
  {/if}
</div>
