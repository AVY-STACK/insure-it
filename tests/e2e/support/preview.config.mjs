// Serves the built app and passes /api to the test API, as one origin.
const web = Number(process.env.E2E_WEB_PORT);
const api = `http://127.0.0.1:${process.env.E2E_API_PORT}`;
const outDir = new URL('../test-results/web', import.meta.url).pathname;

export default {
  build: { outDir },
  preview: { host: 'localhost', port: web, strictPort: true, proxy: { '/api': api } },
};
