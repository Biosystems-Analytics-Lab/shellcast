#!/usr/bin/env python3
"""Unit tests for the saved-data developer alert."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
sys.path.append(os.path.join(os.path.dirname(__file__), "../.."))

import check_saved  # noqa: E402
import utils  # noqa: E402
from fl_pqpf.tp_xmrg import missing_tp_file_names  # noqa: E402


def _inventory(missing_name=None, stamp="12222026"):
    present = {
        "tpxmrg_name": f"xmrg{stamp}05z.grb",
        "exists": True,
    }
    missing = {
        "tpxmrg_name": missing_name or f"xmrg{stamp}12z.grb",
        "exists": missing_name is None,
    }
    return [
        {"day": 1, "values": [present, missing], "check": missing_name is None},
        {
            "day": 6,
            "values": [{"tpxmrg_name": "xmrg1216202606z.grb", "exists": False}],
            "check": False,
        },
    ]


class TestDescribeProblems(unittest.TestCase):
    def test_includes_reason_when_recorded(self):
        problems = check_saved.describe_problems(
            {"FL": 0, "NC": 149},
            {"FL": "1"},
            {"FL": "XMRG file not found on NOAA FTP: xmrg1221202612z.grb"},
        )
        self.assertEqual(len(problems), 1)
        self.assertIn(
            "FL: no probabilities saved today (script exit code 1).",
            problems[0],
        )
        self.assertIn(
            "Why: XMRG file not found on NOAA FTP: xmrg1221202612z.grb",
            problems[0],
        )

    def test_omits_why_when_no_reason(self):
        problems = check_saved.describe_problems({"SC": 0}, {})
        self.assertEqual(problems, ["SC: no probabilities saved today."])


class TestMissingXmrgFiles(unittest.TestCase):
    def test_lists_missing_files_in_days_1_to_5(self):
        names = missing_tp_file_names(_inventory("xmrg1221202612z.grb"))
        self.assertEqual(names, ["xmrg1221202612z.grb"])

    def test_inventory_today_and_reason(self):
        inventory = _inventory("xmrg1221202612z.grb")
        self.assertTrue(check_saved.inventory_is_today(inventory, today="12222026"))
        self.assertFalse(check_saved.inventory_is_today(inventory, today="12232026"))


class TestRunProblemFile(unittest.TestCase):
    def test_reads_only_todays_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "fl_problem.txt")
            with patch.object(utils, "problem_path", return_value=path):
                utils.record_run_problem(
                    "XMRG processing failed. XMRG file not found on NOAA FTP: "
                    "xmrg1221202612z.grb",
                    "FL",
                )
                self.assertIn("xmrg1221202612z.grb", utils.read_run_problem("FL"))
                self.assertIsNone(utils.read_run_problem("FL", today="1999-01-01"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
