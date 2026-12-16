"""Bind both operands of a release comparison to fields in one news item."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
import re
from unicodedata import normalize


NUMBER = r"[-+−]?\d+(?:,\d{3})*(?:\.\d+)?"
QUANTITY_UNIT = r"万人|万桶|千桶|人|万|亿|点|桶"
VALUE = rf"{NUMBER}(?:%|{QUANTITY_UNIT})?"
VALUE_PARTS = re.compile(rf"({NUMBER})(.*)")
RELEASE_RE = re.compile(
    rf"(?P<label>[^,，。！？：:]+?)\s+(?P<actual>{VALUE})\s*[,，]\s*"
    rf"(?:(?:市场)?预期值?\s*(?P<expected>{VALUE})\s*(?:[,，]\s*|(?=。?$)))?"
    rf"(?:前值\s*(?:(?P<prior>{VALUE})|由\s*(?P<old>{VALUE})\s*修[正订]为\s*(?P<revised>{VALUE})))?。?"
)
RELEASE_PERIOD_RE = re.compile(r"至\d{1,2}月\d{1,2}日当周|\d{1,2}月|第[一二三四1-4]季度")
VINTAGE = re.compile(r"[,?。]请?(?:采用|使用|按|用|以)修[正订](前|后)(?:的)?(?:前值|数据|值)(?:为准)?[?。.]?$")
FIELD = r"(?:实际值|市场预期|修正前前值|修正后前值|前值)"
UNIT = rf"(?P<unit>个?百分点|个?基点|bps?|{QUANTITY_UNIT})?"
DIFFERENCE = re.compile(
    rf"(?:(?P<left>{FIELD})?(?:分别)?(?:比|较|与|和|跟|相对|高于|低于|超[过出]?|距离))?"
    rf"(?P<right>{FIELD})(?:[与和及、](?P<other>{FIELD}))?(?:相比)?(?:分别)?"
    r"(?:高还是低|低还是高|哪个高|哪个低)?(?:高|低|多|少|差|相差|差值|差距|差额|超出|低于|高出|上升|下降)?"
    rf"(?:了|为|是|有)?(?:多少|几)?{UNIT}"
)
REVISION = re.compile(
    rf"前值(?:被)?(?:上修|下修|修正|修订|调整)(?:幅度|前后相差)?(?:了|是)?(?:多少|几){UNIT}"
)


class ComparisonError(ValueError):
    """A comparison was requested but cannot be backed by the selected release."""


@dataclass(frozen=True)
class ReleaseComparison:
    left_field: str
    left_value: str
    right_field: str
    right_value: str
    difference: str
    unit: str
    ref: int = 1

    def sentence(self) -> str:
        if self.difference == "0":
            return f"{self.left_field}与{self.right_field}持平。"
        direction = "低" if self.difference.startswith("-") else "高"
        suffix = " 个" + self.unit if self.unit in ("百分点", "基点") else self.unit
        return (f"{self.left_field}比{self.right_field}{direction} "
                f"{self.difference.lstrip('-')}{suffix}。")


def subtract(left: str, value: str, right: str, reference: str, *, output: str = "") -> ReleaseComparison:
    lhs, rhs = VALUE_PARTS.fullmatch(value), VALUE_PARTS.fullmatch(reference)
    if not lhs or not rhs or lhs[2] != rhs[2]:
        raise ComparisonError(f"{left}与{right}的单位不同，无法直接计算差值。")
    if output in ("百分点", "基点"):
        if lhs[2] != "%":
            raise ComparisonError("只有两个百分数的差值才能按百分点或基点表示。")
    elif output and output != lhs[2]:
        raise ComparisonError("所问差值单位与快讯的单位不同，无法直接换算。")
    unit = output or ("百分点" if lhs[2] == "%" else lhs[2])
    with localcontext() as context:
        context.prec = max(context.prec, len(value) + len(reference) + 3)
        delta = Decimal(lhs[1].replace(",", "").replace("−", "-")) - Decimal(
            rhs[1].replace(",", "").replace("−", "-"))
        if unit == "基点":
            delta *= 100
        signed = format(delta.normalize(), "f") if delta else "0"
    return ReleaseComparison(left, value, right, reference, signed, unit)


def release_label(text: str) -> str:
    text = normalize("NFKC", text).casefold()
    text = text.replace("同比", "年率").replace("环比", "月率").replace("物价指数", "")
    return re.sub(r"[\s，。？！?！:：]", "", text)


def release_question(question: str) -> tuple[str, str]:
    """Keep an explicit prior-vintage instruction separate from the comparison."""
    text = re.sub(r"\s", "", normalize("NFKC", question))
    if instruction := VINTAGE.search(text):
        return text[:instruction.start()], f"修正{instruction[1]}前值"
    return re.sub(r"\?请(?:核实|核对|更正)[。.]?$", "?", text), ""


def normalize_fields(text: str) -> str:
    text = re.sub(r"(?:市场)?预期值?", "市场预期", text)
    text = re.sub(r"前值修[正订]([前后])(?![前后])", r"修正\1前值", text)
    text = re.sub(r"修[正订]([前后])的?前值", r"修正\1前值", text)
    return re.sub(r"原(?:始)?前值", "修正前前值", text)


def comparisons(tail: str, release: re.Match, vintage: str) -> list[ReleaseComparison]:
    """Parse only the request after removing the release label and its 同比/环比."""
    text = re.sub(r"^(?:请问|请帮我|请|的)", "", tail).replace(",", "").replace("的", "")
    text = re.sub(r"实际值?|公布值|公布数据", "实际值", normalize_fields(text))
    values = {"实际值": release["actual"], "市场预期": release["expected"], "前值": release["prior"],
              "修正前前值": release["old"], "修正后前值": release["revised"]}
    default_prior = vintage or ("修正后前值" if release["revised"] else "前值")

    def resolve(field: str) -> str:
        if field == "前值":
            field = default_prior
        if vintage and field.startswith("修正") and field != vintage:
            raise ComparisonError("前值的修正口径相互矛盾，请明确比较对象。")
        if not values[field]:
            raise ComparisonError(f"本地快讯缺少{field}，无法核实。")
        return field

    if vintage and "前值" not in text:
        raise ComparisonError("请明确要与前值比较的字段。")
    for field in re.findall(FIELD, text):
        resolve(field)
    if re.fullmatch(r"前值(?:被)?(?:修[正订]|上修|下修|调整)[为至]多少", text):
        resolve("修正后前值")
        return []
    if pair := REVISION.fullmatch(text):
        left, rights = "修正后前值", ["修正前前值"]
    elif re.search(r"比|较|差|高|低|超|距离|相对|百分点|基点|bps?|上修|下修|上升|下降", text):
        pair = DIFFERENCE.fullmatch(text)
        if not pair:
            raise ComparisonError("无法确定比较字段或差值单位，请明确所问的两个字段。")
        left = pair["left"] or "实际值"
        rights = [pair["right"]] + ([pair["other"]] if pair["other"] else [])
    else:
        return []
    output = (pair["unit"] or "").removeprefix("个")
    if output in ("bp", "bps"):
        output = "基点"
    left = resolve(left)
    result = []
    for field in rights:
        right = resolve(field)
        if left == right:
            raise ComparisonError("两个比较字段相同，请明确比较对象。")
        result.append(subtract(left, values[left], right, values[right], output=output))
    return result
