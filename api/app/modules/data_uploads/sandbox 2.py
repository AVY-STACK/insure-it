"""Runs the .xlsx parser in a child process with hard memory, CPU and wall-clock limits.

Why: a small file that declares honest sizes can still cost gigabytes or minutes to parse. Size checks
lower the odds; the child makes the worst case bounded. A killed or out-of-memory child becomes a typed
LimitExceededError, and the web/worker process is never at risk.

The child gets an empty environment (no secrets), runs `python -I`, and talks JSON only (never pickle),
so a compromised parser cannot hand code back to the parent."""

import json
import subprocess  # nosec B404
import sys
from dataclasses import asdict
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Final

from app.modules.data_uploads.errors import (
    CorruptFileError,
    DataUploadError,
    LimitExceededError,
    MacroFileError,
    UnsafeEnvironmentError,
    UnsupportedFileTypeError,
)
from app.modules.data_uploads.readers import Limits, RawCell, RawRow, RawTable, TemplateStamp

_ROOT: Final = str(Path(__file__).resolve().parents[3])  # the api/ directory holding the app package
# Limits are applied before anything heavy is imported (importing the package pulls in openpyxl).
_BOOT: Final = (
    "import json, resource, sys; sys.path.insert(0, sys.argv[1]); lim = json.loads(sys.argv[2]);"
    "m = lim['child_memory_bytes']; c = lim['child_cpu_seconds'];"
    "resource.setrlimit(resource.RLIMIT_AS, (m, m));"
    "resource.setrlimit(resource.RLIMIT_CPU, (c, c + 2));"
    "resource.setrlimit(resource.RLIMIT_CORE, (0, 0));"
    "from app.modules.data_uploads.sandbox import child_main; child_main(sys.argv[2])"
)
_MAX_OUTPUT: Final = 512 * 1024 * 1024
_RESOURCES: Final = "The file needs more memory or time than allowed to process and was refused."


# ---------- JSON transport (no pickle) ----------


def _enc(c: RawCell) -> object:
    if isinstance(c, Decimal):
        return {"d": str(c)}
    if isinstance(c, datetime):
        return {"T": c.isoformat()}
    if isinstance(c, date):
        return {"D": c.isoformat()}
    if isinstance(c, time):
        return {"t": c.isoformat()}
    return c


def _dec(v: object) -> RawCell:
    if isinstance(v, dict):
        ((tag, text),) = v.items()
        if tag == "d":
            return Decimal(text)
        if tag == "T":
            return datetime.fromisoformat(text)
        if tag == "D":
            return date.fromisoformat(text)
        if tag == "t":
            return time.fromisoformat(text)
        raise ValueError("bad cell tag")
    if v is None or isinstance(v, str | int | float | bool):
        return v
    raise ValueError("bad cell")


def encode_table(t: RawTable) -> bytes:
    payload = {
        "headers": list(t.headers),
        "rows": [[r.number, [_enc(c) for c in r.cells]] for r in t.rows],
        "stamp": [t.stamp.feed, t.stamp.version] if t.stamp else None,
    }
    return json.dumps({"ok": payload}).encode()


def _decode_table(p: dict[str, object]) -> RawTable:
    headers = tuple(str(h) for h in p["headers"])  # type: ignore[attr-defined]
    rows = [RawRow(int(n), tuple(_dec(c) for c in cells)) for n, cells in p["rows"]]  # type: ignore[attr-defined]
    st = p["stamp"]
    stamp = TemplateStamp(str(st[0]), int(st[1])) if st else None  # type: ignore[index]
    return RawTable(headers, rows, stamp)


def _raise_from(err: dict[str, object]) -> None:
    kind, message = str(err.get("kind")), str(err.get("message", ""))
    if kind == "limit":
        raise LimitExceededError(str(err.get("limit", "resources")), message)
    for cls in (CorruptFileError, MacroFileError, UnsupportedFileTypeError, UnsafeEnvironmentError):
        if kind == cls.__name__:
            raise cls(message)
    raise CorruptFileError("The workbook could not be read; it may be damaged.")


# ---------- parent side ----------


def run_in_child(content: bytes, limits: Limits) -> RawTable:
    cmd = [sys.executable, "-I", "-c", _BOOT, _ROOT, json.dumps(asdict(limits))]
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603 - fixed argv, no shell, no user input in argv
            cmd,
            input=content,
            capture_output=True,
            timeout=limits.child_wall_seconds,
            env={},
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise LimitExceededError("time", _RESOURCES) from None
    if done.returncode != 0 or not done.stdout or len(done.stdout) > _MAX_OUTPUT:
        # Killed (out of memory, CPU limit) or crashed before it could answer.
        raise LimitExceededError("time" if done.returncode == -24 else "resources", _RESOURCES)
    try:
        answer = json.loads(done.stdout)
        if "error" in answer:
            _raise_from(answer["error"])
        return _decode_table(answer["ok"])
    except DataUploadError:
        raise
    except (ValueError, KeyError, TypeError):
        raise CorruptFileError("The workbook could not be read; it may be damaged.") from None


# ---------- child side ----------


def child_main(limits_json: str) -> None:
    limits = Limits(**json.loads(limits_json))
    out = sys.stdout.buffer
    try:
        from app.modules.data_uploads.readers import read_xlsx_in_process

        out.write(encode_table(read_xlsx_in_process(sys.stdin.buffer.read(), limits)))
    except LimitExceededError as e:
        out.write(json.dumps({"error": {"kind": "limit", "limit": e.limit, "message": e.message}}).encode())
    except DataUploadError as e:
        out.write(json.dumps({"error": {"kind": type(e).__name__, "message": e.message}}).encode())
    except MemoryError:
        out.write(json.dumps({"error": {"kind": "limit", "limit": "memory", "message": _RESOURCES}}).encode())
    except Exception:  # anything else from a hostile file is just a damaged file
        out.write(json.dumps({"error": {"kind": "CorruptFileError", "message": "damaged"}}).encode())
    out.flush()
