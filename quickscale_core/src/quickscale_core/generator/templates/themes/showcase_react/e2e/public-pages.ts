/**
 * Public pages that must carry their content in the first HTML response.
 *
 * Crawlers and link previews read only HTML, so the JS-off test in
 * `public-pages.spec.ts` fails when a page renders its content or links only
 * after JavaScript runs. A page is listed here once its templates render on
 * the server; the generated project's runtime seam flags decide at test time
 * whether an installed-and-enabled module exposes its page.
 *
 * `content` names the text a supported state renders in the page's main
 * region. Keep every state the page can reach (for example, a published list,
 * its empty state, and its inactive fallback) so a data-free database still
 * exercises the check.
 */
export type PublicPage = {
  path: string
  /** Seam module flag that must be true for this page to exist. */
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
    content: ['Listings'],
  },
  {
    path: '/accounts/login/',
    module: 'auth',
    content: ['Welcome back'],
  },
]

/**
 * Pages exercised with JavaScript enabled. The shell document is included
 * because it mounts the React app; the public pages carry their own content.
 */
export const BROWSER_PATHS = ['/', ...PUBLIC_PAGES.map((page) => page.path)]
