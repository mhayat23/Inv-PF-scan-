"""Quarterly Shariah screen for the US tab.

What it does
  * reads data/watchlist_us.csv (columns `note` = the label shown on the page, `business` = yes / no / manual)
  * downloads each stock's latest balance sheet and income statement from Yahoo Finance
  * applies the three AAOIFI-style financial screens (my approximation, see README):
        debt / market cap            < 30 %
        cash + deposits / market cap < 30 %
        interest income / revenue    <  5 %
  * business activity cannot be read from numbers, so it comes from the `business` column:
        yes    -> the business is permissible, the numbers decide
        no     -> always Non-Shariah (insurance, defense, ...)
        manual -> the label is never changed automatically (disputed business, or you set it by hand)
  * writes the new label back to the CSV and one line per change to data/shariah_log.csv

Safe by design: if Yahoo has no number for a stock, its label is left exactly as it is.
"""
from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

import pandas as pd

LIMITS = {"debt": 0.30, "cash": 0.30, "interest": 0.05}


def screen(m: dict, business: str) -> tuple[str | None, str]:
    """Return (new label or None when it cannot be decided, short reason)."""
    if business == "manual":
        return None, "set by hand, never changed automatically"
    if business == "no":
        return "Non-Shariah", "business activity not permissible"
    if any(m.get(k) is None for k in ("market_cap", "debt", "cash", "revenue")):
        return None, "missing Yahoo numbers, label kept"
    cap, rev = float(m["market_cap"]), float(m["revenue"])
    if cap <= 0 or rev <= 0:
        return None, "missing Yahoo numbers, label kept"
    debt, cash = float(m["debt"]) / cap, float(m["cash"]) / cap
    inter = m.get("interest_income")
    inter = None if inter is None else float(inter) / rev
    fails = []
    if debt >= LIMITS["debt"]:
        fails.append(f"debt {debt:.0%} of market cap")
    if cash >= LIMITS["cash"]:
        fails.append(f"cash and deposits {cash:.0%} of market cap")
    if inter is not None and inter >= LIMITS["interest"]:
        fails.append(f"interest income {inter:.1%} of revenue")
    ratios = f"debt {debt:.0%}, cash {cash:.0%}, interest " + ("n/a" if inter is None else f"{inter:.1%}")
    if fails:
        return "Non-Shariah", "; ".join(fails)
    if inter is None:
        return None, f"interest income missing, label kept ({ratios})"
    return "Shariah", ratios


def _row(df: pd.DataFrame, names: tuple[str, ...]):
    for n in names:
        if n in df.index:
            s = df.loc[n].dropna()
            if len(s):
                return float(s.iloc[0])       # newest column first in yfinance frames
    return None


def fetch_metrics(symbol: str) -> dict:
    import yfinance as yf
    t = yf.Ticker(symbol)
    out = {"market_cap": None, "debt": None, "cash": None, "revenue": None, "interest_income": None}
    try:
        out["market_cap"] = float(t.fast_info["market_cap"])
    except Exception:
        pass
    try:
        bs = t.quarterly_balance_sheet
        out["debt"] = _row(bs, ("Total Debt",))
        out["cash"] = _row(bs, ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"))
    except Exception:
        pass
    try:
        inc = t.income_stmt                      # last full year: revenue and interest income on the same basis
        out["revenue"] = _row(inc, ("Total Revenue", "Operating Revenue"))
        out["interest_income"] = _row(inc, ("Interest Income", "Interest Income Non Operating"))
    except Exception:
        pass
    return out


def refresh(csv_path: str | Path, log_path: str | Path, fetch=fetch_metrics, today: str | None = None) -> list[dict]:
    csv_path, log_path = Path(csv_path), Path(log_path)
    today = today or dt.date.today().isoformat()
    wl = pd.read_csv(csv_path, dtype=str, keep_default_na=False)
    if "business" not in wl.columns:
        raise SystemExit("watchlist has no `business` column")
    changes = []
    for i, r in wl.iterrows():
        try:
            m = fetch(r["yahoo"] or r["ticker"]) if r["business"] == "yes" else {}
        except Exception:                         # one bad symbol must never stop the run
            m = {}
        new, why = screen(m, r["business"])
        if new and new != r["note"]:
            changes.append({"date": today, "ticker": r["ticker"], "old": r["note"], "new": new, "why": why})
            wl.at[i, "note"] = new
    if changes:
        wl.to_csv(csv_path, index=False)
        log = pd.DataFrame(changes)
        if log_path.exists():
            log = pd.concat([pd.read_csv(log_path, dtype=str, keep_default_na=False), log], ignore_index=True)
        log.to_csv(log_path, index=False)
    return changes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/watchlist_us.csv")
    ap.add_argument("--log", default="data/shariah_log.csv")
    a = ap.parse_args()
    ch = refresh(a.csv, a.log)
    print(f"Shariah refresh: {len(ch)} label(s) changed")
    for c in ch:
        print(f"  {c['ticker']}: {c['old']} -> {c['new']} ({c['why']})")


if __name__ == "__main__":
    main()
