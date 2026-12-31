#!/usr/bin/env python3
"""Schedule-window and idempotency helpers for the CARM GitHub workflow.

Scheduled runs use America/New_York windows:
  11:55-15:59 ET -> intraday
  16:00-16:59 ET -> skip
  17:00-23:59 ET -> close
  otherwise      -> skip

A scheduled slot is already satisfied when carm/data.json is for today's ET
date and the published run_mode covers that slot. Close satisfies both slots.
Intraday satisfies only the noon slot.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, time
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
DATA_JSON = os.path.join(REPO, "carm", "data.json")

INTRADAY_START = time(11, 55)
INTRADAY_END = time(15, 59, 59)
CLOSE_START = time(17, 0)
CLOSE_END = time(23, 59, 59)


def now_et():
    return datetime.now(ET)


def parse_et(value):
    """Parse an ISO timestamp or HH:MM[:SS] as America/New_York."""
    if value is None:
        return now_et()
    text = str(value).strip()
    if "T" in text or " " in text:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=ET)
        return dt.astimezone(ET)
    parts = [int(p) for p in text.split(":")]
    while len(parts) < 3:
        parts.append(0)
    today = now_et().date()
    return datetime(today.year, today.month, today.day, parts[0], parts[1], parts[2], tzinfo=ET)


def window_decision(when=None):
    """Return proceed/mode/reason for a scheduled run at an ET datetime."""
    when = when or now_et()
    if when.tzinfo is None:
        when = when.replace(tzinfo=ET)
    else:
        when = when.astimezone(ET)
    clock = when.timetz().replace(tzinfo=None)
    stamp = when.strftime("%Y-%m-%d %H:%M:%S %Z")
    if INTRADAY_START <= clock <= INTRADAY_END:
        return {
            "proceed": True,
            "mode": "intraday",
            "reason": f"{stamp} is inside the noon window 11:55-15:59 ET",
        }
    if CLOSE_START <= clock <= CLOSE_END:
        return {
            "proceed": True,
            "mode": "close",
            "reason": f"{stamp} is inside the close window 17:00-23:59 ET",
        }
    return {
        "proceed": False,
        "mode": "auto",
        "reason": f"{stamp} is outside the scheduled windows 11:55-15:59 and 17:00-23:59 ET",
    }


def load_dashboard(path=None):
    path = path or DATA_JSON
    if not os.path.exists(path):
        return None
    with open(path) as fh:
        return json.load(fh)


def slot_satisfied(data, today, mode):
    """True when committed dashboard data already covers this scheduled slot."""
    if not data:
        return False, "no committed carm/data.json"
    as_of = data.get("data_as_of")
    run_mode = data.get("run_mode")
    today_s = str(today)
    if as_of != today_s:
        return False, f"data_as_of {as_of} is not today's ET date {today_s}"
    if mode == "close":
        if run_mode == "close":
            return True, f"close slot already satisfied by Official Close for {as_of}"
        return False, f"close window still needs an update; current run_mode is {run_mode}"
    if mode == "intraday":
        if run_mode in ("intraday", "close"):
            return True, f"noon slot already satisfied by {run_mode} data for {as_of}"
        return False, f"noon window still needs an update; current run_mode is {run_mode}"
    return False, f"unknown mode {mode}"


def write_github_output(values):
    path = os.environ.get("GITHUB_OUTPUT")
    lines = [f"{k}={v}" for k, v in values.items()]
    if path:
        with open(path, "a") as fh:
            fh.write("\n".join(lines) + "\n")
    else:
        print("\n".join(lines))


def write_step_summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a") as fh:
            fh.write(text.rstrip() + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["window", "idempotent"])
    ap.add_argument("--when", help="Simulated ET time, ISO or HH:MM")
    ap.add_argument("--mode", choices=["intraday", "close"])
    ap.add_argument("--data", default=DATA_JSON)
    args = ap.parse_args()

    if args.command == "window":
        decision = window_decision(parse_et(args.when) if args.when else None)
        print(decision["reason"])
        write_github_output({
            "proceed": "true" if decision["proceed"] else "false",
            "mode": decision["mode"],
            "reason": decision["reason"],
        })
        if not decision["proceed"]:
            write_step_summary(f"CARM schedule skip: {decision['reason']}. No update and no commit.")
        return 0

    when = parse_et(args.when) if args.when else now_et()
    mode = args.mode
    if not mode:
        raise SystemExit("--mode is required for idempotent")
    data = load_dashboard(args.data)
    done, reason = slot_satisfied(data, when.date(), mode)
    print(reason)
    write_github_output({
        "skip": "true" if done else "false",
        "reason": reason,
    })
    if done:
        write_step_summary(f"CARM schedule skip: {reason}. No update and no commit.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
