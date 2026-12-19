"""One valid row for every table. A new table without an entry here fails test_every_table_is_covered."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import count
from uuid import UUID, uuid4

import asyncpg

Row = dict[str, object]
_serial = count(1)


@dataclass
class Cell:
    """One plant of one company, with one row in every company table."""

    group: UUID
    company: UUID
    first: bool  # the first plant of its company
    lib: dict[str, UUID]
    ids: dict[str, UUID] = field(default_factory=dict)

    def id(self, name: str) -> UUID:
        return self.ids[name]

    def key(self, prefix: str = "") -> str:
        return f"{prefix}g/{self.group}/c/{self.company}/x/{uuid4()}"


@dataclass(frozen=True)
class Rule:
    """How a table differs from the usual: its company and group write it, the platform needs a grant."""

    company_write: bool = True
    group_read: bool = True
    platform_needs_grant: bool = True
    insert: bool = True
    update: bool = True


USUAL = Rule()
RULES = {
    "subscriptions": Rule(company_write=False, platform_needs_grant=False),
    "template_submissions": Rule(group_read=False, platform_needs_grant=False),
    "claim_status_history": Rule(update=False),
    "link_access_log": Rule(update=False),
    "failed_signins": Rule(insert=False, update=False),
}
TODAY = date(2026, 12, 18)
SOON = datetime.now(UTC) + timedelta(hours=20)


def serial() -> int:
    return next(_serial)


def _document(c: Cell, owner: str, owner_id: UUID) -> Row:
    return {
        "owner_type": owner,
        "owner_id": owner_id,
        "s3_key": c.key("quarantine/"),
        "file_name": "a.pdf",
        "mime": "application/pdf",
        "size_bytes": 10,
    }


def _subscription(c: Cell) -> Row:
    if c.first:
        return {"status": "requested"}
    dates = {"starts_on": TODAY, "ends_on": TODAY + timedelta(days=365)}
    return {"status": "ended", "approved_by": c.lib["platform_user"], **dates}


def _person(_: Cell) -> Row:
    return {"name_enc": b"n", "email_enc": b"e", "email_hmac": uuid4().bytes}


# In dependency order. "table:variant" adds a second row that other rows or single tests need.
ROWS: dict[str, Callable[[Cell], Row]] = {
    "users": lambda c: {"tier": "company", "is_admin": True, "status": "active", **_person(c)},
    "invites": lambda c: {"user_id": c.id("users"), "token_hash": uuid4().bytes, "expires_at": SOON},
    "failed_signins": lambda c: {"tier": "company", "email_hmac": b"h"},
    "plants": lambda c: {"erp_plant_code": f"P{serial()}", "name": "P"},
    "storage_locations": lambda c: {"erp_code": f"S{serial()}", "name": "S"},
    "roles": lambda c: {"name": f"R{serial()}"},
    "role_permissions": lambda c: {
        "role_id": c.id("roles"),
        "permission_code": ["policies.view", "policies.edit", "claims.work"][serial() % 3],
    },
    "user_roles": lambda c: {"user_id": c.id("users"), "role_id": c.id("roles")},
    "user_plants": lambda c: {"user_id": c.id("users")},
    "allowed_email_domains": lambda c: {"domain": f"d{serial()}.example.com"},
    "subscriptions": _subscription,
    "policies": lambda c: {
        "policy_no": f"N{serial()}",
        "policy_type_id": c.lib["policy_types"],
        "insurer_id": c.lib["insurers"],
        "period_from": date(2026, 1, 1),
        "period_to": date(2026, 12, 31),
        "sum_insured": Decimal(100),
    },
    "policy_coverage": lambda c: {
        "policy_id": c.id("policies"),
        "basis": "stock",
        "storage_location_id": c.id("storage_locations"),
    },
    "premium_instalments": lambda c: {
        "policy_id": c.id("policies"),
        "instalment_no": serial(),
        "due_date": TODAY,
        "amount": Decimal(5),
    },
    "erp_connections": lambda c: {"feed": ["org", "assets", "inventory"][serial() % 3]},
    "column_mappings": lambda c: {"feed": "org", "source_column": "a", "portal_field": f"f{serial()}"},
    "sync_runs": lambda c: {"feed": "org", "as_on_date": TODAY},
    "assets": lambda c: {
        "erp_asset_no": f"A{serial()}",
        "asset_class": "x",
        "acquisition_value": Decimal(2),
        "book_value": Decimal(1),
        "as_on_date": TODAY,
        "sync_run_id": c.id("sync_runs"),
    },
    "stock_valuations": lambda c: {
        "storage_location_id": c.id("storage_locations"),
        "category": "RM",
        "material": f"M{serial()}",
        "quantity": Decimal(1),
        "value": Decimal(1),
        "as_on_date": TODAY,
        "sync_run_id": c.id("sync_runs"),
    },
    "incidents": lambda c: {"occurred_at": SOON, "type": "fire", "description_enc": b"x"},
    "documents": lambda c: _document(c, "incident", c.id("incidents")),
    "documents:template": lambda c: _document(c, "template", c.lib["templates"]),
    "template_submissions": lambda c: {
        "template_id": c.lib["templates"],
        "document_id": c.id("documents:template"),
    },
    "company_checklist_overrides": lambda c: {
        "policy_id": c.id("policies"),
        "checklist_item_id": c.lib["checklist_items"],
        "required": True,
    },
    "incident_policies": lambda c: {"incident_id": c.id("incidents"), "policy_id": c.id("policies")},
    "incident_snapshots": lambda c: {
        "incident_id": c.id("incidents"),
        "feed": "assets",
        "as_on_date": TODAY + timedelta(days=serial()),
        "data": '{"rows": []}',
    },
    "claims": lambda c: {"incident_id": c.id("incidents"), "policy_id": c.id("policies")},
    "claim_contacts": lambda c: {"claim_id": c.id("claims"), "role": "surveyor", "name_enc": b"n"},
    "claim_status_history": lambda c: {"claim_id": c.id("claims"), "to_stage": "survey"},
    "claim_deadlines": lambda c: {
        "incident_id": c.id("incidents"),
        "policy_id": c.id("policies"),
        "type": "intimation",
        "due_at": SOON,
    },
    "claim_documents": lambda c: {"claim_id": c.id("claims"), "document_id": c.id("documents")},
    "queries": lambda c: {
        "claim_id": c.id("claims"),
        "raised_by_party": "insurer",
        "raised_on": TODAY,
        "description": "d",
    },
    "query_documents": lambda c: {
        "claim_id": c.id("claims"),
        "query_id": c.id("queries"),
        "claim_document_id": c.id("claim_documents"),
    },
    "settlements": lambda c: {"claim_id": c.id("claims"), "amount": Decimal(1), "settled_on": TODAY},
    "email_connections": lambda c: {"status": "pending" if c.first else "disconnected"},
    "email_messages": lambda c: {
        "claim_id": c.id("claims"),
        "direction": "out",
        "provider": "insure_it",
        "from_enc": b"f",
        "to_enc": b"t",
        "status": "queued",
    },
    "email_attachments": lambda c: {
        "email_message_id": c.id("email_messages"),
        "document_id": c.id("documents"),
    },
    "secure_links": lambda c: {
        "claim_id": c.id("claims"),
        "token_hash": uuid4().bytes,
        "purpose": "download",
        "recipient_email_enc": b"r",
        "expires_at": SOON,
    },
    "secure_link_documents": lambda c: {
        "secure_link_id": c.id("secure_links"),
        "document_id": c.id("documents"),
    },
    "link_access_log": lambda c: {"secure_link_id": c.id("secure_links"), "event": "opened"},
    "reminders": lambda c: {
        "type": "claim_deadline",
        "target_type": "claim_deadline",
        "target_id": c.id("claim_deadlines"),
        "user_id": c.id("users"),
        "due_date": TODAY + timedelta(days=serial()),
        "channel": "email",
    },
    "generated_pdfs": lambda c: {
        "type": "intimation_of_loss",
        "entity_type": "claim",
        "entity_id": c.id("claims"),
        "document_id": c.id("documents"),
    },
    "consent_records": lambda c: {
        "tier": "company",
        "person_type": "claim_contact",
        "person_id": c.id("claim_contacts"),
        "purpose": "rls_test",
        "notice_version": 1,
        "given_by": c.lib["platform_user"],
        "record_type": "claim_contacts",
        "record_id": c.id("claim_contacts"),
    },
}


def _template_version(i: dict[str, UUID]) -> Row:
    version = serial()
    return {
        "template_id": i["templates"],
        "version_no": version,
        "s3_key": f"shared/templates/{uuid4()}",
        "file_name": f"template-v{version}.pdf",
        "mime": "application/pdf",
        "size_bytes": 9,
        "sha256": b"h",
        "scan_status": "clean",
        "status": "approved",
        "reviewed_by": i["platform_user"],
        "reviewed_at": SOON,
    }


LIBRARY: dict[str, Callable[[dict[str, UUID]], Row]] = {
    "policy_types": lambda i: {"code": f"T{serial()}", "name": f"T{serial()}", "register_only": True},
    "insurers": lambda i: {"name": f"I{serial()}"},
    "timeline_defaults": lambda i: {
        "policy_type_id": i["policy_types"],
        "insurer_id": i["insurers"],
        "intimation_days": 1,
        "document_days": 1,
        "survey_days": 1,
    },
    "document_categories": lambda i: {"attached_to": "claim", "name": f"D{serial()}"},
    "checklist_items": lambda i: {
        "policy_type_id": i["policy_types"],
        "document_name": f"C{serial()}",
        "claim_stage": "documents",
    },
    "letter_templates": lambda i: {"type": "folio_register", "version": 1 + serial(), "source": "x"},
    "upload_templates": lambda i: {"feed": "org", "version": 1 + serial(), "columns": "[]"},
    "consent_notices": lambda i: {"version": 1 + serial(), "purpose": "rls_test", "text": "x"},
    "retention_rules": lambda i: {"record_type": "users"},
    "templates": lambda i: {"checklist_item_id": i["checklist_items"], "insurer_id": i["insurers"]},
    "template_versions": _template_version,
}

PERSONAL: dict[str, Callable[[], Row]] = {
    "recovery_codes": lambda: {"code_hash": b"h"},
    "refresh_tokens": lambda: {"family_id": uuid4(), "token_hash": uuid4().bytes, "expires_at": SOON},
    "notifications": lambda: {"type": "t", "title": "t"},
    "user_preferences": lambda: {"theme": "dark"},
    "idempotency_keys": lambda: {"key": f"key-{serial():08d}", "fingerprint": b"f"},
}

# Covered by name in the test module after the arrow.
DEDICATED = {
    "groups": "test_base_rls",
    "companies": "test_base_rls",
    "support_grants": "test_base_rls",
    "audit_log": "test_base_rls",
    "data_keys": "test_every_table",
    "permissions": "test_every_table",
    "number_counters": "test_every_table",
    "rate_limit_counters": "tests/core/test_stores",
}

# Visible to a plant-restricted user through the coverage lines of the policy, and never written by one.
VIA_POLICY = {"policies", "premium_instalments", "company_checklist_overrides"}

COMPANY_TABLES = [name for name in ROWS if ":" not in name]


@dataclass
class Catalogue:
    lib: dict[str, UUID]
    cells: list[list[list[Cell]]]  # group, company, plant
    group_admins: list[UUID]
    columns: dict[str, set[str]]
    plant_tables: set[str]

    def row(self, name: str, cell: Cell) -> Row:
        """A new valid row for this cell: tenant columns where the table has them, then its own."""
        table = name.split(":")[0]
        cols = self.columns[table]
        tenant = {"group_id": cell.group, "company_id": cell.company}
        row: Row = {"id": uuid4(), **{k: v for k, v in tenant.items() if k in cols}}
        if "plant_id" in cols and table != "plants":
            row["plant_id"] = cell.id("plants")
        return {**row, **ROWS[name](cell)}


async def insert(db: asyncpg.Connection, table: str, row: Row) -> None:
    cols, marks = ", ".join(row), ", ".join(f"${i}" for i in range(1, len(row) + 1))
    await db.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", *row.values())


async def build(su: asyncpg.Connection) -> Catalogue:
    """Two groups with two companies each, two plants per company, and a row in every table per plant."""
    columns: dict[str, set[str]] = {}
    for r in await su.fetch(
        "SELECT table_name t, column_name c FROM information_schema.columns WHERE table_schema='public'"
    ):
        columns.setdefault(r["t"], set()).add(r["c"])
    plant_tables = {t for t, cols in columns.items() if "plant_id" in cols} | {"plants"}
    lib = {"platform_user": uuid4()}
    person = _person(Cell(uuid4(), uuid4(), True, {}))
    await insert(
        su,
        "users",
        {"id": lib["platform_user"], "tier": "platform", "is_admin": True, "status": "active", **person},
    )
    for table, make_library in LIBRARY.items():
        if table == "retention_rules":  # every record type is seeded by the migration
            lib[table] = await su.fetchval("SELECT id FROM retention_rules WHERE record_type='users'")
            continue
        lib[table] = uuid4()
        await insert(su, table, {"id": lib[table], **make_library(lib)})
    await su.execute(
        "INSERT INTO consent_notices(purpose,version,text,effective_from)"
        " VALUES('rls_test',1,'x','2026-01-01') ON CONFLICT DO NOTHING"
    )
    cat = Catalogue(lib, [], [], columns, plant_tables)
    for _ in range(2):
        g, admin = uuid4(), uuid4()
        await insert(su, "groups", {"id": g, "name": "G", "alias": g.hex[:10].upper()})
        boss = {"id": admin, "tier": "group", "group_id": g, "is_admin": True, "status": "active"}
        await insert(su, "users", {**boss, **person})
        cat.group_admins.append(admin)
        companies: list[list[Cell]] = []
        for _ in range(2):
            c = uuid4()
            await insert(su, "companies", {"id": c, "group_id": g, "name": "C", "alias": c.hex[:10].upper()})
            cells = [Cell(g, c, first, lib) for first in (True, False)]
            for cell in cells:
                for name in ROWS:
                    row = cat.row(name, cell)
                    await insert(su, name.split(":")[0], row)
                    cell.ids[name] = row["id"]  # type: ignore[assignment]
            companies.append(cells)
        cat.cells.append(companies)
    return cat
