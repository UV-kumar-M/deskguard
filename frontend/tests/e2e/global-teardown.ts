import { rmSync } from 'node:fs'

export default function globalTeardown(): void {
  const databasePath = process.env.PLAYWRIGHT_TEST_DB_PATH
  if (!databasePath) return

  for (const path of [databasePath, `${databasePath}-shm`, `${databasePath}-wal`]) {
    rmSync(path, { force: true })
  }
}
