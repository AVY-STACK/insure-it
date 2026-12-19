from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.queue import JobQueue
from app.core.session import ApiRoute, RequestContext, signed_in
from app.core.storage import Storage
from app.modules.common import CursorParam, Limit
from app.modules.documents import service
from app.modules.documents.schemas import (
    CategoryList,
    DocumentOut,
    DocumentPage,
    DownloadUrl,
    OwnerType,
    UploadRequest,
    UploadStarted,
    VersionList,
)

router = APIRouter(tags=["documents"], route_class=ApiRoute)
Anyone = Annotated[RequestContext, Depends(signed_in(), scope="function")]


def storage_of(request: Request) -> Storage:
    s: Storage = request.app.state.storage
    return s


def queue_of(request: Request) -> JobQueue:
    q: JobQueue = request.app.state.queue
    return q


Store = Annotated[Storage, Depends(storage_of)]
Jobs = Annotated[JobQueue, Depends(queue_of)]


@router.post("/documents/uploads", response_model=UploadStarted, status_code=201)
async def start_upload(body: UploadRequest, rc: Anyone, storage: Store) -> UploadStarted:
    return await service.start_upload(rc, storage, body)


@router.post("/documents/{document_id}/complete", response_model=DocumentOut)
async def complete_upload(document_id: UUID, rc: Anyone, storage: Store, queue: Jobs) -> DocumentOut:
    return await service.complete_upload(rc, storage, queue, document_id)


@router.get("/documents", response_model=DocumentPage)
async def list_documents(
    rc: Anyone, limit: Limit = 25, cursor: CursorParam = None,
    owner_type: Annotated[OwnerType | None, Query()] = None, owner_id: UUID | None = None,
    category_id: UUID | None = None, expiring_before: date | None = None, all_versions: bool = False,
) -> DocumentPage:  # fmt: skip
    return await service.list_documents(
        rc, limit, cursor, owner_type=owner_type, owner_id=owner_id, category_id=category_id,
        expiring_before=expiring_before, all_versions=all_versions,
    )  # fmt: skip


@router.get("/documents/{document_id}", response_model=DocumentOut)
async def get_document(document_id: UUID, rc: Anyone) -> DocumentOut:
    return await service.get(rc, document_id)


@router.get("/documents/{document_id}/versions", response_model=VersionList)
async def document_versions(document_id: UUID, rc: Anyone) -> VersionList:
    return await service.versions(rc, document_id)


@router.post("/documents/{document_id}/download-url", response_model=DownloadUrl)
async def download_url(document_id: UUID, rc: Anyone, storage: Store, response: Response) -> DownloadUrl:
    response.headers["Cache-Control"] = "no-store"  # the URL is a bearer credential
    return await service.download_url(rc, storage, document_id)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(document_id: UUID, rc: Anyone) -> Response:
    await service.delete(rc, document_id)
    return Response(status_code=204)


@router.get("/document-categories", response_model=CategoryList)
async def categories(
    rc: Anyone, attached_to: Literal["policy", "claim", "company"] | None = None
) -> CategoryList:
    return await service.categories(rc, attached_to)
