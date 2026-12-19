from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.errors import Problem
from app.core.session import ApiRoute, RequestContext, permission, signed_in
from app.core.storage import attachment_disposition
from app.modules.common import CursorParam, Limit
from app.modules.data_uploads import get_feed
from app.modules.erp import service
from app.modules.erp.files import FileReader
from app.modules.erp.schemas import (
    FeedParam,
    FeedStatusList,
    InspectIn,
    InspectOut,
    MappingIn,
    MappingOut,
    SyncRunOut,
    SyncRunPage,
    UploadIn,
    UploadResult,
)

router = APIRouter(tags=["erp"], route_class=ApiRoute)
Uploader = Annotated[RequestContext, Depends(permission("data.upload"), scope="function")]
Reader = Annotated[RequestContext, Depends(signed_in(), scope="function")]  # data.upload or reports.view


def files_of(request: Request) -> FileReader:
    reader: FileReader | None = getattr(request.app.state, "erp_files", None)
    if reader is None:
        raise Problem(503, "file_store_unavailable", "File uploads are not available right now.")
    return reader


Files = Annotated[FileReader, Depends(files_of)]


def _download(content: bytes, file_name: str) -> Response:
    return Response(
        content,
        media_type=service.XLSX,
        headers={"Content-Disposition": attachment_disposition(file_name), "Cache-Control": "no-store"},
    )


@router.get("/erp/feeds", response_model=FeedStatusList)
async def feed_status(rc: Reader) -> FeedStatusList:
    return await service.feed_status(rc)


@router.get("/erp/feeds/{feed}/template")
async def download_template(feed: FeedParam, rc: Uploader) -> Response:
    return _download(await service.template_file(rc, get_feed(feed)), f"{feed}-template.xlsx")


@router.get("/erp/feeds/{feed}/current-data")
async def download_current_data(feed: FeedParam, rc: Uploader, plant_id: UUID | None = None) -> Response:
    return _download(await service.current_data_file(rc, get_feed(feed), plant_id), f"{feed}-current.xlsx")


@router.get("/erp/feeds/{feed}/mapping", response_model=MappingOut)
async def get_mapping(feed: FeedParam, rc: Uploader) -> MappingOut:
    return MappingOut(feed=feed, mapping=await service.get_mapping(rc, get_feed(feed)))


@router.put("/erp/feeds/{feed}/mapping", response_model=MappingOut)
async def save_mapping(feed: FeedParam, body: MappingIn, rc: Uploader) -> MappingOut:
    return await service.save_mapping(rc, get_feed(feed), body.mapping)


@router.post("/erp/feeds/{feed}/inspect", response_model=InspectOut)
async def inspect(feed: FeedParam, body: InspectIn, rc: Uploader, files: Files) -> InspectOut:
    return await service.inspect_file(rc, files, get_feed(feed), body)


@router.post("/erp/feeds/{feed}/uploads", response_model=UploadResult)
async def upload(feed: FeedParam, body: UploadIn, rc: Uploader, files: Files) -> UploadResult:
    return await service.upload(rc, files, get_feed(feed), body)


@router.get("/erp/sync-runs", response_model=SyncRunPage)
async def list_runs(
    rc: Reader,
    limit: Limit = 25,
    cursor: CursorParam = None,
    feed: Annotated[FeedParam | None, Query()] = None,
) -> SyncRunPage:
    return await service.list_runs(rc, limit, cursor, feed)


@router.get("/erp/sync-runs/{run_id}", response_model=SyncRunOut)
async def get_run(run_id: UUID, rc: Reader) -> SyncRunOut:
    return await service.get_run(rc, run_id)


@router.get("/erp/sync-runs/{run_id}/errors.xlsx")
async def error_report(run_id: UUID, rc: Uploader) -> Response:
    return _download(await service.error_report(rc, run_id), f"sync-run-{run_id}-errors.xlsx")
