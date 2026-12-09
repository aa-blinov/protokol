<script lang="ts">
  import { t } from "../i18n";
  import type { SettingsState } from "../../api";
  import { canReachModel } from "../llm";

  /** The settings as they are now: the summary describes this machine, not the defaults. */
  export let settings: SettingsState | null = null;

  // The full policy document (docs/PRIVACY.md) is not served by the sidecar yet, and a
  // link that opens a 404 is worse than none. Until there is a route, this list is the
  // in-app statement of where the data goes, built from the same settings that decide it.
  $: remote = settings?.stt_engine === "remote";
  $: masked = settings?.mask_pii !== false;
  $: model = settings ? canReachModel(settings) : false;
  $: retention = settings?.retention_days ?? 30;
</script>

<ul class="privacy-summary list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-ink-soft">
  <li>
    <strong class="text-ink">{t('Распознавание:')}</strong>
    {#if remote}
      {t('запись целиком уходит в удалённый сервис распознавания — до обезличивания, с именами и номерами.')}
    {:else}
      {t('на этом компьютере. Запись не покидает компьютер, расшифровка работает без интернета.')}
    {/if}
  </li>
  <li>
    <strong class="text-ink">{t('Маскирование:')}</strong>
    {#if masked}
      {t('перед отправкой в модель имена, телефоны, документы и карты заменяются метками вида')}
      <code>[PERSON_1]</code>.
      {t('Таблица замен хранится только здесь и в модель не уходит.')}
    {:else}
      {t('выключено. Модель получит текст с именами и номерами в открытом виде.')}
    {/if}
  </li>
  <li>
    <strong class="text-ink">{t('Модель выжимки:')}</strong>
    {#if model}
      {t('получает текст только по вашему действию: выжимка, «Спросить», обработка диктовки. Для выжимки это ровно текст из раздела «Что уходит в модель». Провайдера просят не хранить запрос.')}
    {:else}
      {t('не подключена — текст наружу не уходит.')}
    {/if}
  </li>
  <li>
    <strong class="text-ink">{t('Хранение:')}</strong>
    {retention > 0
      ? t('записи, расшифровки и таблица замен лежат на этом компьютере и удаляются через {days} дн.', { days: retention })
      : t('записи, расшифровки и таблица замен лежат на этом компьютере без срока удаления.')}
  </li>
  <li>
    <strong class="text-ink">{t('Экспорт:')}</strong>
    {t('файлы и копия в S3 в варианте «с именами», а также печать содержат реальные данные. Обезличенный вариант — только метки.')}
  </li>
</ul>
