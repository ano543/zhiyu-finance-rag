"""Build the public dashboard solely from versioned synthetic fixtures and predictions."""
from datetime import timedelta
import json
from pathlib import Path

from .run import ANCHOR, ROOT, cases, fingerprint
from .score import corpus, evaluate


OUT = ROOT.parents[1] / "zhiyu_finance" / "web_assets" / "evaluation.json"
RUNS = {
    "verified": ("核验版 · Qwen 0.5B", "verified.jsonl"),
    "snapshot": ("只读规则 · BM25", "snapshot.jsonl"),
    "baseline": ("历史基线 · Qwen 0.5B", "legacy.jsonl"),
}


def payload():
    news = corpus()
    evidence = {key: {"date": (ANCHOR + timedelta(days=row["offset"])).isoformat(), "text": row["text"]}
                for key, row in news.items()}
    data = {"fingerprint": fingerprint(), "cases": cases(), "news": evidence, "runs": {}}
    for name, (label, filename) in RUNS.items():
        path = ROOT / "results" / filename
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        report = evaluate(rows)
        scores = {score["id"]: score for score in report["results"]}
        results = {}
        for row in rows:
            key = row["id"]
            if any(ref not in news for ref in row["cited"]):
                raise ValueError(f"{key} 引用了合成库之外的来源")
            results[key] = {k: row[k] for k in ("answer", "route", "cited", "ranked")}
            results[key].update({k: v for k, v in scores[key].items() if k not in ("id", "seconds")})
        data["runs"][name] = {"label": label, "mode": report["mode"], "results": results}
    return data


def serialized():
    return json.dumps(payload(), ensure_ascii=False, separators=(",", ":")) + "\n"


if __name__ == "__main__":
    OUT.write_text(serialized(), encoding="utf-8")
    print(f"Wrote {OUT}")
