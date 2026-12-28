#!/usr/bin/env python3
"""Fetch, compute, and publish the static CARM dashboard files.

Examples:
  python3 update.py --mode auto
  python3 update.py --mode close --force
  python3 update.py --mode intraday --force
"""
import argparse
import glob
import os
import sys
from datetime import datetime

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from carm_core import DATA, apply_intraday_quotes, fetch, yf_name, ETFS, YF_OTHER  # noqa: E402
from export_dashboard import export  # noqa: E402
from nyse_calendar import ET, is_trading_day, now_et, skip_reason  # noqa: E402
from run_carm import main as run_main  # noqa: E402


def resolve_mode(mode, when=None):
    when = when or now_et()
    if mode in ("close", "intraday"):
        return mode
    # auto: before 16:00 ET treat as an intraday snapshot; otherwise official close.
    return "intraday" if when.hour < 16 else "close"


def drop_incomplete_today(today):
    """Close-mode hygiene: if today's cash session is still open, drop today's partial bars."""
    today = pd.Timestamp(today).normalize()
    removed = []
    paths = glob.glob(os.path.join(DATA, "yf_*.csv"))
    for path in paths:
        d = pd.read_csv(path, index_col=0, parse_dates=True)
        if len(d) == 0:
            continue
        d.index = pd.to_datetime(d.index).tz_localize(None).normalize()
        if today in d.index:
            d = d[d.index != today]
            d.to_csv(path)
            removed.append(os.path.basename(path))
    return removed


def session_closed(when=None):
    when = when or now_et()
    return when.hour > 16 or (when.hour == 16 and when.minute >= 15)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["auto", "intraday", "close"], default="auto")
    ap.add_argument("--force", action="store_true", help="Run even on weekends and NYSE holidays")
    ap.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()

    when = now_et()
    reason = skip_reason(when.date())
    if reason and not args.force:
        print(f"SKIP: {reason}. No files written.")
        return 0

    mode = resolve_mode(args.mode, when)
    today = when.date()
    extra = {}
    print(f"CARM update mode={mode} force={args.force} now_et={when.strftime('%Y-%m-%d %H:%M:%S %Z')}")

    if not args.no_fetch:
        fetch()

    if mode == "close" and is_trading_day(today) and not session_closed(when):
        dropped = drop_incomplete_today(today)
        print(f"Close mode before the cash close: dropped {len(dropped)} incomplete today-bar file(s).")
    elif mode == "intraday":
        extra = apply_intraday_quotes(today)
        print(f"Intraday live quotes attached: {len(extra.get('live_quotes', []))}; misses: {len(extra.get('live_quote_misses', []))}")

    state = run_main(run_mode=mode, no_fetch=True, today=today, extra=extra)
    export(state)
    print(f"Published carm/data.json and carm/latest_report.txt for {state['data_as_of']} ({state['run_mode_label']}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
