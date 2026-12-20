/*
 * QuickScale htmx setup.
 *
 * Loaded after htmx on pages that use it. `responseHandling` is the kit
 * rulebook's response table (shared-design-system.md § 7, rule 4): a 204 never
 * swaps, 2xx/3xx swap, 422 and 403 swap (a 403's out-of-band permission
 * message must apply), and the remaining 4xx/5xx are errors the global error
 * handler reports and renders visibly.
 */

export const QS_RESPONSE_HANDLING = [
  { code: '204', swap: false },
  { code: '[23]..', swap: true },
  { code: '422', swap: true },
  { code: '403', swap: true, ignoreTitle: true },
  { code: '[45]..', swap: false, error: true },
];

export function configureQuickScaleHtmx(htmx) {
  htmx.config.responseHandling = QS_RESPONSE_HANDLING;
}

/*
 * A same-page htmx swap cannot update the document head, so a fragment that
 * carries a `data-qs-head` template (title, canonical, noindex state) makes
 * the enhanced page match a direct load of the pushed URL. A 403 never
 * merges its response title (`ignoreTitle`), so a denial page's title cannot
 * overwrite the current page's head. After a swap or a
 * history restore the marker's state replaces the head's title, canonical
 * link and robots meta and applies its filter values to the named form, so a
 * successful Clear (or history restore) realigns the controls while a failed
 * request leaves them untouched. Pages without a marker keep their
 * server-rendered head untouched.
 */
export function syncPageHead(state, doc) {
  if (state.title) {
    doc.title = state.title;
  }
  let canonical = doc.querySelector('link[rel="canonical"]');
  if (state.canonical) {
    if (!canonical) {
      canonical = doc.createElement('link');
      canonical.setAttribute('rel', 'canonical');
      doc.head.appendChild(canonical);
    }
    canonical.setAttribute('href', state.canonical);
  } else if (canonical) {
    canonical.remove();
  }
  let robots = doc.querySelector('meta[name="robots"]');
  if (state.noindex === 'true') {
    if (!robots) {
      robots = doc.createElement('meta');
      robots.setAttribute('name', 'robots');
      doc.head.appendChild(robots);
    }
    robots.setAttribute('content', 'noindex');
  } else if (robots) {
    robots.remove();
  }
}

function headStateFrom(root) {
  if (!root || typeof root.querySelector !== 'function') {
    return null;
  }
  const marker = root.querySelector('[data-qs-head]');
  return marker ? marker.dataset : null;
}

export function syncFormFromMarker(marker, doc) {
  const selector = marker ? marker.qsForm : undefined;
  if (!selector || !('location' in marker)) {
    return;
  }
  const form = doc.querySelector(selector);
  if (!form || !form.elements) {
    return;
  }
  const values = {
    price_min: marker.priceMin,
    price_max: marker.priceMax,
    location: marker.location,
    status: marker.status,
  };
  for (const name of Object.keys(values)) {
    const field = form.elements.namedItem(name);
    if (field) {
      field.value = values[name] || '';
      // A legacy value the current controls no longer offer (for example an
      // old sold-status bookmark) shows the direct-load default selection.
      if (field.tagName === 'SELECT' && field.selectedIndex === -1) {
        field.selectedIndex = 0;
      }
    }
  }
}

if (typeof window !== 'undefined') {
  window.QuickScale = window.QuickScale || {};
  window.QuickScale.responseHandling = QS_RESPONSE_HANDLING;
  window.QuickScale.configureHtmx = configureQuickScaleHtmx;
  window.QuickScale.syncPageHead = syncPageHead;
  if (window.htmx) {
    configureQuickScaleHtmx(window.htmx);
  }
  const syncFromMarker = (root) => {
    const state = headStateFrom(root);
    if (state) {
      syncPageHead(state, document);
      syncFormFromMarker(state, document);
    }
  };
  // Only a successful swap proves the results changed: a denied (403,
  // out-of-band message only) or failed request leaves the visible URL,
  // results, head and form exactly as they were. History pushes stay with
  // htmx's own per-response handling (hx-push-url attributes and the
  // HX-Push-Url response header), paired with each response's swap.
  document.addEventListener('htmx:afterSwap', (event) => {
    const detail = event.detail || {};
    const status = detail.xhr ? detail.xhr.status : undefined;
    if (status === undefined || (status >= 200 && status < 300)) {
      syncFromMarker(detail.target || null);
    }
  });
  document.addEventListener('htmx:historyRestore', () => {
    syncFromMarker(document);
  });
}
