#!/usr/bin/env python3
"""Write the static dashboard payload to carm/data.json."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(REPO, "carm")
SHORTS = ["Credit", "Equity vol", "Dispersion", "Rates", "Factor", "Cross-asset"]


def slim(x):
    return [x["date"], x["rai"], x["rai_ma50"], x["spx"], x["regime"], x["improving_share"], x["improving_count"],
            x["Credit"], x["Equity vol"], x["Dispersion"], x["Rates"], x["Factor"], x["Cross-asset"]]


def series_from_history(rows):
    out = {k: [] for k in ["dates", "rai", "rai_ma50", "spx", "regime", "improving_share", "improving_count"] + SHORTS}
    for x in rows:
        out["dates"].append(x["date"])
        out["rai"].append(x["rai"])
        out["rai_ma50"].append(x["rai_ma50"])
        out["spx"].append(x["spx"])
        out["regime"].append(x["regime"])
        out["improving_share"].append(x["improving_share"])
        out["improving_count"].append(x["improving_count"])
        for k in SHORTS:
            out[k].append(x[k])
    return out


def export(state=None):
    s = state or json.load(open(os.path.join(HERE, "latest_state.json")))
    h = s["history"]
    wk = [x for i, x in enumerate(h) if i % 5 == 0 or i == len(h) - 1]
    heat = []
    for r in s["graphics"]["washout_heatmap"]:
        heat.append({k: r[k] for k in r if k != "days"} | {
            "weak": [d["weak"] for d in r["days"]],
            "drop4": [i for i, d in enumerate(r["days"]) if d["first_4pct_3d"]],
            "start": r["days"][0]["date"],
        })
    keys = ["data_as_of", "generated_at", "updated_at_et", "run_mode", "run_mode_label",
            "prior_close_series", "live_quote_series", "live_quote_misses", "disclaimer",
            "coverage", "regime", "rai", "composite", "contagion",
            "cross_pillar_corr_60d", "strongest_minus_weakest_pillar_score", "pillars", "indicators",
            "signals", "regime_stats_own", "changes_since_last_report", "defaults", "sources",
            "bitcoin_models"]
    out = {k: s.get(k) for k in keys}
    out["hygiene"] = {
        "fred_cross_check": s.get("hygiene", {}).get("fred_cross_check"),
        "alignment": s.get("hygiene", {}).get("alignment", []),
        "gaps": s.get("hygiene", {}).get("gaps", []),
        "prior_close_series": s.get("prior_close_series") or [],
        "yahoo_close_pending_cboe": s.get("hygiene", {}).get("yahoo_close_pending_cboe", []),
        "cross_source": s.get("hygiene", {}).get("cross_source", []),
        "outliers_last120d_gt6sd": s.get("hygiene", {}).get("outliers_last120d_gt6sd", []),
    }
    out["weekly"] = [slim(x) for x in wk]
    out["daily_recent"] = [slim(x) for x in h[-504:]]
    out["daily_2020"] = [slim(x) for x in h if x["date"] >= "2020-01-01"]
    out["history_weekly"] = series_from_history(wk)
    out["history_2y"] = series_from_history(h[-504:])
    out["history_3m"] = series_from_history(h[-63:])
    out["history_2020"] = series_from_history([x for x in h if x["date"] >= "2020-01-01"])
    out["who_leads"] = s["graphics"]["who_leads"]
    out["heat"] = heat
    out["current_window"] = [d["weak"] for d in s["graphics"]["current_window"]]
    out["current_window_start"] = s["graphics"]["current_window"][0]["date"]
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "data.json")
    json.dump(out, open(path, "w"), separators=(",", ":"), default=str)
    print("wrote", path, "bytes", os.path.getsize(path))
    return path


if __name__ == "__main__":
    export()
