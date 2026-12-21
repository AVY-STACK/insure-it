#!/usr/bin/env bash
# Throwaway local PostgreSQL 16 for tests when Docker is unavailable.
set -euo pipefail
BIN=${PG_BIN:-/usr/lib/postgresql/16/bin}; DIR=${PG_DIR:-/tmp/insureit-pg}; PORT=${PG_PORT:-55432}
run() { if [ "$(id -u)" = 0 ]; then su postgres -s /bin/bash -c "$1"; else bash -c "$1"; fi; }
if [ ! -d "$DIR/data" ]; then
  mkdir -p "$DIR"; [ "$(id -u)" = 0 ] && chown postgres "$DIR"
  run "$BIN/initdb -D $DIR/data -A trust -U postgres -E UTF8 --locale=${PG_LOCALE:-C.UTF-8} >/dev/null"
fi
run "$BIN/pg_ctl -D $DIR/data status >/dev/null" || run "$BIN/pg_ctl -D $DIR/data -w -l $DIR/log -o '-p $PORT -k $DIR -c listen_addresses=127.0.0.1 -c fsync=off' start >/dev/null"
psql -q -h 127.0.0.1 -p "$PORT" -U postgres -v ON_ERROR_STOP=1 -f "$(dirname "$0")/../db/bootstrap.sql"
echo "postgres ready on $PORT"
