import json
import logging
from collections.abc import Awaitable, Callable
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.main import create_app

ORIGIN = "https://app.example.in"


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qty: int


def build(checks: dict[str, Callable[[], Awaitable[None]]] | None = None) -> FastAPI:
    app = create_app(Settings(env="test", app_origin=ORIGIN), checks if checks is not None else {})

    @app.post("/items")
    async def make(item: Item) -> dict[str, int]:
        return {"qty": item.qty}

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret-internal-detail postgres://user:pw@host")

    return app


@pytest.fixture
async def client() -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=build(), raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://t")


def assert_problem(r: httpx.Response, status: int) -> dict[str, object]:
    assert r.status_code == status
    assert r.headers["content-type"].startswith("application/problem+json")
    body: dict[str, object] = r.json()
    assert body["status"] == status and "request_id" in body and body["type"]
    return body


async def test_healthz_and_security_headers(client: httpx.AsyncClient) -> None:
    r = await client.get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    h = r.headers
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert (
        "default-src 'none'" in h["content-security-policy"] and "unsafe" not in h["content-security-policy"]
    )
    assert h["strict-transport-security"].startswith("max-age=")
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert h["cache-control"] == "no-store"
    UUID(h["x-request-id"])


async def test_request_id_honoured_only_when_uuid(client: httpx.AsyncClient) -> None:
    good = str(uuid4())
    assert (await client.get("/healthz", headers={"X-Request-ID": good})).headers["x-request-id"] == good
    bad = (await client.get("/healthz", headers={"X-Request-ID": "x\nfake log line"})).headers["x-request-id"]
    assert bad != "x\nfake log line"
    UUID(bad)


async def test_readyz_ok_and_failure_leaks_nothing() -> None:
    async def good() -> None: ...

    async def bad() -> None:
        raise ConnectionError("password=hunter2 host=10.0.0.5")

    ok = httpx.AsyncClient(transport=httpx.ASGITransport(app=build({"db": good})), base_url="http://t")
    r = await ok.get("/readyz")
    assert r.status_code == 200 and r.json() == {"status": "ready", "checks": {"db": "ok"}}
    ko = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=build({"db": good, "s3": bad})), base_url="http://t"
    )
    r = await ko.get("/readyz")
    assert r.status_code == 503 and r.json()["checks"] == {"db": "ok", "s3": "fail"}
    assert "hunter2" not in r.text and "10.0.0.5" not in r.text


async def test_readyz_times_out_a_hanging_check(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from app.core import health

    monkeypatch.setattr(health, "CHECK_TIMEOUT_SECONDS", 0.05)

    async def hang() -> None:
        await asyncio.sleep(5)

    c = httpx.AsyncClient(transport=httpx.ASGITransport(app=build({"sqs": hang})), base_url="http://t")
    assert (await c.get("/readyz")).json()["checks"] == {"sqs": "fail"}


async def test_validation_error_is_problem_without_submitted_values(client: httpx.AsyncClient) -> None:
    r = await client.post("/items", json={"qty": "SENSITIVE-VALUE-123", "a@b.in": 1})
    body = assert_problem(r, 422)
    assert body["code"] == "validation_error"
    assert "SENSITIVE" not in r.text and "a@b.in" not in r.text
    assert {"loc": ["body", "qty"], "type": "int_parsing"} in body["errors"]  # type: ignore[operator]
    assert any(e["loc"] == ["body", "?"] for e in body["errors"])  # type: ignore[attr-defined]


async def test_malformed_json_is_problem(client: httpx.AsyncClient) -> None:
    r = await client.post("/items", content=b'{"qty": SECRET', headers={"content-type": "application/json"})
    assert_problem(r, 422)
    assert "SECRET" not in r.text


async def test_not_found_and_method_not_allowed_are_problems(client: httpx.AsyncClient) -> None:
    assert_problem(await client.get("/nope"), 404)
    r = await client.get("/items")
    assert_problem(r, 405)
    assert "x-content-type-options" in r.headers


async def test_unhandled_error_is_generic_500_with_headers(client: httpx.AsyncClient) -> None:
    r = await client.get("/boom")
    body = assert_problem(r, 500)
    assert body["code"] == "internal_error"
    assert "secret-internal-detail" not in r.text and "postgres" not in r.text
    assert "content-security-policy" in r.headers and UUID(r.headers["x-request-id"])


async def test_cors_only_app_origin(client: httpx.AsyncClient) -> None:
    ok = await client.options(
        "/items",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Idempotency-Key",
        },
    )
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == ORIGIN
    assert ok.headers["access-control-allow-credentials"] == "true"
    bad = await client.options(
        "/items", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"}
    )
    assert_problem(bad, 400)
    assert "access-control-allow-origin" not in bad.headers
    other = await client.get("/healthz", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers


async def test_docs_are_not_exposed(client: httpx.AsyncClient) -> None:
    assert_problem(await client.get("/docs"), 404)


async def test_openapi_off_in_production() -> None:
    s = Settings.model_construct(env="production", app_origin=ORIGIN)
    assert create_app(s, {}).openapi_url is None


async def test_request_log_has_template_not_raw_url() -> None:
    records: list[logging.LogRecord] = []

    class Grab(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    app = build()  # create_app resets root handlers, so attach after building
    lg = logging.getLogger("app.http")
    handler = Grab()
    lg.addHandler(handler)

    @app.get("/things/{thing_id}")
    async def thing(thing_id: str) -> dict[str, str]:
        return {}

    try:
        c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")
        await c.get("/things/jane.doe@corp.in?token=abc")
    finally:
        lg.removeHandler(handler)
    rec = records[0]
    assert rec.path == "/things/{thing_id}" and rec.status == 200  # type: ignore[attr-defined]
    assert "jane" not in json.dumps(rec.__dict__, default=str)
