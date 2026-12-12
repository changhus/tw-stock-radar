"""Pure-offline Taiwan (TWSE/TPEx) trading calendar helper for STK-04 (R-03/R-06/R-07/R-11/R-12).

Zero network calls. Covers official Taiwan stock market holidays (2025–2027) so rolling
5/10 trading-day windows, margin lookbacks, and DataGate lag calculations never confuse
long holidays (Lunar New Year, Qingming, Dragon Boat, Mid-Autumn, National Day) with
trading sessions.
"""
from __future__ import annotations

import datetime
from typing import Iterable, Optional

# Official TWSE/TPEx non-weekend market closures (2025–2027).
TW_MARKET_HOLIDAYS: frozenset[datetime.date] = frozenset(
    {
        # 2025
        datetime.date(2025, 1, 1),
        datetime.date(2025, 1, 23),
        datetime.date(2025, 1, 24),
        datetime.date(2025, 1, 27),
        datetime.date(2025, 1, 28),
        datetime.date(2025, 1, 29),
        datetime.date(2025, 1, 30),
        datetime.date(2025, 1, 31),
        datetime.date(2025, 2, 28),
        datetime.date(2025, 4, 3),
        datetime.date(2025, 4, 4),
        datetime.date(2025, 5, 1),
        datetime.date(2025, 5, 30),
        datetime.date(2025, 10, 6),
        datetime.date(2025, 10, 10),
        # 2026
        datetime.date(2026, 1, 1),
        datetime.date(2026, 2, 12),
        datetime.date(2026, 2, 13),
        datetime.date(2026, 2, 16),
        datetime.date(2026, 2, 17),
        datetime.date(2026, 2, 18),
        datetime.date(2026, 2, 19),
        datetime.date(2026, 2, 20),
        datetime.date(2026, 2, 27),
        datetime.date(2026, 4, 3),
        datetime.date(2026, 4, 6),
        datetime.date(2026, 5, 1),
        datetime.date(2026, 6, 19),
        datetime.date(2026, 9, 25),
        datetime.date(2026, 10, 9),
        # 2027
        datetime.date(2027, 1, 1),
        datetime.date(2027, 2, 3),
        datetime.date(2027, 2, 4),
        datetime.date(2027, 2, 5),
        datetime.date(2027, 2, 8),
        datetime.date(2027, 2, 9),
        datetime.date(2027, 2, 10),
        datetime.date(2027, 3, 1),
        datetime.date(2027, 4, 5),
        datetime.date(2027, 4, 6),
        datetime.date(2027, 4, 30),
        datetime.date(2027, 6, 9),
        datetime.date(2027, 9, 15),
        datetime.date(2027, 10, 11),
    }
)


def is_tw_trading_day(
    d: datetime.date,
    *,
    extra_holidays: Optional[Iterable[datetime.date]] = None,
) -> bool:
    """Return True if `d` is a Taiwan stock market trading day (Mon–Fri and not a market holiday)."""
    if d.weekday() >= 5:
        return False
    if d in TW_MARKET_HOLIDAYS:
        return False
    if extra_holidays is not None and d in set(extra_holidays):
        return False
    return True


def latest_tw_trading_day(
    ref: datetime.date,
    *,
    extra_holidays: Optional[Iterable[datetime.date]] = None,
) -> datetime.date:
    """Return `ref` if it is a trading day, otherwise step backwards to the most recent trading day."""
    extra = set(extra_holidays) if extra_holidays is not None else None
    cur = ref
    for _ in range(30):
        if is_tw_trading_day(cur, extra_holidays=extra):
            return cur
        cur -= datetime.timedelta(days=1)
    return cur


def subtract_tw_trading_days(
    ref: datetime.date,
    trading_days: int,
    *,
    extra_holidays: Optional[Iterable[datetime.date]] = None,
) -> datetime.date:
    """Inclusive rolling trading-day window start: `trading_days=5` counts back 4 trading days from `ref`."""
    extra = set(extra_holidays) if extra_holidays is not None else None
    cur = latest_tw_trading_day(ref, extra_holidays=extra)
    steps = max(0, int(trading_days) - 1)
    while steps > 0:
        cur -= datetime.timedelta(days=1)
        if is_tw_trading_day(cur, extra_holidays=extra):
            steps -= 1
    return cur


def count_tw_trading_days_between(
    earlier: datetime.date,
    later: datetime.date,
    *,
    extra_holidays: Optional[Iterable[datetime.date]] = None,
) -> int:
    """Number of Taiwan trading days strictly after `earlier` up to and including `later` (negative if reversed)."""
    if earlier == later:
        return 0
    extra = set(extra_holidays) if extra_holidays is not None else None
    if later < earlier:
        return -count_tw_trading_days_between(later, earlier, extra_holidays=extra)
    cur = earlier + datetime.timedelta(days=1)
    cnt = 0
    while cur <= later:
        if is_tw_trading_day(cur, extra_holidays=extra):
            cnt += 1
        cur += datetime.timedelta(days=1)
    return cnt
