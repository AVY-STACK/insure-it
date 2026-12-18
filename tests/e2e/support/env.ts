import path from 'node:path';

export const ROOT = path.resolve(__dirname, '../../..');
/** Build output, traces and test secrets. Ignored by git. */
export const STATE = path.join(ROOT, 'tests/e2e/test-results');
/** Set by run-local.sh: start the web app and API here instead of expecting Compose. */
export const LOCAL = process.env.E2E_LOCAL === '1';
/** Pages with a mocked API only. Asked for explicitly; never chosen because something is missing. */
export const UI_ONLY = process.env.E2E_UI_ONLY === '1';
export const WEB_PORT = Number(process.env.E2E_WEB_PORT ?? 5173);
export const API_PORT = Number(process.env.E2E_API_PORT ?? 8000);
export const MAIL_URL = process.env.E2E_MAIL_URL ?? 'http://127.0.0.1:8025';
/** Creates the first Platform Admin; {name} and {email} are filled in. */
export const SEED_COMMAND =
  process.env.E2E_SEED_COMMAND ??
  `docker compose -f ${ROOT}/docker-compose.yml run --rm -T api python scripts/seed.py`;
