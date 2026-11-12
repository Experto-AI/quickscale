import type { QuickScaleConfig } from '@/hooks/useModules'

/**
 * DOM id of the shell's non-executable seam data block.
 *
 * The generated `templates/index.html` renders `window.__QUICKSCALE__` through
 * Django's `json_script`, so the Content Security Policy sees a data block
 * rather than an executable inline script.
 */
export const SEAM_CONFIG_ELEMENT_ID = 'quickscale-config'

/**
 * Hydrate `window.__QUICKSCALE__` from the shell's JSON data block.
 *
 * Runs before `validateQuickScaleConfig()` so the validator reads the same
 * object the retired inline assignment produced. A missing block leaves the
 * global unset and lets the validator report its diagnostic; a malformed block
 * fails loudly here instead of silently rendering a disabled UI.
 */
export function hydrateQuickScaleConfig(
  documentRef: Document = document,
): QuickScaleConfig | undefined {
  const element = documentRef.getElementById(SEAM_CONFIG_ELEMENT_ID)
  if (!element?.textContent) {
    return undefined
  }

  let config: unknown
  try {
    config = JSON.parse(element.textContent)
  } catch {
    throw new Error(
      'QuickScale runtime configuration (window.__QUICKSCALE__) is malformed: ' +
        'the quickscale-config JSON block is not valid JSON.',
    )
  }

  window.__QUICKSCALE__ = config as QuickScaleConfig
  return config as QuickScaleConfig
}
