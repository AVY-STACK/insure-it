"""Builders for in-memory upload files used across the data_uploads tests."""

import io
import zipfile
from collections.abc import Iterable, Sequence

from openpyxl import Workbook

Cell = str | int | float | None


def xlsx_bytes(rows: Iterable[Sequence[object]], sheet: str = "Data") -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = sheet
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def csv_bytes(text: str) -> bytes:
    return text.encode("utf-8")


def rewrite_zip(content: bytes, extra: dict[str, bytes], replace: dict[str, bytes] | None = None) -> bytes:
    """Return a copy of an xlsx zip with extra members and optional replaced members."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if replace and item.filename in replace:
                data = replace[item.filename]
            dst.writestr(item.filename, data)
        for name, data in extra.items():
            dst.writestr(name, data)
    return out.getvalue()


INVENTORY_HEADERS = ["plant_code", "storage_location_code", "category", "material", "quantity", "value"]
ASSET_HEADERS = [
    "plant_code",
    "erp_asset_no",
    "asset_class",
    "description",
    "acquisition_value",
    "book_value",
]
