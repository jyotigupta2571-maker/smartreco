/**
 * SmartReco — Behavioral Event Tracker
 * 
 * Captures user signals (views, searches, category clicks, time-on-page)
 * and batches them to /api/events every FLUSH_INTERVAL ms.
 * Only active when window.SR_LOGGED_IN is true (set by base.html).
 */
(function () {
  'use strict';

  if (!window.SR_LOGGED_IN) return;

  // ── Configuration ──────────────────────────────────────────────────────────
  const FLUSH_INTERVAL = 8000;   // ms between batch sends
  const SESSION_KEY    = 'sr_session';
  const ENDPOINT       = '/api/events';

  // ── Session ID (persisted for the browser session) ─────────────────────────
  function getSessionId() {
    let sid = sessionStorage.getItem(SESSION_KEY);
    if (!sid) {
      sid = 'sess_' + Math.random().toString(36).slice(2) + Date.now().toString(36);
      sessionStorage.setItem(SESSION_KEY, sid);
    }
    return sid;
  }

  const SESSION_ID = getSessionId();

  // ── Event queue ─────────────────────────────────────────────────────────────
  let queue = [];

  /**
   * Push one event onto the queue.
   * @param {string} eventType  - e.g. "product_view", "search"
   * @param {number|null} productId
   * @param {object} metadata   - arbitrary JSON-serializable payload
   */
  function track(eventType, productId, metadata) {
    queue.push({
      event_type: eventType,
      product_id: productId || null,
      metadata:   metadata  || {},
      session_id: SESSION_ID,
    });
  }

  // ── Batch flush ─────────────────────────────────────────────────────────────
  function flush() {
    if (queue.length === 0) return;
    const batch = queue.splice(0);  // drain queue atomically

    // navigator.sendBeacon is preferred on page unload (no-wait)
    const payload = JSON.stringify(batch);

    if (typeof navigator.sendBeacon === 'function' &&
        document.visibilityState === 'hidden') {
      navigator.sendBeacon(ENDPOINT, new Blob([payload], { type: 'application/json' }));
      return;
    }

    fetch(ENDPOINT, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: payload,
      keepalive: true,
    }).catch(function () {
      // Re-queue on failure (best-effort)
      queue = batch.concat(queue);
    });
  }

  // Periodic flush
  setInterval(flush, FLUSH_INTERVAL);

  // Flush on page hide (tab switch, close, navigate away)
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') flush();
  });

  // ── Auto-track: course card / CTA clicks ────────────────────────────────────
  document.addEventListener('click', function (e) {
    // .course-card click → product_view
    var card = e.target.closest('.course-card[data-product-id]');
    if (card) {
      var pid = parseInt(card.dataset.productId, 10);
      if (pid) track('product_view', pid, {});
    }

    // .course-cta button/link → course_click
    var cta = e.target.closest('.course-cta[data-product-id]');
    if (cta) {
      var pid = parseInt(cta.dataset.productId, 10);
      if (pid) track('course_click', pid, {});
    }
  });

  // ── Auto-track: page view ───────────────────────────────────────────────────
  track('page_view', null, { path: window.location.pathname });

  // ── Auto-track: product detail page (data-track-view attribute) ─────────────
  var detailContainer = document.querySelector('[data-track-view="true"][data-product-id]');
  if (detailContainer) {
    var pid = parseInt(detailContainer.dataset.productId, 10);
    if (pid) track('product_view', pid, {});
  }

  // ── Auto-track: search form submissions ─────────────────────────────────────
  document.addEventListener('submit', function (e) {
    var form = e.target;
    var searchInput = form.querySelector('[data-track-search="true"]');
    if (searchInput && searchInput.value.trim()) {
      track('search', null, { query: searchInput.value.trim() });
    }
  });

  // ── Auto-track: search input (debounced, on enter / submit) ─────────────────
  document.querySelectorAll('[data-track-search="true"]').forEach(function (input) {
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' && input.value.trim()) {
        track('search', null, { query: input.value.trim() });
      }
    });
  });

  // ── Expose public API ───────────────────────────────────────────────────────
  window.SmartReco = { track: track, flush: flush };

})();
