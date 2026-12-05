// The welcome email (api/subscribe.js) draws every colour from config/email_theme.json.
import assert from 'node:assert/strict';
import test from 'node:test';

import THEME from '../config/email_theme.json' with { type: 'json' };
import { welcomeEmail } from '../api/subscribe.js';
import { LOCALES } from '../lib/locales.js';

const HEX = /(?<![&\w])#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b/g;

test('every colour the welcome email renders is a theme colour, light and dark', () => {
  const allowed = new Set(Object.values(THEME.colors).flat());
  const seen = new Set();
  for (const locale of LOCALES) {
    for (const slot of ['kst', 'us']) {
      for (const weeklyOnly of [false, true]) {
        for (const hex of welcomeEmail({ from: 'a@b.c', locale, slot, weeklyOnly }).html.match(HEX) || []) {
          assert.ok(allowed.has(hex.toLowerCase()), `${locale} ${slot}: ${hex}`);
          seen.add(hex.toLowerCase());
        }
      }
    }
  }
  for (const role of ['bg', 'text', 'accent']) {
    assert.ok(seen.has(THEME.colors[role][0]) && seen.has(THEME.colors[role][1]), role);
  }
});

test('the welcome email opens on the masthead and uses the language label face', () => {
  const mono = `font-family:${THEME.fonts.mono}`;
  const ink = THEME.colors.text[0];
  for (const [locale, face] of [['en', 'mono'], ['ru', 'mono'], ['ko', 'sans'], ['zh-tw', 'sans']]) {
    const { html } = welcomeEmail({ from: 'a@b.c', locale });
    assert.ok(html.includes(`border-top:3px solid ${ink}"></div><div class="w-ink" style="margin-top:2px;border-top:1px solid ${ink}"`), locale);
    assert.equal(html.includes(mono), face === 'mono', `${locale} label face`);
    assert.match(html, new RegExp(`<h1 [^>]*font-size:${THEME.type.display}px`), locale);
  }
});
