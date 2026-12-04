import react from '@vitejs/plugin-react';
import { readFileSync } from 'node:fs';
import { defineConfig } from 'vite';

// The API is on the same origin as the page (docs/07): in development and in the preview the end-to-end tests use,
// /api goes to the API process (TV_API_ORIGIN, by default the one `techvault serve` starts). The Origin header passes
// unchanged, so the API sees the page's origin, as behind the production proxy.
const api = { '/api': { target: process.env.TV_API_ORIGIN ?? 'http://127.0.0.1:8080', changeOrigin: false } };
// HTTPS when given a certificate (TV_TLS_CERT, TV_TLS_KEY): the session cookie is Secure (docs/07 §9.1), and WebKit
// keeps a Secure cookie only from an HTTPS page, as production serves it.
const tls =
  process.env.TV_TLS_CERT && process.env.TV_TLS_KEY
    ? { cert: readFileSync(process.env.TV_TLS_CERT), key: readFileSync(process.env.TV_TLS_KEY) }
    : undefined;

export default defineConfig({
  plugins: [react()],
  build: { outDir: 'dist', emptyOutDir: true },
  server: { proxy: api, ...(tls && { https: tls }) },
  preview: { proxy: api, ...(tls && { https: tls }) },
});
