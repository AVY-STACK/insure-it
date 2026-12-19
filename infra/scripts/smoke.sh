#!/usr/bin/env bash
# Post-deploy smoke test over public HTTPS. Required env: APP_URL API_URL (https://...).
set -euo pipefail
for u in "${APP_URL:?}" "${API_URL:?}"; do
  case "$u" in https://*) ;; *) echo "refusing non-https URL" >&2; exit 1 ;; esac
done
fail=0
check() { # name expected_status url
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 15 --retry 5 --retry-delay 6 --retry-all-errors "$3" || echo 000)
  if [ "$code" = "$2" ]; then echo "ok   $1"; else echo "FAIL $1 (got $code, want $2)"; fail=1; fi
}
check "SPA served"            200 "$APP_URL/"
check "API liveness"          200 "$API_URL/healthz"
check "API readiness"         200 "$API_URL/readyz"
check "API docs off"          404 "$API_URL/docs"
check "OpenAPI off"           404 "$API_URL/api/v1/openapi.json"
check "Unauthenticated API"   401 "$API_URL/api/v1/me"
hsts=$(curl -sSI --max-time 15 "$APP_URL/" | tr -d '\r' | grep -ic '^strict-transport-security:' || true)
if [ "$hsts" -ge 1 ]; then echo "ok   SPA sends HSTS"; else echo "FAIL SPA missing HSTS"; fail=1; fi
http_code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time 15 "http://${API_URL#https://}/healthz" || echo 000)
case "$http_code" in 301|308) echo "ok   HTTP redirects to HTTPS" ;; *) echo "FAIL HTTP not redirected ($http_code)"; fail=1 ;; esac
exit "$fail"
