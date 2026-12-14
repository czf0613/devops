import { resolve } from 'node:path'
import { loadConfigFromFile } from 'vite'
import { expect, it } from 'vitest'

it('disables source maps in production bundles', async () => {
  const loaded = await loadConfigFromFile(
    { command: 'build', mode: 'production' },
    resolve(process.cwd(), 'vite.config.ts'),
  )
  expect(loaded?.config.build?.sourcemap).toBe(false)
})
