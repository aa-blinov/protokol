// The Russian string is the translation key, so a key that the dictionary does not carry
// renders Russian in an English window and breaks nothing else. This lists every `t('…')`
// and `t("…")` in web/src whose key is missing from lib/i18n/en.ts.
//
//   node e2e/i18n-check.mjs            # exit 1 when a key is missing
import { readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const src = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'src');

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const full = path.join(dir, name);
    if (statSync(full).isDirectory()) return walk(full);
    return /\.(svelte|ts)$/.test(name) && !full.includes(`${path.sep}i18n${path.sep}`) ? [full] : [];
  });
}

const dictionary = readFileSync(path.join(src, 'lib/i18n/en.ts'), 'utf8');
const keys = new Set();
for (const match of dictionary.matchAll(/^\s*"((?:[^"\\]|\\.)*)"\s*:/gm)) keys.add(JSON.parse(`"${match[1]}"`));

const missing = new Map();
const call = /\bt\(\s*(['"])((?:(?!\1)[^\\]|\\.)*)\1/g;
for (const file of walk(src)) {
  const text = readFileSync(file, 'utf8');
  for (const match of text.matchAll(call)) {
    const key = match[2].replace(/\\(['"\\])/g, '$1');
    if (!/[А-Яа-яЁё]/.test(key)) continue;
    if (!keys.has(key)) missing.set(key, path.relative(src, file));
  }
}

for (const [key, file] of missing) console.log(`${file}\t${key}`);
console.log(`\n${missing.size} missing`);
process.exitCode = missing.size ? 1 : 0;
