"""Price data: download, cache-free loading, resampling and 'is this candle finished?' logic."""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pandas as pd

OHLCV = ["open", "high", "low", "close", "volume"]
RULES = {"W": "W-FRI", "M": "ME", "Q": "QE"}
RULES_247 = {"W": "W-SUN", "M": "ME", "Q": "QE"}   # markets that trade 7 days a week: the week closes on Sunday


def load_watchlist(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df["weight"] = pd.to_numeric(df["weight"], errors="coerce")
    for col in ("sector", "yahoo", "name", "tier", "note"):
        if col not in df.columns:
            df[col] = ""
    df["ticker"] = df["ticker"].str.strip().str.upper()
    return df


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=str.lower)
    df = df[OHLCV].copy()
    idx = pd.to_datetime(df.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    df.index = idx.normalize()
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.replace([np.inf, -np.inf], np.nan).dropna(subset=["open", "high", "low", "close"])
    df = df[(df[["open", "high", "low", "close"]] > 0).all(axis=1)]
    df["volume"] = df["volume"].fillna(0)
    return df


def fetch_yfinance(symbols: list[str], retries: int = 2, pause: float = 0.35):
    import yfinance as yf

    out, missing = {}, []
    for s in symbols:
        df = None
        for attempt in range(retries + 1):
            try:
                df = yf.Ticker(s).history(period="max", interval="1d", auto_adjust=True, actions=False)
                if df is not None and len(df) > 0:
                    break
            except Exception:
                df = None
            time.sleep(pause * (attempt + 1))
        if df is None or len(df) < 30:
            missing.append(s)
        else:
            out[s] = _clean(df)
        time.sleep(pause)
    return out, missing


def fetch_csv_dir(symbols: list[str], folder: str | Path):
    out, missing = {}, []
    folder = Path(folder)
    for s in symbols:
        f = folder / f"{s}.csv"
        if not f.exists():
            missing.append(s)
            continue
        df = pd.read_csv(f, index_col=0, parse_dates=True)
        out[s] = _clean(df)
    return out, missing


def fetch(symbols: list[str], provider: str, manual_dir: str):
    if provider == "csv_dir":
        return fetch_csv_dir(symbols, manual_dir)
    return fetch_yfinance(symbols)


def to_tf(daily: pd.DataFrame, tf: str, calendar: bool = False) -> pd.DataFrame:
    if tf == "D":
        return daily.copy()
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    return daily.resample((RULES_247 if calendar else RULES)[tf]).agg(agg).dropna(subset=["open", "close"])


def last_bday_on_or_before(ts: pd.Timestamp) -> pd.Timestamp:
    ts = pd.Timestamp(ts)
    while ts.weekday() >= 5:
        ts -= pd.Timedelta(days=1)
    return ts


def completed(tf_df: pd.DataFrame, tf: str, last_daily: pd.Timestamp, calendar: bool = False) -> pd.DataFrame:
    """Drop the newest Weekly / Monthly / 3-Month candle unless that period has really finished.

    A period is finished when the last daily bar we have is on or after the period's last weekday
    (Friday for weeks, the last weekday of the month / quarter). A scan run after the close on that
    day therefore sees the finished candle."""
    if tf == "D" or tf_df.empty:
        return tf_df
    end = tf_df.index[-1]
    # 24/7 markets: a period is only finished when its real last calendar day (Sunday, month end, quarter end) is in
    if last_daily >= (end if calendar else last_bday_on_or_before(end)):
        return tf_df
    return tf_df.iloc[:-1]


def is_scan_day(today: pd.Timestamp, calendar: bool = False) -> tuple[bool, list[str]]:
    """True on the last weekday of the week, month or quarter.

    With calendar=True (a 24/7 market such as crypto is configured) it is also true on the first weekday after a
    Sunday / month-end / quarter-end close, because that is when those candles are finished."""
    today = pd.Timestamp(today).normalize()
    reasons = []
    if today.weekday() >= 5:
        return False, reasons
    if calendar:
        if today.weekday() == 0:
            reasons.append("247week")
        first = today.replace(day=1)
        while first.weekday() >= 5:
            first += pd.Timedelta(days=1)
        if today == first:
            reasons.append("247month")
    if today.weekday() == 4:
        reasons.append("week")
    month_end = today + pd.offsets.MonthEnd(0)
    if last_bday_on_or_before(month_end) == today:
        reasons.append("month")
        if today.month in (3, 6, 9, 12):
            reasons.append("quarter")
    return bool(reasons), reasons
