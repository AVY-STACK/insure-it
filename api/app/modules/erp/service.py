"""STAGE-8: data sources. Feed status, templates, saved mappings, uploads and sync runs.

Rules kept here (the data_uploads package is pure and never touches the database):
- A file loads only when every row is valid. Loading is one database transaction: the sync run, every
  row, the saved mapping and the audit record commit together or not at all.
- Every load is kept (new sync run). Current data is the newest as-on date, then the newest load.
- Row values never go into logs or the audit record; the audit record holds counts and identifiers.
- File bytes come through `FileReader` (files.py), which has already applied tenant and scan checks."""

import asyncio
import json
from collections.abc import Iterable, Sequence
from datetime import date
from decimal import Decimal
from typing import Final, Literal, cast
from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.errors import Problem
from app.core.jsontypes import JsonValue
from app.core.pagination import make_page
from app.core.session import RequestContext
from app.modules.common import forbidden, not_found
from app.modules.data_uploads import (
    Accepted,
    DataUploadError,
    FeedDef,
    Limits,
    MappingError,
    Rejected,
    Row,
    RowError,
    TemplateOutdatedError,
    ValidationContext,
    apply_mapping,
    blank_template_xlsx,
    current_data_xlsx,
    error_report_xlsx,
    get_feed,
    read_table,
    suggest_mapping,
    validate,
)
from app.modules.data_uploads.readers import RawTable
from app.modules.erp.files import FileReader
from app.modules.erp.schemas import (
    FeedStatusList,
    FeedStatusOut,
    InspectIn,
    InspectOut,
    MappingOut,
    RowErrorOut,
    SyncRunOut,
    SyncRunPage,
    UploadIn,
    UploadResult,
)
from app.modules.tenancy.service import _PAGE, page_args
from app.modules.users.service import company_scope

STALE_AFTER_DAYS: Final = 35  # Synced below this, "Stale · N days" from here (spec 8.1)
FEED_ORDER: Final = ("org", "assets", "inventory")
BATCH: Final = 5_000
PREVIEW_ERRORS: Final = 100
XLSX: Final = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_TODAY_IST = "(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date"
_RUN_COLS = (
    "r.id, r.feed, r.plant_id, r.source, r.file_document_id, r.uploaded_by, r.as_on_date, r.rows_total,"
    " r.rows_loaded, r.status, jsonb_array_length(r.errors) AS error_count, r.created_at"
)


# ---- access -------------------------------------------------------------------------------------------


def _need(rc: RequestContext, *codes: str) -> None:
    """Platform people never work on company data files; everyone else needs one of the permissions."""
    if rc.principal.tier == "platform" or not any(c in rc.principal.permissions for c in codes):
        raise forbidden()


def _problem(exc: DataUploadError) -> Problem:
    """File-level failures are fixed sentences from the engine; they never repeat file contents."""
    status = 503 if exc.code == "unsafe_environment" else 422
    return Problem(status, exc.code, exc.message)


async def today_ist(rc: RequestContext) -> date:
    today: date = (await rc.session.execute(text(f"SELECT {_TODAY_IST}"))).scalar_one()
    return today


# ---- feed status --------------------------------------------------------------------------------------


def _status(as_on: date, today: date) -> tuple[Literal["synced", "stale"], str, int]:
    days = (today - as_on).days
    if days < STALE_AFTER_DAYS:
        return "synced", "Synced", days
    return "stale", f"Stale · {days} days", days


async def feed_status(rc: RequestContext, today: date | None = None) -> FeedStatusList:
    _need(rc, "data.upload", "reports.view")
    company = rc.require_company()
    today = today or await today_ist(rc)
    rows = (
        await rc.session.execute(
            text(
                "SELECT DISTINCT ON (r.feed, r.plant_id) r.id, r.feed, r.plant_id, p.erp_plant_code,"
                " r.source, r.as_on_date, r.rows_loaded, r.created_at FROM sync_runs r"
                " LEFT JOIN plants p ON p.id = r.plant_id"
                " WHERE r.company_id = :c AND r.status = 'loaded' AND r.deleted_at IS NULL"
                " ORDER BY r.feed, r.plant_id NULLS FIRST, r.as_on_date DESC, r.created_at DESC"
            ),
            {"c": company},
        )
    ).all()
    out: dict[tuple[str, UUID | None], FeedStatusOut] = {}
    for r in rows:
        state, label, days = _status(r.as_on_date, today)
        out[(r.feed, r.plant_id)] = FeedStatusOut(
            feed=r.feed, plant_id=r.plant_id, plant_code=r.erp_plant_code, source=r.source,
            status=state, label=label, days_old=days, as_on_date=r.as_on_date,
            last_update=r.created_at, records=r.rows_loaded, sync_run_id=r.id,
        )  # fmt: skip
    for feed in FEED_ORDER:  # every feed is always listed, with no data until the first load
        out.setdefault(
            (feed, None),
            FeedStatusOut(
                feed=feed,
                plant_id=None,
                plant_code=None,
                source="upload",
                status="no_data",
                label="No data",
                days_old=None,
                as_on_date=None,
                last_update=None,
                records=0,
                sync_run_id=None,
            ),
        )
    items = sorted(out.values(), key=lambda s: (FEED_ORDER.index(s.feed), s.plant_code or ""))
    return FeedStatusList(items=items)


# ---- templates and current data -----------------------------------------------------------------------


async def template_file(rc: RequestContext, feed: FeedDef) -> bytes:
    _need(rc, "data.upload")
    rc.require_company()
    return await asyncio.to_thread(blank_template_xlsx, feed)


async def _scope_run(rc: RequestContext, feed: FeedDef, plant_id: UUID | None) -> UUID | None:
    return (
        await rc.session.execute(
            text(
                "SELECT id FROM sync_runs WHERE company_id = :c AND feed = :f AND status = 'loaded'"
                " AND deleted_at IS NULL AND plant_id IS NOT DISTINCT FROM CAST(:p AS uuid)"
                " ORDER BY as_on_date DESC, created_at DESC LIMIT 1"
            ),
            {"c": rc.require_company(), "f": feed.name, "p": plant_id},
        )
    ).scalar_one_or_none()


_CURRENT: Final = {
    "org": (
        "SELECT p.erp_plant_code AS plant_code, p.name AS plant_name, p.address AS plant_address,"
        " s.erp_code AS storage_location_code, s.name AS storage_location_name FROM plants p"
        " LEFT JOIN storage_locations s ON s.plant_id = p.id AND s.deleted_at IS NULL"
        " WHERE p.company_id = :c AND p.deleted_at IS NULL"
        " ORDER BY p.erp_plant_code, s.erp_code"
    ),
    "assets": (
        "SELECT p.erp_plant_code AS plant_code, a.erp_asset_no, a.asset_class, a.description,"
        " a.acquisition_value, a.book_value FROM assets a JOIN plants p ON p.id = a.plant_id"
        " WHERE a.sync_run_id = :r AND a.deleted_at IS NULL ORDER BY p.erp_plant_code, a.erp_asset_no"
    ),
    "inventory": (
        "SELECT p.erp_plant_code AS plant_code, s.erp_code AS storage_location_code, v.category,"
        " v.material, v.quantity, v.value FROM stock_valuations v JOIN plants p ON p.id = v.plant_id"
        " JOIN storage_locations s ON s.id = v.storage_location_id"
        " WHERE v.sync_run_id = :r AND v.deleted_at IS NULL"
        " ORDER BY p.erp_plant_code, s.erp_code, v.category, v.material"
    ),
}


async def current_data_file(rc: RequestContext, feed: FeedDef, plant_id: UUID | None) -> bytes:
    _need(rc, "data.upload")
    company = rc.require_company()
    params: dict[str, object] = {"c": company}
    run: UUID | None = None
    if feed.name != "org":
        run = await _scope_run(rc, feed, plant_id)
        params["r"] = run
    rows: Sequence[Row] = []
    if feed.name == "org" or run is not None:
        result = await rc.session.execute(text(_CURRENT[feed.name]), params)
        rows = [cast("Row", dict(r._mapping)) for r in result]
    await rc.audit(
        "erp_data.export", "sync_runs", run, after={"feed": feed.name, "rows": len(rows)}, company_id=company
    )
    return await asyncio.to_thread(current_data_xlsx, feed, rows)


# ---- saved mappings -----------------------------------------------------------------------------------


async def get_mapping(rc: RequestContext, feed: FeedDef) -> dict[str, str]:
    _need(rc, "data.upload")
    return await _saved_mapping(rc, feed)


async def _saved_mapping(rc: RequestContext, feed: FeedDef) -> dict[str, str]:
    rows = (
        await rc.session.execute(
            text(
                "SELECT source_column, portal_field FROM column_mappings WHERE company_id = :c"
                " AND feed = :f AND deleted_at IS NULL ORDER BY portal_field"
            ),
            {"c": rc.require_company(), "f": feed.name},
        )
    ).all()
    return {r.source_column: r.portal_field for r in rows}


def _check_fields(feed: FeedDef, mapping: dict[str, str]) -> None:
    fields = {c.name for c in feed.columns}
    if any(v not in fields for v in mapping.values()):
        raise Problem(422, "unknown_portal_field", "The mapping refers to a field this feed does not have.")
    if len(set(mapping.values())) != len(mapping):
        raise Problem(422, "duplicate_target", "Two file columns are mapped to the same field.")


async def save_mapping(rc: RequestContext, feed: FeedDef, mapping: dict[str, str]) -> MappingOut:
    _need(rc, "data.upload")
    _check_fields(feed, mapping)
    await _store_mapping(rc, feed, mapping)
    return MappingOut(feed=feed.name, mapping=await _saved_mapping(rc, feed))


async def _store_mapping(rc: RequestContext, feed: FeedDef, mapping: dict[str, str]) -> None:
    """Replace the company's mapping for the feed. Unchanged mappings write nothing."""
    current = await _saved_mapping(rc, feed)
    if current == mapping:
        return
    scope = await company_scope(rc)
    await rc.session.execute(
        text(
            "UPDATE column_mappings SET deleted_at = now() WHERE company_id = :c AND feed = :f"
            " AND deleted_at IS NULL"
        ),
        {"c": scope.company_id, "f": feed.name},
    )
    for source, field in mapping.items():
        await rc.session.execute(
            text(
                "INSERT INTO column_mappings (group_id, company_id, feed, source_column, portal_field)"
                " VALUES (:g, :c, :f, :s, :p)"
            ),
            {"g": scope.group_id, "c": scope.company_id, "f": feed.name, "s": source, "p": field},
        )
    await rc.audit(
        "column_mappings.save", "column_mappings", None,
        before={"columns": len(current)}, after={"feed": feed.name, "columns": len(mapping)},
        company_id=scope.company_id,
    )  # fmt: skip


def _prefill(feed: FeedDef, headers: Iterable[str], saved: dict[str, str]) -> dict[str, str]:
    """Name matching first, then the saved mapping wins for the columns it knows."""
    present = list(headers)
    chosen = suggest_mapping(feed, present)
    for source, field in saved.items():
        if source in present:
            chosen = {s: f for s, f in chosen.items() if f != field and s != source}
            chosen[source] = field
    return chosen


# ---- reading and checking a file ----------------------------------------------------------------------


async def _read(rc: RequestContext, files: FileReader, document_id: UUID) -> tuple[bytes, str]:
    stored = await files.read(rc, document_id, max_bytes=Limits().max_file_bytes)
    return stored.content, stored.file_name


def _parse(content: bytes, name: str) -> RawTable:
    try:
        return read_table(content, name)
    except DataUploadError as exc:
        raise _problem(exc) from None


def _check_template(table: RawTable, feed: FeedDef) -> None:
    if table.stamp is None:
        return
    if table.stamp.feed != feed.name:
        raise Problem(422, "wrong_feed", f"This file is the template for the '{table.stamp.feed}' feed.")
    if table.stamp.version != feed.version:
        raise _problem(TemplateOutdatedError(table.stamp.version, feed.version))


async def inspect_file(rc: RequestContext, files: FileReader, feed: FeedDef, body: InspectIn) -> InspectOut:
    _need(rc, "data.upload")
    rc.require_company()
    content, name = await _read(rc, files, body.document_id)
    table = await asyncio.to_thread(_parse, content, name)
    _check_template(table, feed)
    saved = await _saved_mapping(rc, feed)
    return InspectOut(
        file_name=name,
        headers=list(table.headers),
        rows=len(table.rows),
        portal_fields=[c.name for c in feed.columns],
        required_fields=[c.name for c in feed.columns if c.required],
        suggested_mapping=_prefill(feed, table.headers, saved),
        template_version=table.stamp.version if table.stamp else None,
        current_template_version=feed.version,
    )


# ---- upload: validate, then load everything or nothing --------------------------------------------------


async def _reference(
    rc: RequestContext, plant_id: UUID | None
) -> tuple[ValidationContext, dict[str, UUID], dict[tuple[str, str], tuple[UUID, UUID]]]:
    """Known plants and storage locations as the signed-in user may see them (RLS), optionally one plant."""
    company = rc.require_company()
    plants = (
        await rc.session.execute(
            text("SELECT id, erp_plant_code FROM plants WHERE company_id = :c AND deleted_at IS NULL"),
            {"c": company},
        )
    ).all()
    locs = (
        await rc.session.execute(
            text(
                "SELECT s.id, s.plant_id, p.erp_plant_code, s.erp_code FROM storage_locations s"
                " JOIN plants p ON p.id = s.plant_id WHERE s.company_id = :c AND s.deleted_at IS NULL"
                " AND p.deleted_at IS NULL"
            ),
            {"c": company},
        )
    ).all()
    plant_ids = {p.erp_plant_code: p.id for p in plants if plant_id is None or p.id == plant_id}
    sloc_ids = {
        (s.erp_plant_code, s.erp_code): (s.id, s.plant_id) for s in locs if s.erp_plant_code in plant_ids
    }
    ctx = ValidationContext(frozenset(plant_ids), frozenset(sloc_ids))
    return ctx, plant_ids, sloc_ids


def _check_and_validate(
    content: bytes, name: str, feed: FeedDef, mapping: dict[str, str] | None, saved: dict[str, str],
    ctx: ValidationContext,
) -> tuple[Accepted | Rejected, dict[str, str]]:  # fmt: skip
    table = _parse(content, name)
    _check_template(table, feed)
    chosen = mapping if mapping is not None else _prefill(feed, table.headers, saved)
    try:
        mapped = apply_mapping(table, feed, chosen)
    except MappingError as exc:
        raise Problem(422, exc.code, exc.message) from None
    except DataUploadError as exc:
        raise _problem(exc) from None
    return validate(mapped, ctx), chosen


def _error_json(result: Rejected) -> str:
    items: list[dict[str, JsonValue]] = [
        {"row": e.row, "column": e.column, "code": e.code, "message": e.message, "value": e.value}
        for e in result.errors
    ]
    if result.truncated:  # the column holds an array, so the cap is recorded as a final marker element
        items.append({"truncated": True, "error_count": result.error_count})
    return json.dumps(items)


def _errors_out(items: Iterable[RowError]) -> list[RowErrorOut]:
    return [
        RowErrorOut(row=e.row, column=e.column, code=e.code, message=e.message, value=e.value) for e in items
    ]


async def upload(
    rc: RequestContext, files: FileReader, feed: FeedDef, body: UploadIn, today: date | None = None
) -> UploadResult:
    _need(rc, "data.upload")
    scope = await company_scope(rc)
    if body.as_on_date > (today or await today_ist(rc)):
        raise Problem(422, "as_on_in_future", "The as-on date cannot be in the future.")
    if rc.ctx.plant_ids is not None:  # a plant-restricted user: rows without a plant are not theirs to write
        if feed.name == "org":
            raise forbidden()
        if body.plant_id is None:
            raise Problem(422, "plant_scope_required", "Choose the plant this file is for.")
    if body.plant_id is not None:
        if feed.name == "org":
            raise Problem(422, "plant_scope_not_allowed", "The organisation feed covers all plants.")
        found = await rc.session.execute(
            text("SELECT 1 FROM plants WHERE id = :i AND company_id = :c AND deleted_at IS NULL"),
            {"i": body.plant_id, "c": scope.company_id},
        )
        if found.first() is None:
            raise not_found()
    content, name = await _read(rc, files, body.document_id)
    ctx, plant_ids, sloc_ids = await _reference(rc, body.plant_id)
    saved = await _saved_mapping(rc, feed)
    result, mapping = await asyncio.to_thread(
        _check_and_validate, content, name, feed, body.mapping, saved, ctx
    )
    if body.validate_only:
        return _result(result, "validated", None, 0)
    run_id = uuid4()
    if isinstance(result, Rejected):
        await _insert_run(rc, run_id, feed, body, "rejected", result.rows_total, _error_json(result))
        await rc.audit(
            "sync_runs.reject", "sync_runs", run_id, company_id=scope.company_id,
            after=_audit(feed, body, "rejected", result.rows_total, 0, result.error_count),
        )  # fmt: skip
        return _result(result, "rejected", run_id, 0)
    await _insert_run(rc, run_id, feed, body, "validating", result.row_count, "[]")
    if feed.name == "org":
        await _load_org(rc, result.rows)
    elif feed.name == "assets":
        await _load_assets(rc, result.rows, plant_ids, run_id, body.as_on_date)
    else:
        await _load_inventory(rc, result.rows, sloc_ids, run_id, body.as_on_date)
    await rc.session.execute(
        text("UPDATE sync_runs SET status = 'loaded', rows_loaded = :n WHERE id = :i"),
        {"n": result.row_count, "i": run_id},
    )
    await _store_mapping(rc, feed, mapping)
    await _ensure_connection(rc, feed, body.plant_id)
    await rc.audit(
        "sync_runs.load", "sync_runs", run_id, company_id=scope.company_id,
        after=_audit(feed, body, "loaded", result.row_count, result.row_count, 0),
    )  # fmt: skip
    return _result(result, "loaded", run_id, result.row_count)


def _audit(
    feed: FeedDef, body: UploadIn, status: str, total: int, loaded: int, errors: int
) -> dict[str, JsonValue]:
    return {
        "feed": feed.name, "status": status, "as_on_date": body.as_on_date.isoformat(),
        "plant_id": str(body.plant_id) if body.plant_id else None, "rows_total": total,
        "rows_loaded": loaded, "error_count": errors, "file_document_id": str(body.document_id),
    }  # fmt: skip


def _result(
    result: Accepted | Rejected, status: Literal["loaded", "rejected", "validated"], run: UUID | None,
    loaded: int,
) -> UploadResult:  # fmt: skip
    if isinstance(result, Accepted):
        return UploadResult(
            status=status, sync_run_id=run, rows_total=result.row_count, rows_loaded=loaded,
            error_count=0, errors=[], truncated=False, error_report_url=None,
        )  # fmt: skip
    url = f"/api/v1/erp/sync-runs/{run}/errors.xlsx" if run else None
    return UploadResult(
        status=status, sync_run_id=run, rows_total=result.rows_total, rows_loaded=0,
        error_count=result.error_count, errors=_errors_out(result.errors[:PREVIEW_ERRORS]),
        truncated=result.truncated, error_report_url=url,
    )  # fmt: skip


async def _insert_run(
    rc: RequestContext, run_id: UUID, feed: FeedDef, body: UploadIn,
    status: str, total: int, errors: str,
) -> None:  # fmt: skip
    scope = await company_scope(rc)
    await rc.session.execute(
        text(
            "INSERT INTO sync_runs (id, group_id, company_id, plant_id, feed, source, file_document_id,"
            " uploaded_by, as_on_date, rows_total, status, errors) VALUES (:i, :g, :c, :p, :f, 'upload',"
            " :d, :u, :a, :t, :s, CAST(:e AS jsonb))"
        ),
        {
            "i": run_id, "g": scope.group_id, "c": scope.company_id, "p": body.plant_id, "f": feed.name,
            "d": body.document_id, "u": rc.principal.user_id, "a": body.as_on_date, "t": total,
            "s": status, "e": errors,
        },
    )  # fmt: skip


async def _ensure_connection(rc: RequestContext, feed: FeedDef, plant_id: UUID | None) -> None:
    """One connection row per feed and plant scope: the target of the monthly upload reminder."""
    scope = await company_scope(rc)
    await rc.session.execute(
        text(
            "INSERT INTO erp_connections (group_id, company_id, plant_id, feed) VALUES (:g, :c, :p, :f)"
            " ON CONFLICT (company_id, feed, plant_id) WHERE deleted_at IS NULL DO NOTHING"
        ),
        {"g": scope.group_id, "c": scope.company_id, "p": plant_id, "f": feed.name},
    )


# ---- loading rows -------------------------------------------------------------------------------------


def _s(row: Row, key: str) -> str:
    v = row[key]
    if not isinstance(v, str):
        raise TypeError(key)
    return v


def _o(row: Row, key: str) -> str | None:
    v = row[key]
    if v is not None and not isinstance(v, str):
        raise TypeError(key)
    return v


def _d(row: Row, key: str) -> Decimal:
    v = row[key]
    if not isinstance(v, Decimal):
        raise TypeError(key)
    return v


def _chunks(rows: Sequence[Row]) -> Iterable[Sequence[Row]]:
    for i in range(0, len(rows), BATCH):
        yield rows[i : i + BATCH]


async def _load_org(rc: RequestContext, rows: Sequence[Row]) -> None:
    """Plants and storage locations are created or updated from the file; none are removed."""
    scope = await company_scope(rc)
    plants: dict[str, tuple[str, str | None]] = {}
    for r in rows:
        plants.setdefault(_s(r, "plant_code"), (_s(r, "plant_name"), _o(r, "plant_address")))
    g, c = scope.group_id, scope.company_id
    await rc.session.execute(
        text(
            "INSERT INTO plants (group_id, company_id, erp_plant_code, name, address)"
            " SELECT CAST(:g AS uuid), CAST(:c AS uuid), u.code, u.name, u.address"
            " FROM unnest(CAST(:code AS text[]), CAST(:name AS text[]), CAST(:addr AS text[]))"
            " AS u(code, name, address)"
            " ON CONFLICT (company_id, erp_plant_code) WHERE deleted_at IS NULL"
            " DO UPDATE SET name = EXCLUDED.name, address = coalesce(EXCLUDED.address, plants.address)"
        ),
        {
            "g": g, "c": c, "code": list(plants), "name": [v[0] for v in plants.values()],
            "addr": [v[1] for v in plants.values()],
        },
    )  # fmt: skip
    locs = [r for r in rows if _o(r, "storage_location_code") is not None]
    for chunk in _chunks(locs):
        await rc.session.execute(
            text(
                "INSERT INTO storage_locations (group_id, company_id, plant_id, erp_code, name)"
                " SELECT CAST(:g AS uuid), CAST(:c AS uuid), p.id, u.code, u.name"
                " FROM unnest(CAST(:plant AS text[]), CAST(:code AS text[]), CAST(:name AS text[]))"
                " AS u(plant, code, name)"
                " JOIN plants p ON p.company_id = :c AND p.erp_plant_code = u.plant"
                " AND p.deleted_at IS NULL"
                " ON CONFLICT (plant_id, erp_code) WHERE deleted_at IS NULL"
                " DO UPDATE SET name = EXCLUDED.name"
            ),
            {
                "g": g, "c": c, "plant": [_s(r, "plant_code") for r in chunk],
                "code": [_s(r, "storage_location_code") for r in chunk],
                "name": [_s(r, "storage_location_name") for r in chunk],
            },
        )  # fmt: skip


async def _load_assets(
    rc: RequestContext, rows: Sequence[Row], plant_ids: dict[str, UUID], run_id: UUID, as_on: date
) -> None:
    scope = await company_scope(rc)
    for chunk in _chunks(rows):
        await rc.session.execute(
            text(
                "INSERT INTO assets (group_id, company_id, plant_id, erp_asset_no, asset_class,"
                " description, acquisition_value, book_value, as_on_date, sync_run_id)"
                " SELECT CAST(:g AS uuid), CAST(:c AS uuid), u.plant, u.no, u.cls, u.descr, u.acq, u.book,"
                " CAST(:a AS date), CAST(:r AS uuid)"
                " FROM unnest(CAST(:plant AS uuid[]), CAST(:no AS text[]), CAST(:cls AS text[]),"
                " CAST(:descr AS text[]), CAST(:acq AS numeric[]), CAST(:book AS numeric[]))"
                " AS u(plant, no, cls, descr, acq, book)"
            ),
            {
                "g": scope.group_id, "c": scope.company_id, "a": as_on, "r": run_id,
                "plant": [plant_ids[_s(r, "plant_code")] for r in chunk],
                "no": [_s(r, "erp_asset_no") for r in chunk],
                "cls": [_s(r, "asset_class") for r in chunk],
                "descr": [_s(r, "description") for r in chunk],
                "acq": [_d(r, "acquisition_value") for r in chunk],
                "book": [_d(r, "book_value") for r in chunk],
            },
        )  # fmt: skip


async def _load_inventory(
    rc: RequestContext, rows: Sequence[Row], sloc_ids: dict[tuple[str, str], tuple[UUID, UUID]],
    run_id: UUID, as_on: date,
) -> None:  # fmt: skip
    scope = await company_scope(rc)
    for chunk in _chunks(rows):
        keys = [sloc_ids[(_s(r, "plant_code"), _s(r, "storage_location_code"))] for r in chunk]
        await rc.session.execute(
            text(
                "INSERT INTO stock_valuations (group_id, company_id, plant_id, storage_location_id,"
                " category, material, quantity, value, as_on_date, sync_run_id)"
                " SELECT CAST(:g AS uuid), CAST(:c AS uuid), u.plant, u.loc, u.cat, u.mat, u.qty, u.val,"
                " CAST(:a AS date), CAST(:r AS uuid)"
                " FROM unnest(CAST(:plant AS uuid[]), CAST(:loc AS uuid[]), CAST(:cat AS text[]),"
                " CAST(:mat AS text[]), CAST(:qty AS numeric[]), CAST(:val AS numeric[]))"
                " AS u(plant, loc, cat, mat, qty, val)"
            ),
            {
                "g": scope.group_id, "c": scope.company_id, "a": as_on, "r": run_id,
                "plant": [k[1] for k in keys], "loc": [k[0] for k in keys],
                "cat": [_s(r, "category") for r in chunk], "mat": [_o(r, "material") for r in chunk],
                "qty": [_d(r, "quantity") for r in chunk], "val": [_d(r, "value") for r in chunk],
            },
        )  # fmt: skip


# ---- sync runs ------------------------------------------------------------------------------------------


def _run(r: object) -> SyncRunOut:
    return SyncRunOut(**r._mapping)  # type: ignore[attr-defined]


async def list_runs(rc: RequestContext, limit: int, cursor: str | None, feed: str | None) -> SyncRunPage:
    _need(rc, "data.upload", "reports.view")
    rows = (
        await rc.session.execute(
            text(
                f"SELECT {_RUN_COLS} FROM sync_runs r WHERE r.company_id = :c AND r.deleted_at IS NULL"  # noqa: S608  # nosec B608
                " AND (CAST(:f AS text) IS NULL OR r.feed = :f)" + _PAGE.format(c="r")
            ),
            {"c": rc.require_company(), "f": feed, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return SyncRunPage(items=[_run(r) for r in page.items], next_cursor=page.next_cursor)


async def get_run(rc: RequestContext, run_id: UUID) -> SyncRunOut:
    _need(rc, "data.upload", "reports.view")
    row = (
        await rc.session.execute(
            text(
                f"SELECT {_RUN_COLS} FROM sync_runs r WHERE r.id = :i AND r.company_id = :c"  # noqa: S608  # nosec B608
                " AND r.deleted_at IS NULL"
            ),
            {"i": run_id, "c": rc.require_company()},
        )
    ).first()
    if row is None:
        raise not_found()
    return _run(row)


async def error_report(rc: RequestContext, run_id: UUID) -> bytes:
    _need(rc, "data.upload")
    row = (
        await rc.session.execute(
            text(
                "SELECT feed, errors FROM sync_runs WHERE id = :i AND company_id = :c AND deleted_at IS NULL"
            ),
            {"i": run_id, "c": rc.require_company()},
        )
    ).first()
    if row is None:
        raise not_found()
    stored = cast("list[dict[str, object]]", row.errors)
    errors = [
        RowError(
            row=int(cast(int, e["row"])), column=cast("str | None", e["column"]), code=str(e["code"]),
            message=str(e["message"]), value=cast("str | None", e.get("value")),
        )
        for e in stored
        if "row" in e
    ]  # fmt: skip
    truncated = any(e.get("truncated") for e in stored)
    return await asyncio.to_thread(error_report_xlsx, get_feed(row.feed), errors, truncated=truncated)
