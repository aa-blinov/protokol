// Screenshots for the README, taken from the current build with an invented meeting
// (web/e2e/demo/sessions.json: no real people, numbers or places).
//
//   npm run shots                         # writes docs/screenshots
//   SHOTS_OUT=/some/folder npm run shots  # any other folder
//   SHOTS_LANGUAGE=en npm run shots       # the interface in English, for the site
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright-core';
import { freePort, startSidecar, waitForHealth } from './sidecar.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, '..', '..');
const out = process.env.SHOTS_OUT || path.join(repo, 'docs/screenshots');
const chromePath = process.env.E2E_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const demo = JSON.parse(readFileSync(path.join(here, 'demo/sessions.json'), 'utf-8'));
// The site is in English, so its screenshots are taken from an English window: a page
// that describes an English interface over Russian pictures is a page nobody believes.
const language = process.env.SHOTS_LANGUAGE || 'en';
const browserLocale = language === 'en' ? 'en-US' : 'ru-RU';
const desktop = { viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2, locale: browserLocale };
const phone = { viewport: { width: 480, height: 900 }, deviceScaleFactor: 2, locale: browserLocale };
// The words the script itself clicks. Only the labels it reaches for are here, not the
// whole dictionary: the pictures show the rest.
const WORDS = language === 'en'
  ? {
      skip: /set up later|skip/i,
      history: /History/,
      settings: /^Settings$/,
      rename: /^Rename/i,
      search: 'Search the transcript',
      masked: /What goes to the model|Masked text/,
    }
  : {
      skip: /пропустить/i,
      history: /История/,
      settings: /^Настройки$/,
      rename: /^Переименовать/,
      search: 'Поиск по расшифровке',
      masked: /Что уходит в модель|Что уйдёт в модель|Обезличенный текст/,
    };
const session = 'казначейство.wav';
// The row shows the name without the suffix; the file name is only in a data attribute.
const title = session.replace(/\.(wav|mp3|m4a|ogg|flac|mp4|webm)$/i, '');

async function capture(browser, base) {
  const save = (page, name, options = {}) => page.screenshot({ path: path.join(out, name), ...options });
  // No reload between shots: the app opens on «Главная» and the list lives behind
  // «История», and the row carries the file name in a data attribute because the title
  // on screen has the suffix stripped.
  const open = async (page) => {
    const row = page.locator('li', { hasText: title }).first();
    if ((await row.count()) === 0) {
      await page.locator('nav button', { hasText: WORDS.history }).first().click();
      await page.waitForTimeout(600);
    }
    // The row is wrapped in a context menu, so a click on the row itself opens the menu.
    // The title is the control that opens the document.
    await row.getByText(title, { exact: false }).first().click();
    await page.getByText(/кредитн|credit line/i).first().waitFor();
    await page.waitForTimeout(400);
  };
  const setTheme = async (page, dark) => {
    for (let attempt = 0; attempt < 4; attempt += 1) {
      const isDark = await page.evaluate(() => document.documentElement.classList.contains('dark'));
      if (isDark === dark) return;
      await page.locator('button[aria-label^="Тема:"], button[aria-label^="Theme:"]').first().click();
      await page.waitForTimeout(250);
    }
  };
  const openSettings = async (page) => {
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.getByRole('button', { name: WORDS.settings }).click();
    await page.locator('#settings-panel').waitFor();
    await page.waitForTimeout(300);
  };

  // Empty history, before the invented meeting is loaded
  const mobile = await browser.newContext(phone);
  const mobilePage = await mobile.newPage();
  await mobilePage.goto(`${base}/`, { waitUntil: 'networkidle' });
  await save(mobilePage, 'app-empty-mobile.png');
  await mobile.close();

  const context = await browser.newContext(desktop);
  const page = await context.newPage();
  await page.goto(`${base}/`, { waitUntil: 'networkidle' });
  await save(page, 'app-empty.png');

  // The first screen a new profile shows is the onboarding; the rest of the shots are
  // of the app behind it.
  const skip = page.getByRole('button', { name: WORDS.skip }).first();
  if ((await skip.count()) > 0) {
    await skip.click();
    await page.waitForTimeout(400);
  }

  const put = await fetch(`${base}/api/sessions`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(demo),
  });
  if (!put.ok) throw new Error(`демо-история не записалась: ${put.status}`);

  // The history is read once at start and the app does not poll, so the page has to be
  // loaded again before the invented meeting is in the list.
  await page.reload({ waitUntil: 'networkidle' });
  await page.waitForTimeout(400);

  // Light theme: document, transcript, search, settings, history
  await open(page);
  await save(page, 'app-results.png');

  await page.getByText(/^Здравствуйте|^Hello/i).first()
    .evaluate((element) => element.scrollIntoView({ block: 'center' }));
  await page.waitForTimeout(200);
  await save(page, 'app-diarization.png');

  await page.evaluate(() => window.scrollTo(0, 0));
  const search = page.locator(`input[aria-label="${WORDS.search}"]`);
  await search.fill('график');
  await page.waitForTimeout(300);
  await save(page, 'app-search.png');
  await search.fill('');

  await openSettings(page);
  await save(page, 'app-settings.png', { fullPage: true });

  // What the provider receives: the masked text with its tokens. The section is folded
  // until it is asked for, so the shot opens it first.
  await open(page);
  const maskedHeading = page.getByText(WORDS.masked).first();
  if ((await maskedHeading.count()) > 0) {
    await maskedHeading.click();
    await page.waitForTimeout(400);
    // The heading sits at the fold; the tokens themselves are what the picture is for.
    await page.getByText('[PERSON_1]').first().scrollIntoViewIfNeeded();
    await page.waitForTimeout(300);
    await save(page, 'app-review.png');
  }

  await open(page);
  await page.locator('nav button', { hasText: WORDS.history }).first().click();
  await page.waitForTimeout(600);
  await page.locator('li', { hasText: title }).first().click({ button: 'right', position: { x: 8, y: 8 } });
  await page.waitForTimeout(300);
  const rename = page.getByText(WORDS.rename).first();
  if ((await rename.count()) > 0) await rename.click();
  await page.waitForTimeout(400);
  await save(page, 'app-history.png');

  // Dark theme: document and settings
  await open(page);
  await setTheme(page, true);
  await save(page, 'app-dark-results.png');
  await openSettings(page);
  await save(page, 'app-dark-settings.png', { fullPage: true });

  await context.close();
}

async function main() {
  if (!existsSync(chromePath)) {
    console.error(`Не найден браузер: ${chromePath} (задайте E2E_CHROME)`);
    return 2;
  }
  mkdirSync(out, { recursive: true });
  const dataDir = mkdtempSync(path.join(os.tmpdir(), 'protokol-shots-'));
  const port = await freePort();
  const base = `http://127.0.0.1:${port}`;
  writeFileSync(path.join(dataDir, '.env'), `UI_LANGUAGE=${language}\n`);
  const sidecar = startSidecar({ port, envFile: path.join(dataDir, '.env'), });
  let browser = null;
  try {
    await waitForHealth(base);
    browser = await chromium.launch({ executablePath: chromePath, headless: true });
    await capture(browser, base);
    console.log(`снимки записаны: ${out}`);
    return 0;
  } catch (error) {
    console.error('Снимки не сделаны:', String(error.message || error).slice(0, 400));
    return 2;
  } finally {
    if (browser) await browser.close().catch(() => {});
    sidecar.kill('SIGTERM');
    rmSync(dataDir, { recursive: true, force: true });
  }
}

process.exitCode = await main();
