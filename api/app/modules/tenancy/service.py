"""Groups, companies, subscriptions, plants, storage locations and allowed e-mail domains."""

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.errors import Problem
from app.core.pagination import Cursor, decode_cursor, make_page
from app.core.session import RequestContext
from app.modules.common import not_found
from app.modules.tenancy.schemas import (
    ActivateIn,
    CompanyCreate,
    CompanyOption,
    CompanyOptions,
    CompanyOut,
    CompanyPage,
    CompanyUpdate,
    DomainList,
    DomainOut,
    GroupCreate,
    GroupOut,
    GroupPage,
    GroupUpdate,
    PlantIn,
    PlantOut,
    PlantPage,
    PlantUpdate,
    PlatformOverview,
    StorageIn,
    StorageList,
    StorageOut,
    SubscriptionOut,
    SubscriptionPage,
)
from app.modules.users import service as users
from app.modules.users.schemas import UserCreate
from app.modules.users.service import GENERIC_DOMAINS, Scope

_PAGE = (
    " AND (CAST(:ts AS timestamptz) IS NULL OR {c}.created_at < :ts"
    " OR ({c}.created_at = :ts AND {c}.id > :id)) ORDER BY {c}.created_at DESC, {c}.id ASC LIMIT :n"
)


def page_args(raw: str | None, limit: int) -> dict[str, object]:
    cursor: Cursor | None = decode_cursor(raw)
    return {
        "ts": cursor.created_at if cursor else None,
        "id": cursor.id if cursor else UUID(int=0),
        "n": limit + 1,
    }


def default_end(starts_on: date) -> date:
    """One year later (29 February becomes 28 February)."""
    try:
        return starts_on.replace(year=starts_on.year + 1)
    except ValueError:
        return starts_on.replace(year=starts_on.year + 1, day=28)


# ---- groups -----------------------------------------------------------------------------------------


async def create_group(rc: RequestContext, body: GroupCreate) -> GroupOut:
    gid = uuid4()
    await rc.session.execute(
        text("INSERT INTO groups (id, name, alias) VALUES (:i, :n, :a)"),
        {"i": gid, "n": body.name, "a": body.alias},
    )
    admin = UserCreate(
        name=body.admin.name,
        email=body.admin.email,
        phone=body.admin.phone,
        is_admin=True,
        consent=body.consent,
    )
    await users.create_user(rc, Scope("group", gid, None), admin, body.name)
    await rc.audit(
        "groups.create", "groups", gid, after={"name": body.name, "alias": body.alias}, group_id=gid
    )
    return await get_group(rc, gid)


async def get_group(rc: RequestContext, gid: UUID) -> GroupOut:
    row = (
        await rc.session.execute(
            text(
                "SELECT id, name, alias, status, created_at FROM groups WHERE id = :i AND deleted_at IS NULL"
            ),
            {"i": gid},
        )
    ).first()
    if row is None:
        raise not_found()
    return GroupOut(id=row.id, name=row.name, alias=row.alias, status=row.status, created_at=row.created_at)


async def list_groups(rc: RequestContext, limit: int, cursor: str | None, status: str | None) -> GroupPage:
    rows = (
        await rc.session.execute(
            text(
                "SELECT id, name, alias, status, created_at FROM groups g WHERE deleted_at IS NULL"  # noqa: S608  # nosec B608
                " AND (CAST(:s AS text) IS NULL OR status = :s)" + _PAGE.format(c="g")
            ),
            {"s": status, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    items = [
        GroupOut(id=r.id, name=r.name, alias=r.alias, status=r.status, created_at=r.created_at)
        for r in page.items
    ]
    return GroupPage(items=items, next_cursor=page.next_cursor)


async def update_group(rc: RequestContext, gid: UUID, body: GroupUpdate) -> GroupOut:
    before = await get_group(rc, gid)
    await rc.session.execute(
        text("UPDATE groups SET name = coalesce(:n, name), status = coalesce(:s, status) WHERE id = :i"),
        {"n": body.name, "s": body.status, "i": gid},
    )
    after = await get_group(rc, gid)
    await rc.audit(
        "groups.update",
        "groups",
        gid,
        before=before.model_dump(mode="json", exclude={"created_at"}),
        after=after.model_dump(mode="json", exclude={"created_at"}),
        group_id=gid,
    )
    return after


# ---- companies --------------------------------------------------------------------------------------

_COMPANY = "id, group_id, name, alias, erp_type, paused, pause_reason, paused_at, created_at"


def _company(r: object) -> CompanyOut:
    return CompanyOut(**r._mapping)  # type: ignore[attr-defined]


async def create_company(rc: RequestContext, body: CompanyCreate) -> CompanyOut:
    group_id = rc.principal.group_id
    cid = uuid4()
    domains = [d.lower() for d in body.allowed_domains]
    for d in domains:
        _check_domain(d)
    await rc.session.execute(
        text("INSERT INTO companies (id, group_id, name, alias, erp_type) VALUES (:i, :g, :n, :a, :e)"),
        {"i": cid, "g": group_id, "n": body.name, "a": body.alias, "e": body.erp_type},
    )
    scope = Scope("company", group_id, cid)
    for d in sorted(set(domains)):
        await rc.session.execute(
            text("INSERT INTO allowed_email_domains (group_id, company_id, domain) VALUES (:g, :c, :d)"),
            {"g": group_id, "c": cid, "d": d},
        )
    await users.seed_starting_roles(rc, scope)
    admin = UserCreate(
        name=body.admin.name,
        email=body.admin.email,
        phone=body.admin.phone,
        is_admin=True,
        consent=body.consent,
    )
    await users.create_user(rc, scope, admin, body.name)
    await rc.audit(
        "companies.create",
        "companies",
        cid,
        after={"name": body.name, "alias": body.alias, "domains": ", ".join(sorted(set(domains)))},
        company_id=cid,
        group_id=group_id,
    )
    return await get_company(rc, cid)


async def get_company(rc: RequestContext, cid: UUID) -> CompanyOut:
    row = (
        await rc.session.execute(
            text(f"SELECT {_COMPANY} FROM companies WHERE id = :i AND deleted_at IS NULL"),  # noqa: S608  # nosec B608
            {"i": cid},
        )
    ).first()
    if row is None:
        raise not_found()
    return _company(row)


async def list_companies(rc: RequestContext, limit: int, cursor: str | None) -> CompanyPage:
    rows = (
        await rc.session.execute(
            text(f"SELECT {_COMPANY} FROM companies c WHERE deleted_at IS NULL" + _PAGE.format(c="c")),  # noqa: S608  # nosec B608
            page_args(cursor, limit),
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return CompanyPage(items=[_company(r) for r in page.items], next_cursor=page.next_cursor)


async def company_options(rc: RequestContext, limit: int, cursor: str | None) -> CompanyOptions:
    page = await list_companies(rc, limit, cursor)
    return CompanyOptions(
        items=[CompanyOption(id=c.id, name=c.name, alias=c.alias) for c in page.items],
        next_cursor=page.next_cursor,
    )


async def update_company(rc: RequestContext, cid: UUID, body: CompanyUpdate) -> CompanyOut:
    before = await get_company(rc, cid)
    await rc.session.execute(
        text(
            "UPDATE companies SET name = coalesce(:n, name), erp_type = coalesce(:e, erp_type) WHERE id = :i"
        ),
        {"n": body.name, "e": body.erp_type, "i": cid},
    )
    after = await get_company(rc, cid)
    keep = {"name", "erp_type"}
    await rc.audit(
        "companies.update", "companies", cid, before=before.model_dump(mode="json", include=keep),
        after=after.model_dump(mode="json", include=keep), company_id=cid, group_id=after.group_id,
    )  # fmt: skip
    return after


async def set_paused(rc: RequestContext, cid: UUID, paused: bool, reason: str | None) -> CompanyOut:
    before = await get_company(rc, cid)
    if before.paused == paused:
        raise Problem(409, "invalid_state", "The company is already in that state.")
    await rc.session.execute(
        text(
            "UPDATE companies SET paused = :p, pause_reason = :r, paused_by = :by, paused_at = :at WHERE "
            "id = :i"
        ),
        {
            "p": paused, "r": reason if paused else None, "by": rc.principal.user_id if paused else None,
            "at": datetime.now(UTC) if paused else None, "i": cid,
        },
    )  # fmt: skip
    after = await get_company(rc, cid)
    await rc.audit(
        "companies.pause" if paused else "companies.unpause", "companies", cid,
        before={"paused": before.paused}, after={"paused": paused, "reason": reason},
        company_id=cid, group_id=before.group_id,
    )  # fmt: skip
    return after


# ---- subscriptions ----------------------------------------------------------------------------------


def _sub(r: object) -> SubscriptionOut:
    return SubscriptionOut(**r._mapping)  # type: ignore[attr-defined]


_SUB = (
    "SELECT s.id, s.group_id, s.company_id, c.name AS company_name, s.status, s.starts_on, s.ends_on, "
    "s.created_at"
    " FROM subscriptions s JOIN companies c ON c.id = s.company_id WHERE s.deleted_at IS NULL"
)


async def request_subscription(rc: RequestContext, cid: UUID) -> SubscriptionOut:
    company = await get_company(rc, cid)
    sid = uuid4()
    await rc.session.execute(
        text(
            "INSERT INTO subscriptions (id, group_id, company_id, status, requested_by) VALUES (:i, :g, "
            ":c, 'requested', :u)"
        ),
        {"i": sid, "g": company.group_id, "c": cid, "u": rc.principal.user_id},
    )
    await rc.audit(
        "subscriptions.request",
        "subscriptions",
        sid,
        after={"status": "requested"},
        company_id=cid,
        group_id=company.group_id,
    )
    return await get_subscription(rc, sid)


async def get_subscription(rc: RequestContext, sid: UUID) -> SubscriptionOut:
    row = (await rc.session.execute(text(_SUB + " AND s.id = :i"), {"i": sid})).first()
    if row is None:
        raise not_found()
    return _sub(row)


async def list_subscriptions(
    rc: RequestContext, limit: int, cursor: str | None, status: str | None, ending_in_days: int | None
) -> SubscriptionPage:  # fmt: skip
    rows = (
        await rc.session.execute(
            text(
                _SUB + " AND (CAST(:s AS text) IS NULL OR s.status = :s)"
                " AND (CAST(:d AS integer) IS NULL OR (s.status = 'active' AND s.ends_on <= current_date "
                "+ CAST(:d AS integer)))" + _PAGE.format(c="s")
            ),
            {"s": status, "d": ending_in_days, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return SubscriptionPage(items=[_sub(r) for r in page.items], next_cursor=page.next_cursor)


async def activate_subscription(rc: RequestContext, sid: UUID, body: ActivateIn) -> SubscriptionOut:
    sub = await get_subscription(rc, sid)
    if sub.status != "requested":
        raise Problem(409, "invalid_state", "Only a requested subscription can be activated.")
    ends = body.ends_on or default_end(body.starts_on)
    if ends <= body.starts_on:
        raise Problem(422, "invalid_dates", "The end date must be after the start date.")
    await rc.session.execute(
        text(
            "UPDATE subscriptions SET status = 'active', starts_on = :s, ends_on = :e, approved_by = :u "
            "WHERE id = :i"
        ),
        {"s": body.starts_on, "e": ends, "u": rc.principal.user_id, "i": sid},
    )
    await rc.audit(
        "subscriptions.activate", "subscriptions", sid, before={"status": "requested"},
        after={"status": "active", "starts_on": body.starts_on.isoformat(), "ends_on": ends.isoformat()},
        company_id=None, group_id=sub.group_id,
    )  # fmt: skip
    return await get_subscription(rc, sid)


async def end_subscription(rc: RequestContext, sid: UUID) -> SubscriptionOut:
    sub = await get_subscription(rc, sid)
    if sub.status != "active":
        raise Problem(409, "invalid_state", "Only an active subscription can be ended.")
    await rc.session.execute(text("UPDATE subscriptions SET status = 'ended' WHERE id = :i"), {"i": sid})
    await rc.audit(
        "subscriptions.end",
        "subscriptions",
        sid,
        before={"status": "active"},
        after={"status": "ended"},
        group_id=sub.group_id,
    )
    return await get_subscription(rc, sid)


# ---- plants and storage locations -------------------------------------------------------------------


async def _group_of(rc: RequestContext) -> tuple[UUID, UUID]:
    scope = await users.company_scope(rc)
    assert scope.company_id is not None and scope.group_id is not None  # noqa: S101  # nosec B101
    return scope.group_id, scope.company_id


def _plant(r: object) -> PlantOut:
    return PlantOut(**r._mapping)  # type: ignore[attr-defined]


async def create_plant(rc: RequestContext, body: PlantIn) -> PlantOut:
    group_id, company_id = await _group_of(rc)
    pid = uuid4()
    await rc.session.execute(
        text(
            "INSERT INTO plants (id, group_id, company_id, erp_plant_code, name, address) VALUES (:i, "
            ":g, :c, :k, :n, :a)"
        ),
        {
            "i": pid,
            "g": group_id,
            "c": company_id,
            "k": body.erp_plant_code,
            "n": body.name,
            "a": body.address,
        },
    )
    await rc.audit(
        "plants.create", "plants", pid, after=body.model_dump(), company_id=company_id, group_id=group_id
    )
    return await get_plant(rc, pid)


async def get_plant(rc: RequestContext, pid: UUID) -> PlantOut:
    row = (
        await rc.session.execute(
            text(
                "SELECT id, erp_plant_code, name, address, created_at FROM plants WHERE id = :i AND "
                "deleted_at IS NULL"
            ),
            {"i": pid},
        )
    ).first()
    if row is None:
        raise not_found()
    return _plant(row)


async def list_plants(rc: RequestContext, limit: int, cursor: str | None) -> PlantPage:
    _, company_id = await _group_of(rc)
    rows = (
        await rc.session.execute(
            text(
                "SELECT id, erp_plant_code, name, address, created_at FROM plants p"  # noqa: S608  # nosec B608
                " WHERE company_id = :c AND deleted_at IS NULL" + _PAGE.format(c="p")
            ),
            {"c": company_id, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return PlantPage(items=[_plant(r) for r in page.items], next_cursor=page.next_cursor)


async def update_plant(rc: RequestContext, pid: UUID, body: PlantUpdate) -> PlantOut:
    before = await get_plant(rc, pid)
    await rc.session.execute(
        text("UPDATE plants SET name = coalesce(:n, name), address = coalesce(:a, address) WHERE id = :i"),
        {"n": body.name, "a": body.address, "i": pid},
    )
    after = await get_plant(rc, pid)
    keep = {"name", "address"}
    await rc.audit(
        "plants.update",
        "plants",
        pid,
        before=before.model_dump(include=keep),
        after=after.model_dump(include=keep),
        company_id=rc.company_id,
    )
    return after


async def delete_plant(rc: RequestContext, pid: UUID) -> None:
    await get_plant(rc, pid)
    await rc.session.execute(text("UPDATE plants SET deleted_at = now() WHERE id = :i"), {"i": pid})
    await rc.audit("plants.delete", "plants", pid, company_id=rc.company_id)


async def create_storage(rc: RequestContext, plant_id: UUID, body: StorageIn) -> StorageOut:
    group_id, company_id = await _group_of(rc)
    await get_plant(rc, plant_id)
    sid = uuid4()
    await rc.session.execute(
        text(
            "INSERT INTO storage_locations (id, group_id, company_id, plant_id, erp_code, name)"
            " VALUES (:i, :g, :c, :p, :k, :n)"
        ),
        {"i": sid, "g": group_id, "c": company_id, "p": plant_id, "k": body.erp_code, "n": body.name},
    )
    await rc.audit(
        "storage_locations.create",
        "storage_locations",
        sid,
        after=body.model_dump(),
        company_id=company_id,
        group_id=group_id,
    )
    return StorageOut(id=sid, plant_id=plant_id, erp_code=body.erp_code, name=body.name)


async def list_storage(rc: RequestContext, plant_id: UUID) -> StorageList:
    await get_plant(rc, plant_id)
    rows = (
        await rc.session.execute(
            text(
                "SELECT id, plant_id, erp_code, name FROM storage_locations"
                " WHERE plant_id = :p AND deleted_at IS NULL ORDER BY erp_code LIMIT 500"
            ),
            {"p": plant_id},
        )
    ).all()
    return StorageList(items=[StorageOut(**r._mapping) for r in rows])


async def _storage(rc: RequestContext, sid: UUID) -> StorageOut:
    row = (
        await rc.session.execute(
            text(
                "SELECT id, plant_id, erp_code, name FROM storage_locations WHERE id = :i AND deleted_at "
                "IS NULL"
            ),
            {"i": sid},
        )
    ).first()
    if row is None:
        raise not_found()
    return StorageOut(**row._mapping)


async def update_storage(rc: RequestContext, sid: UUID, name: str) -> StorageOut:
    before = await _storage(rc, sid)
    await rc.session.execute(
        text("UPDATE storage_locations SET name = :n WHERE id = :i"), {"n": name, "i": sid}
    )
    await rc.audit(
        "storage_locations.update",
        "storage_locations",
        sid,
        before={"name": before.name},
        after={"name": name},
        company_id=rc.company_id,
    )
    return await _storage(rc, sid)


async def delete_storage(rc: RequestContext, sid: UUID) -> None:
    await _storage(rc, sid)
    await rc.session.execute(
        text("UPDATE storage_locations SET deleted_at = now() WHERE id = :i"), {"i": sid}
    )
    await rc.audit("storage_locations.delete", "storage_locations", sid, company_id=rc.company_id)


# ---- allowed e-mail domains -------------------------------------------------------------------------


def _check_domain(domain: str) -> None:
    if domain in GENERIC_DOMAINS:
        raise Problem(422, "generic_domain", "Personal e-mail providers cannot be allowed.")


async def list_domains(rc: RequestContext) -> DomainList:
    _, company_id = await _group_of(rc)
    rows = (
        await rc.session.execute(
            text(
                "SELECT id, domain FROM allowed_email_domains WHERE company_id = :c AND deleted_at IS "
                "NULL ORDER BY domain"
            ),
            {"c": company_id},
        )
    ).all()
    return DomainList(items=[DomainOut(id=r.id, domain=r.domain) for r in rows])


async def add_domain(rc: RequestContext, domain: str) -> DomainOut:
    group_id, company_id = await _group_of(rc)
    d = domain.lower()
    _check_domain(d)
    did = uuid4()
    await rc.session.execute(
        text("INSERT INTO allowed_email_domains (id, group_id, company_id, domain) VALUES (:i, :g, :c, :d)"),
        {"i": did, "g": group_id, "c": company_id, "d": d},
    )
    await rc.audit(
        "allowed_email_domains.create",
        "allowed_email_domains",
        did,
        after={"domain": d},
        company_id=company_id,
        group_id=group_id,
    )
    return DomainOut(id=did, domain=d)


async def remove_domain(rc: RequestContext, did: UUID) -> None:
    row = (
        await rc.session.execute(
            text("SELECT domain FROM allowed_email_domains WHERE id = :i AND deleted_at IS NULL"), {"i": did}
        )
    ).first()
    if row is None:
        raise not_found()
    await rc.session.execute(
        text("UPDATE allowed_email_domains SET deleted_at = now() WHERE id = :i"), {"i": did}
    )
    await rc.audit(
        "allowed_email_domains.delete",
        "allowed_email_domains",
        did,
        before={"domain": row.domain},
        company_id=rc.company_id,
    )


# ---- platform overview (no business data) -----------------------------------------------------------


async def _count(rc: RequestContext, sql: str) -> int:
    return int((await rc.session.execute(text(sql))).scalar_one())


async def platform_overview(rc: RequestContext) -> PlatformOverview:
    rows = await rc.session.execute(
        text("SELECT status, count(*) n FROM groups WHERE deleted_at IS NULL GROUP BY status")
    )
    groups = {r.status: r.n for r in rows.all()}
    ending = await list_subscriptions(rc, 50, None, "active", 30)
    return PlatformOverview(
        groups_active=groups.get("active", 0),
        groups_inactive=groups.get("inactive", 0),
        companies=await _count(rc, "SELECT count(*) FROM companies WHERE deleted_at IS NULL"),
        subscriptions_requested=await _count(
            rc, "SELECT count(*) FROM subscriptions WHERE status = 'requested' AND deleted_at IS NULL"
        ),
        subscriptions_ending_30_days=ending.items,
        active_support_grants=await _count(
            rc,
            "SELECT count(*) FROM support_grants WHERE revoked_at IS NULL"
            " AND ends_at > clock_timestamp() AND deleted_at IS NULL",
        ),
        retention_rules_unset=await _count(
            rc, "SELECT count(*) FROM retention_rules WHERE years IS NULL AND deleted_at IS NULL"
        ),
        notice_published=await _count(
            rc, "SELECT count(*) FROM consent_notices WHERE effective_from IS NOT NULL AND deleted_at IS NULL"
        )
        > 0,
    )
