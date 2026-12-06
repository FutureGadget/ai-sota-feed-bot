// The hashes a translation artifact may record for its English source
// (`source_hash`), as pipeline/render_static_pages.py computes them:
// `i18n_source_hash` (without the volatile top-level keys) and the legacy
// full-object hash. tests/test_playbook_translation_current.py holds both
// implementations to the same answer on every committed Playbook edition.
import { createHash } from 'node:crypto';

const VOLATILE_KEYS = ['video'];

// Python's json.dumps(sort_keys=True, ensure_ascii=False, separators=(",", ":")).
function sorted(value) {
  if (Array.isArray(value)) return value.map(sorted);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map((key) => [key, sorted(value[key])]));
  }
  return value;
}

const payloadHash = (source) => createHash('sha256').update(JSON.stringify(sorted(source))).digest('hex');

export function sourceHashes(source) {
  const stable = source && typeof source === 'object' && !Array.isArray(source)
    ? Object.fromEntries(Object.entries(source).filter(([key]) => !VOLATILE_KEYS.includes(key)))
    : source;
  return [...new Set([payloadHash(stable), payloadHash(source)])].sort();
}

// True when `artifact` was translated from `source` as it is now.
export function translationCurrent(artifact, source) {
  const recorded = String(artifact?.source_hash || '');
  return Boolean(recorded) && Boolean(source) && sourceHashes(source).includes(recorded);
}
