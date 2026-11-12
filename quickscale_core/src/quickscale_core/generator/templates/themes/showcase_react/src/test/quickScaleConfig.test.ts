import { afterEach, describe, expect, it } from 'vitest'

import type { QuickScaleConfig } from '@/hooks/useModules'
import {
  hydrateQuickScaleConfig,
  SEAM_CONFIG_ELEMENT_ID,
} from '@/lib/quickScaleConfig'

function renderConfigBlock(body: string): void {
  document.body.innerHTML =
    `<script id="${SEAM_CONFIG_ELEMENT_ID}" type="application/json">` +
    `${body}</script>`
}

describe('quickScaleConfig', () => {
  afterEach(() => {
    delete window.__QUICKSCALE__
    document.body.innerHTML = ''
  })

  it('hydrates the runtime seam from the JSON data block', () => {
    renderConfigBlock('{"projectName":"probe","modules":{}}')

    const config = hydrateQuickScaleConfig()

    expect(config).toEqual({ projectName: 'probe', modules: {} })
    expect(window.__QUICKSCALE__).toEqual(config)
  })

  it('leaves the seam unset when the shell renders no data block', () => {
    expect(hydrateQuickScaleConfig()).toBeUndefined()
    expect(window.__QUICKSCALE__).toBeUndefined()
  })

  it('fails loudly and keeps the previous seam on malformed JSON', () => {
    window.__QUICKSCALE__ = {
      projectName: 'previous',
    } as unknown as QuickScaleConfig
    renderConfigBlock('{not json')

    expect(() => hydrateQuickScaleConfig()).toThrowError(
      'the quickscale-config JSON block is not valid JSON',
    )
    expect(window.__QUICKSCALE__?.projectName).toBe('previous')
  })
})
