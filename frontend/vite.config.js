import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { normalizePath } from 'vite'
import { defineConfig } from 'vitest/config'

// React calls /api on its own origin; Vite forwards the calls to Flask. The
// browser therefore sends the session cookie without any CORS setting.
const api = { '/api': process.env.API_TARGET || 'http://localhost:5000' }

// Windows: Vitest keeps the drive letter as the terminal wrote it (d: or D:). These
// paths must match it, or React is loaded twice under two names.
const drive = process.cwd().slice(0, 2)
const local = (url) =>
  normalizePath(fileURLToPath(url)).replace(/^[a-z]:/i, (d) => (d.toLowerCase() === drive.toLowerCase() ? drive : d))
const frontend = local(new URL('.', import.meta.url))
const tests = local(new URL('../tests/frontend/', import.meta.url))

/** The tests live in tests/frontend (CdC 9.1) but use the packages installed here. */
function packagesForTests() {
  return {
    name: 'mednav:packages-for-tests',
    enforce: 'pre',
    resolveId(source, importer, options) {
      if (!importer?.startsWith(tests) || /^[./\0]/.test(source)) return null
      return this.resolve(source, `${frontend}index.html`, { ...options, skipSelf: true })
    },
  }
}

export default defineConfig({
  plugins: [packagesForTests(), react()],
  server: { proxy: api },
  preview: { proxy: api },
  test: {
    root: '..',
    include: ['tests/frontend/**/*.test.{js,jsx}'],
    environment: 'jsdom',
    setupFiles: ['tests/frontend/setup.js'],
  },
})
