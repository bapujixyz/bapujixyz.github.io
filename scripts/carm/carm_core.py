#!/usr/bin/env python3
"""
Cross-Asset Risk Monitor (CARM) - personal rebuild from the portable spec
"Cross-Asset Risk Monitor: portable spec and prompt" (reconstructed from Jordi Visser's video
"Trust Is the New Liquidity: Inside the Cross-Asset Risk Monitor", https://www.youtube.com/watch?v=6SF7CHQ9Qrk).

This is NOT Visser's proprietary tool. Every [DEFAULT] choice below is ours, and readings will not
match Visser's numbers.

Usage:
  python3 update.py --mode close
  python3 update.py --mode intraday
  python3 run_carm.py --no-fetch
"""
import argparse, io, json, os, sys, shutil, time, urllib.request, datetime as dt
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
START = "2013-01-01"
W = 252            # trailing window for z-scores and move std devs
MIN_OBS = 240      # [DEFAULT] minimum valid observations inside a trailing 252-day window (tolerates source gaps)
SCALE = 1.0        # RAI scaling factor

PILLARS = ["Credit", "Equity volatility", "Dispersion and correlation", "Rates and macro",
           "Factor and breadth", "Cross-asset"]
SHORT = {"Credit": "Credit", "Equity volatility": "Equity vol", "Dispersion and correlation": "Dispersion",
         "Rates and macro": "Rates", "Factor and breadth": "Factor", "Cross-asset": "Cross-asset"}

# id, name, pillar, legs, kind ('ratio','single','diff'), invert
INDICATORS = [
    (1,  "High yield vs 3-7y Treasuries", "Credit", ("HYG", "IEI"), "ratio", False),
    (2,  "Junk vs investment grade",      "Credit", ("HYG", "LQD"), "ratio", False),
    (3,  "Investment grade vs Treasuries","Credit", ("LQD", "IEF"), "ratio", False),
    (4,  "Leveraged loans vs T-bills",    "Credit", ("BKLN", "BIL"), "ratio", False),
    (5,  "EM debt vs Treasuries",         "Credit", ("EMB", "IEF"), "ratio", False),
    (6,  "Copper vs gold",                "Cross-asset", ("HG=F", "GC=F"), "ratio", False),
    (7,  "AUD/JPY",                       "Cross-asset", ("AUDJPY=X",), "single", False),
    (8,  "Dollar (DXY)",                  "Cross-asset", ("DX-Y.NYB",), "single", True),
    (9,  "Bitcoin",                       "Cross-asset", ("BTC-USD",), "single", False),
    (10, "VIX level",                     "Equity volatility", ("VIX",), "single", True),
    (11, "VIX term structure (VIX/VIX3M)","Equity volatility", ("VIX", "VIX3M"), "ratio", True),
    (12, "Vol of vol (VVIX)",             "Equity volatility", ("VVIX",), "single", True),
    (13, "Nasdaq vol vs VIX (VXN/VIX)",   "Equity volatility", ("VXN", "VIX"), "ratio", True),
    (14, "Russell vol vs VIX (RVX/VIX)",  "Equity volatility", ("RVX", "VIX"), "ratio", True),
    (15, "Single-stock dispersion (VIXEQ/VIX)", "Dispersion and correlation", ("VIXEQ", "VIX"), "ratio", True),
    (16, "Correlation shock (COR1M-COR3M)", "Dispersion and correlation", ("COR1M", "COR3M"), "diff", True),
    (17, "Treasury vol (MOVE)",           "Rates and macro", ("MOVE",), "single", True),
    (18, "Oil vol (OVX)",                 "Rates and macro", ("OVX",), "single", True),
    (19, "Inflation breakevens (TIP/IEF)","Rates and macro", ("TIP", "IEF"), "ratio", False),
    (20, "High beta vs quality (SPHB/QUAL)", "Factor and breadth", ("SPHB", "QUAL"), "ratio", False),
    (21, "Discretionary vs staples, eq-wt (RSPD/RSPS)", "Factor and breadth", ("RSPD", "RSPS"), "ratio", False),
    (22, "Small caps vs S&P (IWM/SPY)",   "Factor and breadth", ("IWM", "SPY"), "ratio", False),
    (23, "Regional banks vs S&P (KRE/SPY)","Factor and breadth", ("KRE", "SPY"), "ratio", False),
    (24, "Semiconductors vs S&P (SMH/SPY)","Factor and breadth", ("SMH", "SPY"), "ratio", False),
    (25, "Speculative growth vs S&P (ARKK/SPY)", "Factor and breadth", ("ARKK", "SPY"), "ratio", False),
]
NOT_DISCLOSED = ["Indicator 26 (not disclosed in the video)", "Indicator 27 (not disclosed in the video)"]

ETFS = ["SPY", "HYG", "IEI", "LQD", "IEF", "BKLN", "BIL", "EMB", "TIP", "SPHB", "QUAL", "RSPD", "RSPS",
        "IWM", "KRE", "SMH", "ARKK"]
YF_OTHER = ["^GSPC", "HG=F", "GC=F", "AUDJPY=X", "DX-Y.NYB", "BTC-USD", "^MOVE",
            "^VIX", "^VIX3M", "^VVIX", "^VXN", "^OVX", "^VIXEQ", "^COR1M", "^COR3M"]
CBOE = ["VIX", "VIX3M", "VVIX", "VXN", "RVX", "OVX", "VIXEQ", "COR1M", "COR3M"]
# Yahoo tickers that can supply a live noon quote or a close-mode fallback when CBOE has not posted today.
# RVX has no Yahoo history, so it stays CBOE-only. COR1M/COR3M Yahoo tickers exist and are used for today only.
CBOE_YF = {"VIX": "^VIX", "VIX3M": "^VIX3M", "VVIX": "^VVIX", "VXN": "^VXN",
           "RVX": "^RVX", "OVX": "^OVX", "VIXEQ": "^VIXEQ", "COR1M": "^COR1M", "COR3M": "^COR3M"}

DEFAULTS = [
    "Score [DEFAULT]: z-score of the oriented series vs its trailing 252 trading days (window includes today; sample std), clipped to [-3, +3].",
    "Composite [DEFAULT]: average of the six pillar averages (pillar-equal).",
    "Daily risk move [DEFAULT]: log change for prices/ratios (plain difference for COR1M-COR3M), sign flipped where inverted, divided by the trailing 252-day std dev of that move series.",
    "RAI [DEFAULT]: pillar move = mean of available indicator moves in the pillar; daily RAI move = mean of available pillar moves; RAI = 100 + cumulative sum from the first trading day of 2014, scaling factor 1.0. Pillar running totals use the same construction, base 100 on 2014-01-02.",
    "Missing data [DEFAULT]: never filled or carried forward. A daily move needs both today's and the prior trading day's value; a 20d/15d comparison needs both endpoints. A trailing window needs at least 240 valid observations. A missing pillar move adds nothing to that pillar's running total (gap counted).",
    "Watch = score < -0.5 and >= -1.0; Flashing = score < -1.0 (buckets kept separate).",
    "Pillar-weighted flashing share [DEFAULT]: mean across pillars of (flashing / available indicators in pillar).",
    "Improving share for the regime [DEFAULT]: pillar-equal share (mean across pillars of improving/available).",
    "Orientation: the video states inversion only for the dollar; all other orientations are [DEFAULT] as listed in spec section 3.",
    "Tickers [DEFAULT]: BIL for T-bills, EMB for EM debt, HG=F/GC=F for copper/gold, DXY (DX-Y.NYB) for the dollar, VVIX, VXN/VIX, RVX/VIX, MOVE, OVX, IWM/SPY, KRE/SPY, SMH/SPY, ARKK/SPY.",
    "Contagion [DEFAULT]: mean pairwise Pearson correlation of indicator daily risk moves over the last 60 trading days (pairwise-complete); percentile = share of daily readings since 2014-01-02 at or below today's.",
    "Cross-pillar correlation [DEFAULT]: mean pairwise correlation of the six pillar daily moves over the last 60 trading days.",
    "Strongest minus weakest [DEFAULT]: max minus min of the six pillar scores.",
    "Credit + cross-asset sub-index [DEFAULT]: built like the RAI from pillars Credit and Cross-asset (equal weight), base 100 on 2014-01-02. Severity screen [DEFAULT]: sub-index 20d change at or below its own 10th percentile since 2014.",
    "Extended-panic episodes [DEFAULT re-arm]: a new episode is marked on the first day the 32-of-40 condition is met after it was not met on the prior day.",
    "Red arrow [DEFAULT]: searched from the trigger day onward; 'after a trigger' read as on or after the trigger day.",
    "S&P RSI [DEFAULT]: Wilder 14-day RSI on ^GSPC closes.",
    "Oversold reset [DEFAULT]: counts use indicators improving out of those available (max 25); thresholds 12 and 20 are kept as written for 27 and also shown scaled by 25/27.",
    "Lead-six oil vol [DEFAULT]: 2-week average = 10-trading-day mean of OVX; deteriorating = that average higher than 20 trading days earlier. Other lead-six: oriented value lower than 20 trading days earlier.",
    "S&P distance from high [DEFAULT]: ^GSPC close vs its highest close over the trailing 252 trading days (distance from all-time high since 2013 also reported).",
    "Early-history coverage [DEFAULT]: indicators whose series start late (BTC-USD from 2014-09-17, VIXEQ from 2014-06-19, ARKK from 2014-10-31, QUAL from 2013-07-18) join once they have a full trailing window; before that, pillar and RAI averages use the indicators available.",
    "Calendar alignment [DEFAULT]: US equity trading dates (SPY dates). Futures/FX/DXY bars dated after the latest equity close (the in-progress session) are dropped; BTC-USD weekend bars are not used. No forward fill.",
    "S&P bottoms for the 35:06/35:39 graphics [DEFAULT]: a close at least 9% (35:39) or 8% (35:06 caption) below the highest close of the prior 126 trading days and the lowest close within 20 trading days on either side.",
]

# ---------------------------------------------------------------- data
def yf_name(t):
    return "yf_" + t.replace("^", "IDX_").replace("=", "_").replace("-", "_") + ".csv"

def _flatten_yf(d):
    if d is None or len(d) == 0:
        return d
    if isinstance(d.columns, pd.MultiIndex):
        d = d.copy()
        d.columns = d.columns.get_level_values(0)
    d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
    return d


def fetch():
    import yfinance as yf
    os.makedirs(DATA, exist_ok=True)
    meta = {}
    for t in ETFS + YF_OTHER:
        d = None
        last_err = None
        for attempt in range(3):
            try:
                d = yf.download(t, start=START, auto_adjust=False, actions=True, progress=False, threads=False)
                if d is not None and len(d):
                    break
            except Exception as e:
                last_err = e
                time.sleep(1.5 * (attempt + 1))
        if d is None or len(d) == 0:
            meta[t] = {"rows": 0, "error": str(last_err) if last_err else "empty"}
            continue
        d = _flatten_yf(d)
        d.to_csv(os.path.join(DATA, yf_name(t)))
        meta[t] = {"rows": int(len(d)), "first": str(d.index.min().date()), "last": str(d.index.max().date())}
        time.sleep(0.15)
    for s in CBOE:
        url = f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{s}_History.csv"
        last_err = None
        b = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                b = urllib.request.urlopen(req, timeout=60).read()
                break
            except Exception as e:
                last_err = e
                time.sleep(1.5 * (attempt + 1))
        if not b:
            meta["CBOE_" + s] = {"rows": 0, "error": str(last_err) if last_err else "empty"}
            continue
        open(os.path.join(DATA, f"cboe_{s}.csv"), "wb").write(b)
        d = pd.read_csv(io.BytesIO(b))
        meta["CBOE_" + s] = {"rows": int(len(d)), "first": d.iloc[0, 0], "last": d.iloc[-1, 0]}
    try:
        b = urllib.request.urlopen(urllib.request.Request("https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500",
                                                          headers={"User-Agent": "Mozilla/5.0"}), timeout=40).read()
        open(os.path.join(DATA, "fred_SP500.csv"), "wb").write(b)
        meta["FRED_SP500"] = "ok"
    except Exception as e:
        meta["FRED_SP500"] = f"unavailable: {e}"
    json.dump(meta, open(os.path.join(DATA, "fetch_meta.json"), "w"), indent=1)
    return meta


def _quote_et_date(ts):
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        # yfinance daily bars are timezone-naive session dates.
        return t.normalize().date()
    return t.tz_convert("America/New_York").date()


def fetch_live_quote(ticker):
    """Return (price, session_date, source_note) from Yahoo, or (None, None, reason). Never invents a price."""
    import yfinance as yf
    try:
        tk = yf.Ticker(ticker)
        hist = tk.history(period="5d", interval="1m", auto_adjust=False, actions=False)
        if hist is None or len(hist) == 0:
            hist = tk.history(period="5d", interval="1d", auto_adjust=False, actions=False)
        if hist is None or len(hist) == 0:
            return None, None, "no Yahoo quote"
        px = float(hist["Close"].dropna().iloc[-1])
        if not np.isfinite(px) or px <= 0:
            return None, None, "non-positive Yahoo quote"
        session = _quote_et_date(hist["Close"].dropna().index[-1])
        return px, session, "Yahoo Finance live/last quote"
    except Exception as e:
        return None, None, f"Yahoo quote failed: {e}"


def apply_intraday_quotes(today):
    """Write today's Yahoo quotes onto daily CSVs when the quote session is today.

    Does not invent prices. CBOE daily CSVs are left unchanged; missing CBOE bars are
    handled later in build_series so the dashboard can list prior-close series.
    """
    today = pd.Timestamp(today).normalize()
    live, missed = [], []
    tickers = list(ETFS) + [t for t in YF_OTHER]
    for t in tickers:
        px, session, note = fetch_live_quote(t)
        path = os.path.join(DATA, yf_name(t))
        if px is None or session != today.date():
            missed.append({"series": t, "reason": note if px is None else f"latest Yahoo session is {session}, not {today.date()}"})
            continue
        if not os.path.exists(path):
            missed.append({"series": t, "reason": "no historical CSV to attach the live quote to"})
            continue
        d = pd.read_csv(path, index_col=0, parse_dates=True)
        d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
        row = d.iloc[-1].copy() if len(d) else None
        if today in d.index:
            if "Close" in d.columns:
                d.loc[today, "Close"] = px
            if "Adj Close" in d.columns:
                d.loc[today, "Adj Close"] = px
        else:
            new = {c: np.nan for c in d.columns}
            if "Close" in d.columns:
                new["Close"] = px
            if "Adj Close" in d.columns:
                new["Adj Close"] = px
            if "Open" in d.columns:
                new["Open"] = px
            if "High" in d.columns:
                new["High"] = px
            if "Low" in d.columns:
                new["Low"] = px
            if "Volume" in d.columns:
                new["Volume"] = 0
            if "Dividends" in d.columns:
                new["Dividends"] = 0.0
            if "Stock Splits" in d.columns:
                new["Stock Splits"] = 0.0
            d.loc[today] = new
        d = d.sort_index()
        d.to_csv(path)
        live.append({"series": t, "price": round(px, 6), "session": str(today.date()), "source": note})
        time.sleep(0.08)
    return {"live_quotes": live, "live_quote_misses": missed}

def load_yf(t):
    p = os.path.join(DATA, yf_name(t))
    if not os.path.exists(p):
        return None
    d = pd.read_csv(p, index_col=0, parse_dates=True)
    return d if len(d) else None

def load_cboe(s):
    p = os.path.join(DATA, f"cboe_{s}.csv")
    if not os.path.exists(p):
        return None
    d = pd.read_csv(p)
    if "DATE" not in d.columns:
        return None
    d["DATE"] = pd.to_datetime(d["DATE"], format="%m/%d/%Y")
    d = d.set_index("DATE")
    col = "CLOSE" if "CLOSE" in d.columns else s
    return d[col].astype(float)

def build_series(run_mode="close", today=None):
    """Return calendar, dict of aligned series, source notes, hygiene notes."""
    spy = load_yf("SPY")
    cal = spy.index[spy.index >= START]
    S, src, notes = {}, {}, {"alignment": [], "dividends": [], "cross_source": [], "gaps": [],
                             "prior_close_series": [], "live_quote_series": [],
                             "yahoo_close_pending_cboe": []}
    latest = cal.max()
    today_ts = pd.Timestamp(today).normalize() if today is not None else None
    for t in ETFS:
        d = load_yf(t)
        if d is None:
            continue
        S[t] = d["Adj Close"].reindex(cal)
        src[t] = "Yahoo Finance dividend-adjusted close"
        # dividend adjustment verification
        pc = d["Close"].shift(1)
        exp = (d["Close"] + d["Dividends"].fillna(0)) / pc - 1
        act = d["Adj Close"].pct_change()
        mism = int(((exp - act).abs() > 0.002).sum())
        recent = d[(d["Dividends"] > 0) & (d.index >= latest - pd.Timedelta(days=75))]
        for day, row in recent.iterrows():
            i = d.index.get_loc(day)
            raw = d["Close"].iloc[i] / d["Close"].iloc[i - 1] - 1
            adj = d["Adj Close"].iloc[i] / d["Adj Close"].iloc[i - 1] - 1
            notes["dividends"].append({"etf": t, "ex_date": str(day.date()), "dividend": round(float(row["Dividends"]), 4),
                                       "raw_move_pct": round(raw * 100, 2), "adjusted_move_pct": round(adj * 100, 2)})
        notes.setdefault("adj_mismatch", {})[t] = mism
    for t, key in [("^GSPC", "^GSPC"), ("HG=F", "HG=F"), ("GC=F", "GC=F"), ("AUDJPY=X", "AUDJPY=X"),
                   ("DX-Y.NYB", "DX-Y.NYB"), ("BTC-USD", "BTC-USD"), ("^MOVE", "MOVE")]:
        d = load_yf(t)
        if d is None:
            continue
        s = d["Close"]
        dropped = s.index[(s.index > latest)]
        if len(dropped):
            notes["alignment"].append(f"{key}: dropped {len(dropped)} bar(s) dated after the latest equity close ({', '.join(str(x.date()) for x in dropped)})")
        s = s[s.index <= latest]
        S[key] = s.reindex(cal)
        src[key] = "Yahoo Finance close"
        if run_mode == "intraday" and today_ts is not None and today_ts in S[key].index and pd.notna(S[key].loc[today_ts]):
            notes["live_quote_series"].append(key)
    for s_ in CBOE:
        c = load_cboe(s_)
        y_ticker = CBOE_YF.get(s_)
        y = load_yf(y_ticker) if y_ticker else None
        used_live = False
        if run_mode == "intraday" and today_ts is not None:
            cboe_has_today = c is not None and today_ts in c.index and pd.notna(c.loc[today_ts])
            y_has_today = y is not None and today_ts in y.index and pd.notna(y["Close"].reindex([today_ts]).iloc[0])
            if (not cboe_has_today) and y_has_today:
                # Prefer a same-session Yahoo quote over carrying yesterday's CBOE close.
                base = c.reindex(cal) if c is not None else pd.Series(np.nan, index=cal)
                yclose = y["Close"].copy()
                yclose.index = pd.to_datetime(yclose.index).tz_localize(None).normalize()
                S[s_] = yclose.reindex(cal)
                # Keep CBOE history where Yahoo is missing, except today which is the live quote.
                if c is not None:
                    S[s_] = S[s_].fillna(c.reindex(cal))
                    S[s_].loc[today_ts] = float(yclose.loc[today_ts])
                src[s_] = "Yahoo Finance live quote for today; CBOE official daily history CSV for prior sessions"
                notes["live_quote_series"].append(s_)
                used_live = True
            elif (not cboe_has_today) and c is not None:
                prior = c[c.index < today_ts].dropna()
                S[s_] = c[c.index <= latest].reindex(cal)
                if len(prior) and today_ts in cal:
                    S[s_].loc[today_ts] = float(prior.iloc[-1])
                    notes["prior_close_series"].append({
                        "series": s_,
                        "prior_close_date": str(prior.index[-1].date()),
                        "prior_close": round(float(prior.iloc[-1]), 4),
                        "reason": "CBOE daily CSV has not posted today's bar; Yahoo live quote unavailable",
                    })
                    src[s_] = f"CBOE official daily history CSV; {today_ts.date()} uses prior close {prior.index[-1].date()} (intraday, not a fabricated print)"
                    used_live = True
        elif run_mode == "close":
            # After the cash close, CBOE sometimes posts later than Yahoo. Fill today only.
            session = latest
            cboe_has_session = c is not None and session in c.index and pd.notna(c.loc[session])
            yclose = None
            y_has_session = False
            if y is not None and "Close" in y.columns:
                yclose = y["Close"].copy()
                yclose.index = pd.to_datetime(yclose.index).tz_localize(None).normalize()
                y_has_session = session in yclose.index and pd.notna(yclose.loc[session])
            if (not cboe_has_session) and y_has_session and c is not None:
                S[s_] = c[c.index <= latest].reindex(cal)
                S[s_].loc[session] = float(yclose.loc[session])
                note = f"Yahoo close for {session.date()}, pending Cboe official"
                src[s_] = note
                notes["yahoo_close_pending_cboe"].append({
                    "series": s_,
                    "date": str(session.date()),
                    "yahoo_close": round(float(yclose.loc[session]), 4),
                    "yahoo_ticker": y_ticker,
                    "reason": note,
                })
                used_live = True
        if not used_live:
            if c is None:
                continue
            S[s_] = c[c.index <= latest].reindex(cal)
            src[s_] = "CBOE official daily history CSV"
        # cross-check vs Yahoo where Yahoo has it
        if y is not None and c is not None and len(y) > 5:
            j = pd.concat([y["Close"], c], axis=1, keys=["y", "c"], sort=True).dropna()
            j = j[j.index >= START]
            diff = (j["y"] - j["c"]).abs()
            notes["cross_source"].append({"series": s_, "overlap_days": int(len(j)), "days_diff_gt_0.05": int((diff > 0.05).sum()),
                                          "max_abs_diff": round(float(diff.max()), 3) if len(j) else None,
                                          "latest_diff": round(float(diff.iloc[-1]), 3) if len(j) else None})
    for k, s in S.items():
        miss = s.index[s.isna()]
        miss = miss[miss >= s.first_valid_index()] if s.first_valid_index() is not None else miss
        if len(miss):
            notes["gaps"].append({"series": k, "missing_trading_days_after_start": int(len(miss)),
                                  "recent": [str(x.date()) for x in miss[-4:]]})
    return cal, S, src, notes

# ---------------------------------------------------------------- helpers
def wilder_rsi(close, n=14):
    d = close.diff()
    up = d.clip(lower=0)
    dn = -d.clip(upper=0)
    au = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    ad = dn.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = au / ad
    return 100 - 100 / (1 + rs)

def trailing_z(x):
    m = x.rolling(W, min_periods=MIN_OBS).mean()
    s = x.rolling(W, min_periods=MIN_OBS).std()
    return ((x - m) / s).clip(-3, 3)

def state_of(level, ma, chg):
    if pd.isna(level) or pd.isna(ma) or pd.isna(chg):
        return "n/a"
    above = level > ma
    rising = chg > 0
    if above and rising: return "Above and rising"
    if above and not rising: return "Rolling over"
    if not above and rising: return "Bouncing"
    return "Washing out"

def r2(x, n=2):
    return None if x is None or pd.isna(x) else round(float(x), n)

def sgn(x, n=2):
    return "n/a" if x is None or pd.isna(x) else f"{x:+.{n}f}"

# ---------------------------------------------------------------- main computation
def compute(run_mode="close", today=None):
    cal, S, src, notes = build_series(run_mode=run_mode, today=today)
    latest = cal.max()
    idx = cal
    raw, oriented, kind = {}, {}, {}
    coverage = {}
    for (i, name, pil, legs, k, inv) in INDICATORS:
        if any(l not in S for l in legs):
            coverage[i] = "no data"
            continue
        if k == "ratio":
            v = S[legs[0]] / S[legs[1]]
        elif k == "diff":
            v = S[legs[0]] - S[legs[1]]
        else:
            v = S[legs[0]].copy()
        v = v.where(np.isfinite(v))
        raw[i] = v
        oriented[i] = -v if inv else v
        kind[i] = k
        coverage[i] = "ok" if pd.notna(v.loc[latest]) else "no data on latest close"
    ids = [i for i in raw]
    pil_of = {i: p for (i, n, p, l, k, inv) in INDICATORS}
    name_of = {i: n for (i, n, p, l, k, inv) in INDICATORS}
    inv_of = {i: inv for (i, n, p, l, k, inv) in INDICATORS}

    O = pd.DataFrame({i: oriented[i] for i in ids})
    R = pd.DataFrame({i: raw[i] for i in ids})

    # z-scores
    Z = pd.DataFrame({i: trailing_z(O[i]) for i in ids})

    # daily risk moves (standardised)
    M = pd.DataFrame(index=idx, columns=ids, dtype=float)
    for i in ids:
        if kind[i] == "diff":
            mv = O[i] - O[i].shift(1)       # shift(1) = prior row on the equity calendar; NaN if either missing
        else:
            # log change of the raw positive series, sign flipped if inverted
            lg = np.log(R[i]) - np.log(R[i].shift(1))
            mv = -lg if inv_of[i] else lg
        sd = mv.rolling(W, min_periods=MIN_OBS).std()
        M[i] = mv / sd
    M = M.astype(float)

    # improving flags
    IMP20 = pd.DataFrame({i: (O[i] > O[i].shift(20)).where(O[i].notna() & O[i].shift(20).notna()) for i in ids})
    IMP15 = pd.DataFrame({i: (O[i] > O[i].shift(15)).where(O[i].notna() & O[i].shift(15).notna()) for i in ids})

    # pillar moves and scores
    PM = pd.DataFrame({p: M[[i for i in ids if pil_of[i] == p]].mean(axis=1, skipna=True) for p in PILLARS})
    PS = pd.DataFrame({p: Z[[i for i in ids if pil_of[i] == p]].mean(axis=1, skipna=True) for p in PILLARS})
    comp = PS.mean(axis=1, skipna=True)
    rai_move = PM.mean(axis=1, skipna=True)

    start2014 = idx[idx >= "2014-01-01"][0]
    def running(mv):
        out = pd.Series(np.nan, index=idx)
        seg = mv.loc[start2014:]
        out.loc[start2014:] = 100 + SCALE * seg.fillna(0).cumsum()
        return out
    RAI = running(rai_move)
    PT = pd.DataFrame({p: running(PM[p]) for p in PILLARS})
    gaps_since_2014 = {p: int(PM[p].loc[start2014:].isna().sum()) for p in PILLARS}

    # pillar-equal improving share
    def pe_share(IMP):
        parts = []
        for p in PILLARS:
            cols = [i for i in ids if pil_of[i] == p]
            sub = IMP[cols]
            avail = sub.notna().sum(axis=1)
            parts.append((sub.eq(True).sum(axis=1) / avail.where(avail > 0)))
        return pd.concat(parts, axis=1).mean(axis=1, skipna=True)
    share = pe_share(IMP20)
    imp_count = IMP20.eq(True).sum(axis=1)
    imp_avail = IMP20.notna().sum(axis=1)

    ma50 = RAI.rolling(50, min_periods=50).mean()
    ch20 = RAI - RAI.shift(20)
    regime = pd.Series(index=idx, dtype=object)
    for d in idx:
        a, b, c = RAI[d], ma50[d], ch20[d]
        s = share[d]
        if pd.isna(a) or pd.isna(b) or pd.isna(c) or pd.isna(s) or d < start2014:
            regime[d] = None
            continue
        if a > b and c > 0 and s >= 0.55:
            regime[d] = "Risk-on"
        elif a < b and c < 0 and s <= 0.45:
            regime[d] = "Risk-off"
        else:
            regime[d] = "Mixed"

    # contagion
    def avg_pair_corr(df, win=60):
        out = pd.Series(np.nan, index=df.index)
        vals = df.values
        for t in range(win - 1, len(df)):
            w = df.iloc[t - win + 1: t + 1]
            c = w.corr(min_periods=40).values
            iu = np.triu_indices_from(c, k=1)
            v = c[iu]
            v = v[np.isfinite(v)]
            if len(v):
                out.iloc[t] = v.mean()
        return out
    contag = avg_pair_corr(M.loc[start2014 - pd.Timedelta(days=120):])
    contag = contag.reindex(idx)
    xpil = avg_pair_corr(PM.loc[start2014 - pd.Timedelta(days=120):]).reindex(idx)

    # S&P
    spx = S["^GSPC"]
    rsi = wilder_rsi(spx)
    spx3 = spx / spx.shift(3) - 1

    return dict(cal=cal, S=S, src=src, notes=notes, latest=latest, ids=ids, raw=R, oriented=O, Z=Z, M=M,
                IMP20=IMP20, IMP15=IMP15, PM=PM, PS=PS, comp=comp, RAI=RAI, PT=PT, share=share,
                imp_count=imp_count, imp_avail=imp_avail, ma50=ma50, ch20=ch20, regime=regime,
                contag=contag, xpil=xpil, spx=spx, rsi=rsi, spx3=spx3, start2014=start2014,
                pil_of=pil_of, name_of=name_of, coverage=coverage, gaps=gaps_since_2014, kind=kind, inv=inv_of)
