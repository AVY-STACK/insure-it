"""Claim email, connected mailboxes and secure links.

Two lookups run before a tenant context exists:

  fn_link_lookup(p_token_hash bytea)                         app_user and app_worker
      -> (link_id uuid, purpose text, claim_id uuid, group_id uuid, company_id uuid, plant_id uuid,
          expires_at timestamptz, revoked_at timestamptz, otp_attempts smallint)
  fn_claim_by_email_token(p_token text)                      app_worker only
      -> (claim_id uuid, group_id uuid, company_id uuid, plant_id uuid)

token_hash and otp_hash cannot be selected by any application role. The code is checked by

  fn_link_use_code(p_token_hash bytea, p_otp_hash bytea) -> boolean      app_user and app_worker
      Counts the try first, so parallel guesses cannot pass the limit of five wrong tries per link.
      A right code works once.

Addresses and subjects can name people, so they are encrypted. Bodies are in S3.
"""

from migrations.helpers import (
    CAN_READ,
    CAN_WRITE,
    actors,
    append_only,
    definer,
    definer_reads,
    drop,
    guard,
    hide_columns,
    run,
    same_plant_document,
    tenant_table,
)

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

LOOKUPS = """
CREATE FUNCTION fn_link_lookup(p_token_hash bytea)
RETURNS TABLE (link_id uuid, purpose text, claim_id uuid, group_id uuid, company_id uuid, plant_id uuid,
  expires_at timestamptz, revoked_at timestamptz, otp_attempts smallint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT l.id, l.purpose, l.claim_id, l.group_id, l.company_id, l.plant_id, l.expires_at, l.revoked_at,
    l.otp_attempts FROM public.secure_links l WHERE l.token_hash = p_token_hash AND l.deleted_at IS NULL $$
--;
CREATE FUNCTION fn_claim_by_email_token(p_token text)
RETURNS TABLE (claim_id uuid, group_id uuid, company_id uuid, plant_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  SELECT c.id, c.group_id, c.company_id, c.plant_id FROM public.claims c
  WHERE c.email_token = p_token AND c.deleted_at IS NULL $$
--;
CREATE FUNCTION fn_link_use_code(p_token_hash bytea, p_otp_hash bytea) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE link public.secure_links;
BEGIN
  SELECT * INTO link FROM public.secure_links WHERE token_hash = p_token_hash AND deleted_at IS NULL
    AND revoked_at IS NULL AND expires_at > clock_timestamp() AND otp_attempts < 5 FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  IF link.otp_hash = p_otp_hash AND link.otp_expires_at > clock_timestamp() THEN
    UPDATE public.secure_links SET otp_hash = NULL, otp_expires_at = NULL WHERE id = link.id;
    RETURN true;
  END IF;
  UPDATE public.secure_links SET otp_attempts = otp_attempts + 1 WHERE id = link.id;
  RETURN false;
END $$
"""


def upgrade() -> None:
    claim = {"claim_id": "claims"}
    tenant_table(
        "email_connections",
        """provider text NOT NULL DEFAULT 'insure_it'
          CHECK (provider IN ('insure_it','google','microsoft365','smtp_imap')),
        sending_address text, secret_ref text,
        status text NOT NULL DEFAULT 'pending'
          CHECK (status IN ('pending','connected','error','disconnected')),
        connected_by uuid, connected_at timestamptz,
        CHECK (provider = 'insure_it' OR status <> 'connected' OR num_nulls(sending_address, secret_ref) = 0),
        CHECK (status <> 'disconnected' OR secret_ref IS NULL)""",
        policies=(CAN_READ, f"{CAN_WRITE} AND app_is_admin()"),  # D-026
    )
    actors("email_connections", "connected_by")
    run("""
CREATE UNIQUE INDEX uq_email_connections ON email_connections (company_id)
  WHERE status <> 'disconnected' AND deleted_at IS NULL
""")
    tenant_table(
        "email_messages",
        """claim_id uuid NOT NULL, query_id uuid, direction text NOT NULL CHECK (direction IN ('in','out')),
        provider text NOT NULL CHECK (provider IN ('insure_it','google','microsoft365','smtp_imap')),
        from_enc bytea NOT NULL, to_enc bytea NOT NULL, cc_enc bytea, subject_enc bytea,
        body_s3_key text CHECK (starts_with(body_s3_key, 'g/' || group_id || '/c/' || company_id || '/')),
        message_id text, in_reply_to text, sent_at timestamptz, received_at timestamptz,
        status text NOT NULL CHECK (status IN ('queued','sent','failed','bounced','received')),
        CHECK ((direction = 'in') = (status = 'received')),
        FOREIGN KEY (query_id, claim_id) REFERENCES queries (id, claim_id)""",
        plant="required",
        parent=True,
        plant_refs=claim,
        plant_from="claim_id",
    )
    run("""
CREATE INDEX ix_email_messages_query ON email_messages (query_id)
--;
CREATE UNIQUE INDEX uq_email_messages_message_id ON email_messages (company_id, message_id)
""")
    tenant_table(
        "email_attachments",
        "email_message_id uuid NOT NULL, document_id uuid NOT NULL",
        plant="required",
        refs={"document_id": "documents"},
        plant_refs={"email_message_id": "email_messages"},
        plant_from="email_message_id",
    )
    tenant_table(
        "secure_links",
        """claim_id uuid NOT NULL, token_hash bytea NOT NULL UNIQUE,
        purpose text NOT NULL CHECK (purpose IN ('download','surveyor_upload')),
        recipient_email_enc bytea NOT NULL, expires_at timestamptz NOT NULL, otp_hash bytea,
        otp_expires_at timestamptz, otp_sends smallint NOT NULL DEFAULT 0 CHECK (otp_sends BETWEEN 0 AND 5),
        otp_attempts smallint NOT NULL DEFAULT 0 CHECK (otp_attempts BETWEEN 0 AND 5),
        revoked_at timestamptz, CHECK (expires_at <= created_at + interval '7 days')""",
        plant="required",
        parent=True,
        plant_refs=claim,
        plant_from="claim_id",
    )
    guard(
        "secure_links",
        "fixed",
        "(OLD.claim_id, OLD.token_hash, OLD.purpose, OLD.recipient_email_enc) IS DISTINCT FROM"
        " (NEW.claim_id, NEW.token_hash, NEW.purpose, NEW.recipient_email_enc)"
        " OR NEW.expires_at > OLD.expires_at OR NEW.otp_attempts < OLD.otp_attempts"
        " OR NEW.otp_sends < OLD.otp_sends"
        " OR (OLD.revoked_at IS NOT NULL AND NEW.revoked_at IS NULL)",
        "a secure link cannot be redirected, extended or reset",
    )
    tenant_table(
        "secure_link_documents",
        "secure_link_id uuid NOT NULL, document_id uuid NOT NULL",
        plant="required",
        refs={"document_id": "documents"},
        plant_refs={"secure_link_id": "secure_links"},
        plant_from="secure_link_id",
    )
    tenant_table(
        "link_access_log",
        """secure_link_id uuid NOT NULL, document_id uuid, ip inet,
        event text NOT NULL CHECK (event IN ('opened','code_sent','code_failed','code_accepted',
          'downloaded','uploaded','refused','revoked')),
        at timestamptz NOT NULL DEFAULT clock_timestamp()""",
        plant="required",
        refs={"document_id": "documents"},
        plant_refs={"secure_link_id": "secure_links"},
        plant_from="secure_link_id",
    )
    append_only("link_access_log")
    run("""
CREATE UNIQUE INDEX uq_email_attachments ON email_attachments (email_message_id, document_id)
  WHERE deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_secure_link_documents ON secure_link_documents (secure_link_id, document_id)
  WHERE deleted_at IS NULL
""")
    definer_reads("claims", "id, group_id, company_id, plant_id, email_token, deleted_at")
    hide_columns("secure_links", "token_hash", "otp_hash")
    run("""
GRANT SELECT, UPDATE (otp_hash, otp_expires_at, otp_attempts) ON secure_links TO app_definer
--;
CREATE POLICY p_definer ON secure_links TO app_definer USING (true) WITH CHECK (true)
""")
    for table in ("email_attachments", "secure_link_documents", "link_access_log"):
        same_plant_document(table)
    run(LOOKUPS)
    definer("fn_link_lookup(bytea)", "fn_link_use_code(bytea, bytea)")
    definer("fn_claim_by_email_token(text)", execute_to="app_worker")


def downgrade() -> None:
    run("""
DROP FUNCTION fn_claim_by_email_token(text)
--;
DROP FUNCTION fn_link_use_code(bytea, bytea)
--;
DROP FUNCTION fn_link_lookup(bytea)
--;
DROP POLICY p_definer ON claims
--;
REVOKE ALL ON claims FROM app_definer
""")
    drop("link_access_log", "secure_link_documents", "secure_links", "email_attachments", "email_messages")
    drop("email_connections")
