import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
  // Keep fonts as files: the content security policy blocks inlined ones.
  build: { assetsInlineLimit: 0, chunkSizeWarningLimit: 800 },
})
