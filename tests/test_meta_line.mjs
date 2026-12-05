import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// The home masthead status ("30 top stories · updated 2h ago") wraps only at
// its separators, so no language leaves part of a phrase alone on a line (the
// Korean "2시간 전 업데이트" used to end with "업데이트" by itself at 390px).

const CSS = fs.readFileSync(new URL('../web/front-page.css', import.meta.url), 'utf8');

function grab(html, name) {
  const start = html.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `missing ${name}`);
  let depth = 0;
  for (let k = html.indexOf('{', start); k < html.length; k++) {
    if (html[k] === '{') depth++;
    else if (html[k] === '}' && --depth === 0) return html.slice(start, k + 1);
  }
  throw new Error(`unterminated ${name}`);
}

function element(tag) {
  return {
    tag, className: '', textContent: '', children: [],
    append(...nodes) { this.children.push(...nodes); },
    replaceChildren() { this.children = []; },
  };
}

for (const page of ['index.html', 'ko/index.html', 'ru/index.html']) {
  test(`${page}: every status part is one unbreakable item between separators`, () => {
    const html = fs.readFileSync(new URL(`../web/${page}`, import.meta.url), 'utf8');
    const meta = element('p');
    const context = vm.createContext({
      document: { getElementById: () => meta, createElement: element },
    });
    vm.runInContext(grab(html, 'setMetaLine'), context);
    context.setMetaLine('상위 기사 30건 · 최근 24시간 기사 46건 더 · 2시간 전 업데이트');
    assert.deepEqual(
      meta.children.map((node) => [node.className, node.textContent]),
      [
        ['meta-part', '상위 기사 30건'],
        ['meta-sep', ' '],
        ['meta-part', '최근 24시간 기사 46건 더'],
        ['meta-sep', ' '],
        ['meta-part', '2시간 전 업데이트'],
      ],
    );
  });
}

test('a status part breaks inside only when it is wider than the line', () => {
  const rule = CSS.match(/\.meta-part \{([^}]*)\}/);
  assert.ok(rule, 'front-page.css styles .meta-part');
  assert.match(rule[1], /display:inline-block;/);
  assert.match(rule[1], /max-width:100%;/);
});
