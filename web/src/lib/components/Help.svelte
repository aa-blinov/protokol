<script lang="ts">
  import { Button, Card, Section, Separator } from "@monos/ui";
  import { Check, Copy } from "lucide-svelte";
  import { onMount } from "svelte";

  let copiedMcp = false;
  let claudeCli = 'claude mcp add --scope user protokol -- "/Applications/Протокол.app/Contents/Resources/sidecar/protokol-api/protokol-api" --mcp';
  let mcpInstalled: Record<string, boolean> = {};
  let mcpBusy = "";
  let mcpSnippet = JSON.stringify(
    {
      mcpServers: {
        protokol: {
          command: "/Applications/Протокол.app/Contents/Resources/sidecar/protokol-api/protokol-api",
          args: ["--mcp"],
        },
      },
    },
    null,
    2,
  );

  async function refreshMcpStatus() {
    try {
      const resp = await fetch("/api/mcp/install");
      if (resp.ok) mcpInstalled = await resp.json();
    } catch {
      /* ignore */
    }
  }

  async function installMcp(target: "claude-code" | "claude-desktop" | "cursor") {
    mcpBusy = target;
    try {
      const resp = await fetch("/api/mcp/install", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ target }),
      });
      if (resp.ok) await refreshMcpStatus();
    } finally {
      mcpBusy = "";
    }
  }

  onMount(async () => {
    void refreshMcpStatus();
    try {
      const resp = await fetch("/api/mcp/config");
      if (resp.ok) {
        const data = await resp.json();
        if (data.claude_cli) claudeCli = data.claude_cli;
        mcpSnippet = JSON.stringify({ mcpServers: data.mcpServers }, null, 2);
      }
    } catch {
      /* keep default bundle snippet */
    }
  });

  async function copyMcp() {
    try {
      await navigator.clipboard.writeText(mcpSnippet);
      copiedMcp = true;
      setTimeout(() => (copiedMcp = false), 2000);
    } catch {
      /* ignore */
    }
  }
</script>

<div class="space-y-6">
  <Card padding="lg" class="space-y-5 text-sm leading-relaxed text-ink-soft">
    <Section spacing="sm">
      <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-faint">
        1. Приватность и 152-ФЗ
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
        2. Запись и работа с расшифровкой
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

    <Separator />

    <Section spacing="sm">
      <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-faint">
        3. Выжимки, «Спросить» и локальные LLM
      </h3>
      <p>
        Запись, расшифровка и маскирование работают <strong class="text-ink">без API-ключа</strong>. Для генерации
        выжимок и раздела <strong class="text-ink">«Спросить»</strong> укажите ключ OpenRouter/API или подключите
        локальную модель (Ollama, LM Studio, llama.cpp/MLX) через кнопку
        <strong class="text-ink">«Найти локальную LLM»</strong> в Настройках.
      </p>
    </Section>

    <Separator />

    <Section spacing="sm">
      <h3 class="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-faint">
        4. Календарь
      </h3>
      <p>
        На Mac Протокол читает события из <strong class="text-ink">Apple Calendar</strong>, а для Google Calendar,
        Яндекс Календаря или iCloud вставьте секретную <code>.ics</code> / <code>webcal</code>-ссылку в Настройках.
        Ближайшие созвоны появятся на Главной; запуск записи из карточки события автоматически подставит название
        встречи и имена участников для быстрого переименования спикеров.
      </p>
    </Section>

    <Separator />

    <Section spacing="sm">
      <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 class="text-xs font-semibold uppercase tracking-wider text-ink-faint">
          5. MCP-сервер для AI-агентов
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
        Подключите Claude Code, Claude Desktop или Cursor в один клик (без системного Python) — при установке из DMG
        Claude Code подключается автоматически.
      </p>
      <div class="mb-3 flex flex-wrap gap-2">
        {#each [
          { id: "claude-code", label: "Claude Code" },
          { id: "claude-desktop", label: "Claude Desktop" },
          { id: "cursor", label: "Cursor" },
        ] as client (client.id)}
          <Button
            variant={mcpInstalled[client.id] ? "secondary" : "primary"}
            size="sm"
            loading={mcpBusy === client.id}
            disabled={mcpBusy !== ""}
            on:click={() => void installMcp(client.id === "claude-code" ? "claude-code" : client.id === "claude-desktop" ? "claude-desktop" : "cursor")}
          >
            {#if mcpInstalled[client.id]}
              <Check class="mr-1 inline h-3.5 w-3.5" />
              {client.label} подключён
            {:else}
              Подключить {client.label}
            {/if}
          </Button>
        {/each}
      </div>
      <div class="mb-2 text-[11px] text-ink-faint">Команда для Claude Code CLI:</div>
      <pre class="mb-3 overflow-x-auto rounded-md border border-line bg-bg p-2.5 text-[11px] text-ink">{claudeCli}</pre>
      <pre class="overflow-x-auto rounded-md border border-line bg-bg p-3 text-xs text-ink">{mcpSnippet}</pre>
    </Section>
  </Card>
</div>
