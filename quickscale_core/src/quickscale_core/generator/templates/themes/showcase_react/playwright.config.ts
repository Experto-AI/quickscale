import path from 'node:path';
import { defineConfig, devices } from '@playwright/test';
import { loadEnv } from 'vite';

import { applyRootEnvironment } from './e2e/public-pages';

/**
 * Read the project's root `.env` so the emitted browser checks resolve the
 * same `QS_FRONTEND_ORIGIN` and `QS_FRONTEND_HOST_PORT` Django and Vite use.
 * An exported value still wins over the file. `pnpm test:e2e` runs from
 * `frontend/`, so the project root is one level up.
 */
applyRootEnvironment({
  ...loadEnv(
    process.env.NODE_ENV ?? 'development',
    path.resolve(process.cwd(), '..'),
    '',
  ),
  ...process.env,
});

/**
 * See https://playwright.dev/docs/test-configuration.
 */
export default defineConfig({
  testDir: './e2e',
  /* Run tests in files in parallel */
  fullyParallel: true,
  /* Fail the build on CI if you accidentally left test.only in the source code. */
  forbidOnly: !!process.env.CI,
  /* Retry on CI only */
  retries: process.env.CI ? 2 : 0,
  /* Opt out of parallel tests on CI. */
  workers: process.env.CI ? 1 : undefined,
  /* Keep reports and traces inside the installed dependency tree, which is
     gitignored: a local run must not leave the project working tree dirty,
     because `quickscale apply` refuses one while embedding modules. */
  outputDir: './node_modules/.cache/playwright-results',
  reporter: [
    ['html', { open: 'never', outputFolder: './node_modules/.cache/playwright-report' }],
  ],
  /* Shared settings for all the projects below. See https://playwright.dev/docs/api/class-testoptions. */
  use: {
    /* The React app reads window.__QUICKSCALE__ from the Django-rendered
       document, so Vite alone cannot serve an E2E target. Start the stack
       with `quickscale up` before running `pnpm test:e2e`. */
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? 'http://127.0.0.1:8000',

    /* Collect trace when retrying the failed test. See https://playwright.dev/docs/trace-viewer */
    trace: 'on-first-retry',
  },

  /* Configure projects for major browsers */
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },

    {
      name: 'firefox',
      use: { ...devices['Desktop Firefox'] },
    },

    {
      name: 'webkit',
      use: { ...devices['Desktop Safari'] },
    },
  ],
})
;
