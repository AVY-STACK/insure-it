#!/usr/bin/env bash
# Browser tests without Docker. Uses the preinstalled Playwright and Chromium; installs nothing.
#   tests/e2e/run-local.sh [playwright args]      everything: stand-ins, database, API and web app
#   tests/e2e/run-local.sh ui [playwright args]   pages with a mocked API only: no backend needed
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); root=$(cd "$here/../.." && pwd)
export E2E_LOCAL=1 E2E_WEB_PORT=${E2E_WEB_PORT:-5273} E2E_API_PORT=${E2E_API_PORT:-8010}
export NODE_PATH=${NODE_PATH:-$(npm root -g)}
[ -d "$here/node_modules/axe-core" ] || { echo "run: cd tests/e2e && npm ci --omit=dev" >&2; exit 1; }
cd "$here"
if [ "${1:-}" = ui ]; then shift; export E2E_UI_ONLY=1; exec playwright test "$@"; fi
export E2E_SEED_COMMAND="$root/api/.venv/bin/python $root/api/scripts/seed.py"
exec "$root/api/.venv/bin/python" "$root/tests/stack/run.py" --random-ports \
  --app-origin "http://localhost:$E2E_WEB_PORT" -- playwright test "$@"
