"""离线核对题目标注、检索指标和容易误判的回答。"""

import json
import re
import unittest
from collections import Counter, defaultdict
from decimal import Decimal
from math import log2

from .run import cases, fingerprint
from .score import corpus, evaluate, grade, render_html, retrieval

DATA = cases()
BY_ID = {q["id"]: q for q in DATA}
DEV = [q for q in DATA if q["split"] == "dev"]
NEWS = corpus()


def prediction(case, text, sources=None):
    ids = [t["source"] for t in case["targets"]] if sources is None else sources
    return {
        "id": case["id"],
        "dataset": fingerprint(),
        "mode": "fixture",
        "route": "evidence_answer" if case["targets"] else "refusal",
        "answer": text,
        "seconds": 1.0,
        "cited": ids,
        "ranked": ids,
    }


def reference(case):
    if not case["targets"]:
        return "无法完整回答。"
    lines = []
    for target in case["targets"]:
        article = NEWS[target["source"]]
        text = article["text"]
        if "direction" in target:
            # 从原文独立计算差额，前值采用修正后的数据。
            numbers = [Decimal(v) for v in re.findall(r"(-?\d+(?:\.\d+)?)%", text)]
            delta = numbers[0] - numbers[1 if target["reference"] == "预期" else -1]
            suffix = "持平" if not delta else ("低" if delta < 0 else "高") + f"{abs(delta)}个百分点"
            text += "实际值比" + target["reference"] + suffix
        lines.append(f"11月{article['day']}日 {text}")
    return "\n".join(lines)


class FinanceZhTests(unittest.TestCase):
    def test_distribution(self):
        self.assertEqual(len(BY_ID), 96)
        self.assertEqual(Counter(q["lang"] for q in DATA), {"zh-Hans": 88, "zh-Hant": 4, "yue": 4})
        self.assertEqual(len({q["question"] for q in DATA}), 96)
        self.assertEqual(len(NEWS), 60)
        self.assertEqual(
            Counter(q["category"] for q in DATA),
            {
                "单事实": 16,
                "多证据": 12,
                "时间": 12,
                "消歧": 14,
                "计算": 10,
                "拒答": 12,
                "多语言": 12,
                "干扰": 8,
            },
        )
        self.assertEqual(Counter(q["split"] for q in DATA), {"dev": 19, "test": 77})

    def test_no_evidence_leakage(self):
        groups = defaultdict(set)
        languages = defaultdict(set)
        for q in DATA:
            self.assertEqual(not q["targets"], q["category"] == "拒答")
            days = [int(d) for d in re.findall(r"2026-11-(\d\d)", q["question"])]
            for t in q["targets"]:
                self.assertIn(NEWS[t["source"]]["day"], days)
                groups[t["source"]].add(q["split"])
                if q["category"] == "多语言":
                    languages[t["source"]].add(q["lang"])
        self.assertTrue(all(len(s) == 1 for s in groups.values()))
        self.assertEqual(len(languages), 4)
        for langs in languages.values():
            self.assertEqual(langs, {"zh-Hans", "zh-Hant", "yue"})

    def test_reference_answers(self):
        predictions = [prediction(q, reference(q)) for q in DATA]
        report = evaluate(predictions)
        self.assertEqual([r["id"] for r in report["results"] if not r["correct"]], [])
        self.assertEqual(report["overall"]["accuracy"], 1)
        self.assertEqual(report["overall"]["unsupported_rate"], 0)
        self.assertEqual(report["overall"]["answerable"], 84)
        self.assertEqual(report["overall"]["ndcg"], 1)

    def test_wrong_oil_or_quantity(self):
        q = BY_ID["F027"]
        for text in [
            "布油收报69.43美元/桶",
            "美油收报74.22美元/桶",
            "美油报69.43美元/吨",
            "美油报169.43美元/桶",
            "美油收报69.43美元/桶，另报80美元/桶",
        ]:
            self.assertFalse(grade(q, prediction(q, text), NEWS)["correct"], text)
        self.assertTrue(grade(q, prediction(q, "美油收报每桶69.430美元"), NEWS)["correct"])

    def test_wrong_citation_or_partial_evidence(self):
        q = BY_ID["F024"]
        for sources in [
            [],
            ["demo:flash:014"],
            ["demo:flash:015", "demo:flash:013"],
            ["demo:flash:014", "demo:flash:015", "demo:flash:016"],
        ]:
            self.assertFalse(grade(q, prediction(q, reference(q), sources), NEWS)["correct"])
        swapped = grade(q, prediction(q, "美油74.22美元/桶，布油69.43美元/桶。"), NEWS)
        self.assertTrue(swapped["numeric"])
        self.assertFalse(swapped["entity_value"])

    def test_reject_swapped_dates(self):
        q = BY_ID["F047"]
        text = "11月17日 WTI 70.26美元/桶；11月18日 WTI 69.43美元/桶"
        self.assertFalse(grade(q, prediction(q, text), NEWS)["correct"])

    def test_macro_sign_role_and_unit(self):
        q = BY_ID["F012"]
        for suffix in ["低0.3个百分点", "高0.3%", "高0.03个百分点", "高0.4个百分点"]:
            self.assertFalse(
                grade(q, prediction(q, "英国房价指数年率实际值比预期" + suffix), NEWS)["correct"]
            )
        q = BY_ID["F050"]
        self.assertFalse(grade(q, prediction(q, "韩国进口实际值-1.5%，预期-1.8%"), NEWS)["correct"])

    def test_refusal_must_be_explicit(self):
        q = BY_ID["F014"]
        row = prediction(q, "无法回答")
        self.assertTrue(grade(q, row, NEWS)["correct"])
        row["route"] = "evidence_answer"
        self.assertTrue(grade(q, row, NEWS)["unsupported"])
        self.assertFalse(grade(q, prediction(q, "无法回答", ["demo:flash:001"]), NEWS)["correct"])
        self.assertFalse(grade(q, prediction(q, "应该是20元"), NEWS)["correct"])

    def test_ranking_deduplicates_articles(self):
        metrics = retrieval(["x", "a", "a", "y", "b"], {"a", "b"})
        self.assertEqual(metrics["recall@1"], 0)
        self.assertEqual(metrics["recall@3"], 0.5)
        self.assertEqual(metrics["recall@6"], 1)
        self.assertEqual(metrics["mrr"], 0.5)
        self.assertAlmostEqual(metrics["ndcg"], (1 / log2(3) + 1 / log2(5)) / (1 + 1 / log2(3)))
        self.assertEqual(retrieval([], {"a"})["ndcg"], 0)

    def test_no_silent_truncation_or_version_mix(self):
        rows = [prediction(q, reference(q)) for q in DEV]
        for batch in [
            rows[:-1],
            rows + [rows[0]],
            rows[:-1] + [dict(rows[-1], dataset="old")],
            rows[:-1] + [dict(rows[-1], mode="other")],
            rows[:-1] + [dict(rows[-1], seconds=-1)],
        ]:
            with self.assertRaises(ValueError):
                evaluate(batch, "dev")
        for i, row in enumerate(rows, 1):
            row["seconds"] = i
        self.assertEqual(evaluate(rows, "dev")["overall"]["p95_seconds"], 19)

    def test_language_group_requires_all_three(self):
        rows = [prediction(q, reference(q)) for q in DATA]
        next(row for row in rows if row["id"] == "F018")["answer"] = "滬銅主力收報每噸74000元。"
        report = evaluate(rows)
        self.assertEqual(report["multilingual"], {"groups": 4, "all_correct": 3})
        self.assertEqual(report["groups"]["多语言/zh-Hant"]["passed"], 3)
        self.assertEqual(report["groups"]["多语言/yue"]["passed"], 4)

    def test_html_payload_is_data(self):
        rows = [prediction(q, reference(q)) for q in DEV]
        rows[0]["answer"] = "</script><script>alert(1)</script>"
        html = render_html(evaluate(rows, "dev"), rows)
        self.assertNotIn(rows[0]["answer"], html)
        payload = html.split('id="data">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload)["items"][0]["answer"], rows[0]["answer"])

    def test_missing_or_incorrect_issuer(self):
        q = BY_ID["F081"]
        for text in [
            "远帆科技未披露，星桥电子营业收入46.2亿元",
            "星桥电子营业收入46.2亿元",
            "46.2亿元",
            "远帆科技净利润46.2亿元",
        ]:
            self.assertFalse(grade(q, prediction(q, text), NEWS)["correct"])
