"""STAGE-11: incident reports.

Rules kept here:
- Only a plant the user is assigned to can be reported against (RLS hides the rest; the answer is 404).
- The description is encrypted with the company key; it is never written to the audit record or the logs.
- Suggested policies are active policies whose period holds the incident date (IST, both ends inclusive)
  and with a coverage line at the plant, as a whole or at the incident's location (C-03).
- One intimation deadline per suggested policy, from the policy's days or the insurer default. It belongs
  to the incident until a claim is opened, and is cancelled when the incident is closed without a claim.
- The snapshot is a frozen, summarised copy of the newest data on or before the incident date. Data older
  than 7 days (or none) asks for a fresh upload; the file that satisfies it adds a second snapshot.
- Opening a claim is the claims module's action. Closing without a claim and the 409 rules are here."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Final, cast
from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.errors import Problem
from app.core.keys import cipher_for
from app.core.pagination import make_page
from app.core.session import RequestContext
from app.modules.common import forbidden, not_found
from app.modules.incidents.schemas import (
    DeadlineOut,
    IncidentDetail,
    IncidentIn,
    IncidentOut,
    IncidentPage,
    PhotoOut,
    PolicyLink,
    SnapshotOut,
)
from app.modules.tenancy.service import _PAGE, page_args
from app.modules.users.service import company_scope

FRESH_AFTER_DAYS: Final = 7
FEEDS: Final = ("assets", "inventory")
_IST_DATE = "(CAST(:at AS timestamptz) AT TIME ZONE 'Asia/Kolkata')::date"
_COLS = (
    "i.id, i.incident_no, i.plant_id, i.storage_location_id, i.occurred_at, i.type, i.status, i.close_reason,"
    " i.reported_by, i.created_at,"
    " (SELECT count(*) FROM documents d WHERE d.owner_type = 'incident' AND d.owner_id = i.id"
    "  AND d.deleted_at IS NULL) AS photo_count,"
    " (SELECT min(c.due_at) FROM claim_deadlines c WHERE c.incident_id = i.id AND c.claim_id IS NULL"
    "  AND c.deleted_at IS NULL) AS intimation_due_at"
)


def _can(rc: RequestContext, *codes: str) -> bool:
    return rc.principal.tier != "platform" and any(c in rc.principal.permissions for c in codes)


def _need(rc: RequestContext, *codes: str) -> None:
    if not _can(rc, *codes):
        raise forbidden()


def _out(r: object) -> IncidentOut:
    return IncidentOut(**r._mapping)  # type: ignore[attr-defined]


# ---- reporting -----------------------------------------------------------------------------------------


async def report(rc: RequestContext, body: IncidentIn) -> IncidentDetail:
    _need(rc, "incidents.report")
    scope = await company_scope(rc)
    if body.occurred_at > datetime.now(UTC):
        raise Problem(422, "occurred_in_future", "The incident time cannot be later than now.")
    plant = (
        await rc.session.execute(
            text(
                "SELECT plant_head_user_id FROM plants WHERE id = :p AND company_id = :c AND deleted_at IS NULL"
            ),
            {"p": body.plant_id, "c": scope.company_id},
        )
    ).first()
    if plant is None:  # not a plant of the company, or not one this person is assigned to
        raise not_found()
    if body.storage_location_id is not None:
        loc = await rc.session.execute(
            text("SELECT 1 FROM storage_locations WHERE id = :l AND plant_id = :p AND deleted_at IS NULL"),
            {"l": body.storage_location_id, "p": body.plant_id},
        )
        if loc.first() is None:
            raise Problem(422, "location_not_in_plant", "That storage location is not at this plant.")
    cipher = await cipher_for(rc.session, "company", cast(UUID, scope.company_id))
    incident_id = uuid4()
    await rc.session.execute(
        text(
            "INSERT INTO incidents (id, group_id, company_id, plant_id, storage_location_id, occurred_at,"
            " type, description_enc, reported_by) VALUES (:i, :g, :c, :p, :l, :at, :t, :d, :u)"
        ),
        {
            "i": incident_id, "g": scope.group_id, "c": scope.company_id, "p": body.plant_id,
            "l": body.storage_location_id, "at": body.occurred_at, "t": body.type,
            "d": cipher.encrypt("description", body.description), "u": rc.principal.user_id,
        },
    )  # fmt: skip
    number = (
        await rc.session.execute(text("SELECT incident_no FROM incidents WHERE id = :i"), {"i": incident_id})
    ).scalar_one()
    policies = await _suggest(rc, incident_id, body, scope.group_id, scope.company_id)
    await _deadlines(rc, incident_id, body.occurred_at, scope.group_id, scope.company_id, policies)
    fresh = await _snapshots(rc, incident_id, body, scope.group_id, scope.company_id)
    await _notify_report(rc, incident_id, number, plant.plant_head_user_id, policies, fresh, scope.company_id)
    await rc.audit(
        "incidents.create", "incidents", incident_id,
        after={"incident_no": number, "plant_id": str(body.plant_id), "type": body.type,
               "suggested_policies": len(policies)},
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    return await detail(rc, incident_id)


async def _suggest(
    rc: RequestContext, incident_id: UUID, body: IncidentIn, group_id: UUID | None, company_id: UUID | None
) -> list[object]:
    rows = (
        await rc.session.execute(
            text(
                "SELECT DISTINCT p.id, p.policy_no, p.coordinator_user_id,"  # noqa: S608  # nosec B608
                " coalesce(p.intimation_days, td.intimation_days) AS days FROM policies p"
                " JOIN policy_coverage pc ON pc.policy_id = p.id AND pc.deleted_at IS NULL"
                " LEFT JOIN timeline_defaults td ON td.policy_type_id = p.policy_type_id"
                "  AND td.insurer_id = p.insurer_id AND td.deleted_at IS NULL"
                " WHERE p.company_id = :c AND p.deleted_at IS NULL AND p.status = 'active'"
                f" AND p.period_from <= {_IST_DATE} AND p.period_to >= {_IST_DATE}"
                " AND pc.plant_id = :p AND (CAST(:l AS uuid) IS NULL OR pc.storage_location_id IS NULL"
                "  OR pc.storage_location_id = :l) ORDER BY p.policy_no"
            ),
            {"c": company_id, "p": body.plant_id, "l": body.storage_location_id, "at": body.occurred_at},
        )
    ).all()
    for r in rows:
        await rc.session.execute(
            text(
                "INSERT INTO incident_policies (group_id, company_id, incident_id, policy_id)"
                " VALUES (:g, :c, :i, :p)"
            ),
            {"g": group_id, "c": company_id, "i": incident_id, "p": r.id},
        )
    return list(rows)


async def _deadlines(
    rc: RequestContext, incident_id: UUID, at: datetime, group_id: UUID | None, company_id: UUID | None,
    policies: list[object],
) -> None:  # fmt: skip
    for p in policies:
        days: int | None = p.days  # type: ignore[attr-defined]
        if days is None:
            continue  # neither the policy nor the insurer default says how many days
        await rc.session.execute(
            text(
                "INSERT INTO claim_deadlines (group_id, company_id, incident_id, policy_id, type, due_at)"
                " VALUES (:g, :c, :i, :p, 'intimation', CAST(:at AS timestamptz) + make_interval(days => :d))"
            ),
            {"g": group_id, "c": company_id, "i": incident_id, "p": p.id, "at": at, "d": days},  # type: ignore[attr-defined]
        )


# ---- snapshots -----------------------------------------------------------------------------------------


def _money(v: Decimal | None) -> str:
    return f"{(v or Decimal(0)):.2f}"


async def _summary(rc: RequestContext, feed: str, plant_id: UUID, run_id: UUID) -> dict[str, object]:
    """A frozen summary of one plant's rows in one sync run. Money is text so no precision is lost."""
    if feed == "assets":
        rows = (
            await rc.session.execute(
                text(
                    "SELECT asset_class, count(*) AS n, sum(acquisition_value) AS acq, sum(book_value) AS book"
                    " FROM assets WHERE sync_run_id = :r AND plant_id = :p AND deleted_at IS NULL"
                    " GROUP BY asset_class ORDER BY asset_class"
                ),
                {"r": run_id, "p": plant_id},
            )
        ).all()
        return {
            "asset_count": sum(r.n for r in rows),
            "acquisition_value": _money(sum((r.acq for r in rows), Decimal(0))),
            "book_value": _money(sum((r.book for r in rows), Decimal(0))),
            "by_asset_class": [
                {"asset_class": r.asset_class, "count": r.n, "acquisition_value": _money(r.acq),
                 "book_value": _money(r.book)} for r in rows
            ],
        }  # fmt: skip
    rows = (
        await rc.session.execute(
            text(
                "SELECT v.category, s.erp_code, sum(v.quantity) AS qty, sum(v.value) AS val"
                " FROM stock_valuations v JOIN storage_locations s ON s.id = v.storage_location_id"
                " WHERE v.sync_run_id = :r AND v.plant_id = :p AND v.deleted_at IS NULL"
                " GROUP BY v.category, s.erp_code ORDER BY v.category, s.erp_code"
            ),
            {"r": run_id, "p": plant_id},
        )
    ).all()
    return {
        "stock_value": _money(sum((r.val for r in rows), Decimal(0))),
        "by_line": [
            {"category": r.category, "storage_location_code": r.erp_code,
             "quantity": f"{r.qty:.3f}", "value": _money(r.val)} for r in rows
        ],
    }  # fmt: skip


async def _latest(
    rc: RequestContext, feed: str, plant_id: UUID, on_or_before: date
) -> tuple[date, UUID] | None:
    table = "assets" if feed == "assets" else "stock_valuations"
    row = (
        await rc.session.execute(
            text(
                f"SELECT as_on_date, sync_run_id FROM {table} WHERE plant_id = :p AND as_on_date <= :d"  # noqa: S608  # nosec B608
                " AND deleted_at IS NULL ORDER BY as_on_date DESC, created_at DESC LIMIT 1"
            ),
            {"p": plant_id, "d": on_or_before},
        )
    ).first()
    return None if row is None else (row.as_on_date, row.sync_run_id)


async def _insert_snapshot(
    rc: RequestContext, incident_id: UUID, feed: str, as_on: date | None, run: UUID | None,
    data: dict[str, object] | None, fresh: bool, group_id: UUID | None, company_id: UUID | None,
) -> UUID | None:  # fmt: skip
    sid = uuid4()
    done = await rc.session.execute(
        text(
            "INSERT INTO incident_snapshots (id, group_id, company_id, incident_id, feed, as_on_date,"
            " source_sync_run_id, data, fresh_upload_requested) VALUES (:id, :g, :c, :i, :f, :a, :r,"
            " CAST(:d AS jsonb), :fresh) ON CONFLICT (incident_id, feed, as_on_date)"
            " WHERE deleted_at IS NULL DO NOTHING"
        ),
        {
            "id": sid, "g": group_id, "c": company_id, "i": incident_id, "f": feed, "a": as_on, "r": run,
            "d": None if data is None else json.dumps(data), "fresh": fresh,
        },
    )  # fmt: skip
    return sid if done.rowcount else None


async def _snapshots(
    rc: RequestContext, incident_id: UUID, body: IncidentIn, group_id: UUID | None, company_id: UUID | None
) -> list[UUID]:
    """Create one snapshot per feed. Returns the snapshots that ask for a fresh upload."""
    day = (
        await rc.session.execute(
            text(f"SELECT {_IST_DATE}"),
            {"at": body.occurred_at},  # noqa: S608  # nosec B608
        )
    ).scalar_one()
    fresh_ids: list[UUID] = []
    for feed in FEEDS:
        latest = await _latest(rc, feed, body.plant_id, day)
        if latest is None:
            sid = await _insert_snapshot(rc, incident_id, feed, None, None, None, True, group_id, company_id)
            fresh = True
        else:
            as_on, run = latest
            data = await _summary(rc, feed, body.plant_id, run)
            fresh = (day - as_on).days > FRESH_AFTER_DAYS
            sid = await _insert_snapshot(rc, incident_id, feed, as_on, run, data, fresh, group_id, company_id)
        if fresh and sid is not None:
            fresh_ids.append(sid)
    return fresh_ids


async def on_feed_loaded(rc: RequestContext, feed: str, as_on: date, run_id: UUID) -> int:
    """Called by the ERP upload after a successful load. A file as on or after the incident date answers a
    fresh-upload request: it becomes a second snapshot and the reminders stop. Returns requests answered."""
    if feed not in FEEDS:
        return 0
    scope = await company_scope(rc)
    table = "assets" if feed == "assets" else "stock_valuations"
    rows = (
        await rc.session.execute(
            text(
                "SELECT s.id, s.incident_id, i.plant_id FROM incident_snapshots s"  # noqa: S608  # nosec B608
                " JOIN incidents i ON i.id = s.incident_id WHERE s.company_id = :c AND s.feed = :f"
                " AND s.fresh_upload_requested AND s.fresh_upload_received_at IS NULL"
                " AND s.deleted_at IS NULL AND (i.occurred_at AT TIME ZONE 'Asia/Kolkata')::date <= :a"
                f" AND EXISTS (SELECT 1 FROM {table} x WHERE x.sync_run_id = :r AND x.plant_id = i.plant_id)"
            ),
            {"c": scope.company_id, "f": feed, "a": as_on, "r": run_id},
        )
    ).all()
    for r in rows:
        data = await _summary(rc, feed, r.plant_id, run_id)
        await _insert_snapshot(
            rc, r.incident_id, feed, as_on, run_id, data, False, scope.group_id, scope.company_id
        )
        await rc.session.execute(
            text("UPDATE incident_snapshots SET fresh_upload_received_at = now() WHERE id = :i"), {"i": r.id}
        )
        await rc.session.execute(
            text(
                "UPDATE reminders SET done_at = now() WHERE target_type = 'incident_snapshot'"
                " AND target_id = :i AND done_at IS NULL"
            ),
            {"i": r.id},
        )
    return len(rows)


# ---- notices --------------------------------------------------------------------------------------------


async def _people(rc: RequestContext, permission: str, company_id: UUID | None) -> list[UUID]:
    rows = (
        await rc.session.execute(
            text(
                "SELECT DISTINCT u.id FROM users u LEFT JOIN user_roles ur ON ur.user_id = u.id"
                " AND ur.deleted_at IS NULL LEFT JOIN role_permissions rp ON rp.role_id = ur.role_id"
                " AND rp.deleted_at IS NULL WHERE u.tier = 'company' AND u.company_id = :c"
                " AND u.status = 'active' AND u.deleted_at IS NULL AND (u.is_admin OR rp.permission_code = :p)"
            ),
            {"c": company_id, "p": permission},
        )
    ).all()
    return [r.id for r in rows]


async def _notify(rc: RequestContext, users: set[UUID], title: str, body: str, link: str) -> None:
    for user in sorted(users - {rc.principal.user_id}, key=str):
        await rc.session.execute(
            text(
                "INSERT INTO notifications (user_id, type, title, body, link) VALUES (:u, 'incident', :t, :b, :l)"
            ),
            {"u": user, "t": title, "b": body, "l": link},
        )


async def _notify_report(
    rc: RequestContext, incident_id: UUID, number: str, head: UUID | None, policies: list[object],
    fresh: list[UUID], company_id: UUID | None,
) -> None:  # fmt: skip
    link = f"/incidents/{incident_id}"
    people: set[UUID] = {p.coordinator_user_id for p in policies if p.coordinator_user_id}  # type: ignore[attr-defined]
    if head:
        people.add(head)
    if people:
        await _notify(rc, people, f"Incident {number} reported", "A new incident needs your attention.", link)
    if not policies:  # C-03: never silently create nothing
        reviewers = set(await _people(rc, "incidents.review", company_id))
        await _notify(
            rc, reviewers, f"Incident {number}: no policy matches",
            "No active policy covers this plant and date. Please check the register.", link,
        )  # fmt: skip
    if fresh:
        uploaders = await _people(rc, "data.upload", company_id)
        await _notify(
            rc, set(uploaders), f"Fresh data needed for incident {number}",
            "Please upload ERP data as on the incident date.", link,
        )  # fmt: skip
        today = (
            await rc.session.execute(text("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date"))
        ).scalar_one()
        for sid in fresh:
            for user in uploaders:
                await rc.session.execute(
                    text(
                        "INSERT INTO reminders (group_id, company_id, type, target_type, target_id, user_id,"
                        " due_date, channel) SELECT group_id, company_id, 'upload_due', 'incident_snapshot',"
                        " id, :u, :d, 'in_app' FROM incident_snapshots WHERE id = :s"
                        " ON CONFLICT DO NOTHING"
                    ),
                    {"u": user, "d": today, "s": sid},
                )


# ---- reading --------------------------------------------------------------------------------------------


async def list_incidents(
    rc: RequestContext, limit: int, cursor: str | None, status: str | None, plant_id: UUID | None
) -> IncidentPage:
    _need(rc, "incidents.report", "incidents.review")
    rows = (
        await rc.session.execute(
            text(
                f"SELECT {_COLS} FROM incidents i WHERE i.company_id = :c AND i.deleted_at IS NULL"  # noqa: S608  # nosec B608
                " AND (CAST(:st AS text) IS NULL OR i.status = :st)"
                " AND (CAST(:p AS uuid) IS NULL OR i.plant_id = :p)" + _PAGE.format(c="i")
            ),
            {"c": rc.require_company(), "st": status, "p": plant_id, **page_args(cursor, limit)},
        )
    ).all()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return IncidentPage(items=[_out(r) for r in page.items], next_cursor=page.next_cursor)


async def detail(rc: RequestContext, incident_id: UUID) -> IncidentDetail:
    _need(rc, "incidents.report", "incidents.review")
    scope = await company_scope(rc)
    row = (
        await rc.session.execute(
            text(
                f"SELECT {_COLS}, i.description_enc FROM incidents i WHERE i.id = :i AND i.company_id = :c"  # noqa: S608  # nosec B608
                " AND i.deleted_at IS NULL"
            ),
            {"i": incident_id, "c": scope.company_id},
        )
    ).first()
    if row is None:
        raise not_found()
    cipher = await cipher_for(rc.session, "company", cast(UUID, scope.company_id))
    photos = (
        await rc.session.execute(
            text(
                "SELECT id, file_name, scan_status FROM documents WHERE owner_type = 'incident'"
                " AND owner_id = :i AND deleted_at IS NULL ORDER BY created_at, id"
            ),
            {"i": incident_id},
        )
    ).all()
    links = (
        await rc.session.execute(
            text(
                "SELECT ip.policy_id, p.policy_no, ip.source, (SELECT min(c.due_at) FROM claim_deadlines c"
                " WHERE c.incident_id = ip.incident_id AND c.policy_id = ip.policy_id AND c.deleted_at IS NULL)"
                " AS due FROM incident_policies ip JOIN policies p ON p.id = ip.policy_id"
                " WHERE ip.incident_id = :i AND ip.deleted_at IS NULL ORDER BY p.policy_no"
            ),
            {"i": incident_id},
        )
    ).all()
    deadlines = (
        await rc.session.execute(
            text(
                "SELECT policy_id, type, due_at, met_at FROM claim_deadlines WHERE incident_id = :i"
                " AND deleted_at IS NULL ORDER BY due_at, policy_id"
            ),
            {"i": incident_id},
        )
    ).all()
    snaps = (
        await rc.session.execute(
            text(
                "SELECT id, feed, as_on_date, data, fresh_upload_requested, fresh_upload_received_at,"
                " created_at FROM incident_snapshots WHERE incident_id = :i AND deleted_at IS NULL"
                " ORDER BY feed, created_at, id"
            ),
            {"i": incident_id},
        )
    ).all()
    base = {k: v for k, v in row._mapping.items() if k != "description_enc"}
    return IncidentDetail(
        **base,
        description=cipher.decrypt("description", bytes(row.description_enc)),
        photos=[PhotoOut(document_id=p.id, file_name=p.file_name, scan_status=p.scan_status) for p in photos],
        policies=[
            PolicyLink(policy_id=x.policy_id, policy_no=x.policy_no, source=x.source, intimation_due_at=x.due)
            for x in links
        ],
        deadlines=[DeadlineOut(**d._mapping) for d in deadlines],
        snapshots=[
            SnapshotOut(
                id=s.id,
                feed=s.feed,
                as_on_date=s.as_on_date,
                no_data=s.data is None,
                data=s.data,
                fresh_upload_requested=s.fresh_upload_requested,
                fresh_upload_received_at=s.fresh_upload_received_at,
                created_at=s.created_at,
            )  # fmt: skip
            for s in snaps
        ],
    )


# ---- closing -------------------------------------------------------------------------------------------


async def close_without_claim(rc: RequestContext, incident_id: UUID, reason: str) -> IncidentDetail:
    _need(rc, "incidents.review")
    scope = await company_scope(rc)
    seen = (
        await rc.session.execute(
            text("SELECT status FROM incidents WHERE id = :i AND company_id = :c AND deleted_at IS NULL"),
            {"i": incident_id, "c": scope.company_id},
        )
    ).first()
    if seen is None:
        raise not_found()
    done = await rc.session.execute(
        text(
            "UPDATE incidents SET status = 'closed_no_claim', close_reason = :r WHERE id = :i"
            " AND status IN ('reported', 'under_review')"
        ),
        {"r": reason, "i": incident_id},
    )
    if done.rowcount == 0:  # a second reviewer, or a claim was opened meanwhile
        raise Problem(409, "already_decided", "This incident was already closed or turned into a claim.")
    await rc.session.execute(  # the intimation deadlines belonged to the incident, no claim uses them
        text(
            "UPDATE claim_deadlines SET deleted_at = now() WHERE incident_id = :i AND claim_id IS NULL"
            " AND deleted_at IS NULL"
        ),
        {"i": incident_id},
    )
    await rc.session.execute(
        text(
            "UPDATE reminders SET done_at = now() WHERE done_at IS NULL AND target_type = 'incident_snapshot'"
            " AND target_id IN (SELECT id FROM incident_snapshots WHERE incident_id = :i)"
        ),
        {"i": incident_id},
    )
    await rc.audit(
        "incidents.close", "incidents", incident_id,
        before={"status": seen.status}, after={"status": "closed_no_claim"},
        company_id=scope.company_id, group_id=scope.group_id,
    )  # fmt: skip
    return await detail(rc, incident_id)
