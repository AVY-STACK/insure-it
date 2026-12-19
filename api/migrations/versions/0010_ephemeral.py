"""Sign-in back-off counters and idempotency keys.

rate_limit_counters(key, failures, last_failure_at)
    Written before anyone is signed in, so no application role touches the table. Only these functions do
    (owned by app_definer, executable by app_user and app_worker). Keys are HMACs: no address or e-mail.
      fn_rl_get(p_key) -> (failures, last_failure_at)
      fn_rl_record_failure(p_key, p_now, p_decay_seconds) -> (failures, last_failure_at), one atomic upsert
      fn_rl_reset(p_key)
idempotency_keys: one row per (user, Idempotency-Key), written in the endpoint's own transaction.
fn_purge_ephemeral(): removes counters older than a day and idempotency keys older than 24 hours.
    The only DELETE the application can reach; it cannot touch any other table.
"""

from migrations.helpers import BASE, definer, drop, policy, run, secure, stamp

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None

FUNCTIONS = """
CREATE FUNCTION fn_rl_get(p_key text) RETURNS TABLE (failures integer, last_failure_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT c.failures, c.last_failure_at FROM public.rate_limit_counters c WHERE c.key = p_key $$
--;
CREATE FUNCTION fn_rl_record_failure(p_key text, p_now timestamptz, p_decay_seconds integer)
RETURNS TABLE (failures integer, last_failure_at timestamptz)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  INSERT INTO public.rate_limit_counters AS c (key, failures, last_failure_at) VALUES (p_key, 1, p_now)
  ON CONFLICT (key) DO UPDATE SET
    failures = CASE WHEN c.last_failure_at < p_now - make_interval(secs => p_decay_seconds)
                    THEN 1 ELSE c.failures + 1 END,
    last_failure_at = p_now
  RETURNING c.failures, c.last_failure_at $$
--;
CREATE FUNCTION fn_rl_reset(p_key text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  UPDATE public.rate_limit_counters SET failures = 0 WHERE key = p_key $$
--;
CREATE FUNCTION fn_purge_ephemeral() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  DELETE FROM public.rate_limit_counters WHERE last_failure_at < clock_timestamp() - interval '1 day';
  DELETE FROM public.idempotency_keys WHERE created_at < clock_timestamp() - interval '24 hours' $$
"""
ALL = (
    "fn_rl_get(text)",
    "fn_rl_record_failure(text, timestamptz, integer)",
    "fn_rl_reset(text)",
    "fn_purge_ephemeral()",
)


def upgrade() -> None:
    run("""
CREATE TABLE rate_limit_counters (
  key text PRIMARY KEY, failures integer NOT NULL CHECK (failures >= 0), last_failure_at timestamptz NOT NULL)
--;
ALTER TABLE rate_limit_counters ENABLE ROW LEVEL SECURITY
--;
ALTER TABLE rate_limit_counters FORCE ROW LEVEL SECURITY
--;
GRANT SELECT, INSERT, UPDATE, DELETE ON rate_limit_counters TO app_definer
--;
CREATE POLICY p_definer ON rate_limit_counters TO app_definer USING (true) WITH CHECK (true)
""")
    run(f"""
CREATE TABLE idempotency_keys ({BASE}, user_id uuid NOT NULL REFERENCES users(id),
  key text NOT NULL CHECK (key ~ '^[A-Za-z0-9_-]{{8,64}}$'), fingerprint bytea NOT NULL,
  status_code integer, response jsonb, UNIQUE (user_id, key))
--;
CREATE INDEX ix_idempotency_keys_created ON idempotency_keys (created_at)
""")
    secure("idempotency_keys", touch=False)
    stamp("idempotency_keys")
    policy("idempotency_keys", "user_id = app_user_id()", "user_id = app_user_id()")
    run("GRANT SELECT, DELETE ON idempotency_keys TO app_definer")
    run("CREATE POLICY p_definer ON idempotency_keys FOR ALL TO app_definer USING (true) WITH CHECK (true)")
    run(FUNCTIONS)
    definer(*ALL)


def downgrade() -> None:
    for f in ALL:
        run(f"DROP FUNCTION {f}")
    drop("idempotency_keys", "rate_limit_counters")
