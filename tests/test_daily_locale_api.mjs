// /api/daily?locale=<code>: the newest recap in that language when its fresh
// translation is the same day as the English latest, else English.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { GET } from '../api/daily.js';

function fixture(t, { localizedDate } = {}) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'daily-locale-'));
  const oldCwd = process.cwd();
  t.after(() => {
    process.chdir(oldCwd);
    fs.rmSync(tmp, { recursive: true, force: true });
  });
  const write = (rel, value) => {
    const file = path.join(tmp, 'data', rel);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify(value));
  };
  write('daily/latest.json', { date: '2026-11-30', highlights: ['English'] });
  if (localizedDate) write('i18n/ru/latest/daily.json', { date: localizedDate, highlights: ['Русский'] });
  process.chdir(tmp);
}

const get = async (query) => (await GET(new Request(`http://localhost/api/daily${query}`))).json();

test('a fresh translation of the newest day is served in that language', async (t) => {
  fixture(t, { localizedDate: '2026-11-30' });
  const ru = await get('?locale=ru');
  assert.deepEqual(ru.highlights, ['Русский']);
  assert.deepEqual(ru.i18n, { locale: 'ru', translated: true });
  assert.deepEqual((await get('')).highlights, ['English']);
});

test('an older or missing translation falls back to English', async (t) => {
  fixture(t, { localizedDate: '2026-11-29' });
  const ru = await get('?locale=ru');
  assert.deepEqual(ru.highlights, ['English']);
  assert.deepEqual(ru.i18n, { locale: 'ru', translated: false });
  assert.deepEqual((await get('?locale=ko')).highlights, ['English']);
  assert.deepEqual((await get('?locale=xx')).highlights, ['English'], 'an unknown locale is plain English');
});
