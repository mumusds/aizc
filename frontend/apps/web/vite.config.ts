import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// The API is on the same origin as the page (docs/07): in development and in the preview the end-to-end tests use,
// /api goes to the API process (TV_API_ORIGIN, by default the one `techvault serve` starts). The Origin header passes
// unchanged, so the API sees the page's origin, as behind the production proxy.
const api = { '/api': { target: process.env.TV_API_ORIGIN ?? 'http://127.0.0.1:8080', changeOrigin: false } };

export default defineConfig({
  plugins: [react()],
  build: { outDir: 'dist', emptyOutDir: true },
  server: { proxy: api },
  preview: { proxy: api },
});
