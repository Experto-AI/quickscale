import path from "path"
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  test: {
    // Island and kit component unit tests. The Playwright specs under e2e/
    // use a different test runner and must not be collected by Vitest.
    include: [
      'src/islands/**/*.test.{ts,tsx}',
      'src/islands/**/*.spec.{ts,tsx}',
      'src/test/**/*.test.{ts,tsx}',
    ],
    globals: true,
    environment: 'jsdom',
    css: true,
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json', 'html'],
      exclude: [
        'node_modules/',
      ],
      thresholds: {
        perFile: true,
        lines: 80,
        branches: 80,
        functions: 80,
        statements: 80,
      },
    },
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
})
