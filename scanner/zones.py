"""Demand / supply zone detection (long only: supply zones are used only for room and targets)."""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd


@dataclass
class Zone:
    kind: str            # demand | supply
    tf: str              # W | M | Q
    i_start: int         # first base candle
    i_leg: int           # leg-out candle
    proximal: float      # edge nearest to price
    distal: float        # far edge (stop side for demand)
    base_len: int
    leg_ratio: float     # leg-out range / ATR
    strong: bool
    controlling: bool    # leg-out broke structure (closed beyond the prior swing)
    tests: int           # times price came back into the zone before the latest candle
    broken: bool         # a candle closed through the far edge
    touching_now: bool   # the latest candle touched the zone
    formed: str
    via: str = ""        # why it qualifies: controlling / EMA20

    @property
    def fresh(self) -> bool:
        return self.tests == 0

    @property
    def width_pct(self) -> float:
        return abs(self.proximal - self.distal) / max(self.proximal, 1e-9) * 100

    def to_dict(self):
        d = asdict(self)
        d["fresh"] = self.fresh
        d["width_pct"] = round(self.width_pct, 2)
        return d


def atr_series(df: pd.DataFrame, n: int) -> np.ndarray:
    h, l, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    pc = np.roll(c, 1)
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    tr[0] = h[0] - l[0]
    return pd.Series(tr).rolling(n).mean().to_numpy()


def ema_last(df: pd.DataFrame, n: int) -> float | None:
    if len(df) < n:
        return None
    return float(df["close"].ewm(span=n, adjust=False).mean().iloc[-1])


def detect_zones(df: pd.DataFrame, tf: str, p: dict) -> list[Zone]:
    n = len(df)
    if n < p["atr_len"] + 8:
        return []
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    atr = atr_series(df, p["atr_len"])
    L = p["bos_lookback"]
    zones: list[Zone] = []
    for j in range(p["atr_len"] + 1, n):
        a = atr[j - 1]
        if not a > 0:
            continue
        rng = h[j] - l[j]
        body = abs(c[j] - o[j])
        if rng < p["leg_min_atr"] * a or body < 0.5 * rng:
            continue
        bullish = c[j] > o[j]
        base = []
        k = j - 1
        while k >= 0 and len(base) < p["max_base"]:
            if abs(c[k] - o[k]) <= p["base_body_atr"] * a:
                base.append(k)
                k -= 1
            else:
                break
        if not base:
            continue
        base = sorted(base)
        bh, bl = h[base].max(), l[base].min()
        body_hi = np.maximum(o[base], c[base]).max()
        body_lo = np.minimum(o[base], c[base]).min()
        if bullish:
            if c[j] <= bh:
                continue
            kind, prox, dist = "demand", body_hi, bl
        else:
            if c[j] >= bl:
                continue
            kind, prox, dist = "supply", body_lo, bh
        if kind == "demand" and prox <= dist:
            continue
        if kind == "supply" and prox >= dist:
            continue
        start = base[0]
        controlling = False
        if start >= 6:
            lo_i = max(0, start - L)
            window_end = min(j + 3, n)
            if kind == "demand":
                controlling = c[j:window_end].max() > h[lo_i:start].max()
            else:
                controlling = c[j:window_end].min() < l[lo_i:start].min()
        tests, broken, inside, touching_now = 0, False, False, False
        for t in range(j + 1, n):
            if kind == "demand":
                if c[t] < dist:
                    broken = True
                    break
                touch = l[t] <= prox
            else:
                if c[t] > dist:
                    broken = True
                    break
                touch = h[t] >= prox
            if t == n - 1:
                touching_now = touch
                continue
            if touch and not inside:
                tests += 1
            inside = touch
        zones.append(Zone(kind, tf, int(start), int(j), float(prox), float(dist), len(base),
                          float(rng / a), bool(rng >= p["leg_strong_atr"] * a), bool(controlling),
                          int(tests), bool(broken), bool(touching_now),
                          str(df.index[j].date())))
    return zones


def qualifying_demand(zones: list[Zone], tf: str, monthly_ema: float | None, p: dict) -> list[Zone]:
    """Zones the investment Setup may buy from.

    Weekly: controlling zones ONLY.
    Monthly / 3-Month: controlling zones, OR zones sitting near the monthly EMA 20."""
    out = []
    for z in zones:
        if z.kind != "demand" or z.broken or z.tests > p["max_tests"]:
            continue
        via = []
        if z.controlling:
            via.append("controlling")
        if tf in ("M", "Q") and monthly_ema:
            tol = p["ema_near_pct"] / 100
            if z.distal * (1 - tol) <= monthly_ema <= z.proximal * (1 + tol):
                via.append("EMA20")
        if via:
            z.via = "+".join(via)
            out.append(z)
    return out


def qualifying_supply(zones: list[Zone]) -> list[Zone]:
    """Opposing zones that limit the room: fresh and strong, or controlling (a controlling one may be tested)."""
    out = []
    for z in zones:
        if z.kind != "supply" or z.broken:
            continue
        if (z.tests == 0 and z.strong) or z.controlling:
            out.append(z)
    return out
