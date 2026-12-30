import {defineConfig} from '@playwright/test'

export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  reporter: [['list'],['./trace-reporter.ts']],
  projects:[{name:process.env.AF_BROWSER==='firefox'?'firefox':'chromium',use:{browserName:process.env.AF_BROWSER==='firefox'?'firefox':'chromium'}}],
  timeout: 240000,
  expect: {timeout: 30000},
  use: { baseURL: 'http://127.0.0.1:5173' },
  webServer: {command: 'node node_modules/vite/bin/vite.js', url: 'http://127.0.0.1:5173', timeout: 180000}
})
