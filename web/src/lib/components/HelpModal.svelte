<script lang="ts">
  import { Button, Modal, Separator } from "@monos/ui";
  import { Check, Copy } from "lucide-svelte";

  export let open = false;

  let copiedMcp = false;
  const mcpSnippet = JSON.stringify(
    {
      mcpServers: {
        protokol: {
          command: "python3",
          args: ["api/mcp_server.py"],
        },
      },
    },
    null,
    2,
  );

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

<Modal
  bind:open
  size="lg"
  title="Справка по Протоколу"
  description="Краткое руководство по приватности, записи звонков, календарю, локальным моделям и MCP."
  closeLabel="Закрыть"
>
  <div class="space-y-4 text-xs leading-relaxed text-ink-soft">
    <section class="space-y-1.5">
      <h4 class="text-xs font-bold uppercase tracking-wider text-ink">1. Приватность и 152-ФЗ</h4>
      <p>
        Распознавание речи (GigaAM v3), разделение по говорящим и поиск персональных данных (ruBERT + правила для ФИО,
        телефонов, паспортов, ИНН, СНИЛС, карт и счетов) работают <strong class="text-ink">локально на вашем Mac</strong>.
        Во внешнюю модель отправляется только обезличенный текст с метками вида <code>[PERSON_1]</code>, а реальные
        имена возвращаются обратно на вашем устройстве.
      </p>
    </section>

    <Separator />

    <section class="space-y-1.5">
      <h4 class="text-xs font-bold uppercase tracking-wider text-ink">2. Запись и работа с расшифровкой</h4>
      <ul class="list-disc space-y-1 pl-4">
        <li><strong class="text-ink">Запись без бота:</strong> микрофон и системный звук пишутся в 2 канала («Вы» и «Собеседник»), во время звонка идёт живая расшифровка и можно ставить пометки.</li>
        <li><strong class="text-ink">Авто-детект звонка:</strong> при старте или завершении Zoom, Teams, FaceTime, Webex, Discord и Telegram появляется уведомление с быстрым стартом/стопом.</li>
        <li><strong class="text-ink">Навигация в документе:</strong> клик по таймкоду перематывает плеер; клик по имени спикера переименовывает его по всей встрече; клавиша <code>/</code> открывает поиск по расшифровке.</li>
      </ul>
    </section>

    <Separator />

    <section class="space-y-1.5">
      <h4 class="text-xs font-bold uppercase tracking-wider text-ink">3. Выжимки, «Спросить» и локальные LLM</h4>
      <p>
        Запись, расшифровка и маскирование работают <strong class="text-ink">без API-ключа</strong>. Для генерации выжимок и
        раздела <strong class="text-ink">«Спросить»</strong> укажите ключ OpenRouter/API или подключите локальную модель
        (Ollama, LM Studio, llama.cpp/MLX) через кнопку <strong class="text-ink">«Найти локальную LLM»</strong> в Настройках.
      </p>
    </section>

    <Separator />

    <section class="space-y-1.5">
      <h4 class="text-xs font-bold uppercase tracking-wider text-ink">4. Календарь</h4>
      <p>
        На Mac Протокол читает события из <strong class="text-ink">Apple Calendar</strong>, а для Google Calendar,
        Яндекс Календаря или iCloud вставьте секретную <code>.ics</code> / <code>webcal</code>-ссылку в Настройках.
        Ближайшие созвоны появятся на Главной; запуск записи из карточки события автоматически подставит название встречи
        и имена участников для быстрого переименования спикеров.
      </p>
    </section>

    <Separator />

    <section class="space-y-2">
      <div class="flex items-center justify-between gap-2">
        <h4 class="text-xs font-bold uppercase tracking-wider text-ink">5. MCP-сервер для AI-агентов</h4>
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
      <p>
        Подключите Claude Desktop, Cursor или локальных агентов к встречам через <code>api/mcp_server.py</code> (stdio)
        или <code>POST /mcp</code>. По умолчанию доступ только на чтение; запись включается в Настройках.
      </p>
      <pre class="overflow-x-auto rounded-md border border-line bg-bg p-2.5 text-[11px] text-ink">{mcpSnippet}</pre>
    </section>
  </div>

  <svelte:fragment slot="footer">
    <Button variant="primary" size="sm" on:click={() => (open = false)}>Понятно</Button>
  </svelte:fragment>
</Modal>
