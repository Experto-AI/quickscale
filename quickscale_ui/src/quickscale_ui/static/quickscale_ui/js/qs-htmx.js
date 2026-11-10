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
  { code: '403', swap: true },
  { code: '[45]..', swap: false, error: true },
];

export function configureQuickScaleHtmx(htmx) {
  htmx.config.responseHandling = QS_RESPONSE_HANDLING;
}

if (typeof window !== 'undefined') {
  window.QuickScale = window.QuickScale || {};
  window.QuickScale.responseHandling = QS_RESPONSE_HANDLING;
  window.QuickScale.configureHtmx = configureQuickScaleHtmx;
  if (window.htmx) {
    configureQuickScaleHtmx(window.htmx);
  }
}
