import io
import zipfile

import pytest

from app.modules.data_uploads.errors import (
    CorruptFileError,
    LimitExceededError,
    MacroFileError,
    UnsupportedFileTypeError,
)
from app.modules.data_uploads.readers import Limits, read_table
from tests.data_uploads.helpers import csv_bytes, rewrite_zip, xlsx_bytes


def test_reads_xlsx_values_with_row_numbers() -> None:
    data = xlsx_bytes([["a", "b"], ["x", 1], [None, None], ["y", 2.5]])
    t = read_table(data, "f.xlsx")
    assert t.headers == ("a", "b")
    assert [(r.number, r.cells) for r in t.rows] == [(2, ("x", 1)), (4, ("y", 2.5))]


def test_leading_blank_rows_keep_excel_row_numbers() -> None:
    data = xlsx_bytes([[None], [None], ["a"], ["v"]])
    t = read_table(data, "f.xlsx")
    assert t.headers == ("a",)
    assert t.rows[0].number == 4


def test_formulas_are_not_evaluated() -> None:
    data = xlsx_bytes([["a", "b"], ["=1+1", "x"]])
    t = read_table(data, "f.xlsx")
    # data_only returns the cached value; a file written without Excel has none, so None, never 2
    assert t.rows[0].cells[0] is None


def test_reads_csv_with_bom() -> None:
    t = read_table(b"\xef\xbb\xbfa,b\r\nx,1\r\n", "f.csv")
    assert t.headers == ("a", "b")
    assert t.rows[0].cells == ("x", "1")


def test_csv_quoted_fields() -> None:
    t = read_table(csv_bytes('a,b\n"x, y","1,23,456"\n'), "f.csv")
    assert t.rows[0].cells == ("x, y", "1,23,456")


def test_xlsm_extension_refused() -> None:
    with pytest.raises(MacroFileError):
        read_table(xlsx_bytes([["a"]]), "f.xlsm")


def test_xlsx_with_vba_project_refused() -> None:
    data = rewrite_zip(xlsx_bytes([["a"]]), {"xl/vbaProject.bin": b"\x00"})
    with pytest.raises(MacroFileError):
        read_table(data, "f.xlsx")


def test_xlsx_with_macro_content_type_refused() -> None:
    base = xlsx_bytes([["a"]])
    with zipfile.ZipFile(io.BytesIO(base)) as z:
        ct = z.read("[Content_Types].xml").replace(
            b"spreadsheetml.sheet.main+xml", b"ms-excel.sheet.macroEnabled.main+xml"
        )
    data = rewrite_zip(base, {}, {"[Content_Types].xml": ct})
    with pytest.raises(MacroFileError):
        read_table(data, "f.xlsx")


def test_type_checked_by_content_not_extension() -> None:
    with pytest.raises(UnsupportedFileTypeError):
        read_table(b"%PDF-1.7 hello", "f.xlsx")
    with pytest.raises(UnsupportedFileTypeError):
        read_table(b"%PDF-1.7 hello", "f.csv")
    with pytest.raises(UnsupportedFileTypeError):
        read_table(xlsx_bytes([["a"]]), "f.csv")  # xlsx content claiming to be csv
    with pytest.raises(UnsupportedFileTypeError):
        read_table(b"a,b\n1,2\n", "f.xlsx")  # csv content claiming to be xlsx
    with pytest.raises(UnsupportedFileTypeError):
        read_table(b"a,b\n", "f.txt")


def test_legacy_xls_refused() -> None:
    with pytest.raises(UnsupportedFileTypeError):
        read_table(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64, "f.xls")


def test_csv_with_nul_bytes_refused() -> None:
    with pytest.raises(UnsupportedFileTypeError):
        read_table(b"a,b\n\x00\x01,2\n", "f.csv")


def test_csv_not_utf8_refused() -> None:
    with pytest.raises(CorruptFileError):
        read_table("a\nCaf\xe9\n".encode("latin-1"), "f.csv")


def test_corrupt_xlsx() -> None:
    with pytest.raises(CorruptFileError):
        read_table(b"PK\x03\x04garbage", "f.xlsx")


def test_empty_file() -> None:
    with pytest.raises(CorruptFileError):
        read_table(b"", "f.csv")
    with pytest.raises(CorruptFileError):
        read_table(xlsx_bytes([[None]]), "f.xlsx")


def test_row_limit_xlsx_and_csv() -> None:
    lim = Limits(max_rows=5)
    read_table(xlsx_bytes([["a"]] + [[str(i)] for i in range(5)]), "f.xlsx", lim)
    with pytest.raises(LimitExceededError) as e:
        read_table(xlsx_bytes([["a"]] + [[str(i)] for i in range(6)]), "f.xlsx", lim)
    assert e.value.limit == "rows"
    with pytest.raises(LimitExceededError):
        read_table(csv_bytes("a\n" + "1\n" * 6), "f.csv", lim)


def test_column_limit() -> None:
    with pytest.raises(LimitExceededError) as e:
        read_table(csv_bytes("a,b,c\n1,2,3\n"), "f.csv", Limits(max_columns=2))
    assert e.value.limit == "columns"
    with pytest.raises(LimitExceededError):
        read_table(xlsx_bytes([["a", "b", "c"], [1, 2, 3]]), "f.xlsx", Limits(max_columns=2))


def test_cell_length_limit() -> None:
    with pytest.raises(LimitExceededError) as e:
        read_table(csv_bytes("a\n" + "x" * 50 + "\n"), "f.csv", Limits(max_cell_chars=10))
    assert e.value.limit == "cell_length"
    with pytest.raises(LimitExceededError):
        read_table(xlsx_bytes([["a"], ["x" * 50]]), "f.xlsx", Limits(max_cell_chars=10))


def test_file_size_limit() -> None:
    with pytest.raises(LimitExceededError) as e:
        read_table(csv_bytes("a\n1\n"), "f.csv", Limits(max_file_bytes=2))
    assert e.value.limit == "file_size"


def test_zip_bomb_by_decompressed_size() -> None:
    base = xlsx_bytes([["a"], ["v"]])
    bomb = rewrite_zip(base, {"xl/junk.bin": b"\x00" * 5_000_000})
    assert len(bomb) < 100_000
    with pytest.raises(LimitExceededError) as e:
        read_table(bomb, "f.xlsx", Limits(max_uncompressed_bytes=1_000_000))
    assert e.value.limit == "decompressed_size"


def test_zip_with_too_many_entries() -> None:
    base = xlsx_bytes([["a"]])
    many = rewrite_zip(base, {f"x/{i}.txt": b"1" for i in range(300)})
    with pytest.raises(LimitExceededError):
        read_table(many, "f.xlsx")


def test_template_stamp_read_from_hidden_sheet() -> None:
    from app.modules.data_uploads.exports import blank_template_xlsx
    from app.modules.data_uploads.feeds import get_feed

    t = read_table(blank_template_xlsx(get_feed("inventory")), "t.xlsx")
    assert t.stamp is not None
    assert (t.stamp.feed, t.stamp.version) == ("inventory", get_feed("inventory").version)
    assert t.rows == []


def test_unstamped_file_has_no_stamp() -> None:
    assert read_table(csv_bytes("a\n1\n"), "f.csv").stamp is None


def test_reader_refuses_to_run_without_defusedxml(monkeypatch: pytest.MonkeyPatch) -> None:
    import openpyxl.xml

    from app.modules.data_uploads.errors import UnsafeEnvironmentError

    monkeypatch.setattr(openpyxl.xml, "DEFUSEDXML", False)
    with pytest.raises(UnsafeEnvironmentError):
        read_table(xlsx_bytes([["a"]]), "f.xlsx")
    with pytest.raises(UnsafeEnvironmentError):
        read_table(b"a\n1\n", "f.csv")
