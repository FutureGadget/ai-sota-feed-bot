import { readDataJson } from '../lib/data-source.js';
import { DEFAULT_LOCALE, getLocale } from '../lib/locales.js';
import { translationCurrent } from '../lib/i18n-source.js';

const DATE_ID_RE = /^\d{4}-\d{2}-\d{2}$/;

// GET /api/playbook                 -> latest edition
// GET /api/playbook?date=2026-06-21 -> a specific edition
// GET /api/playbook?list=1          -> index of available editions
// GET /api/playbook?sources=1       -> source-sid lookup for recap overlays
// GET /api/playbook?locale=ko       -> query localized content
export function GET(request) {
  try {
    const url = new URL(request.url);
    const locale = String(url.searchParams.get('locale') || '').trim();
    const localized = locale !== DEFAULT_LOCALE && Boolean(getLocale(locale));

    function readJsonWithFallback(filename, fallbackVal) {
      if (localized) {
        const primary = readDataJson(`i18n/${locale}/playbook/${filename}`, undefined);
        if (primary !== undefined) return primary;
      }
      return readDataJson(`playbook/${filename}`, fallbackVal);
    }

    // An edition for a localized page says whether the reader saw the
    // edition's current content (`translation_current`), so the page can mark
    // it read: true for the English edition itself, served where there is no
    // translation, and for a translation whose English is unchanged since.
    function editionReply(filename) {
      const english = readDataJson(`playbook/${filename}`, null);
      if (!localized) return english;
      const translated = readDataJson(`i18n/${locale}/playbook/${filename}`, undefined);
      if (translated === undefined) return english && { ...english, translation_current: true };
      // The latest translated edition can be older than the latest English one.
      const source = english?.date === translated.date ? english : null;
      return { ...translated, translation_current: translationCurrent(translated, source) };
    }

    if (url.searchParams.get('sources')) {
      const sources = readJsonWithFallback('source-index.json', {});
      return Response.json(
        sources && typeof sources === 'object' && !Array.isArray(sources) ? sources : {}
      );
    }
    if (url.searchParams.get('list')) {
      const index = readJsonWithFallback('index.json', []);
      return Response.json({ editions: Array.isArray(index) ? index : [] });
    }

    const date = String(url.searchParams.get('date') || '').trim();
    if (date) {
      if (!DATE_ID_RE.test(date)) {
        return Response.json({ error: 'invalid_date', detail: 'expected format YYYY-MM-DD' }, { status: 400 });
      }
      const edition = editionReply(`${date}.json`);
      if (!edition) return Response.json({ error: 'date_not_found', date }, { status: 404 });
      return Response.json(edition);
    }

    const latest = editionReply('latest.json');
    if (!latest) return Response.json({ error: 'no_editions_yet' }, { status: 404 });
    return Response.json(latest);
  } catch (e) {
    return Response.json({ error: 'playbook_read_failed', detail: String(e) }, { status: 500 });
  }
}
