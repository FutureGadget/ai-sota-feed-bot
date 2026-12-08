/* Editorial discovery: published items, stable content versions, browser-local
 * seen state. The API derives the catalog from every producer's published
 * outputs; see docs/product-specs/nav-update-indicators.md. */
(function () {
  'use strict';
  // UI text comes from the page's dictionary (the global t(), written by
  // pipeline/render_home.py) where the page has one. The English fallback serves
  // pages without it; tests/test_ui_dictionary.py pins every fallback to
  // config/ui/en.json.
  function tr(key, fallback, vars) {
    // t() answers a key it lacks with the key. An older copy of the page lacks
    // the keys added since it was built, so the English text stands in.
    var found = typeof globalThis.t === 'function' ? globalThis.t(key) : key;
    var text = found === key ? fallback : found;
    return vars ? text.replace(/\{(\w+)\}/g, function (match, name) { return name in vars ? vars[name] : match; }) : text;
  }
  var KEY = 'ai_feed_editorial_state_v2';
  var LOCALE_PREFIX = /^\/[a-z]{2}(?:-[a-z]{2})?(?=\/)/;
  var ROUTE = { '/daily': 'daily', '/weekly': 'weekly', '/storylines': 'storylines',
    '/playbook': 'playbook', '/map': 'map', '/foundations': 'foundations', '/community': 'community' };
  var LABELS = { daily: tr('nav.daily', 'Daily recap'), weekly: tr('nav.weekly', 'Weekly recap'), storylines: tr('nav.storylines', 'Storylines'),
    playbook: tr('nav.playbook', 'Playbook'), map: tr('nav.map', 'Agent Know-How'), foundations: tr('nav.foundations', 'Foundations'),
    community: tr('nav.community', 'Community') };
  // A localized page links its sections at localized paths (window.UI.links).
  var links = (window.UI && window.UI.links) || {};
  Object.keys(ROUTE).forEach(function (path) { if (links[path]) ROUTE[links[path]] = ROUTE[path]; });
  var state = { data: null, promise: null,
    unread: function (section) { return items().some(function (i) { return i.section === section && fresh(i) && status(i) !== 'seen'; }); },
    fresh: function (section) { return items().some(function (i) { return i.section === section && fresh(i); }); },
    // 'seen' | 'new' | 'updated' | 'unread' for a catalog id; null until the
    // catalog has loaded and for an id it does not hold.
    status: function (id) {
      var item = memory && items().find(function (i) { return i.id === id; });
      return item ? status(item) : null;
    } };
  window.llmDigestUpdates = state;
  var memory = null;
  var reader = null;
  var opened = new Set();
  var readyPaths = new Set();
  var sectionPanel = null;
  var viewed = new Set();
  function items() { return state.data && Array.isArray(state.data.items) ? state.data.items : []; }
  function get(store, key) { try { return window[store].getItem(key); } catch (e) { return null; } }
  function set(store, key, value) { try { window[store].setItem(key, value); } catch (e) {} }
  function persist() { set('localStorage', KEY, JSON.stringify(memory)); }
  function loadMemory() {
    try { memory = JSON.parse(get('localStorage', KEY)); } catch (e) {}
    // A quiet baseline preserves discovery without calling the archive new.
    memory = reader.initializeState(memory, items());
    persist();
  }
  function status(item) { return reader.itemStatus(memory, item); }
  function fresh(item) { return reader.isFresh(item, state.data.now); }
  // Tell readers of status() that it may answer differently now.
  function announce() {
    try { document.dispatchEvent(new CustomEvent('editorial:state')); } catch (e) {}
  }
  function capture(event, props) {
    try { (window.aiFeedPostHog || window.posthog).capture(event, props); } catch (e) {}
  }
  function node(tag, cls, value) {
    var el = document.createElement(tag);
    if (cls) el.className = cls;
    if (value) el.textContent = value;
    return el;
  }
  // The item's page in this page's language when one exists (/api/updates?locale=
  // sets localized_href); item.href stays the identity for read state.
  function pageHref(item) {
    var h = item.localized_href;
    var prefix = typeof h === 'string' && LOCALE_PREFIX.exec(h);
    return prefix && h.slice(prefix[0].length) === item.href ? h : item.href;
  }
  function validHref(href) {
    return typeof href === 'string' && /^\/(daily\/\d{4}-\d{2}-\d{2}|weekly\/\d{4}-W\d{2}|playbook\/(?:\d{4}-\d{2}-\d{2}|lab\/[a-z0-9-]+)|storyline\/[a-z0-9-]+|topic\/[a-z0-9-]+|foundations\/[a-z0-9-]+|community\/(?:daily\/\d{4}-\d{2}-\d{2}|weekly\/\d{4}-W\d{2}))$/.test(href);
  }
  function dateLabel(item) {
    var date = new Date(item.updated_at);
    var dateLocale = typeof globalThis.t === 'function' ? globalThis.t('format.dateLocale') : undefined;
    if (item.date_precision === 'day') return date.toLocaleDateString(dateLocale, { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
    var hours = Math.floor((Date.parse(state.data.now) - date.getTime()) / 3600000);
    if (hours >= 0 && hours < 1) return tr('updates.lessThanHour', 'less than 1h ago');
    if (hours >= 1 && hours < 24) return tr('time.hoursAgo', '{n}h ago', { n: hours });
    return date.toLocaleDateString(dateLocale, { month: 'short', day: 'numeric', year: 'numeric' });
  }
  function row(item, placement) {
    var li = node('li', 'editorial-item');
    var meta = node('div', 'editorial-meta');
    meta.appendChild(node('span', '', (LABELS[item.section] || item.section_label) + (item.kind === 'lab' ? ' · ' + tr('updates.skillLab', 'Skill Lab') : '')));
    // An item the translator skipped keeps its English text on a translated
    // page: mark it, as the feed cards do (languageMarks in the home template).
    var english = Boolean(item.i18n && item.i18n.translated === false);
    if (english) {
      var tag = node('span', '', tr('card.englishTag', 'English'));
      tag.title = tr('card.englishTitle', 'Not translated yet, shown in English');
      meta.appendChild(tag);
    }
    var itemStatus = status(item);
    if (itemStatus === 'new' || itemStatus === 'updated') meta.appendChild(node('span', 'editorial-badge', itemStatus === 'new' ? tr('card.new', 'New') : tr('updates.updated', 'Updated')));
    if (itemStatus === 'seen') meta.appendChild(node('span', '', tr('updates.opened', 'Opened')));
    var time = node('time', '', item.kind === 'edition' || item.kind === 'lab'
      ? tr('updates.published', 'Published {date}', { date: dateLabel(item) })
      : tr('updates.updatedOn', 'Updated {date}', { date: dateLabel(item) }));
    time.dateTime = item.updated_at;
    // Day-only source dates never acquire fabricated hour-level precision.
    time.title = item.updated_at;
    meta.appendChild(time);
    var link = node('a', 'editorial-title', item.title);
    link.href = pageHref(item);
    if (english) link.lang = 'en';
    link.addEventListener('click', function () { capture('editorial_update_click', { id: item.id, section: item.section, placement: placement, status: itemStatus }); });
    li.append(meta, link);
    if (item.summary) {
      var summary = node('p', 'editorial-summary', item.summary);
      if (english) summary.lang = 'en';
      li.appendChild(summary);
    }
    return li;
  }
  function list(selected, placement) {
    var ul = node('ul', 'editorial-list');
    selected.forEach(function (i) { ul.appendChild(row(i, placement)); });
    return ul;
  }
  function viewAll(section) {
    var a = node('a', 'editorial-all', tr('updates.viewAll', 'View all updates →'));
    a.href = '/updates' + (section ? '?section=' + encodeURIComponent(section) : '');
    return a;
  }
  function panel(selected, title, placement) {
    var el = node('section', 'editorial-panel');
    el.setAttribute('aria-label', title);
    el.appendChild(node('h2', 'editorial-heading', title));
    el.appendChild(list(selected, placement));
    el.appendChild(viewAll());
    return el;
  }
  function renderDesk() {
    var nav = document.querySelector('.site-nav-fallback');
    if (!nav) return;
    var old = document.getElementById('editorialDeskLatest');
    if (old) old.remove();
    var el = panel(items().slice(0, 3), tr('updates.latest', 'Latest updates'), 'desk');
    el.id = 'editorialDeskLatest';
    if (!items().length) el.hidden = true;
    nav.before(el);
    document.querySelectorAll('.site-nav-fallback a[href]').forEach(function (a) {
      a.querySelectorAll('.nav-update-dot, .nav-update-sr').forEach(function (n) { n.remove(); });
      var section = ROUTE[a.getAttribute('href')];
      var count = items().filter(function (i) { return i.section === section && fresh(i) && ['new', 'updated'].includes(status(i)); }).length;
      if (!count) return;
      var badge = node('span', 'nav-update-dot', String(count));
      badge.setAttribute('aria-hidden', 'true');
      a.appendChild(badge);
      a.appendChild(node('span', 'nav-update-sr', ' ' + tr('chrome.unreadMany', '({count} new or updated items)', { count: count })));
    });
  }
  function renderCollection(host, section, limit, placement) {
    var filter = host.querySelector('[data-editorial-filter]').value;
    var sectionSelect = host.querySelector('[data-editorial-section]');
    if (sectionSelect) section = sectionSelect.value;
    var selected = items().filter(function (i) { return (!section || i.section === section) && (filter !== 'unread' || status(i) !== 'seen'); });
    var result = host.querySelector('[data-editorial-results]');
    result.replaceChildren(list(selected.slice(0, limit), placement));
    if (!selected.length) result.appendChild(node('p', 'editorial-empty', filter === 'unread' ? tr('updates.emptyUnread', 'You’re caught up here. Browse Latest to revisit an article.') : tr('updates.emptyLatest', 'No published updates yet.')));
    host.querySelector('[data-editorial-count]').textContent = filter === 'unread' ? tr('updates.countUnread', '{n} unopened items', { n: selected.length }) : tr('updates.countLatest', '{n} updates', { n: selected.length });
  }
  // The /updates filters live in its URL, so Back, reload and a shared link keep them.
  function keepInUrl(section, filter) {
    var params = new URLSearchParams(location.search);
    if (section) params.set('section', section); else params.delete('section');
    if (filter === 'unread') params.set('show', 'unread'); else params.delete('show');
    var search = params.toString();
    // A new choice starts at the top of its list.
    var entry = Object.assign({}, history.state); delete entry.updatesScrollY;
    try { history.replaceState(entry, '', location.pathname + (search ? '?' + search : '') + (location.hash || '')); } catch (e) {}
  }
  // The list draws after the catalog loads, too late for the browser's own
  // scroll restore on Back, so the entry keeps the place a reader left from.
  function keepPlace(archive) {
    archive.addEventListener('click', function (event) {
      if (!event.target.closest || !event.target.closest('a[href]')) return;
      try { history.replaceState(Object.assign({}, history.state, { updatesScrollY: Math.round(scrollY) }), ''); } catch (e) {}
    });
    var y = history.state && history.state.updatesScrollY;
    if (y > 0 && !scrollY) scrollTo(0, y);
  }
  function collection(host, section, limit, placement) {
    var query = new URLSearchParams(location.search);
    var sections = null;
    var controls = node('div', 'editorial-controls');
    var label = node('label', '', tr('updates.filterShow', 'Show') + ' ');
    var select = node('select');
    select.dataset.editorialFilter = '';
    [['latest', tr('updates.filterLatest', 'Latest')], ['unread', tr('updates.filterUnread', 'Unread')]].forEach(function (v) { var o = node('option', '', v[1]); o.value = v[0]; select.appendChild(o); });
    label.appendChild(select); controls.appendChild(label);
    if (!section) {
      var sectionLabel = node('label', '', tr('updates.sectionLabel', 'Section') + ' ');
      sections = node('select'); sections.dataset.editorialSection = '';
      var all = node('option', '', tr('updates.allSections', 'All sections')); all.value = ''; sections.appendChild(all);
      Object.keys(LABELS).forEach(function (key) { var o = node('option', '', LABELS[key]); o.value = key; sections.appendChild(o); });
      var querySection = query.get('section');
      sections.value = LABELS[querySection] ? querySection : '';
      select.value = query.get('show') === 'unread' ? 'unread' : 'latest';
      sectionLabel.appendChild(sections); controls.appendChild(sectionLabel);
    }
    var count = node('p', 'editorial-meta'); count.dataset.editorialCount = ''; count.setAttribute('role', 'status');
    var result = node('div'); result.dataset.editorialResults = '';
    host.append(controls, count, result);
    controls.addEventListener('change', function () {
      if (sections) keepInUrl(sections.value, select.value);
      renderCollection(host, section, limit, placement);
    });
    renderCollection(host, section, limit, placement);
  }
  function currentSection() { return ROUTE[location.pathname.replace(/\/+$/, '') || '/']; }
  // Mounted closed, before the catalog loads, so the page never moves when it arrives.
  function mountSectionPanel() {
    var section = currentSection();
    var chrome = document.querySelector('.site-chrome');
    if (!section || !chrome || sectionPanel) return;
    sectionPanel = node('details', 'editorial-panel editorial-section');
    sectionPanel.appendChild(node('summary', '', tr('updates.latestIn', 'Latest in {section}', { section: LABELS[section] })));
    chrome.after(sectionPanel);
  }
  function renderSections() {
    if (sectionPanel && !sectionPanel.dataset.filled) {
      sectionPanel.dataset.filled = '1';
      var section = currentSection();
      collection(sectionPanel, section, 3, 'section');
      sectionPanel.appendChild(viewAll(section));
    }
    var archive = document.getElementById('editorialUpdates');
    if (archive && !archive.querySelector('[data-editorial-filter]')) {
      archive.replaceChildren(); collection(archive, '', Infinity, 'updates');
      keepPlace(archive);
    }
  }
  function markOpened(href) {
    if (!memory) return;
    var item = items().find(function (i) { return i.href === href; });
    if (!item || opened.has(item.id + item.version)) return;
    opened.add(item.id + item.version);
    // Merge another tab's opened items before saving this item.
    try {
      var saved = JSON.parse(get('localStorage', KEY));
      if (saved && saved.schema === 2 && saved.seen && typeof saved.seen === 'object') Object.assign(memory.seen, saved.seen);
    } catch (e) {}
    reader.markItemOpened(memory, items(), href);
    persist();
    capture('editorial_update_open', { id: item.id, section: item.section });
  }
  function currentPage() {
    var path = location.pathname.replace(/\/+$/, '') || '/';
    // Localized content may lag its English source, so a translated page never
    // marks by its path. The renderer writes data-editorial-opened only on a
    // translation that is current for its English source (see run()).
    if (LOCALE_PREFIX.test(path)) return;
    if (/^\/playbook(?:\/|$)/.test(path)) return; // dynamic shells report successful render
    if (path === '/daily' || path === '/weekly') {
      var type = path.slice(1);
      var link = document.querySelector('a[href^="/api/' + type + '?"]');
      if (!link) return;
      var params = new URL(link.getAttribute('href'), location.origin).searchParams;
      path += '/' + params.get(type === 'daily' ? 'date' : 'week');
    }
    if (validHref(path)) markOpened(path);
  }
  // A page that renders its content itself (the Playbook shells) sends this
  // once the reader has the item's current content; a localized one checks
  // its translation first.
  document.addEventListener('editorial:opened', function (event) {
    if (!validHref(event.detail && event.detail.href)) return;
    readyPaths.add(event.detail.href);
    if (memory) { markOpened(event.detail.href); renderDesk();
      if (sectionPanel) renderCollection(sectionPanel, ROUTE[location.pathname], 3, 'section');
      announce(); }
  });
  window.addEventListener('storage', function (event) {
    if (event.key !== KEY || !state.data) return;
    loadMemory(); renderDesk();
    if (sectionPanel) renderCollection(sectionPanel, ROUTE[location.pathname], 3, 'section');
    var archive = document.getElementById('editorialUpdates');
    if (archive) renderCollection(archive, '', Infinity, 'updates');
    announce();
  });
  // "?locale=ko" on a localized home page (its dictionary names the language),
  // so the desk reads in the page's language; pages with no dictionary stay English.
  function localeQuery() {
    var ui = window.UI;
    return ui && ui.locale && ui.locale !== ui.defaultLocale ? '?locale=' + encodeURIComponent(ui.locale) : '';
  }
  function run() {
    if (!document.querySelector('link[href^="/editorial-updates.css"]')) {
      var style = node('link');
      style.rel = 'stylesheet';
      style.href = '/editorial-updates.css?v=20261205-glitch';
      document.head.appendChild(style);
    }
    mountSectionPanel();
    state.promise = Promise.all([
      import('/editorial-state.js?v=20261206-community'),
      fetch('/api/updates' + localeQuery(), { headers: { accept: 'application/json' } }).then(function (r) { return r.ok ? r.json() : null; })
    ]).then(function (result) { reader = result[0]; return result[1]; }).catch(function () { return null; });
    state.promise.then(function (data) {
      if (!data || data.catalog_version !== 1 || !Array.isArray(data.items)) throw new Error('catalog unavailable');
      data.items = data.items.filter(function (i) { return i && LABELS[i.section] && validHref(i.href) && typeof i.id === 'string' && /^[0-9a-f]{24}$/.test(i.version); });
      state.data = data;
      loadMemory(); currentPage(); readyPaths.forEach(markOpened);
      markOpened(document.documentElement.dataset.editorialOpened);
      renderDesk(); renderSections(); announce();
    }).catch(function () {
      var unavailable = tr('updates.unavailable', 'Updates are temporarily unavailable. Browse the Editor’s Desk sections or reload to try again.');
      var archive = document.getElementById('editorialUpdates');
      if (archive) archive.textContent = unavailable;
      if (sectionPanel && !sectionPanel.dataset.filled) {
        sectionPanel.dataset.filled = '1';
        sectionPanel.appendChild(node('p', 'editorial-empty', unavailable));
      }
    });
  }

  // Keep the knowledge-universe's independent topic visit log compatible.
  var topic = location.pathname.match(/^(?:\/[a-z]{2}(?:-[a-z]{2})?)?\/topic\/([a-z0-9][a-z0-9-]{0,80})\/?$/);
  if (topic) {
    try {
      var reads = JSON.parse(get('localStorage', 'ai_feed_topic_reads_v1') || '{}') || {};
      reads[topic[1]] = Date.now();
      Object.keys(reads).sort(function (a, b) { return reads[b] - reads[a]; }).slice(500).forEach(function (s) { delete reads[s]; });
      set('localStorage', 'ai_feed_topic_reads_v1', JSON.stringify(reads));
    } catch (e) {}
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', run);
  else run();
})();
