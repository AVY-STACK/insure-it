from datetime import date
from decimal import Decimal

import pytest

from app.modules.data_uploads.feeds import get_feed
from app.modules.data_uploads.validation import (
    Accepted,
    Rejected,
    ValidationContext,
    parse_date,
    parse_decimal,
    validate_upload,
)
from tests.data_uploads.helpers import ASSET_HEADERS, INVENTORY_HEADERS, csv_bytes, xlsx_bytes

CTX = ValidationContext(
    plant_codes=frozenset({"1000", "2000"}),
    storage_locations=frozenset({("1000", "S1"), ("1000", "S2"), ("2000", "S1")}),
)
IDENT_INV = {h: h for h in INVENTORY_HEADERS}
IDENT_AST = {h: h for h in ASSET_HEADERS}
ORG_HEADERS = ["plant_code", "plant_name", "plant_address", "storage_location_code", "storage_location_name"]


def inv(*rows: str) -> bytes:
    return csv_bytes(",".join(INVENTORY_HEADERS) + "\n" + "\n".join(rows) + "\n")


def run(content: bytes) -> Accepted | Rejected:
    return validate_upload(content, "f.csv", get_feed("inventory"), IDENT_INV, CTX)


def codes(r: Accepted | Rejected) -> list[tuple[int, str | None, str]]:
    assert isinstance(r, Rejected)
    return [(e.row, e.column, e.code) for e in r.errors]


def test_valid_inventory_accepted_with_typed_values() -> None:
    r = run(inv('1000,S1,RM,M-1,"1,500.5","12,34,567.89"', "2000,S1,fg,,3,0"))
    assert isinstance(r, Accepted)
    assert r.row_count == 2
    first = r.rows[0]
    assert first["quantity"] == Decimal("1500.500")
    assert first["value"] == Decimal("1234567.89")
    assert isinstance(first["value"], Decimal)
    assert r.rows[1]["category"] == "FG" and r.rows[1]["material"] is None


def test_required_missing_and_blank_rows_skipped() -> None:
    r = run(inv("1000,S1,RM,M1,1,", ",S1,RM,M1,1,2", ",,,,,", "1000,S1,RM,M2,1,2"))
    assert codes(r) == [(2, "value", "missing_required"), (3, "plant_code", "missing_required")]
    assert isinstance(r, Rejected) and r.rows_total == 3


def test_unknown_plant_and_storage_location() -> None:
    r = run(inv("9999,S1,RM,M1,1,2", "1000,S9,RM,M1,1,2", "2000,S2,RM,M1,1,2"))
    assert codes(r) == [
        (2, "plant_code", "unknown_plant"),
        (3, "storage_location_code", "unknown_storage_location"),
        (4, "storage_location_code", "unknown_storage_location"),
    ]


def test_duplicates_same_item_and_location() -> None:
    r = run(inv("1000,S1,RM,M1,1,2", "1000,S1,RM,M1,5,6", "1000,S2,RM,M1,1,2", "1000,S1,WIP,M1,1,2"))
    assert codes(r) == [(3, None, "duplicate")]
    assert isinstance(r, Rejected) and "row 2" in r.errors[0].message


def test_bad_types_choice_and_negative() -> None:
    r = run(inv("1000,S1,XX,M1,abc,1.234", "1000,S1,RM,M2,-1,2"))
    assert codes(r) == [
        (2, "category", "invalid_choice"),
        (2, "quantity", "invalid_number"),
        (2, "value", "invalid_number"),
        (3, "quantity", "negative_not_allowed"),
    ]


def test_one_bad_row_rejects_whole_file() -> None:
    r = run(inv(*[f"1000,S1,RM,M{i},1,2" for i in range(50)], "1000,S1,RM,BAD,x,2"))
    assert isinstance(r, Rejected)
    assert not hasattr(r, "rows")


def test_accepted_cannot_be_constructed_outside_validation() -> None:
    with pytest.raises(TypeError):
        Accepted(feed="inventory", version=1, rows=(), row_count=0)  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        Accepted(feed="inventory", version=1, rows=(), row_count=0, token=object())


def test_empty_data_is_rejected() -> None:
    assert codes(run(inv())) == [(1, None, "no_data_rows")]


def test_assets_feed() -> None:
    content = csv_bytes(
        ",".join(ASSET_HEADERS)
        + '\n1000,A-1,PLANT,Boiler,"1,00,000.00",50000\n1000,A-1,PLANT,Dup,1,1\n3000,A-2,PLANT,x,1,1\n'
    )
    r = validate_upload(content, "f.csv", get_feed("assets"), IDENT_AST, CTX)
    assert codes(r) == [(3, None, "duplicate"), (4, "plant_code", "unknown_plant")]


def test_org_feed_defines_plants_without_reference_check() -> None:
    text = ",".join(ORG_HEADERS) + "\n1000,Pune,Addr,S1,Main\n1000,Pune,Addr,S2,Spare\n2000,Chennai,,,\n"
    mapping = {h: h for h in ORG_HEADERS}
    r = validate_upload(csv_bytes(text), "f.csv", get_feed("org"), mapping, ValidationContext())
    assert isinstance(r, Accepted) and r.row_count == 3


def test_org_conflicting_plant_names_and_half_storage_location() -> None:
    text = ",".join(ORG_HEADERS) + "\n1000,Pune,,S1,Main\n1000,Mumbai,,S2,Spare\n2000,Chennai,,S1,\n"
    mapping = {h: h for h in ORG_HEADERS}
    r = validate_upload(csv_bytes(text), "f.csv", get_feed("org"), mapping, ValidationContext())
    assert codes(r) == [
        (3, "plant_name", "conflicting_plant"),
        (4, "storage_location_name", "missing_required"),
    ]


def test_xlsx_numeric_cells_become_decimal_without_float_artefacts() -> None:
    data = xlsx_bytes(
        [
            INVENTORY_HEADERS,
            ["1000", "S1", "RM", "M1", 10, 0.1 + 0.2],
            [1000, "S1", "RM", "M2", 1.5, 1234567.89],
        ]
    )
    r = validate_upload(data, "f.xlsx", get_feed("inventory"), IDENT_INV, CTX)
    assert isinstance(r, Accepted)
    assert r.rows[0]["value"] == Decimal("0.30")
    assert r.rows[1]["value"] == Decimal("1234567.89")
    assert r.rows[1]["plant_code"] == "1000"


def test_xlsx_excel_error_value_and_bool_rejected() -> None:
    data = xlsx_bytes([INVENTORY_HEADERS, ["1000", "S1", "RM", "M1", "#DIV/0!", True]])
    r = validate_upload(data, "f.xlsx", get_feed("inventory"), IDENT_INV, CTX)
    assert codes(r) == [(2, "quantity", "excel_error"), (2, "value", "invalid_number")]


def test_text_too_long_and_control_characters() -> None:
    r = run(inv(f"1000,S1,RM,{'x' * 41},1,2", "1000,S1,RM,a\x07b,1,2"))
    assert codes(r) == [(2, "material", "too_long"), (3, "material", "invalid_text")]


def test_error_cap_sets_truncated_flag() -> None:
    rows = [f"1000,S1,RM,M{i},x,x" for i in range(30)]
    r = validate_upload(inv(*rows), "f.csv", get_feed("inventory"), IDENT_INV, CTX, max_errors=10)
    assert isinstance(r, Rejected)
    assert len(r.errors) == 10 and r.error_count == 60 and r.truncated


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1234", "1234"),
        ("1234.5", "1234.50"),
        ("1,234", "1234.00"),
        ("12,345.67", "12345.67"),
        ("1,23,456", "123456.00"),
        ("12,34,56,789.10", "123456789.10"),
        ("1,234,567.89", "1234567.89"),
        (" 5 ", "5.00"),
        ("0", "0.00"),
    ],
)
def test_decimal_accepts_indian_and_western_grouping(text: str, expected: str) -> None:
    assert parse_decimal(text, scale=2) == Decimal(expected)


@pytest.mark.parametrize(
    "text",
    [
        "1,5", "1.234,56", "1,23,4567", "12,34,5", "1,2345", "1.234.567", "1e5", "\u20b9100", "Rs 100",
        "1 000", "--1", "", ".5", "NaN", "inf", "1,000,00", "0x10", "\u0661\u0662\u0663",
    ],
)  # fmt: skip
def test_decimal_rejects_ambiguous_or_foreign_formats(text: str) -> None:
    with pytest.raises(ValueError):
        parse_decimal(text, scale=2)


def test_decimal_precision_limits() -> None:
    with pytest.raises(ValueError):
        parse_decimal("1.001", scale=2)
    with pytest.raises(ValueError):
        parse_decimal("1" * 17, scale=2)
    assert parse_decimal("1" * 16, scale=2) == Decimal("1" * 16 + ".00")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("25-12-2025", date(2025, 12, 25)),
        ("03-04-2025", date(2025, 4, 3)),
        ("3/4/2025", date(2025, 4, 3)),
        ("03.04.2025", date(2025, 4, 3)),
        ("2025-04-03", date(2025, 4, 3)),
    ],
)
def test_date_dd_mm_yyyy_explicit(text: str, expected: date) -> None:
    assert parse_date(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "31-02-2025",
        "13-13-2025",
        "25-12-25",
        "2025/04/03",
        "03-04/2025",
        "Apr 3 2025",
        "45000",
        "2025-13-01",
        "",
    ],
)
def test_date_rejects_ambiguous(text: str) -> None:
    with pytest.raises(ValueError):
        parse_date(text)
