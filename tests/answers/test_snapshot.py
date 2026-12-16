from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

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
