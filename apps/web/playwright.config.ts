import {defineConfig} from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  testMatch: process.env.REALM_PATH ? /identity\.spec\.ts/ : /(investigation|status)\.spec\.ts/,
  workers: 1,
  timeout: 120000,
  expect: {timeout: 30000},
  use: { baseURL: 'http://127.0.0.1:5173' },
  webServer: {command: 'node node_modules/vite/bin/vite.js', url: 'http://127.0.0.1:5173', timeout: 180000}
})
