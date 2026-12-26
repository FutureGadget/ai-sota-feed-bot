import { readDataJson } from './data-source.js';

// Shared editorial hygiene for the served feed surfaces (JSON feed + RSS).
// The Python pipeline writes `data/processed/editorial.json`; this module is
// the JS side of the same policy so the API and the pipeline cannot disagree
// about which sources are search results or how many may reach a reader.

const DEFAULT_CAPS = {
  search: 1,
  aggregator: 2,
  community: 4,
  first_party: 4,
  practitioner: 3,
  release: 4,
  research: 4,
  opinion: 1,
  default: 3,
};

const DEFAULT_ROLE_TOTALS = {
  search: 1,
  aggregator: 2,
  community: 4,
  first_party: 12,
  practitioner: 6,
  release: 6,
  research: 6,
  opinion: 2,
};

// A post from a watched practitioner account. The collector stamps the type
// (pipeline/sources_config.py OPINION_TYPE); every API reads it here.
export function isOpinionItem(it) {
  return String(it?.type || '').trim().toLowerCase() === 'opinion';
}

// A paper, or a story the research lane carries.
export function isResearchItem(it) {
  const slot = String(it?.slot || it?.v2_slot || '').trim().toLowerCase();
  const cat = String(it?.llm_category || '').trim().toLowerCase();
  const type = String(it?.type || '').trim().toLowerCase();
  return slot === 'research_watch' || cat === 'research' || type === 'paper';
}

export function isVideoItem(it) {
  return String(it?.type || it?.content_kind || '').trim().toLowerCase() === 'video';
}

const FIRST_PARTY_SOURCES = new Set([
  'openai_blog',
  'anthropic_newsroom',
  'anthropic_engineering',
  'anthropic_research',
  'google_deepmind_blog',
  'huggingface_blog',
  'nvidia_blog',
  'google_ai_blog',
  'aws_ml_blog',
  'google_cloud_blog',
  'cloudflare_blog',
  'vllm_blog',
  'databricks_blog',
  'langchain_blog',
  'github_blog_ai_ml',
  'modal_blog',
]);

const PRACTITIONER_SOURCES = new Set([
  'simon_willison',
  'latent_space',
  'infoq_ai_ml',
  'hamel_husain',
  'eugene_yan',
  'philschmid',
  'interconnects',
  'sebastian_raschka',
  'lilian_weng',
  'archer_hume',
  'kun_chen',
  'felix_rieseberg',
  'semianalysis',
  'ai_native_dev',
  'lennys_podcast',
  'ycombinator',
  'ai_engineer',
]);

const ROLE_PRIORITY = {
  first_party: 0,
  practitioner: 1,
  release: 2,
  research: 2,
  aggregator: 3,
  community: 3,
  default: 3,
  search: 4,
};

export function readEditorial() {
  const data = readDataJson('processed/editorial.json', null);
  return {
    source_roles: data?.source_roles && typeof data.source_roles === 'object' ? data.source_roles : {},
    source_role_prefixes:
      data?.source_role_prefixes && typeof data.source_role_prefixes === 'object'
        ? data.source_role_prefixes
        : {},
    caps: { ...DEFAULT_CAPS, ...(data?.caps && typeof data.caps === 'object' ? data.caps : {}) },
    role_totals: {
      ...DEFAULT_ROLE_TOTALS,
      ...(data?.role_totals && typeof data.role_totals === 'object' ? data.role_totals : {}),
    },
    search_quarantine:
      data?.search_quarantine && typeof data.search_quarantine === 'object'
        ? data.search_quarantine
        : {},
    first_party_quarantine:
      data?.first_party_quarantine && typeof data.first_party_quarantine === 'object'
        ? data.first_party_quarantine
        : {},
    story_clusters: data?.story_clusters || { enabled: true },
    // Absent until the pipeline's next editorial.json write: no rules apply.
    brief_top_band:
      data?.brief_top_band && typeof data.brief_top_band === 'object' ? data.brief_top_band : null,
    source_decay:
      data?.source_decay && typeof data.source_decay === 'object' ? data.source_decay : null,
    // Absent until the pipeline's next editorial.json write: lib/reader-order.js
    // then composes the Brief with its defaults.
    reader_rank:
      data?.reader_rank && typeof data.reader_rank === 'object' ? data.reader_rank : null,
    // Stories taken off the site (config/removed_stories.json).
    removed_urls: new Set((data?.removed_urls || []).map(normalizedUrl)),
  };
}

export function sourceRole(source, editorial = null) {
  const name = String(source || '').trim();
  const explicit = editorial?.source_roles || {};
  if (explicit[name]) return String(explicit[name]);
  const prefixes = editorial?.source_role_prefixes || {};
  for (const [prefix, role] of Object.entries(prefixes)) {
    if (!prefix) continue;
    if (prefix.endsWith('_') && name.startsWith(prefix)) return String(role);
    if (prefix.startsWith('_') && name.endsWith(prefix)) return String(role);
    if (name === prefix) return String(role);
  }
  if (FIRST_PARTY_SOURCES.has(name)) return 'first_party';
  if (PRACTITIONER_SOURCES.has(name)) return 'practitioner';
  if (name.startsWith('search_')) return 'search';
  if (name === 'hackernews_ai') return 'community';
  if (name === 'infoq_ai_ml' || name === 'paperswithcode_latest') return 'aggregator';
  if (name.startsWith('arxiv_') || name.startsWith('openreview_')) return 'research';
  if (name.endsWith('_releases')) return 'release';
  return 'default';
}

export function isSearchItem(item, editorial = null) {
  return sourceRole(item?.source, editorial) === 'search';
}

function matchesAny(text, patterns) {
  for (const pattern of patterns || []) {
    try {
      if (new RegExp(pattern, 'i').test(text)) return true;
    } catch {
      // A malformed config pattern must not take the feed down.
    }
  }
  return false;
}

function nonLatinRatio(text) {
  const letters = [...String(text || '')].filter((ch) => /\p{L}/u.test(ch));
  if (!letters.length) return 0;
  const nonLatin = letters.filter((ch) => ch.codePointAt(0) > 127).length;
  return nonLatin / letters.length;
}

function normalizeTitle(value) {
  return String(value || '')
    .toLowerCase()
    .replace(/^(?:show\s+hn|hn)\s*:\s*/, '')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim();
}

function coverageScore(item) {
  const value = Number(
    item?.global_score ??
      item?.v2_final_score ??
      item?.final_score ??
      item?.score_at_first_seen ??
      item?.utility ??
      item?.score_at_last_seen ??
      item?.score ??
      0
  );
  return Number.isFinite(value) ? value : 0;
}

function publishedMs(item) {
  for (const value of [item?.published, item?.first_seen, item?.collected_at]) {
    const date = value ? new Date(value) : null;
    if (date && Number.isFinite(date.getTime())) return date.getTime();
  }
  return Number.MAX_SAFE_INTEGER;
}

function normalizedUrl(value) {
  const s = String(value || '').trim().toLowerCase().split('?')[0];
  return s.endsWith('/') && s.length > 1 ? s.slice(0, -1) : s;
}

function mergeCoverage(rep, other) {
  const selfSource = String(rep?.source || '');
  const selfUrl = normalizedUrl(rep?.url);
  const entries = Array.isArray(rep?.also_covered) ? [...rep.also_covered] : [];
  const seen = new Set(
    entries.map((entry) => `${String(entry?.source || '')}|${normalizedUrl(entry?.url)}`)
  );
  seen.add(`${selfSource}|${selfUrl}`);
  const candidates = [
    { source: other?.source, url: other?.url, title: other?.title },
    ...(Array.isArray(other?.also_covered) ? other.also_covered : []),
  ];
  for (const entry of candidates) {
    const source = String(entry?.source || '');
    const url = normalizedUrl(entry?.url);
    if (!source || source === selfSource) continue;
    const key = `${source}|${url}`;
    if (seen.has(key)) continue;
    seen.add(key);
    entries.push({ source, url: String(entry?.url || ''), title: String(entry?.title || '').slice(0, 160) });
    if (entries.length >= 4) break;
  }
  if (entries.length) rep.also_covered = entries;
}

function storyClusterKey(item) {
  if (item?.story_key) return `k:${String(item.story_key)}`;
  if (item?.story_cluster_id) return `id:${String(item.story_cluster_id)}`;
  const normalized = normalizeTitle(item?.title);
  return normalized.length >= 20 ? `t:${normalized}` : '';
}

// Collapse the same story reported by multiple outlets into one card. The
// pipeline already clusters candidates before ranking; this pass also handles
// the API's accumulated run history, where older runs may not carry a
// `story_key` yet. Exact normalized titles are the safe fallback.
export function collapseStoryClusters(items, editorial = null) {
  // Work on shallow copies. The API caches the accumulated run pool for the
  // process lifetime; mutating a pooled item's also_covered here would leak
  // into the next request (and into the Korean source-hash check).
  const list = (Array.isArray(items) ? items : []).map((item) => ({ ...item }));
  if (editorial?.story_clusters?.enabled === false) return list;

  const groups = new Map();
  for (const item of list) {
    const key = storyClusterKey(item);
    if (!key) continue;
    const group = groups.get(key) || [];
    group.push(item);
    groups.set(key, group);
  }

  const reps = new Map();
  for (const [key, group] of groups.entries()) {
    if (group.length < 2) continue;
    const rep = [...group].sort((a, b) => {
      const ar = ROLE_PRIORITY[sourceRole(a?.source, editorial)] ?? 3;
      const br = ROLE_PRIORITY[sourceRole(b?.source, editorial)] ?? 3;
      if (ar !== br) return ar - br;
      const as = coverageScore(a);
      const bs = coverageScore(b);
      if (bs !== as) return bs - as;
      return publishedMs(a) - publishedMs(b);
    })[0];
    for (const item of group) {
      if (item !== rep) mergeCoverage(rep, item);
    }
    reps.set(key, rep);
  }

  const out = [];
  for (const item of list) {
    const key = storyClusterKey(item);
    if (!key || !reps.has(key)) {
      out.push(item);
      continue;
    }
    if (reps.get(key) === item) out.push(item);
  }
  return out;
}

function editorialDropReason(item, role, searchCfg, firstPartyCfg) {
  const titleText = String(item?.title || '').toLowerCase();
  if (role === 'search' && searchCfg.enabled !== false) {
    const maxNonLatin = Number(searchCfg.max_non_latin_ratio ?? 0.3);
    if (maxNonLatin > 0 && nonLatinRatio(titleText) > maxNonLatin) return 'search_non_latin';
    if (
      matchesAny(titleText, searchCfg.low_quality_patterns)
      && !matchesAny(titleText, searchCfg.rescue_keywords)
    ) return 'search_quarantine';
  }
  if (role === 'first_party' && firstPartyCfg.enabled !== false) {
    if (
      matchesAny(titleText, firstPartyCfg.low_value_patterns)
      && !matchesAny(titleText, firstPartyCfg.rescue_keywords)
    ) return 'first_party_quarantine';
  }
  return null;
}

function itemRole(item, editorial) {
  // Opinions take seats of their own at the top, not the practitioner blogs'.
  return isOpinionItem(item) ? 'opinion' : sourceRole(item?.source || 'unknown', editorial);
}

// Removed stories, and the low-value titles search and first-party quarantine
// name, are dropped outright on every served surface: those are quality rules,
// not mix rules.
export function withoutQuarantined(items, editorial = null) {
  const searchCfg = editorial?.search_quarantine || {};
  const firstPartyCfg = editorial?.first_party_quarantine || {};
  const removed = editorial?.removed_urls || new Set();
  return (Array.isArray(items) ? items : []).filter(
    (item) => !removed.has(normalizedUrl(item?.url))
      && !editorialDropReason(item, itemRole(item, editorial), searchCfg, firstPartyCfg)
  );
}

// Per-source and per-role caps keep the top of a view mixed. They order the
// views other than the Brief: the All, News, Platform, Research, Releases and
// Opinions views, calendar date ranges, and RSS. A cap-compliant card is
// primary; an over-cap card stays in the response below it with
// `beyond_cap: true`, so a story the pipeline already admitted can never
// disappear because a newer one arrived. The Brief has its own order
// (lib/reader-order.js) and no caps.
export function orderWithEditorialCaps(items, editorial = null) {
  const caps = { ...DEFAULT_CAPS, ...(editorial?.caps || {}) };
  const totals = { ...DEFAULT_ROLE_TOTALS, ...(editorial?.role_totals || {}) };
  const perSource = new Map();
  const perRole = new Map();
  const primary = [];
  const overflow = [];

  for (const item of withoutQuarantined(items, editorial)) {
    const source = String(item?.source || 'unknown');
    const role = itemRole(item, editorial);

    const sourceCap = Number(caps[role] ?? caps.default ?? 3);
    const roleCap = Number(totals[role] ?? 0);
    const sourceCount = Number(perSource.get(source) || 0);
    const roleCount = Number(perRole.get(role) || 0);

    if (sourceCap > 0 && sourceCount >= sourceCap) {
      overflow.push({ ...item, beyond_cap: true, cap_reason: 'source' });
      continue;
    }
    if (roleCap > 0 && roleCount >= roleCap) {
      overflow.push({ ...item, beyond_cap: true, cap_reason: 'role' });
      continue;
    }

    perSource.set(source, sourceCount + 1);
    perRole.set(role, roleCount + 1);
    primary.push(item);
  }

  return spreadRepeatedSources(primary, editorial?.source_decay).concat(overflow);
}

// Reorders cards so one source does not stack up in a block: the k-th card
// already placed from a source counts at score * ((1 - floor) * decay^k + floor),
// the author-diversity multiplier in X's For You ranker. The score is the
// card's `utility`, or its rank when any card lacks one, so with every card
// from a different source the order is unchanged.
export function spreadRepeatedSources(items, cfg = null) {
  const decay = Number(cfg?.decay);
  const floor = Math.min(Math.max(Number(cfg?.floor ?? 0), 0), 1);
  if (!(decay > 0 && decay < 1) || items.length < 2) return items;
  const useUtility = items.every((it) => Number.isFinite(Number(it?.utility)));
  const raw = items.map((it, i) => (useUtility ? Number(it.utility) : items.length - i));
  const low = Math.min(...raw);
  const span = Math.max(...raw) - low;
  // A card without reader labels has utility 0. Zeros keep their place at the
  // end, in the order given; only a negative score needs the shift.
  const base = low >= 0 ? raw : raw.map((v) => v - low + (span > 0 ? span : 1));
  const placed = new Map();
  const left = items.map((_, i) => i);
  const out = [];
  while (left.length) {
    let best = 0;
    let bestScore = -Infinity;
    for (let j = 0; j < left.length; j += 1) {
      const i = left[j];
      const k = Number(placed.get(String(items[i]?.source || 'unknown')) || 0);
      const score = base[i] * ((1 - floor) * decay ** k + floor);
      if (score > bestScore) {
        best = j;
        bestScore = score;
      }
    }
    const [i] = left.splice(best, 1);
    const source = String(items[i]?.source || 'unknown');
    placed.set(source, Number(placed.get(source) || 0) + 1);
    out.push(items[i]);
  }
  return out;
}
