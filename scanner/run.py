"""Command line entry point:  python -m scanner.run [--force] [--asof YYYY-MM-DD]"""
from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

from . import data as D
from . import engine as E
from . import portfolio as PF
from . import report as R

ROOT = Path(__file__).resolve().parent.parent


def set_output(key: str, value: str):
    f = os.environ.get("GITHUB_OUTPUT")
    if f:
        with open(f, "a") as fh:
            fh.write(f"{key}={value}\n")


def run_market(name: str, mcfg: dict, cfg: dict, pf: pd.DataFrame, asof: pd.Timestamp):
    wl = D.load_watchlist(ROOT / mcfg["watchlist"])
    symbols = [s for s in wl["yahoo"].tolist() if s]
    prices, missing = D.fetch(symbols, cfg["provider"], str(ROOT / cfg["manual_data_dir"]))
    results, short, too_short, stale = [], [], [], []
    for _, row in wl.iterrows():
        res = {"ticker": row["ticker"], "name": row["name"], "sector": row["sector"], "weight": row["weight"],
               "tier": row["tier"], "note": row["note"], "symbol": row["yahoo"], "signals": [], "rejected": [], "flag": "none",
               "short_history": False, "last_close": None, "status": "no data"}
        df = prices.get(row["yahoo"])
        if df is not None and len(df):
            if df.index[-1] < asof - pd.Timedelta(days=12):
                res["status"] = "stale"
                res["last_close"] = float(df["close"].iloc[-1])
                stale.append(row["ticker"])
            else:
                res.update(E.analyse_stock(df, {**cfg["strategy"], **(mcfg.get("strategy") or {})}, cfg["history"], bool(mcfg.get("calendar_247")), asof))
                if res["status"] == "not enough data":
                    too_short.append(row["ticker"])
                if res["short_history"]:
                    short.append(row["ticker"])
        results.append(res)

    ok = [r for r in results if r["status"] == "ok"]
    alloc = PF.allocate(name, mcfg, ok, pf, cfg["ranking"]["min_score"], cfg["ranking"]["shortlist_size"])
    by_t = {r["ticker"]: r for r in results}
    holdings = PF.holdings_status(name, pf, by_t, cfg["strategy"]["min_rr"])
    shortlisted = {r["ticker"] for r in alloc["rows"]}
    green = [r["ticker"] for r in ok if r["flag"] == "green"]
    pink = [r["ticker"] for r in ok if r["flag"] == "pink"]
    green_failed = [r for r in ok if r["flag"] == "green" and r["ticker"] not in shortlisted]
    cap = cfg.get("capital", {})
    amount = cap.get(name)
    return {"cfg": mcfg, "alloc": alloc, "holdings": holdings, "green": green, "pink": pink,
            "green_failed": green_failed, "n_green": len(green), "n_pink": len(pink),
            "n_scanned": len(ok), "n_total": len(wl),
            "max_per_stock": (amount * cap.get("max_position_pct", 10) / 100) if amount else None,
            "coverage": {"ok": len(ok), "missing": missing + stale, "short_history": short, "too_short": too_short},
            "stocks": results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(ROOT / "config.yml"))
    ap.add_argument("--force", action="store_true", help="scan even if today is not the last day of a week / month / quarter")
    ap.add_argument("--asof", default=None, help="pretend today is this date (YYYY-MM-DD)")
    ap.add_argument("--portfolio", default=str(ROOT / "portfolio.csv"))
    args = ap.parse_args()

    cfg = yaml.safe_load(open(args.config, encoding="utf-8"))
    asof = pd.Timestamp(args.asof) if args.asof else pd.Timestamp(datetime.now(timezone.utc).date())
    any247 = any(m.get("calendar_247") for m in cfg["markets"].values())
    scan_day, why = D.is_scan_day(asof, any247)
    if not scan_day and cfg.get("scan_every_weekday", False) and asof.weekday() < 5:
        scan_day, why = True, ["daily"]            # refresh prices, flags and holdings after every close
    if not scan_day and not args.force:
        print(f"{asof.date()} is not the last weekday of a week, month or quarter: nothing to scan.")
        set_output("skipped", "true")
        return
    set_output("skipped", "false")
    names = {"daily": "daily update after the close (zones only change when a weekly, monthly or quarterly candle closes)", "247week": "first weekday after the Sunday close (crypto week)", "247month": "first weekday after the month close (crypto month)"}
    why_txt = ", ".join(names.get(w, f"last day of the {w}") for w in why) if why else "manual run"

    pf = PF.load_portfolio(args.portfolio)
    markets = {}
    for name, mcfg in cfg["markets"].items():
        print(f"Scanning {name} ...", flush=True)
        markets[name] = run_market(name, mcfg, cfg, pf, asof)
        m = markets[name]
        print(f"  {m['n_scanned']}/{m['n_total']} stocks with data, Green {m['n_green']}, Pink {m['n_pink']}, "
              f"shortlist {len(m['alloc']['rows'])}", flush=True)
    meta = {"asof": str(asof.date()), "why": why_txt, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")}
    R.render(markets, meta, str(ROOT / cfg["output_dir"]))
    print("Wrote", ROOT / cfg["output_dir"] / "index.html")


if __name__ == "__main__":
    main()
