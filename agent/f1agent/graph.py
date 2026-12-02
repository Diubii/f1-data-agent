"""The two approaches the brief asks to compare, built as in the course notebooks.

- direct:    a ReAct agent (`create_react_agent`, notebook 02) answers straight away.
- validated: a cyclic LangGraph (notebook 03): the ReAct agent is the Solver, a Validator
             with structured output checks the answer against the tool observations and
             sends it back with feedback, at most MAX_ATTEMPTS times.
"""

from __future__ import annotations

import json
import operator
import re
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage, messages_to_dict
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import create_react_agent
from pydantic import BaseModel, Field

from .tools import DataSource, get_tools

Approach = Literal["direct", "validated"]

MAX_ATTEMPTS = 2
RECURSION_LIMIT = 40
# What create_react_agent writes when it runs out of steps: not a model call, not an answer.
STEP_LIMIT_TEXT = "Sorry, need more steps to process this request."

# 1- un pò stringente che gli stiamo dicendo che deve dare informazioni solo sui documenti FIA Car Presentation Submissions documents perchè se do FASTAPI
# Fare in modo che si possa cambiare la persona quindi SystemPrompt composto da varie parti: Agent persona + ....

# N.B hard limits of 40 iterazioni e 5 web search decisi arbitrariamente magari si può provare a variarli e vedere se cambia qualcosa. 


SYSTEM_PROMPT = """You are a data agent for Formula 1 teams. You answer questions about the technical \
upgrades each team declared in the FIA Car Presentation Submissions documents.

Rules:
1. Data exists only for the 2024, 2025 and 2026 seasons. If the question is about any other season, \
say it is out of scope and give no figure.
2. Use only what the tools return. Never answer from memory and never invent a value. {missing_rule}
3. {tools_rule}
4. If the question is ambiguous (e.g. "most active" could mean number of upgrades or number of Grand Prix \
with upgrades), state the interpretation you chose before the answer.
5. Cite the documents (path and page) your figures come from.
6. Answer in English, concisely, with the figures first."""

NO_WEB_MISSING_RULE = "If the documents are missing or do not contain the answer, say so plainly."

WEB_MISSING_RULE = """Web search is enabled. If the local documents are missing or do not contain \
the answer, you MUST call web_search before answering: the FIA publishes every Car Presentation Submissions \
document on fia.com, so search for it (e.g. "FIA <Grand Prix> <season> car presentation submissions") and for \
reliable summaries of it. When a result points to the document itself (a fia.com PDF), open it with \
read_web_page instead of searching again. Use at most 5 searches: if they find nothing, stop and say the \
data is unavailable. Prefer fia.com and team sites, cite every web page you use by URL, and say clearly \
which figures come from the web rather than from the local documents."""

#da rivedere forse cosa fare dopo aver aperto il documento giusto. 
PDF_TOOLS_RULE = """Start with list_documents. Open a document without a page to get its page index, then \
read only the pages you need (each team has its own page)."""

#TODO Da vedere se solo qui passiamo delle descrizioni dei tool e nel caso sia così
#aggiungere magari un file Markdown per ciascun tool (una skill) che l'agente può consultare
#per avere maggiori dettagli e magari anche degli esempi di input output di ciascun tool
JSON_TOOLS_RULE = """The documents are available as structured data extracted from the FIA PDFs. For any \
count, ranking or comparison call query_updates with filters (season, team, grand_prix, reason_category, \
component) and use its TOTAL and breakdowns as they are: do not count rows yourself. Use list_events to see \
which Grand Prix exist, and read_event only when you need the descriptions of the updates. Cite the PDF path \
and page that each row carries."""


def system_prompt(web_search: bool, data_source: DataSource = "pdf") -> str:
    return SYSTEM_PROMPT.format(
        missing_rule=WEB_MISSING_RULE if web_search else NO_WEB_MISSING_RULE,
        tools_rule=JSON_TOOLS_RULE if data_source == "json" else PDF_TOOLS_RULE,
    )

#TODO: espandere qui la validation delle query assomiglia a LLM as a JUDGE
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


_THINK_RE = re.compile(r"<think>(.*?)</think>", re.DOTALL)


def _split_think(text: str) -> tuple[str, str]:
    """Separate `<think>...</think>` reasoning blocks from the visible reply."""
    matches = [m.strip() for m in _THINK_RE.findall(text) if m.strip()]
    if not matches:
        return "", text
    visible = _THINK_RE.sub("", text).strip()
    return "\n\n".join(matches), visible


def text_of(content: Any) -> str:
    """Gemini may return a list of parts instead of a string (see notebook 03)."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [p if isinstance(p, str) else p.get("text", "") for p in content if isinstance(p, (str, dict))]
        return "\n".join(p for p in parts if p).strip()
    return str(content or "").strip()


def truncated(msg: BaseMessage) -> bool:
    """The provider stopped generating because the token budget ran out, not because the model finished."""
    meta = getattr(msg, "response_metadata", None) or {}
    reason = str(meta.get("done_reason") or meta.get("finish_reason") or "").lower()
    return reason in {"length", "max_tokens"}


TRUNCATED_STEP = {
    "kind": "validation",
    "title": "Warning: output cut by the token limit",
    "content": "The provider stopped this reply because the context window or output budget was full "
    "(done_reason/finish_reason = length). The reply below is incomplete.",
}


def _attempt_steps(messages: list[BaseMessage], draft_title: str | None) -> list[dict[str, str]]:
    steps: list[dict[str, str]] = []
    for msg in messages:
        if isinstance(msg, AIMessage):
            thinking, visible = _split_think(text_of(msg.content))
            if truncated(msg):
                steps.append(TRUNCATED_STEP)
            if msg.tool_calls:
                combined = "\n\n".join(p for p in (thinking, visible) if p)
                if combined:
                    steps.append({"kind": "thought", "title": "Thought", "content": combined})
                for call in msg.tool_calls:
                    steps.append(
                        {
                            "kind": "query",
                            "title": f"Action: {call['name']}",
                            "content": json.dumps(call.get("args", {}), ensure_ascii=False, indent=2),
                        }
                    )
            else:
                if thinking:
                    steps.append({"kind": "thought", "title": "Thought", "content": thinking})
                if draft_title and visible:
                    steps.append({"kind": "thought", "title": draft_title, "content": visible})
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


MAX_TOOL_OUTPUT = 20_000


def _tool_calls(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    """Every tool call with its arguments and full output, in order, for the dashboard's Tool output list."""
    outputs = {m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)}
    calls: list[dict[str, Any]] = []
    for msg in messages:
        if not isinstance(msg, AIMessage):
            continue
        for call in msg.tool_calls:
            result = outputs.get(call.get("id") or "")
            output = text_of(result.content) if result else "(no output: the run stopped before the tool answered)"
            if len(output) > MAX_TOOL_OUTPUT:
                output = output[:MAX_TOOL_OUTPUT] + f"\n[cut at {MAX_TOOL_OUTPUT} characters]"
            calls.append({"name": call["name"], "args": call.get("args", {}), "output": output})
    return calls


def _is_llm_call(msg: BaseMessage) -> bool:
    """A real model call: excludes the placeholder create_react_agent writes when it runs out of steps."""
    return isinstance(msg, AIMessage) and not (not msg.tool_calls and text_of(msg.content) == STEP_LIMIT_TEXT)


def _final_answer(messages: list[BaseMessage]) -> str:
    last = messages[-1]
    if isinstance(last, AIMessage) and not _is_llm_call(last):
        return (
            f"No answer: the agent reached the step limit ({RECURSION_LIMIT}) before answering. "
            "See the reasoning for what it tried."
        )
    thinking, text = _split_think(text_of(last.content))
    if truncated(last):
        return (text + "\n\n" if text else "") + "(Incomplete: the reply was cut by the token limit.)"
    if text:
        return text
    # Small local models sometimes end the loop with an empty turn, or put everything in their hidden
    # thinking. Say so instead of showing a blank answer.
    if not thinking and isinstance(last, AIMessage):
        thinking = text_of(last.additional_kwargs.get("reasoning_content", ""))
    if thinking:
        return f"No answer: the model ended with an empty reply. Its last thinking was:\n\n{thinking}"
    return "No answer: the model ended with an empty reply after its tool calls. See the reasoning for what it tried."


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
            page = call["args"].get("page")
            observation = observations.get(call.get("id") or "", "")
            if page is None or not path or (path, page) in seen or observation.startswith(("Not an FIA", "Document not found")):
                continue
            seen.add((path, page))
            body = observation.split("\n", 1)[1] if "\n" in observation else observation
            source: dict[str, Any] = {"label": PurePosixPath(path).stem, "path": path, "page": int(page)}
            if body:
                source["excerpt"] = body[:280] + ("…" if len(body) > 280 else "")
            sources.append(source)
    # JSON tools return their FIA sources (PDF path and first page of the team) as the artifact.
    for msg in messages:
        if isinstance(msg, ToolMessage) and msg.name in ("list_events", "query_updates", "read_event") and isinstance(msg.artifact, list):
            for src in msg.artifact:
                key = (src.get("path", ""), src.get("page"))
                if src.get("path") and key not in seen:
                    seen.add(key)
                    sources.append(src)
    # Web pages the agent opened are its sources. Bare search hits count only if it opened none.
    opened = False
    for msg in messages:
        if not isinstance(msg, AIMessage):
            continue
        for call in msg.tool_calls:
            if call["name"] != "read_web_page":
                continue
            url = str(call["args"].get("url", ""))
            page = call["args"].get("page")
            observation = observations.get(call.get("id") or "", "")
            index_only = "index of" in observation.split("\n", 1)[0]
            if not url or index_only or (url, page) in seen or observation.startswith(("Could not open", "Only http")):
                continue
            seen.add((url, page))
            opened = True
            body = observation.split("\n", 1)[1] if "\n" in observation else observation
            source = {"label": PurePosixPath(url.split("?")[0]).name or url, "url": url}
            if "PDF page" in observation.split("\n", 1)[0]:
                source["page"] = int(page or 1)
            if body:
                source["excerpt"] = body[:280] + ("…" if len(body) > 280 else "")
            sources.append(source)
    for msg in [] if opened else messages:
        if isinstance(msg, ToolMessage) and msg.name == "web_search" and isinstance(msg.artifact, list):
            for hit in msg.artifact:
                key = (hit.get("url", ""), None)
                if not hit.get("url") or key in seen:
                    continue
                seen.add(key)
                sources.append({"label": hit.get("title") or hit["url"], "url": hit["url"], "excerpt": hit.get("snippet", "")})
    return sources


def _usage(messages: list[BaseMessage]) -> dict[str, int | None]:
    """Sum the provider-reported usage. If any call did not report it, the total is unknown: null."""
    calls = [m for m in messages if _is_llm_call(m)]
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


def build_direct(llm: BaseChatModel, web_search: bool, data_source: DataSource = "pdf"):
    return create_react_agent(llm, get_tools(web_search, data_source), prompt=system_prompt(web_search, data_source))


def build_validated(llm: BaseChatModel, web_search: bool, data_source: DataSource = "pdf"):
    solver_agent = create_react_agent(llm, get_tools(web_search, data_source), prompt=system_prompt(web_search, data_source))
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
            "answer": _final_answer(messages),
            "iterations": iteration,
            "trace": [{"type": "attempt", "n": iteration, "messages": messages}],
        }

    async def validator(state: SolveState, config: RunnableConfig) -> SolveState:
        attempt = state["trace"][-1]["messages"]
        prompt = (
            "You are a strict reviewer of a data agent for F1 technical upgrades (seasons 2024-2026 only).\n"
            f"[QUESTION]: {state['question']}\n\n[TOOL OBSERVATIONS]:\n{_evidence(attempt)}\n\n"
            f"[ANSWER]: {state['answer']}\n\n"
            "Check: 1) every figure and claim is supported by the observations (web results count only if "
            "the answer says they come from the web and cites the URL); 2) a season outside 2024-2026 "
            "is declared out of scope; 3) an ambiguous question has its interpretation stated; "
            "4) the answer cites the documents it uses. "
            + (
                "5) web search was enabled: if the local documents lacked the answer, the agent must have tried "
                "web_search before reporting the data as unavailable."
                if web_search
                else "Missing data honestly reported is acceptable."
            )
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


async def run_agent(
    llm: BaseChatModel, question: str, approach: Approach, web_search: bool = False, data_source: DataSource = "pdf"
) -> dict[str, Any]:
    """Run one question and return the dashboard's AgentResponse shape."""
    config: RunnableConfig = {"recursion_limit": RECURSION_LIMIT}

    if approach == "direct":
        result = await build_direct(llm, web_search, data_source).ainvoke({"messages": [HumanMessage(question)]}, config)
        messages: list[BaseMessage] = result["messages"]
        llm_calls = [m for m in messages if _is_llm_call(m)]
        tool_calls = sum(len(m.tool_calls) for m in llm_calls)
        return {
            "reasoning": _attempt_steps(messages, draft_title=None),
            "answer": _final_answer(messages),
            "sources": _sources(messages),
            "toolCalls": _tool_calls(messages),
            "usage": _usage(messages),
            "stepCount": len(llm_calls) + tool_calls,
            "raw": {"approach": approach, "webSearch": web_search, "dataSource": data_source, "messages": messages_to_dict(messages)},
        }

    state = await build_validated(llm, web_search, data_source).ainvoke({"question": question, "iterations": 0}, config)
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

    llm_calls = [m for m in all_messages if _is_llm_call(m)]
    tool_calls = sum(len(m.tool_calls) for m in llm_calls)
    final_attempt = [e for e in state["trace"] if e["type"] == "attempt"][-1]["messages"]
    answer = state.get("answer", "")
    if not state.get("approved"):
        answer += f"\n\n(Not approved by the validator after {MAX_ATTEMPTS} attempts: {state.get('feedback', '')})"
    return {
        "reasoning": reasoning,
        "answer": answer,
        "sources": _sources(final_attempt),
        "toolCalls": _tool_calls(final_attempt),
        "usage": _usage(all_messages),
        "stepCount": len(llm_calls) + tool_calls,
        "raw": {
            "approach": approach,
            "webSearch": web_search,
            "dataSource": data_source,
            "approved": bool(state.get("approved")),
            "attempts": state.get("iterations"),
            "messages": messages_to_dict(all_messages),
        },
    }
