// Verifies that every static `t('...')` literal used by the React UI has an
// Urdu entry. Dynamic calls such as `t(active)` or `t(me?.role)` intentionally
// fall back to the English source value.
import { readFile } from 'node:fs/promises';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join } from 'node:path';

const here = dirname(fileURLToPath(import.meta.url));
const src = join(here, '..', 'src');
const { translate } = await import(pathToFileURL(join(src, 'i18n.js')).href);
const source = await readFile(join(src, 'App.jsx'), 'utf8');

const literals = new Set();
const pattern = /\bt\(\s*(['"])((?:\\.|(?!\1).)*)\1/g;
let match;
while ((match = pattern.exec(source))) {
  if (!match[2].includes('\\')) literals.add(match[2]);
}

const missing = [...literals].filter((text) => translate('UR', text) === text);

console.log(`i18n static literals: ${literals.size}`);
console.log(`missing Urdu entries: ${missing.length}`);
for (const text of missing) console.log(`  MISSING: ${JSON.stringify(text)}`);

if (missing.length) process.exit(1);
