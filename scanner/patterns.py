"""Candle and chart patterns for the investment Setup (long side only)."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


# ---------------------------------------------------------------- bullish engulfing
def bullish_engulf(df: pd.DataFrame, i: int, p: dict):
    """Red candle at i-1, green candle at i. Body to body, at least 70% of the red body covered."""
    if i < 1:
        return None
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    if not (c[i - 1] < o[i - 1] and c[i] > o[i]):
        return None
    rng_g, rng_r = h[i] - l[i], h[i - 1] - l[i - 1]
    if rng_g <= 0 or rng_r <= 0:
        return None
    if (h[i] - c[i]) / rng_g > p["wick_max"]:
        return None
    if abs(c[i] - o[i]) / rng_g < p["leg_body_ratio"] or abs(c[i - 1] - o[i - 1]) / rng_r < p["leg_body_ratio"]:
        return None
    red_top, red_bot = o[i - 1], c[i - 1]
    red_body = red_top - red_bot
    overlap = min(c[i], red_top) - max(o[i], red_bot)
    if red_body <= 0 or overlap / red_body < p["engulf_min_body"]:
        return None
    return {"close": float(c[i]), "low": float(min(l[i], l[i - 1])), "high": float(h[i]),
            "covered": round(float(overlap / red_body), 2)}


# ---------------------------------------------------------------- pivots
def pivots(df: pd.DataFrame, k: int, kind: str, last_index: int) -> list[int]:
    arr = df["high" if kind == "high" else "low"].to_numpy()
    out = []
    for i in range(k, last_index - k + 1):
        w = arr[i - k:i + k + 1]
        if kind == "high" and arr[i] >= w.max() and arr[i] > arr[i - 1]:
            out.append(i)
        if kind == "low" and arr[i] <= w.min() and arr[i] < arr[i - 1]:
            out.append(i)
    return out


# ---------------------------------------------------------------- trendline
def find_trendline(df: pd.DataFrame, p: dict):
    """Descending resistance line through at least 3 pivot highs. The last candle is the possible breakout."""
    n = len(df)
    if n < 20:
        return None
    h, c = df["high"].to_numpy(), df["close"].to_numpy()
    last = n - 1
    P = pivots(df, p["pivot_k"], "high", last - 1)[-8:]
    best = None
    for ia in range(len(P)):
        for ib in range(ia + 1, len(P)):
            a, b = P[ia], P[ib]
            if b - a < p["tl_min_span"]:
                continue
            slope = (h[b] - h[a]) / (b - a)
            if slope >= 0:
                continue
            ts = np.arange(a, last)
            line = h[a] + slope * (ts - a)
            if (c[ts] > line * (1 + p["tl_close_tol"])).any():
                continue
            touches = [q for q in P if q >= a and abs(h[q] - (h[a] + slope * (q - a))) <= p["tl_touch_tol"] * h[q]]
            if len(touches) < p["tl_min_pivots"]:
                continue
            key = (len(touches), b - a)
            if best is None or key > best[0]:
                best = (key, a, b, slope, touches)
    if not best:
        return None
    _, a, b, slope, touches = best
    level_now = float(h[a] + slope * (last - a))
    level_prev = float(h[a] + slope * (last - 1 - a))
    broke = bool(c[last] > level_now and c[last - 1] <= level_prev * (1 + p["tl_close_tol"]))
    # angle on a chart scaled to the pattern window
    win = np.arange(a, last + 1)
    pmin, pmax = df["low"].to_numpy()[win].min(), df["high"].to_numpy()[win].max()
    span = max(len(win) - 1, 1)
    drop = abs(slope) * span
    # chart scaled so the pattern window fills the screen: x axis = bars, y axis = price range
    angle = math.degrees(math.atan(drop / max(pmax - pmin, 1e-9)))
    return {"kind": "trendline", "level": level_now, "broke": broke, "touches": len(touches),
            "start": a, "angle": angle, "span": last - a}


# ---------------------------------------------------------------- rectangle
def find_rectangle(df: pd.DataFrame, tf: str, p: dict):
    """Two horizontal lines with at least 4 reversal points. The last candle is the possible breakout."""
    n = len(df)
    max_bars = 60 if tf == "W" else 30
    if n < 20:
        return None
    h, l, c = (df[k].to_numpy() for k in ("high", "low", "close"))
    last = n - 1
    first = max(0, last - max_bars)
    PH = [i for i in pivots(df, p["pivot_k"], "high", last - 1) if i >= first]
    PL = [i for i in pivots(df, p["pivot_k"], "low", last - 1) if i >= first]
    if len(PH) < 2 or len(PL) < 2:
        return None
    tol = p["rect_touch_tol"]
    best = None
    for top in PH:
        res_pts = [i for i in PH if abs(h[i] - h[top]) <= tol * h[top]]
        if len(res_pts) < 2:
            continue
        R = max(h[i] for i in res_pts)
        for bot in PL:
            sup_pts = [i for i in PL if abs(l[i] - l[bot]) <= tol * l[bot]]
            if len(sup_pts) < 2:
                continue
            S = min(l[i] for i in sup_pts)
            if R <= S or (R - S) / S * 100 > p["rect_max_height_pct"]:
                continue
            pts = len(res_pts) + len(sup_pts)
            if pts < p["rect_min_points"]:
                continue
            start = min(min(res_pts), min(sup_pts))
            if last - start < p["rect_min_bars_" + tf]:
                continue
            seg = np.arange(start, last)
            if (c[seg] > R * (1 + tol)).any() or (c[seg] < S * (1 - tol)).any():
                continue
            key = (pts, last - start)
            if best is None or key > best[0]:
                best = (key, R, S, start, pts)
    if not best:
        return None
    _, R, S, start, pts = best
    broke = bool(c[last] > R and c[last - 1] <= R * (1 + tol))
    return {"kind": "rectangle", "level": float(R), "support": float(S), "broke": broke,
            "touches": pts, "start": start, "span": last - start}


# ---------------------------------------------------------------- breakout candle checks and enhancers
def breakout_candle_ok(df: pd.DataFrame, p: dict):
    """Volume above the previous candle, no opposing (upper) wick above 20% of the range."""
    h, l, c, v = (df[k].to_numpy() for k in ("high", "low", "close", "volume"))
    i = len(df) - 1
    rng = h[i] - l[i]
    if rng <= 0:
        return False, "flat candle"
    if v[i] <= v[i - 1]:
        return False, "breakout volume not above previous candle"
    if (h[i] - c[i]) / rng > p["wick_max"]:
        return False, "opposing wick above 20% of the candle"
    return True, ""


def breakout_enhancers(df: pd.DataFrame, pattern: dict, ema: float | None) -> dict:
    h, l, c, v = (df[k].to_numpy() for k in ("high", "low", "close", "volume"))
    i = len(df) - 1
    rng = h - l
    res = {}
    base = rng[max(0, i - 13):i - 3].mean() if i >= 14 else rng[:i].mean()
    res["price halts before breakout"] = bool(rng[i - 3:i].mean() <= 0.8 * base) if i >= 14 else False
    prev10 = v[max(0, i - 10):i]
    res["breakout volume above many previous candles"] = bool(
        len(prev10) >= 5 and v[i] >= v[max(0, i - 5):i].max() and v[i] >= 1.3 * prev10.mean())
    low10 = l[max(0, i - 10):i].min()
    res["price did not travel far before breakout"] = bool(c[i - 1] / low10 - 1 <= 0.20)
    ext = False
    if ema:
        ext = bool(c[i - 1] <= ema * 0.90 or (min(l[i - 1], l[i]) <= ema * 1.03 and c[i] > ema and l[i] >= ema * 0.97))
    res["extended from, or supported by, EMA 20"] = ext
    if pattern["kind"] == "trendline":
        res["slope near 45 degrees"] = bool(30 <= pattern.get("angle", 0) <= 60)
        res["trendline tested 4 or more times"] = bool(pattern["touches"] >= 4)
    else:
        res["rectangle tested 6 or more times"] = bool(pattern["touches"] >= 6)
    return res
