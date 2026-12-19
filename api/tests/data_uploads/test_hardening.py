"""Review findings 2 and 11: small files with honest sizes must not exhaust the worker, and every kind of
damaged zip must surface as a typed error."""

import io
import time
import zipfile

import pytest

from app.modules.data_uploads.errors import CorruptFileError, LimitExceededError, UnsupportedFileTypeError
from app.modules.data_uploads.feeds import get_feed
from app.modules.data_uploads.readers import Limits, read_table
from app.modules.data_uploads.validation import (
    Accepted,
    Rejected,
    ValidationContext,
    parse_decimal,
    validate_upload,
)
from tests.data_uploads.helpers import INVENTORY_HEADERS, inline, raw_xlsx, sheet_xml, xlsx_bytes

HDR = '<row r="1">' + inline("A1", "a") + "</row>"


def test_oversized_styles_part_refused() -> None:
    data = raw_xlsx(
        sheet_xml(HDR), styles="<styleSheet><fonts>" + "<font/>" * 800_000 + "</fonts></styleSheet>"
    )
    assert len(data) < 200_000
    t0 = time.perf_counter()
    with pytest.raises(LimitExceededError) as e:
        read_table(data, "f.xlsx", Limits(max_styles_bytes=1_000_000))
    assert e.value.limit == "part_size"
    assert time.perf_counter() - t0 < 10


def test_default_styles_limit_blocks_40mb_styles() -> None:
    data = raw_xlsx(
        sheet_xml(HDR), styles="<styleSheet><fonts>" + "<font/>" * (5 * 2**20 // 7) + "</fonts></styleSheet>"
    )
    with pytest.raises(LimitExceededError) as e:
        read_table(data, "f.xlsx")
    assert e.value.limit == "part_size"


def test_oversized_shared_strings_refused() -> None:
    data = raw_xlsx(sheet_xml(HDR), shared_strings="<sst>" + "<si><t>a</t></si>" * 100_000 + "</sst>")
    with pytest.raises(LimitExceededError) as e:
        read_table(data, "f.xlsx", Limits(max_shared_strings_bytes=500_000))
    assert e.value.limit == "part_size"


def test_oversized_sheet_part_refused() -> None:
    rows = "".join(f'<row r="{i}">' + inline(f"A{i}", "x" * 20) + "</row>" for i in range(2, 30_000))
    with pytest.raises(LimitExceededError) as e:
        read_table(raw_xlsx(sheet_xml(HDR + rows)), "f.xlsx", Limits(max_sheet_bytes=500_000))
    assert e.value.limit == "part_size"


def test_total_decompressed_limit_is_low_by_default() -> None:
    assert Limits().max_uncompressed_bytes <= 100 * 1024 * 1024


def test_empty_rows_at_far_column_are_cheap_and_row_limited() -> None:
    rows = "".join(f'<row r="{i}"><c r="XFD{i}"/></row>' for i in range(2, 199_002))
    data = raw_xlsx(sheet_xml(HDR + rows))
    t0 = time.perf_counter()
    with pytest.raises(LimitExceededError) as e:
        read_table(data, "wide.xlsx")
    assert e.value.limit == "rows"
    assert time.perf_counter() - t0 < 20


def test_few_empty_cells_at_far_column_read_quickly() -> None:
    rows = "".join(f'<row r="{i}"><c r="XFD{i}"/></row>' for i in range(2, 5_000))
    t0 = time.perf_counter()
    t = read_table(raw_xlsx(sheet_xml(HDR + rows)), "wide.xlsx")
    assert t.rows == []
    assert time.perf_counter() - t0 < 10


def test_value_beyond_column_limit_is_refused_not_dropped() -> None:
    rows = '<row r="2">' + inline("A2", "x") + inline("XFD2", "hidden") + "</row>"
    with pytest.raises(LimitExceededError) as e:
        read_table(raw_xlsx(sheet_xml(HDR + rows)), "f.xlsx")
    assert e.value.limit == "columns"


def test_blank_row_gap_is_counted() -> None:
    rows = '<row r="2">' + inline("A2", "x") + '</row><row r="900000">' + inline("A900000", "y") + "</row>"
    with pytest.raises(LimitExceededError) as e:
        read_table(raw_xlsx(sheet_xml(HDR + rows)), "f.xlsx")
    assert e.value.limit == "rows"


def test_child_killed_for_memory_gives_typed_error() -> None:
    with pytest.raises(LimitExceededError) as e:
        read_table(xlsx_bytes([["a"], ["1"]]), "f.xlsx", Limits(child_memory_bytes=8 * 2**20))
    assert e.value.limit in {"memory", "resources"}


def test_child_killed_for_time_gives_typed_error() -> None:
    with pytest.raises(LimitExceededError) as e:
        read_table(xlsx_bytes([["a"], ["1"]]), "f.xlsx", Limits(child_wall_seconds=0.05))
    assert e.value.limit == "time"


def test_typed_values_survive_the_child_boundary() -> None:
    import datetime

    wb_rows: list[list[object]] = [
        ["a", "b", "c", "d"],
        ["x", 1, 2.5, datetime.date(2025, 4, 3)],
        [True, None, "é€", datetime.datetime(2025, 4, 3, 5, 6)],
    ]
    t = read_table(xlsx_bytes(wb_rows), "f.xlsx")
    assert t.rows[0].cells[:3] == ("x", 1, 2.5)
    assert isinstance(t.rows[0].cells[3], datetime.datetime)
    assert t.rows[1].cells[0] is True and t.rows[1].cells[2] == "é€"


# ---- finding 11 -----------------------------------------------------------------------------------


def _patch_member(data: bytes, name: str, *, flag: int | None = None, method: int | None = None) -> bytes:
    """Edit the central and local header of one member (zipfile.writestr would normalise them away)."""
    out = bytearray(data)
    raw = name.encode()
    for sig, flag_at, method_at, len_at, name_at in (
        (b"PK\x01\x02", 8, 10, 28, 46),
        (b"PK\x03\x04", 6, 8, 26, 30),
    ):
        i = out.find(sig)
        while i != -1:
            n = int.from_bytes(out[i + len_at : i + len_at + 2], "little")
            if bytes(out[i + name_at : i + name_at + n]) == raw:
                if flag is not None:
                    out[i + flag_at : i + flag_at + 2] = flag.to_bytes(2, "little")
                if method is not None:
                    out[i + method_at : i + method_at + 2] = method.to_bytes(2, "little")
            i = out.find(sig, i + 4)
    return bytes(out)


def test_encrypted_member_is_corrupt_not_runtime_error() -> None:
    data = _patch_member(xlsx_bytes([["a"], ["1"]]), "xl/workbook.xml", flag=0x1)
    with pytest.raises(CorruptFileError):
        read_table(data, "f.xlsx")


def test_unsupported_compression_is_corrupt_not_notimplemented() -> None:
    data = _patch_member(xlsx_bytes([["a"], ["1"]]), "[Content_Types].xml", method=13)
    with pytest.raises(CorruptFileError):
        read_table(data, "f.xlsx")


def test_flipped_deflate_stream_is_corrupt_not_zlib_error() -> None:
    base = bytearray(xlsx_bytes([["a"], ["1"]]))
    with zipfile.ZipFile(io.BytesIO(bytes(base))) as z:
        info = z.getinfo("xl/workbook.xml")
    start = info.header_offset + 30 + len(info.filename.encode()) + 4  # skip local header and a few bytes
    for k in range(start, start + 12):
        base[k] ^= 0xFF
    with pytest.raises(CorruptFileError):
        read_table(bytes(base), "f.xlsx")


def test_content_types_with_different_case_name_is_typed() -> None:
    base = xlsx_bytes([["a"]])
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base)) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            name = "[content_types].xml" if item.filename == "[Content_Types].xml" else item.filename
            dst.writestr(name, src.read(item.filename))
    with pytest.raises((CorruptFileError, UnsupportedFileTypeError)):
        read_table(out.getvalue(), "f.xlsx")


def test_numeric_1e400_in_text_column_is_a_row_error() -> None:
    hdr = '<row r="1">' + inline("A1", "plant_code") + inline("B1", "plant_name") + "</row>"
    row = '<row r="2"><c r="A2"><v>1E400</v></c>' + inline("B2", "Pune") + "</row>"
    data = raw_xlsx(sheet_xml(hdr + row))
    mapping = {"plant_code": "plant_code", "plant_name": "plant_name"}
    r = validate_upload(data, "f.xlsx", get_feed("org"), mapping, ValidationContext())
    assert isinstance(r, Rejected)
    assert r.errors[0].column == "plant_code" and r.errors[0].code == "invalid_text"


def test_quantity_must_fit_numeric_18_3() -> None:
    with pytest.raises(ValueError):
        parse_decimal("9999999999999999", scale=3)
    assert parse_decimal("999999999999999", scale=3) == parse_decimal("999999999999999.000", scale=3)


def test_quantity_overflow_row_is_rejected() -> None:
    ctx = ValidationContext(plant_codes=frozenset({"1000"}), storage_locations=frozenset({("1000", "S1")}))
    content = (",".join(INVENTORY_HEADERS) + "\n1000,S1,RM,M1,9999999999999999,1\n").encode()
    r = validate_upload(content, "f.csv", get_feed("inventory"), {h: h for h in INVENTORY_HEADERS}, ctx)
    assert isinstance(r, Rejected) and not isinstance(r, Accepted)
    assert r.errors[0].column == "quantity"
