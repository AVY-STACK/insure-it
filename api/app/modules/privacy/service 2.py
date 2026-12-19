"""Consent notices, consent on save, withdrawal with anonymisation, retention rules.

Withdrawal for the purpose "run_insurance_claims" anonymises the person (name, e-mail, phone, secrets) and
ends their sessions at once (their status is no longer 'active'). Claim and policy history stay and show
"Former user <short id>". Consent withdrawal wins over last-admin protection (D-011), except for the last
Platform Admin: that one is recorded now and completed when a second Platform Admin exists.
"""

from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.context import Tier
from app.core.errors import Problem
from app.core.keys import cipher_for, scope_of
from app.core.session import RequestContext
from app.modules.common import ConsentIn, forbidden, not_found
from app.modules.privacy.schemas import (
    ConsentList,
    ConsentOut,
    NoticeList,
    NoticeOut,
    RetentionList,
    RetentionRuleOut,
    RetentionRuleSet,
    WithdrawOut,
)

CLAIMS_PURPOSE = "run_insurance_claims"
TODAY_IST = "(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date"


async def latest_published(rc: RequestContext, purpose: str) -> int | None:
    row = await rc.session.execute(
        text(
            "SELECT max(version) FROM consent_notices"  # noqa: S608  # nosec B608
            f" WHERE purpose = :p AND deleted_at IS NULL AND effective_from <= {TODAY_IST}"
        ),
        {"p": purpose},
    )
    value = row.scalar_one()
    return int(value) if value is not None else None


async def require_consent(rc: RequestContext, consent: ConsentIn | None) -> ConsentIn:
    """The save is refused unless it carries consent to the current published notice."""
    if consent is None:
        raise Problem(422, "consent_required", "Consent to the privacy notice is required to save this.")
    latest = await latest_published(rc, consent.purpose)
    if latest is None:
        raise Problem(
            422,
            "notice_not_published",
            "The privacy notice is not published yet, so personal data cannot be saved.",
        )
    if consent.notice_version != latest:
        raise Problem(422, "notice_invalid", "The consent names a notice version that is not current.")
    return consent


async def record_consent(
    rc: RequestContext,
    consent: ConsentIn,
    *,
    person_id: UUID,
    tier: Tier,
    group_id: UUID | None,
    company_id: UUID | None,
    record_id: UUID | None = None,
) -> None:
    await rc.session.execute(
        text(
            "INSERT INTO consent_records (tier, group_id, company_id, person_type, person_id, purpose,"
            " notice_version, given_by, record_type, record_id) VALUES (:t, :g, :c, 'user', :p, :pu, :v, :by,"
            " 'users', :r)"
        ),
        {
            "t": tier, "g": group_id, "c": company_id, "p": person_id, "pu": consent.purpose,
            "v": consent.notice_version, "by": rc.principal.user_id, "r": record_id or person_id,
        },
    )  # fmt: skip


# ---- notices ----------------------------------------------------------------------------------------


def _notice(r: object) -> NoticeOut:
    return NoticeOut(
        id=r.id, purpose=r.purpose, version=r.version, text=r.text,  # type: ignore[attr-defined]
        effective_from=r.effective_from, published=r.effective_from is not None,  # type: ignore[attr-defined]
    )  # fmt: skip


async def list_notices(rc: RequestContext) -> NoticeList:
    """Everyone sees published notices. Only the platform sees drafts."""
    only = "" if rc.principal.tier == "platform" else " AND effective_from IS NOT NULL"
    rows = (
        await rc.session.execute(
            text(
                "SELECT id, purpose, version, text, effective_from FROM consent_notices"  # noqa: S608  # nosec B608
                f" WHERE deleted_at IS NULL{only} ORDER BY purpose, version DESC"
            )
        )
    ).all()
    return NoticeList(items=[_notice(r) for r in rows])


async def create_notice(rc: RequestContext, purpose: str, body: str) -> NoticeOut:
    draft = (
        await rc.session.execute(
            text(
                "SELECT 1 FROM consent_notices WHERE purpose = :p AND effective_from IS NULL AND "
                "deleted_at IS NULL"
            ),
            {"p": purpose},
        )
    ).first()
    if draft:
        raise Problem(409, "draft_exists", "There is already a draft for this purpose. Edit or publish it.")
    notice_id = uuid4()
    row = (
        await rc.session.execute(
            text(
                "INSERT INTO consent_notices (id, purpose, version, text)"
                " SELECT :i, :p, coalesce(max(version), 0) + 1, :t FROM consent_notices WHERE purpose = :p"
                " RETURNING id, purpose, version, text, effective_from"
            ),
            {"i": notice_id, "p": purpose, "t": body},
        )
    ).one()
    await rc.audit(
        "consent_notice.create",
        "consent_notices",
        notice_id,
        after={"purpose": purpose, "version": row.version},
    )
    return _notice(row)


async def update_notice(rc: RequestContext, notice_id: UUID, body: str) -> NoticeOut:
    row = (
        await rc.session.execute(
            text(
                "UPDATE consent_notices SET text = :t WHERE id = :i AND effective_from IS NULL"
                " AND deleted_at IS NULL RETURNING id, purpose, version, text, effective_from"
            ),
            {"t": body, "i": notice_id},
        )
    ).first()
    if row is None:
        await _draft_or_published(rc, notice_id)
    assert row is not None  # noqa: S101  # nosec B101
    await rc.audit("consent_notice.update", "consent_notices", notice_id, after={"version": row.version})
    return _notice(row)


async def _draft_or_published(rc: RequestContext, notice_id: UUID) -> None:
    found = (
        await rc.session.execute(
            text("SELECT 1 FROM consent_notices WHERE id = :i AND deleted_at IS NULL"), {"i": notice_id}
        )
    ).first()
    if found is None:
        raise not_found()
    raise Problem(409, "notice_published", "A published notice cannot change. Create a new version.")


async def publish_notice(rc: RequestContext, notice_id: UUID) -> NoticeOut:
    row = (
        await rc.session.execute(
            text(
                f"UPDATE consent_notices SET effective_from = {TODAY_IST}"  # noqa: S608  # nosec B608
                " WHERE id = :i AND effective_from IS NULL AND deleted_at IS NULL"
                " RETURNING id, purpose, version, text, effective_from"
            ),
            {"i": notice_id},
        )
    ).first()
    if row is None:
        await _draft_or_published(rc, notice_id)
    assert row is not None  # noqa: S101  # nosec B101
    await rc.audit(
        "consent_notice.publish",
        "consent_notices",
        notice_id,
        after={"purpose": row.purpose, "version": row.version},
    )
    return _notice(row)


# ---- consent of a person -----------------------------------------------------------------------------


async def my_consents(rc: RequestContext, user_id: UUID | None = None) -> ConsentList:
    who = user_id or rc.principal.user_id
    rows = (
        await rc.session.execute(
            text(
                "SELECT id, purpose, notice_version, given_at, given_by, withdrawn_at, withdrawn_by,"
                " withdrawal_reason FROM consent_records WHERE person_id = :u AND deleted_at IS NULL"
                " ORDER BY given_at DESC, id LIMIT 200"
            ),
            {"u": who},
        )
    ).all()
    return ConsentList(items=[ConsentOut(**r._mapping) for r in rows])


async def give_own_consent(rc: RequestContext, purpose: str, version: int) -> None:
    """For a person whose account was created before any notice existed (the seeded Platform Admin)."""
    consent = await require_consent(rc, ConsentIn(notice_version=version, purpose=purpose))
    p = rc.principal
    await record_consent(
        rc, consent, person_id=p.user_id, tier=p.tier, group_id=p.group_id, company_id=p.company_id
    )
    await rc.audit("consent.give", "users", p.user_id, after={"purpose": purpose, "version": version})


async def _may_act_for(rc: RequestContext, target_tier: str) -> bool:
    p = rc.principal
    if not p.is_admin:
        return False
    return {
        "company": ("company", "group", "platform"),
        "group": ("group", "platform"),
        "platform": ("platform",),
    }[target_tier].count(p.tier) > 0


async def anonymise(
    rc: RequestContext, user_id: UUID, tier: Tier, group_id: UUID | None, company_id: UUID | None
) -> None:
    scope, scope_id = scope_of(tier, group_id, company_id)
    cipher = await cipher_for(rc.session, scope, scope_id)
    await rc.session.execute(
        text(
            "UPDATE users SET name_enc = :n, email_enc = NULL, email_hmac = NULL, phone_enc = NULL,"
            " password_hash = NULL, totp_secret_enc = NULL, mfa_enabled = false, status = 'anonymised'"
            " WHERE id = :u"
        ),
        {"n": cipher.encrypt("name", f"Former user {user_id.hex[:8]}"), "u": user_id},
    )


async def withdraw(rc: RequestContext, user_id: UUID, purpose: str, reason: str | None) -> WithdrawOut:
    target = (
        await rc.session.execute(
            text(
                "SELECT id, tier, group_id, company_id, status, is_admin FROM users WHERE id = :u AND "
                "deleted_at IS NULL"
            ),
            {"u": user_id},
        )
    ).first()
    if target is None:
        raise not_found()
    own = user_id == rc.principal.user_id
    if not own and not await _may_act_for(rc, target.tier):
        raise forbidden()
    done = await rc.session.execute(
        text(
            "UPDATE consent_records SET withdrawn_at = now(), withdrawn_by = :by, withdrawal_reason = :r"
            " WHERE person_id = :u AND purpose = :p AND withdrawn_at IS NULL AND deleted_at IS NULL"
        ),
        {"by": rc.principal.user_id, "r": reason, "u": user_id, "p": purpose},
    )
    if done.rowcount == 0:  # type: ignore[attr-defined]
        raise Problem(409, "no_consent", "There is no active consent for this purpose.")
    await rc.audit("consent.withdraw", "users", user_id, after={"purpose": purpose, "by_self": own})
    if purpose != CLAIMS_PURPOSE or target.status == "anonymised":
        return WithdrawOut(anonymised=False)
    if target.tier == "platform" and target.is_admin and not await _another_platform_admin(rc, user_id):
        return WithdrawOut(anonymised=False, deferred=True)
    await anonymise(rc, user_id, target.tier, target.group_id, target.company_id)
    await rc.audit("users.anonymise", "users", user_id, after={"status": "anonymised"})
    await _notify_admins(rc, target.tier, target.group_id, target.company_id, user_id)
    return WithdrawOut(anonymised=True)


async def _another_platform_admin(rc: RequestContext, user_id: UUID) -> bool:
    row = await rc.session.execute(
        text(
            "SELECT 1 FROM users WHERE tier = 'platform' AND is_admin AND status = 'active'"
            " AND deleted_at IS NULL AND id <> :u LIMIT 1"
        ),
        {"u": user_id},
    )
    return row.first() is not None


async def _notify_admins(
    rc: RequestContext, tier: str, group_id: UUID | None, company_id: UUID | None, who: UUID
) -> None:
    """The tier above learns at once that open tasks need a new owner (a company's own admins for a user)."""
    args: dict[str, UUID | None]
    if tier == "company":
        where, args = "tier = 'company' AND company_id = :s", {"s": company_id}
    elif tier == "group":
        where, args = "tier = 'group' AND group_id = :s", {"s": group_id}
    else:
        where, args = "tier = 'platform'", {}
    admins = (
        await rc.session.execute(
            text(
                f"SELECT id FROM users WHERE {where} AND is_admin AND status = 'active' AND deleted_at IS "  # noqa: S608  # nosec B608
                f"NULL AND id <> :w"
            ),
            {**args, "w": who},
        )
    ).all()
    for a in admins:
        await rc.session.execute(
            text(
                "INSERT INTO notifications (user_id, type, title, body, link) VALUES (:u, 'privacy', :t, "
                ":b, '/users')"
            ),
            {
                "u": a.id,
                "t": "A user withdrew consent",
                "b": "A user withdrew consent and was anonymised. Reassign their open tasks.",
            },
        )


async def complete_deferred_withdrawals(rc: RequestContext) -> int:
    """Called when a Platform Admin is added: finishes withdrawals that waited for a second admin."""
    rows = (
        await rc.session.execute(
            text(
                "SELECT DISTINCT u.id FROM users u JOIN consent_records c ON c.person_id = u.id"
                " WHERE u.tier = 'platform' AND u.status = 'active' AND u.deleted_at IS NULL"
                " AND c.purpose = :p AND c.withdrawn_at IS NOT NULL"
            ),
            {"p": CLAIMS_PURPOSE},
        )
    ).all()
    done = 0
    for r in rows:
        if await _another_platform_admin(rc, r.id):
            await anonymise(rc, r.id, "platform", None, None)
            await rc.audit("users.anonymise", "users", r.id, after={"status": "anonymised", "deferred": True})
            done += 1
    return done


# ---- retention rules ---------------------------------------------------------------------------------


async def list_rules(rc: RequestContext) -> RetentionList:
    rows = (
        await rc.session.execute(
            text(
                "SELECT record_type, years, end_action FROM retention_rules WHERE deleted_at IS NULL "
                "ORDER BY record_type"
            )
        )
    ).all()
    items = [
        RetentionRuleOut(record_type=r.record_type, years=r.years, end_action=r.end_action) for r in rows
    ]
    return RetentionList(items=items, unset_count=sum(1 for i in items if i.years is None))


async def set_rule(rc: RequestContext, record_type: str, body: RetentionRuleSet) -> RetentionRuleOut:
    before = (
        await rc.session.execute(
            text(
                "SELECT id, years, end_action FROM retention_rules WHERE record_type = :r AND deleted_at "
                "IS NULL"
            ),
            {"r": record_type},
        )
    ).first()
    if before is None:
        raise not_found()
    await rc.session.execute(
        text("UPDATE retention_rules SET years = :y, end_action = :a WHERE id = :i"),
        {"y": body.years, "a": body.end_action, "i": before.id},
    )
    await rc.audit(
        "retention_rule.set", "retention_rules", before.id,
        before={"years": before.years, "end_action": before.end_action},
        after={"record_type": record_type, "years": body.years, "end_action": body.end_action},
    )  # fmt: skip
    return RetentionRuleOut(record_type=record_type, years=body.years, end_action=body.end_action)


async def consents_of(rc: RequestContext, user_id: UUID) -> ConsentList:
    """An admin reads a person's consents; a person reads their own. Other people get 404."""
    visible = await rc.session.execute(
        text("SELECT tier FROM users WHERE id = :u AND deleted_at IS NULL"), {"u": user_id}
    )
    row = visible.first()
    if row is None:
        raise not_found()
    if user_id != rc.principal.user_id and not await _may_act_for(rc, row.tier):
        raise forbidden()
    return await my_consents(rc, user_id)
