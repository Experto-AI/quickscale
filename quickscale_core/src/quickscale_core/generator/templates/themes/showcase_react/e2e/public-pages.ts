import type { Page } from '@playwright/test'

/**
 * Public pages that must carry their content in the first HTML response.
 *
 * Crawlers and link previews read only HTML, so the JS-off test in
 * `public-pages.spec.ts` fails when a page renders its content or links only
 * after JavaScript runs. A page is listed here once its templates render on
 * the server; the Django shell publishes the installed-and-enabled module
 * names in its `qs-modules` meta tag, and the suite uses that list to decide
 * whether a module exposes its page.
 *
 * `content` names the text a supported state renders in the page's main
 * region. Keep every state the page can reach (for example, a published list,
 * its empty state, and its inactive fallback) so a data-free database still
 * exercises the check.
 */
export type PublicPage = {
  path: string
  /** Module that must be installed and enabled for this page to exist. */
  module?: string
  content: readonly string[]
}

export const PUBLIC_PAGES: readonly PublicPage[] = [
  {
    // The scaffolded social pages exist with or without the social module
    // installed: an enabled module renders its curated payload, and the theme
    // keeps its inactive fallback otherwise.
    path: '/social/',
    content: [
      'Social module not active',
      'Link tree paused',
      'Ready for the first link',
      'Curated destinations',
    ],
  },
  {
    path: '/social/embeds/',
    content: [
      'Social module not active',
      'Embed gallery paused',
      'Ready for the first embed',
      'Curated media gallery',
    ],
  },
  {
    // Each module slice that moves a public surface onto server-rendered
    // templates appends the page here.
    path: '/billing/pricing/',
    module: 'billing',
    content: ['Choose a billing plan'],
  },
  {
    // The blog index is the blog's only public page a data-free database
    // serves; post, category and tag pages need published content and are
    // proven server-side by the blog module's own JS-off suite.
    path: '/blog/',
    module: 'blog',
    content: ['Blog posts', 'No blog posts available.'],
  },
  {
    path: '/listings/',
    module: 'listings',
    content: ['Listings', 'No listings available.'],
  },
  {
    // A filtered listing URL is public state: the index form stays a plain GET
    // form, so a reader without JavaScript reaches the same filtered page an
    // htmx swap shows. The empty state covers a data-free database.
    path: '/listings/?status=published',
    module: 'listings',
    content: ['Listings', 'No listings available.'],
  },
  {
    path: '/accounts/login/',
    module: 'auth',
    content: ['Welcome back'],
  },
]

/**
 * Pages exercised with JavaScript enabled. The home page is the Django
 * dashboard; every public page carries its own content.
 */
export const BROWSER_PATHS = ['/', ...PUBLIC_PAGES.map((page) => page.path)]

export type ModuleFlags = Record<string, boolean>

/** Read the shell's enabled module list into a flag map. */
export function parseModuleFlags(content: string | null): ModuleFlags {
  if (content === null) {
    throw new Error('The shell document is missing the qs-modules meta tag')
  }
  const flags: ModuleFlags = {}
  for (const publicPage of PUBLIC_PAGES) {
    if (publicPage.module !== undefined) {
      flags[publicPage.module] = false
    }
  }
  for (const name of content.split(',')) {
    const trimmed = name.trim()
    if (trimmed) {
      flags[trimmed] = true
    }
  }
  for (const publicPage of PUBLIC_PAGES) {
    if (
      publicPage.module !== undefined &&
      typeof flags[publicPage.module] !== 'boolean'
    ) {
      throw new Error(
        `The shell document is missing the ${publicPage.module} module flag`,
      )
    }
  }
  return flags
}

/**
 * Read the enabled module list from the Django-rendered shell document.
 *
 * The shell renders the list on every page, so a project without a module
 * never requests that module's page.
 */
export async function readModuleFlags(page: Page): Promise<ModuleFlags> {
  await page.goto('/', { waitUntil: 'domcontentloaded' })
  const content = await page
    .locator("meta[name='qs-modules']")
    .getAttribute('content')
  return parseModuleFlags(content)
}

/**
 * Resolve the browser-visible development asset origin from the project's
 * supported configuration: an explicit `QS_FRONTEND_ORIGIN`, else the
 * localhost origin derived from `QS_FRONTEND_HOST_PORT` (default 5173), the
 * same rule Django's local settings and Vite use. Returns null for a malformed
 * value so the CSP check exempts nothing.
 */
export function developmentAssetOrigin(
  environment: Record<string, string | undefined> = process.env,
): string | null {
  const configured = (environment.QS_FRONTEND_ORIGIN ?? '').trim()
  const port = (environment.QS_FRONTEND_HOST_PORT ?? '5173').trim()
  const candidate = configured || `http://localhost:${port}`
  try {
    return new URL(candidate).origin
  } catch {
    return null
  }
}

/**
 * Apply the root `.env` fallbacks to the process environment without inventing
 * values. Assigning an absent key to `process.env` would store the literal
 * string `"undefined"`, which would defeat the resolver's defaults; exported
 * values keep precedence.
 */
export function applyRootEnvironment(
  environment: Record<string, string | undefined>,
  target: Record<string, string | undefined> = process.env,
): void {
  if (
    environment.QS_FRONTEND_ORIGIN !== undefined &&
    target.QS_FRONTEND_ORIGIN === undefined
  ) {
    target.QS_FRONTEND_ORIGIN = environment.QS_FRONTEND_ORIGIN
  }
  if (
    environment.QS_FRONTEND_HOST_PORT !== undefined &&
    target.QS_FRONTEND_HOST_PORT === undefined
  ) {
    target.QS_FRONTEND_HOST_PORT = environment.QS_FRONTEND_HOST_PORT
  }
}
