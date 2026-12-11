// Interface regressions that need no sidecar and no models: the built interface (web/dist)
// is served with a small in-memory stand-in for /api, so each check controls exactly what
// the settings say.
//
//   npm run build && npm run e2e:ui
//
// Covers: the privacy line in each settings state, the confirmation before an unsafe
// switch, S3 save → reload, Return/Escape/focus, ⌘G, the standalone settings window, 175 %
// zoom without horizontal overflow, print without controls, reduced motion, the file-only
// onboarding, the split reverse map, the export labels and the speaker redistribution
// (cancel, failure, success and the stale-summary mark).
//
// Optional: E2E_CHROME (browser executable, default Google Chrome).
import { existsSync, readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';

const here = path.dirname(fileURLToPath(import.meta.url));
const dist = path.resolve(here, '..', 'dist');
const chromePath = process.env.E2E_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

const results = [];
const check = (name, ok, detail = '') => {
  results.push({ name, ok: Boolean(ok) });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? `  (${detail})` : ''}`);
};

// ------------------------------------------------------------------ the fake API
const REAL_NAME = 'Иван Петров';
const REAL_PHONE = '+7 916 123-45-67';

function baseSettings() {
  return {
    has_key: true,
    key_state: 'valid',
    key_hint: 'sk-…abcd',
    model: 'test/model',
    base_url: 'https://openrouter.ai/api/v1',
    key_page: '',
    models_page: '',
    preset: 'decisions',
    extra: '',
    presets: [
      { key: 'decisions', label: 'Решения и задачи' },
      { key: 'brief', label: 'Краткий пересказ' },
    ],
    saved_keys: {},
    retention_days: 30,
    mask_pii: true,
    theme: 'light',
    ui_language: 'ru',
    text_scale: 1,
    stt_engine: 'local',
    stt_remote_url: '',
    stt_remote_model: '',
    stt_remote_provider: 'openai',
    stt_remote_key_hint: '',
    policy: { managed: false, lock_settings: false, allow_export: true },
  };
}

function session() {
  const first = `${REAL_NAME}: позвоните мне по номеру ${REAL_PHONE}, обсудим договор.`;
  const second = 'Договор обсудим, договор подпишем.';
  const transcript = `${first}\n${second}`;
  const masked = '[PERSON_1]: позвоните мне по номеру [PHONE_1], обсудим договор.\nДоговор обсудим, договор подпишем.';
  return {
    id: 'sess-1',
    name: 'Созвон по договору',
    createdAt: '2026-11-20T10:00:00.000Z',
    summaries: {},
    analysis: {
      cache_key: 'saved-audio-key',
      transcript,
      masked_text: masked,
      entity_map: { PERSON_1: REAL_NAME, PHONE_1: REAL_PHONE },
      entities: [
        { token: 'PERSON_1', type: 'PERSON', label: 'PERSON', start: 0, end: REAL_NAME.length, text: REAL_NAME, score: 1 },
      ],
      segments: [
        { speaker: 0, label: null, start: 0, end: 5, text: first, offset: 0 },
        { speaker: 1, label: null, start: 5, end: 9, text: second, offset: first.length + 1 },
      ],
      duration_sec: 9,
      timings: {},
      cached: false,
      stt_engine: 'local',
    },
  };
}

const api = {
  settings: baseSettings(),
  s3: { endpoint: '', region: '', bucket: '', key_id: '', has_secret: false, secret_hint: '', configured: false },
  sessions: [session()],
  posts: [],
  s3Tests: 0,
  // /api/rediarize: 'ok' answers with three speakers, 'fail' with a 500, and
  // `delay` holds the answer long enough to see the busy state.
  rediarize: { mode: 'ok', delay: 0, calls: [] },
  summarizeCalls: [],
  mcpInstalled: {},
  mcpInstallCalls: [],
  mcpInstallDelay: 0,
  reset(patch = {}) {
    this.settings = { ...baseSettings(), ...patch };
    if (patch.has_key === false && !patch.key_state) this.settings.key_state = 'missing';
    this.s3 = { endpoint: '', region: '', bucket: '', key_id: '', has_secret: false, secret_hint: '', configured: false };
    this.sessions = [session()];
    this.posts = [];
    this.s3Tests = 0;
    this.rediarize = { mode: 'ok', delay: 0, calls: [] };
    this.summarizeCalls = [];
    this.mcpInstalled = {};
    this.mcpInstallCalls = [];
    this.mcpInstallDelay = 0;
  },
};

const SPLIT_TAIL = 'договор подпишем.';

/** The stored analysis with its second turn split between two new voices. */
function rediarized() {
  const analysis = structuredClone(session().analysis);
  const [first, second] = analysis.segments;
  const head = second.text.slice(0, second.text.length - SPLIT_TAIL.length - 1);
  analysis.segments = [
    first,
    { ...second, speaker: 1, end: 7, text: head },
    { ...second, speaker: 2, start: 7, text: SPLIT_TAIL, offset: second.offset + head.length + 1 },
  ];
  return analysis;
}

function readBody(req) {
  return new Promise((resolve) => {
    let raw = '';
    req.on('data', (chunk) => (raw += chunk));
    req.on('end', () => {
      try {
        resolve(raw ? JSON.parse(raw) : {});
      } catch {
        resolve({});
      }
    });
  });
}

async function handleApi(req, res, url) {
  const send = (status, body) => {
    res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify(body));
  };
  const p = url.pathname;
  if (p === '/api/settings' && req.method === 'GET') return send(200, api.settings);
  if (p === '/api/settings' && req.method === 'POST') {
    const body = await readBody(req);
    api.posts.push(body);
    const { key, ...rest } = body;
    for (const [name, value] of Object.entries(rest)) {
      if (value === null || value === undefined) continue;
      if (name === 'stt_remote_key') continue;
      api.settings[name] = value;
    }
    return send(200, { ok: true, detail: '', settings: api.settings });
  }
  if (p === '/api/s3' && req.method === 'GET') return send(200, api.s3);
  if (p === '/api/s3' && req.method === 'POST') {
    const body = await readBody(req);
    api.s3 = {
      endpoint: body.endpoint,
      region: body.region,
      bucket: body.bucket,
      key_id: body.key_id,
      has_secret: Boolean(body.secret_key) || api.s3.has_secret,
      secret_hint: body.secret_key ? `${body.secret_key.slice(0, 3)}…` : api.s3.secret_hint,
      configured: Boolean(body.endpoint && body.bucket),
    };
    return send(200, api.s3);
  }
  if (p === '/api/s3/test') {
    api.s3Tests += 1;
    return send(200, { ok: true, detail: 'Бакет доступен' });
  }
  if (p === '/api/sessions' && req.method === 'GET') return send(200, api.sessions);
  if (p === '/api/sessions') {
    api.sessions = await readBody(req);
    return send(200, { ok: true });
  }
  if (p === '/api/rediarize' && req.method === 'POST') {
    const body = await readBody(req);
    api.rediarize.calls.push(body);
    if (api.rediarize.delay) await new Promise((resolve) => setTimeout(resolve, api.rediarize.delay));
    if (api.rediarize.mode === 'fail') return send(500, { detail: 'Аудио этой встречи больше нет в кэше' });
    return send(200, { analysis: rediarized(), summary_stale: true });
  }
  if (p === '/api/summarize' && req.method === 'POST') {
    const body = await readBody(req);
    api.summarizeCalls.push(body);
    return send(200, {
      reply: `НОВАЯ-${body.preset}`,
      reply_unmasked: `НОВАЯ-${body.preset}`,
      llm_model: 'test/model',
      preset: body.preset,
      tokens_in: 10,
      tokens_out: 10,
      cost: { input: null, output: null, total: null },
      timings: {},
      warnings: [],
    });
  }
  if (p === '/api/local-models') {
    return send(200, {
      ready: true,
      allowed: true,
      folder: '/tmp',
      models: [{ id: 'diarization', title: 'Спикеры', required: false, installed: true, size: 1 }],
    });
  }
  if (p === '/api/health') return send(200, { filevault: true, license: null, policy: { managed: false, errors: [] }, retention_days: 30 });
  if (p === '/api/formats') return send(200, { audio: ['WAV', 'MP3'] });
  if (p === '/api/presets') return send(200, api.settings.presets.map((item) => ({ ...item, body: '', builtin: true })));
  if (p === '/api/estimate') return send(200, { tokens_in: 10, tokens_out: 10, requests: 1, total: 0.01, currency: 'USD' });
  if (p === '/api/folders' || p === '/api/dictations' || p === '/api/models' || p === '/api/local-llm/probe') return send(200, []);
  if (p === '/api/calendar/upcoming') return send(200, { events: [] });
  if (p === '/api/app/update') return send(200, { update_available: false, current_version: '1.2.2' });
  if (p === '/api/local-llm/runner') return send(200, { llama_server_available: false, running: false, gguf_files: [] });
  if (p === '/api/logs') return send(200, { problems: [], counts: {} });
  if (p === '/api/sounds') return send(200, { theme: 'none', sets: [] });
  if (p === '/api/mcp/config' && req.method === 'GET') return send(200, {});
  if (p === '/api/mcp/install' && req.method === 'GET') return send(200, api.mcpInstalled);
  if (p === '/api/mcp/install' && req.method === 'POST') {
    const body = await readBody(req);
    api.mcpInstallCalls.push(body);
    if (api.mcpInstallDelay) await new Promise((resolve) => setTimeout(resolve, api.mcpInstallDelay));
    api.mcpInstalled[body.target] = true;
    return send(200, { ok: true });
  }
  return send(200, {});
}

const MIME = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.json': 'application/json' };

function startServer() {
  const server = createServer(async (req, res) => {
    const url = new URL(req.url, 'http://127.0.0.1');
    if (url.pathname.startsWith('/api/')) return handleApi(req, res, url);
    let file = path.join(dist, decodeURIComponent(url.pathname));
    if (!file.startsWith(dist) || !existsSync(file) || url.pathname === '/') file = path.join(dist, 'index.html');
    res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream' });
    res.end(readFileSync(file));
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)));
}

// ------------------------------------------------------------------ the checks
async function newPage(browser, base, { onboarded = true, viewport = { width: 1280, height: 900 }, desktop = null } = {}) {
  const context = await browser.newContext({ viewport, locale: 'ru-RU', acceptDownloads: true });
  await context.addInitScript(({ onboarded, desktop }) => {
    if (onboarded) localStorage.setItem('protokol.onboarded', '1');
    else localStorage.removeItem('protokol.onboarded');
    if (desktop) {
      window.__desktopCalls = [];
      window.protokolDesktop = {
        setRecording: () => {},
        onTrayAction: () => () => {},
        getPermissionsStatus: async () => desktop.permissions,
        requestMicrophonePermission: async () => false,
        closeSettingsWindow: () => window.__desktopCalls.push('closeSettingsWindow'),
      };
    }
  }, { onboarded, desktop });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  await page.goto(`${base}/`, { waitUntil: 'networkidle' });
  return { page, context };
}

const screenText = (page) => page.evaluate(() => document.body.innerText || '');
const noOverflow = (page) =>
  page.evaluate(() => {
    const el = document.documentElement;
    return { scroll: el.scrollWidth, client: el.clientWidth, ok: el.scrollWidth <= el.clientWidth + 1 };
  });

async function openDocument(page) {
  await page.locator('nav button', { hasText: 'История' }).first().click();
  await page.locator('li[data-item] button').first().click();
  await page.getByRole('heading', { name: 'Созвон по договору' }).waitFor();
}

async function openSettings(page) {
  await page.locator('.rail').getByRole('button', { name: 'Настройки' }).click();
  await page.locator('#settings-panel').waitFor();
  await page.waitForTimeout(300);
}

async function privacyStates(browser, base) {
  for (const [patch, mode, mustSay] of [
    [{}, 'local-masked', /на этом компьютере/],
    [{ stt_engine: 'remote' }, 'remote-stt', /внешнем сервисе/],
    [{ mask_pii: false }, 'unmasked', /Маскирование выключено/],
    [{ stt_engine: 'remote', mask_pii: false }, 'remote-stt-unmasked', /маскирование выключено/],
  ]) {
    api.reset(patch);
    const { page, context } = await newPage(browser, base);
    const badge = page.locator('[data-privacy]');
    const got = await badge.getAttribute('data-privacy').catch(() => null);
    const text = await badge.innerText().catch(() => '');
    check(`приватность: состояние ${mode}`, got === mode && mustSay.test(text), `${got}: ${text}`);
    check(`приватность: нет безусловного «ПДн не покидают устройство» (${mode})`, !(await screenText(page)).includes('ПДн не покидают устройство'));
    await context.close();
  }
}

async function unsafeSwitches(browser, base) {
  api.reset();
  const { page, context } = await newPage(browser, base);
  await openSettings(page);

  await page.locator('label', { hasText: 'Удалённый сервис' }).first().click();
  const dialog = page.getByRole('alertdialog');
  await dialog.waitFor();
  check('удалённое распознавание: сначала вопрос', await dialog.isVisible());
  await page.waitForTimeout(900);
  check('удалённое распознавание: без ответа ничего не сохранено как remote',
    !api.posts.some((body) => body.stt_engine === 'remote') && api.settings.stt_engine === 'local',
    JSON.stringify(api.posts.map((b) => b.stt_engine).filter(Boolean)));
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);
  check('Escape закрыл только диалог, настройки остались', !(await dialog.isVisible()) && (await page.locator('#settings-panel').isVisible()));
  check('после отказа выбрано «На этом Mac»', await page.locator('input[type=radio][value=local]').first().isChecked().catch(() => false));

  // Masking off asks too, and a refusal leaves it on.
  const mask = page.locator('#mask-pii-cb');
  await mask.click({ force: true });
  await dialog.waitFor();
  await page.getByRole('button', { name: 'Оставить включённым' }).click();
  await page.waitForTimeout(900);
  check('отключение маскирования: отказ оставляет включённым',
    (await mask.isChecked()) && api.settings.mask_pii === true && !api.posts.some((b) => b.mask_pii === false));
  await mask.click({ force: true });
  await dialog.waitFor();
  await page.getByRole('button', { name: 'Да, выключить' }).click();
  await page.waitForTimeout(900);
  check('отключение маскирования: после подтверждения сохранено', api.settings.mask_pii === false);
  await context.close();
}

async function s3Persists(browser, base) {
  api.reset();
  let { page, context } = await newPage(browser, base);
  await openSettings(page);
  const s3 = page.locator('#settings-s3');
  await s3.scrollIntoViewIfNeeded();
  const fields = s3.locator('input');
  await fields.nth(0).fill('https://s3.example.test');
  await fields.nth(1).fill('eu-1');
  await fields.nth(2).fill('meetings');
  await fields.nth(3).fill('KEYID');
  await fields.nth(4).fill('SECRET123');
  await s3.getByRole('button', { name: 'Проверить S3' }).click();
  await page.waitForTimeout(400);
  check('S3: проверка ушла в /api/s3/test', api.s3Tests === 1);
  check('S3: до кнопки ничего не записано', api.s3.endpoint === '');
  await s3.getByRole('button', { name: 'Сохранить S3' }).click();
  await page.locator('[data-s3-state="saved"]').waitFor();
  check('S3: «Сохранить S3» записал раздел', api.s3.endpoint === 'https://s3.example.test' && api.s3.bucket === 'meetings');
  await context.close();
  ({ page, context } = await newPage(browser, base));
  await openSettings(page);
  const again = page.locator('#settings-s3 input');
  check('S3: после перезапуска поля на месте',
    (await again.nth(0).inputValue()) === 'https://s3.example.test' && (await again.nth(2).inputValue()) === 'meetings');
  check('S3: нет противоречивой фразы про несуществующую кнопку', !(await screenText(page)).includes('У этого раздела своя кнопка'));
  await context.close();
}

async function keyboard(browser, base) {
  api.reset();
  const { page, context } = await newPage(browser, base);
  await openDocument(page);
  const search = page.locator('input[aria-label="Поиск по расшифровке"]');
  await search.fill('договор');
  await page.waitForTimeout(200);
  const counter = () => page.locator('[role=search]').innerText();
  check('поиск: найдено несколько совпадений', /1 из [2-9]/.test(await counter()), await counter());

  // Return on a focused button belongs to the button.
  const fold = page.getByRole('button', { name: /Свернуть всё|Развернуть всё/ });
  const before = await fold.innerText();
  await fold.focus();
  await page.keyboard.press('Enter');
  await page.waitForTimeout(200);
  check('Return на кнопке нажимает кнопку, а не листает поиск',
    (await fold.innerText()) !== before && /1 из/.test(await counter()), `${before} → ${await fold.innerText()}; ${await counter()}`);

  await page.keyboard.press('Meta+g');
  await page.waitForTimeout(150);
  check('⌘G — следующее совпадение', /2 из/.test(await counter()), await counter());
  await page.keyboard.press('Shift+Meta+g');
  await page.waitForTimeout(150);
  check('⇧⌘G — предыдущее совпадение', /1 из/.test(await counter()), await counter());

  // Settings opened from the keyboard, closed with Escape: the focus comes back.
  const railSettings = page.locator('.rail').getByRole('button', { name: 'Настройки' });
  await railSettings.focus();
  await page.keyboard.press('Enter');
  await page.locator('#settings-panel').waitFor();
  await page.waitForTimeout(200);
  check('после открытия раздела фокус на его заголовке или внутри него',
    await page.evaluate(() => Boolean(document.activeElement && document.activeElement !== document.body)));
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);
  const focused = await page.evaluate(() => document.activeElement?.textContent?.trim() || '');
  check('Escape закрыл настройки и вернул фокус на кнопку «Настройки»',
    !(await page.locator('#settings-panel').isVisible().catch(() => false)) && /Настройки/.test(focused), focused);

  // The live region exists and speaks.
  check('есть общая polite-область для объявлений', (await page.locator('[data-announcer][aria-live=polite]').count()) === 1);
  await context.close();
}

async function standalone(browser, base) {
  api.reset();
  const { page, context } = await newPage(browser, base, {
    desktop: { permissions: { microphone: 'granted', accessibility: true } },
  });
  await page.goto(`${base}/?settings=1`, { waitUntil: 'networkidle' });
  await page.locator('#settings-panel').waitFor();
  check('?settings=1: только настройки, без бокового меню', (await page.locator('.rail').count()) === 0);
  check('?settings=1: нет кнопки темы и «Новая встреча» из верхней панели',
    (await page.getByRole('button', { name: /Тема:/ }).count()) === 0 && (await page.getByRole('button', { name: 'Новая встреча' }).count()) === 0);
  await page.locator('.standalone-settings').getByRole('button', { name: 'Закрыть', exact: true }).first().click();
  check('?settings=1: «Закрыть» зовёт closeSettingsWindow', (await page.evaluate(() => window.__desktopCalls)).includes('closeSettingsWindow'));
  await context.close();
}

async function zoomOverflow(browser, base) {
  api.reset({ text_scale: 1.75 });
  for (const width of [1280, 1024, 900]) {
    const { page, context } = await newPage(browser, base, { viewport: { width, height: 900 } });
    await page.waitForTimeout(300);
    const home = await noOverflow(page);
    check(`175% при ${width}px: Главная без горизонтальной прокрутки`, home.ok, JSON.stringify(home));
    await openSettings(page);
    const settings = await noOverflow(page);
    check(`175% при ${width}px: Настройки без горизонтальной прокрутки`, settings.ok, JSON.stringify(settings));
    await page.keyboard.press('Escape');
    await openDocument(page);
    const doc = await noOverflow(page);
    check(`175% при ${width}px: документ без горизонтальной прокрутки`, doc.ok, JSON.stringify(doc));
    await context.close();
  }
}

async function printAndMotion(browser, base) {
  api.reset();
  const { page, context } = await newPage(browser, base);
  await openDocument(page);
  await page.emulateMedia({ media: 'print' });
  await page.waitForTimeout(200);
  const visibleControls = await page.evaluate(() =>
    [...document.querySelectorAll('button, input, select, textarea, [role=button]')]
      .filter((el) => el.offsetParent !== null || el.getClientRects().length > 0)
      .filter((el) => !el.matches('.fold-toggle, [data-print-keep]'))
      .map((el) => (el.getAttribute('aria-label') || el.textContent || el.tagName).trim().slice(0, 40)),
  );
  check('печать: нет кнопок и полей', visibleControls.length === 0, visibleControls.slice(0, 6).join(' | '));
  check('печать: нет боковой и верхней панели',
    await page.evaluate(() => ['.rail', '.macos-titlebar'].every((sel) => [...document.querySelectorAll(sel)].every((el) => getComputedStyle(el).display === 'none'))));
  await page.emulateMedia({ media: 'screen', reducedMotion: 'reduce' });
  const motion = await page.evaluate(() => {
    const probe = document.createElement('div');
    probe.className = 'animate-spin';
    document.querySelector('main').appendChild(probe);
    const spin = getComputedStyle(probe).animationName;
    const button = document.querySelector('main button');
    const transition = button ? parseFloat(getComputedStyle(button).transitionDuration) : 0;
    probe.remove();
    return { spin, transition };
  });
  check('Reduce Motion: вращение и пульсация выключены, переходы мгновенные', motion.spin === 'none' && motion.transition < 0.01, JSON.stringify(motion));
  await context.close();
}

async function onboarding(browser, base) {
  api.reset();
  const { page, context } = await newPage(browser, base, {
    onboarded: false,
    desktop: { permissions: { microphone: 'denied', accessibility: false } },
  });
  await page.locator('[data-onboarding]').waitFor();
  await page.getByRole('button', { name: 'Далее' }).click();
  const next = page.getByRole('button', { name: 'Далее' });
  check('онбординг: без разрешений «Далее» не заблокирован', await next.isEnabled());
  await page.getByRole('button', { name: 'Продолжить только с файлами' }).click();
  await page.waitForTimeout(300);
  check('онбординг: «Только файлы» ведёт на Главную', (await page.locator('[data-onboarding]').count()) === 0 && (await page.locator('[data-pick-files]').isVisible()));
  check('онбординг: фокус на выборе файлов', await page.evaluate(() => document.activeElement?.hasAttribute('data-pick-files') ?? false));
  await context.close();
}

async function reverseMapAndExport(browser, base) {
  api.reset();
  const { page, context } = await newPage(browser, base);
  await openDocument(page);
  await page.getByRole('button', { name: /Что уходит в модель/ }).click();
  await page.waitForTimeout(200);
  const outbound = await page.evaluate((name) => {
    const button = [...document.querySelectorAll('button')].find((b) => /Что уходит в модель/.test(b.textContent));
    const section = button.closest('section') || button.parentElement.parentElement;
    const text = section.innerText;
    const titles = [...section.querySelectorAll('[title]')].map((el) => el.getAttribute('title')).join(' ');
    return { leaks: text.includes(name) || titles.includes(name) };
  }, REAL_NAME);
  check('«Что уходит в модель» — только метки, без настоящих имён (и в подсказках)', !outbound.leaks);
  const reverseToggle = page.getByRole('button', { name: /Таблица замен/ });
  check('таблица замен — отдельный раздел, свёрнут по умолчанию', (await reverseToggle.getAttribute('aria-expanded')) === 'false');
  check('таблица замен подписана как локальная и не отправляемая', /никогда не отправляется/.test(await screenText(page)));
  await reverseToggle.click();
  check('таблица замен раскрывается по клику', (await page.locator('[data-reverse-map]').innerText()).includes(REAL_NAME));

  const txtBtn = page.getByRole('button', { name: 'Скачать .txt', exact: true });
  check('кнопки экспорта: лейбл не зависит от вида', (await txtBtn.count()) === 1);
  const boxBefore = await txtBtn.boundingBox();
  await page.getByRole('button', { name: 'Обезличенный', exact: true }).click();
  const boxAfter = await txtBtn.boundingBox();
  check(
    'кнопки экспорта не прыгают при переключении вида',
    boxBefore && boxAfter && Math.abs(boxBefore.x - boxAfter.x) < 1 && Math.abs(boxBefore.y - boxAfter.y) < 1 && Math.abs(boxBefore.width - boxAfter.width) < 1,
    `${boxBefore?.y} -> ${boxAfter?.y}`,
  );
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    txtBtn.click(),
  ]);
  const content = readFileSync(await download.path(), 'utf8');
  check('обезличенный .txt без настоящих имён и номеров', !content.includes(REAL_NAME) && !content.includes(REAL_PHONE) && content.includes('[PERSON_1]'));
  await context.close();
}

async function askNeedsModel(browser, base) {
  api.reset({ has_key: true, key_state: 'invalid' });
  const { page, context } = await newPage(browser, base);
  await page.locator('.rail').getByRole('button', { name: 'Спросить' }).click();
  await page.getByText(/отвечает через модель/).waitFor();
  check('Ask: отклонённый ключ не открывает форму', (await page.getByRole('heading', { name: 'Спросить по встречам' }).count()) === 0);
  check('Ask: причина ведёт в настройки', await page.locator('#settings-panel').isVisible());
  await context.close();

  api.reset({ has_key: true, key_state: 'unverified' });
  const second = await newPage(browser, base);
  await second.page.locator('.rail').getByRole('button', { name: 'Спросить' }).click();
  await second.page.getByText(/отвечает через модель/).waitFor();
  check('Ask: непроверенный ключ не открывает форму', (await second.page.getByRole('heading', { name: 'Спросить по встречам' }).count()) === 0);
  await second.context.close();
}

async function rediarizeSpeakers(browser, base) {
  api.reset();
  api.sessions[0].summaries = {
    decisions: {
      reply: '[PERSON_1] подпишет договор.',
      reply_unmasked: `${REAL_NAME} подпишет договор.`,
      llm_model: 'test/model',
      preset: 'decisions',
      tokens_in: 10,
      tokens_out: 10,
      cost: { input: null, output: null, total: null },
      timings: {},
    },
    brief: {
      reply: 'Краткая выжимка по старому разделению.',
      reply_unmasked: 'Краткая выжимка по старому разделению.',
      llm_model: 'test/model',
      preset: 'brief',
      tokens_in: 10,
      tokens_out: 10,
      cost: { input: null, output: null, total: null },
      timings: {},
    },
  };
  const before = JSON.stringify(api.sessions[0].analysis);
  const { page, context } = await newPage(browser, base);
  await openDocument(page);
  const count = page.locator('[data-speaker-count]');
  const form = page.locator('[data-rediarize]');
  const field = form.getByRole('spinbutton', { name: 'Спикеров:' });
  const stale = page.locator('[data-summary-stale]');
  check('спикеры: в шапке 2 спикера', /^2 спикера/.test((await count.innerText()).trim()), await count.innerText());

  await page.locator('[data-rediarize-open]').click();
  await form.waitFor();
  check('спикеры: «Изменить» открывает окно с текущим числом', (await field.inputValue()) === '2', await field.inputValue());
  check('спикеры: окно говорит, что текст не распознаётся заново и выжимку надо переделать',
    /не распознаётся повторно/.test(await form.innerText()) && /сделать заново/.test(await form.innerText()));

  await form.getByRole('button', { name: 'Отмена' }).click();
  await form.waitFor({ state: 'hidden' });
  check('спикеры: «Отмена» закрывает окно без запроса и без изменений',
    api.rediarize.calls.length === 0 && /^2 спикера/.test((await count.innerText()).trim()) && (await stale.count()) === 0);

  // A failure keeps the old split and says why, inside the editor.
  api.rediarize.mode = 'fail';
  await page.locator('[data-rediarize-open]').click();
  await field.fill('3');
  await form.getByRole('button', { name: 'Перераспределить' }).click();
  const failure = form.locator('[data-rediarize-error]');
  await failure.waitFor();
  check('спикеры: ошибка показана в окне с причиной', /больше нет в кэше/.test(await failure.innerText()), await failure.innerText());
  check('спикеры: после ошибки разделение прежнее',
    /^2 спикера/.test((await count.innerText()).trim()) && !(await screenText(page)).includes('Спикер 3') && (await stale.count()) === 0);
  await page.waitForTimeout(500);
  check('спикеры: после ошибки история не переписана', JSON.stringify(api.sessions[0].analysis) === before && !api.sessions[0].summary_stale);
  await form.getByRole('button', { name: 'Отмена' }).click();
  await form.waitFor({ state: 'hidden' });

  // Success: busy while it runs, one request however often it is submitted.
  api.rediarize = { mode: 'ok', delay: 800, calls: [] };
  await page.locator('[data-rediarize-open]').click();
  check('спикеры: после ошибки окно открывается чистым', (await form.locator('[data-rediarize-error]').count()) === 0);
  await field.fill('3');
  await form.getByRole('button', { name: 'Перераспределить' }).click();
  await page.waitForTimeout(150);
  const submit = form.locator('button[type=submit]');
  check('спикеры: во время запроса кнопка заблокирована и видно состояние',
    (await submit.isDisabled()) && /Перераспределяем спикеров/.test(await form.innerText()));
  await page.keyboard.press('Escape');
  check('спикеры: запущенный запрос нельзя закрыть по Escape',
    (await form.isVisible()) && (await form.getByRole('button', { name: 'Отмена' }).isDisabled())
      && (await page.getByRole('button', { name: 'Закрыть', exact: true }).count()) === 0);
  await page.evaluate(() => document.querySelector('[data-rediarize]')?.requestSubmit());
  await form.waitFor({ state: 'hidden' });
  check('спикеры: объявлено о завершении', /Спикеры перераспределены: 3/.test(await screenText(page)));
  check('спикеры: повторная отправка не ушла вторым запросом', api.rediarize.calls.length === 1, String(api.rediarize.calls.length));
  check('спикеры: запрос несёт встречу, число и текущий текст',
    api.rediarize.calls[0]?.session_id === 'sess-1' && api.rediarize.calls[0]?.speakers === 3
      && api.rediarize.calls[0]?.segments?.length === 2 && api.rediarize.calls[0]?.cache_key === undefined,
    JSON.stringify(api.rediarize.calls[0]));
  check('спикеры: в шапке 3 спикера', /^3 спикера/.test((await count.innerText()).trim()), await count.innerText());
  check('спикеры: в расшифровке появился третий голос', (await screenText(page)).includes('Спикер 3'));
  check('спикеры: над выжимкой предупреждение, выжимка на месте',
    (await stale.isVisible()) && /Распределение спикеров изменилось/.test(await stale.innerText()) && (await screenText(page)).includes(`${REAL_NAME} подпишет договор.`));
  await page.waitForTimeout(700);
  const saved = api.sessions[0];
  check('спикеры: история сохранила новое разделение и пометку', saved.summary_stale === true && saved.analysis.segments.length === 3,
    `${saved.summary_stale} / ${saved.analysis.segments.length}`);
  check('спикеры: устаревшими отмечены оба режима', JSON.stringify(saved.stale_summary_modes) === JSON.stringify(['decisions', 'brief']),
    JSON.stringify(saved.stale_summary_modes));

  // The mark survives a restart: it is read back from the history.
  const again = await newPage(browser, base);
  await openDocument(again.page);
  check('спикеры: пометка «устарела» сохраняется после перезапуска', await again.page.locator('[data-summary-stale]').isVisible());
  await again.context.close();

  // Regenerating one mode must not clear the warning for the other one.
  await page.getByRole('button', { name: 'Сделать выжимку заново' }).click();
  await page.getByRole('button', { name: 'Составить выжимку', exact: true }).click();
  await page.getByText('НОВАЯ-decisions', { exact: true }).waitFor();
  await page.waitForTimeout(500);
  check('спикеры: свежий режим без предупреждения, другой помечен устаревшим',
    (await stale.count()) === 0 && (await page.locator('[data-summary-stale-mode="brief"]').isVisible())
      && JSON.stringify(api.sessions[0].stale_summary_modes) === JSON.stringify(['brief']),
    JSON.stringify(api.sessions[0].stale_summary_modes));
  await page.getByRole('button', { name: /Краткий пересказ/ }).click();
  check('спикеры: у старого режима предупреждение видно', await stale.isVisible());
  await page.getByRole('button', { name: 'Изменить выжимку' }).click();
  await page.locator('label', { hasText: 'Краткий пересказ' }).click();
  await page.getByRole('button', { name: 'Составить выжимку', exact: true }).click();
  await page.getByText('НОВАЯ-brief', { exact: true }).waitFor();
  await page.waitForTimeout(500);
  check('спикеры: после всех режимов предупреждение снимается',
    (await stale.count()) === 0 && (await page.locator('[data-summary-stale-mode]').count()) === 0
      && api.sessions[0].summary_stale === false && api.sessions[0].stale_summary_modes.length === 0,
    JSON.stringify(api.sessions[0].stale_summary_modes));
  await context.close();

  // A one-voice transcript has no segments, but it is still a document whose
  // speaker count can be corrected.
  api.reset();
  api.sessions[0].analysis.segments = [];
  api.sessions[0].analysis.transcript = 'Запись с одним голосом.';
  const single = await newPage(browser, base);
  await openDocument(single.page);
  check('спикеры: у одноголосой записи доступно изменение числа',
    /^1 спикер/.test((await single.page.locator('[data-speaker-count]').innerText()).trim())
      && (await single.page.locator('[data-rediarize-open]').isVisible()));
  await single.context.close();

  // In a two-channel document the header counts «Вы», but the editor asks only
  // for the other side and starts from its current count.
  api.reset();
  api.sessions[0].analysis.dual_channel = true;
  api.sessions[0].analysis.segments = [
    { speaker: 0, label: 'Иван', start: 0, end: 4, text: 'Микрофон.', offset: 0 },
    { speaker: 1, label: 'Собеседник 1', start: 4, end: 9, text: 'Собеседник.', offset: 11 },
  ];
  const dual = await newPage(browser, base);
  await openDocument(dual.page);
  await dual.page.locator('[data-rediarize-open]').click();
  const dualForm = dual.page.locator('[data-rediarize]');
  const dualField = dualForm.getByRole('spinbutton', { name: 'Собеседников:' });
  check('спикеры: двуканальная запись спрашивает число собеседников, не включая «Вы»',
    (await dualField.inputValue()) === '1' && /сторона собеседников/.test(await dualForm.innerText()),
    await dualField.inputValue());
  await dual.context.close();
}

async function mcpClients(browser, base) {
  api.reset();
  api.mcpInstalled = { 'claude-code': true };
  api.mcpInstallDelay = 400;
  const { page, context } = await newPage(browser, base);
  await page.locator('.rail').getByRole('button', { name: 'Справка' }).click();
  await page.getByRole('button', { name: 'MCP-сервер', exact: true }).click();

  const installed = page.getByRole('button', { name: 'Claude Code', exact: true });
  await installed.waitFor();
  const shape = (button) => button.evaluate((el) => ({
    disabled: el.disabled,
    busy: el.getAttribute('aria-busy'),
    opacity: getComputedStyle(el).opacity,
    width: el.getBoundingClientRect().width,
    icons: el.querySelectorAll('svg').length,
  }));
  const before = await shape(installed);
  await installed.click();
  await page.waitForTimeout(80);
  const during = await shape(installed);
  check('MCP: клик по подключённому клиенту не мигает и не переустанавливает',
    api.mcpInstallCalls.length === 0 && !during.disabled && during.busy === null
      && during.opacity === before.opacity && Math.abs(during.width - before.width) < 0.5
      && during.icons === before.icons,
    JSON.stringify({ before, during, calls: api.mcpInstallCalls }));

  await page.waitForTimeout(400);
  const cursor = page.getByRole('button', { name: 'Cursor', exact: true });
  await cursor.click();
  await page.waitForFunction(() => {
    const button = [...document.querySelectorAll('button')].find((el) => el.textContent?.trim() === 'Cursor');
    return button && button.getAttribute('aria-busy') !== 'true' && button.querySelectorAll('svg').length === 2;
  });
  check('MCP: неподключённый клиент устанавливается и получает галочку',
    api.mcpInstallCalls.length === 1 && api.mcpInstallCalls[0]?.target === 'cursor' && api.mcpInstalled.cursor === true,
    JSON.stringify(api.mcpInstallCalls));
  await context.close();
}

async function english(browser, base) {
  api.reset({ ui_language: 'en', stt_engine: 'remote' });
  const { page, context } = await newPage(browser, base);
  const text = await page.locator('[data-privacy]').innerText();
  check('English: privacy badge is translated', /external service/i.test(text) && !/[А-Яа-я]/.test(text), text);
  await context.close();
}

async function main() {
  if (!existsSync(path.join(dist, 'index.html'))) {
    console.error('Нет web/dist: сначала npm run build');
    return 2;
  }
  if (!existsSync(chromePath)) {
    console.error(`Не найден браузер: ${chromePath} (задайте E2E_CHROME)`);
    return 2;
  }
  const server = await startServer();
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ executablePath: chromePath, headless: true });
  try {
    for (const step of [privacyStates, unsafeSwitches, s3Persists, keyboard, standalone, zoomOverflow, printAndMotion, onboarding, reverseMapAndExport, askNeedsModel, rediarizeSpeakers, mcpClients, english]) {
      try {
        await step(browser, base);
      } catch (error) {
        check(`${step.name}: прогон не упал`, false, String(error.message || error).slice(0, 300));
      }
    }
  } finally {
    await browser.close().catch(() => {});
    server.close();
  }
  const failed = results.filter((result) => !result.ok);
  console.log(`\n${results.length - failed.length} из ${results.length} проверок прошли`);
  return failed.length ? 1 : 0;
}

process.exitCode = await main();
