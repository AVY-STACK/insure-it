"""Pure business rules for policies: the coverage check and the premium schedule. No database, no clock.

Coverage check (spec 8.2), in this order and on unrounded values:
  Under-insured if value > sum insured; Near limit if value >= 90% of it; Over-insured if the sum insured
  is above 125% of the value; otherwise Adequate. Amounts are `Decimal`, never float.

Premium schedule (A-28 to A-30): the first instalment is due on `period_from`, later ones are counted in
whole months from `period_from` (moved back to month end when the day does not exist) and only dates inside
the period count. Each amount is rounded down to the paisa and the remainder is added to the last."""

import calendar
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_DOWN, Decimal
from typing import Literal
from uuid import UUID

PAISA = Decimal("0.01")
NEAR = Decimal("0.9")
OVER = Decimal("1.25")
Status = Literal["under_insured", "near_limit", "adequate", "over_insured", "no_data"]
FREQUENCY_MONTHS = {"annual": 12, "half_yearly": 6, "quarterly": 3, "monthly": 1}


def coverage_status(sum_insured: Decimal, value: Decimal) -> Status:
    if value > sum_insured:
        return "under_insured"
    if value >= NEAR * sum_insured:
        return "near_limit"
    if sum_insured > OVER * value:
        return "over_insured"
    return "adequate"


# ---- coverage over loaded data ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Line:
    key: str  # the caller's id for the line, echoed back
    plant_id: UUID
    basis: Literal["asset", "stock"]
    sum_insured: Decimal | None  # None: the line shares the policy's sum insured (floater)
    storage_location_id: UUID | None = None
    stock_category: str | None = None
    asset_class: str | None = None


@dataclass(frozen=True, slots=True)
class StockRow:
    plant_id: UUID
    storage_location_id: UUID
    category: str
    value: Decimal
    as_on: date


@dataclass(frozen=True, slots=True)
class AssetRow:
    plant_id: UUID
    asset_class: str
    book_value: Decimal  # book value, never acquisition value
    as_on: date


@dataclass(frozen=True, slots=True)
class Result:
    keys: tuple[str, ...]  # one line, or all the blank lines of a floater together
    sum_insured: Decimal
    value: Decimal | None
    status: Status
    gap: Decimal  # how much the value is above the sum insured (zero unless under-insured)
    as_on: date | None
    shared: bool = False


def _latest(rows: Sequence[StockRow] | Sequence[AssetRow]) -> dict[UUID, date]:
    """Only the most recent as-on date of each plant counts (a later load replaces, never adds)."""
    out: dict[UUID, date] = {}
    for r in rows:
        if r.plant_id not in out or r.as_on > out[r.plant_id]:
            out[r.plant_id] = r.as_on
    return out


def _line_value(
    line: Line, stock: Sequence[StockRow], assets: Sequence[AssetRow], latest_stock: dict[UUID, date],
    latest_assets: dict[UUID, date],
) -> tuple[Decimal | None, date | None]:  # fmt: skip
    """None for the value means no data was ever loaded for the line's plant."""
    if line.basis == "stock":
        on = latest_stock.get(line.plant_id)
        if on is None:
            return None, None
        total = sum(
            (
                r.value
                for r in stock
                if r.plant_id == line.plant_id
                and r.as_on == on
                and (line.storage_location_id is None or r.storage_location_id == line.storage_location_id)
                and (line.stock_category is None or r.category == line.stock_category)
            ),
            Decimal(0),
        )
        return total, on
    on = latest_assets.get(line.plant_id)
    if on is None:
        return None, None
    total = sum(
        (
            r.book_value
            for r in assets
            if r.plant_id == line.plant_id
            and r.as_on == on
            and (line.asset_class is None or r.asset_class == line.asset_class)
        ),
        Decimal(0),
    )
    return total, on


def check_coverage(
    lines: Iterable[Line], policy_sum_insured: Decimal, stock: Sequence[StockRow], assets: Sequence[AssetRow]
) -> list[Result]:
    """One result per line with its own sum insured, plus one combined result for all blank lines, which
    share the policy's sum insured (C-02). A line whose plant has no data is `no_data`, never adequate."""
    ls, la = _latest(stock), _latest(assets)
    results: list[Result] = []
    shared: list[tuple[Line, Decimal | None, date | None]] = []
    for line in lines:
        value, on = _line_value(line, stock, assets, ls, la)
        if line.sum_insured is None:
            shared.append((line, value, on))
            continue
        status: Status = "no_data" if value is None else coverage_status(line.sum_insured, value)
        gap = max(value - line.sum_insured, Decimal(0)) if value is not None else Decimal(0)
        results.append(Result((line.key,), line.sum_insured, value, status, gap, on))
    if shared:
        if any(v is None for _, v, _ in shared):
            results.append(
                Result(
                    tuple(x.key for x, _, _ in shared),
                    policy_sum_insured,
                    None,
                    "no_data",
                    Decimal(0),
                    None,
                    True,
                )
            )
        else:
            total = sum((v for _, v, _ in shared if v is not None), Decimal(0))
            on = min(d for _, _, d in shared if d is not None)  # the oldest data governs the freshness
            gap = max(total - policy_sum_insured, Decimal(0))
            results.append(
                Result(tuple(x.key for x, _, _ in shared), policy_sum_insured, total,
                       coverage_status(policy_sum_insured, total), gap, on, True)
            )  # fmt: skip
    return results


# ---- premium schedule ---------------------------------------------------------------------------------


def add_months(start: date, months: int) -> date:
    """`months` after `start`, counted from `start` itself; month end if the day is missing."""
    index = start.month - 1 + months
    year, month = start.year + index // 12, index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True, slots=True)
class Instalment:
    no: int
    due: date
    amount: Decimal


def build_schedule(total: Decimal, frequency: str, period_from: date, period_to: date) -> list[Instalment]:
    step = FREQUENCY_MONTHS[frequency]
    dues: list[date] = []
    n = 0
    while (due := add_months(period_from, n * step)) <= period_to:
        dues.append(due)
        n += 1
        if frequency == "annual":
            break  # one payment a year, even for a longer policy period
    if not dues:
        return []
    each = (total / len(dues)).quantize(PAISA, rounding=ROUND_DOWN)
    amounts = [each] * len(dues)
    amounts[-1] = total - each * (len(dues) - 1)
    return [Instalment(i + 1, d, a) for i, (d, a) in enumerate(zip(dues, amounts, strict=True))]
