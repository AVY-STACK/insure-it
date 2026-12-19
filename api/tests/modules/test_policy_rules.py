"""AC-09-01 to AC-09-27: the coverage check and premium schedule, as pure functions."""

from datetime import date
from decimal import Decimal as D
from uuid import uuid4

import pytest

from app.modules.policies.rules import (
    AssetRow,
    Line,
    StockRow,
    add_months,
    build_schedule,
    check_coverage,
    coverage_status,
)

CR = D(10_000_000)  # one crore


@pytest.mark.parametrize(
    ("value", "status"),
    [
        ("100000000.01", "under_insured"),  # AC-09-01
        ("100000000.00", "near_limit"),  # AC-09-02
        ("90000000.00", "near_limit"),  # AC-09-03
        ("89999999.99", "adequate"),  # AC-09-04
        ("80000000.00", "adequate"),  # AC-09-05
        ("79999999.99", "over_insured"),  # AC-09-06
        ("0.00", "over_insured"),  # AC-09-07
    ],
)
def test_coverage_status_boundaries(value: str, status: str) -> None:
    assert coverage_status(D("100000000.00"), D(value)) == status


P1, L1, L2 = uuid4(), uuid4(), uuid4()
D1, D2 = date(2026, 10, 31), date(2026, 11, 30)


def stock(plant: object, loc: object, cat: str, value: int, on: date = D2) -> StockRow:
    return StockRow(plant, loc, cat, D(value), on)  # type: ignore[arg-type]


def test_stock_line_without_location_adds_every_category() -> None:
    """AC-09-08"""
    rows = [stock(P1, L1, "RM", 18_000_000), stock(P1, L1, "WIP", 7_000_000), stock(P1, L2, "FG", 26_000_000)]
    [r] = check_coverage([Line("a", P1, "stock", D(50_000_000))], D(0), rows, [])
    assert (r.value, r.status, r.gap) == (D(51_000_000), "under_insured", D(1_000_000))


def test_stock_line_for_one_location_only() -> None:
    """AC-09-09"""
    rows = [stock(P1, L1, "RM", 15_000_000), stock(P1, L2, "RM", 30_000_000)]
    [r] = check_coverage([Line("a", P1, "stock", D(20_000_000), storage_location_id=L1)], D(0), rows, [])
    assert (r.value, r.status) == (D(15_000_000), "over_insured")  # 125% of 1.5 cr = 1.875 cr < 2 cr


def test_asset_line_uses_book_value() -> None:
    """AC-09-10"""
    assets = [AssetRow(P1, "Plant and machinery", D(100_000_000), D2)]
    [r] = check_coverage(
        [Line("a", P1, "asset", D(120_000_000), asset_class="Plant and machinery")], D(0), [], assets
    )
    assert (r.value, r.status) == (D(100_000_000), "adequate")  # 83.3%


def test_only_the_latest_as_on_date_counts() -> None:
    """AC-09-11"""
    rows = [stock(P1, L1, "RM", 40_000_000, D1), stock(P1, L1, "RM", 48_000_000, D2)]
    [r] = check_coverage([Line("a", P1, "stock", D(50_000_000))], D(0), rows, [])
    assert (r.value, r.status, r.as_on) == (D(48_000_000), "near_limit", D2)  # 96%


def test_no_data_is_never_adequate_or_over_insured() -> None:
    """AC-09-12"""
    [r] = check_coverage([Line("a", P1, "stock", D(50_000_000))], D(0), [], [])
    assert (r.status, r.value, r.as_on) == ("no_data", None, None)
    other = [stock(uuid4(), L1, "RM", 1)]  # data for a different plant does not count
    assert check_coverage([Line("a", P1, "stock", D(5))], D(0), other, [])[0].status == "no_data"


def test_goods_in_process_counts_wip_only() -> None:
    rows = [stock(P1, L1, "RM", 9_000_000), stock(P1, L1, "WIP", 2_000_000)]
    [r] = check_coverage([Line("a", P1, "stock", D(2_000_000), stock_category="WIP")], D(0), rows, [])
    assert (r.value, r.status) == (D(2_000_000), "near_limit")


def test_floater_blank_lines_are_added_and_compared_with_the_policy() -> None:
    """C-02: one sum insured shared across locations."""
    rows = [stock(P1, L1, "RM", 30_000_000), stock(P1, L2, "RM", 25_000_000)]
    lines = [
        Line("a", P1, "stock", None, storage_location_id=L1),
        Line("b", P1, "stock", None, storage_location_id=L2),
    ]
    [r] = check_coverage(lines, D(50_000_000), rows, [])
    assert (r.keys, r.value, r.status, r.gap, r.shared) == (
        ("a", "b"),
        D(55_000_000),
        "under_insured",
        D(5_000_000),
        True,
    )
    [none] = check_coverage(lines, D(50_000_000), [], [])
    assert none.status == "no_data"


def test_results_keep_own_and_shared_lines_apart() -> None:
    rows = [stock(P1, L1, "RM", 10)]
    out = check_coverage([Line("own", P1, "stock", D(100)), Line("sh", P1, "stock", None)], D(10), rows, [])
    assert [(r.keys, r.shared) for r in out] == [(("own",), False), (("sh",), True)]


def schedule(total: str, freq: str, start: date, end: date) -> list[tuple[date, str]]:
    return [(i.due, str(i.amount)) for i in build_schedule(D(total), freq, start, end)]


A, Z = date(2026, 4, 1), date(2027, 3, 31)


def test_schedule_frequencies() -> None:
    """AC-09-16 to 18"""
    assert schedule("100000.00", "annual", A, Z) == [(A, "100000.00")]
    assert schedule("100000.00", "half_yearly", A, Z) == [(A, "50000.00"), (date(2026, 10, 1), "50000.00")]
    assert [d for d, _ in schedule("100000.00", "quarterly", A, Z)] == [
        A, date(2026, 7, 1), date(2026, 10, 1), date(2027, 1, 1)
    ]  # fmt: skip
    assert {a for _, a in schedule("100000.00", "quarterly", A, Z)} == {"25000.00"}


def test_monthly_schedule_and_remainder() -> None:
    """AC-09-19, 22"""
    s = build_schedule(D("100000.00"), "monthly", A, Z)
    assert len(s) == 12 and s[0].due == A and s[-1].due == date(2027, 3, 1)
    assert [i.amount for i in s[:11]] == [D("8333.33")] * 11 and s[-1].amount == D("8333.37")
    s = build_schedule(D("100000.05"), "monthly", A, Z)
    assert s[-1].amount == D("8333.42") and sum(i.amount for i in s) == D("100000.05")


def test_remainder_goes_to_the_last() -> None:
    """AC-09-20, 21"""
    assert schedule("100000.01", "half_yearly", A, Z)[-1][1] == "50000.01"
    q = build_schedule(D("100000.01"), "quarterly", A, Z)
    assert [i.amount for i in q] == [D("25000.00")] * 3 + [D("25000.01")]


def test_month_end_dates_are_moved_back() -> None:
    """AC-09-23 to 26"""
    m = build_schedule(D(1200), "monthly", date(2027, 1, 31), date(2028, 1, 30))
    assert [i.due for i in m] == [
        date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31), date(2027, 4, 30), date(2027, 5, 31),
        date(2027, 6, 30), date(2027, 7, 31), date(2027, 8, 31), date(2027, 9, 30), date(2027, 10, 31),
        date(2027, 11, 30), date(2027, 12, 31),
    ]  # fmt: skip
    leap = build_schedule(D(1200), "monthly", date(2028, 1, 31), date(2029, 1, 30))
    assert [leap[1].due, leap[2].due] == [date(2028, 2, 29), date(2028, 3, 31)]
    q = build_schedule(D(400), "quarterly", date(2026, 11, 30), date(2027, 11, 29))
    assert [i.due for i in q] == [date(2026, 11, 30), date(2027, 2, 28), date(2027, 5, 30), date(2027, 8, 30)]
    h = build_schedule(D(400), "half_yearly", date(2026, 8, 31), date(2027, 8, 30))
    assert [i.due for i in h] == [date(2026, 8, 31), date(2027, 2, 28)]


def test_only_due_dates_inside_the_period_count() -> None:
    """AC-09-27"""
    s = build_schedule(D(100000), "quarterly", A, date(2026, 9, 30))
    assert [(i.due, i.amount) for i in s] == [(A, D(50000)), (date(2026, 7, 1), D(50000))]


def test_dates_count_from_the_start_not_from_the_previous_instalment() -> None:
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 1, 31), 2) == date(2026, 3, 31)  # not 28 March
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)


def test_zero_premium_gives_zero_instalments() -> None:
    assert [i.amount for i in build_schedule(D(0), "quarterly", A, Z)] == [D(0)] * 4
