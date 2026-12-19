import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  // With VITE_API_BASE_URL set (Compose), the browser calls the API directly and no proxy is needed.
  // Otherwise /api is proxied; VITE_DEV_API_PROXY overrides the default for a non-local API.
  const proxy = env.VITE_API_BASE_URL
    ? undefined
    : { '/api': env.VITE_DEV_API_PROXY ?? 'http://localhost:8000' };
  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: { port: 5173, proxy },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      css: false,
      testTimeout: 20_000,
      include: ['src/**/*.test.{ts,tsx}'],
      coverage: {
        provider: 'v8',
        include: ['src/**/*.{ts,tsx}'],
        exclude: [
          'src/**/*.test.{ts,tsx}',
          'src/test/**',
          'src/main.tsx',
          'src/**/*.d.ts',
          'src/lib/api/schema.gen.ts',
          'src/theme/**',
        ],
        reporter: ['text-summary', 'text'],
        thresholds: { lines: 75, statements: 75, functions: 75, branches: 75 },
      },
    },
  };
});
