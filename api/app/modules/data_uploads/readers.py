"""Safe readers for .xlsx and .csv. Type is decided by content, never by extension alone.

Excel is read with openpyxl read_only + data_only: values only, formulas never evaluated, macros refused.
Limits guard against oversized files, zip bombs and wide or very long sheets."""

import codecs
import csv
import io
import re
import zipfile
import zlib
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from typing import Final

import openpyxl.xml
from openpyxl import load_workbook

from app.modules.data_uploads.errors import (
    CorruptFileError,
    LimitExceededError,
    MacroFileError,
    UnsafeEnvironmentError,
    UnsupportedFileTypeError,
)

RawCell = str | int | float | Decimal | bool | date | datetime | time | None

STAMP_SHEET: Final = "_template"
DATA_SHEET: Final = "Data"
_ZIP_MAGIC = b"PK\x03\x04"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ROW_SLACK: Final = 1000  # header plus blank lines tolerated on top of max_rows


@dataclass(frozen=True, slots=True)
class Limits:
    max_file_bytes: int = 25 * 1024 * 1024
    max_rows: int = 100_000
    max_columns: int = 60
    max_cell_chars: int = 2_000
    max_uncompressed_bytes: int = 96 * 1024 * 1024  # all parts together
    max_zip_entries: int = 200
    # Per part of the workbook. An honest 60 KB file can still declare a 40 MB styles.xml that costs GBs
    # to parse, so every kind of part has its own, much lower, cap.
    max_sheet_bytes: int = 64 * 1024 * 1024
    max_shared_strings_bytes: int = 16 * 1024 * 1024
    max_styles_bytes: int = 2 * 1024 * 1024
    max_other_part_bytes: int = 2 * 1024 * 1024
    # The xlsx parser runs in a child process under these hard limits (see sandbox.py).
    child_memory_bytes: int = 1024 * 1024 * 1024
    child_cpu_seconds: int = 30
    child_wall_seconds: float = 60.0


@dataclass(frozen=True, slots=True)
class TemplateStamp:
    feed: str
    version: int


@dataclass(frozen=True, slots=True)
class RawRow:
    number: int  # row number as the user sees it in Excel / the CSV record number (header = 1 or later)
    cells: tuple[RawCell, ...]


@dataclass(frozen=True, slots=True)
class RawTable:
    headers: tuple[str, ...]
    rows: list[RawRow]
    stamp: TemplateStamp | None


def read_table(content: bytes, filename: str, limits: Limits = Limits()) -> RawTable:
    if not openpyxl.xml.DEFUSEDXML:
        raise UnsafeEnvironmentError("defusedxml is not installed; refusing to read uploaded files.")
    if len(content) > limits.max_file_bytes:
        raise LimitExceededError("file_size", "The file is larger than the allowed size.")
    if not content.strip():
        raise CorruptFileError("The file is empty.")
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext == "xlsm":
        raise MacroFileError("Macro-enabled workbooks (.xlsm) are not accepted. Save as .xlsx.")
    if ext not in ("xlsx", "csv"):
        raise UnsupportedFileTypeError("Only .xlsx and .csv files are accepted.")
    is_zip = content.startswith(_ZIP_MAGIC)
    if content.startswith(_OLE_MAGIC):
        raise UnsupportedFileTypeError("Legacy .xls files are not accepted. Save as .xlsx.")
    if ext == "xlsx":
        if not is_zip:
            raise UnsupportedFileTypeError("The file content is not an Excel .xlsx workbook.")
        from app.modules.data_uploads.sandbox import run_in_child

        return run_in_child(content, limits)
    if is_zip or b"\x00" in content[:8192] or content.startswith(b"%PDF"):
        raise UnsupportedFileTypeError("The file content is not CSV text.")
    return _read_csv(content, limits)


def _part_cap(name: str, limits: Limits) -> int:
    lower = name.lower()
    if lower.startswith("xl/worksheets/") and lower.endswith(".xml"):
        return limits.max_sheet_bytes
    if lower == "xl/sharedstrings.xml":
        return limits.max_shared_strings_bytes
    if lower == "xl/styles.xml":
        return limits.max_styles_bytes
    return limits.max_other_part_bytes


_DAMAGED = (zipfile.BadZipFile, KeyError, RuntimeError, NotImplementedError, zlib.error, EOFError, OSError)


def _check_zip(content: bytes, limits: Limits) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            infos = z.infolist()
            if len(infos) > limits.max_zip_entries:
                raise LimitExceededError("zip_entries", "The workbook contains too many internal parts.")
            if sum(i.file_size for i in infos) > limits.max_uncompressed_bytes:
                raise LimitExceededError("decompressed_size", "The workbook expands to too much data.")
            for info in infos:
                if info.file_size > _part_cap(info.filename, limits):
                    raise LimitExceededError("part_size", "A part of the workbook is larger than allowed.")
                if info.flag_bits & 0x1:
                    raise CorruptFileError("The workbook is password-protected or encrypted.")
            names = {i.filename.lower() for i in infos}
            if "xl/workbook.xml" not in names or "[content_types].xml" not in names:
                raise UnsupportedFileTypeError("The file content is not an Excel .xlsx workbook.")
            if any(n.endswith("vbaproject.bin") or n.startswith("xl/macrosheets/") for n in names):
                raise MacroFileError("The workbook contains macros and is refused.")
            ct = z.read("[Content_Types].xml").lower()
            if b"macroenabled" in ct or b"vbaproject" in ct:
                raise MacroFileError("The workbook is macro-enabled and is refused.")
    except _DAMAGED:
        raise CorruptFileError("The workbook could not be opened; it may be damaged.") from None


_CELL_TAG = re.compile(rb'<c\s[^>]*?\br="([A-Z]{1,3})[0-9]+"[^>]*>')
_CHUNK = 1 << 20


def _column_index(letters: bytes) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ch - 64
    return n


def _check_wide_cells(content: bytes, part: str, limits: Limits) -> None:
    """Refuse a sheet that holds a non-empty cell beyond max_columns.

    openpyxl in read-only mode silently drops cells past the column bound we give it (needed so that a
    stray empty cell at XFD does not pad every row to 16,384 columns). This streaming scan makes sure that
    nothing with content is dropped: a cell tag that is not self-closing counts as content."""
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        names = [i.filename for i in z.infolist()]
        parts = [part] if part in names else [n for n in names if n.startswith("xl/worksheets/")]
        for name in parts:
            _scan_part(z, name, limits)


def _scan_part(z: zipfile.ZipFile, name: str, limits: Limits) -> None:
    carry = b""
    with z.open(name) as fh:
        while chunk := fh.read(_CHUNK):
            data = carry + chunk
            last_open = data.rfind(b"<c")
            cut = len(data) if last_open < 0 or data.find(b">", last_open) >= 0 else last_open
            for m in _CELL_TAG.finditer(data, 0, cut):
                if _column_index(m.group(1)) > limits.max_columns and not m.group(0).endswith(b"/>"):
                    raise LimitExceededError("columns", "The sheet has too many columns.")
            carry = data[cut:]


def _cell(value: object) -> RawCell:
    if value is None or isinstance(value, str | int | float | Decimal | date | time):
        return value
    return str(value)  # rich text, formulas objects, timedelta: kept as text so validation rejects them


def _trim(row: tuple[object, ...]) -> tuple[RawCell, ...]:
    end = len(row)
    while end and (row[end - 1] is None or row[end - 1] == ""):
        end -= 1
    return tuple(_cell(c) for c in row[:end])


def read_xlsx_in_process(content: bytes, limits: Limits) -> RawTable:
    """Parse an .xlsx here. Only the sandbox child calls this; everything else goes through read_table."""
    _check_zip(content, limits)
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception:  # openpyxl raises many types for damaged files
        raise CorruptFileError("The workbook could not be opened; it may be damaged.") from None
    try:
        stamp = _read_stamp(wb)
        ws = wb[DATA_SHEET] if DATA_SHEET in wb.sheetnames else wb.worksheets[0]
        _check_wide_cells(content, str(getattr(ws, "_worksheet_path", "")).lstrip("/"), limits)
        headers: tuple[str, ...] | None = None
        rows: list[RawRow] = []
        physical = 0
        for physical, raw in enumerate(
            ws.iter_rows(max_col=limits.max_columns + 1, values_only=True), start=1
        ):
            if physical > limits.max_rows + _ROW_SLACK:
                raise LimitExceededError("rows", "The sheet has too many rows.")
            cells = _trim(tuple(raw))
            if not cells:
                continue
            if len(cells) > limits.max_columns:
                raise LimitExceededError("columns", "The sheet has too many columns.")
            for c in cells:
                if isinstance(c, str) and len(c) > limits.max_cell_chars:
                    raise LimitExceededError("cell_length", "A cell is longer than the allowed length.")
            if headers is None:
                headers = _headers(cells, physical)
                continue
            if len(rows) >= limits.max_rows:
                raise LimitExceededError("rows", "The sheet has too many rows.")
            rows.append(RawRow(physical, cells))
    except (LimitExceededError, CorruptFileError, UnsafeEnvironmentError):
        raise
    except Exception:
        raise CorruptFileError("The workbook could not be read; it may be damaged.") from None
    finally:
        wb.close()
    if headers is None:
        raise CorruptFileError("The sheet is empty: no header row found.")
    return RawTable(headers, rows, stamp)


def _read_stamp(wb: openpyxl.Workbook) -> TemplateStamp | None:
    if STAMP_SHEET not in wb.sheetnames:
        return None
    values: dict[str, object] = {}
    for row in wb[STAMP_SHEET].iter_rows(values_only=True, max_row=10):
        if len(row) >= 2 and isinstance(row[0], str):
            values[row[0]] = row[1]
    feed, version = values.get("feed"), values.get("version")
    if isinstance(feed, str) and isinstance(version, int | float) and not isinstance(version, bool):
        return TemplateStamp(feed, int(version))
    return None


def _headers(cells: tuple[RawCell, ...], row_no: int) -> tuple[str, ...]:
    out: list[str] = []
    for c in cells:
        text = str(c).strip() if c is not None else ""
        if not text:
            raise CorruptFileError(f"Row {row_no}: the header row has a blank column name.")
        out.append(text)
    return tuple(out)


def _read_csv(content: bytes, limits: Limits) -> RawTable:
    try:
        text = codecs.decode(content, "utf-8-sig")
    except UnicodeDecodeError:
        raise CorruptFileError("The CSV must be saved as UTF-8.") from None
    headers: tuple[str, ...] | None = None
    rows: list[RawRow] = []
    try:
        for number, rec in enumerate(csv.reader(io.StringIO(text, newline=""), strict=True), start=1):
            cells: tuple[RawCell, ...] = _trim(tuple(rec))
            if not cells:
                continue
            if len(cells) > limits.max_columns:
                raise LimitExceededError("columns", "The file has too many columns.")
            for c in cells:
                if isinstance(c, str) and len(c) > limits.max_cell_chars:
                    raise LimitExceededError("cell_length", "A cell is longer than the allowed length.")
            if headers is None:
                headers = _headers(cells, number)
                continue
            if len(rows) >= limits.max_rows:
                raise LimitExceededError("rows", "The file has too many rows.")
            rows.append(RawRow(number, cells))
    except csv.Error:
        raise CorruptFileError("The CSV file is malformed.") from None
    if headers is None:
        raise CorruptFileError("The file is empty: no header row found.")
    return RawTable(headers, rows, None)
