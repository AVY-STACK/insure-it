"""Excel outputs: row-level error report, blank template, 'current data' export. All text cells pass
through the shared formula neutraliser (spec 4.5). Layout of template and current data is identical, and
both carry a hidden stamp sheet so the reader can detect outdated template versions."""

import io
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font

from app.core.exports import neutralise_cell
from app.modules.data_uploads.feeds import ColumnType, FeedDef
from app.modules.data_uploads.readers import DATA_SHEET, STAMP_SHEET
from app.modules.data_uploads.validation import RowError

DATE_FORMAT = "dd-mm-yyyy"
_BOLD = Font(bold=True)


def neutralise_text(text: str) -> str:
    out = neutralise_cell(text)
    return out if isinstance(out, str) else text


def _save(wb: Workbook) -> bytes:
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _bold_row(ws: object, names: Iterable[str]) -> list[object]:
    cells: list[object] = []
    for n in names:
        c = WriteOnlyCell(ws, value=neutralise_text(n))  # type: ignore[arg-type]
        c.font = _BOLD
        cells.append(c)
    return cells


def _stamp(wb: Workbook, feed: FeedDef) -> None:
    ws = wb.create_sheet(STAMP_SHEET)
    ws.sheet_state = "hidden"
    ws.append(["feed", feed.name])
    ws.append(["version", feed.version])


def _instructions(wb: Workbook, feed: FeedDef) -> None:
    ws = wb.create_sheet("Instructions")
    ws.append(_bold_row(ws, ["Column", "Type", "Required", "Notes"]))
    for c in feed.columns:
        notes = c.note
        if c.choices:
            notes = (notes + " " if notes else "") + "One of: " + ", ".join(c.choices)
        ws.append(
            [neutralise_text(c.name), c.type.value, "Yes" if c.required else "No", neutralise_text(notes)]
        )
    ws.append([])
    ws.append(
        [
            "Numbers: digits with a dot for decimals; Indian or Western thousands grouping is accepted. "
            "Dates: dd-mm-yyyy. Do not edit the header row or the hidden template sheet."
        ]
    )


def _data_sheet(wb: Workbook, feed: FeedDef) -> object:
    ws = wb.create_sheet(DATA_SHEET)
    ws.append(_bold_row(ws, (c.name for c in feed.columns)))
    return ws


def blank_template_xlsx(feed: FeedDef) -> bytes:
    wb = Workbook(write_only=True)
    _data_sheet(wb, feed)
    _instructions(wb, feed)
    _stamp(wb, feed)
    return _save(wb)


def current_data_xlsx(feed: FeedDef, rows: Iterable[Mapping[str, str | Decimal | date | None]]) -> bytes:
    wb = Workbook(write_only=True)
    ws = wb.create_sheet(DATA_SHEET)
    ws.append(_bold_row(ws, (c.name for c in feed.columns)))
    types = [(c.name, c.type) for c in feed.columns]
    for row in rows:
        out: list[object] = []
        for name, typ in types:
            v = row.get(name)
            if isinstance(v, str):
                out.append(neutralise_text(v))
            elif isinstance(v, date) and typ is ColumnType.DATE:
                cell = WriteOnlyCell(ws, value=datetime.combine(v, time()))
                cell.number_format = DATE_FORMAT
                out.append(cell)
            else:
                out.append(v)
        ws.append(out)
    _instructions(wb, feed)
    _stamp(wb, feed)
    return _save(wb)


def error_report_xlsx(feed: FeedDef, errors: Sequence[RowError], *, truncated: bool = False) -> bytes:
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Errors")
    ws.append(_bold_row(ws, ["Row", "Column", "Code", "Message", "Value"]))
    for e in errors:
        ws.append(
            [
                e.row,
                neutralise_text(e.column) if e.column else None,
                neutralise_text(e.code),
                neutralise_text(e.message),
                neutralise_text(e.value) if e.value is not None else None,
            ]
        )
    if truncated:
        ws.append([])
        ws.append(["Only the first errors are listed (report truncated). Fix these and upload again."])
    info = wb.create_sheet("About")
    info.append(["Feed", feed.name])
    info.append(["Template version", feed.version])
    return _save(wb)
