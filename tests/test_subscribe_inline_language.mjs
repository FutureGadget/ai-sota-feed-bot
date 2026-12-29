// The inline signup form's "Weekly only" link keeps the page's language and
// asks the signup page to preselect the weekly cadence.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../web/subscribe-inline.js', import.meta.url), 'utf8');

// Runs the real script on a page that holds one call to action, and returns
// the target of the form's options link. Static pages have no localHref();
// only the home page and the playbook define one.
async function optionsLink(href) {
  let form = null;
  const link = {
    dataset: { subscribePlacement: 'daily_end' },
    isConnected: true,
    hidden: false,
    closest: () => ({}),
    getAttribute: (name) => (name === 'href' ? href : null),
    setAttribute() {},
    insertAdjacentElement(_where, node) { form = node; },
  };
  const window = {};
  const context = vm.createContext({
    window,
    localStorage: { getItem: () => null, setItem() {} },
    fetch: async () => ({ ok: true, json: async () => ({ digest: { email_subscribe_enabled: true } }) }),
    document: {
      readyState: 'loading',
      documentElement: { lang: 'en' },
      addEventListener() {},
      createElement: () => ({ dataset: {}, addEventListener() {}, querySelector: () => null }),
    },
  });
  vm.runInContext(source, context);
  await window.llmDigestSubscribeInline.enhance({ querySelectorAll: () => [link] });
  assert.ok(form, 'the form replaces the link');
  return form.innerHTML.match(/<a href="([^"]*)"[^>]*data-subscribe-placement="daily_end_options"/)?.[1];
}

for (const href of ['/subscribe', '/ko/subscribe', '/ru/subscribe', '/zh-tw/subscribe']) {
  assert.equal(await optionsLink(href), `${href}?cadence=weekly`);
}

console.log('subscribe inline language tests passed');
