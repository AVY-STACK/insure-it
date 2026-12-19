"""Text and metadata scan of an untrusted PDF, DOCX or XLSX, run inside a limited child process.

This file is both the child's program (`child_main`) and the parent's runner (`scan_file`). The child gets
an empty environment, hard memory and CPU limits and talks JSON only. It reports kinds and counts of what it
found (emails, phone numbers, PAN, GSTIN, author details) and never the matched text, so no personal data
leaves the sandbox or reaches a log.

The package __init__ stays empty on purpose: the child imports this module before anything else is loaded."""

import io
import json
import re
import subprocess  # nosec B404
import sys
import zipfile
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import Final

_ROOT: Final = str(Path(__file__).resolve().parents[3])
_BOOT: Final = (
    "import json, resource, sys; sys.path.insert(0, sys.argv[1]); lim = json.loads(sys.argv[3]);"
    "m = lim['memory']; c = lim['cpu'];"
    "resource.setrlimit(resource.RLIMIT_AS, (m, m));"
    "resource.setrlimit(resource.RLIMIT_CPU, (c, c + 2));"
    "resource.setrlimit(resource.RLIMIT_CORE, (0, 0));"
    "from app.modules.templates.extract import child_main; child_main(sys.argv[2])"
)
MAX_PDF_PAGES: Final = 200
MAX_TEXT_CHARS: Final = 4_000_000
MAX_ZIP_PART: Final = 20 * 1024 * 1024

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_PHONE = re.compile(
    r"(?<![\w])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?![\w])|(?<![\w])0\d{2,4}[\s-]\d{6,8}(?![\w])"
)
_PAN = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])")
_GSTIN = re.compile(r"(?<![A-Za-z0-9])[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z](?![A-Za-z0-9])")
_BREAKS = re.compile(r"</w:p>|</w:tr>|<w:br\s*/?>|<w:tab\s*/?>|</si>|</row>|</text:p>")
_TAGS = re.compile(r"<[^>]*>")
_META_NAMES: Final = ("docProps/core.xml", "docProps/app.xml")
_META_TAGS: Final = re.compile(r"<(?:dc:creator|cp:lastModifiedBy|Company|Manager)>\s*([^<\s][^<]*)<")


@dataclass(frozen=True, slots=True)
class Findings:
    scanned: bool  # False when the scan could not complete (treated as needing a manual check)
    emails: int = 0
    phones: int = 0
    pan: int = 0
    gstin: int = 0
    author: bool = False

    @property
    def kinds(self) -> list[str]:
        out = [k for k, n in (("email", self.emails), ("phone", self.phones), ("pan", self.pan)) if n]
        out += ["gstin"] if self.gstin else []
        out += ["author_metadata"] if self.author else []
        out += [] if self.scanned else ["unscannable"]
        return out


def _count(text: str) -> tuple[int, int, int, int]:
    return (
        len(_EMAIL.findall(text)),
        len(_PHONE.findall(text)),
        len(_PAN.findall(text)),
        len(_GSTIN.findall(text)),
    )


def _xml_text(raw: bytes) -> str:
    text = _BREAKS.sub("\n", raw.decode("utf-8", "replace"))
    return unescape(_TAGS.sub("", text))


def _zip_scan(data: bytes, ext: str) -> tuple[str, bool]:
    text: list[str] = []
    author = False
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            name = info.filename
            if info.file_size > MAX_ZIP_PART:
                raise ValueError("part too large")
            wanted = name.startswith("word/") if ext == "docx" else name.startswith("xl/")
            if name in _META_NAMES:
                author = author or bool(_META_TAGS.search(z.read(name).decode("utf-8", "replace")))
            elif wanted and name.endswith(".xml") and "/theme/" not in name and "styles" not in name:
                text.append(_xml_text(z.read(name)))
    return "\n".join(text), author


def _pdf_scan(data: bytes) -> tuple[str, bool]:
    from pypdf import PdfReader  # imported here so a missing library only fails the scan

    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        raise ValueError("encrypted")
    meta = reader.metadata
    author = bool(meta and (meta.author or "").strip())
    parts: list[str] = []
    for page in reader.pages[:MAX_PDF_PAGES]:
        parts.append(page.extract_text() or "")
        if sum(map(len, parts)) > MAX_TEXT_CHARS:
            break
    return "\n".join(parts), author


def scan_in_process(ext: str, data: bytes) -> Findings:
    """Used only by the child. Raises on anything it cannot read."""
    text, author = _pdf_scan(data) if ext == "pdf" else _zip_scan(data, ext)
    e, p, n, g = _count(text[:MAX_TEXT_CHARS])
    return Findings(True, e, p, n, g, author)


def child_main(ext: str) -> None:
    out = sys.stdout.buffer
    try:
        f = scan_in_process(ext, sys.stdin.buffer.read())
        out.write(
            json.dumps(
                {
                    "ok": {
                        "emails": f.emails,
                        "phones": f.phones,
                        "pan": f.pan,
                        "gstin": f.gstin,
                        "author": f.author,
                    }
                }
            ).encode()
        )
    except BaseException:  # any failure, even running out of memory, means "not scanned"
        out.write(json.dumps({"error": "unscannable"}).encode())
    out.flush()


def scan_file(
    ext: str, data: bytes, *, memory: int = 768 * 2**20, cpu: int = 20, wall: float = 40.0
) -> Findings:
    """Scan in a child process. A crash, kill or timeout is `scanned=False`, never an exception."""
    cmd = [sys.executable, "-I", "-c", _BOOT, _ROOT, ext, json.dumps({"memory": memory, "cpu": cpu})]
    try:
        done = subprocess.run(  # noqa: S603  # nosec B603 - fixed argv, no shell
            cmd, input=data, capture_output=True, timeout=wall, env={}, check=False
        )
        answer = json.loads(done.stdout)
        found = answer["ok"]
        return Findings(
            True, int(found["emails"]), int(found["phones"]), int(found["pan"]), int(found["gstin"]),
            bool(found["author"]),
        )  # fmt: skip
    except (subprocess.TimeoutExpired, ValueError, KeyError, TypeError, OSError):
        return Findings(False)
