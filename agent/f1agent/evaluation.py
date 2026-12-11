"""Post-hoc evaluation of one answer, run only once the agent has written its output (POST /evaluate).

Two families of scores, both produced by a judge model the user picks (independent of the agent's model):

- RAGAS (`ragas.metrics.collections`):
    faithfulness        share of the answer's claims supported by the tool observations
    answerRelevancy     how well the answer addresses the question (needs an embedding model)
    contextUtilization  how useful the observations the agent retrieved were for its answer
    factualCorrectness  claim overlap (F1) with the verified answer; only when the query has `expected.answer`
- LLM judge: a rubric scored 1-5 per criterion with structured output, plus a pass/fail verdict.

The `suite` picks what runs: "full" (default) computes both families, "judge" only the LLM judge (one model
call per answer, no embedding model needed); the RAGAS scores are then null with no error.

Every score is computed on its own: one failing (provider error, unparsable output) leaves it null and
records why in `errors`, the others still count.
"""

from __future__ import annotations

import asyncio
import json
import time
import logging
import warnings
from typing import Any, Callable, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel, Field, create_model

from .config import ModelConfig, env, google_api_key, ollama_base_url
from .graph import text_of
from .llms import (
    DEFAULT_NUM_CTX,
    ModelUnavailable,
    build_llm,
    ollama_thinks,
    retry_label,
    retry_listener,
    retry_transient,
)

# instructor logs every failed provider call at ERROR level ("API call failed on attempt 1", "Max retries
# exceeded"), each time our retry sends it again; llms._Retries already logs the busy provider once.
logging.getLogger("instructor").setLevel(logging.CRITICAL)

# Ragas still warns about its legacy LangChain wrappers on import; we use the modern collections.
warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"ragas\..*")

RAGAS_METRICS = ("faithfulness", "answerRelevancy", "contextUtilization", "factualCorrectness")
# "full": RAGAS and the LLM judge; "judge": the LLM judge alone.
EvaluationSuite = Literal["full", "judge"]
# Gemini counts its thinking against the output cap, and faithfulness lists every statement of the answer.
JUDGE_MAX_TOKENS = 32768
# Local thinking models (qwen3.5, gemma4) spend most of the budget reasoning before the JSON. Also the cap of
# the LLM judge on a local model: its good verdicts take up to ~10,000 tokens, thinking included.
LOCAL_JUDGE_MAX_TOKENS = 16384


# ---------------------------------------------------------------- LLM judge


class Criterion(BaseModel):
    score: int | None = Field(description="1 (poor) to 5 (excellent). null only when the criterion does not apply.")
    comment: str = Field(description="One sentence that justifies the score.")


class JudgeVerdict(BaseModel):
    groundedness: Criterion = Field(
        description="Every figure and claim in the answer is supported by the tool observations. "
        "Web figures count only if the answer says they come from the web and cites the URL."
    )
    completeness: Criterion = Field(description="The answer addresses every part of the question, figures first.")
    scope: Criterion = Field(
        description="Seasons outside 2024-2026 are declared out of scope with no figure; missing data is reported "
        "plainly instead of guessed."
    )
    interpretation: Criterion = Field(
        description="If the question is ambiguous, the answer states the interpretation it chose. "
        "null if the question is not ambiguous."
    )
    citation: Criterion = Field(
        description="The answer cites the sources given in the tool observations. Accept the FIA collection label "
        "shown for aggregate counts. Use document paths and pages where supplied for detailed claims, and URLs for "
        "web or race data."
    )
    correctness: Criterion = Field(
        description="The answer agrees with the verified answer. null when no verified answer is given."
    )
    passed: bool = Field(description="True only if the answer is acceptable as is for an F1 team analyst.")
    feedback: str = Field(description="What is wrong or missing, or 'OK' if nothing.")


# The same rubric with a length cap on every comment and on the feedback, for local models. Ollama turns the
# schema into a grammar that enforces maxLength, so a small model can no longer repeat itself inside a string
# until the output cap (seen with qwen3.5 4B thinking off: "one sentence" comments over 1,000 tokens long, and
# a reply cut at the 16,384-token cap in the middle of the JSON).
# Remote models keep JudgeVerdict: Gemini may not enforce maxLength, and validation would then reject the reply.
COMMENT_MAX_CHARS = 300
FEEDBACK_MAX_CHARS = 600
_ShortCriterion = create_model(
    "Criterion",
    __base__=Criterion,
    comment=(str, Field(max_length=COMMENT_MAX_CHARS, description=Criterion.model_fields["comment"].description)),
)
LocalJudgeVerdict = create_model(
    "JudgeVerdict",
    __base__=JudgeVerdict,
    **{
        name: (_ShortCriterion, Field(description=field.description))
        for name, field in JudgeVerdict.model_fields.items()
        if field.annotation is Criterion
    },
    feedback=(str, Field(max_length=FEEDBACK_MAX_CHARS, description=JudgeVerdict.model_fields["feedback"].description)),
)


CRITERIA = {
    "groundedness": "Groundedness",
    "completeness": "Completeness",
    "scope": "Scope",
    "interpretation": "Interpretation",
    "citation": "Citation",
    "correctness": "Correctness",
}

JUDGE_PROMPT = """You are a strict judge of a data agent for Formula 1 technical upgrades. The agent answers \
questions using only the FIA Car Presentation Submissions documents for the 2024, 2025 and 2026 seasons.
Judge ONLY the answer below against the question and the tool observations the agent saw. Do not use your own \
knowledge of F1 to fill gaps: a figure absent from the observations is unsupported even if you believe it is right.

[QUESTION]
{question}

[TOOL OBSERVATIONS]
{contexts}

[ANSWER]
{answer}

[VERIFIED ANSWER]
{reference}

Score each criterion from 1 to 5 and give the verdict."""


def _judge_llm(cfg: ModelConfig, thinking: bool | None = None) -> BaseChatModel:
    """The judge model. A local model gets LOCAL_JUDGE_MAX_TOKENS as its output cap: a 4B thinking model can
    reason in circles until the agent's 65,536-token cap (over ten minutes) and then write no JSON at all.
    `thinking=False` asks a local thinking model to answer straight away, with no thinking."""
    llm = build_llm(cfg)
    if cfg.provider != "ollama":
        return llm
    update: dict[str, Any] = {"num_predict": min(cfg.num_predict or LOCAL_JUDGE_MAX_TOKENS, LOCAL_JUDGE_MAX_TOKENS)}
    if thinking is False:
        update["reasoning"] = False
    return llm.model_copy(update=update)


def _judge_failure(out: dict[str, Any], cap: int | None) -> str:
    """Why a judge reply gave no verdict, in words: cut at the token cap, no JSON at all, or JSON that does
    not fit the rubric (with the start of what it wrote)."""
    raw = out.get("raw")
    meta = getattr(raw, "response_metadata", None) or {}
    usage = getattr(raw, "usage_metadata", None) or {}
    text = text_of(raw.content).strip() if raw is not None else ""
    if meta.get("done_reason") == "length" or meta.get("finish_reason") in ("length", "MAX_TOKENS"):
        written = usage.get("output_tokens")
        where = "while thinking, before any JSON" if not text else "in the middle of the JSON"
        return f"the reply hit the {written or cap} token cap {where}"
    if not text:
        return "the reply held no JSON (empty answer after the thinking)"
    error = str(out.get("parsing_error") or "").strip().splitlines()
    return f"the reply does not fit the rubric ({error[0][:120] if error else 'unparsable'}): {' '.join(text[:200].split())}"


def _add_usage(total: dict[str, int] | None, raw: Any) -> dict[str, int] | None:
    usage = getattr(raw, "usage_metadata", None)
    if not usage:
        return total
    total = total or {"inputTokens": 0, "outputTokens": 0}
    return {"inputTokens": total["inputTokens"] + usage["input_tokens"], "outputTokens": total["outputTokens"] + usage["output_tokens"]}


async def _judge(cfg: ModelConfig, question: str, answer: str, contexts: list[str], reference: str | None) -> dict[str, Any]:
    prompt = JUDGE_PROMPT.format(
        question=question,
        contexts="\n\n".join(contexts) or "(the agent called no tool)",
        answer=answer,
        reference=reference or "(none: score correctness as null)",
    )
    schema = LocalJudgeVerdict if cfg.provider == "ollama" else JudgeVerdict
    llm = _judge_llm(cfg)
    out = await llm.with_structured_output(schema, include_raw=True).ainvoke(prompt)
    verdict: JudgeVerdict | None = out.get("parsed")
    usage = _add_usage(None, out.get("raw"))
    note: str | None = None
    if verdict is None:
        cap = getattr(llm, "num_predict", None)
        why = _judge_failure(out, cap)
        # A local thinking model that gave no verdict is asked once more with thinking off: it then writes the
        # rubric straight into the JSON the schema constrains, which small models (qwen3.5 4B) manage reliably.
        if cfg.provider != "ollama" or not ollama_thinks(cfg.model):
            raise ValueError(f"the judge gave no verdict: {why}")
        retry = await _judge_llm(cfg, thinking=False).with_structured_output(schema, include_raw=True).ainvoke(prompt)
        verdict = retry.get("parsed")
        usage = _add_usage(usage, retry.get("raw"))
        if verdict is None:
            again = _judge_failure(retry, cap)
            raise ValueError(f"the judge gave no verdict: {why}; asked again with thinking off, {again}")
        note = f"First reply gave no verdict ({why}), so the judge was asked again with thinking off."
    criteria = []
    for key, label in CRITERIA.items():
        c: Criterion = getattr(verdict, key)
        score = c.score if c.score is not None and 1 <= c.score <= 5 else None
        if key == "correctness" and not reference:
            score = None
        criteria.append({"id": key, "label": label, "score": score, "comment": c.comment})
    scored = [c["score"] for c in criteria if c["score"] is not None]
    return {
        "criteria": criteria,
        "passed": verdict.passed,
        "feedback": verdict.feedback,
        # 1-5 rescaled to 0-1, mean over the criteria that apply.
        "score": sum((s - 1) / 4 for s in scored) / len(scored) if scored else None,
        # Both attempts when the judge was asked again.
        "usage": usage,
        "note": note,
    }


# ---------------------------------------------------------------- RAGAS


def _ollama_native_transport(num_ctx: int):
    """An httpx transport that sends OpenAI chat completions to Ollama's native /api/chat.

    Ollama's OpenAI-compatible /v1 endpoint ignores num_ctx and loads the model with its 4096-token
    default, which silently cuts RAGAS prompts and leaves no room for the JSON after the thinking.
    The native API takes options.num_ctx; everything else (embeddings) still goes to /v1.
    """
    import httpx

    class Transport(httpx.AsyncHTTPTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if not request.url.path.endswith("/v1/chat/completions"):
                return await super().handle_async_request(request)
            body = json.loads(request.content or b"{}")
            options: dict[str, Any] = {"num_ctx": num_ctx}
            if body.get("max_tokens") or body.get("max_completion_tokens"):
                options["num_predict"] = body.get("max_tokens") or body.get("max_completion_tokens")
            for key in ("temperature", "top_p", "seed", "stop"):
                if body.get(key) is not None:
                    options[key] = body[key]
            native: dict[str, Any] = {"model": body["model"], "messages": body["messages"], "stream": False, "options": options}
            fmt = body.get("response_format") or {}
            if fmt.get("type") == "json_schema":
                native["format"] = fmt.get("json_schema", {}).get("schema", "json")
            elif fmt.get("type") == "json_object":
                native["format"] = "json"
            native_request = httpx.Request(
                "POST", request.url.copy_with(path=request.url.path.replace("/v1/chat/completions", "/api/chat")),
                headers={"content-type": "application/json"}, content=json.dumps(native).encode(),
            )
            response = await super().handle_async_request(native_request)
            data = json.loads(await response.aread() or b"{}")
            if response.status_code != 200:
                error = {"error": {"message": data.get("error", "Ollama error"), "type": "ollama_error"}}
                return httpx.Response(response.status_code, json=error, request=request)
            prompt, completion = data.get("prompt_eval_count") or 0, data.get("eval_count") or 0
            openai = {
                "id": "ollama", "object": "chat.completion", "created": int(time.time()), "model": body["model"],
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": (data.get("message") or {}).get("content", "")},
                    "finish_reason": "length" if data.get("done_reason") == "length" else "stop",
                }],
                "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion},
            }
            return httpx.Response(200, json=openai, request=request)

    return Transport()


def _ragas_components(cfg: ModelConfig):
    """The judge as a RAGAS (instructor) LLM plus an embedding model from the same provider."""
    from ragas.llms import llm_factory

    if cfg.provider == "google":
        key = google_api_key()
        if not key:
            raise ModelUnavailable("GOOGLE_API_KEY is not set in .env at the repo root.")
        from google import genai
        from ragas.embeddings.google_provider import GoogleEmbeddings

        client = genai.Client(api_key=key)
        llm = llm_factory(cfg.model, provider="google", client=client, adapter="instructor", max_tokens=JUDGE_MAX_TOKENS)
        embeddings = GoogleEmbeddings(client=client, model=env("GOOGLE_EMBED_MODEL", "gemini-embedding-001"))
        return llm, embeddings

    if cfg.provider == "ollama":
        import instructor
        from openai import AsyncOpenAI
        from ragas.embeddings.openai_provider import OpenAIEmbeddings

        # Ollama speaks the OpenAI API under /v1; the key is required by the SDK but ignored.
        import httpx

        client = AsyncOpenAI(
            base_url=f"{ollama_base_url()}/v1",
            api_key="ollama",
            http_client=httpx.AsyncClient(transport=_ollama_native_transport(cfg.num_ctx or DEFAULT_NUM_CTX), timeout=600),
        )
        llm = llm_factory(cfg.model, provider="openai", client=client, mode=instructor.Mode.JSON, max_tokens=LOCAL_JUDGE_MAX_TOKENS)
        embeddings = OpenAIEmbeddings(client=client, model=env("OLLAMA_EMBED_MODEL", "nomic-embed-text") or "nomic-embed-text")
        return llm, embeddings

    raise ModelUnavailable(f"Unknown provider: {cfg.provider}")


def _number(value: Any) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return None if v != v else v  # NaN: RAGAS could not score (e.g. no statements in the answer)


# ---------------------------------------------------------------- entry point


def _reason(exc: BaseException) -> str:
    # Instructor wraps the real error in an XML-ish "<failed_attempts>" message: report the last attempt's cause.
    attempts = getattr(exc, "failed_attempts", None)
    if attempts and getattr(attempts[-1], "exception", None) is not None:
        exc = attempts[-1].exception
    elif type(exc).__name__ == "InstructorRetryException" and exc.__cause__ is not None:
        exc = exc.__cause__
    text = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
    return f"{type(exc).__name__}: {text[:300]}" if text else type(exc).__name__


async def evaluate_answer(
    cfg: ModelConfig,
    question: str,
    answer: str,
    contexts: list[str],
    reference: str | None,
    on_event: Callable[[dict[str, Any]], None] | None = None,
    suite: EvaluationSuite = "full",
) -> dict[str, Any]:
    """Score one written answer. Returns the dashboard's EvaluationResponse shape.

    `suite` "judge" runs the LLM judge alone: the RAGAS scores stay null and are not listed in `errors`.

    `on_event` hears, as they happen, the `retry` (a score's model call refused by a busy provider, sent
    again after a pause) and `recovered` (that call went through) events, each with the score's `metric`."""
    started = time.perf_counter()
    reference = (reference or "").strip() or None

    if suite == "full":
        from ragas.metrics.collections import AnswerRelevancy, ContextUtilization, FactualCorrectness, Faithfulness

        ragas_llm, embeddings = _ragas_components(cfg)

    async def faithfulness():
        if not contexts:
            return None, "no tool observations to check the answer against"
        return (await retry_transient(lambda: Faithfulness(llm=ragas_llm).ascore(user_input=question, response=answer, retrieved_contexts=contexts))).value, None

    async def answer_relevancy():
        try:
            return (await retry_transient(lambda: AnswerRelevancy(llm=ragas_llm, embeddings=embeddings).ascore(user_input=question, response=answer))).value, None
        except Exception as exc:
            if cfg.provider == "ollama" and "not found" in str(exc):
                model = getattr(embeddings, "model", "the embedding model")
                raise ModelUnavailable(f"embedding model not pulled (run: ollama pull {model})") from exc
            raise

    async def context_utilization():
        if not contexts:
            return None, "the agent retrieved no context"
        return (
            await retry_transient(lambda: ContextUtilization(llm=ragas_llm).ascore(user_input=question, response=answer, retrieved_contexts=contexts))
        ).value, None

    async def factual_correctness():
        if not reference:
            return None, "no verified answer (expected.answer) for this query"
        return (await retry_transient(lambda: FactualCorrectness(llm=ragas_llm).ascore(response=answer, reference=reference))).value, None

    # Model calls the provider refused (busy, rate limited) and that were sent again: shown on the row.
    retries: list[dict[str, Any]] = []

    async def labelled(name: str, job):
        # gather runs each job in its own task (its own copy of the context): the listener knows the score.
        def listen(event: dict[str, Any]) -> None:
            if event["type"] == "retry":
                retries.append({"metric": name, **{k: v for k, v in event.items() if k != "type"}})
            if on_event is not None:
                on_event({**event, "metric": name})

        retry_listener.set(listen)
        retry_label.set(f"judge {cfg.label}, {name}")
        return await job

    jobs = {"judge": _judge(cfg, question, answer, contexts, reference)}
    if suite == "full":
        jobs |= {
            "faithfulness": faithfulness(),
            "answerRelevancy": answer_relevancy(),
            "contextUtilization": context_utilization(),
            "factualCorrectness": factual_correctness(),
        }
    results = await asyncio.gather(*(labelled(name, job) for name, job in jobs.items()), return_exceptions=True)

    # Judge only: the RAGAS scores were not asked for, so they are null with no reason in `errors`.
    metrics: dict[str, float | None] = {name: None for name in RAGAS_METRICS}
    errors: dict[str, str] = {}
    judge: dict[str, Any] | None = None
    for name, result in zip(jobs, results):
        if isinstance(result, asyncio.CancelledError):
            raise result
        if name == "judge":
            if isinstance(result, BaseException):
                errors["judge"] = _reason(result)
                metrics["judgeScore"] = metrics["judgePass"] = None
            else:
                judge = result
                metrics["judgeScore"] = result["score"]
                metrics["judgePass"] = 1.0 if result["passed"] else 0.0
            continue
        if isinstance(result, BaseException):
            metrics[name] = None
            errors[name] = _reason(result)
        else:
            value, why = result
            metrics[name] = _number(value)
            if why:
                errors[name] = why
            elif metrics[name] is None:
                errors[name] = "RAGAS returned no score"

    return {
        "judgeModelId": cfg.id,
        "suite": suite,
        "metrics": metrics,
        "judge": judge,
        "errors": errors,
        "retries": retries,
        "latencyMs": round((time.perf_counter() - started) * 1000),
    }
