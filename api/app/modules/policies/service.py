"""Policies: register, coverage lines, premium schedule and premium payments.

Reading needs `policies.view` (a platform person reads only where a support grant lets RLS show the rows).
Changing a policy needs `policies.edit`, recording a payment needs `premiums.record`; platform people do
neither.
Row visibility, plant restriction and company scope are enforced by RLS, never by these checks alone."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import text

from app.core.errors import Problem
from app.core.pagination import make_page
from app.core.session import RequestContext
from app.modules.common import forbidden, not_found
from app.modules.erp.service import _status, today_ist
from app.modules.policies import rules
from app.modules.policies.schemas import (
    CoverageIn,
    CoverageLineOut,
    CoverageResultOut,
    InstalmentOut,
    InstalmentUpdate,
    PaymentIn,
    PolicyIn,
    PolicyOut,
    PolicyPage,
    PolicySummary,
    PolicyUpdate,
)
from app.modules.tenancy.service import _PAGE, page_args
from app.modules.users.service import Scope, company_scope

_SUMMARY = (
    "p.id, p.policy_no, p.policy_type_id, t.name AS type_name, p.insurer_id, i.name AS insurer_name,"
    " p.period_from, p.period_to, p.sum_insured, p.premium_total, p.status, p.created_at,"
    " COALESCE((SELECT array_agg(DISTINCT pc.plant_id) FROM policy_coverage pc"
    "   WHERE pc.policy_id = p.id AND pc.deleted_at IS NULL), '{}') AS plant_ids"
)
_DETAIL = (
    _SUMMARY + ", t.code AS type_code, t.register_only, t.erp_feeds, p.broker, p.renewal_date, p.deductible,"
    " p.premium_frequency, p.intimation_days, p.document_days, p.survey_days, p.coordinator_user_id,"
    " p.insurer_claims_email, p.renewed_from_policy_id"
)
_FROM = (
    " FROM policies p JOIN policy_types t ON t.id = p.policy_type_id JOIN insurers i ON i.id = p.insurer_id"
)
# Columns a PATCH may set. The names are fixed here, so the SET clause never carries caller text.
_EDITABLE = (
    "policy_no", "insurer_id", "broker", "period_from", "period_to", "renewal_date", "sum_insured",
    "deductible",
    "premium_total", "premium_frequency", "intimation_days", "document_days", "survey_days",
    "coordinator_user_id", "insurer_claims_email", "status",
)  # fmt: skip
_NOT_NULL = {
    "policy_no", "insurer_id", "period_from", "period_to", "sum_insured", "deductible", "premium_total",
    "premium_frequency", "status",
}  # fmt: skip
_SCHEDULE = {"period_from", "period_to", "premium_total", "premium_frequency"}


def _json(values: dict[str, Any]) -> dict[str, JsonValue]:
    """Audit payloads are JSON: money and dates become text, nothing else changes."""
    out: dict[str, JsonValue] = {}
    for k, v in values.items():
        out[k] = v if v is None or isinstance(v, bool | int | str) else str(v)
    return out


def _need_view(rc: RequestContext) -> None:
    if rc.principal.tier != "platform" and "policies.view" not in rc.principal.permissions:
        raise forbidden()


def _need(rc: RequestContext, code: str) -> None:
    if rc.principal.tier == "platform" or code not in rc.principal.permissions:
        raise forbidden()


# ---- reading -----------------------------------------------------------------------------------------


async def list_policies(
    rc: RequestContext, limit: int, cursor: str | None, *, policy_type_id: UUID | None,
    insurer_id: UUID | None,
    plant_id: UUID | None, status: str | None, q: str | None,
) -> PolicyPage:  # fmt: skip
    _need_view(rc)
    rows = (
        await rc.session.execute(
            text(
                f"SELECT {_SUMMARY}{_FROM} WHERE p.deleted_at IS NULL AND p.company_id = :c"  # noqa: S608  # nosec B608
                " AND (CAST(:t AS uuid) IS NULL OR p.policy_type_id = :t)"
                " AND (CAST(:i AS uuid) IS NULL OR p.insurer_id = :i)"
                " AND (CAST(:s AS text) IS NULL OR p.status = :s)"
                " AND (CAST(:q AS text) IS NULL OR strpos(lower(p.policy_no), lower(:q)) > 0)"
                " AND (CAST(:pl AS uuid) IS NULL OR EXISTS (SELECT 1 FROM policy_coverage x"
                "   WHERE x.policy_id = p.id AND x.plant_id = :pl AND x.deleted_at IS NULL))"
                + _PAGE.format(c="p")
            ),
            {
                "c": rc.require_company(), "t": policy_type_id, "i": insurer_id, "s": status, "q": q,
                "pl": plant_id, **page_args(cursor, limit),
            },
        )
    ).all()  # fmt: skip
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return PolicyPage(items=[PolicySummary(**r._mapping) for r in page.items], next_cursor=page.next_cursor)


async def _load_results(
    rc: RequestContext, company: UUID, policy_sum: Decimal, lines: Sequence[Any]
) -> dict[str, tuple[rules.Result, CoverageResultOut]]:
    """The coverage check for every line, from the latest loaded stock and asset values of its plant."""
    if not lines:
        return {}
    plants = list({r.plant_id for r in lines})
    stock = (
        await rc.session.execute(
            text(
                "SELECT s.plant_id, s.storage_location_id, s.category, sum(s.value) AS value, s.as_on_date"
                " FROM stock_valuations s WHERE s.company_id = :c AND s.deleted_at IS NULL"
                " AND s.plant_id = ANY(CAST(:p AS uuid[]))"
                " AND s.as_on_date = (SELECT max(x.as_on_date) FROM stock_valuations x"
                "   WHERE x.plant_id = s.plant_id AND x.deleted_at IS NULL)"
                " GROUP BY s.plant_id, s.storage_location_id, s.category, s.as_on_date"
            ),
            {"c": company, "p": plants},
        )
    ).all()
    assets = (
        await rc.session.execute(
            text(
                "SELECT a.plant_id, a.asset_class, sum(a.book_value) AS book_value, a.as_on_date"
                " FROM assets a WHERE a.company_id = :c AND a.deleted_at IS NULL"
                " AND a.plant_id = ANY(CAST(:p AS uuid[]))"
                " AND a.as_on_date = (SELECT max(x.as_on_date) FROM assets x"
                "   WHERE x.plant_id = a.plant_id AND x.deleted_at IS NULL)"
                " GROUP BY a.plant_id, a.asset_class, a.as_on_date"
            ),
            {"c": company, "p": plants},
        )
    ).all()
    results = rules.check_coverage(
        [
            rules.Line(
                key=str(r.id), plant_id=r.plant_id, basis=r.basis, sum_insured=r.sum_insured,
                storage_location_id=r.storage_location_id, stock_category=r.stock_category,
                asset_class=r.asset_class,
            )
            for r in lines
        ],
        policy_sum,
        [rules.StockRow(r.plant_id, r.storage_location_id, r.category, r.value, r.as_on_date) for r in stock],
        [rules.AssetRow(r.plant_id, r.asset_class, r.book_value, r.as_on_date) for r in assets],
    )  # fmt: skip
    today = await today_ist(rc)
    out: dict[str, tuple[rules.Result, CoverageResultOut]] = {}
    for res in results:
        freshness: Literal["synced", "stale"] | None
        if res.as_on is None:
            freshness, label, days_old = None, "No data", None
        else:
            freshness, label, days_old = _status(res.as_on, today)
        dto = CoverageResultOut(
            status=res.status, sum_insured=res.sum_insured, value=res.value, gap=res.gap,
            as_on_date=res.as_on,
            freshness=freshness, label=label, days_old=days_old, shared=res.shared,
        )  # fmt: skip
        for key in res.keys:
            out[key] = (res, dto)
    return out


async def get(rc: RequestContext, policy_id: UUID) -> PolicyOut:
    _need_view(rc)
    return await _read(rc, policy_id)


async def _read(rc: RequestContext, policy_id: UUID) -> PolicyOut:
    row = (
        await rc.session.execute(
            text(f"SELECT {_DETAIL}, p.company_id{_FROM} WHERE p.id = :i AND p.deleted_at IS NULL"),  # nosec B608
            {"i": policy_id},
        )
    ).first()
    if row is None:
        raise not_found()
    lines = (
        await rc.session.execute(
            text(
                "SELECT pc.id, pc.plant_id, pl.erp_plant_code AS plant_code, pc.basis,"
                " pc.storage_location_id,"
                " pc.asset_class, pc.stock_category, pc.sum_insured FROM policy_coverage pc"
                " JOIN plants pl ON pl.id = pc.plant_id WHERE pc.policy_id = :i AND pc.deleted_at IS NULL"
                " ORDER BY pl.erp_plant_code, pc.basis, pc.created_at, pc.id"
            ),
            {"i": policy_id},
        )
    ).all()
    instalments = (
        await rc.session.execute(
            text(
                "SELECT id, instalment_no, due_date, amount, paid_on, payment_ref, receipt_document_id"
                " FROM premium_instalments WHERE policy_id = :i AND deleted_at IS NULL ORDER BY instalment_no"
            ),
            {"i": policy_id},
        )
    ).all()
    checked = {} if row.register_only else await _load_results(rc, row.company_id, row.sum_insured, lines)
    head = {k: v for k, v in row._mapping.items() if k != "company_id"}
    return PolicyOut(
        **head,
        coverage=[
            CoverageLineOut(
                id=ln.id, plant_id=ln.plant_id, plant_code=ln.plant_code, basis=ln.basis,
                storage_location_id=ln.storage_location_id, asset_class=ln.asset_class,
                stock_category=ln.stock_category, sum_insured=ln.sum_insured,
                result=checked[str(ln.id)][1] if str(ln.id) in checked else None,
            )
            for ln in lines
        ],
        instalments=[InstalmentOut(**i._mapping) for i in instalments],
    )  # fmt: skip


# ---- validation ---------------------------------------------------------------------------------------


async def _type_of(rc: RequestContext, type_id: UUID) -> Any:
    row = (
        await rc.session.execute(
            text(
                "SELECT id, code, register_only, erp_feeds FROM policy_types"
                " WHERE id = :i AND deleted_at IS NULL"
            ),
            {"i": type_id},
        )
    ).first()
    if row is None:
        raise Problem(422, "unknown_policy_type", "Choose a policy type from the list.")
    return row


async def _check_insurer(rc: RequestContext, insurer_id: UUID) -> None:
    row = await rc.session.execute(
        text("SELECT 1 FROM insurers WHERE id = :i AND deleted_at IS NULL"), {"i": insurer_id}
    )
    if row.first() is None:
        raise Problem(422, "unknown_insurer", "Choose an insurer from the list.")


async def _check_people(
    rc: RequestContext, scope: Scope, coordinator: UUID | None, renewed_from: UUID | None, own_id: UUID | None
) -> None:
    if coordinator is not None:
        row = await rc.session.execute(
            text("SELECT 1 FROM users WHERE id = :u AND company_id = :c AND deleted_at IS NULL"),
            {"u": coordinator, "c": scope.company_id},
        )
        if row.first() is None:
            raise Problem(422, "unknown_coordinator", "Choose a coordinator from this company.")
    if renewed_from is not None:
        row = await rc.session.execute(
            text(
                "SELECT 1 FROM policies WHERE id = :p AND company_id = :c AND deleted_at IS NULL AND id <> :o"
            ),
            {"p": renewed_from, "c": scope.company_id, "o": own_id or uuid4()},
        )
        if row.first() is None:
            raise Problem(422, "unknown_policy", "The policy being renewed was not found in this company.")


async def _normalise_lines(
    rc: RequestContext, scope: Scope, ptype: Any, lines: Sequence[CoverageIn]
) -> list[CoverageIn]:
    """Rules of spec 8.2: the type decides which bases are allowed; every plant and location must be this
    company's and visible to the caller; a location must belong to the line's plant."""
    if not lines:
        return []
    if ptype.register_only:
        raise Problem(
            422, "coverage_not_allowed", "This policy type is a register only and has no coverage lines."
        )
    feeds = set(ptype.erp_feeds)
    fixed: list[CoverageIn] = []
    for ln in lines:
        needed = "inventory" if ln.basis == "stock" else "assets"
        if needed not in feeds:
            raise Problem(422, "basis_not_allowed", "This policy type does not cover that kind of value.")
        if ln.basis == "asset" and (ln.stock_category or ln.storage_location_id):
            raise Problem(422, "invalid_line", "An asset line has no stock category or storage location.")
        if ln.basis == "stock" and ln.asset_class:
            raise Problem(422, "invalid_line", "A stock line has no asset class.")
        if ptype.code == "GIP" and ln.basis == "stock":
            if ln.stock_category not in (None, "WIP"):
                raise Problem(422, "invalid_line", "Goods in process cover work in progress only.")
            ln = ln.model_copy(update={"stock_category": "WIP"})
        fixed.append(ln)
    plants = list({ln.plant_id for ln in fixed})
    seen = (
        (
            await rc.session.execute(
                text(
                    "SELECT id FROM plants WHERE id = ANY(CAST(:p AS uuid[])) AND company_id = :c"
                    " AND deleted_at IS NULL"
                ),
                {"p": plants, "c": scope.company_id},
            )
        )
        .scalars()
        .all()
    )
    if set(seen) != set(plants):
        raise Problem(422, "unknown_plant", "A coverage line names a plant that is not in this company.")
    locations = list({ln.storage_location_id for ln in fixed if ln.storage_location_id})
    if locations:
        owners: dict[UUID, UUID] = dict(
            (
                await rc.session.execute(
                    text(
                        "SELECT id, plant_id FROM storage_locations WHERE id = ANY(CAST(:l AS uuid[]))"
                        " AND company_id = :c AND deleted_at IS NULL"
                    ),
                    {"l": locations, "c": scope.company_id},
                )
            ).all()
        )
        for ln in fixed:
            if ln.storage_location_id and owners.get(ln.storage_location_id) != ln.plant_id:
                raise Problem(
                    422, "unknown_location", "A storage location does not belong to the line's plant."
                )
    return fixed


# ---- writing ------------------------------------------------------------------------------------------


async def _insert_lines(
    rc: RequestContext, scope: Scope, policy_id: UUID, lines: Sequence[CoverageIn]
) -> None:
    for ln in lines:
        await rc.session.execute(
            text(
                "INSERT INTO policy_coverage (group_id, company_id, plant_id, policy_id, storage_location_id,"
                " asset_class, stock_category, basis, sum_insured)"
                " VALUES (:g, :c, :pl, :p, :loc, :ac, :sc, :b, :s)"
            ),
            {
                "g": scope.group_id, "c": scope.company_id, "pl": ln.plant_id, "p": policy_id,
                "loc": ln.storage_location_id, "ac": ln.asset_class, "sc": ln.stock_category, "b": ln.basis,
                "s": ln.sum_insured,
            },
        )  # fmt: skip


async def _insert_schedule(
    rc: RequestContext, scope: Scope, policy_id: UUID, total: Decimal, frequency: str, start: date, end: date
) -> int:
    schedule = rules.build_schedule(total, frequency, start, end)
    for item in schedule:
        await rc.session.execute(
            text(
                "INSERT INTO premium_instalments (group_id, company_id, policy_id, instalment_no, due_date,"
                " amount)"
                " VALUES (:g, :c, :p, :n, :d, :a)"
            ),
            {
                "g": scope.group_id,
                "c": scope.company_id,
                "p": policy_id,
                "n": item.no,
                "d": item.due,
                "a": item.amount,
            },
        )
    return len(schedule)


def _line_json(lines: Sequence[CoverageIn]) -> JsonValue:
    return [_json(ln.model_dump(mode="python")) for ln in lines]


async def create(rc: RequestContext, body: PolicyIn) -> PolicyOut:
    _need(rc, "policies.edit")
    scope = await company_scope(rc)
    ptype = await _type_of(rc, body.policy_type_id)
    await _check_insurer(rc, body.insurer_id)
    await _check_people(rc, scope, body.coordinator_user_id, body.renewed_from_policy_id, None)
    lines = await _normalise_lines(rc, scope, ptype, body.coverage)
    days = {
        "intimation_days": body.intimation_days,
        "document_days": body.document_days,
        "survey_days": body.survey_days,
    }
    if any(v is None for v in days.values()):
        # A default fills only what the editor left blank, and only now: a later change to the default never
        # reaches a saved policy (AC-09-32).
        d = (
            await rc.session.execute(
                text(
                    "SELECT intimation_days, document_days, survey_days FROM timeline_defaults"
                    " WHERE policy_type_id = :t AND insurer_id = :i AND deleted_at IS NULL"
                ),
                {"t": body.policy_type_id, "i": body.insurer_id},
            )
        ).first()
        if d is not None:
            days = {k: v if v is not None else d._mapping[k] for k, v in days.items()}
    pid = uuid4()
    await rc.session.execute(
        text(
            "INSERT INTO policies (id, group_id, company_id, policy_no, policy_type_id, insurer_id, broker,"
            " period_from, period_to, renewal_date, sum_insured, deductible, premium_total,"
            " premium_frequency,"
            " intimation_days, document_days, survey_days, coordinator_user_id, insurer_claims_email,"
            " renewed_from_policy_id, status)"
            " VALUES (:id, :g, :c, :no, :t, :i, :br, :pf, :pt, :rd, :si, :de, :pr, :fr, :d1, :d2, :d3, :co,"
            " :em, :rf, :st)"
        ),
        {
            "id": pid, "g": scope.group_id, "c": scope.company_id, "no": body.policy_no,
            "t": body.policy_type_id,
            "i": body.insurer_id, "br": body.broker, "pf": body.period_from, "pt": body.period_to,
            "rd": body.renewal_date, "si": body.sum_insured, "de": body.deductible, "pr": body.premium_total,
            "fr": body.premium_frequency, "d1": days["intimation_days"], "d2": days["document_days"],
            "d3": days["survey_days"], "co": body.coordinator_user_id, "em": body.insurer_claims_email,
            "rf": body.renewed_from_policy_id, "st": body.status,
        },
    )  # fmt: skip
    await _insert_lines(rc, scope, pid, lines)
    count = await _insert_schedule(
        rc, scope, pid, body.premium_total, body.premium_frequency, body.period_from, body.period_to
    )
    await rc.audit(
        "policies.create", "policies", pid,
        after={
            **_json(body.model_dump(mode="python", exclude={"coverage"})), **_json(days),
            "coverage": _line_json(lines), "instalments": count,
        },
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    return await _read(rc, pid)


async def update(rc: RequestContext, policy_id: UUID, body: PolicyUpdate) -> PolicyOut:
    _need(rc, "policies.edit")
    scope = await company_scope(rc)
    current = (
        await rc.session.execute(
            text(
                f"SELECT {', '.join(_EDITABLE)} FROM policies WHERE id = :i AND deleted_at IS NULL FOR UPDATE"  # noqa: S608  # nosec B608
            ),  # nosec B608
            {"i": policy_id},
        )
    ).first()
    if current is None:
        raise not_found()
    sent = {k: v for k, v in body.model_dump(mode="python").items() if k in body.model_fields_set}
    if any(sent.get(k, 0) is None for k in _NOT_NULL):
        raise Problem(422, "invalid_data", "A required field cannot be cleared.")
    changes = {k: v for k, v in sent.items() if current._mapping[k] != v}
    if not changes:
        return await _read(rc, policy_id)
    merged = {**current._mapping, **changes}
    if merged["period_to"] <= merged["period_from"]:
        raise Problem(422, "invalid_period", "The policy must end after it starts.")
    if "insurer_id" in changes:
        await _check_insurer(rc, changes["insurer_id"])
    if "coordinator_user_id" in changes:
        await _check_people(rc, scope, changes["coordinator_user_id"], None, policy_id)
    rebuild = bool(_SCHEDULE & changes.keys())
    if rebuild:
        paid = await rc.session.execute(
            text(
                "SELECT 1 FROM premium_instalments WHERE policy_id = :p AND deleted_at IS NULL"
                " AND paid_on IS NOT NULL LIMIT 1"
            ),
            {"p": policy_id},
        )
        if paid.first() is not None:
            raise Problem(
                409, "schedule_locked",
                "A premium has been paid, so the frequency, total and period can no longer change.",
            )  # fmt: skip
    sets = ", ".join(f"{k} = :{k}" for k in changes)
    await rc.session.execute(
        text(f"UPDATE policies SET {sets} WHERE id = :_id"),  # noqa: S608  # nosec B608
        {**changes, "_id": policy_id},
    )
    if rebuild:
        await rc.session.execute(
            text(
                "UPDATE premium_instalments SET deleted_at = now()"
                " WHERE policy_id = :p AND deleted_at IS NULL"
            ),
            {"p": policy_id},
        )
        await _insert_schedule(
            rc, scope, policy_id, merged["premium_total"], merged["premium_frequency"],
            merged["period_from"], merged["period_to"],
        )  # fmt: skip
    await rc.audit(
        "policies.update", "policies", policy_id,
        before=_json({k: current._mapping[k] for k in changes}), after=_json(changes),
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    return await _read(rc, policy_id)


async def replace_coverage(rc: RequestContext, policy_id: UUID, lines_in: Sequence[CoverageIn]) -> PolicyOut:
    _need(rc, "policies.edit")
    scope = await company_scope(rc)
    row = (
        await rc.session.execute(
            text(
                "SELECT t.code, t.register_only, t.erp_feeds FROM policies p"
                " JOIN policy_types t ON t.id = p.policy_type_id WHERE p.id = :i AND p.deleted_at IS NULL"
                " FOR UPDATE OF p"
            ),
            {"i": policy_id},
        )
    ).first()
    if row is None:
        raise not_found()
    lines = await _normalise_lines(rc, scope, row, lines_in)
    before = (
        await rc.session.execute(
            text(
                "SELECT plant_id, basis, storage_location_id, asset_class, stock_category, sum_insured"
                " FROM policy_coverage WHERE policy_id = :p AND deleted_at IS NULL ORDER BY created_at, id"
            ),
            {"p": policy_id},
        )
    ).all()
    await rc.session.execute(
        text("UPDATE policy_coverage SET deleted_at = now() WHERE policy_id = :p AND deleted_at IS NULL"),
        {"p": policy_id},
    )
    await _insert_lines(rc, scope, policy_id, lines)
    await rc.audit(
        "policies.coverage_replace", "policies", policy_id,
        before={"coverage": [_json(dict(r._mapping)) for r in before]},
        after={"coverage": _line_json(lines)},
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    return await _read(rc, policy_id)


async def _instalment(rc: RequestContext, policy_id: UUID, instalment_id: UUID, *, lock: str) -> Any:
    row = (
        await rc.session.execute(
            text(
                "SELECT id, instalment_no, due_date, amount, paid_on, payment_ref, receipt_document_id"
                " FROM premium_instalments WHERE id = :i AND policy_id = :p AND deleted_at IS NULL"
            ),
            {"i": instalment_id, "p": policy_id},
        )
    ).first()
    if row is None:
        raise not_found()
    # Serialise with a schedule rebuild: it holds the policy row FOR UPDATE.
    locked = await rc.session.execute(
        text(f"SELECT 1 FROM policies WHERE id = :p FOR {lock}"),  # noqa: S608  # nosec B608
        {"p": policy_id},
    )
    if locked.first() is None:
        raise not_found()
    return row


async def update_instalment(
    rc: RequestContext, policy_id: UUID, instalment_id: UUID, body: InstalmentUpdate
) -> InstalmentOut:
    _need(rc, "policies.edit")
    scope = await company_scope(rc)
    row = await _instalment(rc, policy_id, instalment_id, lock="SHARE")
    if row.paid_on is not None:
        raise Problem(409, "already_paid", "A paid instalment cannot be changed.")
    sent = {k: v for k, v in body.model_dump(mode="python").items() if k in body.model_fields_set}
    if any(v is None for v in sent.values()):
        raise Problem(422, "invalid_data", "A date and an amount are required.")
    changes = {k: v for k, v in sent.items() if row._mapping[k] != v}
    if changes:
        sets = ", ".join(f"{k} = :{k}" for k in changes)
        await rc.session.execute(
            text(f"UPDATE premium_instalments SET {sets} WHERE id = :_id AND paid_on IS NULL"),  # noqa: S608  # nosec B608
            {**changes, "_id": instalment_id},
        )
        await rc.audit(
            "policies.instalment_update", "premium_instalments", instalment_id,
            before=_json({k: row._mapping[k] for k in changes}), after=_json(changes),
            company_id=scope.company_id, group_id=scope.group_id,
        )  # fmt: skip
    return await _one_instalment(rc, instalment_id)


async def record_payment(
    rc: RequestContext, policy_id: UUID, instalment_id: UUID, body: PaymentIn
) -> InstalmentOut:
    _need(rc, "premiums.record")
    scope = await company_scope(rc)
    row = await _instalment(rc, policy_id, instalment_id, lock="SHARE")
    if row.paid_on is not None:
        raise Problem(409, "already_paid", "This instalment has already been recorded as paid.")
    if body.receipt_document_id is not None:
        doc = await rc.session.execute(
            text(
                "SELECT 1 FROM documents WHERE id = :d AND owner_type = 'policy' AND owner_id = :p"
                " AND scan_status = 'clean' AND deleted_at IS NULL"
            ),
            {"d": body.receipt_document_id, "p": policy_id},
        )
        if doc.first() is None:
            raise Problem(422, "unknown_document", "The receipt must be a document attached to this policy.")
    done = await rc.session.execute(
        text(
            "UPDATE premium_instalments SET paid_on = :d, payment_ref = :r, receipt_document_id = :x"
            " WHERE id = :i AND paid_on IS NULL"
        ),
        {"d": body.paid_on, "r": body.payment_ref, "x": body.receipt_document_id, "i": instalment_id},
    )
    if done.rowcount == 0:  # type: ignore[attr-defined]
        raise Problem(409, "already_paid", "This instalment has already been recorded as paid.")
    await rc.audit(
        "premiums.record", "premium_instalments", instalment_id,
        before={"paid_on": None}, after=_json(
            {
                "paid_on": body.paid_on,
                "payment_ref": body.payment_ref,
                "receipt_document_id": body.receipt_document_id,
            }
        ),
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    return await _one_instalment(rc, instalment_id)


async def _one_instalment(rc: RequestContext, instalment_id: UUID) -> InstalmentOut:
    row = (
        await rc.session.execute(
            text(
                "SELECT id, instalment_no, due_date, amount, paid_on, payment_ref, receipt_document_id"
                " FROM premium_instalments WHERE id = :i"
            ),
            {"i": instalment_id},
        )
    ).one()
    return InstalmentOut(**row._mapping)
