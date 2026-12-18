"""Saved column mapping: source column in the user's file -> portal field of the feed."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.modules.data_uploads.errors import MappingError, TemplateOutdatedError
from app.modules.data_uploads.feeds import FeedDef
from app.modules.data_uploads.readers import RawCell, RawTable


@dataclass(frozen=True, slots=True)
class MappedRow:
    number: int
    values: dict[str, RawCell]  # portal field -> raw cell (None when absent)


@dataclass(frozen=True, slots=True)
class MappedTable:
    feed: FeedDef
    rows: list[MappedRow]


def suggest_mapping(feed: FeedDef, headers: Iterable[str]) -> dict[str, str]:
    """Prefill: a header that equals a portal field name (ignoring case and outer spaces) maps to it."""
    fields = {c.name for c in feed.columns}
    out: dict[str, str] = {}
    for h in headers:
        key = h.strip().lower()
        if key in fields:
            out[h.strip()] = key
    return out


def apply_mapping(table: RawTable, feed: FeedDef, mapping: Mapping[str, str]) -> MappedTable:
    if table.stamp is not None:
        if table.stamp.feed != feed.name:
            raise MappingError(
                "wrong_feed", f"This is a template for the '{table.stamp.feed}' feed, not '{feed.name}'."
            )
        if table.stamp.version != feed.version:
            raise TemplateOutdatedError(table.stamp.version, feed.version)
    if len(set(table.headers)) != len(table.headers):
        raise MappingError("duplicate_header", "Two columns in the file have the same name.")
    fields = {c.name for c in feed.columns}
    unknown = tuple(sorted(f for f in mapping.values() if f not in fields))
    if unknown:
        raise MappingError("unknown_portal_field", "The mapping refers to unknown fields.", unknown)
    targets = list(mapping.values())
    dups = tuple(sorted({t for t in targets if targets.count(t) > 1}))
    if dups:
        raise MappingError("duplicate_target", "Two file columns are mapped to the same field.", dups)
    index = {h: i for i, h in enumerate(table.headers)}
    missing = tuple(sorted(s for s in mapping if s not in index))
    if missing:
        raise MappingError("source_column_missing", "Mapped columns are not in the file.", missing)
    unmapped = tuple(c.name for c in feed.columns if c.required and c.name not in targets)
    if unmapped:
        raise MappingError("required_unmapped", "Required fields have no column mapped.", unmapped)
    pairs = [(field, index[src]) for src, field in mapping.items()]
    rows = [
        MappedRow(r.number, {f: (r.cells[i] if i < len(r.cells) else None) for f, i in pairs})
        for r in table.rows
    ]
    return MappedTable(feed, rows)
