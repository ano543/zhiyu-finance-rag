from math import log
import unittest
from unittest.mock import Mock

import numpy as np

from zhiyu_finance.finance_query import find_lookups
from zhiyu_finance.finance_rag import FinanceRag, TOP_K
from zhiyu_finance.retrieval import lexical_scores, ranked_candidates, reciprocal_rank_fusion
from zhiyu_finance.snapshot import SnapshotRag


class ScoringTests(unittest.TestCase):
    def test_bm25_matches_hand_calculated_frequency_and_length(self):
        coverage, scores = lexical_scores("铜", ["铜 铜", "铜", "油 油 油"], with_bm25=True)
        idf = log(1 + 1.5 / 2.5)
        np.testing.assert_allclose(coverage, [1, 1, 0])
        np.testing.assert_allclose(scores, [idf * 4.4 / 3.2, idf * 2.2 / 1.75, 0])

    def test_rare_term_beats_common_term(self):
        _, scores = lexical_scores("IH IF", ["IF", "IF", "IH"], with_bm25=True)
        self.assertGreater(scores[2], scores[0])

    def test_fullwidth_and_dotted_tickers_match_as_whole_terms(self):
        _, scores = lexical_scores("０１３９８．ＨＫ", ["工行（01398.HK）", "01398.US", "01398"], with_bm25=True)
        self.assertGreater(scores[0], 0)
        np.testing.assert_equal(scores[1:], [0, 0])

    def test_no_terms_or_no_documents(self):
        for query, docs in [("？", ["", "  "]), ("CPI", [])]:
            coverage, scores = lexical_scores(query, docs, with_bm25=True)
            np.testing.assert_equal(coverage, np.zeros(len(docs)))
            np.testing.assert_equal(scores, np.zeros(len(docs)))

    def test_rrf_rewards_agreement_without_fabricating_absent_candidates(self):
        self.assertEqual(reciprocal_rank_fusion([1, 2], [3, 2]), [2, 1, 3])
        self.assertEqual(reciprocal_rank_fusion([], [4, 6]), [4, 6])
        self.assertEqual(reciprocal_rank_fusion([], []), [])

    def test_branch_excludes_ineligible_chunks_before_top_k(self):
        ranked = ranked_candidates(np.array([1, 4, 2, 2]), np.array([True, False, True, True]), 1)
        self.assertEqual(list(ranked), [2])


class RetrievalIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.rag = FinanceRag(retrieval_mode="bm25_rrf")
        self.rag.encoder = Mock()
        self.rag.encoder.encode.return_value = np.array([1, 0], dtype="<f4")

    @staticmethod
    def row(source, text, similarity):
        return dict(source_id=source, part=0, title="", text=text,
                    vector=np.array([similarity, 0], dtype="<f4").tobytes(), title_vector=None,
                    event_group=0, event_number=0)

    def test_both_rankings_reach_normal_retrieval_and_disagree_with_baseline(self):
        rows = [self.row("dense", "收盘综述", .99), self.row("both", "IF股指表现", .45),
                self.row("lexical", "IF", .05), self.row("neither", "其他品种", .05)]
        self.assertEqual([r["source_id"] for r in self.rag.retrieve("IF", rows)], ["both", "dense", "lexical"])
        baseline = FinanceRag(retrieval_mode="legacy")
        baseline.encoder = self.rag.encoder
        self.assertEqual(baseline.retrieve("IF", rows)[0]["source_id"], "dense")

    def test_fusion_alone_cannot_qualify_a_chunk(self):
        self.assertEqual(self.rag.retrieve("黄金", [self.row("wrong", "原油", .10)]), [])

    def test_invalid_mode_fails_at_startup(self):
        with self.assertRaisesRegex(ValueError, "ZHIYU_RETRIEVAL_MODE"):
            FinanceRag(retrieval_mode="typo")

    def test_identical_content_on_different_days_keeps_both_dates(self):
        rows = [dict(self.row(str(i), "恒生指数收盘报21000点。", .7), market_date=day)
                for i, day in enumerate(["2031-01-05", "2031-01-05", "2031-01-06"])]
        for mode in ("legacy", "bm25_rrf"):
            self.rag.retrieval_mode = mode
            sources = self.rag.retrieve("恒生指数收盘", rows)
            self.assertEqual([s["source_id"] for s in sources], ["0", "2"])

    def test_day_rotation_runs_after_thresholds_and_keeps_order_within_each_day(self):
        rows = [dict(self.row(str(i), f"行情摘要{i}", score), market_date=day)
                for i, (day, score) in enumerate([("2031-01-04", .97), ("2031-01-04", .9),
                                                 ("2031-01-05", .6), ("2031-01-06", .1)])]
        for mode in ("legacy", "bm25_rrf"):
            self.rag.retrieval_mode = mode
            result = self.rag.retrieve("原油每日收盘", rows)
            self.assertEqual([r["source_id"] for r in result], ["0", "2", "1"])
            ordinary = self.rag.retrieve("原油收盘", rows)
            self.assertEqual([r["source_id"] for r in ordinary], ["0", "1", "2"])


class SpellingCoverageTests(unittest.TestCase):
    def search(self, question, texts):
        rows = [dict(source_id=str(i), part=0, title="", text=text, market_date=day)
                for i, (day, text) in enumerate(texts)]
        result = SnapshotRag(rerank_mode="none").retrieve_spellings(question, rows, find_lookups(question))
        keys = [s["source_id"] for s in result]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertLessEqual(len(keys), TOP_K)
        return keys

    def test_mixed_instruments_with_no_shared_currency(self):
        rows = [("2030-06-01", text) for text in (
            "伦铜收报9000美元/吨。", "沪铜主力合约收于72000元/吨。", "沪铜库存减少80吨。")]
        self.assertEqual(self.search("沪铜主力和伦铜分别报多少？", rows), ["1", "0"])

    def test_aliases_do_not_pull_in_neighbouring_products_or_currency_only_hits(self):
        rows = [("2030-06-01", text) for text in (
            "黄金收报2100美元/盎司。", "WTIQ收报80美元/桶。", "WTI 原油基金涨幅3%。",
            "布伦特原油收报76美元/桶。", "WTI 原油收报72美元/桶。")]
        self.assertEqual(self.search("美油与布油分别收报多少美元/桶？", rows), ["4", "3"])
        self.assertEqual(self.search("纽油收报多少美元/桶？", rows[:-1]), [])

    def test_cross_day_search_does_not_spend_the_budget_on_one_day(self):
        rows = [("2031-02-04", f"恒生指数全日收盘点位为{n}点。") for n in range(10)]
        rows.extend([("2031-02-05", "恒生指数午间报21000点。"),
                     ("2031-02-05", "恒生指数收市报21100点。")])
        result = self.search("按日期分别列出恆指全日收盘点位", rows)
        self.assertIn("11", result)
        self.assertIn("0", result)

    def test_technology_index_and_broad_index_are_distinct(self):
        rows = [("2031-01-07", text) for text in (
            "恒生指数午间报23000点。", "恒生科技指数收报4800点。", "恒生科技指数ETF收盘下跌。")]
        self.assertEqual(self.search("恒科指收盘多少点？", rows), ["1"])
        self.assertEqual(set(self.search("恆指與恆生科技指數收市報幾多點？", rows)), {"0", "1"})

    def test_precious_metals_are_not_matched_by_price_units_alone(self):
        rows = [("2031-06-01", text) for text in (
            "现货黄金收于2004美元/盎司。", "现货铂金收报974美元/盎司。", "纽约黄金期货收报2010美元/盎司。")]
        self.assertEqual(self.search("铂金现货尾盘报多少美元/盎司？", rows), ["1"])
        self.assertEqual(self.search("現貨金收市幾多美金？", rows), ["0"])
        self.assertEqual(self.search("纽约白银期货收盘多少美元/盎司？", rows), [])

    def test_daily_comparison_preserves_eligibility_and_source_limit(self):
        rows = [(f"2031-06-{i:02d}", f"沪铜主力收于{70000+i}元/吨。") for i in range(1, 10)]
        rows.insert(0, ("2031-05-31", "铝库存下降10吨。"))
        hits = self.search("沪铜主力每日收盘价", rows)
        self.assertEqual(len(hits), TOP_K)
        self.assertNotIn("0", hits)
