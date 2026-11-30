// Browser checks for the Протокол interface: upload, analysis, summaries by mode, layout.
//
// The run starts its own sidecar and a stub chat provider and keeps all data in a temporary
// folder, so it never reads or writes the app's own data.
//
//   E2E_AUDIO=/path/to/call.wav npm run e2e                  # API from api/ (its virtualenv)
//   E2E_TARGET=bundle E2E_AUDIO=/path/to/call.wav npm run e2e # sidecar inside desktop/release
//
// Optional: E2E_CHROME (browser executable, default Google Chrome), E2E_SHOTS (screenshot folder,
// default web/e2e/out). Needs web/dist built (npm run build) for the default target.
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';
import { bundledSidecar, freePort, startSidecar, startStub, waitForHealth } from './sidecar.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const audio = process.env.E2E_AUDIO;
const bundled = process.env.E2E_TARGET === 'bundle';
const chromePath = process.env.E2E_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const shots = process.env.E2E_SHOTS || path.join(here, 'out');

const results = [];
const consoleErrors = [];
const check = (name, ok, detail = '') => {
  results.push({ name, ok: Boolean(ok) });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  (${detail})` : ''}`);
};

async function runChecks(browser, base, stubUrl) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, locale: 'ru-RU' });
  page.setDefaultTimeout(60000);
  page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()); });
  page.on('pageerror', (error) => consoleErrors.push(`pageerror: ${error.message}`));
  const session = async () => {
    let latest;
    for (let attempt = 0; attempt < 40; attempt += 1) {
      latest = (await (await fetch(`${base}/api/sessions`)).json())[0];
      if (latest) return latest;
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    return latest;
  };
  const waitForSummaries = async (count) => {
    let latest;
    for (let attempt = 0; attempt < 80; attempt += 1) {
      latest = await session();
      if (latest && Object.keys(latest.summaries || {}).length >= count) return latest;
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    return latest;
  };
  const stubCalls = async () => (await (await fetch(stubUrl)).json()).count;
  const screen = () => page.evaluate(() => document.body.innerText || '');
  const shot = (name) => page.screenshot({ path: path.join(shots, name) });
  const panelOpen = () => page.locator('label', { hasText: 'Краткий пересказ' }).first().isVisible();
  const openPanel = async () => {
    if (!(await panelOpen())) await page.getByRole('button', { name: 'Изменить выжимку' }).click();
  };
  const chip = (label) => page.getByRole('button', { name: label, exact: true }).first();
  const generate = page.getByRole('button', { name: 'Составить выжимку', exact: true });

  // 1. Empty history: the upload prompt is shown. A fresh profile may see the
  // optional welcome first; file import must not depend on granting permissions.
  await page.goto(`${base}/`, { waitUntil: 'networkidle' });
  const later = page.getByRole('button', { name: 'Настроить позже' });
  if (await later.isVisible().catch(() => false)) await later.click();
  await page.getByRole('heading', { name: 'Новая встреча' }).waitFor();
  check('пустая история: приглашение загрузить запись', await page.getByRole('heading', { name: 'Новая встреча' }).isVisible());
  await shot('01-empty.png');

  // 2. Upload: analysis, then the compose form
  await page.setInputFiles('input[type=file]', audio);
  await generate.waitFor({ timeout: 300000 });
  let text = await screen();
  check('анализ записи: документ собран', /что уйдёт в модель|только оригинал|обезличенный текст|оригинал встречи|спикер/i.test(text));
  check('перед отправкой показан текст для модели', /что уйдёт в модель/i.test(text));
  await shot('02-analysed.png');

  // 3. First summary, default mode
  await generate.click();
  await page.getByText('ОТВЕТ-1', { exact: false }).first().waitFor({ timeout: 120000 });
  let stored = await waitForSummaries(1);
  check('первая выжимка показана на экране', (await screen()).includes('ОТВЕТ-1'));
  check('на диске одна выжимка', Object.keys(stored.summaries).length === 1, Object.keys(stored.summaries).join(','));
  await shot('03-summary-first-mode.png');

  // 4. Second mode through the compose panel; the panel closes once the summary is made
  await openPanel();
  await page.locator('label', { hasText: 'Договорённости сторон' }).click();
  await generate.click();
  await page.getByText('ОТВЕТ-2', { exact: false }).first().waitFor({ timeout: 120000 });
  await page.locator('label', { hasText: 'Краткий пересказ' }).waitFor({ state: 'detached', timeout: 10000 }).catch(() => {});
  stored = await waitForSummaries(2);
  check('вторая выжимка добавилась рядом с первой', Object.keys(stored.summaries).length === 2, Object.keys(stored.summaries).join(','));
  check('после выжимки панель «Изменить выжимку» закрылась', !(await panelOpen()));
  await shot('04-summary-second-mode.png');

  // 5. Mode chips bring up their own summary
  await chip('Решения и задачи').click();
  text = await screen();
  check('кнопка «Решения и задачи» показывает её выжимку', text.includes('ОТВЕТ-1') && !text.includes('ОТВЕТ-2'));
  await chip('Договорённости сторон').click();
  text = await screen();
  check('кнопка «Договорённости сторон» показывает её выжимку', text.includes('ОТВЕТ-2') && !text.includes('ОТВЕТ-1'));

  // 6. Compose panel: pick a third mode and leave with «Оставить как есть»: nothing changes
  const callsBefore = await stubCalls();
  await openPanel();
  await page.locator('label', { hasText: 'Краткий пересказ' }).click();
  await page.getByRole('button', { name: 'Оставить как есть' }).click();
  await page.waitForTimeout(500);
  text = await screen();
  stored = await session();
  const callsAfter = await stubCalls();
  check('«Оставить как есть»: на экране прежняя выжимка', text.includes('ОТВЕТ-2') && !text.includes('ОТВЕТ-1'));
  check('«Оставить как есть»: новых выжимок и обращений к модели нет',
    Object.keys(stored.summaries).length === 2 && callsAfter === callsBefore, `обращения ${callsBefore} → ${callsAfter}`);

  // 7. History rail stays in view while the document scrolls (desktop width; spacer only in the DOM)
  await page.evaluate(() => {
    const spacer = document.createElement('div');
    spacer.id = 'e2e-spacer';
    spacer.style.height = '2400px';
    document.querySelector('main').appendChild(spacer);
  });
  await page.evaluate(() => window.scrollTo(0, 800));
  await page.waitForTimeout(300);
  const rail = await page.evaluate(() => {
    const a = document.querySelector('.rail').getBoundingClientRect();
    const h = document.querySelector('header').getBoundingClientRect();
    return { top: Math.round(a.top), headerBottom: Math.round(h.bottom), bottom: Math.round(a.bottom), viewport: window.innerHeight, scrollY: window.scrollY };
  });
  check('история закреплена при прокрутке', Math.abs(rail.top - rail.headerBottom) <= 2 && rail.bottom <= rail.viewport && rail.scrollY === 800, JSON.stringify(rail));
  await shot('05-rail-pinned.png');
  await page.evaluate(() => document.getElementById('e2e-spacer').remove());

  // 8. Theme toggle (follows system by default)
  const themeButton = page.getByRole('button', { name: /Тема: .*Переключить/ });
  for (let attempt = 0; attempt < 3 && !(await page.evaluate(() => document.documentElement.classList.contains('dark'))); attempt += 1) {
    await themeButton.click();
    await page.waitForTimeout(150);
  }
  check('тема переключается вручную', await page.evaluate(() => document.documentElement.classList.contains('dark')));
  for (let attempt = 0; attempt < 3 && (await page.evaluate(() => document.documentElement.classList.contains('dark'))); attempt += 1) {
    await themeButton.click();
    await page.waitForTimeout(150);
  }
  check('тема возвращается обратно', await page.evaluate(() => !document.documentElement.classList.contains('dark')));
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(200);
  await shot('06-dark.png');

  // 9. Phone width: no horizontal scroll
  await page.setViewportSize({ width: 375, height: 812 });
  await page.waitForTimeout(400);
  const width = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth }));
  check('телефон 375px: нет горизонтальной прокрутки', width.scroll <= width.client, JSON.stringify(width));
  await shot('07-phone.png');

  // 10. Строка истории открывается кликом в любом месте, а не только по названию
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.waitForTimeout(300);
  await page.locator('nav button', { hasText: 'История' }).first().click();
  await page.waitForTimeout(600);
  const row = page.locator('li[data-item]').first();
  check('у строки истории курсор-указатель', (await row.evaluate((el) => getComputedStyle(el).cursor)) === 'pointer');
  const date = await row.locator('div.mt-0\\.5').first().boundingBox();
  await page.mouse.click(date.x + 6, date.y + 6);
  await page.waitForTimeout(900);
  check('клик по дате в строке открыл встречу', /выжимка/i.test(await screen()));
  await shot('08-row-click.png');

  // 11. Режимы: у готовых выжимок галочка, у остальных её нет, и сказано про плату
  const ticks = await page.evaluate(() => [...document.querySelectorAll('button')]
    .filter((b) => /ОТВЕТ|Решения и задачи|Договорённости сторон|Краткий пересказ/.test(b.innerText))
    .map((b) => ({ label: b.innerText.trim(), ticks: b.querySelectorAll('svg').length })));
  const made = ticks.filter((t) => t.ticks > 0).map((t) => t.label);
  const notMade = ticks.filter((t) => t.ticks === 0).map((t) => t.label);
  check('у готовых режимов на чипе галочка', made.length >= 2, made.join(', '));
  check('у режима без выжимки галочки нет', notMade.length >= 1, notMade.join(', '));
  check('рядом с режимами сказано, что новый режим платный', /С галочкой/.test(await screen()));

  // 12. Настройки: оглавление разделов и сохранение, видимое без прокрутки
  await page.getByRole('button', { name: 'Настройки', exact: true }).first().click();
  await page.locator('#settings-panel').waitFor();
  await page.waitForTimeout(500);
  // The form saves itself: the old «Сохранить настройки» button is gone, and the save
  // state next to the index says whether a change went out.
  const settingsShape = await page.evaluate(() => {
    const panel = document.querySelector('#settings-panel');
    const state = panel.querySelector('[data-save-state]');
    const r = state ? state.getBoundingClientRect() : null;
    return {
      sections: Boolean(panel.querySelector('nav')),
      anchors: panel.querySelectorAll('[id^="settings-"]').length,
      saveVisible: r ? r.top >= 0 && r.bottom <= window.innerHeight : false,
    };
  });
  check('в настройках есть оглавление разделов', settingsShape.sections, JSON.stringify(settingsShape));
  check('у разделов есть якоря для перехода', settingsShape.anchors >= 10, String(settingsShape.anchors));
  check('состояние сохранения видно без прокрутки', settingsShape.saveVisible);

  // 12b. Распознавание: по умолчанию локальное, и переключение сначала спрашивает
  const sttLocal = await screen();
  check('в настройках есть раздел распознавания и по умолчанию он локальный',
    /Распознавание речи/i.test(sttLocal) && /GigaAM v3 работает на процессоре/.test(sttLocal));
  await page.locator('label', { hasText: 'Удалённый сервис' }).first().click();
  await page.waitForTimeout(300);
  const sttRemote = await screen();
  check('переключение на удалённый сервис сначала спрашивает, что запись уйдёт из компьютера',
    /Отправлять запись в удалённый сервис\?/.test(sttRemote));
  await page.getByRole('button', { name: 'Оставить на этом Mac' }).click();
  await page.waitForTimeout(200);
  await shot('09-settings-sections.png');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);

  // 13. Правка реплики: редактор закрывается только после ответа API. A short
  // single-voice synthetic clip may produce no diarization segments; the dedicated
  // UI regression covers the editor with a segmented fixture.
  const editTurn = page.getByRole('button', { name: 'Поправить реплику' }).first();
  if (await editTurn.count()) {
    await page.route('**/api/retranscript', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 1200));
      await route.continue();
    });
    await editTurn.click();
    await page.waitForTimeout(200);
    await page.locator('textarea').first().fill('Проверка е2е: реплика исправлена вручную.');
    await page.getByRole('button', { name: 'Сохранить правку' }).click();
    await page.waitForTimeout(400);
    const duringSave = await page.evaluate(() => ({
      editorOpen: [...document.querySelectorAll('textarea')].some((t) => t.value.includes('Проверка е2е')),
      saving: /Сохраняем/.test(document.body.innerText),
    }));
    check('во время сохранения правки редактор остаётся открытым', duringSave.editorOpen);
    check('во время сохранения сказано «Сохраняем…»', duringSave.saving);
    await page.waitForTimeout(3000);
    check('после ответа правка на месте и редактор закрыт',
      (await screen()).includes('Проверка е2е') && !(await page.evaluate(() => [...document.querySelectorAll('textarea')].length > 0)));
    await page.unroute('**/api/retranscript');
  } else {
    check('правка реплики: пропущена для аудио без сегментов', true);
  }

  // 14. Browser console
  check('в консоли браузера нет ошибок', consoleErrors.length === 0, consoleErrors.slice(0, 2).join(' | ').slice(0, 300));

  // 15. Stored state: both summaries on disk with their own replies
  stored = await session();
  const replies = Object.values(stored.summaries).map((item) => item.reply || '');
  check('на диске обе выжимки с текстом своих ответов', replies.some((t) => t.includes('ОТВЕТ-1')) && replies.some((t) => t.includes('ОТВЕТ-2')));
  console.log(`обращений к заглушке за прогон: ${await stubCalls()}`);
  await page.close();
}

async function main() {
  if (!audio || !existsSync(audio)) {
    console.error('Укажите запись: E2E_AUDIO=/path/to/call.wav npm run e2e');
    return 2;
  }
  if (!existsSync(chromePath)) {
    console.error(`Не найден браузер: ${chromePath} (задайте E2E_CHROME)`);
    return 2;
  }
  if (bundled && !existsSync(bundledSidecar)) {
    console.error('Собранного приложения нет: сначала desktop/build.sh --mac');
    return 2;
  }
  const dataDir = mkdtempSync(path.join(os.tmpdir(), 'protokol-e2e-'));
  writeFileSync(path.join(dataDir, '.env'), '');
  mkdirSync(shots, { recursive: true });
  const stub = await startStub(await freePort());
  const stubUrl = `http://127.0.0.1:${stub.address().port}`;
  const port = await freePort();
  const base = `http://127.0.0.1:${port}`;
  const sidecar = startSidecar({ port, envFile: path.join(dataDir, '.env'), stubUrl, bundled });
  const sidecarLog = [];
  sidecar.stdout.on('data', (chunk) => sidecarLog.push(chunk.toString()));
  sidecar.stderr.on('data', (chunk) => sidecarLog.push(chunk.toString()));
  let browser = null;
  try {
    await waitForHealth(base);
    browser = await chromium.launch({ executablePath: chromePath, headless: true });
    await runChecks(browser, base, stubUrl);
  } catch (error) {
    console.error('E2E остановлен:', String(error.message || error).slice(0, 400));
    console.error(sidecarLog.join('').split('\n').slice(-20).join('\n'));
    return 2;
  } finally {
    if (browser) await browser.close().catch(() => {});
    sidecar.kill('SIGTERM');
    stub.close();
    rmSync(dataDir, { recursive: true, force: true });
  }
  const failed = results.filter((result) => !result.ok);
  console.log(`\n${results.length - failed.length} из ${results.length} проверок прошли`);
  return failed.length ? 1 : 0;
}

process.exitCode = await main();
