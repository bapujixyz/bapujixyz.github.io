#!/usr/bin/env python3
"""Bitcoin fast/slow models rebuilt from Jordi Visser's 30 Dec 2026 video.

This is NOT Visser's proprietary tool. Every undisclosed parameter is a
labeled [DEFAULT]. Readings and backtests will not match his numbers.

Decision clock [DEFAULT]: 16:00 America/New_York, using the close of the
Bitstamp 1h bar that ends at that time.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
ET = ZoneInfo("America/New_York")
UA = {"User-Agent": "Mozilla/5.0 (compatible; CARM-rebuild/1.0)"}

CUTOFF = 1.50
COST = 0.0015
TARGET_VOL = 0.40
DONCHIAN_ENTRY = 55
DONCHIAN_EXIT = 20
VOL_LOOKBACK = 20
MINING_LOOKBACK = 30
SHORT_MA = 20
FOUR_H_BARS = 30
BACKTEST_START = "2014-02-01"
FIVE_Y_START = "2021-12-28"
FIVE_Y_END = "2026-12-28"
VARIANT_END = "2026-12-24"

BTC_DEFAULTS = [
    "Bitcoin decision price [DEFAULT]: close of the Bitstamp BTC/USD 1h bar that ends at 16:00 America/New_York. Bitstamp daily bars are not used because they close at 00:00 UTC.",
    "Bitcoin daily volume [DEFAULT]: sum of Bitstamp 1h volume over the 24 hours ending at 16:00 New York, so volume days line up with the 4 p.m. price.",
    "Four-hour bars [DEFAULT]: built from Bitstamp 1h bars, ending at 16:00, 12:00, 08:00, 04:00 and 00:00 New York.",
    "Hash-rate alignment [DEFAULT]: for a 16:00 New York decision on day D, use mempool.space points dated before D (the last full UTC day).",
    "Weekend CARM counts [DEFAULT]: Bitcoin trades on weekends; those days carry the last US session's Risk-off counts and regime label.",
    "Slow-model CARM timing [DEFAULT]: session D uses CARM labels through session D's close. The noon run marks Bitcoin models provisional and keeps the official position at the last completed 16:00 decision.",
    "Price-breakout vote and slow price trend [DEFAULT]: 55/20 Donchian state on Bitstamp 4 p.m. New York closes. On if today's close beats all 55 previous closes; off if it falls below the lowest of the previous 20; keep the old state on a tie. Starts off.",
    "Buying-pressure / slow volume signal [DEFAULT]: 1 if the sum of volume on up days over the last 20 Bitcoin days is greater than the sum of volume on down days, else 0. An up day is a 4 p.m. price above the prior day's.",
    "Four-hour trend vote [DEFAULT]: raw = clip(0.5 + z/2, 0, 1) with z = (last 4h close − SMA of the last 30 4h closes) / std of those 30 closes; vote = raw × clip(median 4h-return volatility over the trailing 365 days / current 30-bar 4h-return volatility, 0, 1).",
    "Fast maximum position [DEFAULT]: clip(0.40 / realized_vol, 0, 1), realized_vol = annualized std of the last 30 daily 4 p.m. log returns × sqrt(365). Displayed target rounded to the nearest 5%; the traded target uses the unrounded size. Resize at each daily decision.",
    "Slow mining signal [DEFAULT]: 30-day mean mempool.space hash rate above its value 30 days earlier.",
    "Slow opening size [DEFAULT]: clip(0.40 / 30-day realized vol, 0, 1), fixed until exit. Re-entry after a sale needs the entry condition again; a still-on breakout counts.",
    "Slow short-term average [DEFAULT]: 20-day simple average of the Bitstamp 4 p.m. New York price. CARM exit = Risk-off sessions in the last 20 US sessions ≥ 12 AND Bitcoin at or below that average.",
    "Recovery watch [DEFAULT]: turns on when 32-of-40 first becomes true. While it is on and the model is in cash, re-entry still needs the normal buy signal. Watch turns off at the first Risk-on session after it started, or when the model re-enters. No stricter re-entry gate.",
    "Backtest fills [DEFAULT]: a signal at 16:00 New York on day D earns the Bitcoin return from 16:00 D to 16:00 D+1. Cost = 0.15% × |new weight − old weight|. Cash earns 0%. Sharpe uses daily excess return vs 0, annualized with 365.",
    "Combined models [DEFAULT]: 'favor Bitcoin' means target > 0. Open only when both favor on the same day. Under wait-for-agreement, hold the current coins while at least one favors; sell only when both targets are 0. When both favor, BTC-1.0 sets the size.",
    "Credit-exercise ties [DEFAULT]: strict inequalities. After a credit exit, wait for a new breakout (the 55-day state must turn off and on again). Credit is checked on US sessions; weekends carry the last US reading.",
    "Bitcoin returns by CARM reading [DEFAULT]: turn to Risk-on/Risk-off = a labeled session whose previous labeled session was different. Washout = first session the 32-of-40 condition becomes true. First Risk-on after a washout = first Risk-on after that start and before the next washout. Returns use Bitstamp 4 p.m. prices over 63 and 126 US trading sessions; only complete windows count.",
    "Bitcoin price fallback [DEFAULT]: if Bitstamp 1h fails, use Coinbase Exchange BTC-USD 1h candles; Yahoo BTC-USD 1h is a last resort for recent days only. The source used is recorded.",
]

VISSER_RETURNS = {
    "Turn to Risk-off": {"median_3m": 4.1, "higher_3m": "76 of 141", "median_6m": 26.8, "higher_6m": "87 of 138"},
    "Turn to Risk-on": {"median_3m": 12.6, "higher_3m": "107 of 182", "median_6m": 32.2, "higher_6m": "109 of 172"},
    "Washout": {"median_3m": 11.7, "higher_3m": "6 of 7", "median_6m": 29.9, "higher_6m": "7 of 7"},
    "First Risk-on after a washout": {"median_3m": 22.7, "higher_3m": "5 of 7", "median_6m": 32.4, "higher_6m": "7 of 7"},
}

VISSER_VARIANTS = [
    {"name": "Bitcoin signals alone (no CARM)", "visser_annual_pct": 70.7, "key": "slow_no_carm"},
    {"name": "Out on any Risk-off day", "visser_annual_pct": 46.5, "key": "any_risk_off"},
    {"name": "Smaller size in stress", "visser_annual_pct": 63.0, "key": None},
    {"name": "Half position in stress", "visser_annual_pct": 71.1, "key": None},
    {"name": "Severe stress exit (32 of 40)", "visser_annual_pct": 75.0, "key": "severe_stress"},
    {"name": "Early exit with stricter re-entry", "visser_annual_pct": 76.2, "key": None},
    {"name": "Early exit (wait for persistent stress)", "visser_annual_pct": 77.2, "key": "slow"},
]

VISSER_FIVE_YEAR = {
    "btc": {"total_return_pct": 1.7, "annual_return_pct": 0.3, "annual_vol_pct": 52.0, "sharpe": 0.27, "max_drawdown_pct": -67.1, "ending_value": 101721},
    "fast": {"total_return_pct": 151.2, "annual_return_pct": 20.2, "annual_vol_pct": 24.7, "sharpe": 0.87, "max_drawdown_pct": -29.9, "ending_value": 251206, "entries": 72},
    "slow": {"total_return_pct": 321.5, "annual_return_pct": 33.3, "annual_vol_pct": 28.9, "sharpe": 1.14, "max_drawdown_pct": -23.3, "ending_value": 421466, "entries": 14, "avg_allocation_pct": 38.5},
    "agreement": {"annual_return_pct": 22.2, "max_drawdown_pct": -25.3, "sharpe": 0.89, "entries": 11},
    "filter_entries_only": {"annual_return_pct": 16.7, "max_drawdown_pct": -23.4, "sharpe": 0.82, "entries": 34},
    "either_can_exit": {"annual_return_pct": 16.0, "max_drawdown_pct": -23.9, "sharpe": 0.79, "entries": 36},
}

VISSER_FULL = {
    "fast": {"annual_return_pct": 51.2, "max_drawdown_pct": -35.3, "sharpe": 1.55, "orders": 470, "entries": 185},
    "slow": {"annual_return_pct": 77.1, "max_drawdown_pct": -36.5, "sharpe": 1.64, "orders": 74, "round_trips": 37, "buys": 37, "ordinary_exits": 23, "carm_exits": 14, "median_hold_days": 27, "winners_after_costs": "19 of 37"},
    "agreement": {"annual_return_pct": 56.6, "max_drawdown_pct": -30.8, "sharpe": 1.65, "orders": 163, "entries": 28},
    "buy_hold": {"annual_return_pct": 37.2, "max_drawdown_pct": -83.4, "sharpe": 0.81, "orders": 1},
}

VISSER_COSTS = {
    "fast": {"0.00": 56.5, "0.15": 51.2, "0.30": 46.0, "0.50": 39.5},
    "agreement": {"0.00": 57.7, "0.15": 56.6, "0.30": 55.5, "0.50": 54.1},
}

VISSER_CARM_HELP = [
    {"first_carm_exit": "2015-08-01", "ends": "2015-08-21", "early_exits": 2, "with_carm": -2.01, "without_carm": -16.28, "diff": 14.28},
    {"first_carm_exit": "2015-12-26", "ends": "2016-01-27", "early_exits": 3, "with_carm": -3.02, "without_carm": -6.85, "diff": 3.82},
    {"first_carm_exit": "2016-07-07", "ends": "2016-08-03", "early_exits": 1, "with_carm": -0.15, "without_carm": -8.88, "diff": 8.73},
    {"first_carm_exit": "2019-06-04", "ends": "2019-08-08", "early_exits": 1, "with_carm": 19.31, "without_carm": 54.60, "diff": -35.29},
    {"first_carm_exit": "2020-02-17", "ends": "2020-03-13", "early_exits": 4, "with_carm": -8.26, "without_carm": -29.64, "diff": 21.38},
    {"first_carm_exit": "2023-04-20", "ends": "2023-06-16", "early_exits": 2, "with_carm": -0.11, "without_carm": -9.58, "diff": 9.47},
    {"first_carm_exit": "2026-11-03", "ends": "2026-11-13", "early_exits": 1, "with_carm": -0.15, "without_carm": -8.39, "diff": 8.24},
]

NOT_IMPLEMENTABLE = [
    "CARM sizing help: Visser said CARM has helped with sizing, but no sizing rule was disclosed.",
    "Exact proprietary vote formulas and parameters: not disclosed; this page uses labeled [DEFAULT] fill-ins.",
    "Daily email and Twilio alerts: a static site cannot send them; the signal card shows the same readings.",
    "Visser Labs Tokenized Index / crypto conditions (3 of 8, five-indicator breakout test): constituents and conditions were not shown.",
]


def native(x):
    if isinstance(x, dict):
        return {k: native(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [native(v) for v in x]
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating,)):
        return None if not np.isfinite(x) else float(x)
    try:
        if pd.isna(x):
            return None
    except Exception:
        pass
    return x


def r2(x, n=2):
    if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))):
        return None
    try:
        if pd.isna(x):
            return None
    except Exception:
        pass
    return round(float(x), n)


def _http_json(url, timeout=60, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last = e
            time.sleep(0.6 * (attempt + 1))
    raise RuntimeError(f"GET failed {url}: {last}")


def _cache_path(name):
    os.makedirs(DATA, exist_ok=True)
    return os.path.join(DATA, name)


def fetch_bitstamp_1h(start="2013-01-01"):
    """Page Bitstamp public 1h OHLC. Returns DataFrame indexed by UTC bar start."""
    cache = _cache_path("bitstamp_btcusd_1h.csv")
    have = None
    if os.path.exists(cache):
        have = pd.read_csv(cache, parse_dates=["ts"])
        have["ts"] = pd.to_datetime(have["ts"], utc=True)
    start_ts = int(pd.Timestamp(start, tz="UTC").timestamp())
    if have is not None and len(have):
        first = have["ts"].min()
        if first > pd.Timestamp("2014-01-02", tz="UTC"):
            # Incomplete cache from a tail-only fetch; rebuild from the start date.
            have = None
        else:
            start_ts = int(have["ts"].max().timestamp())
    end_ts = int(datetime.now(timezone.utc).timestamp()) + 3600
    rows = []
    cursor = start_ts
    pages = 0
    # Bitstamp returns the last `limit` bars inside [start, end]. Page forward
    # with a 1000-hour window so each call returns the next slice, not the tail.
    while cursor < end_ts and pages < 250:
        window_end = min(cursor + 1000 * 3600, end_ts)
        url = (
            "https://www.bitstamp.net/api/v2/ohlc/btcusd/"
            f"?step=3600&limit=1000&start={cursor}&end={window_end}"
        )
        payload = _http_json(url)
        ohlc = (payload.get("data") or {}).get("ohlc") or []
        pages += 1
        if not ohlc:
            cursor = window_end
            continue
        for bar in ohlc:
            rows.append({
                "ts": pd.to_datetime(int(bar["timestamp"]), unit="s", utc=True),
                "open": float(bar["open"]),
                "high": float(bar["high"]),
                "low": float(bar["low"]),
                "close": float(bar["close"]),
                "volume": float(bar["volume"]),
            })
        last = int(ohlc[-1]["timestamp"])
        nxt = last + 3600
        if nxt <= cursor:
            break
        cursor = nxt
        time.sleep(0.04)
    print(f"Bitstamp 1h pages fetched this run: {pages}")
    fresh = pd.DataFrame(rows)
    if have is not None and len(have):
        df = pd.concat([have, fresh], ignore_index=True) if len(fresh) else have
    else:
        df = fresh
    if df is None or len(df) == 0:
        raise RuntimeError("Bitstamp 1h history empty")
    df = df.drop_duplicates("ts").sort_values("ts")
    df.to_csv(cache, index=False)
    df = df.set_index("ts")
    return df, "Bitstamp BTC/USD 1h"


def fetch_coinbase_1h(start="2015-01-01"):
    cache = _cache_path("coinbase_btcusd_1h.csv")
    start_dt = pd.Timestamp(start, tz="UTC")
    end_dt = pd.Timestamp(datetime.now(timezone.utc))
    rows = []
    cursor = start_dt
    while cursor < end_dt:
        nxt = min(cursor + pd.Timedelta(hours=300), end_dt)
        url = (
            "https://api.exchange.coinbase.com/products/BTC-USD/candles"
            f"?granularity=3600&start={cursor.isoformat()}&end={nxt.isoformat()}"
        )
        payload = _http_json(url)
        if not payload:
            cursor = nxt
            continue
        for bar in payload:
            rows.append({
                "ts": pd.to_datetime(int(bar[0]), unit="s", utc=True),
                "low": float(bar[1]),
                "high": float(bar[2]),
                "open": float(bar[3]),
                "close": float(bar[4]),
                "volume": float(bar[5]),
            })
        cursor = nxt
        time.sleep(0.12)
    df = pd.DataFrame(rows)
    if len(df) == 0:
        raise RuntimeError("Coinbase 1h history empty")
    df = df.drop_duplicates("ts").sort_values("ts")
    df.to_csv(cache, index=False)
    return df.set_index("ts"), "Coinbase Exchange BTC-USD 1h (Bitstamp fallback)"


def fetch_yahoo_1h():
    import yfinance as yf
    d = yf.download("BTC-USD", period="60d", interval="1h", auto_adjust=False, progress=False, threads=False)
    if d is None or len(d) == 0:
        raise RuntimeError("Yahoo BTC-USD 1h empty")
    if isinstance(d.columns, pd.MultiIndex):
        d.columns = d.columns.get_level_values(0)
    d = d.rename(columns=str.lower)
    idx = pd.to_datetime(d.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    else:
        idx = idx.tz_convert("UTC")
    out = pd.DataFrame({
        "open": d["open"].astype(float).values,
        "high": d["high"].astype(float).values,
        "low": d["low"].astype(float).values,
        "close": d["close"].astype(float).values,
        "volume": d["volume"].astype(float).values,
    }, index=idx)
    out.index.name = "ts"
    return out, "Yahoo BTC-USD 1h (recent fallback only)"


def fetch_hourly():
    errors = []
    try:
        return fetch_bitstamp_1h()
    except Exception as e:
        errors.append(f"Bitstamp: {e}")
    try:
        df, src = fetch_coinbase_1h()
        return df, src + "; " + "; ".join(errors)
    except Exception as e:
        errors.append(f"Coinbase: {e}")
    df, src = fetch_yahoo_1h()
    return df, src + "; " + "; ".join(errors)


def fetch_hashrate():
    cache = _cache_path("mempool_hashrate.json")
    try:
        payload = _http_json("https://mempool.space/api/v1/mining/hashrate/all", timeout=90)
        json.dump(payload, open(cache, "w"))
    except Exception:
        if not os.path.exists(cache):
            raise
        payload = json.load(open(cache))
    rows = payload.get("hashrates") or []
    if not rows:
        raise RuntimeError("mempool.space hashrate empty")
    idx = [pd.Timestamp(int(x["timestamp"]), unit="s", tz="UTC").tz_convert(None).normalize() for x in rows]
    s = pd.Series([float(x["avgHashrate"]) for x in rows], index=idx)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    s = s[s > 0]
    return s


def hourly_to_4pm(hourly):
    """Build 4 p.m. New York price and 24h volume ending at that time."""
    h = hourly.copy()
    if h.index.tz is None:
        h.index = h.index.tz_localize("UTC")
    end_et = (h.index + pd.Timedelta(hours=1)).tz_convert(ET)
    h = h.assign(end_et=end_et)
    four = h[(h["end_et"].dt.hour == 16) & (h["end_et"].dt.minute == 0)]
    px = pd.Series(four["close"].values, index=pd.to_datetime(four["end_et"].dt.date))
    px = px[~px.index.duplicated(keep="last")].sort_index()
    vol = {}
    # 24h volume ending at 16:00 NY: bars whose end is in (prev 16:00, this 16:00]
    ends = h["end_et"]
    for day, close_px in px.items():
        end = pd.Timestamp(day).tz_localize(ET) + pd.Timedelta(hours=16)
        start = end - pd.Timedelta(hours=24)
        mask = (ends > start) & (ends <= end)
        vol[pd.Timestamp(day)] = float(h.loc[mask, "volume"].sum()) if mask.any() else np.nan
    volume = pd.Series(vol).sort_index()
    return px.astype(float), volume.astype(float)


def build_4h(hourly):
    h = hourly.copy()
    if h.index.tz is None:
        h.index = h.index.tz_localize("UTC")
    end_et = (h.index + pd.Timedelta(hours=1)).tz_convert(ET)
    h = h.assign(end_et=end_et, date=end_et.date, hour=end_et.hour)
    # A 4h bar ending at H uses 1h bars ending at H-3, H-2, H-1, H.
    closes = []
    index = []
    targets = {0, 4, 8, 12, 16, 20}
    by_end = h.set_index("end_et")["close"]
    by_end = by_end[~by_end.index.duplicated(keep="last")].sort_index()
    for end, _ in by_end.items():
        if end.minute != 0 or end.hour not in targets:
            continue
        window = [end - pd.Timedelta(hours=k) for k in (3, 2, 1, 0)]
        if all(t in by_end.index for t in window):
            closes.append(float(by_end.loc[end]))
            index.append(end)
    s = pd.Series(closes, index=pd.DatetimeIndex(index))
    return s[~s.index.duplicated(keep="last")].sort_index()


def donchian_state(close):
    state = []
    on = False
    vals = close.astype(float)
    for i in range(len(vals)):
        px = vals.iloc[i]
        if i >= DONCHIAN_ENTRY and pd.notna(px):
            prev55 = vals.iloc[i - DONCHIAN_ENTRY:i]
            prev20 = vals.iloc[i - DONCHIAN_EXIT:i]
            if prev55.notna().all() and px > prev55.max():
                on = True
            elif prev20.notna().all() and px < prev20.min():
                on = False
        state.append(on)
    return pd.Series(state, index=close.index)


def buying_pressure(close, volume, lookback=VOL_LOOKBACK):
    up = close > close.shift(1)
    down = close < close.shift(1)
    up_vol = volume.where(up, 0.0)
    dn_vol = volume.where(down, 0.0)
    up_sum = up_vol.rolling(lookback, min_periods=lookback).sum()
    dn_sum = dn_vol.rolling(lookback, min_periods=lookback).sum()
    flag = (up_sum > dn_sum).where(up_sum.notna() & dn_sum.notna())
    return flag, up_sum, dn_sum


def realized_vol_30(close):
    lr = np.log(close / close.shift(1))
    return lr.rolling(30, min_periods=30).std() * np.sqrt(365)


def max_position(vol):
    if vol is None or pd.isna(vol) or vol <= 0:
        return np.nan
    return float(np.clip(TARGET_VOL / float(vol), 0, 1))


def four_hour_vote(bars_4h):
    close = bars_4h.astype(float)
    sma = close.rolling(FOUR_H_BARS, min_periods=FOUR_H_BARS).mean()
    sd = close.rolling(FOUR_H_BARS, min_periods=FOUR_H_BARS).std()
    z = (close - sma) / sd.replace(0, np.nan)
    raw = (0.5 + z / 2).clip(0, 1)
    ret = np.log(close / close.shift(1))
    vol30 = ret.rolling(FOUR_H_BARS, min_periods=FOUR_H_BARS).std()
    # ~6 four-hour bars per day
    med = vol30.rolling(365 * 6, min_periods=180).median()
    factor = (med / vol30.replace(0, np.nan)).clip(0, 1)
    vote = (raw * factor).clip(0, 1)
    detail = pd.DataFrame({"raw": raw, "vol_factor": factor, "vote": vote, "z": z})
    return detail


def mining_signal(hashrate, days):
    """For each decision date D, use hash-rate points dated before D."""
    out = {}
    ma = hashrate.rolling(MINING_LOOKBACK, min_periods=MINING_LOOKBACK).mean()
    for d in days:
        cutoff = pd.Timestamp(d) - pd.Timedelta(days=1)
        hist = ma[ma.index <= cutoff].dropna()
        if len(hist) < MINING_LOOKBACK + 1:
            out[pd.Timestamp(d)] = None
            continue
        now = float(hist.iloc[-1])
        prev = float(hist.iloc[-1 - MINING_LOOKBACK]) if len(hist) > MINING_LOOKBACK else np.nan
        out[pd.Timestamp(d)] = bool(now > prev) if pd.notna(prev) else None
    return pd.Series(out)


def align_carm(regime, days):
    """Carry the last US-session CARM label onto each Bitcoin decision day."""
    labels = regime.dropna()
    labels.index = pd.to_datetime(labels.index).normalize()
    lab_dates = labels.index.to_list()
    lab_vals = labels.to_list()
    out = {}
    k = -1
    for d in days:
        d = pd.Timestamp(d).normalize()
        while k + 1 < len(lab_dates) and lab_dates[k + 1] <= d:
            k += 1
        out[d] = lab_vals[k] if k >= 0 else None
    return pd.Series(out)


def risk_off_counts(regime, days):
    labels = regime.dropna()
    labels.index = pd.to_datetime(labels.index).normalize()
    ro = (labels == "Risk-off").astype(int)
    c20 = ro.rolling(20, min_periods=20).sum()
    c40 = ro.rolling(40, min_periods=40).sum()
    s20, s40 = {}, {}
    lab_dates = labels.index.to_list()
    k = -1
    for d in days:
        d = pd.Timestamp(d).normalize()
        while k + 1 < len(lab_dates) and lab_dates[k + 1] <= d:
            k += 1
        if k >= 0:
            dt = lab_dates[k]
            s20[d] = None if pd.isna(c20.loc[dt]) else int(c20.loc[dt])
            s40[d] = None if pd.isna(c40.loc[dt]) else int(c40.loc[dt])
        else:
            s20[d] = None
            s40[d] = None
    return pd.Series(s20), pd.Series(s40)


def washout_starts(regime):
    labels = regime.dropna()
    ro = (labels == "Risk-off").astype(float)
    trig = (ro.rolling(40, min_periods=40).sum() >= 32) & labels.notna()
    starts = trig & ~trig.shift(1, fill_value=False)
    return [pd.Timestamp(d).normalize() for d in labels.index[starts]]


def first_risk_on_after(regime, starts):
    labels = regime.dropna()
    labels.index = pd.to_datetime(labels.index).normalize()
    out = []
    for i, start in enumerate(starts):
        nxt = starts[i + 1] if i + 1 < len(starts) else None
        window = labels[labels.index > start]
        if nxt is not None:
            window = window[window.index < nxt]
        hit = window[window == "Risk-on"]
        out.append(pd.Timestamp(hit.index[0]).normalize() if len(hit) else None)
    return out


def red_arrows_for_episodes(C, starts):
    """Same red-arrow rule as the existing CARM report, per episode."""
    IMP15 = C["IMP15"]
    ids = C["ids"]
    cal = C["cal"]
    cc = [i for i in ids if i <= 9]
    cc15 = IMP15[cc].eq(True).sum(axis=1)
    arrows = []
    for start in starts:
        found = None
        seg = cal[cal >= start]
        for a, b in zip(seg[:-1], seg[1:]):
            if cc15.loc[a] >= 5 and cc15.loc[b] >= 5:
                found = pd.Timestamp(b).normalize()
                break
        arrows.append(found)
    return arrows


def forward_return(px, calendar, day, n):
    day = pd.Timestamp(day).normalize()
    if day not in calendar:
        # use the session itself if present; otherwise skip
        loc = calendar.searchsorted(day)
        if loc >= len(calendar) or calendar[loc] != day:
            return None
    i = int(calendar.get_loc(day))
    j = i + n
    if j >= len(calendar):
        return None
    d1 = pd.Timestamp(calendar[j]).normalize()
    if day not in px.index or d1 not in px.index:
        return None
    a, b = px.loc[day], px.loc[d1]
    if pd.isna(a) or pd.isna(b) or a <= 0:
        return None
    return float(b / a - 1)


def summarize_returns(rets):
    vals = [x for x in rets if x is not None]
    if not vals:
        return {"median": None, "higher": None, "n": 0}
    arr = np.array(vals, dtype=float)
    return {
        "median": r2(float(np.median(arr)) * 100, 1),
        "higher": int((arr > 0).sum()),
        "n": int(len(arr)),
    }


def carm_btc_return_table(regime, px, cal):
    labels = regime.dropna()
    labels.index = pd.to_datetime(labels.index).normalize()
    cal = pd.DatetimeIndex(pd.to_datetime(cal).normalize())
    turns_on, turns_off = [], []
    prev = None
    for d, lab in labels.items():
        if prev is not None:
            if lab == "Risk-on" and prev != "Risk-on":
                turns_on.append(d)
            if lab == "Risk-off" and prev != "Risk-off":
                turns_off.append(d)
        prev = lab
    starts = washout_starts(regime)
    first_on = [d for d in first_risk_on_after(regime, starts) if d is not None]
    rows = []
    for name, events in [
        ("Turn to Risk-off", turns_off),
        ("Turn to Risk-on", turns_on),
        ("Washout", starts),
        ("First Risk-on after a washout", first_on),
    ]:
        r3 = [forward_return(px, cal, d, 63) for d in events]
        r6 = [forward_return(px, cal, d, 126) for d in events]
        s3, s6 = summarize_returns(r3), summarize_returns(r6)
        rows.append({
            "reading": name,
            "median_3m": s3["median"],
            "higher_3m": s3["higher"],
            "n_3m": s3["n"],
            "median_6m": s6["median"],
            "higher_6m": s6["higher"],
            "n_6m": s6["n"],
            "events": [str(pd.Timestamp(d).date()) for d in events],
            "visser": VISSER_RETURNS[name],
        })
    return rows


def _action(prev, new):
    prev = 0.0 if prev is None or pd.isna(prev) else float(prev)
    new = 0.0 if new is None or pd.isna(new) else float(new)
    if prev <= 1e-12 and new > 1e-12:
        return "BUY"
    if prev > 1e-12 and new <= 1e-12:
        return "SELL"
    if abs(new - prev) > 1e-6:
        return "RESIZE"
    return "HOLD"


def run_fast(days, close, volume, bars_4h):
    brk = donchian_state(close)
    press, _, _ = buying_pressure(close, volume)
    vol = realized_vol_30(close)
    fh = four_hour_vote(bars_4h)
    # map each decision day to the last 4h bar ending at or before 16:00 NY that day
    fh_vote, fh_raw, fh_fac = {}, {}, {}
    for d in days:
        end = pd.Timestamp(d).tz_localize(ET) + pd.Timedelta(hours=16)
        prior = fh[fh.index <= end]
        if len(prior) == 0 or pd.isna(prior["vote"].iloc[-1]):
            fh_vote[d] = np.nan
            fh_raw[d] = np.nan
            fh_fac[d] = np.nan
        else:
            fh_vote[d] = float(prior["vote"].iloc[-1])
            fh_raw[d] = float(prior["raw"].iloc[-1])
            fh_fac[d] = float(prior["vol_factor"].iloc[-1])
    rows = []
    prev = 0.0
    for d in days:
        b = 1.0 if bool(brk.loc[d]) else 0.0
        p = press.loc[d]
        p = 0.0 if pd.isna(p) else (1.0 if bool(p) else 0.0)
        t = fh_vote[d]
        t = 0.0 if pd.isna(t) else float(t)
        score = b + p + t
        mx = max_position(vol.loc[d] if d in vol.index else np.nan)
        if pd.isna(mx):
            target = 0.0
        elif score > CUTOFF:
            target = mx
        elif abs(score - CUTOFF) < 1e-12:
            target = 0.5 * mx
        else:
            target = 0.0
        rows.append({
            "date": d,
            "breakout": b,
            "buying_pressure": p,
            "four_hour_trend": t,
            "four_hour_raw": fh_raw[d],
            "four_hour_vol_factor": fh_fac[d],
            "score": score,
            "max_position": mx,
            "realized_vol": None if d not in vol.index or pd.isna(vol.loc[d]) else float(vol.loc[d]),
            "target": target,
            "prev_target": prev,
            "action": _action(prev, target),
            "donchian": bool(brk.loc[d]),
        })
        prev = target
    return pd.DataFrame(rows).set_index("date")


def run_slow(days, close, volume, hash_flag, regime_day, ro20, ro40, use_carm=True, exit_mode="early"):
    brk = donchian_state(close)
    press, _, _ = buying_pressure(close, volume)
    vol = realized_vol_30(close)
    ma = close.rolling(SHORT_MA, min_periods=SHORT_MA).mean()
    starts = set()
    # recovery watch uses 32-of-40 first-true on the carried series
    watch_on = False
    watch_since = None
    pos = 0.0
    rows = []
    ledger = []
    prev_watch_trig = False
    for d in days:
        px = float(close.loc[d])
        trend = bool(brk.loc[d])
        volume_ok = False if pd.isna(press.loc[d]) else bool(press.loc[d])
        mining_ok = False if hash_flag.loc[d] is None or pd.isna(hash_flag.loc[d]) else bool(hash_flag.loc[d])
        count = int(trend) + int(volume_ok) + int(mining_ok)
        r20 = ro20.loc[d]
        r40 = ro40.loc[d]
        lab = regime_day.loc[d]
        ma_d = ma.loc[d]
        at_or_below = bool(pd.notna(ma_d) and px <= float(ma_d))
        trig40 = r40 is not None and r40 >= 32
        if trig40 and not prev_watch_trig:
            watch_on = True
            watch_since = d
        prev_watch_trig = bool(trig40)
        if watch_on and lab == "Risk-on":
            watch_on = False
        carm_exit = bool(use_carm and exit_mode == "early" and r20 is not None and r20 >= 12 and at_or_below)
        any_off = bool(use_carm and exit_mode == "any_risk_off" and lab == "Risk-off")
        severe = bool(use_carm and exit_mode == "severe" and r40 is not None and r40 >= 32)
        action = "HOLD"
        reason = None
        if pos > 0:
            if carm_exit or any_off or severe:
                action, reason = "SELL", "carm_exit" if carm_exit or severe or any_off else "ordinary_exit"
                if any_off:
                    reason = "risk_off_day"
                if severe:
                    reason = "severe_stress"
                pos = 0.0
                ledger.append({"date": str(d.date()), "model": "slow", "action": "SELL", "reason": reason,
                               "price": r2(px, 2), "position_pct": 0.0})
            elif count <= 1:
                action, reason = "SELL", "ordinary_exit"
                pos = 0.0
                ledger.append({"date": str(d.date()), "model": "slow", "action": "SELL", "reason": reason,
                               "price": r2(px, 2), "position_pct": 0.0})
        else:
            entry = trend and (volume_ok or mining_ok)
            blocked = False
            if exit_mode == "any_risk_off" and lab == "Risk-off":
                blocked = True
            if entry and not blocked:
                mx = max_position(vol.loc[d] if d in vol.index else np.nan)
                pos = 0.0 if pd.isna(mx) else float(mx)
                action, reason = "BUY", "entry"
                if watch_on:
                    watch_on = False
                ledger.append({"date": str(d.date()), "model": "slow", "action": "BUY", "reason": reason,
                               "price": r2(px, 2), "position_pct": r2(pos * 100, 1)})
        rows.append({
            "date": d,
            "price_trend": trend,
            "volume": volume_ok,
            "mining": mining_ok,
            "positive_count": count,
            "position": pos,
            "state": "IN" if pos > 0 else "CASH",
            "action": action,
            "reason": reason,
            "risk_off_last20": r20,
            "risk_off_last40": r40,
            "btc": px,
            "ma20": None if pd.isna(ma_d) else float(ma_d),
            "at_or_below_ma": at_or_below,
            "carm_exit_today": carm_exit,
            "recovery_watch": watch_on,
            "recovery_since": None if watch_since is None else str(pd.Timestamp(watch_since).date()),
            "regime": lab,
        })
    return pd.DataFrame(rows).set_index("date"), ledger


def run_combined(fast, slow, mode):
    rows = []
    pos = 0.0
    units = 0.0
    equity = 1.0
    prev_px = None
    for d in fast.index:
        ft = float(fast.loc[d, "target"])
        st = float(slow.loc[d, "position"])
        px = float(slow.loc[d, "btc"])
        favor_f = ft > 1e-12
        favor_s = st > 1e-12
        if prev_px is not None and pos > 0:
            # mark-to-market before the decision
            equity *= (1.0 + pos * (px / prev_px - 1.0))
            if equity > 0:
                pos = (units * px) / equity if units else pos
        new = pos
        if pos <= 1e-12:
            if favor_f and favor_s:
                new = ft
        else:
            if mode == "agreement":
                if (not favor_f) and (not favor_s):
                    new = 0.0
                elif favor_f and favor_s:
                    new = ft
                else:
                    new = pos  # hold the same coins; weight already marked
            elif mode == "filter_entries_only":
                new = ft  # follow BTC-1.0 once in
            elif mode == "either_can_exit":
                if (not favor_f) or (not favor_s):
                    new = 0.0
                else:
                    new = ft
        if new <= 1e-12:
            units = 0.0
            new = 0.0
        else:
            units = (new * equity) / px if px else 0.0
        rows.append({
            "date": d,
            "target": new,
            "state": "IN" if new > 1e-12 else "CASH",
            "favor_fast": favor_f,
            "favor_slow": favor_s,
            "action": _action(pos if prev_px is not None else 0.0, new),
        })
        pos = new
        prev_px = px
    return pd.DataFrame(rows).set_index("date")


def run_credit(days, close, hyg, iei, us_cal):
    brk = donchian_state(close)
    ratio = (hyg / iei).dropna()
    ratio.index = pd.to_datetime(ratio.index).normalize()
    ma = ratio.rolling(20, min_periods=20).mean()
    below = (ratio < ma) & ratio.notna() & ma.notna()
    # consecutive US sessions below
    run = 0
    run_on = {}
    for d in ratio.index:
        run = run + 1 if bool(below.loc[d]) else 0
        run_on[d] = run
    run_s = pd.Series(run_on)
    pos = 0.0
    need_new = False
    prev_brk = False
    rows = []
    last_ratio = last_ma = None
    last_run = 0
    us_set = set(pd.to_datetime(us_cal).normalize())
    for d in days:
        d = pd.Timestamp(d).normalize()
        on = bool(brk.loc[d])
        if d in ratio.index:
            last_ratio = float(ratio.loc[d])
            last_ma = None if pd.isna(ma.loc[d]) else float(ma.loc[d])
            last_run = int(run_s.loc[d])
        credit_exit = last_run >= 3
        action = "HOLD"
        reason = None
        if pos > 0:
            if not on:
                pos = 0.0
                action, reason = "SELL", "donchian_exit"
                need_new = False
            elif credit_exit and d in us_set:
                pos = 0.0
                action, reason = "SELL", "credit_exit"
                need_new = True
        elif on and not prev_brk:
            pos = 1.0
            action, reason = "BUY", "new_breakout" if need_new else "breakout"
            need_new = False
        rows.append({
            "date": d,
            "donchian": on,
            "ratio": last_ratio,
            "ratio_ma20": last_ma,
            "days_below": last_run,
            "credit_exit": credit_exit,
            "position": pos,
            "state": "IN" if pos > 0 else "CASH",
            "action": action,
            "reason": reason,
        })
        prev_brk = on
    return pd.DataFrame(rows).set_index("date")


def equity_curve(weights, close, cost=COST):
    """weights decided at 16:00 D earn D→D+1. Cash earns 0."""
    days = list(weights.index)
    eq = [1.0]
    w_prev = 0.0
    rets = []
    orders = 0
    for i, d in enumerate(days[:-1]):
        w = float(weights.loc[d])
        if abs(w - w_prev) > 1e-9:
            orders += 1
        trade_cost = cost * abs(w - w_prev)
        px0 = float(close.loc[d])
        px1 = float(close.loc[days[i + 1]])
        r = w * (px1 / px0 - 1.0) - trade_cost
        rets.append(r)
        eq.append(eq[-1] * (1.0 + r))
        w_prev = w
    # last day: mark cost of any final resize but no forward return
    idx = days
    curve = pd.Series(eq, index=idx)
    rets_s = pd.Series(rets, index=days[:-1])
    return curve, rets_s, orders


def perf_stats(curve, rets, weights, orders, start=None, end=None):
    c = curve.copy()
    r = rets.copy()
    w = weights.copy()
    if start:
        c = c[c.index >= pd.Timestamp(start)]
        r = r[r.index >= pd.Timestamp(start)]
        w = w[w.index >= pd.Timestamp(start)]
    if end:
        c = c[c.index <= pd.Timestamp(end)]
        r = r[r.index <= pd.Timestamp(end)]
        w = w[w.index <= pd.Timestamp(end)]
    if len(c) < 3:
        return {}
    # rebase
    c = c / float(c.iloc[0])
    n = max((c.index[-1] - c.index[0]).days, 1)
    total = float(c.iloc[-1] / c.iloc[0] - 1)
    annual = float(c.iloc[-1] ** (365.0 / n) - 1) if c.iloc[-1] > 0 else None
    vol = float(r.std() * np.sqrt(365)) if len(r) > 2 else None
    sharpe = None
    if vol and vol > 0:
        sharpe = float((r.mean() * 365) / vol)
    peak = c.cummax()
    dd = float((c / peak - 1).min())
    entries = int(((w.shift(1).fillna(0) <= 1e-12) & (w > 1e-12)).sum())
    ww = w.fillna(0.0)
    window_orders = int((ww.diff().abs() > 1e-9).sum())
    if len(ww) and abs(float(ww.iloc[0])) > 1e-9:
        window_orders += 1
    return {
        "start": str(c.index[0].date()),
        "end": str(c.index[-1].date()),
        "total_return_pct": r2(total * 100, 1),
        "annual_return_pct": r2(None if annual is None else annual * 100, 1),
        "annual_vol_pct": r2(None if vol is None else vol * 100, 1),
        "sharpe": r2(sharpe, 2),
        "max_drawdown_pct": r2(dd * 100, 1),
        "ending_value": r2(100000 * float(c.iloc[-1]), 0),
        "orders": int(window_orders),
        "entries": entries,
        "avg_allocation_pct": r2(float(w.mean()) * 100, 1),
    }


def round_trip_stats(ledger):
    trips = []
    buy = None
    for row in ledger:
        if row["action"] == "BUY":
            buy = row
        elif row["action"] == "SELL" and buy is not None:
            trips.append((buy, row))
            buy = None
    holds = []
    wins = 0
    ordinary = carm = 0
    for b, s in trips:
        d0 = pd.Timestamp(b["date"])
        d1 = pd.Timestamp(s["date"])
        holds.append((d1 - d0).days)
        if s["price"] and b["price"] and s["price"] > b["price"]:
            wins += 1
        if s["reason"] == "ordinary_exit":
            ordinary += 1
        elif s["reason"] in ("carm_exit", "severe_stress", "risk_off_day"):
            carm += 1
    return {
        "round_trips": len(trips),
        "buys": sum(1 for x in ledger if x["action"] == "BUY"),
        "ordinary_exits": ordinary,
        "carm_exits": carm,
        "median_hold_days": None if not holds else int(np.median(holds)),
        "winners_after_costs": f"{wins} of {len(trips)}" if trips else None,
    }


def last_completed_decision(px, run_mode, now=None):
    now = now or datetime.now(ET)
    today = pd.Timestamp(now.date())
    four_pm = datetime(now.year, now.month, now.day, 16, 0, tzinfo=ET)
    completed = px.index[px.index <= today]
    if run_mode == "intraday" or now < four_pm:
        completed = px.index[px.index < today]
    if len(completed) == 0:
        return px.index.max()
    return completed.max()


def compute_bitcoin_models(C, run_mode="close", today=None, now=None):
    now = now or datetime.now(ET)
    hourly, price_source = fetch_hourly()
    px, volume = hourly_to_4pm(hourly)
    bars_4h = build_4h(hourly)
    hashrate = fetch_hashrate()
    px = px.dropna()
    volume = volume.reindex(px.index)
    days = px.index[px.index >= "2013-06-01"]
    hash_flag = mining_signal(hashrate, days)

    regime = C["regime"]
    regime_day = align_carm(regime, days)
    ro20, ro40 = risk_off_counts(regime, days)

    official_asof = last_completed_decision(px, run_mode, now)
    official_asof = pd.Timestamp(official_asof).normalize()
    model_days = days[days <= official_asof]
    if len(model_days) < 80:
        raise RuntimeError("not enough 4 p.m. Bitcoin history")

    close = px.reindex(model_days)
    volu = volume.reindex(model_days)
    fast = run_fast(model_days, close, volu, bars_4h)
    slow, ledger = run_slow(model_days, close, volu, hash_flag.reindex(model_days),
                            regime_day.reindex(model_days), ro20.reindex(model_days), ro40.reindex(model_days),
                            use_carm=True, exit_mode="early")
    slow_nc, _ = run_slow(model_days, close, volu, hash_flag.reindex(model_days),
                          regime_day.reindex(model_days), ro20.reindex(model_days), ro40.reindex(model_days),
                          use_carm=False, exit_mode="early")
    slow_any, _ = run_slow(model_days, close, volu, hash_flag.reindex(model_days),
                           regime_day.reindex(model_days), ro20.reindex(model_days), ro40.reindex(model_days),
                           use_carm=True, exit_mode="any_risk_off")
    slow_sev, _ = run_slow(model_days, close, volu, hash_flag.reindex(model_days),
                           regime_day.reindex(model_days), ro20.reindex(model_days), ro40.reindex(model_days),
                           use_carm=True, exit_mode="severe")
    agree = run_combined(fast, slow, "agreement")
    filt = run_combined(fast, slow, "filter_entries_only")
    either = run_combined(fast, slow, "either_can_exit")

    hyg = C["S"]["HYG"].copy()
    iei = C["S"]["IEI"].copy()
    hyg.index = pd.to_datetime(hyg.index).normalize()
    iei.index = pd.to_datetime(iei.index).normalize()
    credit = run_credit(model_days, close, hyg, iei, C["cal"])

    # restrict published backtest to 2014-02-01 onward
    bt_days = model_days[model_days >= BACKTEST_START]
    def curve_for(weights):
        w = weights.reindex(bt_days).fillna(0.0)
        return equity_curve(w, close.reindex(bt_days))

    curves = {}
    stats_full = {}
    stats_5y = {}
    stats_var = {}
    series_map = {
        "fast": fast["target"],
        "slow": slow["position"],
        "slow_no_carm": slow_nc["position"],
        "any_risk_off": slow_any["position"],
        "severe_stress": slow_sev["position"],
        "agreement": agree["target"],
        "filter_entries_only": filt["target"],
        "either_can_exit": either["target"],
        "credit_exercise": credit["position"],
        "buy_hold": pd.Series(1.0, index=model_days),
    }
    for name, w in series_map.items():
        curve, rets, orders = curve_for(w)
        curves[name] = curve
        stats_full[name] = perf_stats(curve, rets, w.reindex(bt_days).fillna(0), orders, BACKTEST_START, str(official_asof.date()))
        stats_5y[name] = perf_stats(curve, rets, w.reindex(bt_days).fillna(0), orders, FIVE_Y_START, FIVE_Y_END)
        stats_var[name] = perf_stats(curve, rets, w.reindex(bt_days).fillna(0), orders, BACKTEST_START, VARIANT_END)

    cost_sens = {"fast": {}, "agreement": {}}
    for label, c in [("0.00", 0.0), ("0.15", 0.0015), ("0.30", 0.0030), ("0.50", 0.0050)]:
        for name in ("fast", "agreement"):
            w = series_map[name].reindex(bt_days).fillna(0)
            curve, rets, orders = equity_curve(w, close.reindex(bt_days), cost=c)
            st = perf_stats(curve, rets, w, orders, BACKTEST_START, str(official_asof.date()))
            cost_sens[name][label] = st.get("annual_return_pct")

    last = official_asof
    f = fast.loc[last]
    s = slow.loc[last]
    a = agree.loc[last]
    fi = filt.loc[last]
    e = either.loc[last]
    cr = credit.loc[last]
    prev_fast = float(f["prev_target"])
    provisional = run_mode == "intraday"

    starts = washout_starts(regime)
    arrows = red_arrows_for_episodes(C, starts)
    first_on = first_risk_on_after(regime, starts)

    # washout chart series on US calendar since 2014
    cal = pd.DatetimeIndex(pd.to_datetime(C["cal"]).normalize())
    cal = cal[cal >= "2014-01-01"]
    rai = C["RAI"].copy()
    rai.index = pd.to_datetime(rai.index).normalize()
    spx = C["spx"].copy()
    spx.index = pd.to_datetime(spx.index).normalize()
    wash_chart = {
        "dates": [str(d.date()) for d in cal],
        "rai": [r2(rai.loc[d]) if d in rai.index else None for d in cal],
        "spx": [r2(spx.loc[d]) if d in spx.index else None for d in cal],
        "btc": [r2(px.loc[d], 2) if d in px.index else None for d in cal],
        "washout_starts": [str(d.date()) for d in starts],
        "red_arrows": [None if x is None else str(x.date()) for x in arrows],
        "first_risk_on": [None if x is None else str(x.date()) for x in first_on],
    }

    returns = carm_btc_return_table(regime, px, C["cal"])

    # compact history for the ledger chart: weekly plus last 90 days, plus event days
    event_days = set(pd.Timestamp(x["date"]) for x in ledger)
    hist_idx = [d for i, d in enumerate(bt_days) if i % 5 == 0 or d >= bt_days[-90] or d in event_days or d == bt_days[-1]]
    history = []
    for d in hist_idx:
        history.append({
            "date": str(d.date()),
            "btc": r2(close.loc[d], 2),
            "fast_score": r2(fast.loc[d, "score"], 2),
            "fast_target": r2(fast.loc[d, "target"] * 100, 1),
            "slow_position": r2(slow.loc[d, "position"] * 100, 1),
            "agreement_target": r2(agree.loc[d, "target"] * 100, 1),
            "regime": slow.loc[d, "regime"],
        })

    # daily ledger chart needs a denser price path
    chart = {
        "dates": [str(d.date()) for d in bt_days],
        "btc": [r2(close.loc[d], 2) for d in bt_days],
        "slow_position": [r2(slow.loc[d, "position"] * 100, 1) for d in bt_days],
    }

    trips = round_trip_stats(ledger)
    variants = []
    for v in VISSER_VARIANTS:
        ours = None
        if v["key"] and v["key"] in stats_var:
            ours = stats_var[v["key"]].get("annual_return_pct")
        variants.append({
            "name": v["name"],
            "visser_annual_pct": v["visser_annual_pct"],
            "rebuild_annual_pct": ours,
            "rebuild_available": v["key"] is not None,
        })

    latest_px = float(close.loc[last])
    out = {
        "as_of": str(last.date()),
        "decision_time": "16:00 America/New_York",
        "provisional": provisional,
        "price_source": price_source + "; 4 p.m. New York decision price",
        "hashrate_source": "mempool.space /api/v1/mining/hashrate/all",
        "btc_price_4pm": r2(latest_px, 2),
        "fast": {
            "name": "Bitcoin Monitor (BTC-1.0)",
            "votes": {
                "price_breakout": r2(f["breakout"], 2),
                "buying_pressure": r2(f["buying_pressure"], 2),
                "four_hour_trend": r2(f["four_hour_trend"], 2),
            },
            "four_hour_trend_detail": {
                "raw": r2(f["four_hour_raw"], 2),
                "vol_factor": r2(f["four_hour_vol_factor"], 2),
            },
            "score": r2(f["score"], 2),
            "cutoff": CUTOFF,
            "max_position_pct": r2(None if pd.isna(f["max_position"]) else f["max_position"] * 100, 1),
            "realized_vol_30d": r2(None if f["realized_vol"] is None else f["realized_vol"] * 100, 1),
            "target_pct": r2(f["target"] * 100, 1),
            "target_pct_rounded5": r2(round(f["target"] * 20) * 5, 0),
            "prev_target_pct": r2(prev_fast * 100, 1),
            "action": f["action"],
            "uses_carm": False,
        },
        "slow": {
            "name": "Slower model with CARM (CARM ensemble)",
            "signals": {
                "price_trend": bool(s["price_trend"]),
                "volume": bool(s["volume"]),
                "mining": bool(s["mining"]),
            },
            "positive_count": int(s["positive_count"]),
            "state": s["state"],
            "position_pct": r2(s["position"] * 100, 1),
            "last_action": {
                "date": ledger[-1]["date"] if ledger else None,
                "type": ledger[-1]["action"] if ledger else None,
                "reason": ledger[-1]["reason"] if ledger else None,
            },
            "risk_off_last20": None if s["risk_off_last20"] is None or pd.isna(s["risk_off_last20"]) else int(s["risk_off_last20"]),
            "exit_threshold_20": 12,
            "btc_vs_short_ma": {
                "close": r2(s["btc"], 2),
                "ma": r2(s["ma20"], 2),
                "ma_len": SHORT_MA,
                "at_or_below": bool(s["at_or_below_ma"]),
            },
            "carm_exit_today": bool(s["carm_exit_today"]),
            "risk_off_last40": None if s["risk_off_last40"] is None or pd.isna(s["risk_off_last40"]) else int(s["risk_off_last40"]),
            "recovery_threshold_40": 32,
            "recovery_watch": {
                "on": bool(s["recovery_watch"]),
                "since": s["recovery_since"] if s["recovery_watch"] else None,
            },
            "today_action": s["action"],
            "today_reason": None if s["reason"] is None or (isinstance(s["reason"], float) and pd.isna(s["reason"])) else s["reason"],
        },
        "combined": {
            "agreement": {"state": a["state"], "target_pct": r2(a["target"] * 100, 1), "action": a["action"]},
            "filter_entries_only": {"state": fi["state"], "target_pct": r2(fi["target"] * 100, 1), "action": fi["action"]},
            "either_can_exit": {"state": e["state"], "target_pct": r2(e["target"] * 100, 1), "action": e["action"]},
        },
        "credit_exercise": {
            "donchian_state": bool(cr["donchian"]),
            "hyg_iei_ratio": r2(cr["ratio"], 4),
            "ratio_ma20": r2(cr["ratio_ma20"], 4),
            "days_ratio_below_ma20": int(cr["days_below"] or 0),
            "credit_exit": bool(cr["credit_exit"]),
            "state": cr["state"],
            "position_pct": r2(cr["position"] * 100, 1),
        },
        "carm_btc_returns": returns,
        "ledger": ledger,
        "ledger_full_count": len(ledger),
        "chart": chart,
        "washout_chart": wash_chart,
        "washout_count_note": (
            "This rebuild marks 7 extended-panic washouts since 2014 under the existing 32-of-40 re-arm rule. "
            "March 2026 peaked at 30 Risk-off sessions in 40, so it is not an episode here. "
            "The 30 Dec 2026 slide says eight washouts; the return table on that slide uses seven episodes. "
            "The episode rule was left unchanged."
        ),
        "backtest": {
            "cost_per_trade": COST,
            "full_period": stats_full,
            "five_year": stats_5y,
            "variants_to_2026_12_24": stats_var,
            "slow_round_trips": trips,
            "variants_printed": variants,
            "cost_sensitivity_annual_pct": cost_sens,
            "visser_five_year": VISSER_FIVE_YEAR,
            "visser_full": VISSER_FULL,
            "visser_costs": VISSER_COSTS,
            "visser_carm_help": VISSER_CARM_HELP,
            "note": "Rebuild with [DEFAULT] fill-ins. Hypothetical. Not Jordi Visser's proprietary results.",
        },
        "history": history,
        "defaults": BTC_DEFAULTS,
        "not_implementable": NOT_IMPLEMENTABLE,
        "disclaimer": "Rebuild with [DEFAULT] fill-ins. Not Jordi Visser's proprietary signals. Backtests are hypothetical.",
        "regime": None if s["regime"] is None or pd.isna(s["regime"]) else s["regime"],
    }

    if provisional:
        # Preview uses the latest 1h close and today's provisional CARM, without changing official positions.
        latest_hour = hourly["close"].dropna()
        preview_px = float(latest_hour.iloc[-1]) if len(latest_hour) else latest_px
        today_lab = None
        if today is not None:
            ts = pd.Timestamp(today).normalize()
            if ts in regime.index and pd.notna(regime.loc[ts]):
                today_lab = regime.loc[ts]
        out["preview"] = {
            "note": "Noon snapshot is provisional. Official Bitcoin positions stay at the last completed 16:00 New York decision.",
            "latest_btc": r2(preview_px, 2),
            "carm_regime_provisional": today_lab,
            "official_as_of": str(last.date()),
        }
    return native(out)
