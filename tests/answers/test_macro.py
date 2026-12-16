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

    def test_revision_fields_are_not_interchangeable_in_generated_claims(self):
        rows = [{"text": "日本5月CPI同比 2.1%，预期2.5%，前值由1.8%修正为2.0%。"}]
        for claim in ("前值2.0%", "修正前的前值1.8%", "前值由1.8%修正为2.0%"):
            self.assertTrue(supported_macro("日本5月CPI同比" + claim, rows, check_values=True), claim)
        for claim in ("前值1.8%", "修正后前值1.8%", "修正前的前值2.0%", "前值由2.0%修正为1.8%",
                      "前值1.8%，前值2.0%"):
            self.assertFalse(supported_macro("日本5月CPI同比" + claim, rows, check_values=True), claim)

    def test_retrieval_guard_blocks_unrelated_percentages_before_generation(self):
        model = Mock(side_effect=AssertionError("should not generate"))
        with temporary_demo() as source:
            result = SnapshotRag(source, demo=True, completion=model).answer("美国11月失业率实际值是多少？")
        self.assertEqual(result["route"], "refusal")
        self.assertFalse(result["sources"])
        model.assert_not_called()


class ReleaseComparisonTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock(side_effect=AssertionError("comparison must not call a model"))
        self.rag = SnapshotRag(demo=True, completion=self.model)
        self.row = dict(source_id="release", part=0, feed="flash", title="日本CPI",
                        published_at="2030-06-14T09:00:00+08:00", market_date="2030-06-14",
                        text="日本5月CPI同比 2.1%，预期2.5%，前值由1.8%修正为2.0%。")
        self.rag.days = ["2030-06-14"]
        self.rag.refresh = lambda: None
        self.rows = [self.row]
        self.rag.scoped_material = lambda days: (self.rows, self.rows)

    def ask(self, suffix):
        return self.rag.answer("日本5月CPI同比" + suffix)

    def test_left_and_right_fields_and_direction_are_preserved(self):
        for question, expected, signed in [
            ("市场预期比前值高多少个百分点？", "市场预期比修正后前值高 0.5 个百分点", "0.5"),
            ("前值比预期差多少？", "修正后前值比市场预期低 0.5 个百分点", "-0.5"),
            ("预期值与公布值相差多少？", "市场预期比实际值高 0.4 个百分点", "0.4"),
            ("公布值较市场预期差多少？", "实际值比市场预期低 0.4 个百分点", "-0.4"),
            ("实际值超预期多少？", "实际值比市场预期低 0.4 个百分点", "-0.4"),
            ("比前值上升多少百分点？", "实际值比修正后前值高 0.1 个百分点", "0.1"),
        ]:
            with self.subTest(question=question):
                result = self.ask(question)
                self.assertEqual(result["route"], "release")
                self.assertIn(expected, result["answer"])
                item, = result["comparisons"]
                self.assertEqual(item["difference"], signed)
                self.assertEqual(item["unit"], "百分点")
                self.assertEqual(result["sources"][item["ref"] - 1]["source_id"], "release")
                for key in ("left_value", "right_value"):
                    self.assertIn(item[key], self.row["text"])

    def test_requested_vintage_and_basis_points(self):
        for question in ("实际值比修正前的前值高多少个基点？", "实际值比前值差多少基点？请采用修正前前值。"):
            result = self.ask(question)
            self.assertIn("高 30 个基点", result["answer"])
            item, = result["comparisons"]
            self.assertEqual((item["right_value"], item["difference"], item["unit"]), ("1.8%", "30", "基点"))
        self.assertIn("高 10 个基点", self.ask("实际值比前值差多少bp？")["answer"])
        self.assertIn("高 0.2 个百分点", self.ask("前值被上修了多少个百分点？")["answer"])
        self.assertEqual(self.ask("前值修正为多少？")["comparisons"], [])
        result = self.rag.answer("原前值比日本5月CPI同比预期差多少个基点？")
        self.assertEqual(result["comparisons"][0]["difference"], "-70")

    def test_two_references_use_the_same_release(self):
        result = self.ask("实际值比市场预期和前值分别差多少个百分点？")
        self.assertEqual([(c["right_field"], c["difference"]) for c in result["comparisons"]],
                         [("市场预期", "-0.4"), ("修正后前值", "0.1")])
        self.assertEqual(len(result["sources"]), 1)

    def test_conflicting_or_incomplete_evidence_cannot_be_completed_by_the_model(self):
        self.rows.append(dict(self.row, source_id="conflict", text="日本5月CPI年率 3.1%，预期2.5%。"))
        self.assertEqual(self.ask("实际值与预期差多少？")["route"], "refusal")
        self.rows.pop()
        self.row["text"] = "日本5月CPI同比 2.1%，预期2.5%，前值2.0%。"
        for suffix in ("实际值比修正前前值差多少？", "实际值比前值差多少？请采用修正后前值。",
                       "前值上修了多少个百分点？", "和日本5月PPI月率的公布值？",
                       "前值修正为多少？", "前值修正后多少？", "实际值比预期高多少倍？"):
            with self.subTest(suffix=suffix):
                result = self.ask(suffix)
                self.assertEqual(result["route"], "refusal")
                self.assertEqual(result["sources"], [])
                self.assertFalse(result.get("comparisons"))
        self.model.assert_not_called()

    def test_incompatible_units_are_not_subtracted_or_relabelled(self):
        for text in ("日本5月CPI同比 2.1%，预期2.5点。", "日本5月CPI同比 2.1点，预期2.5点。"):
            self.row["text"] = text
            self.assertEqual(self.ask("实际值比预期差多少基点？")["route"], "refusal")
        self.row["text"] = "日本5月CPI同比 -0.050%，预期-0.05%。"
        result = self.ask("实际值与预期相差多少基点？")
        self.assertIn("持平", result["answer"])
        self.assertEqual(result["comparisons"][0]["difference"], "0")

    def test_quantity_units_and_negative_values(self):
        self.row["text"] = "美国5月新增就业 1,020人，市场预期值−20人，前值1,000人。"
        result = self.rag.answer("美国5月新增就业实际值比预期多多少人？")
        self.assertIn("实际值比市场预期高 1040人", result["answer"])
        self.assertEqual(result["comparisons"][0]["unit"], "人")
        for unit in ("万人", "个百分点"):
            self.assertEqual(self.rag.answer(f"美国5月新增就业实际值比预期多多少{unit}？")["route"], "refusal")

    def test_missing_or_inconsistent_requested_fields(self):
        self.assertEqual(self.ask("实际值比原前值差多少？请用修正后前值。")["route"], "refusal")
        self.row["text"] = "日本5月CPI同比 2.1%，前值2%。"
        self.assertEqual(self.ask("预期比前值高多少？")["route"], "refusal")
        self.row["text"] = "日本5月CPI同比 2.1%，预期2.5%。"
        self.assertEqual(self.ask("实际值比预期和前值分别差多少？")["route"], "refusal")
        self.model.assert_not_called()

    def test_short_labels_must_confirm_requested_region_period_and_cycle(self):
        for label, question in [("CPI年率", "日本5月核心CPI年率比预期差多少？"),
                                ("日本5月CPI", "日本5月CPI月率实际值是多少？"),
                                ("5月CPI年率", "日本5月CPI年率实际值是多少？")]:
            with self.subTest(label=label):
                self.row["text"] = f"{label} 2.1%，预期2.2%。"
                self.assertEqual(self.rag.answer(question)["route"], "refusal")
        self.model.assert_not_called()

    def test_field_spacing_and_revision_synonyms(self):
        self.row["text"] = "日本5月CPI同比 2.1%， 预期 2.5%， 前值由 1.8% 修订为 2.0%。"
        self.assertIn("高 30 个基点", self.ask("实际值比前值修订前高几基点？")["answer"])
        self.assertIn("高 0.2 个百分点", self.ask("前值修订前后相差多少？")["answer"])

    def test_follow_up_analysis_is_not_silently_dropped(self):
        self.assertIsNone(self.rag.match_release("日本5月CPI同比实际值比预期差多少？为什么上涨？", self.rows))
