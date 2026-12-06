#!/usr/bin/env node
// Print the Brief in the order the feed API serves it, for offline replay.
//
// stdin:  {"jobs": [{"at": "<ISO time>", "brief_dir": "<dir of YYYY-MM-DD.json ledgers>"}]}
// stdout: {"orders": [{"at": "...", "items": [...]} or {"at": "...", "error": "..."}]}
//
// Each job is the home page's default request at `at`: the 24 hours of
// arrivals up to that time, Brief lens. The real handler runs over the given
// ledgers, so the order is the served one (lib/reader-order.js). Each card
// carries its `reader_seat`, `reader_score` (null when unlabelled), `reader`,
// `reader_held` and `traction`.
// Reads only; the ledgers are reached through a temporary directory of
// symlinks because the handler resolves data/ from the working directory.

import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { GET } from '../api/feed.js';

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const WINDOW_MS = 24 * 60 * 60 * 1000;
// What the handler reads besides the ledgers on the default Brief path.
const SERVING_FILES = [
  'processed/editorial.json',
  'processed/runs_index.json',
];
const CARD_FIELDS = [
  'story_key',
  'url',
  'title',
  'source',
  'source_role',
  'type',
  'llm_category',
  'utility',
  'published',
  'admitted_at',
  'reader_seat',
  'reader_score',
  'reader',
  'reader_held',
  'traction',
];

function stageRoot(briefDir) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'brief-order-'));
  fs.mkdirSync(path.join(root, 'data'));
  fs.symlinkSync(path.resolve(briefDir), path.join(root, 'data', 'brief'), 'dir');
  for (const rel of SERVING_FILES) {
    const source = path.join(REPO, 'data', rel);
    if (!fs.existsSync(source)) continue;
    const target = path.join(root, 'data', rel);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.symlinkSync(source, target);
  }
  return root;
}

async function orderAt(at) {
  const to = new Date(at);
  if (Number.isNaN(to.getTime())) return { at, error: 'invalid_time' };
  const url = new URL('https://replay.invalid/api/feed');
  url.searchParams.set('from', new Date(to.getTime() - WINDOW_MS).toISOString());
  url.searchParams.set('to', to.toISOString());
  url.searchParams.set('window', 'arrival');
  url.searchParams.set('label', 'brief');
  url.searchParams.set('limit', '500');
  const response = await GET(new Request(url));
  const body = await response.json();
  if (response.status !== 200) return { at, error: String(body?.error || response.status) };
  // No `ledger` block means the handler fell back to the run pool: the
  // ledgers do not hold every day of this window.
  if (!body.ledger) return { at, error: 'ledger_does_not_cover_window' };
  if (body.has_more) return { at, error: 'window_exceeds_limit' };
  return {
    at,
    items: body.items.map((item) => Object.fromEntries(CARD_FIELDS.map((field) => [field, item[field] ?? null]))),
  };
}

async function main() {
  const request = JSON.parse(fs.readFileSync(0, 'utf-8'));
  const jobs = Array.isArray(request?.jobs) ? request.jobs : [];
  const roots = new Map();
  const home = process.cwd();
  const orders = [];
  try {
    for (const job of jobs) {
      const briefDir = path.resolve(home, String(job.brief_dir || ''));
      if (!roots.has(briefDir)) roots.set(briefDir, stageRoot(briefDir));
      process.chdir(roots.get(briefDir));
      orders.push(await orderAt(job.at));
    }
  } finally {
    process.chdir(home);
    for (const root of roots.values()) fs.rmSync(root, { recursive: true, force: true });
  }
  process.stdout.write(`${JSON.stringify({ orders })}\n`);
}

await main();
