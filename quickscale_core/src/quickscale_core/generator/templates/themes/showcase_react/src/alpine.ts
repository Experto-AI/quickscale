import Alpine from '@alpinejs/csp'

// Expose the CSP build for the kit's component module, which registers each
// `Alpine.data` component on this global before the shell's boot module starts
// it. The module build does not start Alpine by itself.
const globalWindow = window as unknown as { Alpine: typeof Alpine }
globalWindow.Alpine = Alpine
