/*
 * QuickScale widget boot.
 *
 * The generated shell loads the theme's Alpine entry, which exposes the CSP
 * build on `window.Alpine`. This module registers the kit's Alpine components
 * against that global and starts Alpine once, so every `x-data` widget on the
 * shell and module pages initializes without depending on script order.
 */

import { registerQuickScaleUI } from './qs-ui.js';

if (typeof window !== 'undefined' && window.Alpine) {
  registerQuickScaleUI(window.Alpine);
  window.Alpine.start();
}
