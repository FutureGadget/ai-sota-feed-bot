import { readDataJson } from '../lib/data-source.js';
import { isLocalized } from '../lib/locales.js';

const DATE_ID_RE = /^\d{4}-\d{2}-\d{2}$/;

// GET /api/daily               -> latest recap
// GET /api/daily?date=2026-06-07 -> a specific recap
// GET /api/daily?list=1        -> index of available recaps
// GET /api/daily?locale=ko      -> latest recap in that language, when that
//                                  day has a fresh translation; else English
export function GET(request) {
  try {
    const url = new URL(request.url);
    if (url.searchParams.get('list')) {
      const index = readDataJson('daily/index.json', []);
      return Response.json({ days: Array.isArray(index) ? index : [] });
    }

    const date = String(url.searchParams.get('date') || '').trim();
    if (date) {
      if (!DATE_ID_RE.test(date)) {
        return Response.json({ error: 'invalid_date', detail: 'expected format YYYY-MM-DD' }, { status: 400 });
      }
      const recap = readDataJson(`daily/${date}.json`, null);
      if (!recap) return Response.json({ error: 'date_not_found', date }, { status: 404 });
      return Response.json(recap);
    }

    const latest = readDataJson('daily/latest.json', null);
    if (!latest) return Response.json({ error: 'no_recaps_yet' }, { status: 404 });
    const locale = String(url.searchParams.get('locale') || '').trim().toLowerCase();
    if (isLocalized(locale)) {
      // Written hourly by pipeline/recap_i18n.py latest, only when fresh.
      const localized = readDataJson(`i18n/${locale}/latest/daily.json`, null);
      if (localized && localized.date === latest.date) {
        return Response.json({ ...localized, i18n: { locale, translated: true } });
      }
      return Response.json({ ...latest, i18n: { locale, translated: false } });
    }
    return Response.json(latest);
  } catch (e) {
    return Response.json({ error: 'daily_read_failed', detail: String(e) }, { status: 500 });
  }
}
