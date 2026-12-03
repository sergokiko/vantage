import path from 'node:path';

import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests against demo mode: the real backend (synthetic city, no API keys)
 * and the real frontend, driven through a WebGL-capable Chromium.
 */
const root = path.resolve(import.meta.dirname, '../..');
const API_PORT = 8020;
const WEB_PORT = 5180;
const uv = process.env.UV ?? 'uv';

export default defineConfig({
  testDir: './specs',
  timeout: 180_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 2 : 0,
  forbidOnly: !!process.env.CI,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: 'on-first-retry',
    viewport: { width: 1440, height: 900 },
    colorScheme: 'dark',
    timezoneId: 'UTC',
    locale: 'en-US',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], launchOptions: { args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] } },
    },
  ],
  webServer: [
    {
      command: `${uv} run --env-file demo.env uvicorn locator.root.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: path.join(root, 'apps/server'),
      env: { LOCATOR_DATA_DIR: './var/e2e' },
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      timeout: 120_000,
      reuseExistingServer: !process.env.CI,
    },
    {
      // the production build, as users get it
      command: `npm run build -w apps/client && npm run preview -w apps/client -- --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      cwd: root,
      env: { API_TARGET: `http://127.0.0.1:${API_PORT}`, PORT: String(WEB_PORT) },
      url: `http://127.0.0.1:${WEB_PORT}`,
      timeout: 120_000,
      reuseExistingServer: !process.env.CI,
    },
  ],
});
