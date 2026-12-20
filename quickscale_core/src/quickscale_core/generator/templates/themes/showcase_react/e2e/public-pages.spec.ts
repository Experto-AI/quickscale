import { createHash } from 'node:crypto'

import { test, expect } from '@playwright/test'
import type { Browser, Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

import {
  BROWSER_PATHS,
  PUBLIC_PAGES,
  applyRootEnvironment,
  developmentAssetOrigin,
  readModuleFlags as readModuleFlagsFromShell,
} from './public-pages'
import type { PublicPage } from './public-pages'

type ModuleFlags = Record<string, boolean>

const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']

let moduleFlags: ModuleFlags = {}

/**
 * Read the enabled module list from the shell document.
 *
 * The Django shell lists the installed-and-enabled modules, so the suite never
 * tests a page an installed-but-off module does not mount.
 */
async function readModuleFlags(browser: Browser): Promise<ModuleFlags> {
  const context = await browser.newContext()
  const page = await context.newPage()
  try {
    return await readModuleFlagsFromShell(page)
  } finally {
    await context.close()
  }
}

function activePublicPages(): readonly PublicPage[] {
  return PUBLIC_PAGES.filter(
    (page) => page.module === undefined || moduleFlags[page.module] === true,
  )
}

function activeBrowserPaths(): readonly string[] {
  return [
    '/',
    ...activePublicPages().map((page) => page.path),
  ]
}

type CspViolation = {
  blockedURI: string
  effectiveDirective: string
  violatedDirective: string
}

/**
 * Wait for the kit's failure detector to initialize.
 *
 * `qs-errors.js` installs the global error, rejection, CSP and htmx handlers
 * and then marks `<html data-qs-ready>`. A page that never carries the marker
 * has lost its failure detection, so the wait turns that regression into a
 * browser failure instead of a silent one.
 */
async function waitForReady(page: Page, path: string): Promise<void> {
  try {
    await page.waitForFunction(
      () => document.documentElement.hasAttribute('data-qs-ready'),
      undefined,
      { timeout: 10_000 },
    )
  } catch {
    throw new Error(
      `${path} never marked the document ready; the kit's failure-detection script did not initialize`,
    )
  }
}

/**
 * The CSP check exempts only the development asset origin, only under the
 * report-only development policy, and only for asset loads, so an enforcing
 * policy or any other cross-origin resource still fails.
 */
function isDevelopmentAssetViolation(
  violation: CspViolation,
  reportOnly: boolean,
): boolean {
  const configuredOrigin = developmentAssetOrigin()
  if (
    !reportOnly ||
    configuredOrigin === null ||
    !/^https?:/i.test(violation.blockedURI)
  ) {
    return false
  }
  let origin: string
  try {
    origin = new URL(violation.blockedURI).origin
  } catch {
    return false
  }
  return (
    origin === configuredOrigin &&
    /^(style-src|font-src|img-src)/.test(violation.effectiveDirective)
  )
}

/** The SA377 policy: same-origin scripts plus the one fixed bootstrap. */
function expectStrictPolicy(
  path: string,
  headers: Record<string, string>,
): { reportOnly: boolean } {
  const enforcing = headers['content-security-policy']
  const reportOnlyPolicy = headers['content-security-policy-report-only']
  const policy = enforcing ?? reportOnlyPolicy
  expect(policy, `${path} must send a Content Security Policy header`).toBeTruthy()
  const scriptSrc = (policy ?? '')
    .split(';')
    .map((directive) => directive.trim())
    .find((directive) => directive.startsWith('script-src '))
  expect(scriptSrc, `${path} must declare script-src`).toBeTruthy()
  expect(scriptSrc).toContain("'self'")
  expect(scriptSrc).toMatch(/'sha256-[A-Za-z0-9+/=]+'/)
  expect(scriptSrc).not.toContain("'unsafe-inline'")
  expect(scriptSrc).not.toContain("'unsafe-eval'")
  return { reportOnly: enforcing === undefined && reportOnlyPolicy !== undefined }
}

/** Absolute hrefs of the page's main-region links. */
async function mainLinkHrefs(page: Page): Promise<string[]> {
  return page.locator('main a[href]').evaluateAll((anchors) =>
    anchors.map((anchor) => anchor.href),
  )
}

type PageHead = {
  title: string
  canonical: string | null
  robots: string | null
}

/** Title, canonical href and robots content the document head carries. */
async function readPageHead(page: Page): Promise<PageHead> {
  return page.evaluate(() => ({
    title: document.title,
    canonical:
      document.querySelector('link[rel="canonical"]')?.getAttribute('href') ??
      null,
    robots:
      document.querySelector('meta[name="robots"]')?.getAttribute('content') ??
      null,
  }))
}

test('resolves the development asset origin from the project settings', () => {
  expect(
    developmentAssetOrigin({
      QS_FRONTEND_ORIGIN: '',
      QS_FRONTEND_HOST_PORT: '5174',
    }),
  ).toBe('http://localhost:5174')
  expect(
    developmentAssetOrigin({ QS_FRONTEND_ORIGIN: '  https://tunnel.example/  ' }),
  ).toBe('https://tunnel.example')
  expect(developmentAssetOrigin({ QS_FRONTEND_ORIGIN: 'not a url' })).toBeNull()
  expect(developmentAssetOrigin({})).toBe('http://localhost:5173')
})

test('applies root environment defaults without inventing values', () => {
  const originalOrigin = process.env.QS_FRONTEND_ORIGIN
  const originalPort = process.env.QS_FRONTEND_HOST_PORT
  try {
    delete process.env.QS_FRONTEND_ORIGIN
    delete process.env.QS_FRONTEND_HOST_PORT
    applyRootEnvironment({})
    expect(process.env.QS_FRONTEND_ORIGIN).toBeUndefined()
    expect(developmentAssetOrigin()).toBe('http://localhost:5173')

    applyRootEnvironment({ QS_FRONTEND_HOST_PORT: '5174' })
    expect(process.env.QS_FRONTEND_ORIGIN).toBeUndefined()
    expect(developmentAssetOrigin()).toBe('http://localhost:5174')

    applyRootEnvironment({
      QS_FRONTEND_ORIGIN: '',
      QS_FRONTEND_HOST_PORT: '5174',
    })
    expect(developmentAssetOrigin()).toBe('http://localhost:5174')
  } finally {
    if (originalOrigin === undefined) {
      delete process.env.QS_FRONTEND_ORIGIN
    } else {
      process.env.QS_FRONTEND_ORIGIN = originalOrigin
    }
    if (originalPort === undefined) {
      delete process.env.QS_FRONTEND_HOST_PORT
    } else {
      process.env.QS_FRONTEND_HOST_PORT = originalPort
    }
  }
})

test.beforeAll(async ({ browser }) => {
  moduleFlags = await readModuleFlags(browser)
})

test.describe('public pages without JavaScript', () => {
  for (const publicPage of PUBLIC_PAGES) {
    test(`${publicPage.path} renders its content without JavaScript`, async ({
      browser,
    }) => {
      test.skip(
        publicPage.module !== undefined && moduleFlags[publicPage.module] !== true,
        `module ${publicPage.module} is not installed and enabled`,
      )

      const context = await browser.newContext({ javaScriptEnabled: false })
      const page = await context.newPage()

      try {
        const response = await page.goto(publicPage.path, {
          waitUntil: 'domcontentloaded',
        })
        expect(
          response?.status(),
          `${publicPage.path} must return HTTP 200`,
        ).toBe(200)

        const mainText = (await page.locator('main').first().innerText()).trim()
        expect(
          mainText,
          `${publicPage.path} must render its main content in the HTML, not behind JavaScript`,
        ).not.toBe('')
        expect(
          publicPage.content.some((marker) => mainText.includes(marker)),
          `${publicPage.path} must render one of its supported states: ${publicPage.content.join(
            ', ',
          )}`,
        ).toBe(true)
      } finally {
        await context.close()
      }
    })
  }
})

test.describe('links do not depend on JavaScript', () => {
  for (const publicPage of PUBLIC_PAGES) {
    test(`${publicPage.path} keeps its links in the HTML`, async ({ browser }) => {
      test.skip(
        publicPage.module !== undefined && moduleFlags[publicPage.module] !== true,
        `module ${publicPage.module} is not installed and enabled`,
      )

      const javascriptOn = await browser.newContext()
      const javascriptOff = await browser.newContext({ javaScriptEnabled: false })
      const onPage = await javascriptOn.newPage()
      const offPage = await javascriptOff.newPage()

      try {
        await onPage.goto(publicPage.path, { waitUntil: 'networkidle' })
        await offPage.goto(publicPage.path, { waitUntil: 'domcontentloaded' })

        const renderedLinks = await mainLinkHrefs(onPage)
        const serverLinks = await mainLinkHrefs(offPage)
        const missingLinks = renderedLinks.filter(
          (href) => !serverLinks.includes(href),
        )
        expect(
          missingLinks,
          `${publicPage.path} renders these links only after JavaScript runs`,
        ).toEqual([])
      } finally {
        await javascriptOn.close()
        await javascriptOff.close()
      }
    })
  }
})

test.describe('pages with JavaScript enabled', () => {
  for (const path of BROWSER_PATHS) {
    test(`${path} raises no page or console errors`, async ({ browser }) => {
      if (path !== '/' && !activeBrowserPaths().includes(path)) {
        test.skip(true, `${path} belongs to a module that is not enabled`)
      }

      const context = await browser.newContext()
      const page = await context.newPage()
      const errors: string[] = []
      page.on('pageerror', (error) => {
        errors.push(`uncaught exception: ${error.message}`)
      })
      page.on('console', (message) => {
        if (message.type() === 'error') {
          errors.push(`console error: ${message.text()}`)
        }
      })

      try {
        const response = await page.goto(path, { waitUntil: 'networkidle' })
        expect(response?.status(), `${path} must return HTTP 200`).toBe(200)
        expect(errors, `${path} raised JavaScript errors`).toEqual([])
      } finally {
        await context.close()
      }
    })

    test(`${path} loads every script and stylesheet`, async ({ browser }) => {
      if (path !== '/' && !activeBrowserPaths().includes(path)) {
        test.skip(true, `${path} belongs to a module that is not enabled`)
      }

      const context = await browser.newContext()
      const page = await context.newPage()

      try {
        const response = await page.goto(path, { waitUntil: 'domcontentloaded' })
        expect(response?.status(), `${path} must return HTTP 200`).toBe(200)

        const assetUrls = await page.evaluate(() => {
          const scripts = Array.from(
            document.querySelectorAll<HTMLScriptElement>('script[src]'),
          )
          const stylesheets = Array.from(
            document.querySelectorAll<HTMLLinkElement>('link[rel="stylesheet"][href]'),
          )
          return [
            ...scripts.map((script) => script.src),
            ...stylesheets.map((stylesheet) => stylesheet.href),
          ]
        })
        expect(
          assetUrls.length,
          `${path} must reference at least one script or stylesheet`,
        ).toBeGreaterThan(0)

        for (const url of new Set(assetUrls)) {
          const assetResponse = await page.request.get(url)
          expect(assetResponse.status(), `${url} must return HTTP 200`).toBe(200)
        }
      } finally {
        await context.close()
      }
    })

    test(`${path} marks the document ready`, async ({ browser }) => {
      if (path !== '/' && !activeBrowserPaths().includes(path)) {
        test.skip(true, `${path} belongs to a module that is not enabled`)
      }

      const context = await browser.newContext()
      const page = await context.newPage()

      try {
        const response = await page.goto(path, { waitUntil: 'domcontentloaded' })
        expect(response?.status(), `${path} must return HTTP 200`).toBe(200)
        await waitForReady(page, path)
      } finally {
        await context.close()
      }
    })

    test(`${path} raises no CSP violations`, async ({ browser }) => {
      if (path !== '/' && !activeBrowserPaths().includes(path)) {
        test.skip(true, `${path} belongs to a module that is not enabled`)
      }

      const context = await browser.newContext()
      const page = await context.newPage()
      await page.addInitScript(() => {
        const violations: CspViolation[] = []
        const target = window as unknown as {
          __qsCspViolations?: CspViolation[]
        }
        target.__qsCspViolations = violations
        document.addEventListener('securitypolicyviolation', (event) => {
          violations.push({
            blockedURI: event.blockedURI,
            effectiveDirective: event.effectiveDirective,
            violatedDirective: event.violatedDirective,
          })
        })
      })

      try {
        const response = await page.goto(path, { waitUntil: 'networkidle' })
        expect(response?.status(), `${path} must return HTTP 200`).toBe(200)
        const { reportOnly } = expectStrictPolicy(path, response?.headers() ?? {})

        // Let a violation raised during load reach the init-script listener.
        await page.waitForTimeout(250)
        const violations = await page.evaluate(() => {
          const target = window as unknown as {
            __qsCspViolations?: CspViolation[]
          }
          return target.__qsCspViolations ?? []
        })
        const unexpected = violations.filter(
          (violation) => !isDevelopmentAssetViolation(violation, reportOnly),
        )
        expect(
          unexpected,
          `${path} raised CSP violations outside the development asset server`,
        ).toEqual([])
      } finally {
        await context.close()
      }
    })
  }
})

test.describe('listings filters and gallery', () => {
  test('Back after a pushed listing filter returns the full page', async ({
    browser,
  }) => {
    test.skip(
      moduleFlags.listings !== true,
      'listings module is not installed and enabled',
    )

    const context = await browser.newContext()
    const page = await context.newPage()
    try {
      await page.goto('/listings/', { waitUntil: 'networkidle' })
      expect(
        await page.evaluate(
          () =>
            Boolean((window as unknown as { htmx?: unknown }).htmx),
        ),
        'the generated shell must load htmx on a public page',
      ).toBe(true)

      await page.locator('#listing-filter-location').fill('Back navigation')
      await page.evaluate(() => {
        ;(window as unknown as { __qsFilterPushSeen?: boolean })
          .__qsFilterPushSeen = true
      })
      const filterResponse = page.waitForResponse(
        (response) =>
          response.url().includes('location=Back') &&
          response.request().headers()['hx-request'] === 'true',
      )
      await page.getByRole('button', { name: 'Apply filters' }).click()
      await filterResponse
      await page.waitForURL(/[?&]location=Back/)
      expect(
        await page.evaluate(
          () =>
            (window as unknown as { __qsFilterPushSeen?: boolean })
              .__qsFilterPushSeen === true,
        ),
        'the filter must swap the results through htmx instead of reloading the page',
      ).toBe(true)

      // htmx sends this request when Back misses its history cache; the server
      // must answer with the full page, never the results fragment.
      const restore = await page.request.get(
        '/listings/?location=Back+navigation',
        {
          headers: {
            'HX-Request': 'true',
            'HX-History-Restore-Request': 'true',
          },
        },
      )
      expect(restore.status()).toBe(200)
      const restored = await restore.text()
      expect(restored.toLowerCase()).toContain('<!doctype html>')
      expect(restored).toContain('Filter listings')
      expect(restored).toContain('Back navigation')

      await page.goto('/')
      await page.goBack()
      await page.waitForURL(/[?&]location=Back/)
      const mainText = await page.locator('main').first().innerText()
      expect(mainText).toContain('Filter listings')
      await expect(page.locator('#listing-filter-location')).toHaveValue(
        'Back navigation',
      )
      await expect(page.locator('#listing-results')).toBeVisible()
    } finally {
      await context.close()
    }
  })

  test('filter, clear, back and forward keep robots and canonical like a direct load', async ({
    browser,
  }) => {
    test.skip(
      moduleFlags.listings !== true,
      'listings module is not installed and enabled',
    )

    const context = await browser.newContext()
    const page = await context.newPage()
    const direct = await context.newPage()
    try {
      await page.goto('/listings/', { waitUntil: 'networkidle' })
      const unfilteredHead = await readPageHead(page)
      expect(unfilteredHead.robots).toBeNull()
      expect(unfilteredHead.canonical).toContain('/listings/')

      await page.locator('#listing-filter-location').fill('Head navigation')
      await page.evaluate(() => {
        ;(window as unknown as { __qsHeadPushSeen?: boolean })
          .__qsHeadPushSeen = true
      })
      const filterResponse = page.waitForResponse(
        (response) =>
          response.url().includes('location=Head') &&
          response.request().headers()['hx-request'] === 'true',
      )
      await page.getByRole('button', { name: 'Apply filters' }).click()
      await filterResponse
      await page.waitForURL(/[?&]location=Head/)
      expect(
        await page.evaluate(
          () =>
            (window as unknown as { __qsHeadPushSeen?: boolean })
              .__qsHeadPushSeen === true,
        ),
        'the filter must swap the results through htmx instead of reloading the page',
      ).toBe(true)

      await direct.goto('/listings/?location=Head+navigation', {
        waitUntil: 'domcontentloaded',
      })
      const filteredDirectHead = await readPageHead(direct)
      expect(
        filteredDirectHead.robots,
        'a direct filtered load must be noindex',
      ).toBe('noindex')
      await expect
        .poll(
          () => readPageHead(page),
          'the enhanced filter response must carry the direct load\'s head',
        )
        .toEqual(filteredDirectHead)

      await page.getByRole('link', { name: 'Clear filters' }).first().click()
      await page.waitForURL(/\/listings\/$/)
      expect(
        await page.evaluate(
          () =>
            (window as unknown as { __qsHeadPushSeen?: boolean })
              .__qsHeadPushSeen === true,
        ),
        'clearing must swap the results in the same document, not reload',
      ).toBe(true)
      await expect(page.locator('#listing-filter-location')).toHaveValue('')
      await expect(page.locator('#listing-filter-status')).toHaveValue('')
      await expect
        .poll(() => readPageHead(page), 'clearing restores the unfiltered head')
        .toEqual(unfilteredHead)

      await page.goBack()
      await page.waitForURL(/[?&]location=Head/)
      expect(
        await page.evaluate(
          () =>
            (window as unknown as { __qsHeadPushSeen?: boolean })
              .__qsHeadPushSeen === true,
        ),
        'back must restore within the same document, not reload',
      ).toBe(true)
      await expect
        .poll(
          () => page.locator('#listing-filter-location').inputValue(),
          'back restores the filtered form values',
        )
        .toBe('Head navigation')
      await expect
        .poll(
          () => readPageHead(page),
          'back restores the filtered head without a reload',
        )
        .toEqual(filteredDirectHead)

      await page.goForward()
      await page.waitForURL(/\/listings\/$/)
      expect(
        await page.evaluate(
          () =>
            (window as unknown as { __qsHeadPushSeen?: boolean })
              .__qsHeadPushSeen === true,
        ),
        'forward must restore within the same document, not reload',
      ).toBe(true)
      await expect
        .poll(
          () => page.locator('#listing-filter-location').inputValue(),
          'forward restores the cleared form values',
        )
        .toBe('')
      await expect
        .poll(
          () => readPageHead(page),
          'forward restores the unfiltered head',
        )
        .toEqual(unfilteredHead)

      // A directly loaded filtered page clears the same way, through the
      // empty-results control, without replacing the document.
      await direct.goto('/listings/?location=NowhereHead', {
        waitUntil: 'networkidle',
      })
      await direct.evaluate(() => {
        ;(window as unknown as { __qsHeadDirectSeen?: boolean })
          .__qsHeadDirectSeen = true
      })
      await direct
        .locator('#listing-results a.qs-btn-primary')
        .first()
        .click()
      await direct.waitForURL(/\/listings\/$/)
      expect(
        await direct.evaluate(
          () =>
            (window as unknown as { __qsHeadDirectSeen?: boolean })
              .__qsHeadDirectSeen === true,
        ),
        'the empty-results clear must not replace the document',
      ).toBe(true)
      await expect(direct.locator('#listing-filter-location')).toHaveValue('')

      // Back to a legacy sold-status URL restores the direct-load default
      // selection (All) in the same document, with the empty result.
      await direct.goto('/listings/?status=sold', {
        waitUntil: 'networkidle',
      })
      await direct.evaluate(() => {
        ;(window as unknown as { __qsHeadDirectSeen?: boolean })
          .__qsHeadDirectSeen = true
      })
      await direct.getByRole('link', { name: 'Clear filters' }).first().click()
      await direct.waitForURL(/\/listings\/$/)
      await direct.goBack()
      await direct.waitForURL(/[?&]status=sold/)
      expect(
        await direct.evaluate(
          () =>
            (window as unknown as { __qsHeadDirectSeen?: boolean })
              .__qsHeadDirectSeen === true,
        ),
        'back to the legacy sold URL must not replace the document',
      ).toBe(true)
      await expect
        .poll(
          () =>
            direct.locator('#listing-filter-status').evaluate((element) => {
              const select = element as HTMLSelectElement
              return {
                value: select.value,
                selectedIndex: select.selectedIndex,
                text: select.options[select.selectedIndex]?.text ?? null,
              }
            }),
          'back to the legacy sold URL shows the All default selection',
        )
        .toEqual({ value: '', selectedIndex: 0, text: 'All' })

      // A failed Clear request leaves the URL and the form untouched; only a
      // successful swap realigns the controls with the bare URL.
      await direct.goto('/listings/?location=Boston', {
        waitUntil: 'networkidle',
      })
      await direct.route('**/listings/', async (route) => {
        await route.fulfill({ status: 503, body: 'unavailable' })
      })
      const failedClear = direct.waitForResponse(
        (response) =>
          response.url().endsWith('/listings/') && response.status() === 503,
      )
      await direct.getByRole('link', { name: 'Clear filters' }).first().click()
      await failedClear
      await expect(direct).toHaveURL(/[?&]location=Boston/)
      await expect(direct.locator('#listing-filter-location')).toHaveValue(
        'Boston',
      )
      await direct.unroute('**/listings/')

      // A denied Clear shows the permission message out of band but pushes
      // no history and leaves the results, head and unsent edit untouched.
      await direct.evaluate(() => {
        ;(window as unknown as { __qsHeadDirectSeen?: boolean })
          .__qsHeadDirectSeen = true
      })
      const deniedResultsBefore = await direct
        .locator('#listing-results')
        .innerText()
      const deniedHeadBefore = await readPageHead(direct)
      await direct.locator('#listing-filter-location').fill('Unsent edit')
      await direct.route('**/listings/', async (route) => {
        await route.fulfill({
          status: 403,
          contentType: 'text/html',
          headers: { 'HX-Reswap': 'none', 'HX-Push-Url': 'false' },
          body: '<!doctype html><html><head><title>403 Forbidden</title></head><body><div id="qs-messages" hx-swap-oob="innerHTML">permission denied</div></body></html>',
        })
      })
      const deniedClear = direct.waitForResponse(
        (response) =>
          response.url().endsWith('/listings/') && response.status() === 403,
      )
      await direct.getByRole('link', { name: 'Clear filters' }).first().click()
      await deniedClear
      await expect
        .poll(
          () => direct.locator('#qs-messages').innerText(),
          'the permission message is announced out of band',
        )
        .toContain('permission denied')
      expect(
        await direct.evaluate(
          () =>
            (window as unknown as { __qsHeadDirectSeen?: boolean })
              .__qsHeadDirectSeen === true,
        ),
        'a denied Clear must not replace the document',
      ).toBe(true)
      await expect
        .poll(
          () => direct.locator('#listing-results').innerText(),
          'a denied Clear leaves the results untouched',
        )
        .toBe(deniedResultsBefore)
      await expect
        .poll(
          () => readPageHead(direct),
          'a denied Clear leaves the filtered head untouched, title included',
        )
        .toEqual(deniedHeadBefore)
      await expect(direct).toHaveURL(/[?&]location=Boston/)
      await expect(direct.locator('#listing-filter-location')).toHaveValue(
        'Unsent edit',
      )
      await expect(direct.locator('#listing-filter-status')).toHaveValue('')
      await direct.unroute('**/listings/')

      // The empty-results Clear control is denied the same way: no push, no
      // form or document change, permission announced out of band.
      await direct.goto('/listings/?location=NowhereHead', {
        waitUntil: 'networkidle',
      })
      await direct.evaluate(() => {
        ;(window as unknown as { __qsHeadDirectSeen?: boolean })
          .__qsHeadDirectSeen = true
      })
      const deniedEmptyHeadBefore = await readPageHead(direct)
      await direct.route('**/listings/**', async (route) => {
        await route.fulfill({
          status: 403,
          contentType: 'text/html',
          headers: { 'HX-Reswap': 'none', 'HX-Push-Url': 'false' },
          body: '<!doctype html><html><head><title>403 Forbidden</title></head><body><div id="qs-messages" hx-swap-oob="innerHTML">permission denied</div></body></html>',
        })
      })
      const deniedEmptyClear = direct.waitForResponse(
        (response) =>
          response.url().endsWith('/listings/') && response.status() === 403,
      )
      await direct
        .locator('#listing-results a.qs-btn-primary')
        .first()
        .click()
      await deniedEmptyClear
      await expect
        .poll(() => direct.locator('#qs-messages').innerText())
        .toContain('permission denied')
      await expect
        .poll(
          () => readPageHead(direct),
          'a denied empty-results Clear leaves the head untouched, title included',
        )
        .toEqual(deniedEmptyHeadBefore)
      await expect(direct).toHaveURL(/[?&]location=NowhereHead/)
      await expect(direct.locator('#listing-filter-location')).toHaveValue(
        'NowhereHead',
      )
      await direct.unroute('**/listings/**')

      // An HTML 503 for a fragment request reports the failure in place
      // instead of replacing the listings document.
      await direct.goto('/listings/?location=Boston', {
        waitUntil: 'networkidle',
      })
      const beforeHtml503 = await direct.locator('#listing-results').innerText()
      await direct.locator('#listing-filter-location').fill('Unsent edit')
      await direct.route('**/listings/', async (route) => {
        await route.fulfill({
          status: 503,
          contentType: 'text/html',
          body: '<!doctype html><html><head><title>Maintenance</title></head><body><main>Service unavailable</main></body></html>',
        })
      })
      const html503Clear = direct.waitForResponse(
        (response) =>
          response.url().endsWith('/listings/') && response.status() === 503,
      )
      await direct.getByRole('link', { name: 'Clear filters' }).first().click()
      await html503Clear
      await direct.waitForTimeout(250)
      await expect(direct).toHaveURL(/[?&]location=Boston/)
      await expect(direct.locator('#listing-filter-location')).toHaveValue(
        'Unsent edit',
      )
      await expect
        .poll(() => direct.locator('#listing-results').innerText())
        .toBe(beforeHtml503)
      await expect(direct.locator('#qs-failure')).toBeVisible()
      await direct.unroute('**/listings/')

      // An overlapping Apply completes on its own response while a Clear is
      // still in flight; each response updates only its own URL and state.
      await direct.goto('/listings/?location=Boston', {
        waitUntil: 'networkidle',
      })
      let releaseClear: (() => void) | null = null
      await direct.route('**/listings/**', async (route) => {
        if (route.request().url().includes('location=Chicago')) {
          await route.continue()
          return
        }
        await new Promise<void>((resolve) => {
          releaseClear = resolve
        })
        const response = await route.fetch()
        await route.fulfill({ response })
      })
      await direct.getByRole('link', { name: 'Clear filters' }).first().click()
      await direct.locator('#listing-filter-location').fill('Chicago')
      await direct.getByRole('button', { name: 'Apply filters' }).click()
      await direct.waitForURL(/[?&]location=Chicago/)
      await expect(direct.locator('#listing-filter-location')).toHaveValue(
        'Chicago',
      )
      expect((await readPageHead(direct)).robots).toBe('noindex')
      releaseClear?.()
      await direct.waitForURL(/\/listings\/$/)
      await expect
        .poll(() => direct.locator('#listing-filter-location').inputValue())
        .toBe('')
      await direct.unroute('**/listings/**')

      // An HTML 503 for the empty-results Clear is still announced when an
      // overlapping Apply completes first and detaches that Clear link
      // before the failure arrives: the failure reports in place without
      // changing Apply's results, URL, form or head.
      await direct.goto('/listings/?location=NowhereOverlap', {
        waitUntil: 'networkidle',
      })
      let releaseFailedClear: (() => void) | null = null
      await direct.route('**/listings/**', async (route) => {
        if (route.request().url().includes('location=Chicago')) {
          await route.continue()
          return
        }
        await new Promise<void>((resolve) => {
          releaseFailedClear = resolve
        })
        await route.fulfill({
          status: 503,
          contentType: 'text/html',
          body: '<!doctype html><html><head><title>Maintenance</title></head><body><main>Service unavailable</main></body></html>',
        })
      })
      await direct
        .locator('#listing-results a.qs-btn-primary')
        .first()
        .click()
      await direct.locator('#listing-filter-location').fill('Chicago')
      await direct.getByRole('button', { name: 'Apply filters' }).click()
      await direct.waitForURL(/[?&]location=Chicago/)
      await expect(direct.locator('#listing-filter-location')).toHaveValue(
        'Chicago',
      )
      const overlapResultsBefore = await direct
        .locator('#listing-results')
        .innerText()
      const overlapHeadBefore = await readPageHead(direct)
      const reportEndpoint = await direct.evaluate(
        () =>
          document.documentElement?.getAttribute('data-qs-report-url') ??
          '/csp-report/',
      )
      const failureReports: string[] = []
      direct.on('request', (request) => {
        if (
          request.method() !== 'POST' ||
          !request.url().includes(reportEndpoint)
        ) {
          return
        }
        try {
          const payload = request.postDataJSON() as {
            kind?: string
            status?: number
            target?: string
          }
          if (
            payload.kind === 'htmx-error' &&
            payload.status === 503 &&
            payload.target === '#listing-results'
          ) {
            failureReports.push(request.url())
          }
        } catch {
          // Not a JSON failure report for this endpoint.
        }
      })
      releaseFailedClear?.()
      await expect(
        direct.locator('#qs-failure'),
        'the detached Clear failure must still be announced',
      ).toBeVisible()
      await expect
        .poll(
          () => failureReports.length,
          'the detached Clear failure must still be reported',
        )
        .toBeGreaterThan(0)
      await expect(direct).toHaveURL(/[?&]location=Chicago/)
      await expect(direct.locator('#listing-filter-location')).toHaveValue(
        'Chicago',
      )
      await expect
        .poll(
          () => direct.locator('#listing-results').innerText(),
          'the failed detached Clear leaves Apply results intact',
        )
        .toBe(overlapResultsBefore)
      await expect
        .poll(
          () => readPageHead(direct),
          'the failed detached Clear leaves the full head intact',
        )
        .toEqual(overlapHeadBefore)
      await direct.unroute('**/listings/**')
    } finally {
      await context.close()
    }
  })

  test('the listing gallery passes axe and keyboard', async ({ browser }) => {
    test.skip(
      moduleFlags.listings !== true,
      'listings module is not installed and enabled',
    )

    const context = await browser.newContext()
    const page = await context.newPage()
    try {
      await page.goto('/listings/', { waitUntil: 'networkidle' })
      const detailHref = await page.locator('main a[href]').evaluateAll(
        (anchors) =>
          anchors
            .map((anchor) => anchor.getAttribute('href') ?? '')
            .find((href) => /^\/listings\/[^/]+\/$/.test(href)),
      )
      if (detailHref === undefined) {
        test.skip(true, 'no published listing has a detail page')
        return
      }
      await page.goto(detailHref, { waitUntil: 'networkidle' })

      const featuredImage = page.locator('main img').first()
      if ((await featuredImage.count()) === 0) {
        test.skip(true, 'the listing has no featured image')
        return
      }

      // A featured image must open through the kit dialog from its real
      // trigger: the shell loads Alpine and registers the kit components, so a
      // keyboard user activating the trigger must see the gallery.
      const trigger = page.locator('button.qs-dialog-trigger').first()
      expect(
        await trigger.count(),
        'a listing featured image must render through the kit dialog trigger',
      ).toBe(1)
      await expect(trigger).toHaveAttribute('aria-haspopup', 'dialog')

      const dialog = page.locator('dialog.qs-dialog').first()
      await trigger.focus()
      await page.keyboard.press('Enter')
      await expect(dialog).toBeVisible()
      await expect(page.locator('dialog .qs-dialog-title')).not.toHaveText('')

      const accessibility = await new AxeBuilder({ page })
        .withTags(AXE_TAGS)
        .analyze()
      expect(
        accessibility.violations,
        JSON.stringify(accessibility.violations, null, 2),
      ).toEqual([])

      await page.keyboard.press('Tab')
      // The native modal keeps focus in the dialog or at its cyclic body stop,
      // the same rule the kit's dialog keyboard test applies.
      expect(
        await page.evaluate(() => {
          const element = document.querySelector('dialog.qs-dialog')
          const active = document.activeElement
          return (
            element !== null &&
            (element.contains(active) || active === document.body)
          )
        }),
        'keyboard focus must stay inside the open gallery dialog',
      ).toBe(true)
      await expect(dialog).toBeVisible()

      await page.keyboard.press('Escape')
      await expect(dialog).toBeHidden()
      expect(
        await trigger.evaluate((element) => element === document.activeElement),
        'Escape must return focus to the gallery trigger',
      ).toBe(true)
    } finally {
      await context.close()
    }
  })
})

const THEME_STORAGE_KEY = 'qs-theme'

/** The one inline executable script the generated document serves. */
async function inlineScripts(page: Page): Promise<string[]> {
  return page.evaluate(() =>
    Array.from(document.querySelectorAll('script:not([src])'))
      .filter((script) => !script.getAttribute('type'))
      .map((script) => script.textContent ?? ''),
  )
}

test.describe('dark mode', () => {
  test('applies the stored preference before paint', async ({ browser }) => {
    const context = await browser.newContext({ colorScheme: 'light' })
    const page = await context.newPage()
    try {
      await page.addInitScript((key) => {
        window.localStorage.setItem(key, 'dark')
      }, THEME_STORAGE_KEY)
      await page.goto('/', { waitUntil: 'domcontentloaded' })

      expect(
        await page.evaluate(() => ({
          dark: document.documentElement.classList.contains('dark'),
          colorScheme: document.documentElement.style.colorScheme,
        })),
        'the synchronous head bootstrap must apply the stored mode before the body renders',
      ).toEqual({ dark: true, colorScheme: 'dark' })
      await expect(page.locator('[data-qs-theme-toggle]')).toHaveAttribute(
        'aria-pressed',
        'true',
      )
    } finally {
      await context.close()
    }
  })

  test('follows the OS preference when no preference is stored', async ({
    browser,
  }) => {
    const context = await browser.newContext({ colorScheme: 'dark' })
    const page = await context.newPage()
    try {
      await page.addInitScript((key) => {
        window.localStorage.removeItem(key)
      }, THEME_STORAGE_KEY)
      await page.goto('/', { waitUntil: 'domcontentloaded' })

      expect(
        await page.evaluate(() =>
          document.documentElement.classList.contains('dark'),
        ),
        'an absent preference must follow prefers-color-scheme',
      ).toBe(true)
    } finally {
      await context.close()
    }
  })

  test('the header toggle persists the chosen mode', async ({ browser }) => {
    const context = await browser.newContext({ colorScheme: 'light' })
    const page = await context.newPage()
    try {
      await page.goto('/', { waitUntil: 'networkidle' })
      const toggle = page.locator('[data-qs-theme-toggle]')
      await expect(toggle).toHaveAttribute('aria-pressed', 'false')

      await toggle.click()
      await expect(toggle).toHaveAttribute('aria-pressed', 'true')
      expect(
        await page.evaluate(
          (key) => window.localStorage.getItem(key),
          THEME_STORAGE_KEY,
        ),
        'the toggle must write the explicit mode under the kit key',
      ).toBe('dark')
      expect(
        await page.evaluate(() =>
          document.documentElement.classList.contains('dark'),
        ),
      ).toBe(true)

      await page.reload({ waitUntil: 'domcontentloaded' })
      expect(
        await page.evaluate(() =>
          document.documentElement.classList.contains('dark'),
        ),
        'the next page load must restore the stored mode',
      ).toBe(true)
      await expect(page.locator('[data-qs-theme-toggle]')).toHaveAttribute(
        'aria-pressed',
        'true',
      )
    } finally {
      await context.close()
    }
  })

  test('serves one inline bootstrap hash', async ({ browser }) => {
    const context = await browser.newContext()
    const page = await context.newPage()
    try {
      const response = await page.goto('/', { waitUntil: 'domcontentloaded' })
      expect(response?.status()).toBe(200)
      const headers = response?.headers() ?? {}
      const policy =
        headers['content-security-policy']
        ?? headers['content-security-policy-report-only']
        ?? ''
      const scriptSrc = policy
        .split(';')
        .map((directive) => directive.trim())
        .find((directive) => directive.startsWith('script-src '))
      expect(scriptSrc, 'the page must declare script-src').toBeTruthy()
      const hashes = scriptSrc?.match(/'sha256-[^']+'/g) ?? []
      const scripts = await inlineScripts(page)

      expect(scripts, 'the shell serves exactly one inline script').toHaveLength(
        1,
      )
      const digest = createHash('sha256')
        .update(scripts[0])
        .digest('base64')
      expect(
        hashes,
        'script-src must allow only the kit bootstrap hash',
      ).toEqual([`'sha256-${digest}'`])
      expect(scriptSrc).not.toContain("'unsafe-inline'")
      expect(scriptSrc).not.toContain("'unsafe-eval'")
      expect(
        await page.evaluate(() =>
          Boolean(document.querySelector('head script:not([src])')),
        ),
        'the bootstrap must run from the document head',
      ).toBe(true)
    } finally {
      await context.close()
    }
  })
})
