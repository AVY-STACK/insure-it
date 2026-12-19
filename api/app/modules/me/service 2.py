from uuid import UUID

from sqlalchemy import text

from app.core.errors import Problem
from app.core.keys import cipher_for, scope_of
from app.core.pagination import Cursor, decode_cursor, make_page
from app.core.session import RequestContext
from app.modules.me.schemas import (
    CurrentUser,
    NotificationOut,
    NotificationPage,
    Preferences,
    PreferencesUpdate,
    Scope,
    SupportSession,
)


async def _scope(rc: RequestContext, table: str, ident: UUID | None) -> Scope | None:
    if ident is None:
        return None
    row = (
        await rc.session.execute(
            text(f"SELECT id, name, alias FROM {table} WHERE id = :i AND deleted_at IS NULL"),  # noqa: S608  # nosec B608
            {"i": ident},
        )
    ).first()
    return Scope(id=row.id, name=row.name, alias=row.alias) if row else None


async def preferences(rc: RequestContext) -> Preferences:
    row = (
        await rc.session.execute(
            text("SELECT theme, email_notifications FROM user_preferences WHERE user_id = :u"),
            {"u": rc.principal.user_id},
        )
    ).first()
    return Preferences(
        theme_preference=row.theme if row else "system",
        email_notifications=row.email_notifications if row else True,
    )


async def update_preferences(rc: RequestContext, body: PreferencesUpdate) -> Preferences:
    before = await preferences(rc)
    theme = body.theme or before.theme_preference
    notify = before.email_notifications if body.email_notifications is None else body.email_notifications
    await rc.session.execute(
        text(
            "INSERT INTO user_preferences (user_id, theme, email_notifications) VALUES (:u, :t, :e)"
            " ON CONFLICT (user_id) DO UPDATE SET theme = :t, email_notifications = :e"
        ),
        {"u": rc.principal.user_id, "t": theme, "e": notify},
    )
    after = Preferences(theme_preference=theme, email_notifications=notify)
    await rc.audit(
        "user_preferences.update", "user_preferences", rc.principal.user_id,
        before=before.model_dump(), after=after.model_dump(),
    )  # fmt: skip
    return after


async def support_session(rc: RequestContext) -> SupportSession | None:
    if rc.principal.tier != "platform" or rc.company_id is None:
        return None
    row = (
        await rc.session.execute(
            text(
                "SELECT g.mode, g.ends_at, c.name FROM support_grants g JOIN companies c ON c.id = :c"
                " WHERE g.group_id = c.group_id AND (g.scope = 'group' OR g.company_id = c.id)"
                " AND g.revoked_at IS NULL AND g.deleted_at IS NULL AND g.starts_at <= clock_timestamp()"
                " AND g.ends_at > clock_timestamp() ORDER BY (g.mode = 'read_write') DESC, g.ends_at DESC"
                " LIMIT 1"
            ),
            {"c": rc.company_id},
        )
    ).first()
    return SupportSession(company_name=row.name, mode=row.mode, ends_at=row.ends_at) if row else None


async def current_user(rc: RequestContext) -> CurrentUser:
    p = rc.principal
    name_enc = (
        await rc.session.execute(text("SELECT name_enc FROM users WHERE id = :u"), {"u": p.user_id})
    ).scalar_one()
    scope, scope_id = scope_of(p.tier, p.group_id, p.company_id)
    name = (await cipher_for(rc.session, scope, scope_id)).decrypt("name", bytes(name_enc))
    prefs = await preferences(rc)
    return CurrentUser(
        id=p.user_id,
        name=name,
        tier=p.tier,
        is_admin=p.is_admin,
        permissions=sorted(p.permissions),
        group=await _scope(rc, "groups", p.group_id),
        company=await _scope(rc, "companies", rc.company_id),
        theme_preference=prefs.theme_preference,
        email_notifications=prefs.email_notifications,
        support_session=await support_session(rc),
    )


async def notifications(rc: RequestContext, limit: int, raw_cursor: str | None) -> NotificationPage:
    cursor: Cursor | None = decode_cursor(raw_cursor)
    rows = (
        await rc.session.execute(
            text(
                "SELECT id, title, body, link, created_at, read_at FROM notifications"
                " WHERE user_id = :u AND deleted_at IS NULL"
                " AND (CAST(:ts AS timestamptz) IS NULL OR created_at < :ts"
                " OR (created_at = :ts AND id > :id))"
                " ORDER BY created_at DESC, id ASC LIMIT :n"
            ),
            {
                "u": rc.principal.user_id,
                "ts": cursor.created_at if cursor else None,
                "id": cursor.id if cursor else UUID(int=0),
                "n": limit + 1,
            },
        )
    ).all()
    unread = (
        await rc.session.execute(
            text(
                "SELECT count(*) FROM notifications"
                " WHERE user_id = :u AND read_at IS NULL AND deleted_at IS NULL"
            ),
            {"u": rc.principal.user_id},
        )
    ).scalar_one()
    page = make_page(rows, limit, lambda r: (r.created_at, r.id))
    return NotificationPage(
        items=[
            NotificationOut(
                id=r.id, title=r.title, body=r.body, link=r.link, created_at=r.created_at, read_at=r.read_at
            )
            for r in page.items
        ],
        unread_count=unread,
        next_cursor=page.next_cursor,
    )


async def mark_read(rc: RequestContext, notification_id: UUID) -> None:
    done = await rc.session.execute(
        text(
            "UPDATE notifications SET read_at = coalesce(read_at, now())"
            " WHERE id = :i AND user_id = :u AND deleted_at IS NULL"
        ),
        {"i": notification_id, "u": rc.principal.user_id},
    )
    if done.rowcount != 1:  # type: ignore[attr-defined]
        raise Problem(404, "not_found", "Not found.")


async def mark_all_read(rc: RequestContext) -> None:
    await rc.session.execute(
        text(
            "UPDATE notifications SET read_at = now()"
            " WHERE user_id = :u AND read_at IS NULL AND deleted_at IS NULL"
        ),
        {"u": rc.principal.user_id},
    )
