"""Versioned feed definitions: the single source for validation, templates and seed data (spec 7.3).

Bump `version` whenever columns change; uploads stamped with an older version are refused."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

FeedName = Literal["org", "assets", "inventory"]


class ColumnType(StrEnum):
    TEXT = "text"
    MONEY = "money"  # Decimal, 2 places (numeric(18,2))
    QUANTITY = "quantity"  # Decimal, 3 places
    CHOICE = "choice"
    DATE = "date"


@dataclass(frozen=True, slots=True)
class ColumnDef:
    name: str
    type: ColumnType
    required: bool
    max_length: int = 100
    choices: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True, slots=True)
class FeedDef:
    name: FeedName
    version: int
    columns: tuple[ColumnDef, ...]
    key_columns: tuple[str, ...]
    #: columns that reference master data: plant_code -> plants, storage_location_code -> storage locations
    checks_plants: bool = False
    checks_storage_locations: bool = False


_T = ColumnType

FEEDS: Mapping[str, FeedDef] = {
    "org": FeedDef(
        "org",
        1,
        (
            ColumnDef("plant_code", _T.TEXT, True, 20),
            ColumnDef("plant_name", _T.TEXT, True, 200),
            ColumnDef("plant_address", _T.TEXT, False, 500),
            ColumnDef(
                "storage_location_code", _T.TEXT, False, 20, note="Leave blank for a plant without locations"
            ),
            ColumnDef(
                "storage_location_name", _T.TEXT, False, 200, note="Required when a location code is given"
            ),
        ),
        ("plant_code", "storage_location_code"),
    ),
    "assets": FeedDef(
        "assets",
        1,
        (
            ColumnDef("plant_code", _T.TEXT, True, 20),
            ColumnDef("erp_asset_no", _T.TEXT, True, 30),
            ColumnDef("asset_class", _T.TEXT, True, 50),
            ColumnDef("description", _T.TEXT, True, 200),
            ColumnDef("acquisition_value", _T.MONEY, True, note="INR, up to 2 decimals"),
            ColumnDef("book_value", _T.MONEY, True, note="INR, up to 2 decimals"),
        ),
        ("plant_code", "erp_asset_no"),
        checks_plants=True,
    ),
    "inventory": FeedDef(
        "inventory",
        1,
        (
            ColumnDef("plant_code", _T.TEXT, True, 20),
            ColumnDef("storage_location_code", _T.TEXT, True, 20),
            ColumnDef("category", _T.CHOICE, True, choices=("RM", "WIP", "FG")),
            ColumnDef("material", _T.TEXT, False, 40),
            ColumnDef("quantity", _T.QUANTITY, True, note="Up to 3 decimals"),
            ColumnDef("value", _T.MONEY, True, note="INR, up to 2 decimals"),
        ),
        ("plant_code", "storage_location_code", "category", "material"),
        checks_plants=True,
        checks_storage_locations=True,
    ),
}


def get_feed(name: str) -> FeedDef:
    try:
        return FEEDS[name]
    except KeyError:
        raise ValueError(f"unknown feed {name!r}") from None


def columns_json(feed: FeedDef) -> list[dict[str, str | bool]]:
    """Shape stored in upload_templates.columns (spec 7.3): name, type, required."""
    return [{"name": c.name, "type": c.type.value, "required": c.required} for c in feed.columns]
