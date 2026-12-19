"""Incidents, claims and everything attached to them.

Every table carries plant_id, copied from its parent by a trigger, so plant limits reach all of them.
INC-YYYY-NNN and CLM-YYYY-NNN come from number_counters: one locked row per company, kind and year.
The year is the calendar year in India. A rolled-back insert may leave a gap; a number is never reused.
"""

from migrations.helpers import (
    TENANT_KEYS,
    actors,
    append_only,
    definer,
    drop,
    drop_functions,
    guard,
    run,
    same_plant_document,
    tenant_table,
)

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

STAGES = "'reported','insurer_notified','survey','documents','assessment','settlement','closed'"

NUMBERS = f"""
CREATE TABLE number_counters ({TENANT_KEYS},
  kind text NOT NULL CHECK (kind IN ('INC','CLM')), year integer NOT NULL,
  last_no integer NOT NULL CHECK (last_no > 0), PRIMARY KEY (company_id, kind, year),
  FOREIGN KEY (company_id, group_id) REFERENCES companies (id, group_id))
--;
ALTER TABLE number_counters ENABLE ROW LEVEL SECURITY
--;
ALTER TABLE number_counters FORCE ROW LEVEL SECURITY
--;
GRANT SELECT, INSERT, UPDATE ON number_counters TO app_definer
--;
CREATE POLICY p_definer ON number_counters TO app_definer USING (true) WITH CHECK (true)
--;
CREATE FUNCTION fn_assign_number() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  this_year integer := extract(year FROM clock_timestamp() AT TIME ZONE 'Asia/Kolkata');
  n integer;
  label text;
BEGIN
  INSERT INTO public.number_counters AS c (group_id, company_id, kind, year, last_no)
  VALUES (NEW.group_id, NEW.company_id, TG_ARGV[0], this_year, 1)
  ON CONFLICT (company_id, kind, year) DO UPDATE SET last_no = c.last_no + 1 RETURNING last_no INTO n;
  label := TG_ARGV[0] || '-' || this_year || '-' || lpad(n::text, greatest(3, length(n::text)), '0');
  IF TG_ARGV[0] = 'INC' THEN NEW.incident_no := label; ELSE NEW.claim_no := label; END IF;
  RETURN NEW;
END $$
--;
CREATE FUNCTION fn_assign_query_no() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE n integer;
BEGIN
  UPDATE claims SET query_count = query_count + 1 WHERE id = NEW.claim_id RETURNING query_count INTO n;
  IF n IS NULL THEN
    RAISE EXCEPTION 'the claim was not found' USING ERRCODE = 'insufficient_privilege';
  END IF;
  NEW.query_no := 'Q' || n;
  RETURN NEW;
END $$
"""  # noqa: S608  # nosec B608


# The person who sets the pack hash is its preparer. Setting it again voids the approval, so the same
# person can never prepare and approve, whatever the order or the columns sent.
PACK = """
CREATE FUNCTION fn_claim_pack() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE me uuid := app_user_id();
BEGIN
  IF TG_OP = 'INSERT' THEN
    IF num_nonnulls(NEW.submission_pack_sha256, NEW.submission_prepared_by,
        NEW.submission_approved_by, NEW.submission_approved_at) > 0 THEN
      RAISE EXCEPTION 'a new claim has no submission pack' USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
  END IF;
  IF (NEW.submission_pack_sha256, NEW.submission_prepared_by, NEW.submission_approved_by,
      NEW.submission_approved_at) IS NOT DISTINCT FROM (OLD.submission_pack_sha256,
      OLD.submission_prepared_by, OLD.submission_approved_by, OLD.submission_approved_at) THEN
    RETURN NEW;
  END IF;
  IF me IS NULL THEN
    RAISE EXCEPTION 'only a signed-in person can prepare or approve a pack'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF NEW.submission_pack_sha256 IS DISTINCT FROM OLD.submission_pack_sha256 THEN
    IF NEW.submission_approved_by IS NOT NULL
        AND NEW.submission_approved_by IS DISTINCT FROM OLD.submission_approved_by THEN
      RAISE EXCEPTION 'a pack cannot be prepared and approved at once'
        USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.submission_prepared_by := CASE WHEN NEW.submission_pack_sha256 IS NOT NULL THEN me END;
    NEW.submission_approved_by := NULL;
    NEW.submission_approved_at := NULL;
    RETURN NEW;
  END IF;
  IF NEW.submission_prepared_by IS DISTINCT FROM OLD.submission_prepared_by THEN
    RAISE EXCEPTION 'the preparer changes only with the pack' USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF NEW.submission_approved_by IS NULL THEN
    NEW.submission_approved_at := NULL;
  ELSIF NEW.submission_approved_by IS DISTINCT FROM OLD.submission_approved_by THEN
    IF NEW.submission_approved_by <> me THEN
      RAISE EXCEPTION 'approve as yourself' USING ERRCODE = 'insufficient_privilege';
    END IF;
    NEW.submission_approved_at := now();
  ELSE
    NEW.submission_approved_at := OLD.submission_approved_at;
  END IF;
  RETURN NEW;
END $$
--;
CREATE TRIGGER trg_pack BEFORE INSERT OR UPDATE ON claims FOR EACH ROW EXECUTE FUNCTION fn_claim_pack()
"""


def _numbered(table: str, kind: str, column: str) -> None:
    run(
        f"CREATE TRIGGER trg_assign BEFORE INSERT ON {table} FOR EACH ROW"
        f" EXECUTE FUNCTION fn_assign_number('{kind}')\n--;\n"
        f"CREATE UNIQUE INDEX uq_{table}_no ON {table} (company_id, {column})"
    )
    guard(table, "number", f"OLD.{column} <> NEW.{column}", "a reference number cannot change")


def _incidents() -> None:
    tenant_table(
        "incidents",
        """incident_no text NOT NULL, storage_location_id uuid, occurred_at timestamptz NOT NULL,
        type text NOT NULL CHECK (type IN ('fire','water','theft','collapse','other')),
        description_enc bytea NOT NULL, reported_by uuid,
        status text NOT NULL DEFAULT 'reported'
          CHECK (status IN ('reported','under_review','claim_opened','closed_no_claim')),
        close_reason text, beam_ref text, CHECK (status <> 'closed_no_claim' OR close_reason IS NOT NULL)""",
        plant="required",
        parent=True,
        plant_refs={"storage_location_id": "storage_locations"},
    )
    actors("incidents", "reported_by")
    _numbered("incidents", "INC", "incident_no")
    tenant_table(
        "incident_policies",
        """incident_id uuid NOT NULL, policy_id uuid NOT NULL,
        source text NOT NULL DEFAULT 'suggested' CHECK (source IN ('suggested','confirmed'))""",
        plant="required",
        refs={"policy_id": "policies"},
        plant_refs={"incident_id": "incidents"},
        plant_from="incident_id",
    )
    run("""
CREATE UNIQUE INDEX uq_incident_policies ON incident_policies (incident_id, policy_id)
  WHERE deleted_at IS NULL
""")
    tenant_table(
        "incident_snapshots",
        """incident_id uuid NOT NULL, feed text NOT NULL CHECK (feed IN ('org','assets','inventory')),
        as_on_date date, source_sync_run_id uuid, data jsonb,
        fresh_upload_requested boolean NOT NULL DEFAULT false, fresh_upload_received_at timestamptz,
        CHECK ((data IS NULL) = (as_on_date IS NULL))""",
        plant="required",
        refs={"source_sync_run_id": "sync_runs"},
        plant_refs={"incident_id": "incidents"},
        plant_from="incident_id",
    )
    run("""
CREATE UNIQUE INDEX uq_incident_snapshots ON incident_snapshots (incident_id, feed, as_on_date)
  NULLS NOT DISTINCT WHERE deleted_at IS NULL
""")
    guard(
        "incident_snapshots",
        "frozen",
        "(OLD.incident_id, OLD.feed, OLD.as_on_date, OLD.source_sync_run_id, OLD.data) IS DISTINCT FROM"
        " (NEW.incident_id, NEW.feed, NEW.as_on_date, NEW.source_sync_run_id, NEW.data)",
        "a snapshot is frozen: add a new one",
    )


def _claims() -> None:
    tenant_table(
        "claims",
        f"""claim_no text NOT NULL, incident_id uuid NOT NULL, policy_id uuid NOT NULL,
        insurer_claim_no text, email_token text NOT NULL UNIQUE DEFAULT
          replace(gen_random_uuid()::text, '-', '') || left(gen_random_uuid()::text, 8),
        stage text NOT NULL DEFAULT 'reported' CHECK (stage IN ({STAGES})),
        close_outcome text CHECK (close_outcome IN ('settled','rejected','withdrawn')),
        side text NOT NULL DEFAULT 'none' CHECK (side IN ('with_us','with_insurer','none')),
        amount_claimed numeric(18,2) CHECK (amount_claimed >= 0),
        amount_assessed numeric(18,2) CHECK (amount_assessed >= 0),
        amount_settled numeric(18,2) CHECK (amount_settled >= 0),
        submission_prepared_by uuid, submission_approved_by uuid, submission_approved_at timestamptz,
        submission_pack_sha256 bytea, query_count integer NOT NULL DEFAULT 0,
        UNIQUE (id, incident_id),
        CHECK ((stage = 'closed') = (close_outcome IS NOT NULL)),
        CONSTRAINT claims_two_people CHECK (submission_approved_by IS NULL
          OR (submission_prepared_by IS NOT NULL AND submission_prepared_by <> submission_approved_by)),
        CHECK (num_nonnulls(submission_approved_by, submission_approved_at) <> 1),
        CHECK (submission_approved_by IS NULL OR submission_pack_sha256 IS NOT NULL)""",
        plant="required",
        parent=True,
        refs={"policy_id": "policies"},
        plant_refs={"incident_id": "incidents"},
        plant_from="incident_id",
    )
    actors("claims", "submission_prepared_by", "submission_approved_by")
    run(PACK)
    _numbered("claims", "CLM", "claim_no")
    guard("claims", "token", "OLD.email_token <> NEW.email_token", "the claim address cannot change")
    run("""
CREATE UNIQUE INDEX uq_claims_policy ON claims (incident_id, policy_id) WHERE deleted_at IS NULL
--;
CREATE INDEX ix_claims_open ON claims (company_id, stage) WHERE stage <> 'closed' AND deleted_at IS NULL
""")


def _child(name: str, columns: str, refs: dict[str, str] | None = None, *, parent: bool = False) -> None:
    """A record on a claim. The plant comes from the claim."""
    tenant_table(
        name,
        f"claim_id uuid NOT NULL, {columns}",
        plant="required",
        parent=parent,
        refs=refs,
        plant_refs={"claim_id": "claims"},
        plant_from="claim_id",
    )


def _claim_children() -> None:
    _child(
        "claim_contacts",
        """role text NOT NULL CHECK (role IN ('insurer','surveyor','broker')),
        name_enc bytea NOT NULL, email_enc bytea, phone_enc bytea, anonymised_at timestamptz,
        CHECK (anonymised_at IS NULL OR num_nonnulls(email_enc, phone_enc) = 0)""",
    )
    _child(
        "claim_status_history",
        f"""from_stage text CHECK (from_stage IN ({STAGES})), to_stage text NOT NULL
          CHECK (to_stage IN ({STAGES})), changed_by uuid,
        changed_at timestamptz NOT NULL DEFAULT now(), note text""",
    )
    actors("claim_status_history", "changed_by")
    append_only("claim_status_history")
    # A deadline starts with the incident, one per suggested policy; the claim is filled in when opened.
    tenant_table(
        "claim_deadlines",
        """incident_id uuid NOT NULL, policy_id uuid NOT NULL, claim_id uuid,
        type text NOT NULL CHECK (type IN ('intimation','documents','survey')),
        due_at timestamptz NOT NULL, met_at timestamptz,
        reminder_level smallint NOT NULL DEFAULT 0 CHECK (reminder_level BETWEEN 0 AND 3),
        CHECK (claim_id IS NOT NULL OR type = 'intimation'),
        FOREIGN KEY (claim_id, incident_id) REFERENCES claims (id, incident_id)""",
        plant="required",
        refs={"policy_id": "policies"},
        plant_refs={"incident_id": "incidents", "claim_id": "claims"},
        plant_from="incident_id",
    )
    run("""
CREATE UNIQUE INDEX uq_claim_deadlines ON claim_deadlines (incident_id, policy_id, type)
  WHERE deleted_at IS NULL
--;
CREATE INDEX ix_claim_deadlines_due ON claim_deadlines (company_id, due_at)
  WHERE met_at IS NULL AND deleted_at IS NULL
""")
    _child(
        "claim_documents",
        """checklist_item_id uuid REFERENCES checklist_items (id), document_id uuid NOT NULL,
        version integer NOT NULL DEFAULT 1 CHECK (version > 0), UNIQUE (id, claim_id)""",
        {"document_id": "documents"},
    )
    same_plant_document("claim_documents")
    run("CREATE INDEX ix_claim_documents_item ON claim_documents (checklist_item_id)")
    _child(
        "queries",
        """query_no text NOT NULL,
        raised_by_party text NOT NULL CHECK (raised_by_party IN ('insurer','surveyor')),
        raised_on date NOT NULL, description text NOT NULL, due_on date, owner_user_id uuid,
        status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')), closed_on date,
        UNIQUE (claim_id, query_no), UNIQUE (id, claim_id),
        CHECK ((status = 'closed') = (closed_on IS NOT NULL)), CHECK (closed_on >= raised_on)""",
        {"owner_user_id": "users"},
    )
    run("""
CREATE TRIGGER trg_query_no BEFORE INSERT ON queries FOR EACH ROW EXECUTE FUNCTION fn_assign_query_no()
""")
    guard("queries", "number", "OLD.query_no <> NEW.query_no", "a reference number cannot change")
    _child(
        "query_documents",
        """query_id uuid NOT NULL, claim_document_id uuid NOT NULL,
        FOREIGN KEY (query_id, claim_id) REFERENCES queries (id, claim_id),
        FOREIGN KEY (claim_document_id, claim_id) REFERENCES claim_documents (id, claim_id)""",
    )
    run("""
CREATE UNIQUE INDEX uq_query_documents ON query_documents (query_id, claim_document_id)
  WHERE deleted_at IS NULL
--;
CREATE INDEX ix_query_documents_document ON query_documents (claim_document_id)
""")
    _child(
        "settlements",
        """amount numeric(18,2) NOT NULL CHECK (amount > 0), settled_on date NOT NULL, payment_ref text,
        confirmed_by uuid""",
    )
    actors("settlements", "confirmed_by")


def upgrade() -> None:
    run(NUMBERS)
    definer("fn_assign_number()", execute_to="app_owner")
    _incidents()
    _claims()
    _claim_children()


def downgrade() -> None:
    drop("settlements", "query_documents", "queries", "claim_documents", "claim_deadlines")
    drop("claim_status_history", "claim_contacts", "claims", "incident_snapshots", "incident_policies")
    drop("incidents", "number_counters")
    drop_functions("fn_claim_pack()", "fn_assign_query_no()", "fn_assign_number()")
