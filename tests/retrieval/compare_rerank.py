"""Replay saved top-six lists on synthetic one-fragment news. No model required."""
import json
from statistics import mean

from tests.finance_zh.run import ANCHOR, ROOT, cases
from tests.finance_zh.score import corpus, evaluate, retrieval
from zhiyu_finance.finance_rag import question_dates
from zhiyu_finance.rerank import rerank


def compare(path):
    saved = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    evaluate(saved)  # Enforce dataset identity and completeness before comparison.
    rows = {row["id"]: row for row in saved}
    news = corpus()
    before, after, up, down = [], [], [], []
    for case in cases():
        gold = {target["source"] for target in case["targets"]}
        if not gold:
            continue
        key = case["id"]
        query, _ = question_dates(case["question"], ANCHOR)
        ranked = rows[key]["ranked"][:6]
        candidates = [dict(source_id=ref, text=news[ref]["text"]) for ref in ranked]
        ordered = [row["source_id"] for row in rerank(query, candidates)]
        if sorted(ordered) != sorted(ranked):
            raise ValueError("重排不能增删候选集")
        before.append(retrieval(ranked, gold))
        after.append(retrieval(ordered, gold))
        if before[-1]["mrr"] < after[-1]["mrr"]:
            up.append(key)
        if before[-1]["mrr"] > after[-1]["mrr"]:
            down.append(key)

    def stats(items):
        return {key: round(mean(it[key] for it in items), 6) for key in items[0]}

    return {"eligible": len(before), "original": stats(before), "reranked": stats(after),
            "mrr_improved": up, "mrr_regressed": down}


if __name__ == "__main__":
    print(json.dumps({name: compare(ROOT / "results" / (name + ".jsonl"))
                      for name in ("verified", "snapshot")}, ensure_ascii=False, indent=2))
