"""Base: context helpers, tenancy roots, support grants, RLS functions, audit log, data keys."""

from migrations.helpers import BASE, definer, drop, helper_rights, policy, run, secure

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

FUNCTIONS = """
CREATE FUNCTION fn_touch() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at := now(); RETURN NEW; END $$
--;
CREATE FUNCTION app_tier() RETURNS text LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.tier', true), '') $$
--;
CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.user_id', true), '')::uuid $$
--;
CREATE FUNCTION app_group_id() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.group_id', true), '')::uuid $$
--;
CREATE FUNCTION app_company_id() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.company_id', true), '')::uuid $$
--;
CREATE FUNCTION app_is_admin() RETURNS boolean LANGUAGE sql STABLE AS
$$ SELECT coalesce(current_setting('app.is_admin', true), '') = 'on' $$
"""

ACCESS = """
CREATE FUNCTION fn_group_of(p_company uuid) RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS
$$ SELECT group_id FROM public.companies WHERE id = p_company $$
--;
CREATE FUNCTION fn_has_grant(p_company uuid, p_write boolean) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT EXISTS (
    SELECT 1 FROM public.support_grants g JOIN public.companies c ON c.id = p_company
    WHERE c.deleted_at IS NULL AND g.group_id = c.group_id AND (g.scope = 'group' OR g.company_id = c.id)
      AND g.revoked_at IS NULL AND g.deleted_at IS NULL
      AND g.starts_at <= clock_timestamp() AND g.ends_at > clock_timestamp()
      AND (NOT p_write OR g.mode = 'read_write')) $$
--;
CREATE FUNCTION fn_can_read_company(p_company uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT CASE public.app_tier()
    WHEN 'company' THEN p_company = public.app_company_id()
    WHEN 'group' THEN public.fn_group_of(p_company) = public.app_group_id()
    WHEN 'platform' THEN public.fn_has_grant(p_company, false)
    ELSE false END $$
--;
CREATE FUNCTION fn_can_write_company(p_company uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public AS $$
  SELECT CASE public.app_tier()
    WHEN 'platform' THEN public.fn_has_grant(p_company, true)
    ELSE public.fn_can_read_company(p_company) END $$
--;
CREATE FUNCTION fn_plant_allowed(p_plant uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT CASE coalesce(current_setting('app.plant_ids', true), '')
    WHEN '*' THEN true WHEN '' THEN false
    ELSE p_plant = ANY (current_setting('app.plant_ids', true)::uuid[]) END $$
--;
CREATE FUNCTION fn_readable_companies() RETURNS uuid[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT coalesce(array_agg(c.id), '{}') FROM public.companies c
  WHERE CASE public.app_tier() WHEN 'company' THEN c.id = public.app_company_id()
      WHEN 'group' THEN c.group_id = public.app_group_id()
      WHEN 'platform' THEN c.group_id IN (SELECT g.group_id FROM public.support_grants g
        WHERE g.ends_at > clock_timestamp() AND g.revoked_at IS NULL)
      ELSE false END
    AND public.fn_can_read_company(c.id) $$
--;
CREATE FUNCTION fn_writable_companies() RETURNS uuid[]
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT coalesce(array_agg(id), '{}') FROM unnest(public.fn_readable_companies()) AS id
  WHERE public.fn_can_write_company(id) $$
"""

GUARDS = """
CREATE FUNCTION fn_company_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.group_id <> OLD.group_id THEN RAISE EXCEPTION 'a company cannot change group'; END IF;
  IF app_tier() <> 'group' AND
    (NEW.paused, NEW.pause_reason, NEW.paused_by, NEW.paused_at, NEW.is_demo, NEW.deleted_at)
    IS DISTINCT FROM
    (OLD.paused, OLD.pause_reason, OLD.paused_by, OLD.paused_at, OLD.is_demo, OLD.deleted_at) THEN
    RAISE EXCEPTION 'only the group can pause or remove a company' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$
--;
CREATE TRIGGER trg_guard BEFORE UPDATE ON companies FOR EACH ROW EXECUTE FUNCTION fn_company_guard()
--;
CREATE FUNCTION fn_grant_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.starts_at := now();
    NEW.granted_by := coalesce(app_user_id(), NEW.granted_by);
    NEW.revoked_at := NULL;
    NEW.revoked_by := NULL;
    RETURN NEW;
  END IF;
  IF OLD.revoked_at IS NOT NULL OR NEW.revoked_at IS NULL OR
    (to_jsonb(NEW) - '{revoked_at,revoked_by,updated_at,updated_by}'::text[])
    <> (to_jsonb(OLD) - '{revoked_at,revoked_by,updated_at,updated_by}'::text[]) THEN
    RAISE EXCEPTION 'a support grant can only be revoked, once';
  END IF;
  NEW.revoked_at := clock_timestamp();
  NEW.revoked_by := coalesce(app_user_id(), NEW.revoked_by);
  RETURN NEW;
END $$
--;
CREATE TRIGGER trg_guard BEFORE INSERT OR UPDATE ON support_grants
  FOR EACH ROW EXECUTE FUNCTION fn_grant_guard()
"""


def upgrade() -> None:
    # Functions are closed to PUBLIC from the start: each one is granted to the roles that need it.
    run("ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC")
    run(FUNCTIONS)
    run(f"""
CREATE TABLE groups ({BASE},
  name text NOT NULL, alias text NOT NULL UNIQUE CHECK (alias ~ '^[A-Z0-9]{{1,10}}$'),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
  is_demo boolean NOT NULL DEFAULT false)
--;
CREATE TABLE companies ({BASE},
  group_id uuid NOT NULL REFERENCES groups(id), name text NOT NULL,
  alias text NOT NULL UNIQUE CHECK (alias ~ '^[A-Z0-9]{{1,10}}$'), erp_type text,
  paused boolean NOT NULL DEFAULT false, pause_reason text, paused_by uuid, paused_at timestamptz,
  is_demo boolean NOT NULL DEFAULT false, CHECK (NOT paused OR pause_reason IS NOT NULL),
  UNIQUE (id, group_id))
--;
CREATE INDEX ix_companies_group ON companies (group_id)
--;
CREATE TABLE support_grants ({BASE},
  scope text NOT NULL CHECK (scope IN ('group','company')),
  group_id uuid NOT NULL REFERENCES groups(id), company_id uuid,
  FOREIGN KEY (company_id, group_id) REFERENCES companies (id, group_id),
  mode text NOT NULL CHECK (mode IN ('read_only','read_write')),
  starts_at timestamptz NOT NULL DEFAULT now(), ends_at timestamptz NOT NULL,
  reason text NOT NULL CHECK (length(trim(reason)) > 0), granted_by uuid NOT NULL,
  revoked_at timestamptz, revoked_by uuid,
  CHECK ((scope = 'company') = (company_id IS NOT NULL)),
  CHECK (ends_at > starts_at AND ends_at <= starts_at + interval '30 days'))
--;
CREATE INDEX ix_grants_group ON support_grants (group_id, ends_at)
--;
CREATE INDEX ix_grants_company ON support_grants (company_id)
--;
CREATE FUNCTION fn_alias_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN IF NEW.alias <> OLD.alias THEN RAISE EXCEPTION 'alias is immutable'; END IF; RETURN NEW; END $$
--;
CREATE TRIGGER trg_alias BEFORE UPDATE ON groups FOR EACH ROW EXECUTE FUNCTION fn_alias_immutable()
--;
CREATE TRIGGER trg_alias BEFORE UPDATE ON companies FOR EACH ROW EXECUTE FUNCTION fn_alias_immutable()
""")
    run(GUARDS)
    run(ACCESS)
    # The helpers read through forced RLS as app_definer, which has narrow read policies and no login.
    for t in ("groups", "companies", "support_grants"):
        secure(t)
        run(
            f"GRANT SELECT ON {t} TO app_definer\n--;\n"
            f"CREATE POLICY p_definer ON {t} FOR SELECT TO app_definer USING (true)"
        )
    helper_rights("app_tier()", "app_user_id()", "app_group_id()", "app_company_id()", "app_is_admin()")
    helper_rights("fn_plant_allowed(uuid)")
    definer(
        "fn_group_of(uuid)",
        "fn_has_grant(uuid, boolean)",
        "fn_can_read_company(uuid)",
        "fn_can_write_company(uuid)",
        "fn_readable_companies()",
        "fn_writable_companies()",
    )
    policy("groups", "app_tier() = 'platform' OR id = app_group_id()", "app_tier() = 'platform'")
    policy(
        "companies",
        "app_tier() = 'platform' OR (app_tier() = 'group' AND group_id = app_group_id())"
        " OR (app_tier() = 'company' AND id = app_company_id())",
        "(app_tier() = 'group' AND group_id = app_group_id())"
        " OR (app_tier() = 'company' AND id = app_company_id() AND group_id = app_group_id())",
    )
    in_scope = (
        "(app_tier() = 'group' AND group_id = app_group_id()"
        " AND (company_id IS NULL OR fn_group_of(company_id) = group_id))"
        " OR (app_tier() = 'company' AND company_id = app_company_id() AND group_id = app_group_id())"
    )
    policy("support_grants", f"app_tier() = 'platform' OR {in_scope}", f"app_is_admin() AND ({in_scope})")

    run("""
CREATE TABLE audit_log (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), at timestamptz NOT NULL DEFAULT clock_timestamp(),
  actor_id uuid, actor_tier text, support_session boolean NOT NULL DEFAULT false,
  group_id uuid, company_id uuid, action text NOT NULL, entity_type text NOT NULL, entity_id uuid,
  before jsonb, after jsonb, ip inet, request_id uuid)
--;
CREATE INDEX ix_audit_company ON audit_log (company_id, at DESC, id)
--;
CREATE INDEX ix_audit_group ON audit_log (group_id, at DESC, id)
--;
CREATE FUNCTION fn_audit_stamp() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.at := clock_timestamp();
  NEW.support_session := coalesce(app_tier() = 'platform' AND NEW.company_id IS NOT NULL, false);
  RETURN NEW;
END $$
--;
CREATE TRIGGER trg_stamp BEFORE INSERT ON audit_log FOR EACH ROW EXECUTE FUNCTION fn_audit_stamp()
--;
CREATE FUNCTION fn_audit_append_only() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'audit_log is append-only'; END $$
--;
CREATE TRIGGER trg_append_only BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION fn_audit_append_only()
--;
CREATE TRIGGER trg_no_truncate BEFORE TRUNCATE ON audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION fn_audit_append_only()
--;
ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY
--;
ALTER TABLE audit_log FORCE ROW LEVEL SECURITY
--;
GRANT SELECT, INSERT ON audit_log TO app_user, app_worker
--;
CREATE POLICY p_read ON audit_log FOR SELECT TO app_user, app_worker USING (
  CASE app_tier()
    WHEN 'platform' THEN company_id IS NULL
      OR company_id = ANY ((SELECT fn_readable_companies())::uuid[])
    WHEN 'group' THEN group_id = app_group_id()
      AND (actor_tier IS DISTINCT FROM 'platform' OR support_session)
    WHEN 'company' THEN company_id = app_company_id() AND app_is_admin()
      AND current_setting('app.plant_ids', true) = '*'
      AND (actor_tier IS NULL OR actor_tier = 'company' OR support_session)
    ELSE false END)
--;
CREATE POLICY p_insert ON audit_log FOR INSERT TO app_user, app_worker WITH CHECK (
  actor_id IS NOT DISTINCT FROM app_user_id() AND actor_tier IS NOT DISTINCT FROM app_tier()
  AND (company_id IS NULL OR group_id IS NOT DISTINCT FROM fn_group_of(company_id))
  AND ((app_tier() IS NULL AND action ~ '^(auth|link)[.]')
    OR (app_tier() = 'platform' AND (company_id IS NULL OR fn_can_read_company(company_id)))
    OR (app_tier() = 'group' AND group_id = app_group_id())
    OR (app_tier() = 'company' AND company_id = app_company_id() AND group_id = app_group_id())))
--;
CREATE TABLE data_keys (
  scope_id uuid PRIMARY KEY, scope text NOT NULL CHECK (scope IN ('platform','group','company')),
  wrapped_key bytea NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  -- The platform tier has one key. Its id is PLATFORM_SCOPE_ID in app/core/keys.py.
  CHECK ((scope = 'platform') = (scope_id = '00000000-0000-0000-0000-000000000001')))
--;
ALTER TABLE data_keys ENABLE ROW LEVEL SECURITY
--;
ALTER TABLE data_keys FORCE ROW LEVEL SECURITY
--;
GRANT SELECT, INSERT ON data_keys TO app_user, app_worker
--;
CREATE FUNCTION fn_key_readable(p_scope text, p_id uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT CASE p_scope WHEN 'company' THEN fn_can_read_company(p_id)
    WHEN 'group' THEN app_tier() = 'platform' OR (app_tier() = 'group' AND p_id = app_group_id())
    ELSE app_tier() = 'platform' END $$
--;
CREATE FUNCTION fn_key_creatable(p_scope text, p_id uuid) RETURNS boolean LANGUAGE sql STABLE AS $$
  SELECT CASE p_scope WHEN 'company' THEN fn_can_write_company(p_id)
    WHEN 'group' THEN fn_key_readable('group', p_id)
      AND EXISTS (SELECT 1 FROM groups g WHERE g.id = p_id AND g.deleted_at IS NULL)
    ELSE app_tier() = 'platform' END $$
--;
CREATE POLICY p_read ON data_keys FOR SELECT TO app_user, app_worker USING (fn_key_readable(scope, scope_id))
--;
CREATE POLICY p_insert ON data_keys FOR INSERT TO app_user, app_worker
  WITH CHECK (fn_key_creatable(scope, scope_id))
""")
    helper_rights("fn_key_readable(text, uuid)", "fn_key_creatable(text, uuid)")


def downgrade() -> None:
    drop("data_keys", "audit_log", "support_grants", "companies", "groups")
    for f in (
        "fn_key_creatable(text, uuid)",
        "fn_key_readable(text, uuid)",
        "fn_audit_append_only()",
        "fn_audit_stamp()",
        "fn_writable_companies()",
        "fn_readable_companies()",
        "fn_plant_allowed(uuid)",
        "fn_can_write_company(uuid)",
        "fn_can_read_company(uuid)",
        "fn_has_grant(uuid, boolean)",
        "fn_group_of(uuid)",
        "fn_grant_guard()",
        "fn_company_guard()",
        "fn_alias_immutable()",
        "app_is_admin()",
        "app_company_id()",
        "app_group_id()",
        "app_user_id()",
        "app_tier()",
        "fn_touch()",
    ):
        run(f"DROP FUNCTION {f}")
    run("ALTER DEFAULT PRIVILEGES GRANT EXECUTE ON FUNCTIONS TO PUBLIC")
