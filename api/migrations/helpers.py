"""Shared migration helpers, so no table can be created without forced RLS, grants and indexes."""

from alembic import op

BASE = """
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at timestamptz NOT NULL DEFAULT now(), created_by uuid,
  updated_at timestamptz NOT NULL DEFAULT now(), updated_by uuid,
  deleted_at timestamptz, deleted_by uuid"""
TENANT = """,
  group_id uuid NOT NULL REFERENCES groups(id),
  company_id uuid NOT NULL REFERENCES companies(id)"""


def run(sql: str) -> None:
    """asyncpg runs one statement per call; statements are separated by a line holding only '--;'."""
    for stmt in sql.split("\n--;\n"):
        if stmt.strip():
            op.execute(stmt)


def secure(name: str, *, touch: bool = True) -> None:
    """Force RLS and grant access without DELETE: application roles can only soft delete."""
    op.execute(f"ALTER TABLE {name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {name} FORCE ROW LEVEL SECURITY")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON {name} TO app_user, app_worker")
    if touch:
        op.execute(
            f"CREATE TRIGGER trg_touch BEFORE UPDATE ON {name} FOR EACH ROW EXECUTE FUNCTION fn_touch()"
        )


def policy(name: str, read: str, write: str) -> None:
    op.execute(f"CREATE POLICY p_read ON {name} FOR SELECT TO app_user, app_worker USING ({read})")
    op.execute(f"CREATE POLICY p_insert ON {name} FOR INSERT TO app_user, app_worker WITH CHECK ({write})")
    op.execute(
        f"CREATE POLICY p_update ON {name} FOR UPDATE TO app_user, app_worker"
        f" USING ({write}) WITH CHECK ({write})"
    )


def tenant_table(name: str, columns: str, *, plant: bool = False) -> None:
    """Company-owned table. The group must be the company's own group, checked in the policy."""
    op.execute(f"CREATE TABLE {name} ({BASE}{TENANT}, {columns})")
    op.execute(f"CREATE INDEX ix_{name}_tenant ON {name} (company_id, created_at DESC, id)")
    secure(name)
    scope = " AND fn_plant_allowed(plant_id)" if plant else ""
    policy(
        name,
        f"fn_can_read_company(company_id){scope}",
        f"fn_can_write_company(company_id) AND group_id = fn_group_of(company_id){scope}",
    )


def platform_table(name: str, columns: str) -> None:
    """Shared library table: every signed-in user reads, only the platform tier writes."""
    op.execute(f"CREATE TABLE {name} ({BASE}, {columns})")
    secure(name)
    policy(name, "app_tier() IS NOT NULL", "app_tier() = 'platform'")


def drop(*names: str) -> None:
    for name in names:
        op.execute(f"DROP TABLE IF EXISTS {name} CASCADE")
