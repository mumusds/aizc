import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { build } from '../scripts/build.mjs';

const repoRoot = path.resolve(import.meta.dirname, '../..');
const readJson = async (file) => JSON.parse(await readFile(file, 'utf8'));

async function tempDir(t) {
  const dir = await mkdtemp(path.join(tmpdir(), 'techvault-extension-'));
  t.after(() => rm(dir, { recursive: true, force: true }));
  return dir;
}

test('the built manifest is MV3 and every visible string comes from contracts/i18n', async (t) => {
  const outDir = await tempDir(t);
  await build({ outDir });
  const manifest = await readJson(path.join(outDir, 'manifest.json'));
  assert.equal(manifest.manifest_version, 3);
  assert.equal(manifest.default_locale, 'en');
  for (const text of [manifest.name, manifest.short_name, manifest.description, manifest.action.default_title]) {
    assert.match(text, /^__MSG_\w+__$/);
  }
  for (const [catalogName, folder] of [
    ['en', 'en'],
    ['zh-CN', 'zh_CN'],
  ]) {
    const catalog = await readJson(path.join(repoRoot, 'contracts/i18n', `${catalogName}.json`));
    const messages = await readJson(path.join(outDir, '_locales', folder, 'messages.json'));
    assert.deepEqual(messages, {
      app_full_name: { message: catalog['app.full_name'] },
      app_name: { message: catalog['app.name'] },
      app_tagline: { message: catalog['app.tagline'] },
    });
  }
});

test('the extension ships design/tokens.css itself, the tokens the web app uses', async (t) => {
  const outDir = await tempDir(t);
  await build({ outDir });
  const shipped = await readFile(path.join(outDir, 'tokens.css'), 'utf8');
  assert.equal(shipped, await readFile(path.join(repoRoot, 'design/tokens.css'), 'utf8'));
});

test('a manifest placeholder with no catalog entry fails the build', async (t) => {
  const dir = await tempDir(t);
  const manifestFile = path.join(dir, 'manifest.json');
  await writeFile(manifestFile, JSON.stringify({ manifest_version: 3, name: '__MSG_no_such_message__' }));
  await assert.rejects(build({ outDir: path.join(dir, 'dist'), manifestFile }), /no_such_message/);
});
