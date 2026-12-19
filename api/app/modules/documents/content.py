"""What a file really is. The extension and declared type pick the rule; the bytes must agree (F-3, F-4).

Nothing here executes or renders the file. ZIP formats are only listed, never extracted. Images are checked
by signature; re-encoding to strip location data is not done yet."""

import io
import re
import zipfile
from dataclasses import dataclass

DOC_LIMIT = 25 * 1024 * 1024
PHOTO_LIMIT = 10 * 1024 * 1024
MAX_ZIP_ENTRIES = 2000
MAX_ZIP_EXPANDED = 200 * 1024 * 1024
MAX_ZIP_RATIO = 100

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass(frozen=True, slots=True)
class FileType:
    mime: str
    photo: bool = False


TYPES: dict[str, FileType] = {
    "pdf": FileType("application/pdf"),
    "png": FileType("image/png", True),
    "jpg": FileType("image/jpeg", True),
    "jpeg": FileType("image/jpeg", True),
    "heic": FileType("image/heic", True),
    "docx": FileType(DOCX_MIME),
    "xlsx": FileType(XLSX_MIME),
    "csv": FileType("text/csv"),
    "eml": FileType("message/rfc822"),
    "msg": FileType("application/vnd.ms-outlook"),
}
_HEIC_BRANDS = {b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1"}
_EML_HEADER = re.compile(
    rb"^(From|To|Date|Subject|Received|MIME-Version|Message-ID|Return-Path):", re.M | re.I
)


def extension(file_name: str) -> str:
    return file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""


def size_limit(ext: str) -> int:
    return PHOTO_LIMIT if TYPES[ext].photo else DOC_LIMIT


class Rejected(Exception):
    """The content does not match its declared type. `reason` is a fixed code, never file content."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _zip_office(data: bytes, required: str) -> None:
    if not data.startswith(b"PK\x03\x04"):
        raise Rejected("not_office_zip")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise Rejected("not_office_zip") from exc
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise Rejected("zip_too_many_entries")
    expanded = sum(i.file_size for i in infos)
    if expanded > MAX_ZIP_EXPANDED or expanded > MAX_ZIP_RATIO * max(len(data), 1):
        raise Rejected("zip_bomb")
    names = {i.filename for i in infos}
    if any(i.flag_bits & 0x1 for i in infos):
        raise Rejected("encrypted")
    if "[Content_Types].xml" not in names or required not in names:
        raise Rejected("not_office_zip")
    if any("vbaproject" in n.lower() or n.lower().endswith(".bin") for n in names):
        raise Rejected("macro")
    types = zf.read("[Content_Types].xml").lower()
    if b"macroenabled" in types or b"vbaproject" in types:
        raise Rejected("macro")
    for n in names:
        if n.endswith(".rels") and b"attachedtemplate" in zf.read(n).lower():
            raise Rejected("remote_template")


_NAME_ESCAPE = re.compile(rb"#([0-9A-Fa-f]{2})")


def check_content(ext: str, data: bytes) -> None:
    """Raise Rejected unless `data` is really what `ext` says."""
    if ext == "pdf":
        if b"%PDF-" not in data[:1024]:
            raise Rejected("not_pdf")
        plain = _NAME_ESCAPE.sub(lambda m: bytes([int(m.group(1), 16)]), data)  # /Java#53cript is /JavaScript
        if any(token in plain for token in (b"/JavaScript", b"/Launch", b"/JS ", b"/JS(", b"/JS/")):
            raise Rejected("pdf_active_content")
    elif ext == "png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise Rejected("not_png")
    elif ext in {"jpg", "jpeg"}:
        if not data.startswith(b"\xff\xd8\xff"):
            raise Rejected("not_jpeg")
    elif ext == "heic":
        if data[4:8] != b"ftyp" or data[8:12] not in _HEIC_BRANDS:
            raise Rejected("not_heic")
    elif ext == "docx":
        _zip_office(data, "word/document.xml")
    elif ext == "xlsx":
        _zip_office(data, "xl/workbook.xml")
    elif ext == "csv":
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise Rejected("not_text") from exc
        if b"\x00" in data:
            raise Rejected("not_text")
    elif ext == "eml":
        if b"\x00" in data[:4096] or not _EML_HEADER.search(data[:8192]):
            raise Rejected("not_email")
    elif ext == "msg":
        if not data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            raise Rejected("not_msg")
    else:
        raise Rejected("type_not_allowed")
