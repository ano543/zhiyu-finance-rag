import json
import unittest

from .dashboard import OUT, payload
from .score import evaluate
from .run import ROOT


class DashboardTests(unittest.TestCase):
    def test_dashboard_only_contains_current_scored_synthetic_records(self):
        saved = json.loads(OUT.read_text(encoding="utf-8"))
        self.assertEqual(saved, payload(), "请执行 python -m tests.finance_zh.dashboard 更新展示数据")
        for run in saved["runs"].values():
            self.assertEqual(len(run["results"]), len(saved["cases"]))
            for item in run["results"].values():
                self.assertNotIn("seconds", item)
                self.assertTrue(set(item["cited"]) <= saved["news"].keys())

    def test_replay_record_counts_match_scoring_cli(self):
        path = ROOT / "results" / "snapshot.jsonl"
        report = evaluate([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()])
        rows = payload()["runs"]["snapshot"]["results"]
        self.assertEqual(sum(row["correct"] for row in rows.values()), report["overall"]["passed"])
        for key in ("F024", "F033", "F035", "F098", "F100"):
            with self.subTest(key=key):
                self.assertTrue(rows[key]["correct"])
