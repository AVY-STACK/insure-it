"""Shared migration helpers, so no table can be created without forced RLS, grants and indexes."""

from alembic import op

BASE = """
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at timestamptz NOT NULL DEFAULT now(), created_by uuid,
  updated_at timestamptz NOT NULL DEFAULT now(), updated_by uuid,
  deleted_at timestamptz, deleted_by uuid"""
TENANT_KEYS = "group_id uuid NOT NULL, company_id uuid NOT NULL"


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


# Evaluated once per statement (InitPlan), so a 50,000-row scan does not call the function 50,000 times.
CAN_READ = "company_id = ANY ((SELECT fn_readable_companies())::uuid[])"
CAN_WRITE = "company_id = ANY ((SELECT fn_writable_companies())::uuid[])"

# Plant-restricted users see a policy through its coverage lines only, and never change one.
UNRESTRICTED = "coalesce(current_setting('app.plant_ids', true), '') = '*'"
POLICY_WRITE = f"{CAN_WRITE} AND {UNRESTRICTED}"


def via_policy() -> tuple[str, str]:
    """Read and write expressions for the children of a policy."""
    return (
        f"{CAN_READ} AND ({UNRESTRICTED} OR EXISTS (SELECT 1 FROM policies p WHERE p.id = policy_id))",  # noqa: S608  # nosec B608
        POLICY_WRITE,
    )


def user_scope(company: str, alias: str = "users") -> str:
    """Who may see or change a person: company users follow company access, the rest follow their tier."""
    a = alias
    return (
        f"(({a}.tier = 'company' AND {a}.{company})"
        f" OR ({a}.tier = 'group' AND (app_tier() = 'platform'"
        f" OR (app_tier() = 'group' AND {a}.group_id = app_group_id())))"
        f" OR ({a}.tier = 'platform' AND app_tier() = 'platform'))"
    )


def guard(name: str, trigger: str, when: str, message: str) -> None:
    """Refuse an update when the condition on OLD and NEW holds."""
    op.execute(
        f"CREATE TRIGGER trg_{trigger} BEFORE UPDATE ON {name} FOR EACH ROW WHEN ({when})"
        f" EXECUTE FUNCTION fn_refuse('{message}')"
    )


def stamp(name: str) -> None:
    """The database sets created_by, updated_by, deleted_by and updated_at from the session context."""
    op.execute(
        f"CREATE TRIGGER trg_stamp BEFORE INSERT OR UPDATE ON {name} FOR EACH ROW EXECUTE FUNCTION fn_stamp()"
    )


def actors(name: str, *columns: str) -> None:
    """Columns naming who acted. Any tier may act, so the key is users(id), but only as oneself."""
    for col in columns:
        op.execute(f"ALTER TABLE {name} ADD FOREIGN KEY ({col}) REFERENCES users (id)")
        op.execute(f"CREATE INDEX ix_{name}_{col} ON {name} ({col})")
    args = ", ".join(f"'{c}'" for c in columns)
    op.execute(
        f"CREATE TRIGGER trg_actor BEFORE INSERT OR UPDATE ON {name}"
        f" FOR EACH ROW EXECUTE FUNCTION fn_actor({args})"
    )


def same_plant_document(name: str) -> None:
    """document_id must be a company-wide file or one of the row's own plant, and visible to the writer.

    Runs after trg_plant and trg_ref, which fill plant_id (triggers fire in name order).
    """
    op.execute(
        f"CREATE TRIGGER trg_same_plant BEFORE INSERT OR UPDATE OF document_id, plant_id ON {name}"
        " FOR EACH ROW WHEN (NEW.document_id IS NOT NULL) EXECUTE FUNCTION fn_document_plant()"
    )


def append_only(name: str) -> None:
    op.execute(f"REVOKE UPDATE ON {name} FROM app_user, app_worker")
    op.execute(f"DROP POLICY p_update ON {name}")


def helper_rights(*functions: str) -> None:
    """Context helpers that policies and triggers call as the querying role."""
    for f in functions:
        op.execute(f"GRANT EXECUTE ON FUNCTION {f} TO app_user, app_worker, app_definer")


def hide_columns(table: str, *columns: str) -> None:
    """Application roles may write these columns but never read them. Definer functions check them.

    A column added later to such a table needs its own GRANT SELECT.
    """
    hidden = ", ".join(f"'{c}'" for c in columns)
    op.execute(f"""
DO $$ DECLARE names text; BEGIN
  SELECT string_agg(quote_ident(attname), ', ') INTO names FROM pg_attribute
  WHERE attrelid = '{table}'::regclass AND attnum > 0 AND NOT attisdropped AND attname NOT IN ({hidden});
  EXECUTE 'REVOKE SELECT ON {table} FROM app_user, app_worker';
  EXECUTE format('GRANT SELECT (%s) ON {table} TO app_user, app_worker', names);
END $$""")  # noqa: S608  # nosec B608


def definer(*functions: str, execute_to: str = "app_user, app_worker") -> None:
    """Hand functions to app_definer (no login, no BYPASSRLS) and close them to everyone else."""
    op.execute("GRANT CREATE ON SCHEMA public TO app_definer")
    for f in functions:
        op.execute(f"REVOKE EXECUTE ON FUNCTION {f} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {f} TO {execute_to}")
        op.execute(f"ALTER FUNCTION {f} OWNER TO app_definer")
    op.execute("REVOKE CREATE ON SCHEMA public FROM app_definer")


def definer_reads(table: str, columns: str) -> None:
    op.execute(f"GRANT SELECT ({columns}) ON {table} TO app_definer")
    op.execute(f"CREATE POLICY p_definer ON {table} FOR SELECT TO app_definer USING (true)")


def tenant_table(
    name: str,
    columns: str,
    *,
    plant: str | None = None,
    parent: bool = False,
    refs: dict[str, str] | None = None,
    plant_refs: dict[str, str] | None = None,
    plant_from: str | None = None,
    shared: dict[str, str] | None = None,
    policies: tuple[str, str] | None = None,
) -> None:
    """Company-owned table. Every foreign key is indexed and tenant-safe.

    plant: None, "required" or "optional" (a row without a plant is hidden from plant-restricted users).
    parent: other tables refer to this one.
    refs: column to tenant table, keyed (column, company_id), so a parent of another company is impossible.
    plant_refs: the same, keyed (column, plant_id, company_id).
    plant_from: the plant_refs column whose parent supplies plant_id; a trigger copies it on insert.
    shared: column to platform table. policies: read and write expressions replacing the standard ones.
    """
    refs, plant_refs, shared = dict(refs or {}), plant_refs or {}, shared or {}
    parts = [BASE, TENANT_KEYS]
    if plant:
        parts.append(f"plant_id uuid{' NOT NULL' if plant == 'required' else ''}")
        refs["plant_id"] = "plants"
    parts += [columns, "FOREIGN KEY (company_id, group_id) REFERENCES companies (id, group_id)"]
    if parent:
        parts.append("UNIQUE (id, company_id)")
        if plant == "required":
            parts.append("UNIQUE (id, plant_id, company_id)")
    parts += [f"FOREIGN KEY ({c}, company_id) REFERENCES {t} (id, company_id)" for c, t in refs.items()]
    parts += [
        f"FOREIGN KEY ({c}, plant_id, company_id) REFERENCES {t} (id, plant_id, company_id)"
        for c, t in plant_refs.items()
    ]
    parts += [f"FOREIGN KEY ({c}) REFERENCES {t} (id)" for c, t in shared.items()]
    op.execute(f"CREATE TABLE {name} ({', '.join(parts)})")
    op.execute(f"CREATE INDEX ix_{name}_tenant ON {name} (company_id, created_at DESC, id)")
    for col in (*refs, *plant_refs, *shared):
        op.execute(f"CREATE INDEX ix_{name}_{col} ON {name} ({col})")
    secure(name, touch=False)
    stamp(name)
    if plant_from:
        op.execute(
            f"CREATE TRIGGER trg_plant BEFORE INSERT ON {name} FOR EACH ROW"
            f" EXECUTE FUNCTION fn_plant_from_parent('{plant_refs[plant_from]}', '{plant_from}')"
        )
    guard(
        name,
        "tenant",
        "OLD.company_id <> NEW.company_id OR OLD.group_id <> NEW.group_id",
        "a record cannot move to another company",
    )
    scope = " AND fn_plant_allowed(plant_id)" if plant else ""
    policy(name, *(policies or (CAN_READ + scope, CAN_WRITE + scope)))


def platform_table(
    name: str,
    columns: str,
    *,
    seed: str = "",
    shared: dict[str, str] | None = None,
    read: str = "app_tier() IS NOT NULL",
    fixed: bool = False,
) -> None:
    """Shared library table: every signed-in user reads, only the platform tier writes.

    Production seed rows go in before RLS is forced, because FORCE also binds app_owner.
    fixed: only migrations change the rows.
    """
    shared = shared or {}
    keys = "".join(f", FOREIGN KEY ({c}) REFERENCES {t} (id)" for c, t in shared.items())
    op.execute(f"CREATE TABLE {name} ({BASE}, {columns}{keys})")
    for col in shared:
        op.execute(f"CREATE INDEX ix_{name}_{col} ON {name} ({col})")
    if seed:
        op.execute(f"INSERT INTO {name} {seed}")
    secure(name, touch=False)
    stamp(name)
    policy(name, read, "app_tier() = 'platform'")
    if fixed:
        op.execute(f"REVOKE INSERT, UPDATE ON {name} FROM app_user, app_worker")


def drop_functions(*functions: str) -> None:
    for f in functions:
        op.execute(f"DROP FUNCTION {f}")


def drop(*names: str) -> None:
    for name in names:
        op.execute(f"DROP TABLE IF EXISTS {name} CASCADE")
