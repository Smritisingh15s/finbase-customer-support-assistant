import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // During development the React server passes API calls on to FastAPI.
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
