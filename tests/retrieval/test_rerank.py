import json
import unittest
from unittest.mock import Mock, patch

from tests.finance_zh.run import ROOT
from .compare_rerank import compare
from zhiyu_finance.facts import match_facts
from zhiyu_finance.finance_rag import FinanceRag
from zhiyu_finance.rerank import rerank
from zhiyu_finance.snapshot import SnapshotRag, temporary_demo


class RerankTests(unittest.TestCase):
    def test_same_order_inside_ties_and_no_input_mutation(self):
        rows = [{"text": s} for s in (
            "美油盘中报 60 美元/桶。", "布油收于 68 美元/桶。",
            "美油收报 62 美元/桶。", "美油收于 61 美元/桶。")]
        new = rerank("68 是美油收盘价吗？", rows)
        self.assertEqual(new, rows[2:] + rows[:2])
        self.assertEqual(rerank("油价为什么上涨？", rows), rows)
        self.assertEqual({id(r) for r in rows}, {id(r) for r in new})

    def test_release_frequency(self):
        rows = [{"text": "加拿大5月CPI年率 1.2%，预期1.1%。"},
                {"text": "加拿大5月CPI月率 0.1%，预期0.2%。"}]
        self.assertEqual(rerank("加拿大5月CPI环比是多少", rows), rows[::-1])

    def test_unit_priority_cannot_hide_conflicting_facts(self):
        rows = [dict(id="a", market_date="2031-02-07", text="美油收于71元/桶。"),
                dict(id="b", market_date="2031-02-07", text="美油收于70美元/桶。")]
        question = "WTI收盘价是多少美元/桶？"
        ordered = rerank(question, rows)
        self.assertEqual(ordered, rows[::-1])
        self.assertEqual(match_facts(question, ordered, [])["route"], "refusal")

    def test_product_scope_and_reporting_period_have_to_match_one_statement(self):
        rows = [{"text": text} for text in ("星云汽车7月销量为8500辆。", "星云汽车6月海外销量为900辆。",
                                          "星云汽车7月海外销量为950辆。")]
        self.assertEqual(rerank("星云汽车7月海外销量多少辆？", rows), [rows[2], *rows[:2]])

    def test_invalid_quote_unit_does_not_gain_priority_or_hide_a_conflict(self):
        rows = [dict(id="u1", market_date="2031-02-07", text="伦铜收于9200吨。"),
                dict(id="u2", market_date="2031-02-07", text="伦铜收于9100美元/吨。")]
        ordered = rerank("伦铜当日报多少？", rows)
        self.assertEqual(ordered, rows[::-1])
        result = match_facts("伦铜当日报多少？", ordered, [])
        self.assertEqual(result["route"], "refusal")
        self.assertIn("冲突", result["answer"])

    def test_open_question_still_requires_review_and_cites_post_rerank_reference(self):
        query = "美油收盘价是多少，为什么上涨？"
        rows = [
            dict(source_id="morning", published_at="2026-11-29", title="", text="美油早盘报62美元/桶。"),
            dict(source_id="close", published_at="2026-11-29", title="", text="美油收于64美元/桶。快讯将上涨归因于减产。"),
        ]
        model = Mock(side_effect=["美油收于64美元/桶。快讯将上涨归因于减产。 [1]", "PASS"])
        with temporary_demo() as db:
            rag = SnapshotRag(db, demo=True, completion=model, rerank_mode="fields")
            with patch.object(rag, "_candidates", return_value=rows):
                result = rag.answer(query)
        self.assertEqual(result["route"], "evidence_answer")
        self.assertEqual(model.call_count, 2)
        prompt = model.call_args_list[0].args[0]
        self.assertIn(query, prompt)
        self.assertLess(prompt.index("64美元/桶"), prompt.index("62美元/桶"))
        self.assertEqual([(s["ref"], s["source_id"]) for s in result["sources"]], [(1, "close")])

    def test_second_subject_is_not_discarded_to_manufacture_a_match(self):
        rows = [{"text": "布伦特原油收报74美元/桶。"}, {"text": "美油收报64美元/桶。"}]
        self.assertEqual(rerank("美油收盘价是多少，为什么布油上涨？", rows), rows)

    def test_opt_in_uses_existing_retriever(self):
        rows = [{"text": "沪指收报3100点。"}, {"text": "深证成指收报10300点。"}]
        for mode, expected in (("none", rows), ("fields", rows[::-1])):
            rag = FinanceRag(rerank_mode=mode)
            with patch.object(rag, "retrieve", return_value=rows):
                self.assertEqual(rag.retrieve_spellings("深证成指收盘多少点", [], []), expected)
        with self.assertRaises(ValueError):
            FinanceRag(rerank_mode="unknown")

    def test_saved_comparison_recomputes_and_preserves_recall(self):
        expected = json.loads((ROOT / "results" / "rerank.json").read_text(encoding="utf-8"))
        for name in ("verified", "snapshot"):
            result = compare(ROOT / "results" / (name + ".jsonl"))
            self.assertEqual(result, expected[name])
            self.assertEqual(result["original"]["recall@6"], result["reranked"]["recall@6"])
