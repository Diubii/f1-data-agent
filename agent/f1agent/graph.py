"""The two approaches the brief asks to compare, built as in the course notebooks.

- direct:    a ReAct agent (`create_react_agent`, notebook 02) answers straight away.
- validated: a cyclic LangGraph (notebook 03): the ReAct agent is the Solver, a Validator
             with structured output checks the answer against the tool observations and
             sends it back with feedback, at most MAX_ATTEMPTS times.
"""

from __future__ import annotations

import json
import operator
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage, messages_to_dict
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import create_react_agent
from pydantic import BaseModel, Field

from .tools import TOOLS

Approach = Literal["direct", "validated"]

MAX_ATTEMPTS = 2
RECURSION_LIMIT = 30

SYSTEM_PROMPT = """You are a data agent for Formula 1 teams. You answer questions about the technical \
upgrades each team declared in the FIA Car Presentation Submissions documents.

Rules:
1. Data exists only for the 2024, 2025 and 2026 seasons. If the question is about any other season, \
say it is out of scope and give no figure.
2. Use only what the tools return. Never answer from memory and never invent a value. If the documents \
are missing or do not contain the answer, say so plainly.
3. Start with list_documents, then read the relevant pages with read_document.
4. If the question is ambiguous (e.g. "most active" could mean number of upgrades or number of Grand Prix \
with upgrades), state the interpretation you chose before the answer.
5. Cite the documents (path and page) your figures come from.
6. Answer in English, concisely, with the figures first."""


class Validation(BaseModel):
    approved: bool = Field(
        description="True only if every figure and claim in the answer is supported by the tool observations, "
        "seasons outside 2024-2026 are declared out of scope, and an ambiguous question has its interpretation stated."
    )
    feedback: str = Field(description="If approved, write 'OK'. Otherwise list exactly what to fix.")


class SolveState(TypedDict, total=False):
    question: str
    iterations: int
    answer: str
    feedback: str
    approved: bool
    # One entry per Solver run, one per Validator run, in order: the trace is rebuilt from them.
    trace: Annotated[list[dict[str, Any]], operator.add]


# ---------------------------------------------------------------- message helpers


def text_of(content: Any) -> str:
    """Gemini may return a list of parts instead of a string (see notebook 03)."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [p if isinstance(p, str) else p.get("text", "") for p in content if isinstance(p, (str, dict))]
        return "\n".join(p for p in parts if p).strip()
    return str(content or "").strip()


def _attempt_steps(messages: list[BaseMessage], draft_title: str | None) -> list[dict[str, str]]:
    steps: list[dict[str, str]] = []
    for msg in messages:
        if isinstance(msg, AIMessage):
            text = text_of(msg.content)
            if msg.tool_calls:
                if text:
                    steps.append({"kind": "thought", "title": "Thought", "content": text})
                for call in msg.tool_calls:
                    steps.append(
                        {
                            "kind": "query",
                            "title": f"Action: {call['name']}",
                            "content": json.dumps(call.get("args", {}), ensure_ascii=False, indent=2),
                        }
                    )
            elif draft_title and text:
                steps.append({"kind": "thought", "title": draft_title, "content": text})
        elif isinstance(msg, ToolMessage):
            content = text_of(msg.content)
            steps.append(
                {
                    "kind": "result",
                    "title": f"Observation: {msg.name or 'tool'}",
                    "content": content if len(content) <= 2000 else content[:2000] + "\n[truncated]",
                }
            )
    return steps


def _sources(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    observations = {m.tool_call_id: text_of(m.content) for m in messages if isinstance(m, ToolMessage)}
    seen: set[tuple[str, int | None]] = set()
    sources: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, AIMessage):
            continue
        for call in msg.tool_calls:
            if call["name"] != "read_document":
                continue
            path = str(call["args"].get("path", ""))
            page = call["args"].get("page") or 1
            observation = observations.get(call.get("id") or "", "")
            if not path or (path, page) in seen or observation.startswith(("Not an FIA", "Document not found")):
                continue
            seen.add((path, page))
            body = observation.split("\n", 1)[1] if "\n" in observation else observation
            source: dict[str, Any] = {"label": PurePosixPath(path).stem, "path": path, "page": int(page)}
            if body:
                source["excerpt"] = body[:280] + ("…" if len(body) > 280 else "")
            sources.append(source)
    return sources


def _usage(messages: list[BaseMessage]) -> dict[str, int | None]:
    """Sum the provider-reported usage. If any call did not report it, the total is unknown: null."""
    calls = [m for m in messages if isinstance(m, AIMessage)]
    if not calls or any(not m.usage_metadata for m in calls):
        return {"inputTokens": None, "outputTokens": None}
    return {
        "inputTokens": sum(m.usage_metadata["input_tokens"] for m in calls),  # type: ignore[index]
        "outputTokens": sum(m.usage_metadata["output_tokens"] for m in calls),  # type: ignore[index]
    }


def _evidence(messages: list[BaseMessage]) -> str:
    parts = [f"[{m.name}] {text_of(m.content)[:3000]}" for m in messages if isinstance(m, ToolMessage)]
    return "\n\n".join(parts) or "(the agent called no tool)"


# ---------------------------------------------------------------- graphs


def build_direct(llm: BaseChatModel):
    return create_react_agent(llm, TOOLS, prompt=SYSTEM_PROMPT)


def build_validated(llm: BaseChatModel):
    solver_agent = create_react_agent(llm, TOOLS, prompt=SYSTEM_PROMPT)
    judge = llm.with_structured_output(Validation, include_raw=True)

    async def solver(state: SolveState, config: RunnableConfig) -> SolveState:
        prompt = state["question"]
        if state.get("feedback"):
            prompt += (
                f"\n\nA reviewer rejected your previous answer:\n{state.get('answer', '')}\n\n"
                f"Reviewer feedback: {state['feedback']}\nAnswer again and fix these points."
            )
        result = await solver_agent.ainvoke({"messages": [HumanMessage(prompt)]}, config)
        messages: list[BaseMessage] = result["messages"]
        iteration = state.get("iterations", 0) + 1
        return {
            "answer": text_of(messages[-1].content),
            "iterations": iteration,
            "trace": [{"type": "attempt", "n": iteration, "messages": messages}],
        }

    async def validator(state: SolveState, config: RunnableConfig) -> SolveState:
        attempt = state["trace"][-1]["messages"]
        prompt = (
            "You are a strict reviewer of a data agent for F1 technical upgrades (seasons 2024-2026 only).\n"
            f"[QUESTION]: {state['question']}\n\n[TOOL OBSERVATIONS]:\n{_evidence(attempt)}\n\n"
            f"[ANSWER]: {state['answer']}\n\n"
            "Check: 1) every figure and claim is supported by the observations; 2) a season outside 2024-2026 "
            "is declared out of scope; 3) an ambiguous question has its interpretation stated; "
            "4) the answer cites the documents it uses. Missing data honestly reported is acceptable."
        )
        out = await judge.ainvoke(prompt, config)
        verdict: Validation | None = out.get("parsed")
        if verdict is None:
            verdict = Validation(approved=False, feedback=f"The validator output could not be parsed: {out.get('parsing_error')}")
        return {
            "approved": verdict.approved,
            "feedback": verdict.feedback,
            "trace": [{"type": "validation", "verdict": verdict.model_dump(), "message": out.get("raw")}],
        }

    def next_step(state: SolveState) -> str:
        if state.get("approved") or state.get("iterations", 0) >= MAX_ATTEMPTS:
            return "end"
        return "retry"

    workflow = StateGraph(SolveState)
    workflow.add_node("Solver", solver)
    workflow.add_node("Validator", validator)
    workflow.add_edge(START, "Solver")
    workflow.add_edge("Solver", "Validator")
    workflow.add_conditional_edges("Validator", next_step, {"end": END, "retry": "Solver"})
    return workflow.compile()


# ---------------------------------------------------------------- entry point


async def run_agent(llm: BaseChatModel, question: str, approach: Approach) -> dict[str, Any]:
    """Run one question and return the dashboard's AgentResponse shape."""
    config: RunnableConfig = {"recursion_limit": RECURSION_LIMIT}

    if approach == "direct":
        result = await build_direct(llm).ainvoke({"messages": [HumanMessage(question)]}, config)
        messages: list[BaseMessage] = result["messages"]
        llm_calls = [m for m in messages if isinstance(m, AIMessage)]
        tool_calls = sum(len(m.tool_calls) for m in llm_calls)
        return {
            "reasoning": _attempt_steps(messages, draft_title=None),
            "answer": text_of(messages[-1].content),
            "sources": _sources(messages),
            "usage": _usage(messages),
            "stepCount": len(llm_calls) + tool_calls,
            "raw": {"approach": approach, "messages": messages_to_dict(messages)},
        }

    state = await build_validated(llm).ainvoke({"question": question, "iterations": 0}, config)
    reasoning: list[dict[str, str]] = []
    all_messages: list[BaseMessage] = []
    for entry in state["trace"]:
        if entry["type"] == "attempt":
            all_messages.extend(entry["messages"])
            reasoning.extend(_attempt_steps(entry["messages"], draft_title=f"Draft answer {entry['n']}"))
        else:
            verdict = entry["verdict"]
            reasoning.append(
                {
                    "kind": "validation",
                    "title": "Validator: approved" if verdict["approved"] else "Validator: rejected",
                    "content": verdict["feedback"],
                }
            )
            if isinstance(entry.get("message"), AIMessage):
                all_messages.append(entry["message"])

    llm_calls = [m for m in all_messages if isinstance(m, AIMessage)]
    tool_calls = sum(len(m.tool_calls) for m in llm_calls)
    final_attempt = [e for e in state["trace"] if e["type"] == "attempt"][-1]["messages"]
    answer = state.get("answer", "")
    if not state.get("approved"):
        answer += f"\n\n(Not approved by the validator after {MAX_ATTEMPTS} attempts: {state.get('feedback', '')})"
    return {
        "reasoning": reasoning,
        "answer": answer,
        "sources": _sources(final_attempt),
        "usage": _usage(all_messages),
        "stepCount": len(llm_calls) + tool_calls,
        "raw": {
            "approach": approach,
            "approved": bool(state.get("approved")),
            "attempts": state.get("iterations"),
            "messages": messages_to_dict(all_messages),
        },
    }
