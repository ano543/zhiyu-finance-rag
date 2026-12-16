"""Resolve financial vocabulary into evidence search terms."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import cache
import json
import logging
import re
from unicodedata import normalize

from .config import GLOSSARY_PATH


RELATION_FIELDS = ("representative_indicators", "direct_subcategories", "price_benchmarks")
# These labels need a market, an issuer or a product to identify a single entity.
CONTEXT_NAMES = {"央行", "证监会", "财政部", "商务部", "发改委", "国资委", "收益",
                 "美国银行", "非农", "现货", "市场", "银行", "通胀", "repo"}
PRODUCT_SUFFIX = re.compile(r"\s*(?:指数|指數|原油)?\s*(?:ETF|基金|期货|期貨|期权|期權|成分股|成份股)", re.I)

# The glossary lists the English and Chinese names of WTI as separate entries.
# Merge only this known translation pair before testing for ambiguous spellings.
CANONICAL_NAMES = {"West Texas Intermediate": "西得州原油"}
MARKET_SPELLINGS = {
    "西得州原油": ("WTI", "WTI原油", "WTI 原油", "美油", "纽油", "紐油", "西得克萨斯中质原油"),
    "西得克萨斯中质原油期货": ("WTI 原油期货", "WTI 期货"),
    "布兰特原油": ("布伦特原油", "布蘭特原油", "布油", "Brent", "Brent 原油", "布伦特", "布兰特", "布蘭特"),
    "黄金现货": ("现货金", "現貨金", "現貨黃金", "XAUUSD"),
    "白银现货": ("现货银", "現貨銀", "現貨白銀", "XAGUSD"),
    "现货铂金": ("铂金现货", "現貨鉑金", "鉑金現貨"),
    "现货钯金": ("钯金现货", "現貨鈀金", "鈀金現貨"),
    "纽约白银期货": ("紐約白銀期貨",),
    "纽约黄金期货": ("紐約黃金期貨",),
    "沪铜主力": ("沪铜主力合约", "滬銅主力", "滬銅主力合約"),
    "伦敦金属交易所铜期货": ("倫銅", "倫敦金屬交易所銅期貨"),
    "恒生科技指数": ("恒生科指", "恒科指", "恆科指", "恆生科指", "恒生科技指數", "恆生科技指數"),
    "恒生指数": ("恆指", "恒生指數", "恆生指數"),
}
QUOTE_QUESTION = re.compile(r"开盘|開盤|早盘|午间|盘中|尾盘|收盘|收盤|收市|收报|收報|报价|報價|报多少|報幾多")


@cache
def read_glossary() -> dict:
    try:
        return json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logging.getLogger(__name__).warning("无法读取金融词典。%s", exc)
        return {}


def word_key(word: str) -> str:
    return normalize("NFKC", word).strip().casefold()


def spelling_pattern(names: list[str]) -> re.Pattern:
    spellings = sorted(set(names), key=lambda name: (-len(name), name))
    alternatives = [
        (r"(?<![0-9A-Za-z])" if name[0].isascii() else "") + re.escape(name)
        + (r"(?![0-9A-Za-z])" if name[-1].isascii() else "")
        for name in spellings
    ]
    return re.compile("|".join(alternatives) or r"(?!)", re.I)


def mentions_asset(pattern: re.Pattern, text: str) -> bool:
    """An ETF or derivative named for an asset is not evidence for that asset."""
    return any(not PRODUCT_SUFFIX.match(text, m.end()) for m in pattern.finditer(text))


@dataclass(frozen=True)
class Entity:
    name: str
    spellings: tuple[str, ...]
    pattern: re.Pattern


@cache
def entities() -> tuple[dict[str, Entity], re.Pattern]:
    data = read_glossary()
    exact = defaultdict(set)
    family = defaultdict(dict)
    ambiguous = {word_key(word) for word in CONTEXT_NAMES}
    market = [{"term": name, "full_name": name, "aliases": aliases}
              for name, aliases in MARKET_SPELLINGS.items()]
    for entry in data.get("entries", []) + data.get("supplemental_entries", []) + market:
        if entry.get("requires_disambiguation"):
            ambiguous.add(word_key(entry["term"]))
            continue
        full_name = entry.get("full_name")
        if not full_name:
            continue
        name = CANONICAL_NAMES.get(full_name, full_name)
        key = word_key(name)
        for spelling in (name, full_name, entry["term"], *entry.get("abbreviations", []), *entry.get("aliases", [])):
            normalized = normalize("NFKC", spelling).strip()
            folded = word_key(normalized)
            if len(folded) > 1:
                family[key].setdefault(folded, normalized)
                exact[folded].add(key)
    lookup = {}
    for canonical, variants in family.items():
        names = [value for key, value in variants.items()
                 if len(exact[key]) == 1 and key not in ambiguous]
        if not names:
            continue
        entity = Entity(variants.get(canonical, names[0]), tuple(names), spelling_pattern(names))
        for name in names:
            lookup[word_key(name)] = entity
    masked = [*lookup, *ambiguous]
    return lookup, spelling_pattern(masked)


@dataclass(frozen=True)
class Lookup:
    entity: Entity
    queries: tuple[tuple[str, str], ...]
    use_entity_pattern: bool = False
    scope: re.Pattern | None = None


def quote_targets(question: str, lookups: list[Lookup]) -> list[Entity]:
    """Restrict the extra answer check to explicit, individually named price queries."""
    if not QUOTE_QUESTION.search(question):
        return []
    return [lookup.entity for lookup in lookups
            if not lookup.use_entity_pattern and lookup.entity.name in MARKET_SPELLINGS]


def find_lookups(question: str) -> list[Lookup]:
    question = normalize("NFKC", question)
    lookup, pattern = entities()
    results = []
    seen = set()
    for match in pattern.finditer(question):
        entity = lookup.get(word_key(match[0]))
        if entity is None or entity.name in seen or len(entity.spellings) < 2:
            continue
        if PRODUCT_SUFFIX.match(question, match.end()):
            continue
        # A price denomination must not give unrelated USD-quoted products
        # their own candidate slots. Preserve standalone currency questions.
        if entity.name in {"美元", "港元"} and (
            re.search(r"(?:多少|几多|幾多|\d)\s*$", question[:match.start()])
            or re.match(r"\s*/\s*(?:桶|吨|噸|盎司|安士|克|股|磅|加仑)", question[match.end():])
        ):
            continue
        seen.add(entity.name)
        other = sorted((name for name in entity.spellings if word_key(name) != word_key(match[0])),
                       key=lambda name: (name != entity.name, len(name), name))
        queries = [(match[0], question)]
        queries.extend((name, question[:match.start()] + name + question[match.end():]) for name in other)
        results.append(Lookup(entity, tuple(queries)))
        if len(results) == 4:
            break
    return results

