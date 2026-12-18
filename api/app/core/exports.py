"""Formula-injection defence for CSV and Excel exports (CSV injection, OWASP).

A text cell that Excel could read as a formula gets a leading apostrophe, which Excel treats as a text
marker. Real numbers (int, float, Decimal) are never touched, and neither are text cells that are plainly a
number such as "-1250.50". In openpyxl also write the cell as a string, never with a formula type."""

import re
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal

Cell = str | int | float | Decimal | bool | date | datetime | None

_TRIGGERS = ("=", "+", "-", "@", "\t", "\r", "\n")
_PLAIN_NUMBER = re.compile(r"^[+-]?(\d+(\.\d+)?|\.\d+)$")


def neutralise_cell(value: Cell) -> Cell:
    if not isinstance(value, str) or not value:
        return value
    first = value.lstrip(" ")[:1]  # " =1+1" is still dangerous after a trimming consumer
    if first not in _TRIGGERS:
        return value
    if _PLAIN_NUMBER.match(value):
        return value
    return "'" + value


def neutralise_row(row: Sequence[Cell]) -> list[Cell]:
    return [neutralise_cell(c) for c in row]
