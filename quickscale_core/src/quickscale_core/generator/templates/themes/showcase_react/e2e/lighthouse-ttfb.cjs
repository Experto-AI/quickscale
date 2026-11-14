/**
 * Warn when a page's median server response time exceeds the P15 TTFB budget.
 *
 * Lighthouse 13 still reports the document's time to first byte as the
 * `server-response-time` audit's numericValue, but Lighthouse CI 0.16 maps the
 * `server-response-time` assertion id to the document-latency insight, whose
 * value is estimated FCP savings rather than the response duration. The lane
 * reads the raw report files Lighthouse CI writes and checks the median of
 * each page's runs here. A budget overrun is a warning; a missing report or
 * measurement fails loudly, so the lane cannot pass without measuring TTFB.
 */
const { readdirSync, readFileSync } = require('node:fs')
const { join } = require('node:path')

const REPORT_DIR =
  process.env.QS_LIGHTHOUSE_REPORTS ?? './node_modules/.cache/lighthouseci'
const BUDGET_MS = 800

/** Return the median of a non-empty numeric list. */
function median(values) {
  const sorted = [...values].sort((a, b) => a - b)
  const middle = Math.floor((sorted.length - 1) / 2)
  if (sorted.length % 2 === 1) return sorted[middle]
  return (sorted[middle] + sorted[middle + 1]) / 2
}

/** Group every run's server-response-time numeric value by requested URL. */
function ttfbValuesByUrl(reportDir) {
  const files = readdirSync(reportDir).filter((name) =>
    name.endsWith('.report.json'),
  )
  const values = new Map()
  for (const name of files) {
    const report = JSON.parse(readFileSync(join(reportDir, name), 'utf8'))
    const url = report.requestedUrl ?? report.finalDisplayedUrl
    const value = report.audits?.['server-response-time']?.numericValue
    if (typeof url !== 'string' || typeof value !== 'number') {
      throw new Error(`${name} carries no server-response-time measurement`)
    }
    const runs = values.get(url) ?? []
    runs.push(value)
    values.set(url, runs)
  }
  if (values.size === 0) {
    throw new Error(`${reportDir} carries no Lighthouse reports`)
  }
  return values
}

function main() {
  const valuesByUrl = ttfbValuesByUrl(REPORT_DIR)
  let overBudget = 0
  for (const [url, runs] of valuesByUrl) {
    const value = median(runs)
    if (value > BUDGET_MS) {
      overBudget += 1
      console.log(
        `::warning::${url} median TTFB ${Math.round(value)} ms exceeds the ` +
          `${BUDGET_MS} ms budget`,
      )
    } else {
      console.log(`${url} median TTFB ${Math.round(value)} ms`)
    }
  }
  console.log(
    `Checked ${valuesByUrl.size} page(s); ${overBudget} over the ` +
      `${BUDGET_MS} ms TTFB budget (warning only)`,
  )
}

main()
