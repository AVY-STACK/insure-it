"""RFC 7807 problem responses. Bodies carry fixed text, field paths and error types only:
never exception text, submitted values, SQL or stack traces."""

import re
from collections.abc import Mapping
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_JSON = "application/problem+json"
_SAFE_LOC = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
_MAX_FIELD_ERRORS = 20


class Problem(Exception):  # noqa: N818
    """Raise anywhere. `detail` must be a fixed, developer-written sentence with no user data."""

    def __init__(
        self,
        status: int,
        code: str,
        detail: str | None = None,
        *,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status, self.code, self.detail = status, code, detail
        self.headers = dict(headers) if headers else None


def _title(status: int) -> str:
    try:
        return HTTPStatus(status).phrase
    except ValueError:
        return "Error"


def request_id_of(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


def problem_body(
    status: int,
    code: str,
    detail: str | None,
    request_id: str | None,
    errors: list[dict[str, list[str | int] | str]] | None = None,
) -> dict[str, object]:
    body: dict[str, object] = {
        "type": f"urn:insureit:problem:{code}",
        "title": _title(status),
        "status": status,
        "code": code,
        "detail": detail or _title(status),
        "request_id": request_id,
    }
    if errors:
        body["errors"] = errors
    return body


def problem_response(
    status: int,
    code: str,
    detail: str | None = None,
    *,
    request_id: str | None = None,
    errors: list[dict[str, list[str | int] | str]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        problem_body(status, code, detail, request_id, errors),
        status_code=status,
        media_type=PROBLEM_JSON,
        headers=dict(headers) if headers else None,
    )


def _safe_loc(loc: tuple[int | str, ...]) -> list[str | int]:
    # A key name sent by the client could itself carry data, so only plain identifiers are echoed.
    return [p if isinstance(p, int) or _SAFE_LOC.match(p) else "?" for p in loc]


async def _problem(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, Problem)  # noqa: S101  # nosec B101
    return problem_response(
        exc.status, exc.code, exc.detail, request_id=request_id_of(request), headers=exc.headers
    )


async def _http(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101  # nosec B101
    code = "not_found" if exc.status_code == 404 else "http_error"
    return problem_response(exc.status_code, code, request_id=request_id_of(request), headers=exc.headers)


async def _validation(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101  # nosec B101
    errors: list[dict[str, list[str | int] | str]] = [
        {"loc": _safe_loc(tuple(e["loc"])), "type": str(e["type"])} for e in exc.errors()[:_MAX_FIELD_ERRORS]
    ]
    return problem_response(
        422,
        "validation_error",
        "The request is not valid.",
        request_id=request_id_of(request),
        errors=errors,
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(Problem, _problem)
    app.add_exception_handler(StarletteHTTPException, _http)
    app.add_exception_handler(RequestValidationError, _validation)
