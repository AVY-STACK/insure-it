"""ERP data: connections, column mappings, sync runs, assets and stock valuations.

Every load is kept. Current data is the newest as_on_date, then the newest loaded sync run.
"""

from migrations.helpers import actors, drop, run, tenant_table

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

FEED = "feed text NOT NULL CHECK (feed IN ('org','assets','inventory'))"
SOURCE = "source text NOT NULL DEFAULT 'upload' CHECK (source IN ('upload','api'))"


def upgrade() -> None:
    tenant_table(
        "erp_connections",
        f"""{FEED}, {SOURCE},
        schedule_day smallint NOT NULL DEFAULT 3 CHECK (schedule_day BETWEEN 1 AND 28)""",
        plant="optional",
    )
    tenant_table("column_mappings", f"{FEED}, source_column text NOT NULL, portal_field text NOT NULL")
    tenant_table(
        "sync_runs",
        f"""{FEED}, {SOURCE}, file_document_id uuid, uploaded_by uuid, as_on_date date NOT NULL,
        rows_total integer NOT NULL DEFAULT 0 CHECK (rows_total >= 0),
        rows_loaded integer NOT NULL DEFAULT 0 CHECK (rows_loaded BETWEEN 0 AND rows_total),
        status text NOT NULL DEFAULT 'validating' CHECK (status IN ('validating','rejected','loaded')),
        errors jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(errors) = 'array'),
        CHECK (status = 'loaded' OR rows_loaded = 0)""",
        plant="optional",
        parent=True,
    )
    actors("sync_runs", "uploaded_by")
    tenant_table(
        "assets",
        """erp_asset_no text NOT NULL, asset_class text NOT NULL, description text NOT NULL DEFAULT '',
        acquisition_value numeric(18,2) NOT NULL CHECK (acquisition_value >= 0),
        book_value numeric(18,2) NOT NULL CHECK (book_value >= 0),
        as_on_date date NOT NULL, sync_run_id uuid NOT NULL""",
        plant="required",
        refs={"sync_run_id": "sync_runs"},
    )
    tenant_table(
        "stock_valuations",
        """storage_location_id uuid NOT NULL, category text NOT NULL CHECK (category IN ('RM','WIP','FG')),
        material text, quantity numeric(18,3) NOT NULL CHECK (quantity >= 0),
        value numeric(18,2) NOT NULL CHECK (value >= 0),
        as_on_date date NOT NULL, sync_run_id uuid NOT NULL""",
        plant="required",
        refs={"sync_run_id": "sync_runs"},
        plant_refs={"storage_location_id": "storage_locations"},
    )
    run("""
CREATE UNIQUE INDEX uq_erp_connections ON erp_connections (company_id, feed, plant_id)
  NULLS NOT DISTINCT WHERE deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_column_mappings ON column_mappings (company_id, feed, portal_field)
  WHERE deleted_at IS NULL
--;
CREATE INDEX ix_sync_runs_latest ON sync_runs (company_id, feed, as_on_date DESC, created_at DESC)
  WHERE status = 'loaded' AND deleted_at IS NULL
--;
CREATE UNIQUE INDEX uq_assets ON assets (sync_run_id, plant_id, erp_asset_no) WHERE deleted_at IS NULL
--;
CREATE INDEX ix_assets_latest ON assets (company_id, plant_id, as_on_date DESC)
--;
CREATE UNIQUE INDEX uq_stock_valuations
  ON stock_valuations (sync_run_id, storage_location_id, category, material)
  NULLS NOT DISTINCT WHERE deleted_at IS NULL
--;
CREATE INDEX ix_stock_valuations_latest ON stock_valuations (company_id, plant_id, as_on_date DESC)
""")


def downgrade() -> None:
    drop("stock_valuations", "assets", "sync_runs", "column_mappings", "erp_connections")
