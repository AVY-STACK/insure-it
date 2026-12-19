"""Policy register: policies, coverage lines and premium instalments.

A plant-restricted user sees a policy only when one of its coverage lines is at an allowed plant,
and cannot change policies.
"""

from migrations.helpers import CAN_READ, POLICY_WRITE, UNRESTRICTED, drop, run, tenant_table, via_policy

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    tenant_table(
        "policies",
        """policy_no text NOT NULL, policy_type_id uuid NOT NULL, insurer_id uuid NOT NULL, broker text,
        period_from date NOT NULL, period_to date NOT NULL, renewal_date date,
        sum_insured numeric(18,2) NOT NULL CHECK (sum_insured > 0),
        deductible numeric(18,2) NOT NULL DEFAULT 0 CHECK (deductible >= 0),
        premium_total numeric(18,2) NOT NULL DEFAULT 0 CHECK (premium_total >= 0),
        premium_frequency text NOT NULL DEFAULT 'annual'
          CHECK (premium_frequency IN ('annual','half_yearly','quarterly','monthly')),
        intimation_days integer CHECK (intimation_days > 0), document_days integer CHECK (document_days > 0),
        survey_days integer CHECK (survey_days > 0), coordinator_user_id uuid, insurer_claims_email text,
        renewed_from_policy_id uuid,
        status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','cancelled')),
        CHECK (period_to > period_from), CHECK (renewed_from_policy_id <> id)""",
        parent=True,
        refs={"coordinator_user_id": "users", "renewed_from_policy_id": "policies"},
        shared={"policy_type_id": "policy_types", "insurer_id": "insurers"},
        policies=(CAN_READ, POLICY_WRITE),
    )
    run("""
CREATE UNIQUE INDEX uq_policies_no ON policies (company_id, insurer_id, policy_no) WHERE deleted_at IS NULL
--;
CREATE INDEX ix_policies_period ON policies (company_id, period_to) WHERE deleted_at IS NULL
""")
    tenant_table(
        "policy_coverage",
        """policy_id uuid NOT NULL, storage_location_id uuid, asset_class text,
        stock_category text CHECK (stock_category IN ('RM','WIP','FG')),
        basis text NOT NULL CHECK (basis IN ('asset','stock')),
        sum_insured numeric(18,2) CHECK (sum_insured > 0),
        CHECK (basis = 'asset' OR asset_class IS NULL),
        CHECK (basis = 'stock' OR num_nonnulls(storage_location_id, stock_category) = 0)""",
        plant="required",
        refs={"policy_id": "policies"},
        plant_refs={"storage_location_id": "storage_locations"},
        # A coverage line opens its policy to plant-restricted users, so they must never write one.
        policies=(f"{CAN_READ} AND fn_plant_allowed(plant_id)", POLICY_WRITE),
    )
    run(f"""
DROP POLICY p_read ON policies
--;
CREATE POLICY p_read ON policies FOR SELECT TO app_user, app_worker USING ({CAN_READ} AND (
  {UNRESTRICTED} OR EXISTS (SELECT 1 FROM policy_coverage pc
    WHERE pc.policy_id = policies.id AND pc.deleted_at IS NULL)))
""")  # noqa: S608  # nosec B608
    tenant_table(
        "premium_instalments",
        """policy_id uuid NOT NULL, instalment_no integer NOT NULL CHECK (instalment_no > 0),
        due_date date NOT NULL, amount numeric(18,2) NOT NULL CHECK (amount >= 0), paid_on date,
        payment_ref text, receipt_document_id uuid""",
        refs={"policy_id": "policies"},
        policies=via_policy(),
    )
    run("""
CREATE UNIQUE INDEX uq_premium_instalments ON premium_instalments (policy_id, instalment_no)
  WHERE deleted_at IS NULL
--;
CREATE INDEX ix_premium_instalments_due ON premium_instalments (company_id, due_date)
  WHERE paid_on IS NULL AND deleted_at IS NULL
""")


def downgrade() -> None:
    drop("premium_instalments", "policy_coverage", "policies")
