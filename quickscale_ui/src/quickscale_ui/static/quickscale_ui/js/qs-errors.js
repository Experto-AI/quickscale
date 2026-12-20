/*
 * QuickScale failure detection (P10).
 *
 * Loaded as a module on every generated page. It reports uncaught JavaScript
 * errors, unhandled rejections, CSP violations and htmx failures to the
 * project's report endpoint, shows the visible failure message on htmx
 * errors, gives islands a mount-failure state, and marks <html
 * data-qs-ready> once the handlers are installed. The report endpoint is the
 * `quickscale_ui.reporting.csp_report` view; `data-qs-report-url` on <html>
 * overrides the default `/csp-report/` path. Reports carry a token-stripped
 * path, never the full URL: the query string, fragment and every
 * token-shaped path segment are removed before the payload leaves the page.
 */

export const QS_ERROR_MESSAGE =
  'Something went wrong, reload the page and try again.';

const REPORT_URL_ATTRIBUTE = 'data-qs-report-url';
const DEFAULT_REPORT_URL = '/csp-report/';
const MAX_STACK_LENGTH = 4000;
const MAX_PATH_LENGTH = 500;
const TOKEN_SEGMENT = /^[A-Za-z0-9_~-]{20,}$/;
const EMAIL_ADDRESS = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;

let installed = false;

function currentDocument() {
  return typeof document === 'undefined' ? null : document;
}

export function reportUrl() {
  const root = currentDocument()?.documentElement;
  const configured = root?.getAttribute(REPORT_URL_ATTRIBUTE);
  return configured || DEFAULT_REPORT_URL;
}

function redactPathSegment(segment) {
  if (
    TOKEN_SEGMENT.test(segment)
    && /\d/.test(segment)
    && /[A-Za-z]/.test(segment)
  ) {
    return '<redacted>';
  }
  return segment.replace(EMAIL_ADDRESS, '<email>');
}

export function redactedPath() {
  if (typeof window === 'undefined' || !window.location) {
    return '';
  }
  return (window.location.pathname || '')
    .split('/')
    .map(redactPathSegment)
    .join('/')
    .slice(0, MAX_PATH_LENGTH);
}

export function reportFailure(kind, details = {}) {
  if (typeof window === 'undefined' || typeof window.fetch !== 'function') {
    return;
  }
  const payload = {
    kind,
    path: redactedPath(),
    message: String(details.message || ''),
    source: String(details.source || ''),
    line: Number(details.line || 0),
    column: Number(details.column || 0),
    stack: String(details.stack || '').slice(0, MAX_STACK_LENGTH),
    status: Number(details.status || 0),
    target: String(details.target || ''),
    userAgent: typeof navigator === 'undefined' ? '' : navigator.userAgent,
  };
  try {
    window
      .fetch(reportUrl(), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        keepalive: true,
        credentials: 'same-origin',
      })
      .catch(() => {});
  } catch {
    // A failure while reporting must never recurse into the handlers.
  }
}

export function showFailure(message = QS_ERROR_MESSAGE) {
  const doc = currentDocument();
  if (!doc || !doc.body) {
    return null;
  }
  let region = doc.getElementById('qs-failure');
  if (!region) {
    region = doc.createElement('div');
    region.id = 'qs-failure';
    region.className = 'qs-alert qs-alert-destructive';
    region.setAttribute('role', 'alert');
    const messages = doc.getElementById('qs-messages');
    (messages || doc.body).prepend(region);
  }
  region.textContent = message;
  return region;
}

function replaceWithServerError(html) {
  const doc = currentDocument();
  if (!doc || !doc.body || typeof DOMParser === 'undefined') {
    showFailure();
    return;
  }
  const parsed = new DOMParser().parseFromString(html, 'text/html');
  if (!parsed.body) {
    showFailure();
    return;
  }
  if (parsed.head && doc.head) {
    doc.head.replaceWith(doc.adoptNode(parsed.head));
  }
  doc.body.replaceWith(doc.adoptNode(parsed.body));
}

export function handleHtmxFailure(event) {
  if (event) {
    // The document listener and the requesting element's own armed listener
    // (below) can both receive the same failure; report it once.
    if (event.__qsFailureHandled) {
      return;
    }
    event.__qsFailureHandled = true;
  }
  const type = event && event.type ? event.type : 'htmx:error';
  const detail = (event && event.detail) || {};
  const xhr = detail.xhr || {};
  const status = Number(xhr.status || 0);
  const target = detail.target || detail.elt;
  reportFailure('htmx-error', {
    message:
      xhr.statusText ||
      (type === 'htmx:responseError'
        ? 'htmx response error'
        : 'htmx network error'),
    status,
    source: type,
    target: target && target.id ? `#${target.id}` : '',
  });
  if (
    type === 'htmx:responseError'
    && status >= 500
    && typeof xhr.responseText === 'string'
    && xhr.responseText.trim().startsWith('<')
  ) {
    const doc = currentDocument();
    const isPageTarget = !target || !doc || target === doc.body;
    if (isPageTarget) {
      const html = xhr.responseText;
      window.setTimeout(() => replaceWithServerError(html), 0);
      return;
    }
    // A fragment-targeted request (a results region, not the page) reports
    // the failure in place instead of replacing the whole document.
  }
  showFailure();
}

const armedRequestListeners = new WeakMap();

function disarmRequestErrorReporting(elt) {
  const forward = armedRequestListeners.get(elt);
  if (!forward) {
    return;
  }
  elt.removeEventListener('htmx:responseError', forward);
  elt.removeEventListener('htmx:sendError', forward);
  armedRequestListeners.delete(elt);
}

/*
 * A swapping response can detach the requesting element (a Clear link
 * inside the results region an overlapping Apply replaces) before a slow
 * failure arrives; htmx then dispatches the failure on the detached
 * element, which never reaches this document listener. Arming a
 * once-only listener directly on the requesting element at
 * `htmx:beforeRequest` time — while it is still attached — keeps that
 * failure reported and announced. Successful requests disarm on
 * `htmx:afterRequest`.
 */
function armRequestErrorReporting(event) {
  const detail = (event && event.detail) || {};
  const elt =
    event && event.target && typeof event.target.addEventListener === 'function'
      ? event.target
      : detail.elt;
  if (!elt || typeof elt.addEventListener !== 'function') {
    return;
  }
  disarmRequestErrorReporting(elt);
  const forward = (failureEvent) => handleHtmxFailure(failureEvent);
  armedRequestListeners.set(elt, forward);
  elt.addEventListener('htmx:responseError', forward, { once: true });
  elt.addEventListener('htmx:sendError', forward, { once: true });
}

function disarmAfterRequest(event) {
  const detail = (event && event.detail) || {};
  const elt =
    event && event.target && typeof event.target.removeEventListener === 'function'
      ? event.target
      : detail.elt;
  if (elt && typeof elt.removeEventListener === 'function') {
    disarmRequestErrorReporting(elt);
  }
}

export function handleCspViolation(event) {
  reportFailure('csp-violation', {
    message:
      event.violatedDirective || event.effectiveDirective || 'CSP violation',
    source: event.sourceFile || event.documentURI || '',
    line: event.lineNumber,
    column: event.columnNumber,
    stack: event.sample,
    target: event.blockedURI,
  });
}

export function handleJsError(event) {
  if (!event.message && !event.error) {
    return;
  }
  reportFailure('javascript-error', {
    message: event.message || 'Uncaught error',
    source: event.filename || '',
    line: event.lineno,
    column: event.colno,
    stack: event.error && event.error.stack ? event.error.stack : '',
  });
}

export function handleRejection(event) {
  const reason = event.reason;
  const message =
    reason && reason.message
      ? reason.message
      : String(reason || 'Unhandled rejection');
  reportFailure('unhandledrejection', {
    message,
    stack: reason && reason.stack ? reason.stack : '',
  });
}

export function islandFailed(element, error) {
  if (!element) {
    return;
  }
  reportFailure('island-mount', {
    message:
      error && error.message
        ? error.message
        : String(error || 'Island mount failed'),
    stack: error && error.stack ? error.stack : '',
    target: element.tagName ? element.tagName.toLowerCase() : '',
  });
  element.setAttribute('data-state', 'error');
  element.setAttribute('aria-busy', 'false');
  let message = element.querySelector('[data-qs-island-error]');
  if (!message) {
    const doc = element.ownerDocument || currentDocument();
    message = doc.createElement('p');
    message.setAttribute('data-qs-island-error', '');
    message.className = 'qs-alert qs-alert-destructive';
    message.setAttribute('role', 'alert');
    element.replaceChildren(message);
  }
  message.textContent = QS_ERROR_MESSAGE;
}

export function installErrorDetection() {
  if (installed || typeof window === 'undefined') {
    return false;
  }
  const doc = currentDocument();
  if (!doc || !doc.documentElement) {
    return false;
  }
  installed = true;
  window.addEventListener('error', handleJsError);
  window.addEventListener('unhandledrejection', handleRejection);
  doc.addEventListener('securitypolicyviolation', handleCspViolation);
  doc.addEventListener('htmx:responseError', handleHtmxFailure);
  doc.addEventListener('htmx:sendError', handleHtmxFailure);
  doc.addEventListener('htmx:beforeRequest', armRequestErrorReporting);
  doc.addEventListener('htmx:afterRequest', disarmAfterRequest);
  doc.documentElement.setAttribute('data-qs-ready', '');
  return true;
}

if (typeof window !== 'undefined') {
  window.QuickScale = window.QuickScale || {};
  window.QuickScale.errorMessage = QS_ERROR_MESSAGE;
  window.QuickScale.redactedPath = redactedPath;
  window.QuickScale.reportFailure = reportFailure;
  window.QuickScale.showFailure = showFailure;
  window.QuickScale.islandFailed = islandFailed;
  window.QuickScale.installErrorDetection = installErrorDetection;
  installErrorDetection();
}
