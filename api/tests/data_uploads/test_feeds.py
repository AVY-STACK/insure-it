from app.modules.data_uploads.feeds import FEEDS, ColumnType, columns_json, get_feed


def test_three_feeds_versioned() -> None:
    assert set(FEEDS) == {"org", "assets", "inventory"}
    for feed in FEEDS.values():
        assert feed.version >= 1
        assert feed.columns


def test_inventory_columns_follow_spec_7_3() -> None:
    f = get_feed("inventory")
    names = [c.name for c in f.columns]
    assert names == ["plant_code", "storage_location_code", "category", "material", "quantity", "value"]
    by = {c.name: c for c in f.columns}
    assert by["category"].type is ColumnType.CHOICE
    assert by["category"].choices == ("RM", "WIP", "FG")
    assert by["material"].required is False
    assert by["value"].type is ColumnType.MONEY
    assert by["quantity"].type is ColumnType.QUANTITY


def test_assets_columns_follow_spec_7_3() -> None:
    by = {c.name: c for c in get_feed("assets").columns}
    assert list(by) == [
        "plant_code",
        "erp_asset_no",
        "asset_class",
        "description",
        "acquisition_value",
        "book_value",
    ]
    assert by["acquisition_value"].type is ColumnType.MONEY
    assert by["book_value"].type is ColumnType.MONEY


def test_org_columns_cover_plants_and_storage_locations() -> None:
    names = [c.name for c in get_feed("org").columns]
    assert names == [
        "plant_code",
        "plant_name",
        "plant_address",
        "storage_location_code",
        "storage_location_name",
    ]


def test_columns_json_matches_upload_templates_shape() -> None:
    cols = columns_json(get_feed("inventory"))
    assert cols[0] == {"name": "plant_code", "type": "text", "required": True}
    assert all(set(c) == {"name", "type", "required"} for c in cols)


def test_keys_are_declared_columns() -> None:
    for feed in FEEDS.values():
        names = {c.name for c in feed.columns}
        assert set(feed.key_columns) <= names
