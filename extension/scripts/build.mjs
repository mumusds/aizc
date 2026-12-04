// Builds the WebExtension into dist/: the manifest plus _locales generated from contracts/i18n,
// so no user-visible text lives in the extension source (D19, docs/37), and design/tokens.css itself,
// the one set of tokens the web app uses too (docs/39 §4).
import { copyFile, mkdir, readFile, rm, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const extensionRoot = path.resolve(import.meta.dirname, '..');
const repoRoot = path.resolve(extensionRoot, '..');
// contracts/i18n catalog -> WebExtension locale folder (Chromium and Firefox use the same names).
const LOCALES = { en: 'en', 'zh-CN': 'zh_CN' };

const readJson = async (file) => JSON.parse(await readFile(file, 'utf8'));

// WebExtension message names allow only [A-Za-z0-9_@], so "app.full_name" becomes "app_full_name".
function messageIndex(catalog) {
  const index = new Map();
  for (const key of Object.keys(catalog)) {
    const name = key.replaceAll('.', '_');
    if (index.has(name))
      throw new Error(`i18n keys ${index.get(name)} and ${key} map to the same message name ${name}`);
    index.set(name, key);
  }
  return index;
}

export async function build({
  outDir = path.join(extensionRoot, 'dist'),
  manifestFile = path.join(extensionRoot, 'src/manifest.json'),
} = {}) {
  const manifest = await readJson(manifestFile);
  const names = [...new Set(JSON.stringify(manifest).match(/__MSG_\w+?__/g) ?? [])].map((m) => m.slice(6, -2));
  const locales = {};
  for (const [catalogName, folder] of Object.entries(LOCALES)) {
    const catalog = await readJson(path.join(repoRoot, 'contracts/i18n', `${catalogName}.json`));
    const index = messageIndex(catalog);
    locales[folder] = Object.fromEntries(
      names.map((name) => {
        const key = index.get(name);
        if (!key)
          throw new Error(`manifest uses __MSG_${name}__ but contracts/i18n/${catalogName}.json has no such key`);
        return [name, { message: catalog[key] }];
      }),
    );
  }
  await rm(outDir, { recursive: true, force: true });
  await mkdir(outDir, { recursive: true });
  await writeFile(path.join(outDir, 'manifest.json'), JSON.stringify(manifest, null, 2) + '\n');
  await copyFile(path.join(repoRoot, 'design/tokens.css'), path.join(outDir, 'tokens.css'));
  for (const [folder, messages] of Object.entries(locales)) {
    await mkdir(path.join(outDir, '_locales', folder), { recursive: true });
    await writeFile(path.join(outDir, '_locales', folder, 'messages.json'), JSON.stringify(messages, null, 2) + '\n');
  }
  return { outDir, messages: names };
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  const { outDir, messages } = await build();
  console.log(`extension built in ${path.relative(repoRoot, outDir)} with ${messages.length} messages`);
}
