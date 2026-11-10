import Alpine from '@alpinejs/csp'
import focus from '@alpinejs/focus'

import { registerQuickScaleUI } from '../../src/quickscale_ui/static/quickscale_ui/js/qs-ui.js'

Alpine.plugin(focus)
registerQuickScaleUI(Alpine)
window.Alpine = Alpine
Alpine.start()
