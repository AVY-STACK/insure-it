"""notify_template_approved (C-16): Platform cannot read policies, so the worker finds the companies
itself, one by one, and each company is handled in its own context and its own transaction.

The message holds only the template version ID. Companies come from the narrow definer function
`fn_companies_using_template`; users, notices and links are read and written under that company's RLS.
Notices name the document, insurer and policy type, never the submitter. Redelivery adds nothing: a notice
with the same link is not written twice."""

import logging
from uuid import UUID, uuid4

from sqlalchemy import text

from app.core.context import TenantContext
from app.core.db import tenant_session
from app.core.queue import Message
from app.jobs.worker import Services, job

log = logging.getLogger("app.jobs.templates")
NOTICE_TYPE = "template_approved"


@job("notify_template_approved")
async def notify_template_approved(msg: Message, svc: Services) -> None:
    async with tenant_session(TenantContext(user_id=None, tier="platform"), worker=True) as s:
        info = (
            await s.execute(
                text(
                    "SELECT v.version_no, v.template_id, ci.policy_type_id, t.insurer_id, ci.document_name,"
                    " pt.name AS type_name,"
                    " i.name AS insurer_name FROM template_versions v"
                    " JOIN templates t ON t.id = v.template_id"
                    " JOIN checklist_items ci ON ci.id = t.checklist_item_id"
                    " JOIN policy_types pt ON pt.id = ci.policy_type_id"
                    " LEFT JOIN insurers i ON i.id = t.insurer_id WHERE v.id = :v AND v.status = 'approved'"
                ),
                {"v": msg.record_id},
            )
        ).first()
        if info is None:
            return  # archived or gone since the message was sent
        companies = (
            await s.execute(
                text("SELECT group_id, company_id FROM fn_companies_using_template(:pt, :ins)"),
                {"pt": info.policy_type_id, "ins": info.insurer_id},
            )
        ).all()
    title = "New template available"
    who = f" for {info.insurer_name}" if info.insurer_name else ""
    body = f"{info.document_name}{who} ({info.type_name}), version {info.version_no}."
    link = f"/templates?template={info.template_id}&version={info.version_no}"
    for c in companies:
        ctx = TenantContext(
            user_id=None, tier="company", group_id=c.group_id, company_id=c.company_id,
            request_id=msg.request_id or uuid4(),
        )  # fmt: skip
        await _notify_company(ctx, link, title, body)


async def _notify_company(ctx: TenantContext, link: str, title: str, body: str) -> None:
    async with tenant_session(ctx, worker=True) as s:
        people: list[UUID] = [
            r.id
            for r in (
                await s.execute(
                    text(
                        "SELECT DISTINCT u.id FROM users u LEFT JOIN user_roles ur ON ur.user_id = u.id"
                        " AND ur.deleted_at IS NULL LEFT JOIN role_permissions rp ON rp.role_id = ur.role_id"
                        " AND rp.deleted_at IS NULL WHERE u.tier = 'company' AND u.status = 'active'"
                        " AND u.deleted_at IS NULL AND (u.is_admin OR rp.permission_code = 'policies.edit')"
                    )
                )
            ).all()
        ]
    for user_id in people:
        # The notice is written in the person's own row context: only there can the worker see whether
        # this notice exists already, which keeps a redelivered message from notifying twice.
        own = TenantContext(
            user_id=user_id, tier="company", group_id=ctx.group_id, company_id=ctx.company_id,
            request_id=ctx.request_id,
        )  # fmt: skip
        async with tenant_session(own, worker=True) as s:
            await s.execute(
                text(
                    "INSERT INTO notifications (user_id, type, title, body, link)"
                    " SELECT :u, :t, :ti, :b, :l WHERE NOT EXISTS (SELECT 1 FROM notifications"
                    " WHERE user_id = :u AND type = :t AND link = :l)"
                ),
                {"u": user_id, "t": NOTICE_TYPE, "ti": title, "b": body, "l": link},
            )
