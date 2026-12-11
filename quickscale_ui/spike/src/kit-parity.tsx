import * as React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'

import { Badge } from '../../../quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/components/kit/badge'
import { Button } from '../../../quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/src/components/kit/button'

/**
 * Server-render the kit React components an island reuses, so the host parity
 * check can compare their structure and states with the Django partials.
 *
 * Inputs are the exact props the blog reading-progress island passes. Keep the
 * keys in sync with `quickscale_ui/tests/kit_island_parity.py`; a host test
 * fails when they drift.
 */
const outputs: Record<string, string> = {
  'badge-secondary': renderToStaticMarkup(
    React.createElement(Badge, { variant: 'secondary' }, 'Label'),
  ),
  'button-ghost-sm': renderToStaticMarkup(
    React.createElement(Button, { variant: 'ghost', size: 'sm' }, 'Label'),
  ),
}

process.stdout.write(JSON.stringify(outputs))
