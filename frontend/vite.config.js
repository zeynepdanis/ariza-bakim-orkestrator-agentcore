import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Vite dev sunucusu :5173'te calisir; /api istekleri FastAPI'ye (:8000) proxylenir.
// Boylece tek origin gibi davranir, CORS/derdi olmaz.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    },
  },
})
