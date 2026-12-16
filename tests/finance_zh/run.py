"""运行中文金融问答评测，在同一个合成索引上独立测量检索效果。"""

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).parent
NEWS = ROOT / "news.json"
QUESTIONS = ROOT / "questions.jsonl"
ANCHOR = date(2026, 11, 21)


def cases():
    return [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines()]


def fingerprint():
    return hashlib.sha256(
        (NEWS.read_text(encoding="utf-8") + QUESTIONS.read_text(encoding="utf-8")).encode("utf-8")
    ).hexdigest()


def predict(rag, question):
    from zhiyu_finance.finance_news import collection_lookups
    from zhiyu_finance.finance_query import find_lookups
    from zhiyu_finance.finance_rag import date_scope, format_answer

    start = perf_counter()
    result = rag.answer(question)
    elapsed = perf_counter() - start
    # 规则直答也单独测检索，耗时不计入问答延迟。
    query, days, gap = date_scope(question, rag.days, ANCHOR)
    ranked = []
    if days and not gap:
        lookups = collection_lookups(query) or find_lookups(query)
        rows = rag.retrieve_spellings(query, rag.scoped_chunks(days), lookups)
        ranked = list(dict.fromkeys(row["source_id"] for row in rows))
    return {
        "route": result["route"],
        "answer": format_answer(result),
        "cited": [s.get("source_id") or s["id"] for s in result["sources"]],
        "ranked": ranked,
        "seconds": elapsed,
    }


def main():
    from demo.build_demo_db import build
    from zhiyu_finance.finance_rag import FinanceRag

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("legacy", "bm25_rrf", "snapshot"), default="legacy")
    parser.add_argument("--rerank", choices=("none", "fields"), default="none")
    parser.add_argument("--split", choices=("dev", "test", "all"), default="all")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    selected = [q for q in cases() if args.split in ("all", q["split"])]
    version = fingerprint()
    label = args.mode if args.rerank == "none" else f"{args.mode}+{args.rerank}"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "news.sqlite3"
        build(ANCHOR, db, NEWS)
        if args.mode == "snapshot":
            from zhiyu_finance.snapshot import SnapshotRag
            rag = SnapshotRag(db, demo=True, rerank_mode=args.rerank)
        else:
            rag = FinanceRag(db, Path(tmp) / "index.sqlite3", demo=True, retrieval_mode=args.mode,
                             rerank_mode=args.rerank)
        rag.refresh()
        with args.out.open("x", encoding="utf-8") as stream:
            for q in selected:
                result = predict(rag, q["question"])
                row = dict(id=q["id"], mode=label, dataset=version, **result)
                print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
                print(q["id"], result["route"], round(result["seconds"], 2), flush=True)


if __name__ == "__main__":
    main()
