<script lang="ts">
  import { Button, Card } from "@monos/ui";
  import { ArrowRight, Check, Command, Mic, ShieldCheck, Sparkles } from "lucide-svelte";
  import PermissionsStatus from "./PermissionsStatus.svelte";

  export let onFinish: () => void = () => {};
  export let onOpenSettings: () => void = () => {};
  export let onOpenDictation: () => void = () => {};

  let step = 0;
  let micGranted: boolean | null = null;
  let micBusy = false;
  // `null` while unknown: a browser without the desktop shell never reports, and
  // blocking there would make the screen unusable for no reason.
  let permissionsOk: boolean | null = null;
  $: canAdvance = step !== 1 || permissionsOk !== false;

  async function checkMic() {
    micBusy = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      for (const track of stream.getTracks()) track.stop();
      micGranted = true;
    } catch {
      micGranted = false;
    } finally {
      micBusy = false;
    }
  }
</script>

<!-- Экран занимает оставшуюся высоту окна, а не считает её сам: прежняя
     min-h-[calc(100vh-8rem)] прибавляла к высоте окна шапку и отступы и
     давала лишние 21px прокрутки, а max-w-2xl сжимал блок до 672px на
     широком окне, отчего текст переносился и содержимое не влезало. -->
<div class="mx-auto flex w-full max-w-4xl flex-col space-y-6 py-4">
  <header class="space-y-2">
    <div class="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-accent-text">
      <Sparkles class="h-4 w-4" />
      <span>Быстрый старт, шаг {step + 1} из 3</span>
    </div>
    <h1 class="text-2xl font-bold tracking-tight text-ink">
      {#if step === 0}
        Два режима работы на одном устройстве
      {:else if step === 1}
        Разрешения macOS для записи и диктовки
      {:else}
        Локальная приватность и готово к работе
      {/if}
    </h1>
  </header>

  <Card padding="lg" class="space-y-5">
    {#if step === 0}
      <div class="grid gap-3 sm:grid-cols-2">
        <div class="rounded-md border border-line bg-canvas p-4 space-y-2">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <Mic class="h-4 w-4 text-accent" />
            <span>Быстрая диктовка</span>
          </div>
          <p class="text-xs leading-relaxed text-ink-soft">
            Зажмите
            <kbd class="mx-0.5 inline-flex items-center gap-1 rounded border border-line bg-surface px-1.5 py-0.5 text-[10px] text-ink">
              Правый <Command class="h-3 w-3" />
            </kbd>
            в любом приложении, продиктуйте текст и отпустите — он сразу вставится к курсору.
          </p>
        </div>
        <div class="rounded-md border border-line bg-canvas p-4 space-y-2">
          <div class="flex items-center gap-2 text-sm font-semibold text-ink">
            <ShieldCheck class="h-4 w-4 text-accent" />
            <span>Встречи и созвоны</span>
          </div>
          <p class="text-xs leading-relaxed text-ink-soft">
            Пишите звонки без бота (микрофон + звук собеседников) или перетаскивайте файлы. Протокол разделит
            спикеров и скроет личные данные.
          </p>
        </div>
      </div>
    {:else if step === 1}
      {#if typeof window !== "undefined" && window.protokolDesktop?.getPermissionsStatus}
        <PermissionsStatus embedded onStatusChange={(ok) => (permissionsOk = ok)} />
      {:else}
        <div class="space-y-4">
          <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas p-3.5">
            <div class="min-w-0 flex-1">
              <div class="text-sm font-semibold text-ink">1. Доступ к микрофону</div>
              <p class="text-xs text-ink-soft">Нужен для диктовки и записи вашего голоса на встречах.</p>
            </div>
            {#if micGranted === true}
              <span class="inline-flex items-center gap-1 text-xs font-medium text-accent">
                <Check class="h-3.5 w-3.5" />
                Разрешён
              </span>
            {:else}
              <Button variant="secondary" size="sm" loading={micBusy} on:click={() => void checkMic()}>
                {micGranted === false ? "Повторить запрос" : "Проверить доступ"}
              </Button>
            {/if}
          </div>

          <div class="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-canvas p-3.5">
            <div class="min-w-0 flex-1">
              <div class="text-sm font-semibold text-ink">2. Универсальный доступ macOS</div>
              <p class="text-xs text-ink-soft">
                Нужен, чтобы диктовка по удержанию и автовставка (<kbd class="inline-flex items-center gap-0.5 text-[10px]"><Command class="h-3 w-3" />V</kbd>) работали поверх
                любых приложений.
              </p>
            </div>
            {#if window.protokolDesktop?.openAccessibilitySettings}
              <Button
                variant="secondary"
                size="sm"
                on:click={() => window.protokolDesktop?.openAccessibilitySettings?.()}
              >
                Открыть настройки
              </Button>
            {/if}
          </div>
        </div>
      {/if}
    {:else}
      <div class="space-y-3 text-sm leading-relaxed text-ink-soft">
        <p>
          <strong class="text-ink">Запись и расшифровка работают без интернета.</strong> Если вы подключите удалённую LLM
          (например, OpenRouter) для выжимок и анализа, имена, телефоны, паспорта и карты предварительно маскируются
          локально моделью ruBERT (для локальных LLM маскирование не обязательно и его можно отключить в настройках).
        </p>
        <p class="text-xs">
          Позже вы можете настроить горячую клавишу в разделе <strong class="text-ink">«Диктовка»</strong>, а ключ LLM,
          календарь и MCP для Claude/Codex/Cursor — в <strong class="text-ink">«Настройках»</strong> и
          <strong class="text-ink">«Справке»</strong>.
        </p>
      </div>
    {/if}

    {#if step === 1 && permissionsOk === false}
      <p class="text-xs text-ink-soft">
        Пока хотя бы одно разрешение не выдано, дальше не пойдём: без микрофона нечего записывать, а без
        Универсального доступа не работают Правый ⌘ и вставка.
      </p>
    {/if}

    <div class="flex items-center justify-between gap-3 border-t border-line pt-4">
      <div class="shrink-0">
        {#if step > 0}
          <Button variant="secondary" size="md" on:click={() => (step -= 1)}>Назад</Button>
        {:else}
          <Button variant="secondary" size="md" on:click={onFinish}>Пропустить</Button>
        {/if}
      </div>

      <div class="flex flex-wrap items-center justify-end gap-2">
        {#if step < 2}
          <Button
            variant="primary"
            size="md"
            disabled={!canAdvance}
            title={canAdvance ? undefined : "Выдайте оба разрешения, чтобы продолжить"}
            on:click={() => {
              if (canAdvance) step += 1;
            }}
          >
            <span>Далее</span>
            <ArrowRight class="ml-1 inline h-4 w-4" />
          </Button>
        {:else}
          <Button variant="secondary" size="md" on:click={() => { onFinish(); onOpenDictation(); }}>
            Диктовка
          </Button>
          <Button variant="secondary" size="md" on:click={() => { onFinish(); onOpenSettings(); }}>
            Настройки
          </Button>
          <Button variant="primary" size="md" on:click={onFinish}>Начать работу</Button>
        {/if}
      </div>
    </div>
  </Card>
</div>
