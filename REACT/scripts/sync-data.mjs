/**
 * Copy the shared ETL output into the app before dev/build.
 *
 * Vite refuses to import from outside the project root, and loosening
 * server.fs.allow to reach ../data would only fix dev -- the production build
 * still needs the JSON inside src/. Copying is the honest fix.
 */
import { copyFileSync, mkdirSync, existsSync, statSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, '../../SRC/data/financial.json');
const fonts = resolve(here, '../../SRC/assets/fonts.css');
const outDir = resolve(here, '../src/data');
const out = resolve(outDir, 'financial.json');
const fontOut = resolve(here, '../src/fonts.css');

if (!existsSync(src)) {
  console.error(`\n  Missing ${src}\n  Run:  python SRC/etl/build_data.py\n`);
  process.exit(1);
}

mkdirSync(outDir, { recursive: true });
copyFileSync(src, out);
console.log(`  data  -> src/data/financial.json (${(statSync(out).size / 1024).toFixed(0)} KB)`);

if (existsSync(fonts)) {
  copyFileSync(fonts, fontOut);
  console.log(`  fonts -> src/fonts.css (${(statSync(fontOut).size / 1024).toFixed(0)} KB)`);
} else {
  console.warn('  [warn] SRC/assets/fonts.css missing — run python SRC/etl/fetch_fonts.py');
}
