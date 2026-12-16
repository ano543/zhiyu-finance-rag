"""Read-only, model-free news QA using the same routing as the desktop."""
from contextlib import closing, contextmanager
from datetime import date
from itertools import islice
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from .config import PACKAGED
from .finance_chunks import NewsChunk, news_heading, numbered_events
from .finance_rag import EmptyCorpusError, FinanceRag, TOP_K, refusal
from .retrieval import lexical_scores, ranked_candidates, spread_dates


@contextmanager
def temporary_demo():
    """Use a disposable synthetic database, aligned with the bundled CPI event."""
    if PACKAGED:
        from .demo.build_demo_db import build
    else:
        from demo.build_demo_db import build
    with TemporaryDirectory(prefix="zhiyu-") as tmp:
        path = Path(tmp) / "news.sqlite3"
        build(date(2026, 11, 30), path)
        yield path


class SnapshotRag(FinanceRag):
    def refresh(self, force: bool = False) -> dict:
        if not self.source.is_file():
            raise EmptyCorpusError("找不到本地新闻库，请先准备数据或改用演示模式。")
        with closing(sqlite3.connect(self.source.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            db.execute("BEGIN")
            _, _, self.days, self.partial_days, n = self.read_coverage(db)
        self.stats = {"articles": n, "dates": self.days}
        return self.stats

    def scoped_chunks(self, days: list[str]) -> list[dict]:
        return self.scoped_material(days)[0]

    def scoped_material(self, scope: list[str]):
        articles = self.articles_in_scope(scope)
        rows = []
        for article in articles:
            title, body = news_heading(article["title"], article["text"])
            for i, event in enumerate(numbered_events(body) or [NewsChunk(body)]):
                rows.append({**article, "title": title, "text": event.text, "part": i,
                             "source_id": article["id"], "section": event.section,
                             "event_group": event.group, "event_number": event.number})
        return rows, articles

    def retrieve(self, question, rows, *, limit=TOP_K):
        """Independent lexical probe. Never treat relevance as verification."""
        documents = (row["title"] + "\n" + row["text"] for row in rows)
        _, scores = lexical_scores(question, documents, with_bm25=True)
        order = ranked_candidates(scores, scores > 0, len(rows))
        return [self.source_fields(rows[i]) for i in islice(spread_dates(question, rows, order), max(0, limit))]

    def answer_open(self, question, query, rows, prefix, on_retrieved):
        if self.completion is not None:
            return super().answer_open(question, query, rows, prefix, on_retrieved)
        return refusal("只读模式没有匹配到可核对的事实。请明确日期、品种和指标，或改用本地模型模式。")
