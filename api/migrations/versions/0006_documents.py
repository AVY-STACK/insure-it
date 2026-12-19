"""Documents and the template library.

documents.owner_type and owner_id name the record a file belongs to. A trigger checks that the owner
is in the same company and visible to the caller, and copies its plant. Incident photos are documents
with owner_type 'incident'; filled-in template submissions use owner_type 'template'.

Submitter anonymity: template_versions is the shared table and holds nothing about the submitter.
Its file is a copy under shared/templates/, because a company key would name the company; its file name
is fixed by a constraint, and the review note stays on the private table.
template_submissions is the private table, read by the submitting company and the platform only.
"""

from migrations.helpers import (
    CAN_READ,
    CAN_WRITE,
    actors,
    definer,
    definer_reads,
    drop,
    drop_functions,
    platform_table,
    run,
    tenant_table,
    via_policy,
)

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

FILE = """s3_key text NOT NULL UNIQUE, mime text NOT NULL,
  size_bytes bigint NOT NULL CHECK (size_bytes BETWEEN 1 AND 26214400), sha256 bytea,
  scan_status text NOT NULL DEFAULT 'pending'
    CHECK (scan_status IN ('pending','clean','infected','rejected')),
  CHECK (scan_status <> 'clean' OR sha256 IS NOT NULL)"""

FUNCTIONS = """
CREATE FUNCTION fn_check_ref() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  row_json jsonb := to_jsonb(NEW);
  ref_type text := row_json ->> TG_ARGV[0];
  ref_id uuid := (row_json ->> TG_ARGV[1])::uuid;
  tbl text := CASE ref_type
    WHEN 'policy' THEN 'policies' WHEN 'premium_instalment' THEN 'premium_instalments'
    WHEN 'claim' THEN 'claims' WHEN 'incident' THEN 'incidents' WHEN 'sync_run' THEN 'sync_runs'
    WHEN 'document' THEN 'documents' WHEN 'claim_deadline' THEN 'claim_deadlines'
    WHEN 'erp_connection' THEN 'erp_connections' WHEN 'incident_snapshot' THEN 'incident_snapshots' END;
  found_id uuid;
  parent_plant uuid;
BEGIN
  IF ref_type = 'company' THEN
    SELECT NEW.company_id INTO found_id WHERE ref_id = NEW.company_id;
  ELSIF ref_type = 'template' THEN
    SELECT id INTO found_id FROM public.templates WHERE id = ref_id;
  ELSIF ref_type IN ('policy','premium_instalment') THEN
    EXECUTE format('SELECT id FROM public.%I WHERE id = $1 AND company_id = $2', tbl)
      INTO found_id USING ref_id, NEW.company_id;
  ELSE
    EXECUTE format('SELECT id, plant_id FROM public.%I WHERE id = $1 AND company_id = $2', tbl)
      INTO found_id, parent_plant USING ref_id, NEW.company_id;
    NEW.plant_id := parent_plant;
  END IF;
  IF found_id IS NULL THEN
    RAISE EXCEPTION 'the % was not found in this company', ref_type USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$
--;
CREATE FUNCTION fn_document_plant() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM documents d WHERE d.id = NEW.document_id AND d.company_id = NEW.company_id
      AND (d.plant_id IS NULL OR d.plant_id = NEW.plant_id)) THEN
    RAISE EXCEPTION 'the document belongs to another plant' USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$
--;
CREATE FUNCTION fn_document_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF current_user <> 'app_user' THEN RETURN NEW; END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.scan_status = 'pending' OR NEW.source = 'generated' THEN RETURN NEW; END IF;
  ELSIF NEW.scan_status = OLD.scan_status AND NEW.source = OLD.source
    AND (OLD.scan_status = 'pending' OR (NEW.s3_key, NEW.sha256, NEW.mime, NEW.size_bytes)
      IS NOT DISTINCT FROM (OLD.s3_key, OLD.sha256, OLD.mime, OLD.size_bytes)) THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'only the scanning worker can set the scan result'
    USING ERRCODE = 'insufficient_privilege';
END $$
"""


def _documents() -> None:
    plant = (
        "(fn_plant_allowed(plant_id) OR (plant_id IS NULL AND (owner_type = 'template'"
        " OR (owner_type = 'policy' AND EXISTS (SELECT 1 FROM policies p WHERE p.id = owner_id)))))"
    )
    # Template submissions are for the submitting company and the platform, not the group.
    private = "(owner_type <> 'template' OR app_tier() <> 'group')"
    tenant_table(
        "documents",
        f"""owner_type text NOT NULL
          CHECK (owner_type IN ('policy','claim','company','incident','template','sync_run')),
        owner_id uuid NOT NULL, category_id uuid, file_name text NOT NULL, {FILE},
        source text NOT NULL DEFAULT 'upload' CHECK (source IN ('upload','generated','email')),
        version integer NOT NULL DEFAULT 1 CHECK (version > 0), replaces_document_id uuid,
        expiry_date date, uploaded_by uuid,
        CONSTRAINT documents_key CHECK (
          starts_with(s3_key, 'g/' || group_id || '/c/' || company_id || '/') OR (scan_status <> 'clean'
          AND starts_with(s3_key, 'quarantine/g/' || group_id || '/c/' || company_id || '/')))""",
        plant="optional",
        parent=True,
        refs={"replaces_document_id": "documents"},
        shared={"category_id": "document_categories"},
        policies=(
            f"(({CAN_READ} AND {private}) OR (app_tier() = 'platform' AND owner_type = 'template'))"
            f" AND {plant}",
            f"{CAN_WRITE} AND {private} AND {plant}",
        ),
    )
    actors("documents", "uploaded_by")
    run("""
CREATE INDEX ix_documents_owner ON documents (owner_type, owner_id)
--;
CREATE INDEX ix_documents_expiry ON documents (company_id, expiry_date)
  WHERE expiry_date IS NOT NULL AND deleted_at IS NULL
--;
CREATE TRIGGER trg_ref BEFORE INSERT OR UPDATE OF owner_type, owner_id, plant_id ON documents
  FOR EACH ROW EXECUTE FUNCTION fn_check_ref('owner_type', 'owner_id')
--;
CREATE TRIGGER trg_scan BEFORE INSERT OR UPDATE ON documents
  FOR EACH ROW EXECUTE FUNCTION fn_document_guard()
--;
ALTER TABLE premium_instalments ADD CONSTRAINT fk_receipt
  FOREIGN KEY (receipt_document_id, company_id) REFERENCES documents (id, company_id)
--;
CREATE INDEX ix_premium_instalments_receipt ON premium_instalments (receipt_document_id)
--;
ALTER TABLE sync_runs ADD CONSTRAINT fk_file
  FOREIGN KEY (file_document_id, company_id) REFERENCES documents (id, company_id)
--;
CREATE INDEX ix_sync_runs_file ON sync_runs (file_document_id)
--;
ALTER TABLE companies ADD COLUMN logo_document_id uuid, ADD CONSTRAINT fk_logo
  FOREIGN KEY (logo_document_id, id) REFERENCES documents (id, company_id)
--;
CREATE INDEX ix_companies_logo ON companies (logo_document_id)
--;
CREATE FUNCTION fn_document_scope(p_id uuid) RETURNS TABLE (group_id uuid, company_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS
$$ SELECT d.group_id, d.company_id FROM public.documents d WHERE d.id = p_id $$
""")
    # The worker learns a file's tenant from the database, never from the queue message (W-1).
    definer_reads("documents", "id, group_id, company_id")
    definer("fn_document_scope(uuid)", execute_to="app_worker")


def _templates() -> None:
    platform_table(
        "templates",
        "checklist_item_id uuid NOT NULL, insurer_id uuid, current_version_id uuid",
        shared={"checklist_item_id": "checklist_items", "insurer_id": "insurers"},
    )
    platform_table(
        "template_versions",
        f"""template_id uuid NOT NULL, version_no integer NOT NULL CHECK (version_no > 0), {FILE},
        -- A neutral name built from the version: free text could name the submitter.
        file_name text NOT NULL CHECK (
          file_name ~ ('^template-v' || version_no || '[.](pdf|docx|xlsx|png|jpg)$')),
        status text NOT NULL DEFAULT 'pending'
          CHECK (status IN ('pending','approved','rejected','archived')),
        reviewed_by uuid REFERENCES users (id), reviewed_at timestamptz,
        UNIQUE (id, template_id), UNIQUE (template_id, version_no),
        CHECK (starts_with(s3_key, 'shared/templates/')),
        CHECK (status <> 'approved' OR (scan_status = 'clean' AND reviewed_by IS NOT NULL
          AND reviewed_at IS NOT NULL))""",
        shared={"template_id": "templates"},
        read="app_tier() = 'platform' OR (app_tier() IS NOT NULL AND status = 'approved')",
    )
    run("""
CREATE INDEX ix_template_versions_reviewed_by ON template_versions (reviewed_by)
--;
CREATE UNIQUE INDEX uq_template_versions_approved ON template_versions (template_id)
  WHERE status = 'approved' AND deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_templates ON templates (checklist_item_id, insurer_id)
  NULLS NOT DISTINCT WHERE deleted_at IS NULL
--;
ALTER TABLE templates ADD CONSTRAINT fk_current_version
  FOREIGN KEY (current_version_id, id) REFERENCES template_versions (id, template_id)
--;
CREATE INDEX ix_templates_current_version_id ON templates (current_version_id)
""")
    own = f"app_tier() = 'company' AND {CAN_WRITE} AND status = 'pending'"
    own += " AND num_nonnulls(reviewed_by, reviewed_at, published_version_id) = 0"
    tenant_table(
        "template_submissions",
        """template_id uuid NOT NULL, document_id uuid NOT NULL,
        status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
        review_note text, reviewed_by uuid, reviewed_at timestamptz, published_version_id uuid,
        CHECK (status = 'pending' OR num_nulls(reviewed_by, reviewed_at) = 0),
        CHECK ((status = 'approved') = (published_version_id IS NOT NULL))""",
        refs={"document_id": "documents"},
        shared={"template_id": "templates", "published_version_id": "template_versions"},
        policies=(
            f"app_tier() = 'platform' OR (app_tier() = 'company' AND {CAN_READ})",
            f"app_tier() = 'platform' OR ({own})",
        ),
    )
    actors("template_submissions", "reviewed_by")
    run(f"""
DROP POLICY p_insert ON template_submissions
--;
CREATE POLICY p_insert ON template_submissions FOR INSERT TO app_user, app_worker WITH CHECK ({own})
--;
CREATE INDEX ix_template_submissions_queue ON template_submissions (created_at) WHERE status = 'pending'
""")


def upgrade() -> None:
    run(FUNCTIONS)
    _documents()
    _templates()
    tenant_table(
        "company_checklist_overrides",
        "policy_id uuid NOT NULL, checklist_item_id uuid NOT NULL, required boolean NOT NULL, note text",
        refs={"policy_id": "policies"},
        shared={"checklist_item_id": "checklist_items"},
        policies=via_policy(),
    )
    run("""
CREATE UNIQUE INDEX uq_company_checklist_overrides
  ON company_checklist_overrides (policy_id, checklist_item_id) WHERE deleted_at IS NULL
""")


def downgrade() -> None:
    run("ALTER TABLE companies DROP COLUMN logo_document_id")
    drop("company_checklist_overrides", "template_submissions", "template_versions", "templates")
    drop("documents")
    drop_functions("fn_document_scope(uuid)", "fn_document_plant()", "fn_document_guard()", "fn_check_ref()")
    run("""
DROP INDEX ix_premium_instalments_receipt
--;
DROP INDEX ix_sync_runs_file
""")
