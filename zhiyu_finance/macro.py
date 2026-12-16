"""Conservative guards for macroeconomic percentage claims on the open QA route."""
from decimal import Decimal
import re
from unicodedata import normalize

from .releases import normalize_fields


LABEL = re.compile(
    r"(?P<region>美国|日本|中国|欧元区|英国|加拿大|德国|澳大利亚|法国|韩国|新西兰|瑞士|印度|巴西)?"
    r"(?P<period>(?:\d{4}年)?\d{1,2}月|第[一二三四]季度)?"
    r"(?P<indicator>(?:核心)?(?:CPI|PPI|PCE)|失业率|劳动参与率|GDP|零售销售|房价指数|工业产出|进口|出口)"
    r"(?P<cycle>年率|月率|季率)?"
)
PERCENT = r"([-+]?\d+(?:\.\d+)?)%"
ACTUAL = re.compile(r"(?:的)?(?:公布值|实际值)?(?:录得|为|是|:|报)?" + PERCENT)
REFERENCE = re.compile(r"(市场预期|(?:修正[前后])?前值)(?:为|是|:)?" + PERCENT)
REVISION = re.compile(r"前值由" + PERCENT + r"修[正订]为" + PERCENT)


def normal(text: str) -> str:
    text = re.sub(r"\s", "", normalize("NFKC", text)).upper()
    return (text.replace("同比", "年率").replace("环比", "月率").replace("−", "-")
            .replace("消费者物价指数", "CPI").replace("居民消费价格指数", "CPI")
            .replace("生产者物价指数", "PPI").replace("国内生产总值", "GDP"))


def mentions(text: str):
    """Bind release fields to their label within a single sentence."""
    for sentence in re.split(r"[。;；!?\n]", text):
        sentence = normal(sentence)
        matches = list(LABEL.finditer(sentence))
        for n, match in enumerate(matches):
            end = matches[n + 1].start() if n + 1 < len(matches) else len(sentence)
            tail = normalize_fields(sentence[match.end():end])
            fields = {}

            def record(role, raw):
                value = Decimal(raw)
                # Repeated, contradictory values cannot prove either claim.
                fields[role] = value if fields.get(role, value) == value else None

            if actual := ACTUAL.match(tail):
                record("实际值", actual[1])
            for reference in REFERENCE.finditer(tail):
                record(reference[1], reference[2])
            for revision in REVISION.finditer(tail):
                record("修正前前值", revision[1])
                record("修正后前值", revision[2])
                record("前值", revision[2])
            yield match.groupdict(), fields


def supported_macro(text: str, sources: list[dict], *, check_values: bool = False) -> bool:
    """Unknown dimensions may be omitted. Specified ones must match one source."""
    claims = list(mentions(text))
    if not claims:
        return True
    evidence = [item for row in sources for item in mentions(row["text"])]
    for claim, values in claims:
        if not any(all(not value or key[key_name] == value for key_name, value in claim.items())
                   and (not check_values or all(v is not None and fields.get(role) == v for role, v in values.items()))
                   for key, fields in evidence):
            return False
    return True
