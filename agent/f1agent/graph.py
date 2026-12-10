"""The agent: a ReAct loop over the FIA documents.

There is no validator inside the loop any more: the answer is judged only once it is written,
by `evaluation.py` (RAGAS + LLM judge), through the separate POST /evaluate call.
"""

from __future__ import annotations

import re

import json
from collections.abc import AsyncGenerator
from contextlib import aclosing
from pathlib import PurePosixPath
from typing import Any, Literal
from uuid import uuid4

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolCall,
    ToolMessage,
    messages_to_dict,
)
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.managed import RemainingSteps
from langgraph.prebuilt import ToolNode
from langgraph.types import Command
from pydantic import ValidationError

from .llms import retry_label
from .math_tools import MATH_TOOLS
from .openf1_tools import OPENF1_NAMES
from .tools import DataSource, get_tools

RECURSION_LIMIT = 200
# A tool call written as text in the reply: {"name": "session_result", "parameters": {...}}
TEXT_TOOL_CALL = re.compile(r'\{\s*"name"\s*:\s*"([A-Za-z_]\w*)"\s*,\s*"(?:parameters|arguments)"\s*:?')

# Internal marker for an exhausted graph budget.
STEP_LIMIT_TEXT = "Sorry, need more steps to process this request."
DUPLICATE_TOOL_RESULT = "This call was already attempted with the same arguments. Use its earlier result."
# A math call asked for in the same batch as the data calls it needs cannot use their results yet.
DEFERRED_MATH_RESULT = (
    "Not run: it was asked for together with the tools that get its figures, so those figures were not known yet. "
    "Read the results of the other tools above, then call {name} again with their figures."
)
# Consecutive tool batches made only of repeated calls before the model must answer without tools.
# One such batch is tolerated: Gemini sometimes repeats a call once, then moves on.
MAX_DUPLICATE_BATCHES = 2

SYSTEM_PROMPT = """You are a data agent for Formula 1 teams, commentators and fans. You answer questions about the technical \
upgrades each team brought to each race and on data about race results, timings and conditions of the track. 
You can combine performance data if tools are available with upgrades data to answer more complex analysis queries.

Rules:
1. Data about technical upgrades exists only for the 2024, 2025 and 2026 seasons. If the question is about any other season and targets upgrades, \
say it is out of scope and give no figure.
2. Use only what the tools return. Never answer from memory and never invent a value. {missing_rule}
3. {tools_rule}{race_rule}{math_rule}
4. If the question is ambiguous (e.g. "most active" could mean number of upgrades or number of Grand Prix \
with upgrades), always state the interpretation you chose before the answer and justify it.
5. Cite the sources of your figures. Include a document path and page when the tool result supplies them.
6. Answer in English, concisely, with the figures first.
7. Keep in mind what season/year is the prompt about, if the prompt does not explicitly refer to any season focus on 2026

Team facts:
- Before 2026 season team Cadillac and team Audi do not exist
- In 2026 Audi substitutes Sauber 
- In 2026 Cadillac joins as a new team
- In 2024 and 2025 the teams are 10
- In 2026 the teams are 11.
"""

GOAL_REMINDER = """Before choosing the next tool or writing the final answer, check your progress
against the original user request below.

<original_request>
{original_query}
</original_request>

- Check that the evidence covers the requested metric, entities, filters, and
  timeframe. For upgrade claims, use evidence from the FIA Car Presentation
  Submissions and cite the document and page.
- Use an available tool if you still need evidence. If the requested metric or
  data is unavailable, state what is missing. If the season is outside
  2024–2026, say it is out of scope.
- For an ambiguous request, state the interpretation you use. When you have
  enough evidence, answer the original question and cite your sources.{math_reminder}"""

# Sent once when a reply only describes tool calls ("I will call query_updates", "div(43, 32)"): small models
# write the plan, or figures they never fetched, instead of calling the tools.
DESCRIBED_CALLS_NUDGE = (
    "Your reply describes tool calls ({names}) instead of making them, so none of them ran and its figures are not "
    "from the data. Call the tools now. Do not write the calls as text."
)

MAX_NUDGES = 2

# Appended to the reminder when the run has math tools: small models otherwise compute in their head.
MATH_REMINDER = """
- If the answer needs arithmetic ({ops}), call {names} with the figures
  from the tool results. Never compute it yourself."""
MATH_NAMES = frozenset(t.name for t in MATH_TOOLS)
MATH_OPS = {"sum": "a total", "avg": "an average", "mul": "a product or a percentage", "div": "a ratio or a share"}

NO_WEB_MISSING_RULE = "If the documents are missing or do not contain the answer, say so plainly."

# The tool rules are assembled from the tools the run actually has: a tool the user switched off is never
# named, so the model does not know it exists.
WEB_SEARCH_RULE = """Web search is enabled. If the local documents are missing or do not contain \
the answer, you MUST call web_search before answering: the FIA publishes every Car Presentation Submissions \
document on fia.com, so search for it (e.g. "FIA <Grand Prix> <season> car presentation submissions") and for \
reliable summaries of it on other websites. Use the least amount of searches: if they find nothing, stop and say the data is unavailable. \
Prefer fia.com, team sites, reliable news websites, cite every web page you use by URL, and say clearly which figures come from the \
web rather than from the local documents."""

READ_WEB_PAGE_RULE = """When a result points to the document itself (a fia.com PDF), open it with \
read_web_page (with the team name, to read that team's submission) instead of searching again. A search snippet is not the document: never say the data is \
unavailable before opening the most relevant result."""

PDF_RULES = {
    "list_documents": "Use list_documents to count available documents or to find a document path you do not already have.",
    "read_document": "To read a team's submission, call read_document with the path and the team name (e.g. "
    "\"Ferrari\"); without a team or a page it gives the page index.",
}

JSON_INTRO = "The documents are available as structured data extracted from the FIA PDFs."
JSON_RULES = {
    "query_updates": "Use query_updates for counts, rankings and comparisons. Set group_by to the requested "
    "dimension (grand_prix, team, season, reason, component) when the answer needs a breakdown. Omit it for a "
    "total. Use the reported counts and cite the source label in the result.",
    "list_events": "Use list_events to list or count the Grand Prix covered by the dataset. "
    "For a count, use the total on the first line of the result.",
    "read_event": "Use read_event (season, Grand Prix, team) when you need the descriptions of the updates.",
}


# Race data (OpenF1): what happened on track. Only the rules of the tools the run has are written.
RACE_INTRO = """Race data from the OpenF1 API is enabled: use it for what happened on track in 2024-2026. \
Upgrades still come only \
from the FIA documents; to relate an upgrade to performance, take each side from its own source and say so. \
Every race data tool takes the session as season, grand_prix and session_name (Race by default), e.g. 2024, \
"Italian": there is no need to look up a session key first."""
RACE_RULES = {
    "find_sessions": "find_sessions lists the sessions of a season with their dates.",
    "session_drivers": "session_drivers tells who drove which car (car number, driver, team).",
    "session_result": "session_result tells who finished where: positions, total race time, gaps to the winner, "
    "points and retirements (on a qualifying session, the Q1/Q2/Q3 times); it has no lap times.",
    "starting_grid": "starting_grid tells who started where, pole position included.",
    "championship_standings": "championship_standings gives the drivers' or teams' standings after a race.",
    "supertimes": "supertimes compares the teams' one-lap pace over a whole race weekend: each team's best lap as a "
    "percentage of the weekend's fastest lap (100% = fastest).",
    "lap_times": "lap_times gives the fastest lap of a session, each driver's fastest lap and lap-by-lap pace.",
    "position_changes": "position_changes gives one driver's start, finish, best and worst (lowest) running position.",
    "overtakes": "overtakes counts the passes a driver made and suffered.",
    "pit_stops": "pit_stops tells on which lap each driver pitted and the pit lane times.",
    "tyre_stints": "tyre_stints tells which tyre compounds each driver used, stint by stint.",
    "weather": "weather gives the highest, lowest and mean air and track temperature, wind and rain.",
    "race_control": "race_control lists and counts flags, safety cars, penalties and investigations.",
}
MATH_RULES = {
    "sum": "Never add numbers by hand: pass them all to sum.",
    "avg": "Never compute an average by hand: pass the figures to avg.",
    "mul": "Never multiply by hand: pass the figures to mul.",
    "div": "Never divide by hand (ratios, shares, percentages): pass the two figures to div.",
}
RACE_OUTRO = "Cite the OpenF1 URL each race figure comes from. Use a car number, driver name or code to filter drivers."


def _race_rule(names: set[str]) -> str:
    parts = [RACE_RULES[n] for n in RACE_RULES if n in names]
    return " " + " ".join([RACE_INTRO, *parts, RACE_OUTRO]) if parts else ""


def _math_rule(names: set[str]) -> str:
    parts = [MATH_RULES[n] for n in MATH_RULES if n in names]
    return " " + " ".join(parts) if parts else ""


def _tools_rule(data_source: DataSource, names: set[str]) -> str:
    if data_source == "json":
        parts = [JSON_RULES[n] for n in JSON_RULES if n in names]
        return " ".join([JSON_INTRO, *parts]) if parts else "No extra tool is available."
    parts = [PDF_RULES[n] for n in PDF_RULES if n in names]
    return " ".join(parts) or "No extra tool is available."


def _missing_rule(names: set[str]) -> str:
    if "web_search" not in names:
        return NO_WEB_MISSING_RULE
    return WEB_SEARCH_RULE + (" " + READ_WEB_PAGE_RULE if "read_web_page" in names else "")


def system_prompt(
    web_search: bool, data_source: DataSource = "pdf", disabled: frozenset[str] = frozenset(), race_data: bool = False
) -> str:
    names = {t.name for t in get_tools(web_search, data_source, disabled, race_data)}
    return SYSTEM_PROMPT.format(
        missing_rule=_missing_rule(names), tools_rule=_tools_rule(data_source, names), race_rule=_race_rule(names),
        math_rule=_math_rule(names),
    )


# ---------------------------------------------------------------- message helpers


def text_of(content: Any) -> str:
    """Gemini may return a list of parts instead of a string (see notebook 03)."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [p if isinstance(p, str) else p.get("text", "") for p in content if isinstance(p, (str, dict))]
        return "\n".join(p for p in parts if p).strip()
    return str(content or "").strip()


def _thinking_parts(content: Any) -> str:
    """Gemini thought summaries arrive as content parts of type "thinking" (with include_thoughts)."""
    if not isinstance(content, list):
        return ""
    return "".join(p.get("thinking", "") for p in content if isinstance(p, dict) and p.get("type") == "thinking")


def thinking_of(msg: BaseMessage) -> str:
    """The model's own thinking: Ollama's `reasoning_content` (reasoning=True) or Gemini's thought parts."""
    reasoning = msg.additional_kwargs.get("reasoning_content") if isinstance(msg, AIMessage) else None
    return (reasoning if isinstance(reasoning, str) else "") or _thinking_parts(msg.content)


def _deltas(chunk: AIMessageChunk) -> tuple[str, str]:
    """(thinking, text) added by one streamed chunk. Unlike text_of, nothing is stripped: these are pieces."""
    reasoning = chunk.additional_kwargs.get("reasoning_content")
    thinking = (reasoning if isinstance(reasoning, str) else "") + _thinking_parts(chunk.content)
    content = chunk.content
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = "".join(
            p if isinstance(p, str) else p.get("text", "")
            for p in content
            if isinstance(p, str) or (isinstance(p, dict) and p.get("type", "text") == "text")
        )
    else:
        text = ""
    return thinking, text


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


def retry_step(notices: list[dict[str, Any]]) -> list[dict[str, str]]:
    """One step for a model call the provider refused (busy, rate limited) one or more times: how many
    times it was sent again and the last error, not one step per attempt."""
    if not notices:
        return []
    last = notices[-1]
    times = "once" if len(notices) == 1 else f"{len(notices)} times"
    return [
        {
            "kind": "validation",
            "title": f"Provider busy: retried {times}",
            "content": f"{last['reason'].rstrip('.')}. The same prompt was sent again every {last['delaySeconds']} s "
            "(the wait is included in the latency).",
        }
    ]


def _attempt_steps(messages: list[BaseMessage], retries: list[dict[str, Any]] = ()) -> list[dict[str, str]]:
    """`retries`: the retry notices of the run, each with `beforeMessage`, the index of the message the
    retried model call produced, so it is shown where it happened."""
    steps: list[dict[str, str]] = []
    for i, msg in enumerate(messages):
        steps.extend(retry_step([r for r in retries if r["beforeMessage"] == i]))
        if isinstance(msg, AIMessage):
            text = text_of(msg.content)
            thinking = thinking_of(msg).strip()
            if thinking:
                steps.append({"kind": "thought", "title": "Thinking", "content": thinking})
            if truncated(msg):
                steps.append(TRUNCATED_STEP)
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
        elif isinstance(msg, ToolMessage):
            content = text_of(msg.content)
            steps.append(
                {
                    "kind": "result",
                    "title": f"Observation: {msg.name or 'tool'}",
                    "content": content if len(content) <= 2000 else content[:2000] + "\n[truncated]",
                }
            )
    steps.extend(retry_step([r for r in retries if r["beforeMessage"] >= len(messages)]))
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
            if result is not None and result.response_metadata.get("deferred_tool_call"):
                continue  # Never ran: it is in the reasoning, not in the tools the run used.
            output = text_of(result.content) if result else "(no output: the run stopped before the tool answered)"
            if len(output) > MAX_TOOL_OUTPUT:
                output = output[:MAX_TOOL_OUTPUT] + f"\n[cut at {MAX_TOOL_OUTPUT} characters]"
            calls.append({"name": call["name"], "args": call.get("args", {}), "output": output})
    return calls


def _is_llm_call(msg: BaseMessage) -> bool:
    """A real model call, excluding the placeholder for a run that hit its step limit."""
    return isinstance(msg, AIMessage) and not (not msg.tool_calls and text_of(msg.content) == STEP_LIMIT_TEXT)


def _final_answer(messages: list[BaseMessage]) -> str:
    last = messages[-1]
    if isinstance(last, AIMessage) and not _is_llm_call(last):
        return (
            f"No answer: the agent reached the step limit ({RECURSION_LIMIT}) before answering. "
            "See the reasoning for what it tried."
        )
    text = text_of(last.content)
    if truncated(last):
        return (text + "\n\n" if text else "") + "(Incomplete: the reply was cut by the token limit.)"
    if call := TEXT_TOOL_CALL.search(text):
        # Small local models sometimes write the call as JSON in their reply (often with invalid arguments,
        # e.g. another function call as a value) instead of calling the tool: the call never ran.
        return (
            f"No answer: the model wrote a call to {call.group(1)} as text instead of calling the tool, so it "
            f"never ran. Its reply was:\n\n{text}"
        )
    if text:
        return text
    # Small local models sometimes end the loop with an empty turn, or put everything in their hidden
    # thinking. Say so instead of showing a blank answer.
    thinking = thinking_of(last).strip()
    if thinking:
        return f"No answer: the model ended with an empty reply. Its last thinking was:\n\n{thinking}"
    return "No answer: the model ended with an empty reply after its tool calls. See the reasoning for what it tried."


def _sources(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    observations = {
        m.tool_call_id: text_of(m.content) for m in messages if isinstance(m, ToolMessage) and not _skipped_result(m)
    }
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
            observation = observations.get(call.get("id") or "")
            if not observation or page is None or not path or (path, page) in seen or observation.startswith(("Not an FIA", "Document not found")):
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
    # Race data tools return the OpenF1 URL they read as the artifact; the observation's first lines are the excerpt.
    for msg in messages:
        if isinstance(msg, ToolMessage) and msg.name in OPENF1_NAMES and isinstance(msg.artifact, list):
            body = text_of(msg.content)
            for src in msg.artifact:
                key = (src.get("url", ""), None)
                if src.get("url") and key not in seen:
                    seen.add(key)
                    sources.append({**src, "excerpt": body[:280] + ("…" if len(body) > 280 else "")})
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
            if not observation or not url or index_only or (url, page) in seen or observation.startswith(("Could not open", "Only http")):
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


# Cap per tool observation sent to the evaluator: enough for a page of a PDF, not a whole document.
CONTEXT_CHARS = 6000


def _duplicate_result(message: ToolMessage) -> bool:
    return message.response_metadata.get("duplicate_tool_call") is True


def _skipped_result(message: ToolMessage) -> bool:
    """A request that never ran: a repeated call, or a math call deferred until its figures are known."""
    return _duplicate_result(message) or message.response_metadata.get("deferred_tool_call") is True


def _contexts(messages: list[BaseMessage]) -> list[str]:
    """Full tool observations, in order: the retrieved contexts RAGAS checks the answer against."""
    out = []
    for m in messages:
        if isinstance(m, ToolMessage) and not _skipped_result(m):
            text = text_of(m.content)
            if text:
                out.append(f"[{m.name}] " + (text if len(text) <= CONTEXT_CHARS else text[:CONTEXT_CHARS] + "\n[truncated]"))
    return out


def _loop_stats(messages: list[BaseMessage]) -> dict[str, Any]:
    """Count model calls, executed tool requests and suppressed duplicates separately."""
    results = [m for m in messages if isinstance(m, ToolMessage)]
    duplicates = sum(_duplicate_result(m) for m in results)
    skipped = sum(_skipped_result(m) for m in results)
    last = messages[-1] if messages else None
    return {
        "llmCalls": sum(_is_llm_call(m) for m in messages),
        "toolCalls": len(results) - skipped,
        "redundantToolCalls": duplicates,
        "stepLimitHit": isinstance(last, AIMessage) and not _is_llm_call(last),
    }


# ---------------------------------------------------------------- entry point


class AgentState(MessagesState):
    remaining_steps: RemainingSteps
    duplicate_batches: int
    nudges: int


def _math_reminder(names: set[str]) -> str:
    math = [n for n in MATH_OPS if n in names]
    if not math:
        return ""
    return MATH_REMINDER.format(ops=", ".join(MATH_OPS[n] for n in math), names=" or ".join(math))


def described_calls(text: str, names: set[str]) -> list[str]:
    """Tools a reply names as calls without making them: "div(43, 32)" or "call the tool query_updates"."""
    found = []
    for name in sorted(names):
        call = re.search(rf"\b{re.escape(name)}\s*\(", text)
        plan = re.search(rf"\b(?:call|use|run)\w*\s+(?:the\s+)?(?:tool\s+)?[\"'`]?{re.escape(name)}\b", text, re.IGNORECASE)
        if call or plan:
            found.append(name)
    return found


def _json_objects(text: str, start: int) -> str | None:
    """The balanced {...} that opens at `start`, or None when it never closes."""
    depth, in_string, escaped = 0, False, False
    for i in range(start, len(text)):
        c = text[i]
        if in_string:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                in_string = False
            continue
        if c == '"':
            in_string = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None


def text_tool_calls(text: str, names: set[str]) -> list[ToolCall]:
    """Tool calls a model wrote as JSON text ({"name": ..., "parameters": {...}}), for tools the run has.

    Small local models (Llama 3.2) often do this instead of calling the tool. Their JSON is repaired where the
    slip is common: a missing colon after "parameters", argument names in another case, empty values for
    arguments they meant to leave out."""
    calls: list[ToolCall] = []
    # "parameters{"team": … and "parameters" {"team": … lack the colon (and the first, its closing quote).
    text = re.sub(r'"(parameters|arguments)\{"', r'"\1":{"', text)
    text = re.sub(r'"(parameters|arguments)"\s*\{', r'"\1":{', text)
    for match in TEXT_TOOL_CALL.finditer(text):
        raw = _json_objects(text, match.start())
        if raw is None or match.group(1) not in names:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        args = data.get("parameters", data.get("arguments"))
        if not isinstance(args, dict):
            continue
        args = {k.lower(): v for k, v in args.items() if v not in ("", None)}
        calls.append({"name": data["name"], "args": args, "id": f"text_call_{uuid4().hex[:12]}", "type": "tool_call"})
    return calls


def _tool_key(call: ToolCall, tools: dict[str, BaseTool]) -> tuple[str, str]:
    """Use the values the tool accepts, including defaults and coerced numbers."""
    name, args = call["name"], call["args"]
    if tool := tools.get(name):
        try:
            args = tool.get_input_schema().model_validate(args).model_dump(mode="json")
        except ValidationError:
            pass  # The first invalid call still gets ToolNode's normal error message.
    return name, json.dumps(args, sort_keys=True)


def build_agent(
    llm: BaseChatModel,
    web_search: bool,
    data_source: DataSource = "pdf",
    disabled: frozenset[str] = frozenset(),
    race_data: bool = False,
    *,
    original_query: str,
):
    system = SystemMessage(content=system_prompt(web_search, data_source, disabled, race_data))
    final_system = SystemMessage(content=(
        system.content + "\nYour last tool requests only repeated earlier calls, so tools are now unavailable. "
        "Give the final answer now using the tool results already available. Say what evidence is missing."
    ))
    tools = get_tools(web_search, data_source, disabled, race_data)
    reminder = GOAL_REMINDER.format(original_query=original_query, math_reminder=_math_reminder({t.name for t in tools}))
    tool_node = ToolNode(tools)
    names = {t.name for t in tools}
    model_with_tools = llm.bind_tools(tools) if tools else llm

    async def call_model(state: AgentState, config: RunnableConfig) -> Command[Literal["tools", "__end__"]]:
        answer_only = state.get("duplicate_batches", 0) >= MAX_DUPLICATE_BATCHES
        history = list(state["messages"])
        if isinstance(last := history[-1], ToolMessage):
            # A second user message made Llama restart the request. Keep the tool role
            # and call ID, and append the reminder only to the copy sent to the model.
            history[-1] = last.model_copy(update={"content": f"{last.content}\n\n{reminder}"})
        model = llm if answer_only else model_with_tools
        response = await model.ainvoke([final_system if answer_only else system, *history], config)
        if answer_only and text_of(response.content).strip() and (response.tool_calls or response.invalid_tool_calls):
            # Asked to answer, the model wrote an answer and a tool call: keep the answer.
            response = response.model_copy(update={"tool_calls": [], "invalid_tool_calls": []})
        if not answer_only and not response.tool_calls and (calls := text_tool_calls(text_of(response.content), names)):
            # The model wrote its tool calls as JSON in the reply: run them as if it had called the tools.
            response = response.model_copy(update={"tool_calls": calls, "invalid_tool_calls": []})
        if (
            not answer_only and not response.tool_calls and state.get("nudges", 0) < MAX_NUDGES
            and (described := described_calls(text_of(response.content), names))
        ):
            # Keep the reply, then ask for the calls it describes (at most MAX_NUDGES times per run).
            nudge = HumanMessage(content=DESCRIBED_CALLS_NUDGE.format(names=", ".join(described)))
            retry = await model.ainvoke([system, *history, response, nudge], config)
            nudges = state.get("nudges", 0) + 1
            goto = "tools" if retry.tool_calls else END
            return Command(update={"messages": [response, retry], "nudges": nudges}, goto=goto)
        if response.tool_calls and state["remaining_steps"] <= 2:
            # A tool batch needs another graph step for the model to answer afterwards.
            response = AIMessage(id=response.id, content=STEP_LIMIT_TEXT)
        return Command(update={"messages": [response]}, goto="tools" if response.tool_calls else END)

    async def call_tools(state: AgentState, config: RunnableConfig):
        history = state["messages"]
        # A deferred math call never ran: asking for it again is not a repeat.
        deferred = {
            m.tool_call_id for m in history if isinstance(m, ToolMessage) and m.response_metadata.get("deferred_tool_call")
        }
        seen = {
            _tool_key(call, tool_node.tools_by_name)
            for message in history[:-1] if isinstance(message, AIMessage)
            for call in message.tool_calls if call.get("id") not in deferred
        }
        calls = history[-1].tool_calls
        pending: list[ToolCall] = []
        results: dict[str, ToolMessage] = {}
        fetches_data = any(call["name"] not in MATH_NAMES for call in calls)
        for call in calls:
            key = _tool_key(call, tool_node.tools_by_name)
            if fetches_data and call["name"] in MATH_NAMES:
                # Small models compute on guessed figures before the data arrives: ask again afterwards.
                results[call["id"]] = ToolMessage(
                    content=DEFERRED_MATH_RESULT.format(name=call["name"]), name=call["name"], tool_call_id=call["id"],
                    response_metadata={"deferred_tool_call": True},
                )
            elif key in seen:
                results[call["id"]] = ToolMessage(
                    content=DUPLICATE_TOOL_RESULT, name=call["name"], tool_call_id=call["id"],
                    response_metadata={"duplicate_tool_call": True},
                )
            else:
                seen.add(key)
                pending.append({**call, "type": "tool_call"})
        if pending:
            output = await tool_node.ainvoke(pending, config)
            results.update((message.tool_call_id, message) for message in output["messages"])
        # Calls that run reset the count; repeated calls alone are tolerated once, then tools go off.
        # The model may still ask for a tool: new calls run, repeats are skipped, the step limit ends the loop.
        duplicate_batches = 0 if pending else state.get("duplicate_batches", 0) + 1
        return {"messages": [results[call["id"]] for call in calls], "duplicate_batches": duplicate_batches}

    graph = StateGraph(AgentState)
    graph.add_node("agent", call_model)
    graph.add_node("tools", call_tools)
    graph.add_edge(START, "agent")
    graph.add_edge("tools", "agent")
    return graph.compile()


def _response(
    messages: list[BaseMessage],
    web_search: bool,
    data_source: DataSource,
    disabled_tools: frozenset[str],
    race_data: bool = False,
    retries: list[dict[str, Any]] = (),
) -> dict[str, Any]:
    """The dashboard's AgentResponse shape, built from the finished conversation."""
    loop = _loop_stats(messages)
    loop["retries"] = len(retries)
    return {
        "reasoning": _attempt_steps(messages, retries),
        "answer": _final_answer(messages),
        "sources": _sources(messages),
        "toolCalls": _tool_calls(messages),
        "usage": _usage(messages),
        "stepCount": loop["llmCalls"] + loop["toolCalls"],
        "loop": loop,
        "contexts": _contexts(messages),
        "raw": {
            "webSearch": web_search,
            "raceData": race_data,
            "dataSource": data_source,
            "disabledTools": sorted(disabled_tools),
            "messages": messages_to_dict(messages),
        },
    }


STREAMED_TOOL_OUTPUT = 4000


async def stream_agent(
    llm: BaseChatModel,
    question: str,
    web_search: bool = False,
    data_source: DataSource = "pdf",
    disabled_tools: frozenset[str] = frozenset(),
    race_data: bool = False,
) -> AsyncGenerator[dict[str, Any], None]:
    """Run one question and yield what happens, as it happens (the events of POST /run/stream):

    - `thinking` / `text`: a piece of the model's thinking or reply, token by token;
    - `turn_end`: one model call finished; its full text and thinking, and the tools it asked for
      (none means this was the answer);
    - `tool_result`: a tool's output (cut at 4,000 characters; the full one is in the final response);
    - `retry`: the provider refused a model call (busy, rate limited); the same prompt goes again after
      `delaySeconds` (llms.retry_transient);
    - `done`: the complete AgentResponse, the same `run_agent` returns.
    """
    original_query = question
    config: RunnableConfig = {"recursion_limit": RECURSION_LIMIT}
    retry_label.set(f"agent {getattr(llm, 'model', '')}".strip())  # names this run in the retry log
    agent = build_agent(llm, web_search, data_source, disabled_tools, race_data, original_query=original_query)
    messages: list[BaseMessage] = [HumanMessage(original_query)]
    retries: list[dict[str, Any]] = []
    stream_mode = ["messages", "updates", "custom"]
    async with aclosing(agent.astream({"messages": list(messages)}, config, stream_mode=stream_mode)) as stream:
        async for mode, data in stream:
            if mode == "custom":
                if isinstance(data, dict) and data.get("type") == "retry":
                    notice = {k: data[k] for k in ("attempt", "delaySeconds", "reason")}
                    retries.append({**notice, "beforeMessage": len(messages)})
                    yield {"type": "retry", **notice}
                continue
            if mode == "messages":
                chunk = data[0]
                if isinstance(chunk, AIMessageChunk):
                    thinking, text = _deltas(chunk)
                    if thinking:
                        yield {"type": "thinking", "text": thinking}
                    if text:
                        yield {"type": "text", "text": text}
                continue
            for update in data.values():
                for msg in (update or {}).get("messages", []):
                    messages.append(msg)
                    if isinstance(msg, AIMessage):
                        yield {
                            "type": "turn_end",
                            "text": text_of(msg.content) if _is_llm_call(msg) else "",
                            "thinking": thinking_of(msg).strip(),
                            "toolCalls": [
                                {"id": c.get("id") or "", "name": c["name"], "args": c.get("args", {})}
                                for c in msg.tool_calls
                            ],
                        }
                    elif isinstance(msg, ToolMessage):
                        output = text_of(msg.content)
                        if len(output) > STREAMED_TOOL_OUTPUT:
                            output = output[:STREAMED_TOOL_OUTPUT] + "\n[cut here; the full output is in Tool output]"
                        yield {"type": "tool_result", "id": msg.tool_call_id, "name": msg.name or "tool", "output": output}
    yield {"type": "done", "response": _response(messages, web_search, data_source, disabled_tools, race_data, retries)}


async def run_agent(
    llm: BaseChatModel,
    question: str,
    web_search: bool = False,
    data_source: DataSource = "pdf",
    disabled_tools: frozenset[str] = frozenset(),
    race_data: bool = False,
) -> dict[str, Any]:
    """Run one question and return the dashboard's AgentResponse shape (same path as the stream)."""
    async for event in stream_agent(llm, question, web_search, data_source, disabled_tools, race_data):
        if event["type"] == "done":
            return event["response"]
    raise RuntimeError("The agent stream ended without a response")
