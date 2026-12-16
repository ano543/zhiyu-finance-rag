"""Local HTTP interface. Only server configuration can select a corpus or model."""
from contextlib import asynccontextmanager, nullcontext
import json
import os
from pathlib import Path
import sqlite3
from threading import Lock
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .compatible import ChatEndpoint
from .config import SOURCE_DB
from .cpi_review import CpiRelease
from .finance_rag import EmptyCorpusError, FinanceRag, MAX_QUESTION_CHARS
from .generator import LocalModelError
from .releases import ReleaseComparison
from .snapshot import SnapshotRag, temporary_demo


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)


class Source(BaseModel):
    ref: int
    source_id: str = ""
    published_at: str
    title: str = ""
    feed: str = ""
    text: str
    part: int = 0
    section: str = ""
    event_number: int = 0


class VerifiedFact(BaseModel):
    entity: str
    metric: str
    date: str
    period: str
    scope: str
    value: str
    unit: str
    quote: str
    source_id: str
    ref: int


class Movement(BaseModel):
    code: str
    label: str
    unit: str
    before: str | None = None
    after: str | None = None
    change_pct: str | None = None
    source: str | None = None
    missing: str | None = None


class Review(BaseModel):
    event: CpiRelease
    synthetic: bool
    minutes: int
    start: str
    end: str
    movements: list[Movement]


class Answer(BaseModel):
    answer: str
    route: str
    status: Literal["verified", "sourced", "partial", "refused"]
    synthetic: bool
    elapsed_ms: float
    sources: list[Source]
    facts: list[VerifiedFact] = Field(default_factory=list)
    comparisons: list[ReleaseComparison] = Field(default_factory=list)
    review: Review | None = None


class Service:
    def __init__(self, mode: str, path: Path):
        self.mode = mode
        self.lock = Lock()  # Protect mutable coverage, encoder and generation state.
        self.endpoint = ChatEndpoint.configured() if mode == "compatible" else None
        if mode == "local":
            self.rag = FinanceRag(path)
        else:
            self.rag = SnapshotRag(path, demo=mode == "demo", completion=self.endpoint)

    def status(self):
        with self.lock:
            stats = SnapshotRag(self.rag.source).refresh()
            return {"mode": self.mode, "remote_model": bool(self.endpoint and self.endpoint.remote),
                    "synthetic": self.rag.demo, "articles": stats["articles"],
                    "dates": stats["dates"], "timezone": "UTC+8", "max_question_chars": MAX_QUESTION_CHARS}

    def ask(self, question: str) -> Answer:
        start = perf_counter()
        with self.lock:
            result = self.rag.answer(question)
        route = result["route"]
        sources = [{"ref": n, **row} for n, row in enumerate(result["sources"], 1)]
        status = "sourced"
        if route == "refusal" or (not sources and route != "cpi_review"):
            status = "refused"
        elif route == "verified_facts":
            status = "verified"
        elif "证据不足" in result["answer"]:
            status = "partial"
        return Answer(**{**result, "sources": sources}, status=status,
                      synthetic=self.rag.demo or result.get("review", {}).get("synthetic", False),
                      elapsed_ms=round((perf_counter() - start) * 1000, 2))


UNAVAILABLE = (LocalModelError, EmptyCorpusError, sqlite3.Error, OSError)
FAILURE = "暂时无法读取新闻库或模型，请检查服务端配置。"


def event(kind: str, data: dict) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def create_app(mode: str | None = None, source: Path | None = None) -> FastAPI:
    mode = mode or os.environ.get("ZHIYU_WEB_MODE", "demo")
    if mode not in {"demo", "snapshot", "local", "compatible"}:
        raise ValueError("ZHIYU_WEB_MODE 仅支持 demo、snapshot、local、compatible")

    @asynccontextmanager
    async def lifespan(app):
        with (temporary_demo() if mode == "demo" else nullcontext(source or SOURCE_DB)) as path:
            app.state.service = Service(mode, path)
            yield

    app = FastAPI(title="知域金融问答", lifespan=lifespan, docs_url=None, redoc_url=None)
    hosts = os.getenv("ZHIYU_WEB_HOSTS", "localhost,127.0.0.1,[::1]").split(",")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[h.strip() for h in hosts])

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'"
        )
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_question(request, exc):
        return JSONResponse({"detail": f"请输入 1–{MAX_QUESTION_CHARS} 个字符的问题。"}, status_code=422)

    assets = Path(__file__).with_name("web_assets")
    app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(assets / "index.html")

    @app.get("/healthz")
    def health():
        try:
            app.state.service.status()
        except UNAVAILABLE:
            raise HTTPException(503, FAILURE) from None
        return {"status": "ok"}

    @app.get("/api/status")
    def status():
        try:
            return app.state.service.status()
        except UNAVAILABLE:
            raise HTTPException(503, FAILURE) from None

    @app.post("/api/ask", response_model=Answer)
    def ask(body: Question):
        try:
            return app.state.service.ask(body.question)
        except UNAVAILABLE:
            raise HTTPException(503, FAILURE) from None

    @app.post("/api/ask/stream", response_class=StreamingResponse,
              responses={200: {"content": {"text/event-stream": {}}}})
    async def stream(body: Question):
        """Send progress, then one validated answer. Never stream an unchecked draft."""
        async def events():
            yield event("progress", {"stage": "search"})
            try:
                result = await run_in_threadpool(app.state.service.ask, body.question)
            except UNAVAILABLE:
                yield event("error", {"detail": FAILURE})
                return
            yield event("result", result.model_dump(mode="json"))

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"X-Accel-Buffering": "no"})

    return app


def main():
    import uvicorn

    uvicorn.run(create_app(), host=os.getenv("ZHIYU_WEB_BIND", "127.0.0.1"), port=8000)


if __name__ == "__main__":
    main()
