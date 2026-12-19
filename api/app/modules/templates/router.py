from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.core.session import ApiRoute, RequestContext, platform, signed_in
from app.modules.common import CursorParam, Limit
from app.modules.templates import service
from app.modules.templates.schemas import (
    ApproveIn,
    QueuePage,
    RejectIn,
    ReviewOut,
    SubmissionIn,
    SubmissionOut,
    SubmissionPage,
    TemplateDownload,
    TemplateOut,
    TemplatePage,
    TemplateSlotIn,
)

router = APIRouter(tags=["templates"], route_class=ApiRoute)
Anyone = Annotated[RequestContext, Depends(signed_in(), scope="function")]
Platform = Annotated[RequestContext, Depends(platform(), scope="function")]


def blob_of(request: Request) -> service.BlobStore:
    store: service.BlobStore = request.app.state.storage
    return store


def jobs_of(request: Request) -> service.JobSender:
    sender: service.JobSender = request.app.state.queue
    return sender


Blob = Annotated[service.BlobStore, Depends(blob_of)]
Jobs = Annotated[service.JobSender, Depends(jobs_of)]


@router.get("/templates", response_model=TemplatePage)
async def list_templates(
    rc: Anyone, limit: Limit = 25, cursor: CursorParam = None,
    insurer_id: UUID | None = None, policy_type_id: UUID | None = None,
) -> TemplatePage:  # fmt: skip
    return await service.list_templates(rc, limit, cursor, insurer_id, policy_type_id)


@router.get("/templates/submissions", response_model=SubmissionPage)
async def my_submissions(
    rc: Anyone, limit: Limit = 25, cursor: CursorParam = None,
    status: Annotated[Literal["pending", "approved", "rejected"] | None, Query()] = None,
) -> SubmissionPage:  # fmt: skip
    return await service.list_submissions(rc, limit, cursor, status)


@router.get("/templates/{template_id}/download", response_model=TemplateDownload)
async def download_template(template_id: UUID, rc: Anyone, blob: Blob) -> TemplateDownload:
    return await service.download(rc, blob, template_id)


@router.post("/templates/{template_id}/submissions", response_model=SubmissionOut, status_code=201)
async def submit_version(template_id: UUID, body: SubmissionIn, rc: Anyone) -> SubmissionOut:
    return await service.submit(rc, template_id, body.document_id)


@router.post("/platform/templates", response_model=TemplateOut, status_code=201)
async def create_slot(body: TemplateSlotIn, rc: Platform) -> TemplateOut:
    return await service.create_slot(rc, body)


@router.get("/platform/template-queue", response_model=QueuePage)
async def queue(
    rc: Platform, blob: Blob, limit: Limit = 25, cursor: CursorParam = None,
    status: Annotated[Literal["pending", "approved", "rejected"], Query()] = "pending",
) -> QueuePage:  # fmt: skip
    return await service.queue(rc, blob, limit, cursor, status)


@router.get("/platform/template-submissions/{submission_id}/download", response_model=TemplateDownload)
async def review_download(submission_id: UUID, rc: Platform, blob: Blob) -> TemplateDownload:
    return await service.review_download(rc, blob, submission_id)


@router.post("/platform/template-submissions/{submission_id}/approve", response_model=ReviewOut)
async def approve(submission_id: UUID, body: ApproveIn, rc: Platform, blob: Blob, jobs: Jobs) -> ReviewOut:
    return await service.approve(rc, blob, jobs, submission_id, body.acknowledge_manual_check)


@router.post("/platform/template-submissions/{submission_id}/reject", response_model=ReviewOut)
async def reject(submission_id: UUID, body: RejectIn, rc: Platform) -> ReviewOut:
    return await service.reject(rc, submission_id, body.note)
