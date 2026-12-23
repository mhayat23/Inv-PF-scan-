"""investment Setup engine. Long only.

For one stock it finds: controlling demand zones (Weekly / Monthly / 3-Month), the opposing supply zones
(room and targets only), then the four setups from the deck:
  1. direct / deeper entry from a demand zone
  2. bullish engulfing inside a demand zone
  3. trendline breakout
  4. rectangle breakout
Every setup must give at least 2:1 to the nearest opposing strong higher-time-frame supply zone,
otherwise a deeper entry is planned, otherwise the trade is rejected."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import data as D
from . import patterns as P
from . import zones as Z

SETUP_NAMES = {"zone": "Demand zone", "engulf": "Bullish engulf", "trendline": "Trendline breakout",
               "rectangle": "Rectangle breakout"}
TF_NAMES = {"W": "Weekly", "M": "Monthly", "Q": "3-Month", "D": "Daily"}


# ------------------------------------------------------------------ trade planning
def plan_trade(entry: float, stop: float, supplies: list[float], near_high: bool, p: dict, kind: str):
    """Entry, stop, target and RR. Plans a deeper entry when the 2:1 room or the risk appetite needs it."""
    min_rr, max_risk = p["min_rr"], p["max_risk_pct"]
    entry, stop = float(entry), float(stop)
    if stop >= entry:
        return None, "stop is not below the entry"

    def room(e):
        above = [s for s in supplies if s > e]
        return min(above) if above else None

    deeper = False
    for _ in range(4):
        T = room(entry)
        rr = None if T is None else (T - entry) / (entry - stop)
        if rr is None or rr >= min_rr:
            break
        e2 = (T + min_rr * stop) / (1 + min_rr)
        if e2 >= entry or (e2 - stop) / e2 * 100 < 1.0:
            return None, f"less than {min_rr:g}:1 room to the opposing supply zone, even with a deeper entry"
        entry, deeper = e2, True
    else:
        return None, f"less than {min_rr:g}:1 room to the opposing supply zone"

    risk_pct = (entry - stop) / entry * 100
    if risk_pct > max_risk:
        e3 = stop / (1 - max_risk / 100)
        if e3 >= entry:
            return None, "risk to the stop is wider than the risk appetite"
        entry, deeper = e3, True
        T = room(entry)
        rr = None if T is None else (T - entry) / (entry - stop)
        if rr is not None and rr < min_rr:
            return None, f"less than {min_rr:g}:1 room once the entry is made deeper for the risk appetite"
        risk_pct = max_risk

    R = entry - stop
    t1 = entry + min_rr * R
    if T is None and near_high:
        mode = "at or near the all-time high"
        targets = [t1] + [entry * (1 + x / 100) for x in p["lth_targets_pct"]]
    elif T is None:
        mode = "no opposing zone found"
        targets = [t1]
    else:
        mode = "to opposing supply zone"
        more = sorted(s for s in supplies if s > t1 * 1.001)[:3]
        targets = [t1] + more
    return {"entry": entry, "stop": stop, "risk_pct": round(risk_pct, 2), "rr": None if rr is None else round(rr, 2),
            "supply": T, "t1": t1, "targets": targets, "mode": mode,
            "order": "deeper_limit" if deeper else kind}, ""


def score_signal(enh: dict, plan: dict, zone: Z.Zone | None, confluence: int) -> float:
    er = sum(enh.values()) / len(enh) if enh else 0.0
    rrn = 0.5 if plan["rr"] is None else min(plan["rr"], 4) / 4
    fresh = 1.0 if (zone is not None and zone.fresh) else 0.5
    conf = 1.0 if confluence >= 2 else 0.5
    return round(100 * (0.6 * er + 0.2 * rrn + 0.1 * fresh + 0.1 * conf), 1)


def overlaps(z: Z.Zone, others: list[Z.Zone]) -> int:
    lo, hi = min(z.distal, z.proximal), max(z.distal, z.proximal)
    n = 0
    for o in others:
        olo, ohi = min(o.distal, o.proximal), max(o.distal, o.proximal)
        if olo <= hi and ohi >= lo:
            n += 1
    return n


def ema_state(df: pd.DataFrame, n: int):
    e = Z.ema_last(df, n)
    if not e:
        return None
    c = float(df["close"].iloc[-1])
    low = float(df["low"].iloc[-1])
    return bool(c <= e * 0.90 or (low <= e * 1.03 and c > e and low >= e * 0.97))


# ------------------------------------------------------------------ one stock
def analyse_stock(daily: pd.DataFrame, p: dict, hist: dict, calendar: bool = False, asof=None) -> dict:
    if calendar and asof is not None:
        daily = daily[daily.index < pd.Timestamp(asof).normalize()]   # today's candle is still forming: leave it out
        if daily.empty:
            return {"status": "no data", "signals": [], "rejected": [], "flag": "none", "short_history": False}
    last_daily = daily.index[-1]
    price = float(daily["close"].iloc[-1])
    out = {"last_close": round(price, 4), "last_date": str(last_daily.date()), "status": "ok",
           "short_history": False, "flag": "none", "flag_reason": "", "signals": [], "rejected": [],
           "zones_found": 0}

    W = D.completed(D.to_tf(daily, "W", calendar), "W", last_daily, calendar)
    M = D.completed(D.to_tf(daily, "M", calendar), "M", last_daily, calendar)
    Q = D.completed(D.to_tf(daily, "Q", calendar), "Q", last_daily, calendar)
    atl = float(daily["low"].min())
    out["atl_dist_pct"] = round((price / atl - 1) * 100, 1)
    out["near_atl"] = bool(out["atl_dist_pct"] <= p.get("atl_near_pct", 10))
    out["candles"] = {"W": len(W), "M": len(M), "Q": len(Q)}
    if len(W) < hist["min_weekly_candles"]:
        out["status"] = "not enough data"
        return out

    short = len(M) < hist["min_monthly_candles"]
    out["short_history"] = bool(short)
    tfs = {"W": W}
    if not short:
        tfs["M"] = M
        if len(Q) >= hist["min_quarterly_candles"]:
            tfs["Q"] = Q
    monthly_ema = None if short else Z.ema_last(M, p["ema_len"])

    demand: list[Z.Zone] = []
    supply: list[Z.Zone] = []
    for tf, df in tfs.items():
        zs = Z.detect_zones(df, tf, p)
        demand += Z.qualifying_demand(zs, tf, monthly_ema, p)
        supply += Z.qualifying_supply(zs)
    out["zones_found"] = len(demand)
    supplies = sorted(z.proximal for z in supply)
    ath = float(daily["high"].max())
    near_high = price >= ath * (1 - p["near_high_pct"] / 100)
    near = p["near_pct"] / 100

    def at_zone(z):
        return z.distal <= price <= z.proximal * (1 + near)

    green_reasons, pink_reasons = [], []
    sigs, rejected = [], []
    lc = "short history: controlling Weekly zones only" if short else ""

    def add(setup, tf, zone, plan, enh, note=""):
        conf = overlaps(zone, demand) if zone else 1
        sigs.append({
            "setup": setup, "setup_name": SETUP_NAMES[setup], "tf": tf, "tf_name": TF_NAMES[tf],
            "zone_tf": zone.tf if zone else tf, "zone_tf_name": TF_NAMES[zone.tf] if zone else TF_NAMES[tf],
            "zone": zone.to_dict() if zone else None, **{k: plan[k] for k in
                ("entry", "stop", "risk_pct", "rr", "supply", "t1", "targets", "mode", "order")},
            "enhancers": enh, "enh_k": int(sum(enh.values())), "enh_n": len(enh),
            "score": score_signal(enh, plan, zone, conf), "lower_confidence": bool(short), "note": note or lc})

    def rej(setup, tf, reason):
        rejected.append({"setup": SETUP_NAMES[setup], "tf": TF_NAMES[tf], "reason": reason})

    # ---------- 1. demand zone entry
    for z in demand:
        if at_zone(z):
            green_reasons.append(f"price at {TF_NAMES[z.tf]} demand zone")
            if not z.strong:
                rej("zone", z.tf, "zone is not strong (leg-out under 2 x ATR): enter only on an engulf or breakout")
                continue
            if z.tests > p.get("zone_entry_max_tests", 0):
                rej("zone", z.tf, "zone has been tested before: a direct zone entry needs a fresh zone "
                                  "(a bullish engulf or a breakout is still allowed here)")
                continue
            entry = min(z.proximal, price)
            stop = z.distal * (1 - p["stop_buffer_pct"] / 100)
            plan, why = plan_trade(entry, stop, supplies, near_high, p, "limit")
            if not plan:
                rej("zone", z.tf, why)
                continue
            es = ema_state(tfs[z.tf], p["ema_len"])
            enh = {"zone is fresh": z.fresh, "leg-out 3 x ATR or more": z.leg_ratio >= 3.0,
                   "halt of 1 to 3 candles": z.base_len <= 3,
                   "zone also seen on a second time frame": overlaps(z, demand) >= 2}
            if es is not None:
                enh["extended from, or supported by, EMA 20"] = es
            add("zone", z.tf, z, plan, enh, note=f"via {z.via}" + (f"; {lc}" if lc else ""))
        elif price > z.proximal * (1 + near) and price <= z.proximal * (1 + p["pink_distance_pct"] / 100):
            pink_reasons.append(f"waiting for {TF_NAMES[z.tf]} demand zone")

    # ---------- 2. bullish engulf inside a demand zone
    for tf in p["engulf_timeframes"]:
        df = daily if tf == "D" else tfs.get("W") if tf == "W" else None
        if df is None or len(df) < 30:
            continue
        e = P.bullish_engulf(df, len(df) - 1, p)
        if not e:
            continue
        zin = [z for z in demand if z.distal * 0.995 <= e["low"] <= z.proximal * (1 + near)]
        if not zin:
            continue
        zin.sort(key=lambda z: (z.strong, z.fresh), reverse=True)
        z = zin[0]
        green_reasons.append(f"{TF_NAMES[tf]} bullish engulf inside {TF_NAMES[z.tf]} zone")
        entry = e["close"] * (1 + p["entry_buffer_pct"] / 100)
        stop = min(e["low"], z.distal) * (1 - p["stop_buffer_pct"] / 100)
        plan, why = plan_trade(entry, stop, supplies, near_high, p, "trigger")
        if not plan:
            rej("engulf", tf, why)
            continue
        bottom = (e["low"] - z.distal) / max(z.proximal - z.distal, 1e-9) <= 0.40
        enh = {"engulf forms near the bottom of the zone": bool(bottom)}
        es = ema_state(df, p["ema_len"])
        if es is not None:
            enh["extended from, or supported by, EMA 20"] = es
        add("engulf", tf, z, plan, enh, note=f"{TF_NAMES[tf]} engulf; zone via {z.via}" + (f"; {lc}" if lc else ""))

    # ---------- 3 + 4. trendline and rectangle breakouts
    for tf in p["breakout_timeframes"]:
        df = tfs.get(tf)
        if df is None or len(df) < 30:
            continue
        allowed = [z for z in demand if (z.tf in ("M", "Q") if tf == "M" else True)]
        patterns = [P.find_trendline(df, p), P.find_rectangle(df, tf, p)]
        ema = Z.ema_last(df, p["ema_len"])
        for pat in patterns:
            if not pat:
                continue
            kind = pat["kind"]
            if not pat["broke"]:
                gap = (pat["level"] - price) / price * 100
                if 0 < gap <= p["pink_breakout_pct"]:
                    pink_reasons.append(f"{TF_NAMES[tf]} {kind} {gap:.1f}% below breakout")
                continue
            green_reasons.append(f"{TF_NAMES[tf]} {kind} breakout")
            ok, why = P.breakout_candle_ok(df, p)
            if not ok:
                rej(kind, tf, why)
                continue
            lb = 40 if tf == "W" else 18
            lows = df["low"].to_numpy()[-lb:]
            came = any(((lows <= z.proximal * (1 + near)) & (lows >= z.distal * 0.99)).any() for z in allowed)
            if not came:
                rej(kind, tf, "price is not coming from a controlling demand zone")
                continue
            c, lo = float(df["close"].iloc[-1]), float(df["low"].iloc[-1])
            entry = c * (1 + p["entry_buffer_pct"] / 100)
            stop = lo * (1 - p["entry_buffer_pct"] / 100)
            plan, why = plan_trade(entry, stop, supplies, near_high, p, "trigger")
            if not plan:
                rej(kind, tf, why)
                continue
            enh = P.breakout_enhancers(df, pat, ema)
            zref = next((z for z in allowed if ((lows <= z.proximal * (1 + near)) & (lows >= z.distal * 0.99)).any()), None)
            add(kind, tf, zref, plan, enh, note=f"{TF_NAMES[tf]} {kind}" + (f"; {lc}" if lc else ""))

    out["signals"] = sorted(sigs, key=lambda s: s["score"], reverse=True)
    out["rejected"] = rejected
    if green_reasons:
        out["flag"], out["flag_reason"] = "green", "; ".join(dict.fromkeys(green_reasons))
    elif pink_reasons:
        out["flag"], out["flag_reason"] = "pink", "; ".join(dict.fromkeys(pink_reasons))
    return out
