import posthog from 'posthog-js'

interface AnalyticsPublicConfig {
  enabled?: boolean
  posthog_api_key?: string
  posthog_host?: string
}

const ANALYTICS_CONFIG_SELECTOR = '#quickscale-analytics'

let analyticsInitialized = false

export function parseAnalyticsPublicConfig(
  text: string | null | undefined,
): AnalyticsPublicConfig | null {
  const candidate = text?.trim() ?? ''
  if (!candidate) {
    return null
  }
  try {
    return JSON.parse(candidate) as AnalyticsPublicConfig
  } catch {
    return null
  }
}

function readAnalyticsPublicConfig(): AnalyticsPublicConfig | null {
  return parseAnalyticsPublicConfig(document.querySelector(ANALYTICS_CONFIG_SELECTOR)?.textContent)
}

export function initializeAnalytics(): void {
  if (analyticsInitialized) {
    return
  }

  const config = readAnalyticsPublicConfig()
  if (!config?.enabled) {
    return
  }

  const apiKey = config.posthog_api_key?.trim() ?? ''
  const host = config.posthog_host?.trim() ?? ''
  if (!apiKey || !host) {
    return
  }

  posthog.init(apiKey, {
    api_host: host,
    defaults: '2026-08-30',
    capture_pageview: { path: true, search: true },
    person_profiles: 'identified_only',
  })
  analyticsInitialized = true
}

initializeAnalytics()
