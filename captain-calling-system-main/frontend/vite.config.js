import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
// xfwd keeps the real client IP for the backend's network restriction
const proxy = {
  '/api': { target: 'http://127.0.0.1:8000', xfwd: true },
  '/ws': { target: 'ws://127.0.0.1:8000', ws: true, xfwd: true },
}
export default defineConfig({ plugins: [react(), tailwind()], css: { postcss: {} }, server: { port: 5173, proxy }, preview: { port: 5173, proxy } })
