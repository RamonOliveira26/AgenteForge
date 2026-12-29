import { defineConfig } from 'vitest/config'

const backend = process.env.AF_LAB_API ?? 'http://127.0.0.1:8100'
export default defineConfig({
  server: { host: '127.0.0.1', strictPort: true, proxy: {
    '/api/': backend, '/healthz': backend, '/readyz': backend, '/version': backend
  }},
  test: { include: ['src/**/*.test.ts'], maxWorkers: 1 }
})
