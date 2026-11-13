import { test, expect } from '@playwright/test'

/**
 * The blog post page ships the documented island example. It is the one
 * generated page that loads a module entry from outside the frontend root
 * through the Vite development server, so this browser check proves the
 * dependency resolver serves the entry and React as executable ESM and that
 * the custom element mounts with rendered content.
 *
 * A project without a seeded `island-check` post skips the check: the post
 * URL answers 404, and the page's own JavaScript-off suite owns the empty
 * blog index. The generated-project E2E harness seeds the post and treats a
 * skip as a failure.
 */
const POST_PATH = '/blog/post/island-check/'

test('the blog reading-progress island mounts through the dev server', async ({
  page,
}) => {
  const pageErrors: string[] = []
  page.on('pageerror', (error) => pageErrors.push(error.message))

  const response = await page.goto(POST_PATH, { waitUntil: 'domcontentloaded' })
  test.skip(
    response === null || response.status() === 404,
    'the project has no seeded island-check blog post',
  )
  expect(response.status(), `${POST_PATH} must return HTTP 200`).toBe(200)

  const island = page.locator('qs-blog-reading-progress')
  await expect(island).toContainText('% read', { timeout: 15_000 })
  await expect(
    island.getByRole('button', { name: 'Back to top' }),
  ).toBeVisible()

  expect(
    pageErrors,
    `the post page raised errors before the island mounted: ${pageErrors.join('; ')}`,
  ).toEqual([])
})
