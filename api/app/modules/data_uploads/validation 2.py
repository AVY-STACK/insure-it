"""Validation of a mapped upload. All-or-nothing: only `Accepted` can be loaded, and it can only be
created here. `Rejected` carries the row errors and no rows at all.

Number rules (spec: reject ambiguous values rather than guess):
- Money and quantity are Decimal, never float. Dot is the decimal separator.
- Thousands grouping may be Indian (12,34,567.89) or Western (1,234,567.89); any other comma use, such as a
  decimal comma ("1,5", "1.234,56"), is rejected. "1,234" is read as 1234.
- Excel numeric cells arrive as float; they are rounded to 15 significant digits (what Excel displays and
  stores reliably) and then must fit the column scale.
Date rules: dd-mm-yyyy (separators - / . , day and month may be one digit) or yyyy-mm-dd. Two-digit years,
month names, serial numbers and mixed separators are rejected."""

import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Final

from app.modules.data_uploads.feeds import ColumnDef, ColumnType, FeedDef
from app.modules.data_uploads.mapping import MappedRow, MappedTable, apply_mapping
from app.modules.data_uploads.readers import Limits, RawCell, read_table

Value = str | Decimal | date | None
Row = Mapping[str, Value]

DEFAULT_MAX_ERRORS: Final = 10_000
_MAX_PRECISION: Final = 18
_EXCEL_ERRORS: Final = frozenset(
    {"#NULL!", "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#N/A", "#GETTING_DATA", "#SPILL!", "#CALC!"}
)
_TOKEN: Final = object()

_PLAIN = re.compile(r"^[+-]?\d+(\.\d+)?$", re.ASCII)
_INDIAN = re.compile(r"^[+-]?\d{1,2}(,\d{2})*,\d{3}(\.\d+)?$", re.ASCII)
_WESTERN = re.compile(r"^[+-]?\d{1,3}(,\d{3})+(\.\d+)?$", re.ASCII)
_DMY = re.compile(r"^(\d{1,2})([-/.])(\d{1,2})\2(\d{4})$", re.ASCII)
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$", re.ASCII)


class CellError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class RowError:
    row: int
    column: str | None
    code: str
    message: str
    value: str | None = None


@dataclass(frozen=True, slots=True)
class ValidationContext:
    """Known master data: plant_codes (erp_plant_code); storage_locations as (plant code, erp_code)."""

    plant_codes: frozenset[str] = frozenset()
    storage_locations: frozenset[tuple[str, str]] = frozenset()


@dataclass(frozen=True, slots=True)
class Rejected:
    feed: str
    rows_total: int
    error_count: int
    errors: tuple[RowError, ...]
    truncated: bool


@dataclass(frozen=True, slots=True)
class Accepted:
    feed: str
    version: int
    rows: tuple[Row, ...]
    row_count: int
    token: object = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.token is not _TOKEN:
            raise TypeError("Accepted can only be produced by validate().")


# ---------- cell parsers ----------


def parse_decimal(value: str | int | float | Decimal, scale: int) -> Decimal:
    if isinstance(value, bool):
        raise CellError("invalid_number", "Not a number.")
    if isinstance(value, str):
        text = value.strip()
        if not (_PLAIN.match(text) or _INDIAN.match(text) or _WESTERN.match(text)):
            raise CellError(
                "invalid_number",
                "Not a valid number. Use digits with a dot for decimals; commas only as thousands groups.",
            )
        dec = Decimal(text.replace(",", ""))
    elif isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise CellError("invalid_number", "Not a number.")
        dec = Decimal(f"{value:.15g}")
    else:
        dec = Decimal(value)
    try:
        q = dec.quantize(Decimal(1).scaleb(-scale))
    except InvalidOperation:
        raise CellError("invalid_number", "Number is too large.") from None
    if q != dec:
        raise CellError("invalid_number", f"At most {scale} decimal places are allowed.")
    if q.adjusted() >= _MAX_PRECISION - scale:  # numeric(18, scale)
        raise CellError("invalid_number", "Number is too large.")
    return q


def parse_date(value: str) -> date:
    text = value.strip()
    try:
        if m := _ISO.match(text):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := _DMY.match(text):
            return date(int(m[4]), int(m[3]), int(m[1]))
    except ValueError:
        raise ValueError("Not a real calendar date.") from None
    raise ValueError("Use dd-mm-yyyy.")


def _parse_date_cell(raw: RawCell) -> date:
    if isinstance(raw, datetime):
        if raw.time() != datetime.min.time():
            raise CellError("invalid_date", "A date without a time is expected.")
        return raw.date()
    if isinstance(raw, date):
        return raw
    if isinstance(raw, str):
        try:
            return parse_date(raw)
        except ValueError as e:
            raise CellError("invalid_date", str(e)) from None
    raise CellError("invalid_date", "Use dd-mm-yyyy.")


def _parse_text(raw: RawCell, col: ColumnDef) -> str:
    if isinstance(raw, bool) or not isinstance(raw, str | int | float | Decimal):
        raise CellError("invalid_text", "Text expected.")
    if isinstance(raw, float):
        if not math.isfinite(raw) or raw != int(raw):
            raise CellError("invalid_text", "Text expected, found a decimal number.")
        text = str(int(raw))
    else:
        text = str(raw).strip()
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise CellError("invalid_text", "Contains control characters.")
    if len(text) > col.max_length:
        raise CellError("too_long", f"At most {col.max_length} characters are allowed.")
    return text


def _parse_number(raw: RawCell, col: ColumnDef) -> Decimal:
    scale = 2 if col.type is ColumnType.MONEY else 3
    if isinstance(raw, str | int | float | Decimal) and not isinstance(raw, bool):
        dec = parse_decimal(raw, scale)
    else:
        raise CellError("invalid_number", "Not a number.")
    if dec < 0:
        raise CellError("negative_not_allowed", "Negative values are not allowed.")
    return dec


def _parse_cell(raw: RawCell, col: ColumnDef) -> Value:
    if isinstance(raw, str) and raw in _EXCEL_ERRORS:
        raise CellError("excel_error", "The cell contains an Excel error value.")
    t = col.type
    if t is ColumnType.TEXT:
        return _parse_text(raw, col)
    if t is ColumnType.CHOICE:
        text = _parse_text(raw, col).upper()
        if text not in col.choices:
            raise CellError("invalid_choice", f"Must be one of {', '.join(col.choices)}.")
        return text
    if t is ColumnType.DATE:
        return _parse_date_cell(raw)
    return _parse_number(raw, col)


def _blank(raw: RawCell) -> bool:
    return raw is None or (isinstance(raw, str) and not raw.strip())


def _shown(raw: RawCell) -> str | None:
    return None if raw is None else str(raw)[:60]


# ---------- validation ----------


class _Collector:
    def __init__(self, cap: int) -> None:
        self.cap = cap
        self.errors: list[RowError] = []
        self.count = 0

    def add(self, row: int, column: str | None, code: str, message: str, value: RawCell = None) -> None:
        self.count += 1
        if len(self.errors) < self.cap:
            self.errors.append(RowError(row, column, code, message, _shown(value)))


def validate(
    table: MappedTable, ctx: ValidationContext, max_errors: int = DEFAULT_MAX_ERRORS
) -> Accepted | Rejected:
    feed = table.feed
    errs = _Collector(max_errors)
    cols = feed.columns
    good: list[dict[str, Value]] = []
    seen: dict[tuple[Value, ...], int] = {}
    plant_names: dict[str, tuple[str, int]] = {}
    total = 0
    for mrow in table.rows:
        if all(_blank(v) for v in mrow.values.values()):
            continue
        total += 1
        parsed, bad = _parse_row(mrow, cols, errs)
        ok = not bad
        ok = _check_references(feed, mrow.number, parsed, ctx, errs) and ok
        if feed.name == "org":
            ok = _check_org(mrow.number, parsed, plant_names, errs) and ok
        if not bad.intersection(feed.key_columns) and all(
            parsed.get(k) is not None or not _req(cols, k) for k in feed.key_columns
        ):
            key = tuple(parsed.get(k) for k in feed.key_columns)
            if key in seen:
                errs.add(
                    mrow.number, None, "duplicate", f"Duplicate of row {seen[key]} (same {_keylabel(feed)})."
                )
                ok = False
            else:
                seen[key] = mrow.number
        if ok:
            good.append(parsed)
    if total == 0:
        errs.add(1, None, "no_data_rows", "The file has no data rows.")
    if errs.count:
        ordered = tuple(sorted(errs.errors, key=lambda e: e.row))
        return Rejected(feed.name, total, errs.count, ordered, errs.count > len(errs.errors))
    return Accepted(feed.name, feed.version, tuple(good), len(good), _TOKEN)


def _req(cols: tuple[ColumnDef, ...], name: str) -> bool:
    return any(c.name == name and c.required for c in cols)


def _keylabel(feed: FeedDef) -> str:
    return " + ".join(feed.key_columns)


def _parse_row(
    mrow: MappedRow, cols: tuple[ColumnDef, ...], errs: _Collector
) -> tuple[dict[str, Value], set[str]]:
    out: dict[str, Value] = {}
    bad: set[str] = set()
    for col in cols:
        raw = mrow.values.get(col.name)
        if _blank(raw):
            out[col.name] = None
            if col.required:
                errs.add(mrow.number, col.name, "missing_required", "A value is required.")
                bad.add(col.name)
            continue
        try:
            out[col.name] = _parse_cell(raw, col)
        except CellError as e:
            errs.add(mrow.number, col.name, e.code, e.message, raw)
            out[col.name] = None
            bad.add(col.name)
    return out, bad


def _check_references(
    feed: FeedDef, row: int, parsed: dict[str, Value], ctx: ValidationContext, errs: _Collector
) -> bool:
    ok = True
    plant = parsed.get("plant_code")
    if feed.checks_plants and isinstance(plant, str) and plant not in ctx.plant_codes:
        errs.add(
            row,
            "plant_code",
            "unknown_plant",
            "Plant code is not known, or is outside the plant scope of this upload.",
            plant,
        )
        return False
    sloc = parsed.get("storage_location_code")
    if (
        feed.checks_storage_locations
        and isinstance(plant, str)
        and isinstance(sloc, str)
        and (plant, sloc) not in ctx.storage_locations
    ):
        errs.add(
            row,
            "storage_location_code",
            "unknown_storage_location",
            "Storage location is not known for this plant.",
            sloc,
        )
        ok = False
    return ok


def _check_org(
    row: int, parsed: dict[str, Value], plants: dict[str, tuple[str, int]], errs: _Collector
) -> bool:
    ok = True
    code, name = parsed.get("plant_code"), parsed.get("plant_name")
    if isinstance(code, str) and isinstance(name, str):
        first = plants.setdefault(code, (name, row))
        if first[0] != name:
            errs.add(row, "plant_name", "conflicting_plant", f"Plant name differs from row {first[1]}.", name)
            ok = False
    if parsed.get("storage_location_code") is not None and parsed.get("storage_location_name") is None:
        errs.add(row, "storage_location_name", "missing_required", "A value is required.")
        ok = False
    return ok


# ---------- convenience entry point ----------


def validate_upload(
    content: bytes,
    filename: str,
    feed: FeedDef,
    mapping: Mapping[str, str],
    ctx: ValidationContext,
    *,
    limits: Limits = Limits(),
    max_errors: int = DEFAULT_MAX_ERRORS,
) -> Accepted | Rejected:
    """read, map, validate. File-level problems raise DataUploadError; row problems return Rejected."""
    return validate(apply_mapping(read_table(content, filename, limits), feed, mapping), ctx, max_errors)
