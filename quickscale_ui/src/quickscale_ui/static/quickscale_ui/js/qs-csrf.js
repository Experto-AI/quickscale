/*
 * QuickScale htmx CSRF setup.
 *
 * Loaded after htmx on pages that make unsafe (non-GET) htmx requests. Django
 * accepts the token in an `X-CSRFToken` header, so a static script can copy it
 * from the page instead of `base.html` rendering a token into a cache-safe
 * document (design_system.md, "Behavior, forms, and caching").
 *
 * A server-injected `meta[name="csrf-token"]` wins when present, matching the
 * theme's `lib/csrf.ts` helper; otherwise the `csrftoken` cookie is read with
 * Django's last-duplicate parity, and a malformed percent-escape yields no
 * token rather than a wrong header. A caller-supplied header is never
 * overwritten.
 */

const CSRF_COOKIE_NAME = 'csrftoken';
const CSRF_META_SELECTOR = 'meta[name="csrf-token"]';
const CSRF_HEADER = 'X-CSRFToken';
const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS', 'TRACE']);

export function readCsrfCookie(cookie) {
  let token = '';
  if (!cookie) {
    return token;
  }
  for (const entry of cookie.split(';')) {
    const trimmed = entry.trim();
    const separatorIndex = trimmed.indexOf('=');
    if (
      separatorIndex === -1
      || trimmed.slice(0, separatorIndex) !== CSRF_COOKIE_NAME
    ) {
      continue;
    }
    try {
      token = decodeURIComponent(trimmed.slice(separatorIndex + 1));
    } catch {
      token = '';
    }
  }
  return token;
}

export function getCsrfToken(doc = document) {
  const injected = doc.querySelector(CSRF_META_SELECTOR)?.content;
  if (injected) {
    return injected;
  }
  return readCsrfCookie(doc.cookie);
}

export function isUnsafeMethod(verb) {
  return !SAFE_METHODS.has(String(verb || 'GET').toUpperCase());
}

function hasCsrfHeader(headers) {
  return Object.keys(headers).some(
    (name) => name.toLowerCase() === CSRF_HEADER.toLowerCase(),
  );
}

export function addCsrfHeader(event) {
  const detail = event?.detail;
  if (!detail || !isUnsafeMethod(detail.verb)) {
    return;
  }
  detail.headers = detail.headers || {};
  if (hasCsrfHeader(detail.headers)) {
    return;
  }
  const token = getCsrfToken();
  if (token) {
    detail.headers[CSRF_HEADER] = token;
  }
}

if (typeof document !== 'undefined') {
  document.addEventListener('htmx:configRequest', addCsrfHeader);
  window.QuickScale = window.QuickScale || {};
  window.QuickScale.getCsrfToken = getCsrfToken;
  window.QuickScale.addCsrfHeader = addCsrfHeader;
}
