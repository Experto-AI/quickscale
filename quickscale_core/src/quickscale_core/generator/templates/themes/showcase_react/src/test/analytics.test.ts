import { afterEach, describe, expect, it, vi } from 'vitest'

const { init } = vi.hoisted(() => ({ init: vi.fn() }))

vi.mock('posthog-js', () => ({
  default: { init },
}))

function setConfigBlock(text: string): void {
  document.body.innerHTML = `<script type="application/json" id="quickscale-analytics">${text}</script>`
}

async function loadAnalytics() {
  vi.resetModules()
  return import('../analytics')
}

afterEach(() => {
  document.body.innerHTML = ''
  init.mockClear()
})

describe('parseAnalyticsPublicConfig', () => {
  it('returns null for absent or malformed text', async () => {
    const { parseAnalyticsPublicConfig } = await loadAnalytics()

    expect(parseAnalyticsPublicConfig(null)).toBeNull()
    expect(parseAnalyticsPublicConfig(undefined)).toBeNull()
    expect(parseAnalyticsPublicConfig('   ')).toBeNull()
    expect(parseAnalyticsPublicConfig('not json')).toBeNull()
  })
})

describe('analytics browser initialization', () => {
  it('initializes PostHog from an enabled server config block', async () => {
    setConfigBlock(
      JSON.stringify({
        enabled: true,
        posthog_api_key: 'phc_test_key',
        posthog_host: 'https://eu.i.posthog.com',
      }),
    )

    const analytics = await loadAnalytics()
    analytics.initializeAnalytics()

    expect(init).toHaveBeenCalledTimes(1)
    expect(init).toHaveBeenCalledWith(
      'phc_test_key',
      expect.objectContaining({
        api_host: 'https://eu.i.posthog.com',
        defaults: '2026-08-30',
        capture_pageview: { path: true, search: true },
        person_profiles: 'identified_only',
      }),
    )
  })

  it('stays off when the block is disabled', async () => {
    setConfigBlock(
      JSON.stringify({
        enabled: false,
        posthog_api_key: 'phc_test_key',
        posthog_host: 'https://eu.i.posthog.com',
      }),
    )

    await loadAnalytics()

    expect(init).not.toHaveBeenCalled()
  })

  it('stays off when the block is absent', async () => {
    await loadAnalytics()

    expect(init).not.toHaveBeenCalled()
  })

  it('stays off when the block is malformed', async () => {
    setConfigBlock('{"enabled":true,')

    await loadAnalytics()

    expect(init).not.toHaveBeenCalled()
  })

  it('stays off when an enabled block carries no host', async () => {
    setConfigBlock(
      JSON.stringify({
        enabled: true,
        posthog_api_key: 'phc_test_key',
        posthog_host: '',
      }),
    )

    await loadAnalytics()

    expect(init).not.toHaveBeenCalled()
  })
})
