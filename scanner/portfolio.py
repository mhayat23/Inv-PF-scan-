"""Portfolio slots, sector caps, waiting list, and the status of what you hold.

portfolio.csv columns: market,ticker,status,entry,stop,date,note
status: open (bought), pending (limit order placed, not filled yet) or closed. open and pending both use a slot."""
from __future__ import annotations

import pandas as pd

HELD = {"open", "pending"}


def load_portfolio(path: str) -> pd.DataFrame:
    try:
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
    except FileNotFoundError:
        df = pd.DataFrame(columns=["market", "ticker", "status", "entry", "stop", "date", "note"])
    for col in ("market", "ticker", "status", "entry", "stop", "date", "note"):
        if col not in df.columns:
            df[col] = ""
    df["market"] = df["market"].str.strip().str.upper()
    df["ticker"] = df["ticker"].str.strip().str.upper()
    df["status"] = df["status"].str.strip().str.lower()
    return df[df["ticker"] != ""]


def sector_of(row_sector: str) -> str:
    return row_sector.strip() or "Unclassified"


def allocate(market: str, cfg: dict, stocks: list[dict], pf: pd.DataFrame, min_score: float, shortlist_size: int):
    """stocks: result dicts with 'ticker', 'sector', 'signals'. Returns shortlist rows with an action."""
    slots, cap = cfg["slots"], cfg["max_per_sector"]
    held = pf[(pf["market"] == market) & (pf["status"].isin(HELD))]
    held_tickers = set(held["ticker"])
    sector_by_ticker = {s["ticker"]: sector_of(s["sector"]) for s in stocks}
    counts: dict[str, int] = {}
    for t in held_tickers:
        sec = sector_by_ticker.get(t, "Unclassified")
        counts[sec] = counts.get(sec, 0) + 1
    used = len(held_tickers)

    cands = []
    for s in stocks:
        if not s["signals"]:
            continue
        best = s["signals"][0]
        if best["score"] < min_score:
            continue
        cands.append((best["score"], s, best))
    cands.sort(key=lambda x: x[0], reverse=True)
    cands = cands[:shortlist_size]

    rows = []
    for score, s, best in cands:
        sec = sector_of(s["sector"])
        t = s["ticker"]
        if t in held_tickers:
            action, kind = "Held", "held"
        elif used >= slots:
            action, kind = f"Waiting list: all {slots} slots are full", "wait"
        elif counts.get(sec, 0) >= cap:
            action, kind = f"Waiting list: sector full ({counts.get(sec, 0)}/{cap})", "wait"
        else:
            kind = "buy"
            action = {"limit": "Buy: limit order at the zone", "deeper_limit": "Buy: deeper limit order",
                      "trigger": "Buy: trigger just above the candle close"}[best["order"]]
            used += 1
            counts[sec] = counts.get(sec, 0) + 1
        rows.append({"ticker": t, "name": s["name"], "sector": sec, "sector_known": bool(s["sector"].strip()),
                     "action": action, "action_kind": kind, "signal": best, "score": score,
                     "short_history": s["short_history"], "last_close": s["last_close"],
                     "near_atl": s.get("near_atl", False), "atl_dist_pct": s.get("atl_dist_pct"),
                     "note": s.get("note", "")})

    # sector counts shown on the page include the buys planned in this run
    sector_rows = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return {"rows": rows, "slots": slots, "cap": cap, "used_before": len(held_tickers),
            "used_after": used, "sector_counts": sector_rows}


def holdings_status(market: str, pf: pd.DataFrame, stocks_by_ticker: dict, min_rr: float):
    out = []
    for _, r in pf[(pf["market"] == market) & (pf["status"].isin(HELD))].iterrows():
        s = stocks_by_ticker.get(r["ticker"])
        row = {"ticker": r["ticker"], "status": r["status"], "note": r["note"], "entry": r["entry"], "stop": r["stop"]}
        try:
            entry, stop = float(r["entry"]), float(r["stop"])
        except ValueError:
            entry = stop = None
        if s and s.get("last_close") and entry:
            px = s["last_close"]
            row["last_close"] = px
            row["pnl_pct"] = round((px / entry - 1) * 100, 2)
            if stop and entry > stop:
                R = entry - stop
                row["r_multiple"] = round((px - entry) / R, 2)
                if px < stop:
                    row["alert"] = "Daily close is below your stop: exit rule is triggered"
                    row["alert_kind"] = "warn"
                elif px >= entry + min_rr * R:
                    row["alert"] = "2:1 reached: take 25% off and move the stop to cost"
                    row["alert_kind"] = "buy"
        elif not s:
            row["alert"] = "No price data for this ticker"
            row["alert_kind"] = "wait"
        out.append(row)
    return out
