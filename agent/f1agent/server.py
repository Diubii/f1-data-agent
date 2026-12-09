"""HTTP API used by the dashboard (web/src/agent/httpClient.ts).

GET  /models    -> ModelInfo[] with location (remote/local) and availability
POST /run       -> AgentResponse
POST /run/stream -> NDJSON events (thinking, text, turn_end, tool_result, retry), then done with the AgentResponse
POST /evaluate  -> NDJSON events (retry, recovered), then done with the EvaluationResponse (LLM judge, plus RAGAS with suite "full"),
                   called once the answer is written
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, AsyncIterator, Awaitable
from contextlib import aclosing
from typing import Any, Literal, TypeVar

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.types import Send

from .config import FRONTEND_ORIGINS, ModelConfig, load_models
from .evaluation import evaluate_answer
from .graph import run_agent, stream_agent
from .llms import ModelUnavailable, availability, build_llm
from .tools import all_tool_names, tool_catalogue

app = FastAPI(title="F1 upgrade agent")
app.add_middleware(CORSMiddleware, allow_origins=FRONTEND_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"])


T = TypeVar("T")


class RunBody(BaseModel):
    query: str
    modelId: str
    webSearch: bool = False
    # Race data tools over the OpenF1 API (results, timing, strategy, conditions); off by default.
    raceData: bool = False
    dataSource: Literal["pdf", "json"] = "pdf"
    # Tools the user switched off in the dashboard; the rest of the run's set stays available.
    disabledTools: list[str] = []


class EvaluateBody(BaseModel):
    question: str
    answer: str
    contexts: list[str] = []
    reference: str | None = None
    judgeModelId: str
    # "full": RAGAS and the LLM judge; "judge": the LLM judge alone.
    suite: Literal["full", "judge"] = "full"


def _model(model_id: str) -> ModelConfig:
    cfg = next((m for m in load_models() if m.id == model_id), None)
    if cfg is None:
        raise HTTPException(404, f"Unknown model: {model_id}")
    return cfg


async def _until_done(work: Awaitable[T], request: Request, label: str) -> T:
    """Honour the dashboard's Stop button: cancel the work when the browser aborts the fetch."""
    task = asyncio.ensure_future(work)
    while not task.done():
        await asyncio.wait({task}, timeout=0.5)
        if not task.done() and await request.is_disconnected():
            task.cancel()
            raise HTTPException(499, "Run aborted by the client")
    try:
        return task.result()
    except ModelUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:  # provider errors reach the UI as a readable message on the row
        raise HTTPException(502, f"{label} failed: {type(exc).__name__}: {exc}") from exc


@app.get("/models")
async def models() -> list[dict]:
    configs = load_models()
    checks = await asyncio.gather(*(availability(m) for m in configs))
    return [
        {
            "id": m.id,
            "label": m.label,
            "provider": m.provider,
            "location": m.location,
            "description": m.description,
            "available": ok,
            "unavailableReason": reason,
        }
        for m, (ok, reason) in zip(configs, checks)
    ]


@app.get("/tools")
async def tools() -> list[dict[str, str]]:
    return tool_catalogue()


def _prepare(body: RunBody) -> tuple[ModelConfig, Any, frozenset[str]]:
    """Checks shared by /run and /run/stream; they fail with a status code before any work starts."""
    cfg = _model(body.modelId)
    try:
        llm = build_llm(cfg, show_thinking=True)
    except ModelUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    unknown = set(body.disabledTools) - all_tool_names()
    if unknown:
        raise HTTPException(422, f"Unknown tools: {', '.join(sorted(unknown))}")
    return cfg, llm, frozenset(body.disabledTools)


@app.post("/run")
async def run(body: RunBody, request: Request) -> dict:
    cfg, llm, disabled = _prepare(body)
    return await _until_done(
        run_agent(llm, body.query, body.webSearch, body.dataSource, disabled, body.raceData), request, cfg.label
    )


class AgentStreamingResponse(StreamingResponse):
    def __init__(self, events: AsyncGenerator[str, None]) -> None:
        # No proxy buffering: each line must reach the browser as soon as it is written.
        super().__init__(events, media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})
        self.events = events

    async def stream_response(self, send: Send) -> None:
        send_body = super().stream_response

        async def send_events() -> None:
            async with aclosing(self.events):
                await send_body(send)

        # LangGraph needs to unwind its async tasks after cancellation. Starlette's
        # disconnect scope can interrupt that cleanup with repeated cancellations.
        task = asyncio.create_task(send_events())
        try:
            await asyncio.shield(task)
        finally:
            task.cancel()


@app.post("/run/stream")
async def run_stream(body: RunBody) -> StreamingResponse:
    """Same run as /run, streamed as NDJSON (one JSON event per line). When the browser aborts (Stop),
    the response cancels the agent task."""
    cfg, llm, disabled = _prepare(body)

    async def events() -> AsyncGenerator[str, None]:
        stream = stream_agent(llm, body.query, body.webSearch, body.dataSource, disabled, body.raceData)
        try:
            async with aclosing(stream):
                async for event in stream:
                    yield json.dumps(event, ensure_ascii=False, default=str) + "\n"
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # the status is already 200: report the failure as the last event
            logging.getLogger(__name__).exception("Streamed run failed")
            message = f"{cfg.label} failed: {type(exc).__name__}: {exc}"
            yield json.dumps({"type": "error", "message": message}, ensure_ascii=False) + "\n"

    return AgentStreamingResponse(events())


@app.post("/evaluate")
async def evaluate(body: EvaluateBody) -> StreamingResponse:
    """Scores one written answer, as NDJSON: `retry` and `recovered` events while a busy provider is retried,
    then `done` with the EvaluationResponse (or `error`). Stop cancels the generator and the work."""
    cfg = _model(body.judgeModelId)

    async def events() -> AsyncIterator[str]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        task = asyncio.ensure_future(
            evaluate_answer(cfg, body.question, body.answer, body.contexts, body.reference, queue.put_nowait, body.suite)
        )
        try:
            while not task.done() or not queue.empty():
                getter = asyncio.ensure_future(queue.get())
                await asyncio.wait({task, getter}, return_when=asyncio.FIRST_COMPLETED)
                if getter.done():
                    yield json.dumps(getter.result(), ensure_ascii=False, default=str) + "\n"
                else:
                    getter.cancel()
            try:
                yield json.dumps({"type": "done", "response": task.result()}, ensure_ascii=False, default=str) + "\n"
            except Exception as exc:  # the status is already 200: report the failure as the last event
                logging.getLogger(__name__).exception("Streamed evaluation failed")
                message = f"Judge {cfg.label} failed: {type(exc).__name__}: {exc}"
                yield json.dumps({"type": "error", "message": message}, ensure_ascii=False) + "\n"
        finally:
            task.cancel()

    return StreamingResponse(events(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"})
