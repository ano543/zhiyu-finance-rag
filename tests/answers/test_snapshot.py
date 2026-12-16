from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from zhiyu_finance.snapshot import SnapshotRag, temporary_demo


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(temporary_demo())
        self.rag = SnapshotRag(self.db, demo=True)

    def test_read_only_no_model_or_index(self):
        before = self.db.read_bytes()
        self.rag.index = self.db.with_suffix(".index")
        with patch("zhiyu_finance.generator.generate_local", side_effect=AssertionError):
            for question, route, snippet in [
                ("美油和布油收盘价和涨跌幅分别是多少", "verified_facts", "71.20"),
                ("沪指收盘价和成交额是多少？", "verified_facts", "6812"),
                ("贵金属最近行情怎么样", "glossary_brief", "钯金"),
                ("重要财经数据一览第 2 条是什么", "numbered_events", "4.80%"),
                ("公司公告汇总里中国石油和中国石化各自有什么消息", "report_subjects", "拟回购"),
                ("美国11月CPI同比实际值比预期差多少", "release", "低 0.1 个百分点"),
                ("2026年11月美国CPI公布后30分钟，现货黄金和美元指数怎么走？", "cpi_review", "+0.50%"),
                ("2026-11-27 美油收盘价", "refusal", "没有已同步"),
                ("猜一猜明天的价格", "refusal", "只读模式"),
            ]:
                with self.subTest(question=question):
                    result = self.rag.answer(question)
                    self.assertEqual(result["route"], route)
                    self.assertIn(snippet, result["answer"])
        self.assertEqual(before, self.db.read_bytes())
        self.assertFalse(self.rag.index.exists())

    def test_bm25_on_numbered_fragments(self):
        stats = self.rag.refresh()
        rows = self.rag.scoped_chunks(stats["dates"])
        hits = self.rag.retrieve("社会消费品零售总额", rows, limit=1)
        self.assertEqual(hits[0]["event_number"], 2)
        self.assertEqual(self.rag.retrieve("nothingmatches", rows), [])

    def test_missing_source_is_not_created(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.db"
            self.assertEqual(SnapshotRag(path).answer("美油收盘价")["route"], "refusal")
            self.assertFalse(path.exists())

    def test_open_quote_must_cover_the_requested_metal_even_when_review_would_pass(self):
        evidence = [
            dict(source_id="a", published_at="2032-03-10", title="", text="现货铂金收报950美元/盎司。"),
            dict(source_id="b", published_at="2032-03-10", title="", text="现货黄金收报2010美元/盎司。"),
        ]
        query = "铂金现货尾盘报多少美元/盎司？"
        for answer in ("现货黄金收报2010美元/盎司。 [2]", "现货黄金收报2010美元/盎司。 [1,2]",
                       "铂金现货尾盘报2010美元/盎司。 [2]"):
            with self.subTest(answer=answer):
                model = Mock(side_effect=[answer, "PASS"])
                rag = SnapshotRag(self.db, demo=True, completion=model)
                with patch.object(rag, "retrieve_spellings", return_value=evidence):
                    result = rag.answer_open(query, query, [], "", None)
                self.assertEqual(result["route"], "refusal")
                self.assertFalse(result["sources"])
                model.assert_called_once()

    def test_missing_instrument_cannot_be_replaced_by_a_neighbouring_quote(self):
        model = Mock(side_effect=["美油收于67.05美元/桶。 [1]", "PASS"])
        rag = SnapshotRag(self.db, demo=True, completion=model)
        result = rag.answer("美油和恒科指收盘价是多少，为什么上涨？")
        self.assertEqual(result["route"], "refusal")
        model.assert_not_called()
