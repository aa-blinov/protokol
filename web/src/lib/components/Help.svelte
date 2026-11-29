<script lang="ts">
  import { withToken } from "../token";
  import { Button, Card, FilterChip, Section, Separator } from "@monos/ui";
  import { Check, Command, Copy } from "lucide-svelte";
  import { onMount } from "svelte";
  import McpClientIcon from "./McpClientIcon.svelte";

  export let onStartOnboarding: () => void = () => {};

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

  const DEFAULT_CMD = "/Applications/Протокол.app/Contents/Resources/sidecar/protokol-api/protokol-api";

  let copiedMcp = false;
  let topic: HelpTopic = "all";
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
        mcpError = err?.detail ?? "Не удалось записать конфиг";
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
        Всё сразу
      </FilterChip>
      <FilterChip class="!text-xs py-1" active={topic === "dictation"} on:click={() => (topic = "dictation")}>
        Быстрая диктовка
      </FilterChip>
      <FilterChip class="!text-xs py-1" active={topic === "meetings"} on:click={() => (topic = "meetings")}>
        Встречи и приватность
      </FilterChip>
      <FilterChip class="!text-xs py-1" active={topic === "ai"} on:click={() => (topic = "ai")}>
        LLM, словарь и календарь
      </FilterChip>
      <FilterChip class="!text-xs py-1" active={topic === "mcp"} on:click={() => (topic = "mcp")}>
        MCP-сервер
      </FilterChip>
    </div>
    <Button variant="secondary" size="sm" on:click={onStartOnboarding}>Открыть быстрый старт</Button>
  </div>

  {#if topic === "all" || topic === "dictation"}
    <Card padding="lg" class="space-y-3 text-sm leading-relaxed text-ink-soft">
      <h3 class="text-xs font-semibold uppercase tracking-wider text-ink-faint">
        Быстрая диктовка (поверх любых приложений)
      </h3>
      <ul class="list-disc space-y-1.5 pl-5">
        <li>
          <strong class="text-ink">Как диктовать:</strong> по умолчанию зажмите <kbd class="inline-flex items-center gap-1 rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-ink">Правый <Command class="h-3 w-3" /></kbd>,
          продиктуйте текст и отпустите — он сразу скопируется и вставится к курсору (<kbd class="inline-flex items-center gap-0.5 text-[11px]"><Command class="h-3 w-3" />V</kbd>) на любой раскладке.
          Для отмены нажмите <kbd class="text-[11px]">Esc</kbd>.
        </li>
        <li>
          <strong class="text-ink">Режимы и защита:</strong> в разделе <strong class="text-ink">«Диктовка»</strong> можно
          выбрать режим (удержание, переключатель, автостоп по паузе) и порог минимального удержания (200 мс), чтобы
          случайные касания не запускали запись.
        </li>
        <li>
          <strong class="text-ink">Звук, VAD и комфорт:</strong> доступен тест микрофона со шкалой громкости,
          <strong class="text-ink">VAD</strong> (вырезает тишину до распознавания), приглушение системного звука на
          время записи, тихие часы для звуковых сигналов и задержка автовставки.
        </li>
        <li>
          <strong class="text-ink">Права macOS и история:</strong> для удержания <kbd class="inline-flex items-center gap-1 text-[11px]">Правый <Command class="h-3 w-3" /></kbd> и
          автовставки нужны <strong class="text-ink">Микрофон</strong> и <strong class="text-ink">Универсальный доступ</strong>.
          Все диктовки (до 1000 записей) сохраняются в <strong class="text-ink">«История → Диктовки»</strong> с поиском,
          сравнением «Как сказано / Итог», отменой удаления и экспортом.
        </li>
      </ul>
    </Card>
  {/if}

  {#if topic === "all" || topic === "meetings"}
    <Card padding="lg" class="space-y-4 text-sm leading-relaxed text-ink-soft">
      <Section spacing="sm">
        <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-faint">
          Приватность и защита данных
        </h3>
        <p>
          Распознавание речи (GigaAM v3), разделение по говорящим и поиск персональных данных (ruBERT + правила для ФИО,
          телефонов, паспортов, ИНН, СНИЛС, карт и счетов) работают <strong class="text-ink">локально на вашем Mac</strong>.
          Во внешнюю модель отправляется только обезличенный текст с метками вида <code>[PERSON_1]</code>, а реальные
          имена возвращаются обратно на вашем устройстве.
        </p>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-faint">
          Запись встреч и работа с расшифровкой
        </h3>
        <ul class="list-disc space-y-1.5 pl-5">
          <li>
            <strong class="text-ink">Запись без бота:</strong> микрофон и системный звук пишутся в 2 канала («Вы» и
            «Собеседник»), во время звонка идёт живая расшифровка и можно ставить пометки по времени.
          </li>
          <li>
            <strong class="text-ink">Авто-детект звонка:</strong> при старте или завершении Zoom, Teams, FaceTime, Webex,
            Discord и Telegram появляется уведомление с быстрым стартом или остановкой записи.
          </li>
          <li>
            <strong class="text-ink">Навигация в документе:</strong> клик по таймкоду перематывает плеер; клик по имени
            спикера переименовывает его по всей встрече; клавиша <code>/</code> открывает поиск по расшифровке.
          </li>
        </ul>
      </Section>
    </Card>
  {/if}

  {#if topic === "all" || topic === "ai"}
    <Card padding="lg" class="space-y-4 text-sm leading-relaxed text-ink-soft">
      <Section spacing="sm">
        <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-faint">
          Выжимки, «Спросить», Словарь и локальные LLM
        </h3>
        <ul class="list-disc space-y-1.5 pl-5">
          <li>
            <strong class="text-ink">Работа без ключа:</strong> запись, диктовка, расшифровка и маскирование работают
            <strong class="text-ink">без API-ключа</strong>.
          </li>
          <li>
            <strong class="text-ink">LLM для выжимок и диктовки:</strong> для итогов встреч, раздела
            <strong class="text-ink">«Спросить»</strong> и постобработки диктовки укажите ключ OpenRouter/API или
            подключите локальную модель (Ollama, LM Studio, llama.cpp/MLX) в <strong class="text-ink">Настройках</strong>.
          </li>
          <li>
            <strong class="text-ink">Общий словарь:</strong> в разделе <strong class="text-ink">«Словарь»</strong>
            хранятся термины, бренды и имена — они помогают точнее оформлять и протоколы, и быстрые диктовки.
          </li>
        </ul>
      </Section>

      <Separator />

      <Section spacing="sm">
        <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-faint">
          Календарь и автозапуск
        </h3>
        <p>
          На Mac Протокол читает события из <strong class="text-ink">Apple Calendar</strong>, а для Google Calendar,
          Яндекс Календаря или iCloud вставьте секретную <code>.ics</code> / <code>webcal</code>-ссылку в Настройках.
          Ближайшие созвоны появятся на Главной. Автозапуск при входе в систему включается в
          <strong class="text-ink">Настройках → Система</strong>, чтобы горячая клавиша диктовки работала сразу после старта Mac.
        </p>
      </Section>
    </Card>
  {/if}

  {#if topic === "all" || topic === "mcp"}
    <Card padding="lg" class="space-y-4 text-sm leading-relaxed text-ink-soft">
      <Section spacing="sm">
        <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-xs font-semibold uppercase tracking-wider text-ink-faint">
            MCP-сервер для AI-агентов
          </h3>
          <Button variant="secondary" size="sm" on:click={() => void copyMcp()}>
            {#if copiedMcp}
              <Check class="mr-1 inline h-3.5 w-3.5" />
              Скопировано
            {:else}
              <Copy class="mr-1 inline h-3.5 w-3.5" />
              Копировать конфиг
            {/if}
          </Button>
        </div>
        <p class="mb-3">
          Подключите Claude Code, Claude Desktop, Codex, Cursor, OpenCode, Antigravity (agy), Windsurf, Gemini CLI или VS
          Code в один клик (без системного Python) — при установке из DMG Claude Code подключается автоматически.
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
          <div class="mb-1.5 text-[11px] text-ink-faint">Команда для Claude Code CLI:</div>
          <pre class="mb-2.5 overflow-x-auto rounded-md border border-line bg-canvas p-2.5 text-[11px] text-ink">{claudeCli}</pre>
          <div class="mb-1.5 text-[11px] text-ink-faint">Команда для Antigravity (agy) CLI:</div>
          <pre class="mb-2.5 overflow-x-auto rounded-md border border-line bg-canvas p-2.5 text-[11px] text-ink">{agyCli}</pre>
          <div class="mb-1.5 text-[11px] text-ink-faint">Команда для Gemini CLI:</div>
          <pre class="mb-2.5 overflow-x-auto rounded-md border border-line bg-canvas p-2.5 text-[11px] text-ink">{geminiCli}</pre>
          <div class="mb-1.5 text-[11px] text-ink-faint">
            Конфиг для <code>~/.claude.json</code>, <code>~/.cursor/mcp.json</code>, <code>~/.gemini/config/mcp_config.json</code>,
            <code>~/.codeium/windsurf/mcp_config.json</code>, <code>~/.gemini/settings.json</code> или Claude Desktop:
          </div>
          <pre class="overflow-x-auto rounded-md border border-line bg-canvas p-3 text-xs text-ink">{mcpSnippet}</pre>
        {:else if activeTab === "codex"}
          <div class="mb-1.5 text-[11px] text-ink-faint">Команда для Codex CLI:</div>
          <pre class="mb-2.5 overflow-x-auto rounded-md border border-line bg-canvas p-2.5 text-[11px] text-ink">{codexCli}</pre>
          <div class="mb-1.5 text-[11px] text-ink-faint">Блок для <code>~/.codex/config.toml</code>:</div>
          <pre class="overflow-x-auto rounded-md border border-line bg-canvas p-3 text-xs text-ink">{codexSnippet}</pre>
        {:else if activeTab === "opencode"}
          <div class="mb-1.5 text-[11px] text-ink-faint">
            Блок для <code>~/.config/opencode/opencode.json</code> (или <code>opencode.jsonc</code>):
          </div>
          <pre class="overflow-x-auto rounded-md border border-line bg-canvas p-3 text-xs text-ink">{opencodeSnippet}</pre>
        {:else}
          <div class="mb-1.5 text-[11px] text-ink-faint">
            Блок для <code>~/Library/Application Support/Code/User/mcp.json</code> (или <code>.vscode/mcp.json</code>):
          </div>
          <pre class="overflow-x-auto rounded-md border border-line bg-canvas p-3 text-xs text-ink">{vscodeSnippet}</pre>
        {/if}
      </Section>
    </Card>
  {/if}
</div>
