import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The built app is committed to matrixd/web/dist: the Pi only serves files and never builds.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  build: {
    outDir: '../matrixd/web/dist',
    emptyOutDir: true,
    rollupOptions: {
      input: { index: path.resolve(__dirname, 'index.html'), login: path.resolve(__dirname, 'login.html') },
    },
  },
  server: {
    // npm run dev: talk to a local `python -m matrixd --emulator` on :8080
    proxy: {
      '/api': 'http://127.0.0.1:8080',
      '/ws': { target: 'ws://127.0.0.1:8080', ws: true },
      '/spotify': 'http://127.0.0.1:8080',
      '/login': { target: 'http://127.0.0.1:8080', bypass: (req) => (req.method === 'GET' ? '/login.html' : undefined) },
      '/setup': 'http://127.0.0.1:8080',
      '/logout': 'http://127.0.0.1:8080',
      '/health': 'http://127.0.0.1:8080',
    },
  },
})
