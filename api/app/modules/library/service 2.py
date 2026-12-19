"""The platform library: policy types, insurers, timeline defaults, document categories, checklists, letters.

Every signed-in person reads it; only the platform tier writes (the table policies say the same). Each write
is audited without a tenant, because the rows belong to no company."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy import text

from app.core.errors import Problem
from app.core.pagination import make_page
from app.core.session import RequestContext
from app.modules.common import not_found
from app.modules.library.schemas import (
    CategoryIn,
    CategoryRow,
    CategoryUpdate,
    ChecklistIn,
    ChecklistOut,
    ChecklistUpdate,
    InsurerIn,
    InsurerOut,
    InsurerUpdate,
    LetterTemplateOut,
    Page,
    PolicyTypeIn,
    PolicyTypeOut,
    PolicyTypeUpdate,
    TimelineIn,
    TimelineOut,
)
from app.modules.tenancy.service import _PAGE, page_args

_TYPE = "id, code, name, erp_feeds, register_only, created_at"
_INSURER = "id, name, irdai_reg_no, default_claims_email, created_at"
_TIMELINE = "id, policy_type_id, insurer_id, intimation_days, document_days, survey_days, created_at"
_CATEGORY = "id, attached_to, name, tracks_expiry, created_at"
_CHECK = "id, policy_type_id, insurer_id, document_name, mandatory, claim_stage, created_at"


async def _list[T](
    rc: RequestContext, table: str, cols: str, where: str, args: dict[str, Any], limit: int,
    cursor: str | None,
    build: Callable[[Any], T],
) -> Page[T]:  # fmt: skip
    rows = (
        await rc.session.execute(
            text(f"SELECT {cols} FROM {table} t WHERE t.deleted_at IS NULL{where}" + _PAGE.format(c="t")),  # noqa: S608  # nosec B608
            {**args, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return Page[T](items=[build(r) for r in page.items], next_cursor=page.next_cursor)


async def _one(rc: RequestContext, table: str, cols: str, ident: UUID) -> Any:
    row = (
        await rc.session.execute(
            text(f"SELECT {cols} FROM {table} WHERE id = :i AND deleted_at IS NULL"),  # noqa: S608  # nosec B608
            {"i": ident},
        )
    ).first()
    if row is None:
        raise not_found()
    return row


async def _patch(
    rc: RequestContext, table: str, ident: UUID, cols: str, changes: dict[str, Any]
) -> tuple[Any, Any]:
    """Apply `changes` (names come from the schema, never the caller); return the old row and the changes."""
    before = await _one(rc, table, cols, ident)
    changed = {k: v for k, v in changes.items() if before._mapping[k] != v}
    if changed:
        sets = ", ".join(f"{k} = :{k}" for k in changed)
        await rc.session.execute(
            text(f"UPDATE {table} SET {sets} WHERE id = :_id"),  # noqa: S608  # nosec B608
            {**changed, "_id": ident},
        )
    return before, changed


def _audit_values(values: dict[str, Any]) -> dict[str, Any]:
    return {k: v if v is None or isinstance(v, bool | int | str) else str(v) for k, v in values.items()}


def _set(model: Any) -> dict[str, Any]:
    return {k: v for k, v in model.model_dump().items() if k in model.model_fields_set}


# ---- policy types -------------------------------------------------------------------------------------


def _type(r: Any) -> PolicyTypeOut:
    return PolicyTypeOut(
        id=r.id, code=r.code, name=r.name, erp_feeds=list(r.erp_feeds), register_only=r.register_only
    )


async def list_types(rc: RequestContext, limit: int, cursor: str | None) -> Page[PolicyTypeOut]:
    return await _list(rc, "policy_types", _TYPE, "", {}, limit, cursor, _type)


async def create_type(rc: RequestContext, body: PolicyTypeIn) -> PolicyTypeOut:
    feeds = sorted(set(body.erp_feeds))
    row = (
        await rc.session.execute(
            text(
                "INSERT INTO policy_types (code, name, erp_feeds, register_only)"  # noqa: S608  # nosec B608
                f" VALUES (:c, :n, CAST(:f AS text[]), :r) RETURNING {_TYPE}"
            ),
            {"c": body.code, "n": body.name, "f": feeds, "r": not feeds},
        )
    ).one()
    await rc.audit(
        "library.policy_type_create", "policy_types", row.id, after={"code": body.code, "feeds": list(feeds)}
    )
    return _type(row)


async def update_type(rc: RequestContext, ident: UUID, body: PolicyTypeUpdate) -> PolicyTypeOut:
    sent = _set(body)
    if ("name" in sent and sent["name"] is None) or ("erp_feeds" in sent and sent["erp_feeds"] is None):
        raise Problem(422, "invalid_data", "A name and the feeds are required.")
    if "erp_feeds" in sent:
        sent["erp_feeds"] = sorted(set(sent["erp_feeds"]))
        sent["register_only"] = not sent["erp_feeds"]
    before = await _one(rc, "policy_types", _TYPE, ident)
    changed = {
        k: v
        for k, v in sent.items()
        if before._mapping[k] != v and not (k == "erp_feeds" and list(before.erp_feeds) == v)
    }
    if changed:
        sets = ", ".join(
            f"{k} = CAST(:{k} AS text[])" if k == "erp_feeds" else f"{k} = :{k}" for k in changed
        )
        await rc.session.execute(
            text(f"UPDATE policy_types SET {sets} WHERE id = :_id"),  # noqa: S608  # nosec B608
            {**changed, "_id": ident},
        )
        await rc.audit(
            "library.policy_type_update", "policy_types", ident,
            before=_audit_values({k: before._mapping[k] for k in changed}), after=_audit_values(changed),
        )  # fmt: skip
    return _type(await _one(rc, "policy_types", _TYPE, ident))


# ---- insurers -----------------------------------------------------------------------------------------


def _insurer(r: Any) -> InsurerOut:
    return InsurerOut(
        id=r.id, name=r.name, irdai_reg_no=r.irdai_reg_no, default_claims_email=r.default_claims_email
    )


async def list_insurers(
    rc: RequestContext, limit: int, cursor: str | None, q: str | None
) -> Page[InsurerOut]:
    return await _list(
        rc, "insurers", _INSURER, " AND (CAST(:q AS text) IS NULL OR strpos(lower(t.name), lower(:q)) > 0)",
        {"q": q}, limit, cursor, _insurer,
    )  # fmt: skip


async def create_insurer(rc: RequestContext, body: InsurerIn) -> InsurerOut:
    row = (
        await rc.session.execute(
            text(
                "INSERT INTO insurers (name, irdai_reg_no, default_claims_email) VALUES (:n, :r, :e)"  # noqa: S608  # nosec B608
                f" RETURNING {_INSURER}"
            ),
            {"n": body.name, "r": body.irdai_reg_no, "e": body.default_claims_email},
        )
    ).one()
    await rc.audit("library.insurer_create", "insurers", row.id, after={"name": body.name})
    return _insurer(row)


async def update_insurer(rc: RequestContext, ident: UUID, body: InsurerUpdate) -> InsurerOut:
    sent = _set(body)
    if sent.get("name", "x") is None:
        raise Problem(422, "invalid_data", "A name is required.")
    before, changed = await _patch(rc, "insurers", ident, _INSURER, sent)
    if changed:
        await rc.audit(
            "library.insurer_update", "insurers", ident,
            before=_audit_values({k: before._mapping[k] for k in changed}), after=_audit_values(changed),
        )  # fmt: skip
    return _insurer(await _one(rc, "insurers", _INSURER, ident))


async def delete_insurer(rc: RequestContext, ident: UUID) -> None:
    row = await _one(rc, "insurers", _INSURER, ident)
    await rc.session.execute(text("UPDATE insurers SET deleted_at = now() WHERE id = :i"), {"i": ident})
    await rc.audit("library.insurer_delete", "insurers", ident, before={"name": row.name})


# ---- timeline defaults --------------------------------------------------------------------------------


def _timeline(r: Any) -> TimelineOut:
    return TimelineOut(
        id=r.id, policy_type_id=r.policy_type_id, insurer_id=r.insurer_id, intimation_days=r.intimation_days,
        document_days=r.document_days, survey_days=r.survey_days,
    )  # fmt: skip


async def list_timelines(
    rc: RequestContext, limit: int, cursor: str | None, policy_type_id: UUID | None, insurer_id: UUID | None
) -> Page[TimelineOut]:
    return await _list(
        rc, "timeline_defaults", _TIMELINE,
        " AND (CAST(:t AS uuid) IS NULL OR t.policy_type_id = :t)"
        " AND (CAST(:i AS uuid) IS NULL OR t.insurer_id = :i)",
        {"t": policy_type_id, "i": insurer_id}, limit, cursor, _timeline,
    )  # fmt: skip


async def put_timeline(rc: RequestContext, type_id: UUID, insurer_id: UUID, body: TimelineIn) -> TimelineOut:
    """Create or replace the default for one type and insurer. Saved policies keep their own days."""
    for table, ident in (("policy_types", type_id), ("insurers", insurer_id)):
        await _one(rc, table, "id", ident)
    old = (
        await rc.session.execute(
            text(
                f"SELECT {_TIMELINE} FROM timeline_defaults WHERE policy_type_id = :t AND insurer_id = :i"  # noqa: S608  # nosec B608
                " AND deleted_at IS NULL FOR UPDATE"
            ),
            {"t": type_id, "i": insurer_id},
        )
    ).first()
    args = {
        "t": type_id,
        "i": insurer_id,
        "a": body.intimation_days,
        "d": body.document_days,
        "s": body.survey_days,
    }
    if old is None:
        row = (
            await rc.session.execute(
                text(
                    "INSERT INTO timeline_defaults (policy_type_id, insurer_id, intimation_days,"  # noqa: S608  # nosec B608
                    f" document_days, survey_days) VALUES (:t, :i, :a, :d, :s) RETURNING {_TIMELINE}"
                ),
                args,
            )
        ).one()
    else:
        row = (
            await rc.session.execute(
                text(
                    "UPDATE timeline_defaults SET intimation_days = :a, document_days = :d, survey_days = :s"  # noqa: S608  # nosec B608
                    f" WHERE id = :id RETURNING {_TIMELINE}"
                ),
                {**args, "id": old.id},
            )
        ).one()
    before = (
        None if old is None
        else {
            "intimation_days": old.intimation_days,
            "document_days": old.document_days,
            "survey_days": old.survey_days,
        }
    )  # fmt: skip
    await rc.audit(
        "library.timeline_put", "timeline_defaults", row.id, before=before,
        after=body.model_dump(),
    )  # fmt: skip
    return _timeline(row)


async def delete_timeline(rc: RequestContext, ident: UUID) -> None:
    await _one(rc, "timeline_defaults", "id", ident)
    await rc.session.execute(
        text("UPDATE timeline_defaults SET deleted_at = now() WHERE id = :i"), {"i": ident}
    )
    await rc.audit("library.timeline_delete", "timeline_defaults", ident)


# ---- document categories ------------------------------------------------------------------------------


def _category(r: Any) -> CategoryRow:
    return CategoryRow(id=r.id, attached_to=r.attached_to, name=r.name, tracks_expiry=r.tracks_expiry)


async def create_category(rc: RequestContext, body: CategoryIn) -> CategoryRow:
    row = (
        await rc.session.execute(
            text(
                "INSERT INTO document_categories (attached_to, name, tracks_expiry) VALUES (:a, :n, :t)"  # noqa: S608  # nosec B608
                f" RETURNING {_CATEGORY}"
            ),
            {"a": body.attached_to, "n": body.name, "t": body.tracks_expiry},
        )
    ).one()
    await rc.audit(
        "library.category_create", "document_categories", row.id,
        after={"attached_to": body.attached_to, "name": body.name},
    )  # fmt: skip
    return _category(row)


async def update_category(rc: RequestContext, ident: UUID, body: CategoryUpdate) -> CategoryRow:
    sent = _set(body)
    if any(v is None for v in sent.values()):
        raise Problem(422, "invalid_data", "A name and the expiry flag are required.")
    before, changed = await _patch(rc, "document_categories", ident, _CATEGORY, sent)
    if changed:
        await rc.audit(
            "library.category_update", "document_categories", ident,
            before=_audit_values({k: before._mapping[k] for k in changed}), after=_audit_values(changed),
        )  # fmt: skip
    return _category(await _one(rc, "document_categories", _CATEGORY, ident))


# ---- checklist items ----------------------------------------------------------------------------------


def _check(r: Any) -> ChecklistOut:
    return ChecklistOut(
        id=r.id, policy_type_id=r.policy_type_id, insurer_id=r.insurer_id, document_name=r.document_name,
        mandatory=r.mandatory, claim_stage=r.claim_stage,
    )  # fmt: skip


async def list_checklist(
    rc: RequestContext, limit: int, cursor: str | None, policy_type_id: UUID | None, insurer_id: UUID | None,
    claim_stage: str | None,
) -> Page[ChecklistOut]:  # fmt: skip
    return await _list(
        rc, "checklist_items", _CHECK,
        " AND (CAST(:t AS uuid) IS NULL OR t.policy_type_id = :t)"
        # An insurer's list is its own items together with those that apply to every insurer.
        " AND (CAST(:i AS uuid) IS NULL OR t.insurer_id = :i OR t.insurer_id IS NULL)"
        " AND (CAST(:s AS text) IS NULL OR t.claim_stage = :s)",
        {"t": policy_type_id, "i": insurer_id, "s": claim_stage}, limit, cursor, _check,
    )  # fmt: skip


async def create_checklist(rc: RequestContext, body: ChecklistIn) -> ChecklistOut:
    row = (
        await rc.session.execute(
            text(
                "INSERT INTO checklist_items (policy_type_id, insurer_id, document_name, mandatory,"  # noqa: S608  # nosec B608
                f" claim_stage) VALUES (:t, :i, :n, :m, :s) RETURNING {_CHECK}"
            ),
            {
                "t": body.policy_type_id,
                "i": body.insurer_id,
                "n": body.document_name,
                "m": body.mandatory,
                "s": body.claim_stage,
            },
        )
    ).one()
    await rc.audit(
        "library.checklist_create", "checklist_items", row.id,
        after={"document_name": body.document_name, "claim_stage": body.claim_stage},
    )  # fmt: skip
    return _check(row)


async def update_checklist(rc: RequestContext, ident: UUID, body: ChecklistUpdate) -> ChecklistOut:
    sent = _set(body)
    if any(v is None for v in sent.values()):
        raise Problem(422, "invalid_data", "A name, the mandatory flag and the stage are required.")
    before, changed = await _patch(rc, "checklist_items", ident, _CHECK, sent)
    if changed:
        await rc.audit(
            "library.checklist_update", "checklist_items", ident,
            before=_audit_values({k: before._mapping[k] for k in changed}), after=_audit_values(changed),
        )  # fmt: skip
    return _check(await _one(rc, "checklist_items", _CHECK, ident))


async def delete_checklist(rc: RequestContext, ident: UUID) -> None:
    row = await _one(rc, "checklist_items", _CHECK, ident)
    await rc.session.execute(
        text("UPDATE checklist_items SET deleted_at = now() WHERE id = :i"), {"i": ident}
    )
    await rc.audit(
        "library.checklist_delete", "checklist_items", ident, before={"document_name": row.document_name}
    )


# ---- letter templates ---------------------------------------------------------------------------------


async def list_letters(rc: RequestContext, limit: int, cursor: str | None) -> Page[LetterTemplateOut]:
    return await _list(
        rc, "letter_templates", "id, type, version, created_at", "", {}, limit, cursor,
        lambda r: LetterTemplateOut(id=r.id, type=r.type, version=r.version, created_at=r.created_at),
    )  # fmt: skip
