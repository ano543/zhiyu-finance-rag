"""Optional stable reranking of an already selected evidence set."""
import re

from .facts import extract, requested
from .macro import mentions, supported_macro


# A separate request for interpretation keeps the full question on the open
# route. Use its factual part for ranking only, never for accepting an answer.
FOLLOW_UP = re.compile(
    r"[,，;；?？]\s*(?:请|并请|并)?(?:为什么(?:上涨|下跌)?|如何解读|说明原因|解释原因|分析原因|怎么看)[?？。]?$"
)


def rerank(question: str, sources: list[dict]) -> list[dict]:
    """Promote explicit field matches. No additions, deletions or score thresholds."""
    if len(sources) < 2:
        return sources
    intent = requested(FOLLOW_UP.sub("", question))
    if intent:
        def priority(row):
            return any(intent.matches_dimensions(fact) and fact.unit_matches_metric and intent.accepts_unit(fact.unit)
                       for fact in extract(row["text"]))

    elif any(mentions(question)):
        def priority(row):
            return supported_macro(question, [row])
    else:
        return sources
    return sorted(sources, key=priority, reverse=True)
