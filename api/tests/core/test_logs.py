import json
import logging

import pytest

from app.core.logs import ALLOWED_FIELDS, JsonFormatter, scrub


def render(**extra: object) -> dict[str, object]:
    rec = logging.LogRecord("t", logging.INFO, "f", 1, extra.pop("msg", "event_name"), None, None)
    rec.__dict__.update(extra)
    out: dict[str, object] = json.loads(JsonFormatter().format(rec))
    return out


def test_only_allow_listed_fields_survive() -> None:
    out = render(
        email="a@b.in",
        password="x",
        authorization="Bearer t",
        body="{}",
        name="Asha",
        status=200,
        method="GET",
    )
    assert set(out) <= ALLOWED_FIELDS | {"ts", "level", "logger"}
    assert out["status"] == 200 and out["method"] == "GET"
    assert "a@b.in" not in json.dumps(out)


def test_message_with_interpolated_data_is_not_emitted() -> None:
    rec = logging.LogRecord("t", logging.INFO, "f", 1, "login for %s", ("jane@corp.in",), None)
    out = json.loads(JsonFormatter().format(rec))
    assert out["event"] == "unstructured" and "jane" not in json.dumps(out)
    assert render(msg="free text with jane@corp.in")["event"] == "unstructured"


def test_exception_message_and_traceback_are_dropped() -> None:
    try:
        raise ValueError("token=abc secret row 5")
    except ValueError:
        import sys

        rec = logging.LogRecord("t", logging.ERROR, "f", 1, "failed", None, sys.exc_info())
    text = JsonFormatter().format(rec)
    assert json.loads(text)["error_type"] == "ValueError"
    assert "secret" not in text and "Traceback" not in text


@pytest.mark.parametrize(
    ("field", "value", "bad"),
    [
        ("path", "/x?token=abc", "token"),
        ("job", "send to jane@corp.in", "jane"),
        ("job", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig", "eyJ"),
        ("check", "A" * 40, "AAAA"),
        ("user_id", "jane@corp.in", "jane"),
    ],
)
def test_values_are_scrubbed(field: str, value: str, bad: str) -> None:
    assert bad not in str(scrub(field, value))


def test_unsupported_types_are_not_serialised() -> None:
    assert scrub("count", {"a": 1}) == "[unsupported]"
