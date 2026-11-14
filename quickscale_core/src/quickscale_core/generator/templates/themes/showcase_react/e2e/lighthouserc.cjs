/**
 * Lighthouse CI configuration for the generated public pages.
 *
 * The page-list step writes the theme's active step-5 pages, so the lane
 * audits exactly the pages the generated Playwright suite proves render
 * without JavaScript. Each URL runs three times and every assertion uses the
 * median of those runs (Lighthouse CI defaults to the optimistic best run).
 * Every budget is a warning: LCP, CLS and total blocking time are reported
 * without failing the build, and FCP and Speed Index stay unbudgeted. TTFB is
 * checked from the raw reports by `lighthouse-ttfb.cjs`, because Lighthouse CI
 * maps the `server-response-time` assertion to the document-latency insight,
 * whose value is estimated FCP savings rather than the response duration.
 */
const { readFileSync } = require('node:fs')

const pathsFile = process.env.QS_LIGHTHOUSE_PATHS
if (!pathsFile) {
  throw new Error(
    'QS_LIGHTHOUSE_PATHS must name the page-list file the Lighthouse step writes',
  )
}
const baseUrl = (
  process.env.QS_LIGHTHOUSE_BASE_URL ?? 'http://127.0.0.1:8000'
).replace(/\/+$/, '')
const paths = readFileSync(pathsFile, 'utf8')
  .split('\n')
  .map((path) => path.trim())
  .filter(Boolean)
if (paths.length === 0) {
  throw new Error(`${pathsFile} lists no public page to audit`)
}

module.exports = {
  ci: {
    collect: {
      numberOfRuns: 3,
      url: paths.map((path) => `${baseUrl}${path}`),
      settings: {
        chromeFlags: '--headless=new --no-sandbox',
      },
    },
    assert: {
      assertions: {
        'largest-contentful-paint': [
          'warn',
          { maxNumericValue: 2500, aggregationMethod: 'median' },
        ],
        'cumulative-layout-shift': [
          'warn',
          { maxNumericValue: 0.1, aggregationMethod: 'median' },
        ],
        'total-blocking-time': [
          'warn',
          { maxNumericValue: 200, aggregationMethod: 'median' },
        ],
      },
    },
    upload: {
      target: 'filesystem',
      outputDir: './node_modules/.cache/lighthouseci',
    },
  },
}
