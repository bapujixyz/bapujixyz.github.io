#!/usr/bin/env python3
"""Unit tests for the CARM schedule window and slot-satisfaction rules."""
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from schedule_gate import slot_satisfied, window_decision

ET = ZoneInfo("America/New_York")


def et(hour, minute, day=31):
    return datetime(2026, 12, day, hour, minute, tzinfo=ET)


class WindowGateTests(unittest.TestCase):
    def test_simulated_times(self):
        cases = [
            (et(12, 7), True, "intraday"),
            (et(14, 40), True, "intraday"),
            (et(15, 59), True, "intraday"),
            (et(16, 5), False, "auto"),
            (et(16, 22), False, "auto"),
            (et(17, 22), True, "close"),
            (et(20, 42), True, "close"),
            (et(23, 52), True, "close"),
            (et(0, 10), False, "auto"),
        ]
        for when, proceed, mode in cases:
            got = window_decision(when)
            self.assertEqual(got["proceed"], proceed, msg=f"{when}: {got}")
            self.assertEqual(got["mode"], mode, msg=f"{when}: {got}")

    def test_window_edges(self):
        self.assertTrue(window_decision(et(11, 55))["proceed"])
        self.assertEqual(window_decision(et(11, 55))["mode"], "intraday")
        self.assertFalse(window_decision(et(11, 54))["proceed"])
        self.assertFalse(window_decision(et(16, 59))["proceed"])
        self.assertEqual(window_decision(et(17, 0))["mode"], "close")


class IdempotencyTests(unittest.TestCase):
    def test_close_satisfies_both_slots(self):
        data = {"data_as_of": "2026-12-31", "run_mode": "close"}
        self.assertTrue(slot_satisfied(data, "2026-12-31", "close")[0])
        self.assertTrue(slot_satisfied(data, "2026-12-31", "intraday")[0])

    def test_intraday_satisfies_noon_only(self):
        data = {"data_as_of": "2026-12-31", "run_mode": "intraday"}
        self.assertTrue(slot_satisfied(data, "2026-12-31", "intraday")[0])
        self.assertFalse(slot_satisfied(data, "2026-12-31", "close")[0])

    def test_yesterday_does_not_satisfy(self):
        data = {"data_as_of": "2026-12-30", "run_mode": "close"}
        self.assertFalse(slot_satisfied(data, "2026-12-31", "close")[0])
        self.assertFalse(slot_satisfied(data, "2026-12-31", "intraday")[0])


if __name__ == "__main__":
    unittest.main()
