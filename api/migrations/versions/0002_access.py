"""Access: plants, users, sign-in tokens, roles, subscriptions, notifications.

Sign-in runs before any tenant context exists. These SECURITY DEFINER functions are the only way
through RLS at that point. They are owned by app_definer and executable by app_user and app_worker.

  fn_auth_lookup(p_tier text, p_alias text, p_email_hmac bytea)
      -> (user_id uuid, group_id uuid, company_id uuid, status text, password_hash text)
      No row when nothing matches. p_alias is ignored for the platform tier.
  fn_auth_refresh_token(p_token_hash bytea)
      -> (token_id uuid, family_id uuid, user_id uuid, tier text, group_id uuid, company_id uuid,
          expires_at timestamptz, used_at timestamptz, revoked_at timestamptz)
      Used and revoked tokens are returned too, so that reuse can be detected.
  fn_auth_invite(p_token_hash bytea)
      -> (invite_id uuid, purpose text, user_id uuid, tier text, group_id uuid, company_id uuid,
          expires_at timestamptz, used_at timestamptz)
      purpose is 'invite' or 'password_reset'. Withdrawn (soft deleted) links are not returned.
  fn_auth_user(p_user_id uuid) -> (tier text, group_id uuid, company_id uuid, status text, is_admin boolean)
      The context of a person who has passed step one or holds an access token.
  fn_auth_session_state(p_user_id uuid) -> text
      'ok', 'user_inactive', 'group_inactive', 'company_paused' or 'subscription_inactive'.
  fn_auth_record_failed_signin(p_tier text, p_alias text, p_email_hmac bytea, p_ip inet) -> void
  fn_auth_failed_signins(p_tier text, p_alias text, p_email_hmac bytea, p_ip inet, p_since timestamptz)
      -> (by_account bigint, by_ip bigint, last_at timestamptz)      for rate limiting and back-off

fn_auth_lookup and fn_auth_user answer only while no tier is set; fn_auth_session_state then answers for
the signed-in user only.

Password hashes, TOTP secrets, token hashes and recovery code hashes cannot be selected by any application
role. Two functions serve the signed-in user's own:

  fn_auth_own_secrets() -> (password_hash text, totp_secret_enc bytea)
  fn_auth_use_recovery_code(p_code_hash bytea) -> boolean          marks the code used; true once

After a lookup the API applies the returned tenant context and does everything else under RLS.

app.is_admin in the context is required to write users, invites, roles, role_permissions, user_roles,
user_plants and support_grants. Without it a person can only reach their own users row, where fn_user_guard
allows signing in, MFA, the password, the profile before first sign-in, and anonymisation; and can only
request their own password reset and use their own links.

Admin status is users.is_admin. Platform and group users are always admins. A trigger keeps at least
one active admin in every scope; it serialises on an advisory lock, so two admins cannot remove each other.
Consent withdrawal (status 'anonymised') may remove the last admin of a company or group, not of the platform
(DECISIONS D-011).
"""

from migrations.helpers import (
    BASE,
    CAN_READ,
    CAN_WRITE,
    actors,
    definer,
    definer_reads,
    drop,
    guard,
    hide_columns,
    platform_table,
    policy,
    run,
    secure,
    stamp,
    tenant_table,
    user_scope,
)

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

FUNCTIONS = """
CREATE FUNCTION fn_refuse() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '%', TG_ARGV[0]; END $$
--;
CREATE FUNCTION fn_stamp() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' THEN
    NEW.created_by := coalesce(app_user_id(), NEW.created_by);
    NEW.updated_by := NEW.created_by;
  ELSE
    NEW.created_at := OLD.created_at;
    NEW.created_by := OLD.created_by;
    NEW.updated_at := now();
    NEW.updated_by := coalesce(app_user_id(), NEW.updated_by);
    IF NEW.deleted_at IS NULL THEN NEW.deleted_by := NULL;
    ELSIF OLD.deleted_at IS NULL THEN NEW.deleted_by := coalesce(app_user_id(), NEW.deleted_by);
    END IF;
  END IF;
  RETURN NEW;
END $$
--;
CREATE FUNCTION fn_actor() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE col text; new_row jsonb; old_row jsonb;
BEGIN
  IF app_user_id() IS NULL THEN RETURN NEW; END IF;
  new_row := to_jsonb(NEW);
  IF TG_OP = 'UPDATE' THEN old_row := to_jsonb(OLD); END IF;
  FOREACH col IN ARRAY TG_ARGV LOOP
    IF new_row ->> col IS NOT NULL AND new_row ->> col IS DISTINCT FROM old_row ->> col
       AND (new_row ->> col)::uuid <> app_user_id() THEN
      RAISE EXCEPTION '% must be the signed-in user', col USING ERRCODE = 'insufficient_privilege';
    END IF;
  END LOOP;
  RETURN NEW;
END $$
--;
CREATE FUNCTION fn_plant_from_parent() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE format('SELECT plant_id FROM public.%I WHERE id = $1', TG_ARGV[0])
    INTO NEW.plant_id USING (to_jsonb(NEW) ->> TG_ARGV[1])::uuid;
  IF NEW.plant_id IS NULL THEN
    RAISE EXCEPTION 'the parent record was not found' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$
"""


AUTH = """
CREATE FUNCTION fn_auth_lookup(p_tier text, p_alias text, p_email_hmac bytea)
RETURNS TABLE (user_id uuid, group_id uuid, company_id uuid, status text, password_hash text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT u.id, u.group_id, u.company_id, u.status, u.password_hash FROM public.users u
  LEFT JOIN public.groups g ON g.id = u.group_id
  LEFT JOIN public.companies c ON c.id = u.company_id
  WHERE public.app_tier() IS NULL AND u.tier = p_tier AND u.email_hmac = p_email_hmac AND u.deleted_at IS NULL
    AND CASE p_tier WHEN 'company' THEN c.alias = p_alias
      WHEN 'group' THEN g.alias = p_alias ELSE true END $$
--;
CREATE FUNCTION fn_auth_refresh_token(p_token_hash bytea)
RETURNS TABLE (token_id uuid, family_id uuid, user_id uuid, tier text, group_id uuid, company_id uuid,
  expires_at timestamptz, used_at timestamptz, revoked_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT t.id, t.family_id, u.id, u.tier, u.group_id, u.company_id, t.expires_at, t.used_at, t.revoked_at
  FROM public.refresh_tokens t JOIN public.users u ON u.id = t.user_id
  WHERE t.token_hash = p_token_hash $$
--;
CREATE FUNCTION fn_auth_invite(p_token_hash bytea)
RETURNS TABLE (invite_id uuid, purpose text, user_id uuid, tier text, group_id uuid, company_id uuid,
  expires_at timestamptz, used_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT i.id, i.purpose, u.id, u.tier, u.group_id, u.company_id, i.expires_at, i.used_at
  FROM public.invites i JOIN public.users u ON u.id = i.user_id
  WHERE i.token_hash = p_token_hash AND i.deleted_at IS NULL AND u.deleted_at IS NULL $$
--;
CREATE FUNCTION fn_auth_session_state(p_user_id uuid) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT coalesce((SELECT CASE
    WHEN u.status <> 'active' OR u.deleted_at IS NOT NULL THEN 'user_inactive'
    WHEN u.tier = 'platform' THEN 'ok'
    WHEN g.status <> 'active' OR g.deleted_at IS NOT NULL THEN 'group_inactive'
    WHEN u.tier = 'group' THEN 'ok'
    WHEN c.paused OR c.deleted_at IS NOT NULL THEN 'company_paused'
    WHEN NOT EXISTS (SELECT 1 FROM public.subscriptions s WHERE s.company_id = u.company_id
      AND s.status = 'active' AND s.deleted_at IS NULL
      AND (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date BETWEEN s.starts_on AND s.ends_on)
      THEN 'subscription_inactive'
    ELSE 'ok' END
  FROM public.users u LEFT JOIN public.groups g ON g.id = u.group_id
  LEFT JOIN public.companies c ON c.id = u.company_id
  WHERE u.id = p_user_id AND (public.app_tier() IS NULL OR p_user_id = public.app_user_id())),
    'user_inactive') $$
--;
CREATE FUNCTION fn_auth_user(p_user_id uuid)
RETURNS TABLE (tier text, group_id uuid, company_id uuid, status text, is_admin boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT u.tier, u.group_id, u.company_id, u.status, u.is_admin FROM public.users u
  WHERE public.app_tier() IS NULL AND u.id = p_user_id AND u.deleted_at IS NULL $$
--;
CREATE FUNCTION fn_auth_own_secrets() RETURNS TABLE (password_hash text, totp_secret_enc bytea)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT u.password_hash, u.totp_secret_enc FROM public.users u
  WHERE u.id = public.app_user_id() AND u.deleted_at IS NULL $$
--;
CREATE FUNCTION fn_auth_use_recovery_code(p_code_hash bytea) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE public.recovery_codes SET used_at = now() WHERE user_id = public.app_user_id()
    AND code_hash = p_code_hash AND used_at IS NULL AND deleted_at IS NULL;
  RETURN FOUND;
END $$
--;
CREATE FUNCTION fn_auth_record_failed_signin(p_tier text, p_alias text, p_email_hmac bytea, p_ip inet)
RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  INSERT INTO public.failed_signins (tier, group_id, company_id, email_hmac, ip)
  SELECT p_tier, coalesce(g.id, c.group_id), c.id, p_email_hmac, p_ip FROM (SELECT 1) one
  LEFT JOIN public.groups g ON p_tier = 'group' AND g.alias = p_alias
  LEFT JOIN public.companies c ON p_tier = 'company' AND c.alias = p_alias $$
--;
CREATE FUNCTION fn_auth_failed_signins(
  p_tier text, p_alias text, p_email_hmac bytea, p_ip inet, p_since timestamptz)
RETURNS TABLE (by_account bigint, by_ip bigint, last_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  WITH scope AS (SELECT (SELECT id FROM public.groups WHERE p_tier = 'group' AND alias = p_alias) AS g,
    (SELECT id FROM public.companies WHERE p_tier = 'company' AND alias = p_alias) AS c),
  account AS (SELECT f.at FROM public.failed_signins f, scope s
    WHERE f.email_hmac = p_email_hmac AND f.at >= p_since AND f.tier = p_tier
      AND f.company_id IS NOT DISTINCT FROM s.c
      AND (p_tier <> 'group' OR f.group_id IS NOT DISTINCT FROM s.g)),
  address AS (SELECT f.at FROM public.failed_signins f WHERE f.ip = p_ip AND f.at >= p_since)
  SELECT (SELECT count(*) FROM account), (SELECT count(*) FROM address),
    greatest((SELECT max(at) FROM account), (SELECT max(at) FROM address)) $$
--;
CREATE FUNCTION fn_keep_one_admin() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  IF current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'removing an admin needs read committed isolation';
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(
    'admin/' || OLD.tier || '/' || coalesce(OLD.company_id::text, OLD.group_id::text, ''), 0));
  IF NEW.status = 'anonymised' AND OLD.tier <> 'platform' THEN RETURN NULL; END IF;
  IF NOT EXISTS (SELECT 1 FROM public.users u WHERE u.tier = OLD.tier AND u.is_admin
      AND u.status = 'active' AND u.deleted_at IS NULL
      AND u.group_id IS NOT DISTINCT FROM OLD.group_id
      AND u.company_id IS NOT DISTINCT FROM OLD.company_id) THEN
    RAISE EXCEPTION 'at least one active admin must remain' USING ERRCODE = 'check_violation',
      CONSTRAINT = 'keep_one_admin';
  END IF;
  RETURN NULL;
END $$
"""
AUTH_FUNCTIONS = (
    "fn_auth_lookup(text, text, bytea)",
    "fn_auth_refresh_token(bytea)",
    "fn_auth_invite(bytea)",
    "fn_auth_session_state(uuid)",
    "fn_auth_user(uuid)",
    "fn_auth_own_secrets()",
    "fn_auth_use_recovery_code(bytea)",
    "fn_auth_record_failed_signin(text, text, bytea, inet)",
    "fn_auth_failed_signins(text, text, bytea, inet, timestamptz)",
    "fn_keep_one_admin()",
)

GUARDS = """
CREATE FUNCTION fn_user_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  self boolean := coalesce(NEW.id = app_user_id(), false);
  problem text;
BEGIN
  IF current_user NOT IN ('app_user', 'app_worker') THEN RETURN NEW; END IF;
  IF TG_OP = 'INSERT' THEN
    IF num_nonnulls(NEW.password_hash, NEW.totp_secret_enc, NEW.totp_last_step, NEW.first_signin_at) > 0
      THEN problem := 'a new user has no credentials'; END IF;
  ELSE
    -- Credentials: an admin can clear them, only the person can set them.
    IF OLD.status = 'anonymised' AND NEW.status <> 'anonymised'
      THEN problem := 'an anonymised person cannot come back';
    ELSIF NOT self AND (NEW.password_hash IS NOT NULL AND NEW.password_hash IS DISTINCT FROM OLD.password_hash
      OR NEW.totp_secret_enc IS NOT NULL AND NEW.totp_secret_enc IS DISTINCT FROM OLD.totp_secret_enc
      OR NEW.mfa_enabled AND NOT OLD.mfa_enabled
      OR NEW.password_changed_at IS DISTINCT FROM OLD.password_changed_at
      OR NEW.first_signin_at IS DISTINCT FROM OLD.first_signin_at
      OR OLD.status = 'invited' AND NEW.status = 'active'
      OR NEW.totp_last_step IS DISTINCT FROM OLD.totp_last_step AND NEW.totp_secret_enc IS NOT NULL)
      THEN problem := 'only the person can set their own credentials';
    ELSIF NEW.status <> 'anonymised' AND NEW.totp_secret_enc IS NOT NULL AND OLD.mfa_enabled
      AND (NEW.totp_secret_enc IS DISTINCT FROM OLD.totp_secret_enc OR NOT NEW.mfa_enabled
        OR coalesce(NEW.totp_last_step, -1) < coalesce(OLD.totp_last_step, -1))
      THEN problem := 'an enrolled authenticator can only be cleared';
    ELSIF OLD.first_signin_at IS NOT NULL AND NEW.first_signin_at IS DISTINCT FROM OLD.first_signin_at
      THEN problem := 'the first sign-in is recorded once';
    ELSIF NOT app_is_admin() AND (NEW.is_admin <> OLD.is_admin
      OR NEW.deleted_at IS DISTINCT FROM OLD.deleted_at
      OR (NEW.status <> OLD.status AND NEW.status <> 'anonymised'
        AND NOT (OLD.status = 'invited' AND NEW.status = 'active'))
      OR (OLD.mfa_enabled AND NOT NEW.mfa_enabled AND NEW.status <> 'anonymised')
      OR (OLD.first_signin_at IS NOT NULL AND NEW.status <> 'anonymised'
        AND (NEW.name_enc, NEW.email_enc, NEW.email_hmac, NEW.phone_enc)
          IS DISTINCT FROM (OLD.name_enc, OLD.email_enc, OLD.email_hmac, OLD.phone_enc)))
      THEN problem := 'an admin must make this change'; END IF;
  END IF;
  IF problem IS NOT NULL THEN
    RAISE EXCEPTION '%', problem USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$
--;
CREATE TRIGGER trg_guard BEFORE INSERT OR UPDATE ON users FOR EACH ROW EXECUTE FUNCTION fn_user_guard()
"""

PERMISSIONS = """(code, description) VALUES
  ('policies.view', 'View policies'),
  ('policies.edit', 'Create and edit policies'),
  ('premiums.record', 'Record premium payments'),
  ('documents.upload', 'Upload documents'),
  ('incidents.report', 'Report incidents at own plants'),
  ('incidents.review', 'Review incidents'),
  ('claims.work', 'Work on claim queries, documents and status'),
  ('claims.email', 'Send claim email to insurers and surveyors'),
  ('claims.approve_submission', 'Approve claim submissions'),
  ('claims.confirm_settlement', 'Confirm settlements'),
  ('data.upload', 'Upload ERP files'),
  ('reports.view', 'View dashboards and the folio register')"""


def _users() -> None:
    run(f"""
CREATE TABLE users ({BASE},
  tier text NOT NULL CHECK (tier IN ('platform','group','company')),
  group_id uuid REFERENCES groups(id), company_id uuid,
  is_admin boolean NOT NULL DEFAULT false,
  name_enc bytea NOT NULL, email_enc bytea, email_hmac bytea, phone_enc bytea,
  password_hash text, totp_secret_enc bytea, totp_last_step bigint,
  mfa_enabled boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'invited' CHECK (status IN ('invited','active','inactive','anonymised')),
  first_signin_at timestamptz, password_changed_at timestamptz,
  FOREIGN KEY (company_id, group_id) REFERENCES companies (id, group_id),
  UNIQUE (id, company_id),
  CONSTRAINT users_scope CHECK (CASE tier WHEN 'platform' THEN group_id IS NULL AND company_id IS NULL
    WHEN 'group' THEN group_id IS NOT NULL AND company_id IS NULL
    ELSE group_id IS NOT NULL AND company_id IS NOT NULL END),
  CONSTRAINT users_admin_tiers CHECK (tier = 'company' OR is_admin),
  CONSTRAINT users_mfa CHECK (NOT mfa_enabled OR totp_secret_enc IS NOT NULL),
  CONSTRAINT users_anonymised CHECK (CASE WHEN status = 'anonymised'
    THEN num_nonnulls(email_enc, email_hmac, phone_enc, password_hash, totp_secret_enc) = 0
    ELSE num_nulls(email_enc, email_hmac) = 0 END))
--;
CREATE UNIQUE INDEX uq_users_platform_email ON users (email_hmac)
  WHERE tier = 'platform' AND deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_users_group_email ON users (group_id, email_hmac)
  WHERE tier = 'group' AND deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_users_company_email ON users (company_id, email_hmac)
  WHERE tier = 'company' AND deleted_at IS NULL
--;
CREATE INDEX ix_users_company ON users (company_id, created_at DESC, id)
--;
CREATE INDEX ix_users_group ON users (group_id)
""")
    secure("users", touch=False)
    stamp("users")
    guard(
        "users",
        "scope",
        "(OLD.tier, OLD.group_id, OLD.company_id) IS DISTINCT FROM (NEW.tier, NEW.group_id, NEW.company_id)",
        "a user cannot move to another tier or company",
    )
    admin_scope = f"(app_is_admin() AND {user_scope(CAN_WRITE)})"
    policy("users", user_scope(CAN_READ), f"({admin_scope} OR id = app_user_id())")
    run(f"""
DROP POLICY p_insert ON users
--;
CREATE POLICY p_insert ON users FOR INSERT TO app_user, app_worker WITH CHECK {admin_scope}
""")
    run(GUARDS)
    hide_columns("users", "password_hash", "totp_secret_enc")
    definer_reads(
        "users",
        "id, tier, group_id, company_id, is_admin, status, email_hmac, password_hash, totp_secret_enc,"
        " deleted_at",
    )


def _personal(name: str, columns: str) -> None:
    """Rows belong to one person. No other user, admin or support session reads them."""
    run(
        f"CREATE TABLE {name} ({BASE}, user_id uuid NOT NULL REFERENCES users(id), {columns})\n--;\n"
        f"CREATE INDEX ix_{name}_user ON {name} (user_id, created_at DESC, id)"
    )
    secure(name, touch=False)
    stamp(name)
    policy(name, "user_id = app_user_id()", "user_id = app_user_id()")


def _tokens() -> None:
    _personal("recovery_codes", "code_hash bytea NOT NULL, used_at timestamptz")
    _personal(
        "refresh_tokens",
        """family_id uuid NOT NULL, token_hash bytea NOT NULL UNIQUE, expires_at timestamptz NOT NULL,
        used_at timestamptz, revoked_at timestamptz""",
    )
    run("CREATE INDEX ix_refresh_tokens_family ON refresh_tokens (family_id)")
    _personal(
        "notifications",
        "type text NOT NULL, title text NOT NULL, body text NOT NULL DEFAULT '', link text,"
        " read_at timestamptz",
    )
    run("""
CREATE INDEX ix_notifications_unread ON notifications (user_id) WHERE read_at IS NULL AND deleted_at IS NULL
--;
DROP POLICY p_insert ON notifications
""")
    # A session may notify the people it can manage, but still reads only its own notifications.
    run(f"""CREATE POLICY p_insert ON notifications FOR INSERT TO app_user, app_worker WITH CHECK (
      user_id = app_user_id() OR EXISTS (
        SELECT 1 FROM users u WHERE u.id = user_id AND {user_scope(CAN_WRITE, "u")}))""")  # noqa: S608  # nosec B608
    _personal(
        "user_preferences",
        """theme text NOT NULL DEFAULT 'system' CHECK (theme IN ('system','light','dark')),
        email_notifications boolean NOT NULL DEFAULT true, UNIQUE (user_id)""",
    )
    run(f"""
CREATE TABLE invites ({BASE}, user_id uuid NOT NULL REFERENCES users(id),
  purpose text NOT NULL DEFAULT 'invite' CHECK (purpose IN ('invite','password_reset')),
  token_hash bytea NOT NULL UNIQUE, expires_at timestamptz NOT NULL, used_at timestamptz,
  CHECK (expires_at <= created_at
    + CASE purpose WHEN 'invite' THEN interval '72 hours' ELSE interval '30 minutes' END))
--;
CREATE INDEX ix_invites_user ON invites (user_id)
--;
CREATE TABLE failed_signins (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), at timestamptz NOT NULL DEFAULT clock_timestamp(),
  tier text NOT NULL CHECK (tier IN ('platform','group','company')),
  group_id uuid REFERENCES groups(id), company_id uuid, email_hmac bytea NOT NULL, ip inet,
  FOREIGN KEY (company_id, group_id) REFERENCES companies (id, group_id))
--;
CREATE INDEX ix_failed_signins_account ON failed_signins (email_hmac, at DESC)
--;
CREATE INDEX ix_failed_signins_ip ON failed_signins (ip, at DESC)
--;
CREATE INDEX ix_failed_signins_company ON failed_signins (company_id, at DESC)
--;
CREATE INDEX ix_failed_signins_group ON failed_signins (group_id, at DESC)
""")
    secure("invites", touch=False)
    stamp("invites")
    guard(
        "invites",
        "fixed",
        "(OLD.user_id, OLD.purpose, OLD.token_hash) IS DISTINCT FROM"
        " (NEW.user_id, NEW.purpose, NEW.token_hash) OR NEW.expires_at > OLD.expires_at"
        " OR OLD.used_at IS NOT NULL"
        " OR (OLD.deleted_at IS NOT NULL AND NEW.deleted_at IS NULL)",
        "a link cannot be changed or used again",
    )
    read, write = (
        f"EXISTS (SELECT 1 FROM users u WHERE u.id = user_id AND {user_scope(c, 'u')})"  # noqa: S608  # nosec B608
        for c in (CAN_READ, CAN_WRITE)
    )
    policy("invites", read, f"((app_is_admin() AND {write}) OR user_id = app_user_id())")
    run(f"""
DROP POLICY p_insert ON invites
--;
CREATE POLICY p_insert ON invites FOR INSERT TO app_user, app_worker WITH CHECK (
  (app_is_admin() AND {write}) OR (user_id = app_user_id() AND purpose = 'password_reset'))
""")
    hide_columns("invites", "token_hash")
    hide_columns("refresh_tokens", "token_hash")
    hide_columns("recovery_codes", "code_hash")
    definer_reads("recovery_codes", "id, user_id, code_hash, used_at, deleted_at")
    run("""
GRANT UPDATE (used_at) ON recovery_codes TO app_definer
--;
CREATE POLICY p_definer_use ON recovery_codes FOR UPDATE TO app_definer USING (true) WITH CHECK (true)
""")
    definer_reads("invites", "id, purpose, user_id, token_hash, expires_at, used_at, deleted_at")
    definer_reads("refresh_tokens", "id, user_id, family_id, token_hash, expires_at, used_at, revoked_at")
    # Written only by fn_auth_record_failed_signin, so no application session can add or change rows.
    run("""
ALTER TABLE failed_signins ENABLE ROW LEVEL SECURITY
--;
ALTER TABLE failed_signins FORCE ROW LEVEL SECURITY
--;
GRANT SELECT ON failed_signins TO app_user, app_worker
--;
GRANT SELECT, INSERT ON failed_signins TO app_definer
--;
CREATE POLICY p_definer ON failed_signins TO app_definer USING (true) WITH CHECK (true)
""")
    run(f"""CREATE POLICY p_read ON failed_signins FOR SELECT TO app_user, app_worker USING (
      CASE WHEN company_id IS NOT NULL THEN {CAN_READ}
        WHEN group_id IS NOT NULL THEN app_tier() = 'group' AND group_id = app_group_id()
        ELSE app_tier() = 'platform' END)""")


def _plants() -> None:
    tenant_table(
        "plants",
        "erp_plant_code text NOT NULL, name text NOT NULL, address text, plant_head_user_id uuid",
        parent=True,
        refs={"plant_head_user_id": "users"},
        policies=(f"{CAN_READ} AND fn_plant_allowed(id)", f"{CAN_WRITE} AND fn_plant_allowed(id)"),
    )
    tenant_table(
        "storage_locations",
        "erp_code text NOT NULL, name text NOT NULL",
        plant="required",
        parent=True,
    )
    run("""
CREATE UNIQUE INDEX uq_plants_code ON plants (company_id, erp_plant_code) WHERE deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_storage_locations_code ON storage_locations (plant_id, erp_code)
  WHERE deleted_at IS NULL
""")


def _roles() -> None:
    admin = (CAN_READ, f"{CAN_WRITE} AND app_is_admin()")
    platform_table(
        "permissions", "code text NOT NULL UNIQUE, description text NOT NULL", seed=PERMISSIONS, fixed=True
    )
    tenant_table(
        "roles",
        "name text NOT NULL, plant_scoped boolean NOT NULL DEFAULT false",
        parent=True,
        policies=admin,
    )
    tenant_table(
        "role_permissions",
        "role_id uuid NOT NULL, permission_code text NOT NULL REFERENCES permissions (code)",
        refs={"role_id": "roles"},
        policies=admin,
    )
    tenant_table(
        "user_roles",
        "user_id uuid NOT NULL, role_id uuid NOT NULL",
        refs={"user_id": "users", "role_id": "roles"},
        policies=admin,
    )
    # A person always reads their own assignments: they are needed to build the plant restriction.
    tenant_table(
        "user_plants",
        "user_id uuid NOT NULL",
        plant="required",
        refs={"user_id": "users"},
        policies=(
            f"{CAN_READ} AND (fn_plant_allowed(plant_id) OR user_id = app_user_id())",
            f"{CAN_WRITE} AND app_is_admin() AND fn_plant_allowed(plant_id)",
        ),
    )
    tenant_table(
        "allowed_email_domains",
        """domain text NOT NULL CHECK (domain ~ '^([a-z0-9]([a-z0-9-]*[a-z0-9])?[.])+[a-z]{2,}$'),
        CONSTRAINT generic_domain CHECK (domain NOT IN ('gmail.com','googlemail.com','yahoo.com',
          'yahoo.co.in','yahoo.in','ymail.com','outlook.com','hotmail.com','live.com','msn.com',
          'rediffmail.com','rediff.com','icloud.com','me.com','aol.com','proton.me','protonmail.com',
          'zoho.com','zohomail.in','mail.com','gmx.com'))""",
        policies=(CAN_READ, f"{CAN_WRITE} AND app_is_admin()"),  # D-026
    )
    run("""
CREATE INDEX ix_role_permissions_code ON role_permissions (permission_code)
--;
CREATE UNIQUE INDEX uq_roles_name ON roles (company_id, lower(name)) WHERE deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_role_permissions ON role_permissions (role_id, permission_code)
  WHERE deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_user_roles ON user_roles (user_id, role_id) WHERE deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_user_plants ON user_plants (user_id, plant_id) WHERE deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_allowed_email_domains ON allowed_email_domains (company_id, domain)
  WHERE deleted_at IS NULL
""")


def _subscriptions() -> None:
    # The platform runs subscriptions without a support grant. A group may only ask for one.
    tenant_table(
        "subscriptions",
        """status text NOT NULL DEFAULT 'requested' CHECK (status IN ('requested','active','ended')),
        starts_on date, ends_on date, requested_by uuid, approved_by uuid,
        CHECK (ends_on > starts_on),
        CHECK (status = 'requested' OR num_nulls(starts_on, ends_on, approved_by) = 0)""",
        policies=(
            f"app_tier() = 'platform' OR {CAN_READ}",
            f"app_tier() = 'platform' OR (app_tier() = 'group' AND {CAN_WRITE}"
            " AND status = 'requested' AND approved_by IS NULL)",
        ),
    )
    actors("subscriptions", "requested_by", "approved_by")
    run("""
CREATE UNIQUE INDEX uq_subscriptions_request ON subscriptions (company_id)
  WHERE status = 'requested' AND deleted_at IS NULL
""")
    definer_reads("subscriptions", "company_id, status, starts_on, ends_on, deleted_at")


def upgrade() -> None:
    run(FUNCTIONS)
    _users()
    _tokens()
    _plants()
    _roles()
    _subscriptions()
    run(AUTH)
    definer(*AUTH_FUNCTIONS)
    run("""
CREATE TRIGGER trg_keep_one_admin AFTER UPDATE ON users FOR EACH ROW
  WHEN (OLD.is_admin AND OLD.status = 'active' AND OLD.deleted_at IS NULL
    AND NOT (NEW.is_admin AND NEW.status = 'active' AND NEW.deleted_at IS NULL))
  EXECUTE FUNCTION fn_keep_one_admin()
""")


def downgrade() -> None:
    drop("subscriptions", "allowed_email_domains", "user_plants", "user_roles", "role_permissions", "roles")
    drop("permissions", "storage_locations", "plants", "failed_signins", "invites", "user_preferences")
    drop("notifications", "refresh_tokens", "recovery_codes", "users")
    for f in (
        *AUTH_FUNCTIONS,
        "fn_user_guard()",
        "fn_plant_from_parent()",
        "fn_actor()",
        "fn_stamp()",
        "fn_refuse()",
    ):
        run(f"DROP FUNCTION {f}")
