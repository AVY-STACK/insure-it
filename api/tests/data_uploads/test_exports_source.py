import io
from datetime import date
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from app.modules.data_uploads.exports import (
    blank_template_xlsx,
    current_data_xlsx,
    error_report_xlsx,
    neutralise_text,
)
from app.modules.data_uploads.feeds import get_feed
from app.modules.data_uploads.readers import read_table
from app.modules.data_uploads.source import FeedSource, RowLoader, SapApiSource, UploadSource
from app.modules.data_uploads.validation import (
    Accepted,
    Rejected,
    Row,
    RowError,
    ValidationContext,
    validate_upload,
)
from tests.data_uploads.helpers import INVENTORY_HEADERS

INV = get_feed("inventory")


@pytest.mark.parametrize("raw", ["=1+1", "+cmd", "-1+2", "@SUM(A1)", "\t=x", "\r=x", "  =x"])
def test_neutralise_prefixes_dangerous_starts(raw: str) -> None:
    assert neutralise_text(raw).startswith("'")


@pytest.mark.parametrize("raw", ["", "abc", "1000", "a=b", "-1250.50"])
def test_neutralise_leaves_safe_text(raw: str) -> None:
    assert neutralise_text(raw) == raw


def test_error_report_is_formula_safe_and_complete() -> None:
    errs = (
        RowError(
            row=2, column="material", code="invalid_text", message="bad", value='=HYPERLINK("http://x")'
        ),
        RowError(row=3, column=None, code="duplicate", message="-dup of row 2", value=None),
    )
    wb = load_workbook(io.BytesIO(error_report_xlsx(INV, errs, truncated=True)))
    ws = wb["Errors"]
    rows = list(ws.iter_rows(values_only=True))
    assert rows[0] == ("Row", "Column", "Code", "Message", "Value")
    assert rows[1][0] == 2 and str(rows[1][4]).startswith("'=")
    assert str(rows[2][3]).startswith("'-")
    assert any("truncated" in str(c).lower() for r in rows for c in r if c)
    for row in ws.iter_rows():
        assert all(c.data_type != "f" for c in row)


def test_blank_template_layout_and_stamp() -> None:
    wb = load_workbook(io.BytesIO(blank_template_xlsx(INV)))
    assert [c.value for c in wb["Data"][1]] == [c.name for c in INV.columns]
    assert wb["Data"].max_row == 1
    assert wb["_template"].sheet_state == "hidden"
    assert "Instructions" in wb.sheetnames


def test_template_round_trips_through_reader_and_mapping() -> None:
    t = read_table(blank_template_xlsx(INV), "t.xlsx")
    assert t.headers == tuple(c.name for c in INV.columns)


def test_current_data_same_layout_formula_safe_and_reloadable() -> None:
    rows: list[Row] = [
        {
            "plant_code": "1000",
            "storage_location_code": "S1",
            "category": "RM",
            "material": "=cmd|' /C calc'!A0",
            "quantity": Decimal("10.500"),
            "value": Decimal("1234567.89"),
        }
    ]
    data = current_data_xlsx(INV, rows)
    wb = load_workbook(io.BytesIO(data))
    assert [c.value for c in wb["Data"][1]] == [c.name for c in INV.columns]
    assert wb["Data"]["D2"].data_type != "f"
    assert wb["Data"]["F2"].data_type == "n"
    t = read_table(data, "c.xlsx")
    assert t.stamp is not None and t.stamp.feed == "inventory"
    assert t.rows[0].cells[5] == 1234567.89


def test_current_data_writes_dates_in_dd_mm_yyyy() -> None:
    from dataclasses import replace

    from app.modules.data_uploads.feeds import ColumnDef, ColumnType

    feed = replace(INV, columns=(ColumnDef("d", ColumnType.DATE, True),), key_columns=())
    wb = load_workbook(io.BytesIO(current_data_xlsx(feed, [{"d": date(2025, 4, 3)}])))
    cell = wb["Data"]["A2"]
    assert cell.number_format == "dd-mm-yyyy" and cell.value.date() == date(2025, 4, 3)


def test_export_of_validated_rows_is_reloadable() -> None:
    ctx = ValidationContext(plant_codes=frozenset({"1000"}), storage_locations=frozenset({("1000", "S1")}))
    content = (",".join(INVENTORY_HEADERS) + "\n1000,S1,RM,M1,2,3.50\n").encode()
    first = validate_upload(content, "f.csv", INV, {h: h for h in INVENTORY_HEADERS}, ctx)
    assert isinstance(first, Accepted)
    again = validate_upload(
        current_data_xlsx(INV, first.rows), "c.xlsx", INV, {h: h for h in INVENTORY_HEADERS}, ctx
    )
    assert isinstance(again, Accepted) and again.rows == first.rows


async def test_upload_source_delegates_to_injected_loader() -> None:
    calls: list[tuple[str, date]] = []

    async def loader(feed: str, as_on: date) -> list[dict[str, str | Decimal | date | None]]:
        calls.append((feed, as_on))
        return [{"plant_code": "1000"}]

    src: FeedSource = UploadSource(loader)
    assert await src.fetch("org", date(2025, 4, 3)) == [{"plant_code": "1000"}]
    assert calls == [("org", date(2025, 4, 3))]


async def test_sap_stub_raises_not_implemented() -> None:
    src: FeedSource = SapApiSource()
    with pytest.raises(NotImplementedError):
        await src.fetch("assets", date(2025, 4, 3))


def test_rowloader_is_exported() -> None:
    assert RowLoader is not None
    assert Rejected is not None
