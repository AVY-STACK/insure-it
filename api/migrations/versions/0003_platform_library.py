"""Platform library: policy types, insurers, checklists, letters, consent notices, retention rules.

Production seeds (spec section 13) are here. Insurers and timeline defaults are left empty on purpose.
"""

import json

from migrations.helpers import drop, guard, platform_table, run

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

FEEDS = "'org','assets','inventory'"
STAGES = "'reported','insurer_notified','survey','documents','assessment','settlement','closed'"
LETTERS = (
    "'intimation_of_loss','claim_cover_letter','stock_declaration','endorsement_request','folio_register'"
)

POLICY_TYPES = """(code, name, erp_feeds, register_only) VALUES
  ('FIRE', 'Fire and allied perils', '{org,assets,inventory}', false),
  ('STOCK', 'Stock floater / declaration', '{org,inventory}', false),
  ('GIP', 'Goods in process', '{inventory}', false),
  ('WC', 'Workmen''s compensation', '{}', true),
  ('HEALTH', 'Group health', '{}', true),
  ('DNO', 'Directors and officers', '{}', true),
  ('CYBER', 'Cyber', '{}', true),
  ('PRODUCT', 'Product liability', '{}', true),
  ('MARINE', 'Marine cargo', '{}', true),
  ('MBD', 'Machinery breakdown', '{}', true),
  ('LOP', 'Loss of profits', '{}', true)"""

CATEGORIES = """(attached_to, name, tracks_expiry) VALUES
  ('policy', 'Schedule and wording', false), ('policy', 'Endorsements', false),
  ('policy', 'Premium receipts', false), ('policy', 'Renewal notice', false),
  ('claim', 'Claim form', false), ('claim', 'Surveyor reports', false),
  ('claim', 'Insurer letters', false), ('claim', 'Photos', false),
  ('claim', 'Supporting invoices', false), ('claim', 'Settlement letter', false),
  ('company', 'Fire NOC', true), ('company', 'Factory licence', true),
  ('company', 'Pollution consent', true), ('company', 'Valuation reports', true),
  ('company', 'Other statutory certificates', true)"""

# name, type, required. The as-on date is given once per upload, not per row.
UPLOAD_COLUMNS: dict[str, list[tuple[str, str, bool]]] = {
    "org": [
        ("plant_code", "text", True),
        ("plant_name", "text", True),
        ("plant_address", "text", False),
        ("storage_location_code", "text", False),
        ("storage_location_name", "text", False),
    ],
    "assets": [
        ("plant_code", "text", True),
        ("erp_asset_no", "text", True),
        ("asset_class", "text", True),
        ("description", "text", False),
        ("acquisition_value", "money", True),
        ("book_value", "money", True),
    ],
    "inventory": [
        ("plant_code", "text", True),
        ("storage_location_code", "text", True),
        ("category", "choice", True),
        ("material", "text", False),
        ("quantity", "quantity", True),
        ("value", "money", True),
    ],
}


def _upload_seed() -> str:
    rows = [
        f"('{feed}', 1, '{json.dumps([{'name': n, 'type': t, 'required': r} for n, t, r in cols])}')"
        for feed, cols in UPLOAD_COLUMNS.items()
    ]
    return "(feed, version, columns) VALUES " + ", ".join(rows)


def upgrade() -> None:
    platform_table(
        "policy_types",
        f"""code text NOT NULL UNIQUE, name text NOT NULL UNIQUE,
        erp_feeds text[] NOT NULL DEFAULT '{{}}' CHECK (erp_feeds <@ ARRAY[{FEEDS}]),
        register_only boolean NOT NULL DEFAULT false,
        CHECK (register_only = (cardinality(erp_feeds) = 0))""",
        seed=POLICY_TYPES,
    )
    platform_table("insurers", "name text NOT NULL, irdai_reg_no text, default_claims_email text")
    run("CREATE UNIQUE INDEX uq_insurers_name ON insurers (lower(name)) WHERE deleted_at IS NULL")
    platform_table(
        "timeline_defaults",
        """policy_type_id uuid NOT NULL, insurer_id uuid NOT NULL,
        intimation_days integer NOT NULL CHECK (intimation_days > 0),
        document_days integer NOT NULL CHECK (document_days > 0),
        survey_days integer NOT NULL CHECK (survey_days > 0)""",
        shared={"policy_type_id": "policy_types", "insurer_id": "insurers"},
    )
    run("""
CREATE UNIQUE INDEX uq_timeline_defaults ON timeline_defaults (policy_type_id, insurer_id)
  WHERE deleted_at IS NULL
""")
    platform_table(
        "document_categories",
        """attached_to text NOT NULL CHECK (attached_to IN ('policy','claim','company')),
        name text NOT NULL, tracks_expiry boolean NOT NULL DEFAULT false, UNIQUE (attached_to, name)""",
        seed=CATEGORIES,
    )
    platform_table(
        "checklist_items",
        f"""policy_type_id uuid NOT NULL, insurer_id uuid, document_name text NOT NULL,
        mandatory boolean NOT NULL DEFAULT true,
        claim_stage text NOT NULL CHECK (claim_stage IN ({STAGES}))""",
        shared={"policy_type_id": "policy_types", "insurer_id": "insurers"},
    )
    run("""
CREATE UNIQUE INDEX uq_checklist_items ON checklist_items (policy_type_id, insurer_id, document_name)
  NULLS NOT DISTINCT WHERE deleted_at IS NULL
""")
    platform_table(
        "letter_templates",
        f"""type text NOT NULL CHECK (type IN ({LETTERS})), version integer NOT NULL CHECK (version > 0),
        source text NOT NULL, UNIQUE (type, version)""",
        # The layout is a fixed file in the repository; the row only names it.
        seed="(type, version, source) SELECT t, 1, '{% include \"letters/' || t || '.html\" %}'"  # noqa: S608  # nosec B608
        f" FROM unnest(ARRAY[{LETTERS}]) AS t",
    )
    platform_table(
        "upload_templates",
        f"""feed text NOT NULL CHECK (feed IN ({FEEDS})), version integer NOT NULL CHECK (version > 0),
        columns jsonb NOT NULL CHECK (jsonb_typeof(columns) = 'array'),
        sample_s3_key text CHECK (starts_with(sample_s3_key, 'shared/')), UNIQUE (feed, version)""",
        seed=_upload_seed(),
    )
    platform_table(
        "consent_notices",
        """version integer NOT NULL CHECK (version > 0),
        purpose text NOT NULL CHECK (purpose ~ '^[a-z_]+$'), text text NOT NULL, effective_from date,
        UNIQUE (purpose, version)""",
        seed="(version, purpose, text) VALUES (1, 'run_insurance_claims', 'To be approved by AVY legal')",
    )
    guard(
        "consent_notices",
        "published",
        "OLD.effective_from IS NOT NULL AND (OLD.version, OLD.purpose, OLD.text, OLD.effective_from)"
        " IS DISTINCT FROM (NEW.version, NEW.purpose, NEW.text, NEW.effective_from)",
        "a published consent notice cannot change",
    )
    platform_table(
        "retention_rules",
        """record_type text NOT NULL UNIQUE CHECK (record_type IN ('users','claim_contacts','policies',
          'incidents','claims','documents','email_messages','consent_records')),
        years integer CHECK (years > 0), end_action text CHECK (end_action IN ('anonymise','delete')),
        CHECK ((years IS NULL) = (end_action IS NULL))""",
        seed="""(record_type) VALUES ('users'), ('claim_contacts'), ('policies'), ('incidents'),
          ('claims'), ('documents'), ('email_messages'), ('consent_records')""",
    )


def downgrade() -> None:
    drop("retention_rules", "consent_notices", "upload_templates", "letter_templates", "checklist_items")
    drop("document_categories", "timeline_defaults", "insurers", "policy_types")
