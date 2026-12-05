// lib/email-copy.js: the Worker serves every language's config/email/<code>.json.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { EMAIL_COPY } from '../lib/email-copy.js';
import { LOCALES } from '../lib/locales.js';

test('every language in config/locales.json has its email dictionary imported', () => {
  assert.deepEqual(Object.keys(EMAIL_COPY).sort(), [...LOCALES].sort());
  for (const code of LOCALES) {
    const file = JSON.parse(readFileSync(new URL(`../config/email/${code}.json`, import.meta.url), 'utf8'));
    assert.deepEqual(EMAIL_COPY[code], file, code);
  }
});
