"""Structured JSON logs built from an allow-list. A log line can only contain the fields named in
ALLOWED_FIELDS, with scalar values that pass a scrub. Free-text messages, tracebacks, request and response
bodies, headers and query strings are never written."""

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Identifiers (UUIDs) and operational facts only. Nothing here is a name, email, phone or token.
ALLOWED_FIELDS = frozenset(
    {
        "event",
        "request_id",
        "method",
        "path",
        "status",
        "duration_ms",
        "user_id",
        "tier",
        "group_id",
        "company_id",
        "job",
        "check",
        "count",
        "error_type",
    }
)
_UUID_FIELDS = frozenset({"request_id", "user_id", "group_id", "company_id"})
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_EVENT = re.compile(r"^[a-z0-9_.]{1,64}$")
_EMAIL = re.compile(r"[^\s@/]+@[^\s@/]+")
_JWT = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]*")
_LONG_SECRET = re.compile(r"[A-Za-z0-9_\-]{32,}")
_MAX_LEN = 200
_STD = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}
Scalar = str | int | float | bool | None


def scrub(field: str, value: object) -> Scalar:
    """Return a value that is safe to write, or a marker when it is not."""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int | float):
        return value
    if not isinstance(value, str):
        return "[unsupported]"
    if field in _UUID_FIELDS:
        return value if _UUID.match(value) else "[invalid]"
    if field == "path":
        value = value.split("?", 1)[0]
    value = _JWT.sub("[redacted]", value)
    value = _EMAIL.sub("[redacted]", value)
    value = _LONG_SECRET.sub("[redacted]", value)
    return value[:_MAX_LEN]


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out: dict[str, Scalar] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
        }
        # `msg` is only trusted as an event name: a fixed token with no arguments to interpolate.
        raw = record.msg
        out["event"] = (
            raw if isinstance(raw, str) and not record.args and _EVENT.match(raw) else "unstructured"
        )
        for key, value in record.__dict__.items():
            if key in ALLOWED_FIELDS and key not in _STD:
                out[key] = scrub(key, value)
        if "request_id" not in out and (rid := request_id_var.get()):
            out["request_id"] = scrub("request_id", rid)
        if record.exc_info and record.exc_info[0] is not None:
            out["error_type"] = record.exc_info[0].__name__  # class name only: messages can hold data
        return json.dumps(out, separators=(",", ":"), default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers[:] = []
        lg.propagate = True
    access = logging.getLogger("uvicorn.access")  # replaced by our own request line
    access.handlers[:] = []
    access.propagate = False
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)  # statements carry bound values
