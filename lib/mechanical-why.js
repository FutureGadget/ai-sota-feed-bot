// Ranking diagnostics that why_it_matters can hold but no reader sees, from
// config/mechanical_why.json (shared with pipeline/mechanical_why.py).
import config from '../config/mechanical_why.json' with { type: 'json' };

const PLACEHOLDERS = new Set(config.placeholders);

export function isMechanicalWhy(text) {
  const why = String(text || '').split(/\s+/).filter(Boolean).join(' ');
  return PLACEHOLDERS.has(why) || why.startsWith(config.topic_prefix);
}
