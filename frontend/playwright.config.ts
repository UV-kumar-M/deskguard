import { defineConfig } from '@playwright/test'
import { randomBytes } from 'node:crypto'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const frontendDir = dirname(fileURLToPath(import.meta.url))
const backendDir = resolve(frontendDir, '../backend')
const localPolicyDocs = resolve(frontendDir, '../data/policy_docs')
const testPassword = process.env.DESKGUARD_TEST_PASSWORD ?? ''
const useExternalServers = process.env.PLAYWRIGHT_EXTERNAL_SERVERS === 'true'
const startLocalServers = !useExternalServers && Boolean(testPassword)
const apiPort = process.env.PLAYWRIGHT_API_PORT ?? '8001'
const frontendPort = process.env.PLAYWRIGHT_PORT ?? '5174'
const baseURL =
  process.env.PLAYWRIGHT_BASE_URL ?? `http://127.0.0.1:${frontendPort}`
const databasePath = join(
  tmpdir(),
  `deskguard-playwright-${randomBytes(8).toString('hex')}.db`,
)

if (startLocalServers) {
  process.env.PLAYWRIGHT_TEST_DB_PATH = databasePath
}

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  globalTeardown: startLocalServers ? './tests/e2e/global-teardown.ts' : undefined,
  projects: [
    {
      name: 'e2e',
      ...(startLocalServers
        ? {
            webServer: [
              {
                command: `uv run python -m uvicorn app.main:app --host 127.0.0.1 --port ${apiPort}`,
                cwd: backendDir,
                url: `http://127.0.0.1:${apiPort}/health`,
                timeout: 120_000,
                reuseExistingServer: false,
                env: {
                  APP_ENV: 'test',
                  OFFLINE_MODE: 'true',
                  POLICY_DOCS_DIR: localPolicyDocs,
                  SECRET_KEY: randomBytes(32).toString('hex'),
                  SEED_DEMO_PASSWORD: testPassword,
                  SQLITE_PATH: databasePath,
                },
              },
              {
                command: `npm run dev -- --host 127.0.0.1 --port ${frontendPort} --strictPort`,
                cwd: frontendDir,
                url: baseURL,
                timeout: 60_000,
                reuseExistingServer: false,
                env: {
                  DESKGUARD_API_PROXY_TARGET: `http://127.0.0.1:${apiPort}`,
                },
              },
            ],
          }
        : {}),
    },
  ],
  use: {
    baseURL,
    channel: 'msedge',
    headless: true,
    trace: 'retain-on-failure',
  },
})
