from dataclasses import replace

import pytest

from app.modules.data_uploads.errors import MappingError, TemplateOutdatedError
from app.modules.data_uploads.exports import blank_template_xlsx
from app.modules.data_uploads.feeds import get_feed
from app.modules.data_uploads.mapping import apply_mapping, suggest_mapping
from app.modules.data_uploads.readers import read_table
from tests.data_uploads.helpers import INVENTORY_HEADERS, csv_bytes

INV = get_feed("inventory")
IDENT = {h: h for h in INVENTORY_HEADERS}


def test_suggest_prefills_exact_names_and_ignores_unknown() -> None:
    got = suggest_mapping(INV, ("plant_code", " value ", "Plant", "junk"))
    assert got == {"plant_code": "plant_code", "value": "value"}


def test_apply_identity_mapping() -> None:
    t = read_table(
        csv_bytes("plant_code,storage_location_code,category,material,quantity,value\n1000,S1,RM,M1,1,2\n"),
        "f.csv",
    )
    m = apply_mapping(t, INV, IDENT)
    assert m.rows[0].number == 2
    assert m.rows[0].values["plant_code"] == "1000"
    assert m.rows[0].values["value"] == "2"


def test_custom_source_columns() -> None:
    t = read_table(csv_bytes("Werks,Lgort,Cat,Mat,Qty,Val\n1000,S1,RM,M1,1,2\n"), "f.csv")
    mapping = {
        "Werks": "plant_code",
        "Lgort": "storage_location_code",
        "Cat": "category",
        "Mat": "material",
        "Qty": "quantity",
        "Val": "value",
    }
    m = apply_mapping(t, INV, mapping)
    assert m.rows[0].values["storage_location_code"] == "S1"


def test_unknown_portal_field_rejected() -> None:
    t = read_table(csv_bytes("a\n1\n"), "f.csv")
    with pytest.raises(MappingError) as e:
        apply_mapping(t, INV, {"a": "nonsense"})
    assert e.value.code == "unknown_portal_field"


def test_two_sources_one_field_rejected() -> None:
    t = read_table(csv_bytes("a,b\n1,2\n"), "f.csv")
    with pytest.raises(MappingError) as e:
        apply_mapping(t, INV, {"a": "value", "b": "value"})
    assert e.value.code == "duplicate_target"


def test_mapped_source_missing_in_file() -> None:
    t = read_table(csv_bytes("a\n1\n"), "f.csv")
    with pytest.raises(MappingError) as e:
        apply_mapping(t, INV, {"zzz": "value"})
    assert e.value.code == "source_column_missing"


def test_required_field_unmapped_lists_fields() -> None:
    t = read_table(csv_bytes("plant_code\n1\n"), "f.csv")
    with pytest.raises(MappingError) as e:
        apply_mapping(t, INV, {"plant_code": "plant_code"})
    assert e.value.code == "required_unmapped"
    assert "value" in e.value.fields and "plant_code" not in e.value.fields


def test_duplicate_headers_rejected() -> None:
    t = read_table(csv_bytes("a,a\n1,2\n"), "f.csv")
    with pytest.raises(MappingError) as e:
        apply_mapping(t, INV, {"a": "plant_code"})
    assert e.value.code == "duplicate_header"


def test_outdated_template_refused() -> None:
    newer = replace(INV, version=INV.version + 1)
    t = read_table(blank_template_xlsx(INV), "t.xlsx")
    with pytest.raises(TemplateOutdatedError) as e:
        apply_mapping(t, newer, IDENT)
    assert (e.value.uploaded, e.value.current) == (INV.version, INV.version + 1)


def test_template_for_other_feed_refused() -> None:
    t = read_table(blank_template_xlsx(get_feed("assets")), "t.xlsx")
    with pytest.raises(MappingError) as e:
        apply_mapping(t, INV, IDENT)
    assert e.value.code == "wrong_feed"
