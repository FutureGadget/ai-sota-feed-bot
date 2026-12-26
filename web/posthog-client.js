(function () {
  var pending = [];
  var enabled = false;
  var disabled = false;
  var scrollDepthStarted = false;
  var engagementStarted = false;
  var linkTrackingStarted = false;
  var mascotTrackingStarted = false;
  var engagedVisit = false;
  var engagedCallbacks = [];
  // `data-track` values the static recap, story and storyline pages put on
  // their links. The home feed's `item-link` is left out: index.html already
  // sends it as `click`, the event auto_tune.py reads for source CTR.
  var TRACKED_LINKS = {
    'daily-link': 1,
    'weekly-link': 1,
    'story-link': 1,
    'story-source': 1,
    'story-related': 1,
    'story-covered': 1,
    'storyline-link': 1,
    'model-official-link': 1,
    'recap-topic': 1,
    'daily-video': 1,
    'weekly-video': 1,
    'whats-new': 1,
  };
  // Visible time on one page that counts as a person reading it.
  var ENGAGED_DWELL_MS = 10000;
  var ENGAGEMENT_INPUTS = ['pointerdown', 'keydown', 'wheel', 'touchstart'];

  function isLocalHost() {
    return /^(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\])$/.test(window.location.hostname);
  }

  function randomId(prefix) {
    if (window.crypto && window.crypto.randomUUID) return prefix + '_' + window.crypto.randomUUID();
    return prefix + '_' + Math.random().toString(36).slice(2) + '_' + Date.now();
  }

  var ANON_ID_KEY = 'ai_feed_anon_user_id';
  // Same shape as randomId('anon') with crypto.randomUUID — the only format a
  // `?rid=` from an email link may carry (see api/subscribe.js).
  var READER_ID_RE = /^anon_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
  var sessionAnonId = null;
  var profileState = 'unknown';

  // 'fresh' when this browser had no reader id before this page load. A
  // crawler that opens every page in a new browser profile is always fresh;
  // a returning reader, or one arriving from an email `rid=` link, is not.
  function readProfileState() {
    try {
      profileState = localStorage.getItem(ANON_ID_KEY) ? 'returning' : 'fresh';
    } catch (e) {
      profileState = 'unknown';
    }
  }

  // Email links carry `rid=<subscriber reader id>` so a click from a mail app's
  // in-app browser counts as the same reader instead of a new one. Adopt it as
  // this browser's id, then strip it so a copied/shared URL doesn't carry it.
  function adoptEmailReaderId() {
    try {
      var url = new URL(window.location.href);
      if (!url.searchParams.has('rid')) return;
      var rid = String(url.searchParams.get('rid') || '').trim().toLowerCase();
      url.searchParams.delete('rid');
      window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash);
      if (!READER_ID_RE.test(rid)) return;
      sessionAnonId = rid;
      profileState = 'returning';
      try {
        localStorage.setItem(ANON_ID_KEY, rid);
      } catch (e) {}
    } catch (e) {}
  }

  function getAnonUserId() {
    try {
      var v = localStorage.getItem(ANON_ID_KEY);
      if (!v) {
        v = sessionAnonId || randomId('anon');
        localStorage.setItem(ANON_ID_KEY, v);
      }
      return v;
    } catch (e) {
      if (!sessionAnonId) sessionAnonId = randomId('anon');
      return sessionAnonId;
    }
  }

  function capture(event, properties) {
    if (!event) return;
    if (enabled && window.posthog && window.posthog.capture) {
      try {
        window.posthog.capture(event, properties || {});
      } catch (e) {
        console.debug('posthog_capture_failed', e);
      }
      return;
    }
    if (!disabled) pending.push([event, properties || {}]);
  }

  function flushPending() {
    var events = pending;
    pending = [];
    for (var i = 0; i < events.length; i += 1) {
      capture(events[i][0], events[i][1]);
    }
  }

  function scrollPercent() {
    var doc = document.documentElement;
    var body = document.body;
    var scrollTop = window.pageYOffset || doc.scrollTop || body.scrollTop || 0;
    var viewport = window.innerHeight || doc.clientHeight || 0;
    var height = Math.max(
      body ? body.scrollHeight : 0,
      body ? body.offsetHeight : 0,
      doc ? doc.clientHeight : 0,
      doc ? doc.scrollHeight : 0,
      doc ? doc.offsetHeight : 0
    );
    var scrollable = Math.max(0, height - viewport);
    if (!scrollable) return 100;
    return Math.max(0, Math.min(100, Math.round(((scrollTop + viewport) / height) * 100)));
  }

  function startScrollDepthTracking() {
    if (scrollDepthStarted) return;
    scrollDepthStarted = true;

    var thresholds = [25, 50, 75, 90, 100];
    var seen = {};
    var ticking = false;
    var maxPercent = 0;

    function check() {
      ticking = false;
      maxPercent = Math.max(maxPercent, scrollPercent());
      for (var i = 0; i < thresholds.length; i += 1) {
        var threshold = thresholds[i];
        if (seen[threshold] || maxPercent < threshold) continue;
        seen[threshold] = true;
        capture('scroll_depth', {
          path: window.location.pathname,
          percent: threshold,
          max_percent: maxPercent,
        });
      }
    }

    function schedule() {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(check);
    }

    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule, { passive: true });
    window.addEventListener('pagehide', check);
    schedule();
  }

  // `engaged_visit` fires once per page load, on the first trusted input or
  // after ENGAGED_DWELL_MS of visible time. Nothing captured on load proves a
  // person was there: `scroll_depth` fires when the page fits the viewport and
  // `editorial_update_open` when the page renders.
  // Runs fn once this page load has had its `engaged_visit`: now, if it
  // already fired.
  function onEngaged(fn) {
    if (engagedVisit) fn();
    else engagedCallbacks.push(fn);
  }

  function startEngagementTracking() {
    if (engagementStarted) return;
    engagementStarted = true;
    try {
      var doc = window.document;
      var startedAt = Date.now();
      var visibleMs = 0;
      var visibleSince = null;
      var timer = null;
      var done = false;

      function isVisible() {
        return !doc || doc.visibilityState !== 'hidden';
      }

      function stop() {
        done = true;
        if (timer) window.clearTimeout(timer);
        for (var i = 0; i < ENGAGEMENT_INPUTS.length; i += 1) {
          window.removeEventListener(ENGAGEMENT_INPUTS[i], onInput, true);
        }
        if (doc) doc.removeEventListener('visibilitychange', onVisibility);
      }

      function engaged(trigger) {
        if (done) return;
        stop();
        capture('engaged_visit', {
          path: window.location.pathname,
          trigger: trigger,
          ms_since_load: Date.now() - startedAt,
        });
        engagedVisit = true;
        var callbacks = engagedCallbacks;
        engagedCallbacks = [];
        for (var i = 0; i < callbacks.length; i += 1) {
          try {
            callbacks[i]();
          } catch (e) {
            console.debug('posthog_engaged_callback_failed', e);
          }
        }
      }

      function onInput(event) {
        if (event && event.isTrusted === false) return;
        engaged(event && event.type ? event.type : 'input');
      }

      function arm() {
        visibleSince = Date.now();
        timer = window.setTimeout(function () {
          engaged('dwell');
        }, Math.max(0, ENGAGED_DWELL_MS - visibleMs));
      }

      function onVisibility() {
        if (done) return;
        if (isVisible()) {
          if (visibleSince === null) arm();
          return;
        }
        if (visibleSince !== null) visibleMs += Date.now() - visibleSince;
        visibleSince = null;
        if (timer) window.clearTimeout(timer);
        timer = null;
      }

      for (var i = 0; i < ENGAGEMENT_INPUTS.length; i += 1) {
        window.addEventListener(ENGAGEMENT_INPUTS[i], onInput, { capture: true, passive: true });
      }
      if (doc) doc.addEventListener('visibilitychange', onVisibility);
      if (isVisible()) arm();
    } catch (e) {
      console.debug('posthog_engagement_failed', e);
    }
  }

  // One `recap_link_click` per trusted click (or middle-click) on a tracked
  // link. Clicks before the SDK loads queue in `pending` like any capture.
  function startLinkTracking() {
    if (linkTrackingStarted) return;
    linkTrackingStarted = true;
    var doc = window.document;
    if (!doc || !doc.addEventListener) return;

    function onClick(event) {
      try {
        if (!event || event.isTrusted === false) return;
        if (event.type === 'auxclick' && event.button !== 1) return;
        var target = event.target;
        var link = target && target.closest ? target.closest('a[data-track]') : null;
        if (!link) return;
        var track = link.getAttribute('data-track');
        if (!TRACKED_LINKS[track]) return;
        var href = link.getAttribute('href') || '';
        var section = link.closest('section[id]');
        var same = doc.querySelectorAll('a[data-track="' + track + '"]');
        var position = Array.prototype.indexOf.call(same, link);
        capture('recap_link_click', {
          track: track,
          url: href,
          external: /^https?:\/\//i.test(href) && !/^https?:\/\/(www\.)?llm-digest\.com/i.test(href),
          path: window.location.pathname,
          section: section ? section.getAttribute('id') : null,
          position: position >= 0 ? position + 1 : null,
        });
      } catch (e) {
        console.debug('posthog_link_track_failed', e);
      }
    }

    doc.addEventListener('click', onClick, true);
    doc.addEventListener('auxclick', onClick, true);
  }

  // The mascot's usage events (web/mascot/mascot.js USAGE_EVENT), by detail type.
  var MASCOT_EVENTS = {
    poke: 'mascot_poke',
    drop: 'mascot_drop',
    dismiss: 'mascot_dismiss',
  };

  function shortString(value) {
    return typeof value === 'string' && value ? value.slice(0, 32) : null;
  }

  function startMascotTracking() {
    if (mascotTrackingStarted) return;
    mascotTrackingStarted = true;
    var doc = window.document;
    if (!doc || !doc.addEventListener) return;
    doc.addEventListener('bubblebuddy', function (event) {
      var detail = event && event.detail;
      if (!detail || typeof detail !== 'object') return;
      if (!Object.prototype.hasOwnProperty.call(MASCOT_EVENTS, detail.type)) return;
      capture(MASCOT_EVENTS[detail.type], {
        placement: shortString(detail.placement),
        pointer_type: shortString(detail.pointerType),
        perch: shortString(detail.perch),
        path: window.location.pathname,
      });
    });
  }

  function installPostHogSnippet() {
    !(function (t, e) {
      var o, n, p, r;
      e.__SV ||
        ((window.posthog = e),
        (e._i = []),
        (e.init = function (i, s, a) {
          function g(t, e) {
            var o = e.split(".");
            (2 == o.length && ((t = t[o[0]]), (e = o[1])),
              (t[e] = function () {
                t.push([e].concat(Array.prototype.slice.call(arguments, 0)));
              }));
          }
          (((p = t.createElement("script")).type = "text/javascript"),
            (p.crossOrigin = "anonymous"),
            (p.async = !0),
            (p.src =
              s.api_host.replace(".i.posthog.com", "-assets.i.posthog.com") + "/static/array.js"),
            (r = t.getElementsByTagName("script")[0]).parentNode.insertBefore(p, r));
          var u = e;
          for (
            void 0 !== a ? (u = e[a] = []) : (a = "posthog"),
              u.people = u.people || [],
              u.toString = function (t) {
                var e = "posthog";
                return ("posthog" !== a && (e += "." + a), t || (e += " (stub)"), e);
              },
              u.people.toString = function () {
                return u.toString(1) + ".people (stub)";
              },
              o =
                "init capture register register_once register_for_session unregister unregister_for_session getFeatureFlag getFeatureFlagResult isFeatureEnabled reloadFeatureFlags updateEarlyAccessFeatureEnrollment getEarlyAccessFeatures on onFeatureFlags onSessionId getSurveys getActiveMatchingSurveys renderSurvey canRenderSurvey getNextSurveyStep identify setPersonProperties group resetGroups setPersonPropertiesForFlags resetPersonPropertiesForFlags setGroupPropertiesForFlags reset get_distinct_id getGroups get_session_id get_session_replay_url alias set_config startSessionRecording stopSessionRecording sessionRecordingStarted captureException loadToolbar get_property getSessionProperty createPersonProfile opt_in_capturing opt_out_capturing has_opted_in_capturing has_opted_out_capturing clear_opt_in_out_capturing debug".split(
                  " ",
                ),
              n = 0;
            n < o.length;
            n++
          )
            g(u, o[n]);
          e._i.push([i, s, a]);
        }),
        (e.__SV = 1));
    })(document, window.posthog || []);
  }

  async function init() {
    try {
      if (isLocalHost()) {
        disabled = true;
        pending = [];
        return;
      }

      var res = await fetch('/api/client-config', { headers: { accept: 'application/json' } });
      if (!res.ok) {
        disabled = true;
        pending = [];
        return;
      }
      var cfg = await res.json();
      var ph = (cfg && cfg.posthog) || {};
      if (!ph.enabled || !ph.project_api_key) {
        disabled = true;
        pending = [];
        return;
      }

      installPostHogSnippet();

      window.posthog.init(ph.project_api_key, {
        api_host: ph.host || 'https://assets.llm-digest.com',
        ui_host: ph.ui_host || 'https://us.posthog.com',
        defaults: ph.defaults || '2026-05-30',
        person_profiles: 'identified_only',
        autocapture: false,
        // Emit the standard `$pageview` (SPA-aware) so PostHog Web Analytics
        // counts visitors/sessions/pages. This is the single source of pageview
        // telemetry — the legacy custom `page_view` capture was removed because
        // it duplicated every `$pageview` (see decision-log.md, 2026-07-13).
        capture_pageview: 'history_change',
        capture_pageleave: true,
        persistence: 'localStorage+cookie',
        loaded: function (sdk) {
          // Registered before the initial `$pageview`, so every event from
          // this page carries it.
          sdk.register({ profile_state: profileState, display_mode: displayMode() });
          var anon = getAnonUserId();
          sdk.identify(anon);
          window.__posthogEnabled = true;
          enabled = true;
          startScrollDepthTracking();
          flushPending();
        },
      });
    } catch (e) {
      disabled = true;
      pending = [];
      console.debug('posthog_init_failed', e);
    }
  }

  // 'standalone' in an installed Home Screen app, else 'browser'.
  function displayMode() {
    try {
      if (navigator.standalone === true) return 'standalone';
      return window.matchMedia('(display-mode: standalone)').matches || window.matchMedia('(display-mode: fullscreen)').matches
        ? 'standalone'
        : 'browser';
    } catch (e) {
      return 'browser';
    }
  }

  readProfileState();
  adoptEmailReaderId();

  window.aiFeedPostHog = {
    capture: capture,
    getAnonUserId: getAnonUserId,
    getProfileState: function () {
      return profileState;
    },
    init: init,
    onEngaged: onEngaged,
    startEngagementTracking: startEngagementTracking,
    startScrollDepthTracking: startScrollDepthTracking,
    startLinkTracking: startLinkTracking,
  };

  startEngagementTracking();
  startLinkTracking();
  startMascotTracking();
  init();
})();
