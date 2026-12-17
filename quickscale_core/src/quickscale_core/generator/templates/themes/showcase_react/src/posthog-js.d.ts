declare module 'posthog-js' {
  interface CapturePageviewOptions {
    path?: boolean
    search?: boolean
    hash?: boolean
  }

  interface PostHogConfig {
    api_host?: string
    defaults?: '2026-08-30'
    capture_pageview?: boolean | 'history_change' | CapturePageviewOptions
    person_profiles?: 'always' | 'identified_only' | 'never'
  }

  interface PostHogClient {
    init(apiKey: string, config?: PostHogConfig): void
    capture(event: string, properties?: Record<string, unknown>): void
  }

  const posthog: PostHogClient
  export default posthog
}
