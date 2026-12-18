"""One-off RDS bootstrap, run as an ECS task with the RDS-managed master credential.

RDS has no superuser, so the roles in api/db/bootstrap.sql are created here by the master user, then each
login role gets its own password from Secrets Manager (injected as environment variables by ECS).
Idempotent: safe to re-run, and it is the way to apply a rotated password. Never prints a secret.
"""

import asyncio
import os
import re
import ssl
import sys
from pathlib import Path

import asyncpg

ROLE_ENV = {"app_owner": "APP_OWNER_PASSWORD", "app_user": "APP_USER_PASSWORD", "app_worker": "APP_WORKER_PASSWORD"}
SAFE = re.compile(r"^[A-Za-z0-9]{32,128}$")  # generated alphanumeric only, so quoting is trivial


async def main() -> None:
    host, db = os.environ["DB_HOST"], os.environ["DB_NAME"]
    master = os.environ["MASTER_USERNAME"]
    if not re.fullmatch(r"[a-z_][a-z0-9_]*", db):
        sys.exit("unsafe database name")
    ctx = ssl.create_default_context(cafile=os.environ["PGSSLROOTCERT"])  # RDS CA bundle, host name verified
    conn = await asyncpg.connect(
        host=host, port=5432, user=master, password=os.environ["MASTER_PASSWORD"], database=db, ssl=ctx
    )
    try:
        await conn.execute(Path("/app/db/bootstrap.sql").read_text())
        for role, var in ROLE_ENV.items():
            password = os.environ[var]
            if not SAFE.match(password):
                sys.exit(f"{var} has an unexpected format")
            await conn.execute(f"ALTER ROLE {role} PASSWORD '{password}'")
        # PostgreSQL 15+ no longer lets ordinary roles create objects in public; migrations run as app_owner.
        await conn.execute(f"GRANT CONNECT, CREATE ON DATABASE {db} TO app_owner")
        await conn.execute("GRANT USAGE, CREATE ON SCHEMA public TO app_owner")
        await conn.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        await conn.execute(f"GRANT CONNECT ON DATABASE {db} TO app_user, app_worker")
    finally:
        await conn.close()
    print("bootstrap complete: roles and passwords applied")


asyncio.run(main())
