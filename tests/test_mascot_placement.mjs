import test from 'node:test';
import assert from 'node:assert/strict';

import {
  REST, gesture, parseHome, serializeHome, homeFromRect, pickPerch, seat, seatVisibility,
  CLEAR_SPOT, cornerBox, probePoints, needsClearSpot,
} from '../web/mascot/placement.js';

const run = (events, opts) => {
  let g = REST;
  const effects = [];
  for (const ev of events) {
    const r = gesture(g, ev, opts);
    g = r.g;
    if (r.effect) effects.push(r.effect);
  }
  return { g, effects };
};
const down = (pointerType, x = 100, y = 100, id = 1) => ({ type: 'down', id, x, y, pointerType });
const move = (x, y, id = 1) => ({ type: 'move', id, x, y });
const up = (x = 0, y = 0, id = 1) => ({ type: 'up', id, x, y });

test('a touch that wobbles within 10px is still a tap, not a drag', () => {
  const { effects } = run([down('touch'), move(107, 106), up()]);
  assert.deepEqual(effects, ['tap']);
});

test('a mouse that moves 6px picks the buddy up instead of poking it', () => {
  const { effects, g } = run([down('mouse'), move(106, 100)]);
  assert.deepEqual(effects, ['pickup']);
  assert.equal(g.kind, 'carrying');
});

test('a pen uses the 5px mouse slop, a touch the 10px one', () => {
  assert.deepEqual(run([down('pen'), move(106, 100), up()]).effects, ['pickup', 'drop']);
  assert.deepEqual(run([down('touch'), move(106, 100), up()]).effects, ['tap']);
  assert.deepEqual(run([down('touch'), move(111, 100), up()]).effects, ['pickup', 'drop']);
});

test('a carry ends in a drop at release, and every move in between is reported', () => {
  const { effects, g } = run([down('touch'), move(130, 100), move(160, 120), up(160, 120)]);
  assert.deepEqual(effects, ['pickup', 'move', 'drop']);
  assert.equal(g.kind, 'rest');
});

test('pointercancel while carrying drops in place; while pressed it is no tap', () => {
  assert.deepEqual(run([down('touch'), move(140, 100), { type: 'cancel', id: 1 }]).effects, ['pickup', 'drop-in-place']);
  assert.deepEqual(run([down('touch'), { type: 'cancel', id: 1 }, up()]).effects, []);
});

test('Escape while carrying reverts, and the release that follows does nothing', () => {
  const { effects, g } = run([down('mouse'), move(140, 100), { type: 'escape' }, up()]);
  assert.deepEqual(effects, ['pickup', 'revert']);
  assert.equal(g.kind, 'rest');
});

test('a second finger neither taps nor moves the carry', () => {
  const { effects } = run([down('touch'), move(140, 100), down('touch', 10, 10, 2), move(300, 300, 2), up(0, 0, 2)]);
  assert.deepEqual(effects, ['pickup']);
});

test('an anchored buddy that cannot be dragged ignores a drag and pokes on a tap', () => {
  assert.deepEqual(run([down('mouse'), move(140, 100), up()], { draggable: false }).effects, []);
  assert.deepEqual(run([down('mouse'), up()], { draggable: false }).effects, ['tap']);
});

test('parseHome reads what serializeHome writes', () => {
  const home = { edgeX: 'right', x: 18, edgeY: 'bottom', y: 240 };
  assert.deepEqual(parseHome(serializeHome(home)), home);
});

test('parseHome rejects malformed, foreign and out-of-range values', () => {
  const ok = { v: 1, edgeX: 'left', x: 10, edgeY: 'top', y: 10 };
  const bad = [
    null, undefined, '', 'not json', '42', 'null', '[]',
    JSON.stringify({ ...ok, v: 2 }),
    JSON.stringify({ ...ok, v: undefined }),
    JSON.stringify({ ...ok, edgeX: 'center' }),
    JSON.stringify({ ...ok, edgeY: 'middle' }),
    JSON.stringify({ ...ok, x: -1 }),
    JSON.stringify({ ...ok, y: 1e9 }),
    JSON.stringify({ ...ok, x: '10' }),
    JSON.stringify({ ...ok, y: null }),
  ];
  for (const raw of bad) assert.equal(parseHome(raw), null, String(raw));
  assert.deepEqual(parseHome(JSON.stringify(ok)), { edgeX: 'left', x: 10, edgeY: 'top', y: 10 });
});

test('homeFromRect measures from the nearest edges', () => {
  const vp = { width: 1000, height: 800 };
  const box = (left, top) => ({ left, top, right: left + 150, bottom: top + 185, width: 150, height: 185 });
  assert.deepEqual(homeFromRect(box(40, 30), vp), { edgeX: 'left', x: 40, edgeY: 'top', y: 30 });
  assert.deepEqual(homeFromRect(box(800, 600), vp), { edgeX: 'right', x: 50, edgeY: 'bottom', y: 15 });
  assert.deepEqual(homeFromRect(box(-5, 700), vp), { edgeX: 'left', x: 0, edgeY: 'bottom', y: 0 });
});

const VP = { width: 1280, height: 800 };
const SIZE = { width: 150, height: 185, feet: 166, body: 112 };
const rect = (left, top, width, height) => ({ left, top, right: left + width, bottom: top + height, width, height });

test('pickPerch takes the innermost eligible candidate whose top edge the feet stand on', () => {
  const tiny = { id: 'tiny', rect: rect(120, 320, 30, 16) };
  const title = { id: 'title', rect: rect(110, 310, 500, 40) };
  const row = { id: 'row', rect: rect(100, 300, 600, 120) };
  const list = { id: 'list', rect: rect(80, 290, 700, 500) };
  assert.equal(pickPerch([tiny, title, row, list], { x: 200, y: 325 }, VP, SIZE).id, 'title');
  assert.equal(pickPerch([tiny, row, list], { x: 200, y: 325 }, VP, SIZE).id, 'row');
});

test('a drop over the middle of a long card is no perch, so the reader can park it there', () => {
  const card = { rect: rect(100, 300, 600, 300) };
  assert.equal(pickPerch([card], { x: 200, y: 420 }, VP, SIZE), null);
  assert.ok(pickPerch([card], { x: 200, y: 330 }, VP, SIZE));
});

test('pickPerch rejects a candidate the feet are not over', () => {
  const row = { rect: rect(100, 300, 600, 120) };
  assert.equal(pickPerch([row], { x: 50, y: 320 }, VP, SIZE), null);
  assert.equal(pickPerch([row], { x: 200, y: 290 }, VP, SIZE), null);
});

test('pickPerch rejects too small, page-sized and no-headroom components', () => {
  const on = (r) => pickPerch([{ rect: r }], { x: r.left + Math.min(20, r.width / 2), y: r.top + 10 }, VP, SIZE);
  assert.equal(on(rect(150, 300, 47, 100)), null, 'narrower than 48px');
  assert.equal(on(rect(100, 300, 600, 23)), null, 'shorter than 24px');
  assert.equal(on(rect(0, 300, 1280, 450)), null, 'over half the viewport');
  assert.equal(on(rect(100, 60, 600, 400)), null, 'seat cut off by the viewport top');
  assert.ok(on(rect(100, 130, 600, 400)), 'three quarters of the seat visible');
  assert.ok(on(rect(100, 300, 48, 24)), 'the smallest component that counts');
});

test('seat puts the feet on the top edge where they were dropped', () => {
  const s = seat(rect(100, 300, 600, 120), 400, SIZE, { left: 0, right: 1280 });
  assert.equal(s.left + SIZE.width / 2, 400);
  assert.equal(s.top + SIZE.feet, 300);
  assert.equal(s.u, 0.5);
});

test('seat keeps the body inside the component', () => {
  const r = rect(100, 300, 600, 120);
  const s = seat(r, 90, SIZE, { left: 0, right: 1280 });
  assert.equal(s.left + SIZE.width / 2 - SIZE.body / 2, r.left);
  const e = seat(r, 1000, SIZE, { left: 0, right: 1280 });
  assert.equal(e.left + SIZE.width / 2 + SIZE.body / 2, r.right);
});

test('seat keeps the whole box inside the document, even at a component flush right', () => {
  const s = seat(rect(200, 300, 190, 100), 389, { ...SIZE, width: 92, height: 114, feet: 102, body: 68 }, { left: 0, right: 390 });
  assert.ok(s.left + 92 <= 390, `box ends at ${s.left + 92}`);
  assert.ok(s.left >= 0);
  const narrow = seat(rect(0, 300, 60, 100), 0, SIZE, { left: 0, right: 390 });
  assert.equal(narrow.left, 0);
});

test('seatVisibility is the share of the seated box inside the viewport', () => {
  assert.equal(seatVisibility(rect(0, 400, 100, 100), SIZE, VP), 1);
  assert.equal(seatVisibility(rect(0, 1200, 100, 100), SIZE, VP), 0);
  assert.equal(seatVisibility(rect(0, SIZE.feet - SIZE.height / 2, 100, 100), SIZE, VP), 0.5);
});

// --- clear spot ---------------------------------------------------------------

test('the default corner at 1280px is the box over the home page right rail', () => {
  const box = cornerBox('bottom-right', { width: 150, height: 185, offsetX: 18, offsetY: 14 }, { width: 1265, height: 800 });
  assert.deepEqual(box, { left: 1097, top: 601, right: 1247, bottom: 786, width: 150, height: 185 });
});

test('a corner with CSS-length offsets has no box, so it is not tested', () => {
  const opts = { width: 92, height: 114, offsetX: 'calc(20px + env(safe-area-inset-right, 0px))', offsetY: 28 };
  assert.equal(cornerBox('bottom-right', opts, { width: 390, height: 844 }), null);
});

test('a left or top corner is measured from that edge', () => {
  const box = cornerBox('top-left', { width: 150, height: 185, offsetX: 18, offsetY: 14 }, { width: 1265, height: 800 });
  assert.equal(box.left, 18);
  assert.equal(box.top, 14);
});

test('the probe is a 4 by 5 grid inside the box, inset from its edges', () => {
  const box = { left: 100, top: 200, right: 250, bottom: 385, width: 150, height: 185 };
  const points = probePoints(box);
  assert.equal(points.length, CLEAR_SPOT.cols * CLEAR_SPOT.rows);
  for (const p of points) {
    assert.ok(p.x >= box.left + CLEAR_SPOT.inset && p.x <= box.right - CLEAR_SPOT.inset);
    assert.ok(p.y >= box.top + CLEAR_SPOT.inset && p.y <= box.bottom - CLEAR_SPOT.inset);
  }
  assert.deepEqual(points[0], { x: 108, y: 208 });
  assert.deepEqual(points.at(-1), { x: 242, y: 377 });
});

test('only a floating buddy at its configured corner on a wide screen is tested', () => {
  const at = (o) => needsClearSpot({ viewportWidth: 1280, floating: true, storedHome: false, placementKind: 'home', ...o });
  assert.equal(at({}), true);
  assert.equal(at({ viewportWidth: 640 }), false, 'phones keep the corner');
  assert.equal(at({ viewportWidth: 641 }), true);
  assert.equal(at({ storedHome: true }), false, "the reader's Home is theirs");
  assert.equal(at({ placementKind: 'perched' }), false, 'a perch is where the reader put it');
  assert.equal(at({ floating: false }), false, 'anchored instances belong to the page');
});
