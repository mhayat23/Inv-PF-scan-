import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from scanner import data as D, engine as E, patterns as P, portfolio as PF, zones as Z  # noqa: E402
from synth import candle, flat_bars, noise_bars, weekly_to_daily, zone_stock  # noqa: E402

CFG = yaml.safe_load(open(ROOT / "config.yml"))
p, hist = CFG["strategy"], CFG["history"]
END = "2026-12-18"


def weekly_df(bars):
    d = weekly_to_daily(bars, END)
    return D.to_tf(d, "W")


# ---------------------------------------------------------------- calendar logic
def test_scan_days():
    assert D.is_scan_day(pd.Timestamp("2026-12-18"))[0]            # Friday
    assert D.is_scan_day(pd.Timestamp("2026-12-31"))[1] == ["month", "quarter"]
    assert not D.is_scan_day(pd.Timestamp("2026-12-16"))[0]        # Wednesday, mid month
    assert not D.is_scan_day(pd.Timestamp("2026-12-19"))[0]        # Saturday
    assert D.is_scan_day(pd.Timestamp("2027-01-29"))[1] == ["week", "month"]  # last weekday of Jan 2027 is Friday


def test_unfinished_candle_is_dropped():
    bars = zone_stock(1)
    d = weekly_to_daily(bars, END)
    wed = d[d.index <= "2026-12-16"]                                # scan on Wednesday: week not finished
    W = D.completed(D.to_tf(wed, "W"), "W", wed.index[-1])
    assert W.index[-1] == pd.Timestamp("2026-12-11")
    M = D.completed(D.to_tf(d, "M"), "M", d.index[-1])
    assert M.index[-1] == pd.Timestamp("2026-11-30")                # December not finished on 18 Dec


# ---------------------------------------------------------------- zones
def test_controlling_weekly_zone_found():
    W = weekly_df(zone_stock(1))
    zs = Z.qualifying_demand(Z.detect_zones(W, "W", p), "W", None, p)
    assert any(z.controlling and z.strong and z.base_len == 3 for z in zs)


def test_weekly_zone_that_is_not_controlling_is_ignored():
    """Same halt and leg-out but the move never breaks the old swing high -> not controlling -> not used."""
    rng = np.random.default_rng(3)
    bars = noise_bars(70, 100, 2.5, rng)
    px = bars[-1][3]
    for _ in range(30):
        c = px - 1.0
        bars.append(candle(px, c, 0.4, 0.4)); px = c
    for _ in range(3):
        c = px + rng.uniform(-0.15, 0.15)
        bars.append(candle(px, c, 0.3, 0.3)); px = c
    bars.append(candle(px, px + 9.5, 0.2, 0.2, 2500))               # one strong candle, then stalls far below the swing high
    px += 9.5
    for _ in range(25):
        c = px + rng.uniform(-0.4, 0.4)
        bars.append(candle(px, c, 0.4, 0.4)); px = c
    W = weekly_df(bars)
    all_zones = Z.detect_zones(W, "W", p)
    assert any(z.kind == "demand" and not z.controlling for z in all_zones)
    assert not any(z.via for z in Z.qualifying_demand(all_zones, "W", None, p) if z.formed >= "2026-01-01")


def test_broken_zone_is_dropped():
    bars = zone_stock(1)
    bars += [candle(bars[-1][3], bars[-1][3] - 6, 0.2, 0.2), candle(bars[-1][3] - 6, bars[-1][3] - 8, 0.2, 0.2)]
    W = weekly_df(bars)
    zs = Z.qualifying_demand(Z.detect_zones(W, "W", p), "W", None, p)
    assert not any(z.formed == "2026-09-04" for z in zs)


# ---------------------------------------------------------------- engine, planted zone
def test_price_at_controlling_zone_is_green_with_a_valid_plan():
    daily = weekly_to_daily(zone_stock(1), END)
    r = E.analyse_stock(daily, p, hist)
    assert r["flag"] == "green"
    s = [x for x in r["signals"] if x["setup"] == "zone" and x["tf"] == "W"][0]
    assert s["stop"] < s["entry"] < s["t1"]
    assert abs(s["t1"] - (s["entry"] + 2 * (s["entry"] - s["stop"]))) < 1e-6
    assert s["rr"] is None or s["rr"] >= 2


def test_short_history_uses_weekly_zones_only():
    bars = zone_stock(1)[-80:]                                       # about 80 weeks = under 24 monthly candles
    daily = weekly_to_daily(bars, END)
    r = E.analyse_stock(daily, p, hist)
    assert r["short_history"] is True
    assert all(s["zone_tf"] == "W" for s in r["signals"] if s["zone"])
    assert all(s["lower_confidence"] for s in r["signals"])


def test_not_enough_data():
    r = E.analyse_stock(weekly_to_daily(zone_stock(1)[-40:], END), p, hist)
    assert r["status"] == "not enough data"


# ---------------------------------------------------------------- planning
def test_rr_needs_deeper_entry_or_rejects():
    plan, why = E.plan_trade(100, 95, [108], False, p, "limit")      # 8/5 = 1.6 -> deeper entry
    assert plan and plan["order"] == "deeper_limit" and plan["entry"] < 100 and plan["rr"] >= 2
    plan, why = E.plan_trade(100, 99.5, [100.8], False, p, "limit")  # supply almost on top of price
    assert plan is None and "room" in why


def test_risk_appetite_makes_entry_deeper():
    plan, _ = E.plan_trade(100, 80, [], False, p, "limit")          # 20% risk, max 12%
    assert plan["risk_pct"] <= p["max_risk_pct"] + 1e-6 and plan["order"] == "deeper_limit"


def test_lth_targets():
    plan, _ = E.plan_trade(100, 95, [], True, p, "limit")
    assert plan["mode"].startswith("at or near") and len(plan["targets"]) == 4
    assert abs(plan["targets"][-1] - 150) < 1e-6


# ---------------------------------------------------------------- patterns
def trendline_bars(break_volume=3000):
    bars = noise_bars(30, 70, 1.0, np.random.default_rng(5))
    pivots_at = {4: 100, 14: 94, 24: 88, 34: 82}
    line = lambda t: 100 - 0.6 * (t - 4)
    prev_c = 70.0
    for t in range(4, 39):
        d = min(abs(t - q) for q in pivots_at)
        if t in pivots_at:
            c = line(t) - 0.8
            bars.append((prev_c, line(t), min(prev_c, c) - 0.3, c, 1000))
        else:
            c = line(t) - 2 - 1.2 * min(d, 5)
            bars.append(candle(prev_c, c, 0.4, 0.4))
        prev_c = c
    c = line(39) + 2.0
    bars.append((prev_c, c + 0.2, prev_c - 0.3, c, break_volume))
    return bars


def test_trendline_breakout_detected():
    df = weekly_df(trendline_bars())
    t = P.find_trendline(df, p)
    assert t and t["broke"] and t["touches"] >= 3
    ok, why = P.breakout_candle_ok(df, p)
    assert ok, why


def test_trendline_breakout_needs_volume():
    df = weekly_df(trendline_bars(break_volume=500))
    ok, why = P.breakout_candle_ok(df, p)
    assert not ok and "volume" in why


def test_two_point_line_is_not_a_trendline():
    bars = noise_bars(30, 70, 1.0, np.random.default_rng(5))
    prev = 70.0
    for t in range(0, 20):
        c = 90 - 0.5 * t - 3 - (2 if t not in (3, 12) else 0)
        h = 90 - 0.5 * t if t in (3, 12) else c + 0.4
        bars.append((prev, h, min(prev, c) - 0.3, c, 1000)); prev = c
    bars.append((prev, 90, prev - 0.3, 89, 3000))
    t = P.find_trendline(weekly_df(bars), p)
    assert t is None or t["touches"] >= 3


def test_rectangle_breakout_detected():
    bars = noise_bars(30, 95, 1.0, np.random.default_rng(7))
    highs = {3, 9, 15}
    lows = {6, 12, 18}
    prev = 95.0
    for t in range(0, 21):
        if t in highs:
            c = 98.0; h = 100.0; l = 96.5
        elif t in lows:
            c = 92.5; h = 94.5; l = 90.0
        else:
            c = 95.0 + (1 if t % 2 else -1); h = c + 1.0; l = c - 1.0
        bars.append((prev, max(h, prev), min(l, prev), c, 1000)); prev = c
    bars.append((prev, 101.8, prev - 0.3, 101.5, 3000))
    r = P.find_rectangle(weekly_df(bars), "W", p)
    assert r and r["broke"] and r["touches"] >= 4


def test_bullish_engulf_rules():
    base = noise_bars(40, 100, 1.0, np.random.default_rng(2))
    good = base + [(104, 104.3, 100.4, 100.6, 1000), (100.5, 104.25, 100.2, 104.1, 1500)]
    df = weekly_df(good)
    assert P.bullish_engulf(df, len(df) - 1, p)
    long_wick = base + [(104, 104.3, 100.4, 100.6, 1000), (100.5, 106.5, 100.2, 104.1, 1500)]
    df2 = weekly_df(long_wick)
    assert P.bullish_engulf(df2, len(df2) - 1, p) is None          # upper wick above 20%
    weak = base + [(104, 104.3, 100.4, 100.6, 1000), (101.9, 103.2, 101.7, 103.0, 1500)]
    df3 = weekly_df(weak)
    assert P.bullish_engulf(df3, len(df3) - 1, p) is None          # covers under 70% of the red body


# ---------------------------------------------------------------- portfolio, sector caps, waiting list
def fake_stock(t, sector, score, order="limit"):
    return {"ticker": t, "name": t, "sector": sector, "short_history": False, "last_close": 10,
            "signals": [{"score": score, "order": order}]}


def pf(rows):
    return pd.DataFrame(rows, columns=["market", "ticker", "status", "entry", "stop", "date", "note"])


def test_sector_cap_and_waiting_list():
    cfg = {"slots": 10, "max_per_sector": 3}
    held = pf([["PSX", "LUCK", "open", "", "", "", ""], ["PSX", "FCCL", "open", "", "", "", ""],
               ["PSX", "DGKC", "pending", "", "", "", ""], ["PSX", "OLD", "closed", "", "", "", ""]])
    stocks = [fake_stock("LUCK", "Cement", 80), fake_stock("LUCK2", "x", 0)]
    stocks = [fake_stock("MLCF", "Cement", 90), fake_stock("OGDC", "Oil", 70), fake_stock("FCCL", "Cement", 60)]
    # holdings that are not in the scan still count for their sector through the watchlist sector map
    for t, s in (("LUCK", "Cement"), ("DGKC", "Cement")):
        stocks.append({"ticker": t, "name": t, "sector": s, "short_history": False, "last_close": 1, "signals": []})
    a = PF.allocate("PSX", cfg, stocks, held, 40, 12)
    by = {r["ticker"]: r for r in a["rows"]}
    assert "sector full" in by["MLCF"]["action"]                    # Cement already 3/3
    assert by["OGDC"]["action_kind"] == "buy"
    assert by["FCCL"]["action_kind"] == "held"
    assert a["used_before"] == 3


def test_closing_a_holding_frees_the_sector():
    cfg = {"slots": 10, "max_per_sector": 3}
    held = pf([["PSX", "LUCK", "open", "", "", "", ""], ["PSX", "FCCL", "open", "", "", "", ""],
               ["PSX", "DGKC", "closed", "", "", "", ""]])
    stocks = [fake_stock("MLCF", "Cement", 90)] + [
        {"ticker": t, "name": t, "sector": "Cement", "short_history": False, "last_close": 1, "signals": []}
        for t in ("LUCK", "FCCL", "DGKC")]
    a = PF.allocate("PSX", cfg, stocks, held, 40, 12)
    assert a["rows"][0]["action_kind"] == "buy"


def test_slots_full_and_uae_cap_of_two():
    cfg = {"slots": 6, "max_per_sector": 2}
    held = pf([["UAE", t, "open", "", "", "", ""] for t in ("EMAAR", "DIB")])
    stocks = [{"ticker": t, "name": t, "sector": s, "short_history": False, "last_close": 1, "signals": []}
              for t, s in (("EMAAR", "Real Estate"), ("DIB", "Banks"))]
    stocks += [fake_stock("EMAARDEV", "Real Estate", 80), fake_stock("UPP", "Real Estate", 75),
               fake_stock("DEWA", "Utilities", 70)]
    a = PF.allocate("UAE", cfg, stocks, held, 40, 12)
    by = {r["ticker"]: r["action_kind"] for r in a["rows"]}
    assert by == {"EMAARDEV": "buy", "UPP": "wait", "DEWA": "buy"}  # Real Estate 2/2 after EMAAR + EMAARDEV
    full = pf([["UAE", f"S{i}", "open", "", "", "", ""] for i in range(6)])
    a2 = PF.allocate("UAE", cfg, [fake_stock("DEWA", "Utilities", 70)], full, 40, 12)
    assert "slots are full" in a2["rows"][0]["action"]


def test_unknown_sector_shares_one_bucket():
    cfg = {"slots": 6, "max_per_sector": 2}
    stocks = [fake_stock("A", "", 90), fake_stock("B", "", 80), fake_stock("C", "", 70)]
    a = PF.allocate("UAE", cfg, stocks, pf([]), 40, 12)
    assert [r["action_kind"] for r in a["rows"]] == ["buy", "buy", "wait"]


# ---------------------------------------------------------------- lifetime low tag
def test_near_lifetime_low_tag():
    r = E.analyse_stock(weekly_to_daily(zone_stock(1), END), p, hist)
    assert r["near_atl"] is True and 0 <= r["atl_dist_pct"] <= 10
    rising = [candle(50 + i, 51 + i, 0.3, 0.3) for i in range(130)]
    r2 = E.analyse_stock(weekly_to_daily(rising, END), p, hist)
    assert r2["near_atl"] is False and r2["atl_dist_pct"] > 100


def test_tag_travels_to_the_shortlist_row():
    s = fake_stock("HUBC", "Power", 80)
    s.update({"near_atl": True, "atl_dist_pct": 4.0})
    a = PF.allocate("PSX", {"slots": 10, "max_per_sector": 3}, [s], pf([]), 40, 12)
    assert a["rows"][0]["near_atl"] is True and a["rows"][0]["atl_dist_pct"] == 4.0


def test_since_listing_line_only_for_short_history(tmp_path):
    import importlib
    R = importlib.import_module("scanner.report")
    import inspect
    src = inspect.getsource(R)
    assert "since listing (under 24 months)" in src
    assert 'r.get("short_history")' in src
    s_short = fake_stock("ILP", "Textile", 80)
    s_short.update({"near_atl": True, "atl_dist_pct": 9.0, "short_history": True})
    a = PF.allocate("PSX", {"slots": 10, "max_per_sector": 3}, [s_short], pf([]), 40, 12)
    assert a["rows"][0]["short_history"] is True and a["rows"][0]["near_atl"] is True


def test_direct_zone_entry_needs_a_fresh_zone_but_engulf_and_breakout_do_not():
    daily = weekly_to_daily(zone_stock(1), END)
    # the synthetic zone is fresh, so the default rule (0 tests allowed) keeps the zone entry
    r = E.analyse_stock(daily, p, hist)
    assert any(x["setup"] == "zone" for x in r["signals"])
    # a rule that no zone can pass (-1) removes the direct zone entry, keeps the stock green, and says why
    strict = dict(p, zone_entry_max_tests=-1)
    r2 = E.analyse_stock(daily, strict, hist)
    assert not any(x["setup"] == "zone" for x in r2["signals"])
    assert r2["flag"] == "green"
    assert any("tested before" in x["reason"] for x in r2["rejected"])


def test_us_watchlist_and_market_settings():
    import yaml as _y
    wl = D.load_watchlist(Path(__file__).resolve().parent.parent / "data" / "watchlist_us.csv")
    assert len(wl) == 50 and wl["ticker"].is_unique
    assert (wl["yahoo"] == wl["ticker"]).all()                 # plain Yahoo symbols
    assert (wl["sector"].str.strip() != "").all()
    assert set(wl["note"]) == {"Shariah", "Non-Shariah"}          # his own final list: 26 Shariah, the rest Non-Shariah
    # the quarterly refresh may flip labels, so only the structure is fixed here
    assert (wl.set_index("ticker")["note"][["UNH", "RTX", "V", "MA", "IREN"]] == "Non-Shariah").all()
    cfg = _y.safe_load(open(Path(__file__).resolve().parent.parent / "config.yml", encoding="utf-8"))
    us = cfg["markets"]["US"]
    assert us["slots"] == 6 and us["max_per_sector"] == 2 and us["currency"] == "USD"


def test_note_travels_to_the_shortlist_row():
    s = fake_stock("PLTR", "Software", 80)
    s["note"] = "Shariah: likely OK"
    a = PF.allocate("US", {"slots": 6, "max_per_sector": 2}, [s], pf([]), 40, 12)
    assert a["rows"][0]["note"] == "Shariah: likely OK"


# ---------------------------------------------------------------- crypto and commodities tab (24/7 market)
def test_crypto_market_settings_and_watchlist():
    wl = D.load_watchlist(ROOT / "data" / "watchlist_crypto.csv")
    assert list(wl["ticker"]) == ["BTCUSD", "ETHUSD", "BNBUSD", "SOLUSD", "NEARUSD",
                                  "GOLD", "SILVER", "WTI"]
    assert wl["yahoo"].is_unique and (wl["sector"].str.strip() != "").all()
    c = CFG["markets"]["CRYPTO"]
    assert c["slots"] == 3 and c["calendar_247"] is True and c["currency"] == "USD"


def test_247_week_closes_on_sunday_and_month_on_its_real_last_day():
    idx = pd.date_range("2026-11-02", "2026-12-20", freq="D")        # Mon 2 Nov .. Sun 20 Dec, includes weekends
    d = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.5, "volume": 1.0}, index=idx)
    Wk = D.to_tf(d, "W", True)
    assert Wk.index[-1] == pd.Timestamp("2026-12-20") and Wk.index[-1].weekday() == 6
    # Sunday 20 Dec is in: week finished; on Friday 18 Dec it was not
    assert D.completed(Wk, "W", pd.Timestamp("2026-12-20"), True).index[-1] == pd.Timestamp("2026-12-20")
    fri = d[d.index <= "2026-12-18"]
    assert D.completed(D.to_tf(fri, "W", True), "W", fri.index[-1], True).index[-1] == pd.Timestamp("2026-12-13")
    # November really ends on Monday 30 Nov, so on Friday 27 Nov it is not finished yet
    nov = d[d.index <= "2026-11-27"]
    assert D.completed(D.to_tf(nov, "M", True), "M", nov.index[-1], True).empty
    # for a stock market, last weekday logic stays as before (Fri 29 May 2026 closes May even though May 31 is Sunday)
    may = pd.date_range("2026-04-01", "2026-05-29", freq="B")
    dm = pd.DataFrame({"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 1.0}, index=may)
    assert D.completed(D.to_tf(dm, "M"), "M", dm.index[-1]).index[-1] == pd.Timestamp("2026-05-31")


def test_247_scan_days_add_monday_and_first_weekday_of_month():
    assert D.is_scan_day(pd.Timestamp("2026-12-21"), True)[1] == ["247week"]       # Monday
    assert not D.is_scan_day(pd.Timestamp("2026-12-21"))[0]                         # without a 24/7 market: no scan
    assert D.is_scan_day(pd.Timestamp("2027-02-01"), True)[1] == ["247week", "247month"]  # Monday 1 Feb
    assert D.is_scan_day(pd.Timestamp("2026-12-01"), True)[1] == ["247month"]        # Tuesday 1 Dec
    assert D.is_scan_day(pd.Timestamp("2026-10-01"), True)[1] == ["247month"]        # Thursday
    assert D.is_scan_day(pd.Timestamp("2027-03-01"), True)[1] == ["247week", "247month"]
    assert D.is_scan_day(pd.Timestamp("2027-05-03"), True)[1] == ["247week", "247month"]  # 1 May is Saturday


def test_247_market_ignores_todays_unfinished_daily_candle():
    bars = zone_stock(1)
    d = weekly_to_daily(bars, END)
    today = d.index[-1] + pd.Timedelta(days=1)
    spike = d.iloc[[-1]].copy()
    spike.index = [today]
    spike[["open", "high", "low", "close"]] = 1e-3                  # absurd partial candle dated "today"
    d2 = pd.concat([d, spike])
    r = E.analyse_stock(d2, p, hist, True, today)
    assert r["last_date"] == str(d.index[-1].date())
    assert r["last_close"] == round(float(d["close"].iloc[-1]), 4)


def test_crypto_tab_has_its_own_risk_setting():
    own = {**CFG["strategy"], **(CFG["markets"]["CRYPTO"].get("strategy") or {})}
    assert own["max_risk_pct"] == 25.0 and CFG["strategy"]["max_risk_pct"] == 12.0
    # a zone with 20% risk to the stop: the shared 12% plans a deeper entry, the crypto 25% takes it as it is
    shared, _ = E.plan_trade(100, 80, [], False, CFG["strategy"], "limit")
    crypto, _ = E.plan_trade(100, 80, [], False, own, "limit")
    assert shared["entry"] > 80 and shared["entry"] < 100 and round(shared["entry"], 2) == round(80 / 0.88, 2)
    assert crypto["entry"] == 100


def test_uae_watchlist_is_all_shariah():
    wl = D.load_watchlist(ROOT / "data" / "watchlist_uae.csv")
    assert len(wl) == 30 and (wl["note"] == "Shariah").all()


# ---------------------------------------------------------------- quarterly Shariah refresh
from scanner import shariah as SH


def _m(cap=1000.0, debt=100.0, cash=100.0, rev=500.0, interest=5.0):
    return {"market_cap": cap, "debt": debt, "cash": cash, "revenue": rev, "interest_income": interest}


def test_shariah_screen_rules():
    assert SH.screen(_m(), "yes")[0] == "Shariah"
    assert SH.screen(_m(debt=300.0), "yes")[0] == "Non-Shariah"          # 30 % of market cap fails
    assert SH.screen(_m(debt=299.0), "yes")[0] == "Shariah"
    assert SH.screen(_m(cash=400.0), "yes")[0] == "Non-Shariah"
    assert SH.screen(_m(interest=25.0), "yes")[0] == "Non-Shariah"       # 5 % of revenue fails
    assert SH.screen(_m(), "no")[0] == "Non-Shariah"                     # business not permissible
    assert SH.screen(_m(), "manual")[0] is None                          # never touched
    assert SH.screen({"market_cap": 1000.0}, "yes")[0] is None           # missing numbers: keep the label
    assert SH.screen(_m(interest=None), "yes")[0] is None                # cannot confirm the 5 % screen
    assert SH.screen(_m(debt=900.0, interest=None), "yes")[0] == "Non-Shariah"   # a clear fail still counts


def test_shariah_refresh_changes_only_what_is_clear_and_logs_it(tmp_path):
    csv, log = tmp_path / "w.csv", tmp_path / "log.csv"
    pd.DataFrame([
        dict(ticker="AAA", yahoo="AAA", note="Shariah", business="yes"),          # now fails on debt -> flips
        dict(ticker="BBB", yahoo="BBB", note="Non-Shariah", business="yes"),      # now passes -> flips
        dict(ticker="CCC", yahoo="CCC", note="Shariah", business="yes"),          # Yahoo has nothing -> kept
        dict(ticker="DDD", yahoo="DDD", note="Non-Shariah", business="manual"),   # hand set -> kept
        dict(ticker="EEE", yahoo="EEE", note="Shariah", business="no"),           # business no -> Non
        dict(ticker="FFF", yahoo="FFF", note="Shariah", business="yes"),          # Yahoo call crashes -> kept
    ]).to_csv(csv, index=False)
    data = {"AAA": _m(debt=500.0), "BBB": _m(), "CCC": {}, "DDD": _m(), "EEE": _m()}

    def fake(sym):
        if sym == "FFF":
            raise RuntimeError("boom")
        return data[sym]
    ch = SH.refresh(csv, log, fake, "2027-02-20")
    assert {c["ticker"]: c["new"] for c in ch} == {"AAA": "Non-Shariah", "BBB": "Shariah", "EEE": "Non-Shariah"}
    out = pd.read_csv(csv, dtype=str, keep_default_na=False).set_index("ticker")["note"].to_dict()
    assert out == {"AAA": "Non-Shariah", "BBB": "Shariah", "CCC": "Shariah", "DDD": "Non-Shariah",
                   "EEE": "Non-Shariah", "FFF": "Shariah"}
    lg = pd.read_csv(log, dtype=str, keep_default_na=False)
    assert list(lg["ticker"]) == ["AAA", "BBB", "EEE"] and (lg["date"] == "2027-02-20").all()
    assert SH.refresh(csv, log, fake, "2027-02-21") == []                # second run: nothing new


def test_us_watchlist_has_business_column_and_final_shariah_list():
    wl = D.load_watchlist(ROOT / "data" / "watchlist_us.csv").set_index("ticker")
    assert set(wl["business"]) == {"yes", "no", "manual"} and len(wl) == 50
    assert set(wl["note"]) <= {"Shariah", "Non-Shariah"}
    assert wl.loc[["UNH", "RTX"], "business"].eq("no").all()


def test_scan_every_weekday_setting_is_on_and_daily_reason_is_known():
    assert CFG["scan_every_weekday"] is True
    assert not D.is_scan_day(pd.Timestamp("2026-12-29"))[0]           # a Tuesday is not a period end ...
    src = (ROOT / "scanner" / "run.py").read_text(encoding="utf-8")
    assert 'scan_every_weekday' in src and '"daily"' in src            # ... but the setting turns it into a daily update
