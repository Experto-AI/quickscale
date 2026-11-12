import { test, expect } from '@playwright/test'
import type { Browser, Page } from '@playwright/test'

import { BROWSER_PATHS, PUBLIC_PAGES } from './public-pages'
import type { PublicPage } from './public-pages'

type ModuleFlags = Record<string, boolean>

let moduleFlags: ModuleFlags = {}

/**
 * Read the runtime seam flags from the shell document.
 *
 * The flags are true only while a module is installed and its manifest-declared
 * enabled setting is on, so the suite never tests a page an installed-but-off
 * module does not mount.
 */
async function readModuleFlags(browser: Browser): Promise<ModuleFlags> {
  const context = await browser.newContext()
  const page = await context.newPage()
  try {
    await page.goto('/', { waitUntil: 'domcontentloaded' })
    const flags = await page.evaluate(() => {
      const config = (
        window as unknown as {
          __QUICKSCALE__?: { modules?: ModuleFlags }
        }
      ).__QUICKSCALE__
      return config?.modules ?? {}
    })
    for (const publicPage of PUBLIC_PAGES) {
      if (
        publicPage.module !== undefined &&
        typeof flags[publicPage.module] !== 'boolean'
      ) {
        throw new Error(
          `The shell document is missing the ${publicPage.module} seam flag`,
        )
      }
    }
    return flags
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

/** Absolute hrefs of the page's main-region links. */
async function mainLinkHrefs(page: Page): Promise<string[]> {
  return page.locator('main a[href]').evaluateAll((anchors) =>
    anchors.map((anchor) => anchor.href),
  )
}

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
  }
})
