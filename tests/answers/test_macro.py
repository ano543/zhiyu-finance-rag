import unittest
from unittest.mock import Mock

from zhiyu_finance.macro import supported_macro
from zhiyu_finance.snapshot import SnapshotRag, temporary_demo


class MacroTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"text": "澳大利亚8月CPI年率 3.7%，预期3.6%，前值3.2%。"},
            {"text": "澳大利亚8月核心CPI年率 3.2%，预期3.7%，前值3.5%。"},
            {"text": "澳大利亚7月失业率 3.7%，预期3.6%，前值3.2%。"},
            {"text": "加拿大8月失业率 3.7%，预期3.6%，前值3.2%。"},
        ]

    def test_missing_combination_cannot_be_assembled_from_different_rows(self):
        self.assertFalse(supported_macro("澳大利亚8月失业率多少？", self.rows))
        self.assertFalse(supported_macro("澳大利亚8月CPI月率为3.7%", self.rows))
        self.assertTrue(supported_macro("澳大利亚8月CPI同比", self.rows))
        self.assertTrue(supported_macro("加拿大8月失业率为3.7%", self.rows, check_values=True))

    def test_core_and_expected_are_not_interchangeable(self):
        for claim in ("澳大利亚8月CPI实际值为3.2%", "澳大利亚8月核心CPI实际值为3.7%",
                      "澳大利亚8月CPI市场预期3.2%", "加拿大8月失业率前值3.6%"):
            with self.subTest(claim):
                self.assertFalse(supported_macro(claim, self.rows, check_values=True))
        self.assertTrue(supported_macro("澳大利亚8月核心CPI同比 3.20%，预期3.7%，前值3.5%。",
                                       self.rows, check_values=True))

    def test_wrong_user_premise_is_not_treated_as_an_answer(self):
        self.assertTrue(supported_macro("澳大利亚8月CPI年率实际值为7%吗？", self.rows))
        self.assertTrue(supported_macro("黄金为什么上涨？", self.rows))

    def test_retrieval_guard_blocks_unrelated_percentages_before_generation(self):
        model = Mock(side_effect=AssertionError("should not generate"))
        with temporary_demo() as source:
            result = SnapshotRag(source, demo=True, completion=model).answer("美国11月失业率实际值是多少？")
        self.assertEqual(result["route"], "refusal")
        self.assertFalse(result["sources"])
        model.assert_not_called()
