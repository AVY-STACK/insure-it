"""Reminders, generated PDFs and consent records."""

from migrations.helpers import (
    BASE,
    CAN_READ,
    CAN_WRITE,
    UNRESTRICTED,
    actors,
    drop,
    policy,
    run,
    same_plant_document,
    secure,
    stamp,
    tenant_table,
    user_scope,
)

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

CONSENT_GUARD = """
CREATE FUNCTION fn_consent_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE keep text[] := '{withdrawn_at,withdrawn_by,withdrawal_reason,updated_at,updated_by}';
BEGIN
  IF TG_OP = 'UPDATE' THEN
    IF OLD.withdrawn_at IS NOT NULL OR (to_jsonb(NEW) - keep) <> (to_jsonb(OLD) - keep) THEN
      RAISE EXCEPTION 'a consent record can only be withdrawn, once';
    END IF;
    RETURN NEW;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM consent_notices n WHERE n.purpose = NEW.purpose
      AND n.version = NEW.notice_version AND n.deleted_at IS NULL
      AND n.effective_from <= (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date) THEN
    RAISE EXCEPTION 'the consent notice is not published' USING ERRCODE = 'check_violation',
      CONSTRAINT = 'consent_notice_published';
  END IF;
  IF NOT (CASE NEW.person_type
    WHEN 'user' THEN EXISTS (SELECT 1 FROM users u WHERE u.id = NEW.person_id AND u.tier = NEW.tier
      AND u.group_id IS NOT DISTINCT FROM NEW.group_id AND u.company_id IS NOT DISTINCT FROM NEW.company_id)
    ELSE EXISTS (SELECT 1 FROM claim_contacts c WHERE c.id = NEW.person_id
      AND c.company_id = NEW.company_id) END) THEN
    RAISE EXCEPTION 'the person was not found in this scope' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$
--;
CREATE TRIGGER trg_guard BEFORE INSERT OR UPDATE ON consent_records
  FOR EACH ROW EXECUTE FUNCTION fn_consent_guard()
"""


def _ref_trigger(table: str, kind: str, ident: str) -> None:
    run(
        f"CREATE TRIGGER trg_ref BEFORE INSERT OR UPDATE OF {kind}, {ident}, plant_id ON {table}"
        f" FOR EACH ROW EXECUTE FUNCTION fn_check_ref('{kind}', '{ident}')"
    )


def upgrade() -> None:
    tenant_table(
        "reminders",
        """type text NOT NULL
          CHECK (type IN ('renewal','premium','document_expiry','claim_deadline','upload_due')),
        target_type text NOT NULL CHECK (target_type IN ('policy','premium_instalment','document',
          'claim_deadline','erp_connection','incident_snapshot','company')),
        target_id uuid NOT NULL, user_id uuid NOT NULL, due_date date NOT NULL,
        lead_days integer CHECK (lead_days >= 0),
        channel text NOT NULL CHECK (channel IN ('email','in_app')),
        sent_at timestamptz, done_at timestamptz""",
        plant="optional",
        refs={"user_id": "users"},
        policies=(
            f"{CAN_READ} AND (fn_plant_allowed(plant_id) OR user_id = app_user_id())",
            f"{CAN_WRITE} AND (fn_plant_allowed(plant_id) OR user_id = app_user_id())",
        ),
    )
    _ref_trigger("reminders", "target_type", "target_id")
    run("""
CREATE UNIQUE INDEX uq_reminders
  ON reminders (target_id, type, due_date, lead_days, channel, user_id) NULLS NOT DISTINCT
  WHERE deleted_at IS NULL
--;
CREATE INDEX ix_reminders_due ON reminders (company_id, due_date) WHERE done_at IS NULL AND deleted_at IS NULL
""")
    tenant_table(
        "generated_pdfs",
        """type text NOT NULL CHECK (type IN ('intimation_of_loss','claim_cover_letter','stock_declaration',
          'endorsement_request','folio_register','claim_template')),
        entity_type text NOT NULL CHECK (entity_type IN ('policy','claim','incident','company')),
        entity_id uuid NOT NULL, filters jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(filters) = 'object'),
        generated_by uuid, document_id uuid NOT NULL""",
        plant="optional",
        refs={"document_id": "documents"},
    )
    actors("generated_pdfs", "generated_by")
    _ref_trigger("generated_pdfs", "entity_type", "entity_id")
    same_plant_document("generated_pdfs")
    run("CREATE INDEX ix_generated_pdfs_entity ON generated_pdfs (entity_type, entity_id)")
    # Consent covers users of every tier, so company_id may be empty, as it is on users.
    run(f"""
CREATE TABLE consent_records ({BASE},
  tier text NOT NULL CHECK (tier IN ('platform','group','company')),
  group_id uuid REFERENCES groups (id), company_id uuid,
  person_type text NOT NULL CHECK (person_type IN ('user','claim_contact')), person_id uuid NOT NULL,
  purpose text NOT NULL, notice_version integer NOT NULL,
  given_by uuid NOT NULL, given_at timestamptz NOT NULL DEFAULT now(),
  record_type text NOT NULL CHECK (record_type IN ('users','claim_contacts')), record_id uuid NOT NULL,
  withdrawn_at timestamptz, withdrawn_by uuid, withdrawal_reason text,
  FOREIGN KEY (company_id, group_id) REFERENCES companies (id, group_id),
  FOREIGN KEY (purpose, notice_version) REFERENCES consent_notices (purpose, version),
  CHECK (CASE tier WHEN 'platform' THEN num_nonnulls(group_id, company_id) = 0
    WHEN 'group' THEN group_id IS NOT NULL AND company_id IS NULL
    ELSE num_nulls(group_id, company_id) = 0 END),
  CHECK (person_type = 'user' OR tier = 'company'),
  -- A person's data is on their own row, so that row is the record the consent is about.
  CONSTRAINT consent_is_about_the_person CHECK (record_id = person_id
    AND record_type = CASE person_type WHEN 'user' THEN 'users' ELSE 'claim_contacts' END),
  CHECK (withdrawn_at IS NOT NULL OR num_nonnulls(withdrawn_by, withdrawal_reason) = 0))
--;
CREATE INDEX ix_consent_records_company ON consent_records (company_id, created_at DESC, id)
--;
CREATE INDEX ix_consent_records_group ON consent_records (group_id)
--;
CREATE INDEX ix_consent_records_person ON consent_records (person_id, purpose)
--;
CREATE INDEX ix_consent_records_notice ON consent_records (purpose, notice_version)
""")
    secure("consent_records", touch=False)
    stamp("consent_records")
    own = f"({UNRESTRICTED} OR person_id = app_user_id())"
    policy(
        "consent_records",
        f"{user_scope(CAN_READ, 'consent_records')} AND {own}",
        f"{user_scope(CAN_WRITE, 'consent_records')} AND {own}",
    )
    actors("consent_records", "given_by", "withdrawn_by")
    run(CONSENT_GUARD)


def downgrade() -> None:
    drop("consent_records", "generated_pdfs", "reminders")
    run("DROP FUNCTION fn_consent_guard()")
