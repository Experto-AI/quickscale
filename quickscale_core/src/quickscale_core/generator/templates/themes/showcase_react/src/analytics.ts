import { initializeAnalytics } from './quickscaleAnalytics'
import { analyticsInitOverrides } from './analyticsOverrides'

export { initializeAnalytics, parseAnalyticsPublicConfig } from './quickscaleAnalytics'
export { analyticsInitOverrides } from './analyticsOverrides'

initializeAnalytics(analyticsInitOverrides)
