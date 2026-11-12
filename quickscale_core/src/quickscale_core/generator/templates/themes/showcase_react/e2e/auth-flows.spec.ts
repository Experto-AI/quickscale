import { test, expect } from '@playwright/test'
import type { Browser, Page } from '@playwright/test'

/**
 * The account pages allauth ships, driven the way a browser without
 * JavaScript does: a GET renders the kit form and a plain form POST follows
 * its redirect. The suite runs once with JavaScript disabled and once with it
 * enabled, so a change that hides a field, needs a script, or breaks a
 * redirect fails in both modes.
 *
 * The suite skips as a whole unless the runtime seam reports the auth module
 * installed and enabled, so a project without auth never requests the
 * unmounted account URLs.
 *
 * Password reset and email confirmation consume a signed token that only
 * Django can mint. The generated-project CI leaves their paths unset and the
 * suite proves the invalid-token states instead; a harness that minted a reset
 * and a confirmation link sets `QS_E2E_AUTH_RESET_PATH` and
 * `QS_E2E_AUTH_CONFIRM_PATH` (plus the `_JS_ON` names for the enabled mode) to
 * complete those links in the browser too. Each link is single-use, so the
 * enabled mode reads its own pair and only Chromium consumes a pair.
 */

type ModuleFlags = Record<string, boolean>

let moduleFlags: ModuleFlags = {}

/**
 * Read the runtime seam flags from the shell document.
 *
 * The flags are true only while a module is installed and its manifest-declared
 * enabled setting is on, so the suite never requests an account URL a project
 * does not mount.
 */
async function readModuleFlags(browser: Browser): Promise<ModuleFlags> {
  // Read the flags with JavaScript on even from the JavaScript-disabled
  // describe: the shell injects them from an inline script.
  const context = await browser.newContext({ javaScriptEnabled: true })
  const page = await context.newPage()
  try {
    await page.goto('/', { waitUntil: 'domcontentloaded' })
    return await page.evaluate(() => {
      const config = (
        window as unknown as {
          __QUICKSCALE__?: { modules?: ModuleFlags }
        }
      ).__QUICKSCALE__
      return config?.modules ?? {}
    })
  } finally {
    await context.close()
  }
}

test.beforeAll(async ({ browser }) => {
  moduleFlags = await readModuleFlags(browser)
})

function skipWithoutAuth(): void {
  test.skip(
    moduleFlags.auth !== true,
    'the auth module is not installed and enabled',
  )
}

const PASSWORD = 'FlowPassword123!'
const RESET_PASSWORD = 'ResetPassword123!'

type FlowMode = {
  label: string
  javaScriptEnabled: boolean
  /** Environment suffix for this mode's single-use links. */
  envSuffix: string
}

const MODES: readonly FlowMode[] = [
  {
    label: 'without JavaScript',
    javaScriptEnabled: false,
    envSuffix: '',
  },
  {
    label: 'with JavaScript',
    javaScriptEnabled: true,
    envSuffix: '_JS_ON',
  },
]

function uniqueEmail(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2)}@example.com`
}

/** Collect uncaught exceptions and console errors for the whole test. */
function trackClientErrors(page: Page): string[] {
  const errors: string[] = []
  page.on('pageerror', (error) => {
    errors.push(`uncaught exception: ${error.message}`)
  })
  page.on('console', (message) => {
    if (message.type() === 'error') {
      errors.push(`console error: ${message.text()}`)
    }
  })
  return errors
}

/** Sign up with the kit form and return the address that was created. */
async function signUp(page: Page, email: string): Promise<void> {
  await page.goto('/accounts/signup/')
  await expect(
    page.getByRole('heading', { name: 'Create Account' }),
  ).toBeVisible()
  await page.getByLabel('Email', { exact: true }).fill(email)
  await page.getByLabel('Password', { exact: true }).fill(PASSWORD)
  await page.getByLabel('Password (again)', { exact: true }).fill(PASSWORD)
  await page.getByRole('button', { name: 'Create Account' }).click()
  await page.waitForURL((url) => url.pathname !== '/accounts/signup/')
}

/** Sign the current account out through the kit confirmation form. */
async function signOut(page: Page): Promise<void> {
  await page.goto('/accounts/logout/')
  await expect(page.getByRole('heading', { name: 'Sign Out' })).toBeVisible()
  await page.getByRole('button', { name: 'Sign Out' }).click()
  await page.waitForURL((url) => url.pathname === '/')
}

/** Prove the browsing context is authenticated as *email* on the kit profile. */
async function expectSignedIn(page: Page, email: string): Promise<void> {
  await page.goto('/accounts/profile/')
  await expect(page.getByText(email, { exact: true })).toBeVisible()
}

for (const mode of MODES) {
  test.describe(`account pages ${mode.label}`, () => {
    test.use({ javaScriptEnabled: mode.javaScriptEnabled })

    test('signup completes and signs the user in', async ({ page }) => {
      skipWithoutAuth()
      const errors = trackClientErrors(page)
      const email = uniqueEmail('signup')

      await signUp(page, email)
      await expectSignedIn(page, email)

      expect(errors, 'the signup flow raised JavaScript errors').toEqual([])
    })

    test('logging in lands on the profile page', async ({ page }) => {
      skipWithoutAuth()
      const errors = trackClientErrors(page)
      const email = uniqueEmail('login')

      await signUp(page, email)
      await signOut(page)

      await page.goto('/accounts/login/')
      await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
      await page.getByLabel('Email', { exact: true }).fill(email)
      await page.getByLabel('Password', { exact: true }).fill(PASSWORD)
      await page.getByRole('button', { name: 'Sign In' }).click()
      await page.waitForURL((url) => url.pathname !== '/accounts/login/')

      await expectSignedIn(page, email)
      expect(errors, 'the login flow raised JavaScript errors').toEqual([])
    })

    test('a wrong password shows the kit error and stays signed out', async ({
      page,
    }) => {
      skipWithoutAuth()
      const errors = trackClientErrors(page)
      const email = uniqueEmail('wrong-password')

      await signUp(page, email)
      await signOut(page)

      await page.goto('/accounts/login/')
      await page.getByLabel('Email', { exact: true }).fill(email)
      await page.getByLabel('Password', { exact: true }).fill('not-the-password')
      await page.getByRole('button', { name: 'Sign In' }).click()

      await expect(page.locator('.qs-alert-error')).toBeVisible()
      expect(new URL(page.url()).pathname).toBe('/accounts/login/')
      expect(errors, 'the rejected login raised JavaScript errors').toEqual([])
    })

    test('a password reset request reaches the sent page', async ({ page }) => {
      skipWithoutAuth()
      const errors = trackClientErrors(page)

      await page.goto('/accounts/password/reset/')
      await expect(
        page.getByRole('heading', { name: 'Forgot Your Password?' }),
      ).toBeVisible()
      await page.getByLabel('Email', { exact: true }).fill(uniqueEmail('reset'))
      await page.getByRole('button', { name: 'Send Reset Link' }).click()

      await expect(page).toHaveURL('/accounts/password/reset/done/')
      await expect(
        page.getByRole('heading', { name: 'Check Your Email' }),
      ).toBeVisible()
      expect(errors, 'the reset request raised JavaScript errors').toEqual([])
    })

    test('a minted reset link sets a new password', async ({ page }) => {
      skipWithoutAuth()
      test.skip(
        test.info().project.name !== 'chromium',
        'a single-use reset link is consumed by the Chromium run',
      )
      const resetPath = process.env[`QS_E2E_AUTH_RESET_PATH${mode.envSuffix}`]
      test.skip(
        resetPath === undefined,
        'no seeded password-reset link was provided for this run',
      )

      const errors = trackClientErrors(page)
      await page.goto(resetPath!)
      await expect(
        page.getByRole('heading', { name: 'Set New Password' }),
      ).toBeVisible()
      await page
        .getByLabel('New Password', { exact: true })
        .fill(RESET_PASSWORD)
      await page
        .getByLabel('New Password (again)', { exact: true })
        .fill(RESET_PASSWORD)
      await page.getByRole('button', { name: 'Set New Password' }).click()

      await expect(page).toHaveURL('/accounts/password/reset/key/done/')
      await expect(
        page.getByRole('heading', { name: 'Password Changed Successfully' }),
      ).toBeVisible()
      expect(errors, 'the password reset raised JavaScript errors').toEqual([])
    })

    test('an invalid reset link renders the kit warning, not a form', async ({
      page,
    }) => {
      skipWithoutAuth()
      const errors = trackClientErrors(page)

      await page.goto('/accounts/password/reset/key/zzzzzz-invalid-token/')
      await expect(page.locator('.qs-alert-warning')).toBeVisible()
      await expect(page.locator('input[name="password1"]')).toHaveCount(0)
      expect(errors, 'the invalid reset link raised JavaScript errors').toEqual(
        [],
      )
    })

    test('a minted confirmation link verifies the address', async ({ page }) => {
      skipWithoutAuth()
      test.skip(
        test.info().project.name !== 'chromium',
        'a single-use confirmation link is consumed by the Chromium run',
      )
      const confirmPath =
        process.env[`QS_E2E_AUTH_CONFIRM_PATH${mode.envSuffix}`]
      test.skip(
        confirmPath === undefined,
        'no seeded email-confirmation link was provided for this run',
      )

      const errors = trackClientErrors(page)
      await page.goto(confirmPath!)
      await expect(
        page.getByRole('heading', { name: 'Confirm Email Address' }),
      ).toBeVisible()
      await page.getByRole('button', { name: 'Confirm' }).click()

      await expect(page).toHaveURL('/accounts/login/')
      expect(errors, 'the email confirmation raised JavaScript errors').toEqual(
        [],
      )
    })

    test('an invalid confirmation link renders the invalid state', async ({
      page,
    }) => {
      skipWithoutAuth()
      const errors = trackClientErrors(page)

      await page.goto('/accounts/confirm-email/invalid-token/')
      await expect(
        page.getByText('This email confirmation link expired or is invalid.'),
      ).toBeVisible()
      await expect(page.getByRole('button', { name: 'Confirm' })).toHaveCount(0)
      expect(errors, 'the invalid confirmation link raised JavaScript errors').toEqual(
        [],
      )
    })
  })
}
