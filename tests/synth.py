"""Synthetic price data for tests (no internet needed)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def weekly_to_daily(bars: list[tuple], end_friday: str) -> pd.DataFrame:
    """bars: (open, high, low, close, volume) per week. Each week becomes 5 daily candles that
    resample back to exactly that weekly candle."""
    n = len(bars)
    fridays = pd.date_range(end=end_friday, periods=n, freq="W-FRI")
    rows, idx = [], []
    for (o, h, l, c, v), fri in zip(bars, fridays):
        days = pd.date_range(end=fri, periods=5, freq="B")
        path_c = np.linspace(o, c, 6)[1:]
        for k, d in enumerate(days):
            do = o if k == 0 else path_c[k - 1]
            dc = path_c[k]
            hi = max(do, dc) + (h - max(o, c)) * (1.0 if k == 2 else 0.0)
            lo = min(do, dc) - (min(o, c) - l) * (1.0 if k == 3 else 0.0)
            rows.append((do, max(hi, do, dc), min(lo, do, dc), dc, v / 5))
            idx.append(d)
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx), columns=["open", "high", "low", "close", "volume"])


def candle(o, c, wick_up=0.3, wick_dn=0.3, v=1000):
    return (o, max(o, c) + wick_up, min(o, c) - wick_dn, c, v)


def noise_bars(n, centre, amp, rng, v=1000):
    bars, last = [], centre
    for _ in range(n):
        o = last
        c = centre + rng.uniform(-amp, amp)
        bars.append(candle(o, c, rng.uniform(0.2, 0.8), rng.uniform(0.2, 0.8), v * rng.uniform(0.8, 1.2)))
        last = c
    return bars


def zone_stock(seed=1, supply_at: float | None = None):
    """Sideways, decline, 3-candle halt near 70, strong 3-candle leg-out that breaks the old swing high
    (a CONTROLLING demand zone), rally to 110, then a pullback back into the zone."""
    rng = np.random.default_rng(seed)
    bars = noise_bars(70, 100, 2.5, rng)
    px = bars[-1][3]
    for k in range(30):                       # decline with lower highs
        o = px
        c = px - 1.0 + rng.uniform(-0.3, 0.3)
        bars.append(candle(o, c, 0.4, 0.4))
        px = c
    base_o = px
    for k in range(3):                        # halt: 3 tiny candles
        o = px
        c = px + rng.uniform(-0.15, 0.15)
        bars.append(candle(o, c, 0.3, 0.3))
        px = c
    z_low = min(b[2] for b in bars[-3:])
    # leg-out: three strong candles up through the old swing high
    for tgt in (px + 9.5, px + 17, px + 26):
        bars.append(candle(px, tgt, 0.2, 0.2, 2500))
        px = tgt
    while px < 108:                           # rally away from the zone, no tests
        c = px + 2.0
        bars.append(candle(px, c, 0.4, 0.3))
        px = c
    if supply_at:
        pass
    # pull back into the zone over 8 weeks
    top = px
    target = z_low + 1.5
    steps = 8
    for k in range(steps):
        c = top + (target - top) * (k + 1) / steps
        bars.append(candle(px, c, 0.4, 0.4))
        px = c
    return bars


def flat_bars(n, level, v=1000):
    return [(level, level + 0.1, level - 0.1, level, v)] * n
