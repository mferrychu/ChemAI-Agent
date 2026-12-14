import { defineConfig } from 'vite';

export default defineConfig(({ mode }) => ({
  cacheDir: mode === 'e2e' ? 'node_modules/.vite-e2e' : undefined,
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
}));
