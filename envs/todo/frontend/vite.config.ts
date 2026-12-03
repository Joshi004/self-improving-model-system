import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In Docker, nginx serves the build and forwards /api to the backend.
// `npm run dev` does the same forwarding to the backend's host port.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': {
        target: `http://localhost:${process.env.TODO_API_PORT ?? 8180}`,
        rewrite: (path) => path.replace(/^\/api/, '')
      }
    }
  }
})
