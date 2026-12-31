#!/usr/bin/env python3
import argparse, json, os, shutil, datetime as dt
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
from carm_core import *

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(REPO, "carm")
ET = ZoneInfo("America/New_York")

def fill_bitcoin_overlay(state, C, t, pos):
    """Keep overlay close and 20-day comparison populated when Yahoo BTC-USD is missing."""
    ov = state["signals"]["bitcoin_overlay"]
    if ov.get("btc_close") is not None and ov.get("btc_below_20d_avg") is not None and ov.get("btc_close_source"):
        return ov
    bm = state.get("bitcoin_models") or {}
    close = None
    ma = None
    source = None
    if bm.get("btc_price_4pm") is not None:
        close = float(bm["btc_price_4pm"])
        source = (bm.get("price_source") or "Bitstamp BTC/USD 4 p.m. New York") + (
            f" ({bm.get('as_of')})" if bm.get("as_of") else ""
        )
        ma_info = (bm.get("slow") or {}).get("btc_vs_short_ma") or {}
        if ma_info.get("ma") is not None:
            ma = float(ma_info["ma"])
        elif ov.get("btc_20d_avg") is not None:
            ma = float(ov["btc_20d_avg"])
    if close is None:
        btc = C["S"].get("BTC-USD")
        if btc is not None:
            prior = btc.loc[:t].dropna()
            if len(prior):
                close = float(prior.iloc[-1])
                source = f"Yahoo BTC-USD last valid close {prior.index[-1].date()}"
                window = prior.iloc[-20:]
                ma = float(window.mean()) if len(window) else None
    if close is None or ma is None or not np.isfinite(close) or not np.isfinite(ma):
        # Last resort: keep whatever average we have, but never compare against NaN.
        if close is not None and np.isfinite(close):
            ov["btc_close"] = r2(close)
            ov["btc_close_source"] = source
        if ov.get("btc_below_20d_avg") is None:
            ov["btc_below_20d_avg"] = False
        return ov
    ov["btc_close"] = r2(close)
    ov["btc_20d_avg"] = r2(ma)
    ov["btc_below_20d_avg"] = bool(close < ma)
    ov["btc_close_source"] = source
    return ov


def nyse_future_days(after, n):
    """Next n NYSE trading days after a date (weekdays minus known NYSE holidays 2026-2027)."""
    hol = {"2026-01-01","2026-01-19","2026-02-16","2026-04-03","2026-05-25","2026-06-19","2026-07-03",
           "2026-09-07","2026-11-26","2026-12-25","2027-01-01","2027-01-18","2027-02-15","2027-03-26",
           "2027-05-31","2027-06-18","2027-07-05","2027-09-06","2027-11-25","2027-12-24"}
    out, d = [], pd.Timestamp(after)
    while len(out) < n:
        d = d + pd.Timedelta(days=1)
        if d.weekday() < 5 and str(d.date()) not in hol:
            out.append(d)
    return out

def find_bottoms(spx, thresh, start="2014-01-01"):
    """[DEFAULT] confirmed S&P lows: close >= thresh below the prior 126-day high AND lowest close within +/-20 trading days."""
    c = spx.dropna()
    hi = c.shift(1).rolling(126, min_periods=60).max()
    dd = c / hi - 1
    lows = []
    vals = c.values
    for k in range(len(c)):
        if dd.iloc[k] > -thresh:
            continue
        lo, hi_ = max(0, k - 20), min(len(c), k + 21)
        if vals[k] <= vals[lo:hi_].min() + 1e-12 and c.index[k] >= pd.Timestamp(start):
            lows.append(c.index[k])
    # merge clusters: keep the lowest within 40 trading days
    merged = []
    for d in lows:
        if merged and c.index.get_loc(d) - c.index.get_loc(merged[-1]) <= 40:
            if c[d] < c[merged[-1]]:
                merged[-1] = d
        else:
            merged.append(d)
    return merged

def main(run_mode="close", no_fetch=False, today=None, extra=None):
    extra = extra or {}
    if not no_fetch:
        fetch()
    C = compute(run_mode=run_mode, today=today)
    cal, latest = C["cal"], C["latest"]
    ids, pil_of, name_of = C["ids"], C["pil_of"], C["name_of"]
    Z, O, M = C["Z"], C["oriented"], C["M"]
    RAI, PT, PS, comp = C["RAI"], C["PT"], C["PS"], C["comp"]
    regime, share = C["regime"], C["share"]
    IMP20, IMP15 = C["IMP20"], C["IMP15"]
    spx, rsi, spx3 = C["spx"], C["rsi"], C["spx3"]
    t = latest
    pos = cal.get_loc(t)
    def ago(n): return cal[pos - n]
    D = lambda d: str(pd.Timestamp(d).date())

    computed = [i for i in ids if C["coverage"][i] == "ok" and pd.notna(Z[i].loc[t])]
    missing = [f"{i} {name_of[i]}: {C['coverage'][i]}" for i in ids if i not in computed] + NOT_DISCLOSED
    n_cov = len(computed)

    # ---- headline
    reg = regime.loc[t]
    rai = RAI.loc[t]; ma = C["ma50"].loc[t]; c20 = C["ch20"].loc[t]
    vs50 = "above" if rai > ma else "below"
    d20 = "rising" if c20 > 0 else "falling"
    flash = [i for i in computed if Z[i].loc[t] < -1.0]
    watch = [i for i in computed if -1.0 <= Z[i].loc[t] < -0.5]
    pw = []
    for p in PILLARS:
        cols = [i for i in computed if pil_of[i] == p]
        if cols:
            pw.append(sum(1 for i in cols if Z[i].loc[t] < -1.0) / len(cols))
    pw_flash = float(np.mean(pw))

    # contagion percentile
    cont = C["contag"]
    chist = cont.loc[C["start2014"]:].dropna()
    cont_pct = float((chist <= cont.loc[t]).mean() * 100)
    xp = float(C["xpil"].loc[t])
    ps_t = PS.loc[t]
    smw = float(ps_t.max() - ps_t.min())

    # ---- pillars
    pillars = []
    for p in PILLARS:
        lvl = PT[p]
        chg20 = lvl.loc[t] - lvl.loc[ago(20)]
        prior20 = lvl.loc[ago(20)] - lvl.loc[ago(40)]
        last5 = lvl.loc[t] - lvl.loc[ago(5)]
        ma50p = lvl.rolling(50, min_periods=50).mean().loc[t]
        st = state_of(lvl.loc[t], ma50p, chg20)
        cols = [i for i in ids if pil_of[i] == p]
        avail = [i for i in cols if pd.notna(IMP20[i].loc[t])]
        imp = sum(1 for i in avail if bool(IMP20[i].loc[t]))
        spark = [r2(lvl.loc[d]) for d in cal[max(0, pos - 251): pos + 1]]
        pillars.append({"pillar": p, "score": r2(PS[p].loc[t]), "level": r2(lvl.loc[t]),
                        "chg20": r2(chg20), "prior20": r2(prior20), "last5": r2(last5),
                        "direction20": "Improving" if chg20 > 0 else "Deteriorating",
                        "state": st, "improving": imp, "total": len(avail),
                        "vs50": "above" if lvl.loc[t] > ma50p else "below",
                        "spark": spark})

    # ---- indicator table
    ind_rows = []
    for i in ids:
        z = Z[i].loc[t]
        flag = "Flashing" if z < -1 else ("Watch" if z < -0.5 else "")
        imp = IMP20[i].loc[t]
        ind_rows.append({"id": i, "name": name_of[i], "pillar": pil_of[i], "score": r2(z),
                         "flag": flag if i in computed else "no data",
                         "improving20": None if pd.isna(imp) else bool(imp),
                         "improving15": None if pd.isna(IMP15[i].loc[t]) else bool(IMP15[i].loc[t]),
                         "value": r2(C["raw"][i].loc[t], 4),
                         "inverted": C["inv"][i]})

    # ---- bottom signals
    reg_hist = regime.loc[C["start2014"]:]
    last40 = regime.iloc[pos - 39: pos + 1]
    last20 = regime.iloc[pos - 19: pos + 1]
    roff40 = int((last40 == "Risk-off").sum())
    roff20 = int((last20 == "Risk-off").sum())
    ron40 = int((last40 == "Risk-on").sum())
    trig_cond = (regime == "Risk-off").astype(float).rolling(40, min_periods=40).sum() >= 32
    trig_cond = trig_cond & regime.notna()
    starts = trig_cond & ~trig_cond.shift(1, fill_value=False)
    episodes = [D(d) for d in cal[starts]]
    last_trigger = cal[starts][-1] if starts.any() else None

    cc = [i for i in ids if i <= 9]
    def cc_count(IMP, d):
        av = [i for i in cc if pd.notna(IMP[i].loc[d])]
        return sum(1 for i in av if bool(IMP[i].loc[d])), len(av)
    cc20, cc20n = cc_count(IMP20, t)
    cc15, cc15n = cc_count(IMP15, t)
    cc20_series = IMP20[cc].eq(True).sum(axis=1)
    # stress screen: consecutive days with fewer than 5 of 9 improving (20d)
    run = 0
    k = pos
    while k >= 0 and cc20_series.iloc[k] < 5:
        run += 1; k -= 1
    # sub-index
    sub_move = C["PM"][["Credit", "Cross-asset"]].mean(axis=1, skipna=True)
    sub = pd.Series(np.nan, index=cal)
    sub.loc[C["start2014"]:] = 100 + SCALE * sub_move.loc[C["start2014"]:].fillna(0).cumsum()
    sub20 = sub - sub.shift(20)
    sub_hist = sub20.loc[C["start2014"]:].dropna()
    sub_pct = float((sub_hist <= sub20.loc[t]).mean() * 100)
    p10 = float(sub_hist.quantile(0.10))
    severe = bool(sub20.loc[t] <= p10)

    # red arrow
    cc15_series = IMP15[cc].eq(True).sum(axis=1)
    red_arrow_date = None
    if last_trigger is not None:
        seg = cal[(cal >= last_trigger)]
        for a, b in zip(seg[:-1], seg[1:]):
            if cc15_series.loc[a] >= 5 and cc15_series.loc[b] >= 5:
                red_arrow_date = b
                break
    # projection with flat prices
    proj = {"status": None, "date": None, "path": []}
    if last_trigger is None:
        proj["status"] = "no extended-panic trigger on record"
    elif red_arrow_date is not None:
        proj["status"] = f"already confirmed on {D(red_arrow_date)}"
    else:
        fut = nyse_future_days(t, 16)
        alld = list(cal) + fut
        tpos = len(cal) - 1
        counts = [(D(t), int(cc15_series.loc[t]))]
        ok_prev = cc15_series.loc[t] >= 5
        found = None
        for kf in range(1, 16):
            dpos = tpos + kf
            cnt = 0
            for i in cc:
                lb = dpos - 15
                if lb <= tpos:
                    v_lb = O[i].iloc[lb]
                else:
                    v_lb = O[i].iloc[tpos]
                v_now = O[i].iloc[tpos]
                if pd.notna(v_lb) and pd.notna(v_now) and v_now > v_lb:
                    cnt += 1
            counts.append((D(alld[dpos]), cnt))
            if ok_prev and cnt >= 5 and found is None:
                found = alld[dpos]
            ok_prev = cnt >= 5
        proj["path"] = counts
        if found is not None:
            proj["status"] = "projected"; proj["date"] = D(found)
        else:
            proj["status"] = "none within the 15-day roll-forward (flat prices make every 15d comparison a tie once the window passes today)"

    # four-step
    four = {"trigger": None, "steps": {}}
    if last_trigger is not None:
        tp = cal.get_loc(last_trigger)
        four["trigger"] = D(last_trigger)
        four["steps"]["1_trigger_32of40"] = True
        cap_day = None
        for k in range(tp, pos + 1):
            if pd.notna(spx3.iloc[k]) and spx3.iloc[k] <= -0.02:
                cap_day = cal[k]; break
        thrust_day = None
        if cap_day is not None:
            for k in range(cal.get_loc(cap_day) + 1, pos + 1):
                if pd.notna(spx3.iloc[k]) and spx3.iloc[k] >= 0.02:
                    thrust_day = cal[k]; break
        rsi_end = thrust_day if thrust_day is not None else t
        rsi_win = rsi.iloc[max(0, tp - 40): cal.get_loc(rsi_end) + 1]
        rsi_below = rsi_win[rsi_win < 30]
        four["steps"]["2_rsi_below_30"] = bool(len(rsi_below))
        four["rsi_min_in_window"] = r2(rsi_win.min(), 1)
        four["rsi_min_date"] = D(rsi_win.idxmin()) if len(rsi_win) else None
        four["steps"]["3_capitulation"] = cap_day is not None
        four["capitulation_day"] = D(cap_day) if cap_day is not None else None
        four["capitulation_3d_pct"] = r2(spx3.loc[cap_day] * 100) if cap_day is not None else None
        four["steps"]["4_thrust"] = thrust_day is not None
        four["thrust_day"] = D(thrust_day) if thrust_day is not None else None
        four["thrust_3d_pct"] = r2(spx3.loc[thrust_day] * 100) if thrust_day is not None else None
        # held-low check: lowest close from trigger to today
        seg = spx.iloc[tp: pos + 1]
        four["lowest_close_since_trigger"] = {"date": D(seg.idxmin()), "close": r2(seg.min())}
        # any later 3-day drop of 2%+ after thrust (low broken?)
        if thrust_day is not None:
            after = spx3.iloc[cal.get_loc(thrust_day) + 1: pos + 1]
            four["post_thrust_min_3d_pct"] = r2(after.min() * 100) if len(after) else None
            four["low_close_after_thrust"] = r2(spx.iloc[cal.get_loc(thrust_day): pos + 1].min())
    rsi_t = float(rsi.loc[t]); spx3_t = float(spx3.loc[t] * 100)

    # oversold reset
    ic = C["imp_count"].astype(float)
    ic10 = ic.rolling(10, min_periods=10).mean()
    n_av = int(C["imp_avail"].loc[t])
    scale = n_av / 27.0
    def reset_eval(low_thr, high_thr):
        # signal on day d if ic[d] >= high_thr and ic10 fell to <= low_thr on some day in [d-10, d-1], and RSI<=30 in prior 20 days
        sigs = []
        for k in range(pos - 60, pos + 1):
            if ic.iloc[k] >= high_thr:
                prev = ic10.iloc[k - 10:k]
                if (prev <= low_thr).any():
                    rsi_ok = bool((rsi.iloc[k - 19:k + 1] <= 30).any())
                    sigs.append({"date": D(cal[k]), "count": int(ic.iloc[k]), "rsi_filter": rsi_ok})
        armed = bool((ic10.iloc[pos - 9: pos + 1] <= low_thr).any())
        return sigs, armed
    rs_raw, armed_raw = reset_eval(12, 20)
    rs_scaled, armed_scaled = reset_eval(12 * scale, 20 * scale)
    rsi20_min = float(rsi.iloc[pos - 19: pos + 1].min())

    # reduce risk
    ron_share40 = ron40 / 40 * 100

    # early warning
    ovx2w = C["S"]["OVX"].rolling(10, min_periods=8).mean()
    lead = {}
    for i, lab in [(4, "Leveraged loans (BKLN/BIL)"), (1, "High yield (HYG/IEI)"), (5, "EM debt (EMB/IEF)"),
                   (2, "Junk vs IG (HYG/LQD)"), (19, "Breakevens (TIP/IEF)")]:
        a, b = O[i].loc[t], O[i].shift(20).loc[t]
        lead[lab] = None if pd.isna(a) or pd.isna(b) else bool(a < b)
    a, b = ovx2w.loc[t], ovx2w.shift(20).loc[t]
    lead["Oil vol 2-week avg (OVX)"] = None if pd.isna(a) or pd.isna(b) else bool(a > b)
    lead_det = sum(1 for v in lead.values() if v)
    def det(i):
        a, b = O[i].loc[t], O[i].shift(20).loc[t]
        return None if pd.isna(a) or pd.isna(b) else bool(a < b)
    vix_det = None if pd.isna(C["S"]["VIX"].loc[t]) or pd.isna(C["S"]["VIX"].shift(20).loc[t]) else bool(C["S"]["VIX"].loc[t] > C["S"]["VIX"].shift(20).loc[t])
    tip_det = det(19); smh_det = det(24)
    hi252 = float(spx.iloc[pos - 251: pos + 1].max())
    dist252 = float(spx.loc[t] / hi252 - 1) * 100
    hi_all = float(spx.loc[:t].max())
    dist_all = float(spx.loc[t] / hi_all - 1) * 100
    warn = bool(vix_det and tip_det and smh_det and dist252 >= -5.0)

    # bitcoin overlay (Yahoo BTC-USD kept for CARM indicator compatibility)
    btc = C["S"]["BTC-USD"]
    btc_window = btc.iloc[pos - 19: pos + 1]
    btc_ma20 = float(btc_window.mean()) if btc_window.notna().any() else float("nan")
    yahoo_btc_close = btc.loc[t] if t in btc.index else float("nan")
    if pd.notna(yahoo_btc_close) and pd.notna(btc_ma20):
        btc_below = bool(float(yahoo_btc_close) < float(btc_ma20))
        btc_close_source = "Yahoo BTC-USD close"
        btc_close_used = float(yahoo_btc_close)
    else:
        btc_below = None
        btc_close_source = None
        btc_close_used = None

    # washout: pillars weak
    weak = pd.DataFrame(index=cal)
    for p in PILLARS:
        lvl = PT[p]
        weak[p] = (lvl < lvl.rolling(50, min_periods=50).mean()) & ((lvl - lvl.shift(20)) < 0)
    weak_n = weak.sum(axis=1)
    weak5_40 = (weak_n >= 5).astype(int).rolling(40, min_periods=40).sum()

    # ---- graphics data
    # 35:06 who leads
    rai20 = RAI - RAI.shift(20)
    spx20 = spx / spx.shift(20) - 1
    m = pd.concat([rai20, spx20], axis=1, keys=["r", "s"]).loc["2020":].dropna()
    corr0 = float(m["r"].corr(m["s"]))
    corr_fwd = float(m["r"].corr((spx.shift(-20) / spx - 1).reindex(m.index)))
    bots8 = find_bottoms(spx, 0.08, "2020-01-01")
    bots9 = find_bottoms(spx, 0.09, "2014-01-01")
    lead_rows = []
    for b in bots8:
        bp = cal.get_loc(b)
        w0 = max(0, bp - 20); w1 = min(len(cal) - 1, bp + 20)
        seg = RAI.iloc[w0:w1 + 1]
        rl = seg.idxmin()
        lead_rows.append({"spx_low": D(b), "rai_low_nearby": D(rl),
                          "rai_lead_days": int(bp - cal.get_loc(rl))})
    leads = [r["rai_lead_days"] for r in lead_rows]

    # 35:39 washout heatmap: 40 trading days into every 9%+ low
    heat = []
    for b in bots9:
        bp = cal.get_loc(b)
        days = cal[bp - 39: bp + 1]
        row_days = []
        first4 = None
        for d in days:
            k = cal.get_loc(d)
            wk = {p: bool(weak[p].loc[d]) for p in PILLARS}
            f4 = bool(pd.notna(spx3.iloc[k]) and spx3.iloc[k] <= -0.04)
            if f4 and first4 is None:
                first4 = d
            row_days.append({"date": D(d), "weak": int(weak_n.loc[d]), "first_4pct_3d": f4})
        n5 = int(sum(1 for x in row_days if x["weak"] >= 5))
        fwd = None
        if bp + 63 < len(cal):
            fwd = r2((spx.iloc[bp + 63] / spx.iloc[bp] - 1) * 100, 1)
        heat.append({"low": D(b), "days": row_days, "days_5plus_weak": n5,
                     "group": "Washout" if n5 >= 20 else "Price drop",
                     "first_4pct_3d_drop": D(first4) if first4 is not None else None,
                     "first_4pct_lead_days": int(bp - cal.get_loc(first4)) if first4 is not None else None,
                     "spx_3m_later_pct": fwd,
                     "dd_from_126d_high_pct": r2((spx.loc[b] / spx.shift(1).rolling(126, min_periods=60).max().loc[b] - 1) * 100, 1)})
    # current 40-day window (not a confirmed low)
    cur_days = [{"date": D(d), "weak": int(weak_n.loc[d])} for d in cal[pos - 39: pos + 1]]
    cur_n5 = int(sum(1 for x in cur_days if x["weak"] >= 5))

    # history for dashboard (weekly? daily since 2014)
    hist = []
    for d in cal[cal >= C["start2014"]]:
        hist.append({"date": D(d), "rai": r2(RAI.loc[d]), "rai_ma50": r2(C["ma50"].loc[d]),
                     "spx": r2(spx.loc[d]), "regime": regime.loc[d],
                     "improving_share": r2(share.loc[d] * 100, 1), "improving_count": int(C["imp_count"].loc[d]),
                     "composite": r2(C["comp"].loc[d]),
                     **{SHORT[p]: r2(PT[p].loc[d]) for p in PILLARS}})
    regime_stats = {}
    for rg in ["Risk-on", "Mixed", "Risk-off"]:
        mask = regime == rg
        fwd = (spx.shift(-65) / spx - 1)
        ok = mask & fwd.notna() & (cal >= C["start2014"])
        regime_stats[rg] = {"share_of_days_pct": r2(mask[cal >= C["start2014"]].mean() * 100, 1),
                            "spx_higher_13w_later_pct": r2((fwd[ok] > 0).mean() * 100, 1), "n": int(ok.sum())}

    # hygiene: second source for S&P and outlier check
    hyg = C["notes"]
    fred_note = "FRED S&P 500 not available"
    fp = os.path.join(DATA, "fred_SP500.csv")
    if os.path.exists(fp):
        f = pd.read_csv(fp, index_col=0, parse_dates=True).iloc[:, 0]
        f = pd.to_numeric(f, errors="coerce")
        j = pd.concat([spx, f], axis=1, keys=["yf", "fred"], sort=True).dropna()
        dd = (j["yf"] / j["fred"] - 1).abs()
        fred_note = (f"FRED SP500 vs Yahoo ^GSPC: {len(j)} overlapping days, max abs diff {dd.max()*100:.3f}%, "
                     f"days >0.1%: {int((dd > 0.001).sum())}; FRED last date {D(f.dropna().index.max())}")
    # outliers in indicator ratios over last 120 trading days: |move z| > 6 vs trailing std
    outliers = []
    for i in ids:
        mv = M[i].iloc[pos - 119: pos + 1]
        for d, v in mv[mv.abs() > 6].items():
            outliers.append({"indicator": f"{i} {name_of[i]}", "date": D(d), "std_moves": r2(v, 1)})

    now_et = dt.datetime.now(ET)
    prior_close = C["notes"].get("prior_close_series", [])
    live_quotes = extra.get("live_quotes") or [{"series": s} for s in C["notes"].get("live_quote_series", [])]
    state = {
        "data_as_of": D(t),
        "generated_at": now_et.strftime("%Y-%m-%d %H:%M ET"),
        "updated_at_et": now_et.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "run_mode": run_mode,
        "run_mode_label": "Intraday Snapshot (Noon ET)" if run_mode == "intraday" else "Official Close",
        "prior_close_series": prior_close,
        "live_quote_series": live_quotes,
        "live_quote_misses": extra.get("live_quote_misses") or [],
        "disclaimer": "Live CARM rebuild using the portable spec [DEFAULT] fill-ins. These are not Jordi Visser's proprietary numbers.",
        "coverage": {"computed": n_cov, "of": 27, "missing": missing},
        "regime": {"label": reg, "rai_vs_50d": vs50, "rai_20d": d20, "improving_share_pillar_equal_pct": r2(share.loc[t] * 100, 1),
                   "improving_count": int(C["imp_count"].loc[t]), "improving_available": n_av},
        "rai": {"level": r2(rai), "ma50": r2(ma), "diff_vs_50d": r2(rai - ma), "chg20": r2(c20), "scale": SCALE,
                "chg20_prior": r2(RAI.loc[ago(20)] - RAI.loc[ago(40)]), "last5": r2(rai - RAI.loc[ago(5)]),
                "state": state_of(rai, ma, c20)},
        "composite": {"score": r2(comp.loc[t]), "flashing": len(flash), "watch": len(watch),
                      "pillar_weighted_flashing_pct": r2(pw_flash * 100, 1)},
        "contagion": {"avg_pairwise_corr_60d": r2(cont.loc[t], 3), "percentile_since_2014": r2(cont_pct, 1)},
        "cross_pillar_corr_60d": r2(xp, 3),
        "strongest_minus_weakest_pillar_score": r2(smw),
        "pillars": pillars,
        "indicators": ind_rows,
        "signals": {
            "risk_off_days_last40": roff40, "risk_off_days_last20": roff20,
            "extended_panic_episodes": episodes, "latest_trigger": D(last_trigger) if last_trigger is not None else None,
            "trigger_condition_today": bool(trig_cond.loc[t]),
            "cc_improving_20d": cc20, "cc_improving_20d_available": cc20n,
            "cc_improving_15d": cc15, "cc_improving_15d_available": cc15n,
            "cc_stress_run_days_below5": run,
            "cc_subindex_20d_change": r2(sub20.loc[t]), "cc_subindex_20d_percentile": r2(sub_pct, 1),
            "cc_severity_p10_threshold": r2(p10), "cc_severe": severe,
            "red_arrow_date": D(red_arrow_date) if red_arrow_date is not None else None,
            "red_arrow_projection": proj,
            "four_step": four, "spx_rsi14": r2(rsi_t, 1), "spx_3d_change_pct": r2(spx3_t),
            "oversold_reset": {"improving_count_today": int(ic.loc[t]), "avg10": r2(ic10.loc[t], 1),
                               "available": n_av, "armed_raw_thresholds": armed_raw, "signals_last60_raw": rs_raw,
                               "scaled_low_thr": r2(12 * scale, 2), "scaled_high_thr": r2(20 * scale, 2),
                               "armed_scaled_thresholds": armed_scaled, "signals_last60_scaled": rs_scaled,
                               "rsi_min_prior20": r2(rsi20_min, 1), "rsi_filter_met": bool(rsi20_min <= 30)},
            "reduce_risk": {"risk_on_share_last40_pct": r2(ron_share40, 1), "spx_rsi14": r2(rsi_t, 1)},
            "early_warning": {"lead_six": lead, "lead_six_deteriorating": lead_det,
                              "warning_flag": warn, "vix_deteriorating": vix_det, "tip_ief_deteriorating": tip_det,
                              "smh_spy_deteriorating": smh_det, "spx_dist_from_252d_high_pct": r2(dist252),
                              "spx_dist_from_high_since_2013_pct": r2(dist_all), "spx_close": r2(spx.loc[t])},
            "bitcoin_overlay": {"risk_off_days_last20": roff20, "carm_exit_count_threshold": 12,
                                "btc_close": r2(btc_close_used), "btc_20d_avg": r2(btc_ma20), "btc_below_20d_avg": btc_below,
                                "btc_close_source": btc_close_source,
                                "note": "See the Bitcoin models section for the fast, slow, and combined rebuilds. This overlay still reports the CARM 12-of-20 count and a 20-day BTC average."},
            "washout": {"pillars_weak_today": int(weak_n.loc[t]), "days_with_5plus_weak_last40": cur_n5,
                        "weak_pillars_today": [p for p in PILLARS if bool(weak[p].loc[t])]},
        },
        "graphics": {"who_leads": {"corr_same_day_20d_changes_since_2020": r2(corr0, 2),
                                   "corr_rai20_vs_spx_next20_since_2020": r2(corr_fwd, 2),
                                   "bottoms_8pct_since_2020": lead_rows,
                                   "median_rai_lead_days": float(np.median(leads)) if leads else None},
                     "washout_heatmap": heat, "current_window": cur_days},
        "regime_stats_own": regime_stats,
        "history": hist,
        "sources": C["src"],
        "hygiene": {**hyg, "fred_cross_check": fred_note, "outliers_last120d_gt6sd": outliers,
                    "pillar_gap_days_since_2014": C["gaps"]},
        "defaults": list(DEFAULTS),
        "bitcoin_models": None,
    }

    try:
        from btc_models import compute_bitcoin_models, BTC_DEFAULTS
        state["bitcoin_models"] = compute_bitcoin_models(C, run_mode=run_mode, today=today)
        state["defaults"] = list(DEFAULTS) + list(BTC_DEFAULTS)
        bm = state["bitcoin_models"]
        ov = state["signals"]["bitcoin_overlay"]
        if bm.get("btc_price_4pm") is not None:
            ov["btc_4pm"] = bm["btc_price_4pm"]
            ov["btc_4pm_source"] = bm.get("price_source")
            ma = (bm.get("slow") or {}).get("btc_vs_short_ma") or {}
            if ma.get("ma") is not None:
                ov["btc_20d_avg_4pm"] = ma["ma"]
                ov["btc_below_20d_avg_4pm"] = ma.get("at_or_below")
    except Exception as e:
        state["bitcoin_models"] = {"error": str(e), "disclaimer": "Bitcoin models failed this run; CARM output is unchanged."}
        print("Bitcoin models failed:", e)

    fill_bitcoin_overlay(state, C, t, pos)

    # changes since last report
    os.makedirs(OUT, exist_ok=True)
    prev_path = os.path.join(HERE, "latest_state.json")
    changes = []
    if os.path.exists(prev_path):
        try:
            P = json.load(open(prev_path))
            if P.get("data_as_of") != state["data_as_of"]:
                changes.append(f"Previous report was for {P.get('data_as_of')}.")
                if P["regime"]["label"] != reg: changes.append(f"Regime {P['regime']['label']} -> {reg}.")
                changes.append(f"RAI {P['rai']['level']} -> {state['rai']['level']}; composite {P['composite']['score']} -> {state['composite']['score']}.")
                changes.append(f"Flashing {P['composite']['flashing']} -> {len(flash)}; watch {P['composite']['watch']} -> {len(watch)}.")
            else:
                changes.append(f"Re-run for the same close ({state['data_as_of']}); previous snapshot archived.")
            # Keep only the previous snapshot in memory for the change log; do not archive copies in the repo.
        except Exception as e:
            changes.append(f"Previous snapshot unreadable: {e}")
    else:
        changes.append("No previous report; this is the first run.")
    state["changes_since_last_report"] = changes

    report = render(state)
    open(os.path.join(OUT, "latest_report.txt"), "w").write(report)
    json.dump(state, open(prev_path, "w"), indent=1, default=str)
    print(report)
    return state

def render(s):
    L = []
    g = s["signals"]
    L.append(f"CROSS-ASSET RISK MONITOR, data as of {s['data_as_of']}")
    L.append(f"Run mode: {s.get('run_mode_label', s.get('run_mode', 'close'))} | Updated: {s.get('updated_at_et', s.get('generated_at'))}")
    L.append("Rebuild note: [DEFAULT] spec fill-ins; not Jordi Visser's proprietary numbers.")
    L.append(f"Coverage: {s['coverage']['computed']}/27 indicators computed; missing: " + "; ".join(s["coverage"]["missing"]))
    pcs = s.get("prior_close_series") or []
    if pcs:
        L.append("Prior-close series used for this snapshot (not today's official print): " +
                 "; ".join(f"{x['series']} from {x['prior_close_date']}" for x in pcs))
    r = s["regime"]
    L.append(f"Regime: {r['label']} (vs 50-day: {r['rai_vs_50d']}, 20-day: {r['rai_20d']}, improving: {r['improving_share_pillar_equal_pct']}% pillar-equal; {r['improving_count']}/{r['improving_available']} raw count)")
    a = s["rai"]
    L.append(f"RAI: {a['level']}, {sgn(a['diff_vs_50d'])} vs 50-day, 20-day change {sgn(a['chg20'])}")
    c = s["composite"]
    L.append(f"Composite score: {sgn(c['score'])} | Flashing: {c['flashing']} | Watch: {c['watch']} | Pillar-weighted flashing: {c['pillar_weighted_flashing_pct']}%")
    L.append(f"Contagion: {s['contagion']['avg_pairwise_corr_60d']} ({s['contagion']['percentile_since_2014']}th percentile) | Cross-pillar corr: {s['cross_pillar_corr_60d']} [DEFAULT] | Strongest minus weakest: {s['strongest_minus_weakest_pillar_score']} [DEFAULT]")
    L.append("")
    L.append(f"{'Pillar':<14}{'Score':>7}{'20d change':>12}{'Prior 20d':>11}{'Last 5d':>9}  {'State':<18}{'Improving/total'}")
    for p in s["pillars"]:
        L.append(f"{SHORT[p['pillar']]:<14}{sgn(p['score']):>7}{sgn(p['chg20']):>12}{sgn(p['prior20']):>11}{sgn(p['last5']):>9}  {p['state']:<18}{p['improving']}/{p['total']} ({p['direction20']})")
    L.append("")
    fw = [x for x in s["indicators"] if x["flag"] in ("Flashing", "Watch")]
    if fw:
        L.append("Flashing and watch list: " + "; ".join(
            f"{x['name']} {sgn(x['score'])} ({x['flag']}, 20d {'improving' if x['improving20'] else 'deteriorating'})" for x in sorted(fw, key=lambda x: x['score'])))
    else:
        L.append("Flashing and watch list: none")
    L.append("")
    L.append("Signals")
    L.append(f"- Risk-off days in last 40: {g['risk_off_days_last40']} (trigger at 32) | in last 20: {g['risk_off_days_last20']} (CARM at 12)")
    L.append(f"  Extended-panic trigger condition met today: {'yes' if g['trigger_condition_today'] else 'no'}; latest episode start: {g['latest_trigger']}; episodes marked since 2014: {', '.join(g['extended_panic_episodes'])}")
    L.append(f"- Credit + cross-asset improving: {g['cc_improving_20d']}/{g['cc_improving_20d_available']} on 20 days, {g['cc_improving_15d']}/{g['cc_improving_15d_available']} on 15 days (red arrow at 5, 2 days)")
    L.append(f"  Stress screen: {g['cc_stress_run_days_below5']} consecutive day(s) with fewer than 5 of 9 improving (20d). Severity screen: sub-index 20d change {sgn(g['cc_subindex_20d_change'])}, {g['cc_subindex_20d_percentile']}th percentile since 2014 (10th pct = {g['cc_severity_p10_threshold']}) [DEFAULT]; severe: {'yes' if g['cc_severe'] else 'no'}")
    pr = g["red_arrow_projection"]
    ptxt = pr["date"] if pr["date"] else pr["status"]
    if pr["path"]:
        ptxt += " | path: " + ", ".join(f"{d}: {n}" for d, n in pr["path"])
    L.append(f"- Red-arrow projection with flat prices: {ptxt}")
    f = g["four_step"]
    if f["trigger"]:
        st = f["steps"]
        parts = [f"1 trigger {f['trigger']}: met",
                 f"2 RSI<30 in window: {'met' if st['2_rsi_below_30'] else 'not met'} (min {f['rsi_min_in_window']} on {f['rsi_min_date']})",
                 f"3 capitulation: {'met ' + f['capitulation_day'] + ' (' + sgn(f['capitulation_3d_pct']) + '%)' if st['3_capitulation'] else 'not met'}",
                 f"4 thrust: {'met ' + f['thrust_day'] + ' (' + sgn(f['thrust_3d_pct']) + '%)' if st['4_thrust'] else 'not met'}"]
        L.append("- Four-step: " + "; ".join(parts) + f"; S&P RSI14 {g['spx_rsi14']}, 3-day change {sgn(g['spx_3d_change_pct'])}%")
        L.append(f"  Lowest S&P close since trigger: {f['lowest_close_since_trigger']['close']} on {f['lowest_close_since_trigger']['date']}" +
                 (f"; lowest close since thrust {f['low_close_after_thrust']}" if f.get('low_close_after_thrust') is not None else ""))
    else:
        L.append(f"- Four-step: no trigger on record; S&P RSI14 {g['spx_rsi14']}, 3-day change {sgn(g['spx_3d_change_pct'])}%")
    o = g["oversold_reset"]
    L.append(f"- Oversold reset: 10-day avg improving {o['avg10']} (of {o['available']}), today's count {o['improving_count_today']}, RSI condition {'met' if o['rsi_filter_met'] else 'not met'} (min RSI prior 20d {o['rsi_min_prior20']}); setup armed (avg<=12 in last 10d): {'yes' if o['armed_raw_thresholds'] else 'no'}; signals in last 60d: {', '.join(x['date'] + (' RSI ok' if x['rsi_filter'] else ' RSI filter failed') for x in o['signals_last60_raw']) or 'none'}; scaled thresholds {o['scaled_low_thr']}/{o['scaled_high_thr']} [DEFAULT]: armed {'yes' if o['armed_scaled_thresholds'] else 'no'}, signals {', '.join(x['date'] for x in o['signals_last60_scaled']) or 'none'}")
    rr = g["reduce_risk"]
    L.append(f"- Reduce-risk check: Risk-on share of last 40 {rr['risk_on_share_last40_pct']}%, S&P RSI {rr['spx_rsi14']}")
    e = g["early_warning"]
    vix_txt = "VIX data missing" if e["vix_deteriorating"] is None else ("VIX det. yes" if e["vix_deteriorating"] else "VIX det. no")
    L.append(f"- Early warning: lead-six deteriorating {e['lead_six_deteriorating']}/6 ({', '.join(k for k, v in e['lead_six'].items() if v) or 'none'}); warning flag {'on' if e['warning_flag'] else 'off'} ({vix_txt}, TIP/IEF det. {'yes' if e['tip_ief_deteriorating'] else 'no'}, SMH/SPY det. {'yes' if e['smh_spy_deteriorating'] else 'no'}); S&P distance from high {sgn(e['spx_dist_from_252d_high_pct'])}% vs 252d high, {sgn(e['spx_dist_from_high_since_2013_pct'])}% vs high since 2013")
    b = g["bitcoin_overlay"]
    side = "n/a" if b.get("btc_below_20d_avg") is None else ("below" if b["btc_below_20d_avg"] else "above")
    L.append(f"- Bitcoin CARM overlay: Risk-off days in last 20: {b['risk_off_days_last20']} (exit count threshold 12); {b.get('btc_close_source') or 'BTC'} {side} its 20-day average ({b['btc_close']} vs {b['btc_20d_avg']}) [DEFAULT trend proxy, not Visser's]")
    bm = s.get("bitcoin_models") or {}
    if bm.get("error"):
        L.append(f"- Bitcoin models: failed this run ({bm['error']})")
    elif bm.get("fast"):
        L.append(f"- Bitcoin models ({'provisional' if bm.get('provisional') else 'official'} {bm.get('as_of')} 16:00 NY, {bm.get('btc_price_4pm')}): "
                 f"fast {bm['fast']['action']} {bm['fast']['prev_target_pct']}% -> {bm['fast']['target_pct']}% (score {bm['fast']['score']}); "
                 f"slow {bm['slow']['state']} {bm['slow']['position_pct']}%; agreement {bm['combined']['agreement']['state']} {bm['combined']['agreement']['target_pct']}%. "
                 f"Rebuild with [DEFAULT] fill-ins; hypothetical, not investment advice.")
    w = g["washout"]
    L.append(f"- Washout context: {w['pillars_weak_today']} of 6 pillars weak today; {w['days_with_5plus_weak_last40']} of last 40 days had 5+ pillars weak")
    L.append("")
    L.append("What changed since the last report: " + " ".join(s["changes_since_last_report"]))
    L.append("Defaults used and data caveats:")
    for d in s["defaults"]:
        L.append("  * " + d)
    srcs = sorted(set(s["sources"].values()))
    L.append("  * Sources: " + "; ".join(srcs) + ". CBOE official CSVs used for VIX, VIX3M, VVIX, VXN, RVX, OVX, VIXEQ, COR1M, COR3M; MOVE from Yahoo (^MOVE).")
    h = s["hygiene"]
    L.append("  * Dividend adjustment: " + ", ".join(f"{k} mismatches {v}" for k, v in h.get("adj_mismatch", {}).items()))
    L.append("  * " + h["fred_cross_check"])
    for x in h.get("yahoo_close_pending_cboe") or []:
        L.append(f"  * {x['series']}: {x['reason']} ({x['yahoo_ticker']} {x['yahoo_close']})")
    for x in h["cross_source"]:
        L.append(f"  * CBOE vs Yahoo {x['series']}: overlap {x['overlap_days']}, days differing >0.05: {x['days_diff_gt_0.05']}, latest diff {x['latest_diff']}")
    for x in h["alignment"]:
        L.append("  * " + x)
    for x in h["gaps"]:
        L.append(f"  * Gap: {x['series']} missing {x['missing_trading_days_after_start']} trading day(s) after its start (recent: {', '.join(x['recent'])}); left missing, not filled")
    L.append(f"  * Outliers >6 std moves in last 120 trading days: " + ("; ".join(f"{x['indicator']} {x['date']} {x['std_moves']}" for x in h["outliers_last120d_gt6sd"]) or "none"))
    L.append("")
    L.append("Reference only (Visser's video figures, NOT computed here): dashboard as of 23 Dec 2026 composite +0.11 (Neutral), 5 of 27 flashing, 1 watch, pillar-weighted 17%, contagion 0.18 (59th pct), cross-pillar 0.50, strongest minus weakest 2.29, Mixed; pillar 20d changes credit -7.6, equity vol +0.5, dispersion -3.6, rates -0.9, factor -0.7, cross-asset -8.0.")
    return "\n".join(L) + "\n"

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--mode", choices=["close", "intraday"], default="close")
    args = ap.parse_args()
    main(run_mode=args.mode, no_fetch=args.no_fetch)
