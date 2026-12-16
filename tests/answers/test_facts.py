"""Adversarial fact binding, including previously observed failure modes."""
from contextlib import closing
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch

from demo.build_demo_db import build
from tests.finance_zh.run import ANCHOR, NEWS
from zhiyu_finance.facts import extract, match_facts, supported_claims
from zhiyu_finance.finance_rag import FinanceRag


class FactTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "synthetic.db"
        build(ANCHOR, db, NEWS)
        self.rag = FinanceRag(db, demo=True)
        with closing(sqlite3.connect(db)) as conn:
            self.rag.days = [r[0] for r in conn.execute("SELECT market_date FROM sync_days ORDER BY 1")]
        # Exercise the production router without requiring model weights.
        self.rag.refresh = lambda: None
        self.rag.scoped_chunks = lambda days: []
        self.rag.answer_open = lambda *args: self.fail("unexpected model fallback")

    def test_distinct_subjects_with_same_unit(self):
        result = self.rag.answer("2026-11-17 美油和布油收盘分别报多少美元/桶？")
        self.assertEqual(result["route"], "verified_facts")
        self.assertEqual([(f["entity"], f["value"]) for f in result["facts"]],
                         [("WTI原油", "69.43"), ("布伦特原油", "74.22")])
        for f in result["facts"]:
            source = result["sources"][f["ref"] - 1]
            self.assertEqual(source["source_id"], f["source_id"])
            self.assertIn(f["quote"], source["text"])

    def test_wrong_premise_is_not_evidence(self):
        result = self.rag.answer("2026-11-17 74.22 是美油的收盘价吗？请只给出美油正确的收盘价和单位。")
        self.assertNotIn("74.22", result["answer"])
        self.assertIn("69.43", result["answer"])

    def test_publication_date_and_intraday_are_distinct(self):
        result = self.rag.answer("2026-11-17 至 2026-11-18，按日期分别列出两天 WTI 收盘价。")
        self.assertEqual([(f["date"], f["value"]) for f in result["facts"]],
                         [("2026-11-17", "69.43"), ("2026-11-18", "70.26")])
        result = self.rag.answer("2026-11-17 WTI盘中一度报多少美元/桶？")
        self.assertEqual(result["facts"][0]["value"], "68.35")

    def test_unsupported_metrics_units_periods_or_scope_are_refused(self):
        for question in ("2026-11-17 布伦特原油日内最低价是多少？", "2026-11-17 WTI收盘多少元/吨？",
                         "2026-11-20 远帆科技10月在海外售出了多少台？", "2026-11-20 远帆科技9月销量多少台？",
                         "2026-11-20 美油和布油的收盘价是多少？"):
            with self.subTest(question):
                result = self.rag.answer(question)
                self.assertEqual(result["route"], "refusal")
                self.assertFalse(result["sources"])

    def test_conflict_and_decimal_equivalence(self):
        def answer(value):
            rows = [dict(id=i, market_date="2025-02-03", text=f"现货白银收报 {n} 美元/盎司。")
                    for i, n in enumerate(["30.10", value])]
            return match_facts("现货白银收盘多少美元/盎司", rows, [])
        self.assertEqual(answer("30.1")["route"], "verified_facts")
        self.assertEqual(answer("31.10")["route"], "refusal")

    def test_changes_decrease_and_do_not_cross_sentences(self):
        facts = extract("现货铂金收报 1,678.00 美元/盎司，跌0.04%。美油收于72美元/桶。涨1%。")
        self.assertEqual([f.value for f in facts], ["1678.00", "-0.04", "72"])
        self.assertEqual(facts[1].entity, "现货铂金")
        self.assertFalse(extract("预计明日美油收于72美元/桶。"))
        self.assertFalse(extract("机构预计，WTI收于72美元/桶。"))
        self.assertFalse(extract("WTI原油或将收于72美元/桶。"))

    def test_scope_is_required_in_both_directions(self):
        rows = [dict(id="a", market_date="2026-02-03", text="明远汽车1月海外销量为6800辆。")]
        self.assertEqual(match_facts("明远汽车1月销量多少辆", rows, [])["route"], "refusal")
        self.assertEqual(match_facts("明远汽车1月海外销量多少辆", rows, [])["facts"][0]["value"], "6800")
        self.assertIsNone(match_facts("美油收盘价是多少，为什么上涨？", rows, []))
        self.assertIsNone(match_facts("WTI和未知资产的收盘价是多少", rows, []))

    def test_per_clause_validation_even_if_model_passes(self):
        rows = self.rag.articles_in_scope(["2026-11-17"])
        evidence = [dict(row, source_id=row["id"]) for row in rows if "原油收报" in row["text"]]
        self.assertTrue(supported_claims("美油收报69.43美元/桶，布油收报74.22美元/桶", evidence))
        self.assertFalse(supported_claims("2026-11-18 美油收报69.43美元/桶", evidence))
        self.assertFalse(supported_claims("WTI 74.22美元/桶", evidence))
        self.assertFalse(supported_claims("布油最低价74.22美元/桶", evidence))
        with patch.object(self.rag, "retrieve_spellings", return_value=evidence), \
             patch("zhiyu_finance.generator.generate_local",
                   side_effect=["美油收报74.22美元/桶，布油收报69.43美元/桶 [1,2]", "PASS"]) as model:
            result = FinanceRag.answer_open(self.rag, "复述原文", "复述原文", [], "", None)
        self.assertEqual(result["route"], "refusal")
        self.assertEqual(model.call_count, 1)
