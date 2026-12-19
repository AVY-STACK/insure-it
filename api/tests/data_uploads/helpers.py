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


_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_CT = (
    '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument'
    '.spreadsheetml.sheet.main+xml"/></Types>'
)
_RELS = (
    '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    'officeDocument" Target="xl/workbook.xml"/></Relationships>'
)
_WB = (
    f'<workbook {_NS} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    '<sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>'
)
_WBRELS = (
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    'worksheet" Target="worksheets/sheet1.xml"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    'sharedStrings" Target="sharedStrings.xml"/>'
    '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    'styles" Target="styles.xml"/></Relationships>'
)


def inline(ref: str, value: str) -> str:
    return f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>'


def sheet_xml(rows_xml: str) -> str:
    return f"<worksheet {_NS}><sheetData>{rows_xml}</sheetData></worksheet>"


def raw_xlsx(sheet: str, shared_strings: str | None = None, styles: str | None = None) -> bytes:
    """A hand-built workbook: lets tests declare huge parts or odd cells that Excel itself would not write."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("xl/workbook.xml", _WB)
        z.writestr("xl/_rels/workbook.xml.rels", _WBRELS)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
        z.writestr("xl/sharedStrings.xml", shared_strings or f"<sst {_NS}/>")
        z.writestr("xl/styles.xml", styles or f"<styleSheet {_NS}/>")
    return out.getvalue()
