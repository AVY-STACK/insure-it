"""Daily retention job (AC-05-22, AC-05-23, W-3).

Only the Platform Admin's rules drive it. An unset rule does nothing. The job anonymises; it never deletes
(D-007: the application roles have no DELETE right), so a rule with end action `delete` is reported as
skipped. Today the job covers `claims`: the contacts of claims closed at least `years` ago lose their name,
e-mail and phone. Other record types are listed as not yet supported rather than silently ignored.

Each company is handled in its own tenant transaction as the worker role, so RLS still applies."""

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import text

from app.core.audit import write_audit
from app.core.context import TenantContext
from app.core.crypto import FieldCipher
from app.core.db import tenant_session
from app.core.keys import cipher_for

log = logging.getLogger("app.retention")
FORMER = "Former contact "
SUPPORTED = {"claims"}


@dataclass
class RetentionReport:
    anonymised: int = 0
    companies: int = 0
    skipped_delete: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)


def _already(cipher: FieldCipher, blob: bytes) -> bool:
    try:
        return cipher.decrypt("name", blob).startswith(FORMER)
    except Exception:  # unreadable data is overwritten, not kept
        return False


async def _companies() -> list[tuple[UUID, UUID]]:
    async with tenant_session(TenantContext(user_id=None, tier="platform"), worker=True) as s:
        rows = (await s.execute(text("SELECT id, group_id FROM companies WHERE deleted_at IS NULL"))).all()
    return [(r.id, r.group_id) for r in rows]


async def _anonymise_company(group_id: UUID, company_id: UUID, cutoff: date) -> int:
    ctx = TenantContext(user_id=None, tier="company", group_id=group_id, company_id=company_id)
    async with tenant_session(ctx, worker=True) as s:
        rows = (
            await s.execute(
                text(
                    "SELECT cc.id, cc.name_enc FROM claim_contacts cc JOIN claims c ON c.id = cc.claim_id"
                    " WHERE c.stage = 'closed' AND c.deleted_at IS NULL AND cc.deleted_at IS NULL AND ("
                    "   SELECT max(h.changed_at) FROM claim_status_history h"
                    "   WHERE h.claim_id = c.id AND h.to_stage = 'closed') < CAST(:cut AS date) + 1"
                ),
                {"cut": cutoff},
            )
        ).all()
        if not rows:
            return 0
        cipher = await cipher_for(s, "company", company_id)
        done = 0
        for r in rows:
            if _already(cipher, bytes(r.name_enc)):
                continue  # anonymised on an earlier run
            await s.execute(
                text(
                    "UPDATE claim_contacts SET name_enc = :n, email_enc = NULL, phone_enc = NULL WHERE "
                    "id = :i"
                ),
                {"n": cipher.encrypt("name", FORMER + r.id.hex[:8]), "i": r.id},
            )
            done += 1
        if done:
            await write_audit(
                s, ctx, action="retention.anonymise", entity_type="claim_contacts",
                after={"rows": done, "rule": "claims", "cutoff": cutoff.isoformat()}, company_id=company_id,
            )  # fmt: skip
        return done


async def run_retention(today: date | None = None) -> RetentionReport:
    today = today or datetime.now(UTC).date()
    report = RetentionReport()
    async with tenant_session(TenantContext(user_id=None, tier="platform"), worker=True) as s:
        rules = (
            await s.execute(
                text(
                    "SELECT record_type, years, end_action FROM retention_rules"
                    " WHERE years IS NOT NULL AND end_action IS NOT NULL AND deleted_at IS NULL"
                )
            )
        ).all()
    for rule in rules:
        if rule.end_action == "delete":
            report.skipped_delete.append(rule.record_type)
        elif rule.record_type not in SUPPORTED:
            report.unsupported.append(rule.record_type)
    claims = next((r for r in rules if r.record_type == "claims" and r.end_action == "anonymise"), None)
    if claims is None:
        return report  # nothing is set: nothing happens
    try:
        cutoff = today.replace(year=today.year - claims.years)
    except ValueError:  # 29 February
        cutoff = today.replace(year=today.year - claims.years, day=28)
    for company_id, group_id in await _companies():
        report.companies += 1
        report.anonymised += await _anonymise_company(group_id, company_id, cutoff)
    log.info("retention run", extra={"anonymised": report.anonymised, "companies": report.companies})
    return report
