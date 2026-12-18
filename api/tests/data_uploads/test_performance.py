"""50,000-row path: read, map, validate, export, with generous bounds. Timings are printed with -s."""

import time
import tracemalloc
from decimal import Decimal

from app.modules.data_uploads.exports import current_data_xlsx
from app.modules.data_uploads.feeds import get_feed
from app.modules.data_uploads.validation import Accepted, ValidationContext, validate_upload
from tests.data_uploads.helpers import INVENTORY_HEADERS, csv_bytes, xlsx_bytes

N = 50_000
CTX = ValidationContext(
    plant_codes=frozenset({"1000"}), storage_locations=frozenset({("1000", f"S{i}") for i in range(10)})
)
MAPPING = {h: h for h in INVENTORY_HEADERS}


def _rows() -> list[list[object]]:
    return [["1000", f"S{i % 10}", ("RM", "WIP", "FG")[i % 3], f"MAT-{i}", i % 97 + 0.5, (i * 37) % 100000 + 0.25] for i in range(N)]


def test_50k_rows_xlsx_validate_and_export() -> None:
    data = xlsx_bytes([INVENTORY_HEADERS, *_rows()])
    tracemalloc.start()
    t0 = time.perf_counter()
    r = validate_upload(data, "f.xlsx", get_feed("inventory"), MAPPING, CTX)
    t1 = time.perf_counter()
    _, peak = tracemalloc.get_traced_memory()
    assert isinstance(r, Accepted) and r.row_count == N
    out = current_data_xlsx(get_feed("inventory"), r.rows)
    t2 = time.perf_counter()
    tracemalloc.stop()
    print(f"xlsx validate {t1 - t0:.2f}s peak {peak / 1e6:.0f} MB; export {t2 - t1:.2f}s {len(out) / 1e6:.1f} MB")
    assert t1 - t0 < 30 and t2 - t1 < 30
    assert peak < 600_000_000


def test_50k_rows_csv_validate_with_errors() -> None:
    lines = [f"1000,S{i % 10},RM,MAT-{i},1,{'x' if i % 5 == 0 else '2'}" for i in range(N)]
    data = csv_bytes(",".join(INVENTORY_HEADERS) + "\n" + "\n".join(lines) + "\n")
    t0 = time.perf_counter()
    r = validate_upload(data, "f.csv", get_feed("inventory"), MAPPING, CTX)
    print(f"csv validate (10k bad rows) {time.perf_counter() - t0:.2f}s")
    assert not isinstance(r, Accepted)
    assert r.error_count == 10_000 and len(r.errors) <= 10_000
    assert Decimal  # keep import used
