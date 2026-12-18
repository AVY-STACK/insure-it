#!/bin/sh
# Runs once, on first start of the local PostgreSQL volume. Local development only.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" -f /bootstrap.sql
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
ALTER ROLE app_owner PASSWORD '${DEV_DB_PASSWORD}';
ALTER ROLE app_user PASSWORD '${DEV_DB_PASSWORD}';
ALTER ROLE app_worker PASSWORD '${DEV_DB_PASSWORD}';
ALTER DATABASE ${POSTGRES_DB} OWNER TO app_owner;
ALTER SCHEMA public OWNER TO app_owner;
SQL
