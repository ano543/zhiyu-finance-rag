"""离线复算中文金融问答评测，无需模型和网络。"""

import argparse
import json
import re
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from math import ceil, isfinite, log2
from pathlib import Path
from statistics import mean
from unicodedata import normalize

from .run import ANCHOR, NEWS, cases, fingerprint

# 将品种与报价对应起来，避免只凭答案中出现正确价格就判对。
NAMES = {
    "现货黄金": r"现货黄金|现货金|現貨黃金|現貨金|XAUUSD",
    "现货白银": r"现货白银|现货银|現貨白銀|XAGUSD",
    "现货铂金": r"现货铂金|铂金现货|现货铂",
    "黄金期货": r"黄金期货|期金|金期货",
    "WTI": r"WTI|美油|纽油|紐油|西得克萨斯",
    "布伦特": r"布伦特|布油|布蘭特|布兰特|Brent",
    "沪铜": r"沪铜|滬銅",
    "恒生指数": r"恒生指数|恆生指數|恒生指數|恒指|恆指",
    "恒生科技指数": r"恒生科技指数|恒科指|恒生科指|恒生科技指數",
    "上证指数": r"上证(综合)?指数|上证综指|沪指",
    "十年期美债": r"(?:十|10)年期(?:美国)?(?:美债|国债)",
    "两年期美债": r"(?:两|二|2)年期(?:美国)?(?:美债|国债)",
    "英国房价年率": r"英国.*?房价.{0,4}(年率|同比)",
    "英国房价月率": r"英国.*?房价.{0,4}(月率|环比)",
    "韩国进口": r"韩国.{0,6}进口",
    "韩国出口": r"韩国.{0,6}出口",
    "美国CPI同比": r"美国(?:10月)?CPI(年率|同比)",
    "美国核心CPI同比": r"美国(?:10月)?核心CPI(年率|同比)",
    "日本核心CPI": r"日本(?:10月)?核心CPI",
    "日本CPI": r"日本(?:10月)?CPI",
    "欧元区PPI": r"欧元区(?:10月)?PPI",
    "欧元区CPI": r"欧元区(?:10月)?CPI",
    "加拿大CPI": r"加拿大(?:10月)?CPI",
    "英国零售销售": r"英国(?:10月)?零售销售",
    "港股成交额": r"港股.*?成交",
    "青谷营收": r"青谷.*?(?:营业收入|营收)",
    "营收": r"营业收入|营收",
    "石油钻井": r"石油钻井|原油钻井",
}
UNITS = (
    r"美元/盎司|美元/桶|美元/吨|元/吨|亿港元|亿元|万桶|个百分点|基点|美元|港元|万吨|元|桶|吨|座|台|点|%"
)
AMOUNT = re.compile(r"(?<![\d.])([+-]?\d+(?:\.\d+)?)\s*(" + UNITS + ")")
ISSUER = re.compile(r"远帆科技|星桥电子|青谷")
DAY = re.compile(r"(?:2026[-/年])?11[-/月](\d{2})[日号]?")


def clean(text):
    text = normalize("NFKC", text).replace("−", "-")
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"(?m)^新闻发布时间范围:.*$", "", text)
    text = text.translate(str.maketrans("萬億噸點圓", "万亿吨点元")).replace("美金", "美元")
    text = text.replace("安士", "盎司")
    return re.sub(r"每(盎司|桶|吨)\s*([\d.]+)\s*(美元|元)", r"\2\3/\1", text)


def quantity(m):
    return Decimal(m[1]), m[2]


def corpus():
    articles = json.loads(NEWS.read_text(encoding="utf-8"))["items"]
    return {
        f"demo:{a['feed']}:{i:03d}": dict(a, day=(ANCHOR + timedelta(days=a["offset"])).day)
        for i, a in enumerate(sorted(articles, key=lambda a: (a["offset"], a["time"])), 1)
    }


def retrieval(ranked, gold):
    """以快讯为单位，在可答题上计算二元相关性的宏平均。"""
    k = 6
    ranked = list(dict.fromkeys(ranked))[:k]
    hits = [i for i, key in enumerate(ranked, 1) if key in gold]
    ideal = sum(1 / log2(i + 1) for i in range(1, min(k, len(gold)) + 1))
    return {f"recall@{n}": sum(i <= n for i in hits) / len(gold) for n in (1, 3, k)} | {
        "mrr": 1 / hits[0] if hits else 0,
        "ndcg": sum(1 / log2(i + 1) for i in hits) / ideal,
    }


def matches(target, text, amounts, news, dated):
    """分别返回数值与单位是否正确，以及主体是否与该数值对应。"""
    name = target["entity"]
    pattern = NAMES.get(name, re.escape(name))
    expected = Decimal(target["value"]), target["unit"]
    if "direction" in target:
        reference = target["reference"]
        if target["direction"] == "平":
            value_ok = bool(
                re.search(reference + r".{0,6}(持平|一致|相同|无差异|差\s*0\s*个百分点)", text)
            )
        else:
            value_ok = any(
                quantity(m) == expected
                and re.search(
                    reference + r".{0,5}" + target["direction"] + r"(?:出|了)?\s*$", text[: m.start()]
                )
                for m in amounts
            )
        return value_ok, value_ok and bool(re.search(pattern, text, re.IGNORECASE))

    # 核对公司和发布字段，防止将预期值误作实际值。
    evidence = news[target["source"]]["text"]
    if "预期" in evidence and target["unit"] == "%":
        actual = re.search(
            r"(?:实际值|公布值|年率|同比|月率|环比)\s*[:为]?\s*([+-]?\d+(?:\.\d+)?)%", text
        )
        if actual and Decimal(actual[1]) != expected[0]:
            return False, False
    issuer = ISSUER.search(evidence)
    found = False
    start = 0
    for m in amounts:
        if quantity(m) == expected:
            found = True
            context = text[start : m.start()]
            if dated:
                days = DAY.findall(context)
                if not days or int(days[-1]) != news[target["source"]]["day"]:
                    continue
                context = text  # 同一品种可以在两天报价前共用一个标题。
            if issuer:
                # 同一公司可以连续列出多个指标。
                named = ISSUER.findall(text[: m.start()])
                if not named or named[-1] != issuer[0]:
                    continue
            if re.search(pattern, context, re.IGNORECASE):
                return True, True
        start = m.end()
    return found, False


def grade(case, row, news):
    targets = case["targets"]
    gold = {f["source"] for f in targets}
    cited = set(row["cited"])
    refused = row["route"] == "refusal"
    text = clean(row["answer"])
    amounts = list(AMOUNT.finditer(text))
    if not gold:
        ok = refused and not cited and not amounts
        return {"correct": ok, "unsupported": not ok, "refused": refused, "answerable": False}

    allowed = {quantity(m) for key in gold for m in AMOUNT.finditer(clean(news[key]["text"]))}
    allowed.update((Decimal(f["value"]), f["unit"]) for f in targets)
    extra = any(quantity(m) not in allowed for m in amounts)
    dated = len({news[key]["day"] for key in gold}) > 1
    checks = [matches(f, text, amounts, news, dated) for f in targets]
    numeric = not refused and not extra and all(n for n, _ in checks)
    entities = not refused and all(
        re.search(NAMES.get(f["entity"], re.escape(f["entity"])), text, re.IGNORECASE) for f in targets
    )
    entities = entities and all(
        issuer in text for key in gold for issuer in ISSUER.findall(news[key]["text"])
    )
    bound = numeric and all(b for _, b in checks)
    exact = cited == gold
    return dict(
        answerable=True,
        refused=refused,
        citation_exact=exact,
        numeric=numeric,
        entity_match=entities,
        entity_value=bound,
        correct=bound and exact,
        unsupported=not refused and (not gold <= cited or extra),
        **retrieval(row["ranked"], gold),
    )


def summary(rows):
    yes = [r for r in rows if r["answerable"]]
    no = [r for r in rows if not r["answerable"]]
    times = sorted(r["seconds"] for r in rows)

    def rate(items, key):
        return mean(r[key] for r in items) if items else None

    return dict(
        total=len(rows),
        passed=sum(r["correct"] for r in rows),
        accuracy=rate(rows, "correct"),
        answerable=len(yes),
        false_refusals=sum(r["refused"] for r in yes),
        refusal_accuracy=rate(no, "correct"),
        unsupported_rate=rate(rows, "unsupported"),
        p95_seconds=times[ceil(0.95 * len(times)) - 1],
        **{
            k: rate(yes, k)
            for k in (
                "recall@1",
                "recall@3",
                "recall@6",
                "mrr",
                "ndcg",
                "citation_exact",
                "numeric",
                "entity_match",
                "entity_value",
            )
        },
    )


def evaluate(predictions, split="all"):
    expected = {q["id"]: q for q in cases() if split in ("all", q["split"])}
    version = fingerprint()
    news = corpus()
    by_id = {}
    for row in predictions:
        key = row["id"]
        if (
            not isinstance(row["answer"], str)
            or not row["answer"].strip()
            or not isinstance(row["route"], str)
            or not row["route"].strip()
        ):
            raise ValueError(f"{key}: 缺少回答或路由")
        for field in ("ranked", "cited"):
            if not isinstance(row[field], list) or not all(isinstance(k, str) for k in row[field]):
                raise ValueError(f"{key}: 无效来源列表 {field}")
        if key in by_id or key not in expected or row["dataset"] != version:
            raise ValueError(f"{key}: 重复、题号不属于指定分区或题库版本不匹配")
        if any(ref not in news for ref in row["ranked"]):
            raise ValueError(f"{key}: 检索结果指向未知快讯")
        if not isfinite(row["seconds"]) or row["seconds"] < 0:
            raise ValueError(f"{key}: 无效耗时")
        by_id[key] = row
    if missing := expected.keys() - by_id.keys():
        raise ValueError(f"缺少 {len(missing)} 道题，例如 {min(missing)}")
    if len({r["mode"] for r in predictions}) != 1:
        raise ValueError("不能合并不同检索模式的结果")
    results = []
    # 同一事实的简体、繁体和粤语问法都通过才计为整组通过。
    multilingual = defaultdict(list)
    groups = defaultdict(list)
    for key, case in expected.items():
        row = by_id[key]
        scored = grade(case, row, news)
        result = dict(id=key, seconds=row["seconds"], **scored)
        results.append(result)
        for field in ("category", "split", "lang"):
            groups[case[field]].append(result)
        if case["category"] == "多语言":
            groups["多语言/" + case["lang"]].append(result)
            multilingual[case["targets"][0]["source"]].append(scored["correct"])
    return {
        "dataset": version,
        "mode": predictions[0]["mode"],
        "split": split,
        "overall": summary(results),
        "multilingual": {
            "all_correct": sum(all(v) for v in multilingual.values()),
            "groups": len(multilingual),
        },
        "groups": {k: summary(v) for k, v in groups.items()},
        "results": results,
    }


def render_html(report, predictions):
    """生成可离线打开的报告，回答仅作为文本显示。"""
    index = {q["id"]: q for q in cases()}
    rows = {row["id"]: row for row in predictions}
    items = [rows[r["id"]] | index[r["id"]] | r for r in report["results"]]
    payload = json.dumps({"items": items, "news": corpus(), "report": report}, ensure_ascii=False)
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    return template.replace("__DATA__", payload.replace("<", r"\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("--split", default="all", choices=("all", "dev", "test"))
    parser.add_argument("--html", type=Path, help="另存可离线筛选的 HTML 报告")
    args = parser.parse_args()
    data = [json.loads(line) for line in args.predictions.read_text(encoding="utf-8").splitlines()]
    report = evaluate(data, args.split)
    if args.html:
        args.html.parent.mkdir(exist_ok=True, parents=True)
        with args.html.open("x", encoding="utf-8") as stream:
            stream.write(render_html(report, data))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
