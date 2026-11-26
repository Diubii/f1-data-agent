"""HTTP API used by the dashboard (web/src/agent/httpClient.ts).

GET  /models  -> ModelInfo[] with location (remote/local) and availability
POST /run     -> AgentResponse
"""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .config import FRONTEND_ORIGINS, load_models
from .graph import run_agent
from .llms import ModelUnavailable, availability, build_llm
from .tools import all_tool_names, tool_catalogue

app = FastAPI(title="F1 upgrade agent")
app.add_middleware(CORSMiddleware, allow_origins=FRONTEND_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"])


class RunBody(BaseModel):
    query: str
    modelId: str
    approach: Literal["direct", "validated"]
    webSearch: bool = False
    dataSource: Literal["pdf", "json"] = "pdf"
    # Tools the user switched off in the dashboard; the rest of the run's set stays available.
    disabledTools: list[str] = []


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


@app.post("/run")
async def run(body: RunBody, request: Request) -> dict:
    cfg = next((m for m in load_models() if m.id == body.modelId), None)
    if cfg is None:
        raise HTTPException(404, f"Unknown model: {body.modelId}")
    try:
        llm = build_llm(cfg)
    except ModelUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc

    unknown = set(body.disabledTools) - all_tool_names()
    if unknown:
        raise HTTPException(422, f"Unknown tools: {', '.join(sorted(unknown))}")
    disabled = frozenset(body.disabledTools)

    # Honour the dashboard's Stop button: cancel the graph when the browser aborts the fetch.
    task = asyncio.create_task(run_agent(llm, body.query, body.approach, body.webSearch, body.dataSource, disabled))
    while not task.done():
        await asyncio.wait({task}, timeout=0.5)
        if not task.done() and await request.is_disconnected():
            task.cancel()
            raise HTTPException(499, "Run aborted by the client")
    try:
        return task.result()
    except Exception as exc:  # provider errors reach the UI as a readable message on the row
        raise HTTPException(502, f"{cfg.label} failed: {type(exc).__name__}: {exc}") from exc
