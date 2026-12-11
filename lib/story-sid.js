import crypto from 'node:crypto';

// The story id behind /story/<sid> and /s/<sid>. Must match
// pipeline/story_store.py story_sid(): sha256(normalized url)[:16]
// (tests/test_story_sid_parity.py).
export const STORY_SID_RE = /^[0-9a-f]{16}$/;
// Share routes: /s/<sid>, and /s?u=<url>, the form shared before it.
export const SHARE_PATH_RE = /^\/s(?:\/[0-9a-f]{16})?$/;

export function storySid(url) {
  const s = String(url || '').trim();
  const normalized = s.endsWith('/') && s.length > 1 ? s.slice(0, -1) : s;
  return crypto.createHash('sha256').update(normalized, 'utf8').digest('hex').slice(0, 16);
}
