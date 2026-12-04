"""Chat model factory: remote (Gemini API) or local (Ollama), as LangChain chat models."""

from __future__ import annotations

import asyncio
import itertools
import logging
import re
from contextvars import ContextVar
from functools import lru_cache
from typing import Any, AsyncIterator, Awaitable, Callable, TypeVar

import httpx
from langchain_core.language_models.chat_models import BaseChatModel

from .config import ModelConfig, google_api_key, ollama_base_url


# Ollama loads models with a 4096-token window unless told otherwise, and silently drops the start of
# longer prompts (system prompt and question included). A few PDF pages already exceed that.
DEFAULT_NUM_CTX = 32768

# Ollama sets no real output cap (with context shift a call can generate for ever): a small model stuck
# repeating itself kept one call going for over ten minutes. Past this cap the reply ends with
# done_reason "length", which the agent reports as an incomplete answer.
DEFAULT_NUM_PREDICT = 4096


class ModelUnavailable(RuntimeError):
    """The model cannot run right now (missing key, local server down, model not pulled)."""


# A remote provider under high demand or rate limiting fails the call (429, 503…): wait and send the same
# prompt again, with no limit on attempts, until it answers or the user presses Stop in the dashboard
# (the browser aborts, the server cancels the task, the wait below is cancelled). Applies to every remote
# model call, agent and judge alike.
RETRY_DELAY_S = 5

_TRANSIENT_CODES = {429, 500, 502, 503, 504}
_TRANSIENT_TEXT = ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "DEADLINE_EXCEEDED", "overloaded", "high demand", "rate limit")

_log = logging.getLogger(__name__)
T = TypeVar("T")


def _chain(exc: BaseException):
    """The error and its causes (LangChain and instructor wrap the provider's error)."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        attempts = getattr(current, "failed_attempts", None)  # instructor's retry wrapper
        if attempts and getattr(attempts[-1], "exception", None) is not None:
            current = attempts[-1].exception
            continue
        current = current.__cause__ or current.__context__


# Google answers 429 both for a per-minute rate limit (wait and retry) and for a used-up daily quota, or a
# model with no free quota at all (retrying only waits for ever). The quota id tells them apart.
_QUOTA_EXHAUSTED = re.compile(r"PerDay|limit: 0\b")


def is_quota_exhausted(exc: BaseException) -> bool:
    """True when the provider's quota is used up for the day (or the model has none): no retry helps."""
    return any(_QUOTA_EXHAUSTED.search(str(e)) for e in _chain(exc))


class QuotaExhausted(RuntimeError):
    """The remote provider's daily quota is used up: the call fails at once instead of being retried."""


def _quota_error(exc: BaseException) -> QuotaExhausted:
    if any(re.search(r"limit: 0\b", str(e)) for e in _chain(exc)):
        return QuotaExhausted("This model has no quota on this API key (429, limit 0): pick another model or use a paid key.")
    return QuotaExhausted(
        "Daily quota of this model used up (429 RESOURCE_EXHAUSTED, per-day limit). It resets tomorrow: "
        "pick another model or use a paid key meanwhile."
    )


def is_transient(exc: BaseException) -> bool:
    """True when another attempt could succeed: rate limiting, overload, a server error. Never for a used-up
    daily quota (is_quota_exhausted)."""
    if is_quota_exhausted(exc):
        return False
    for current in _chain(exc):
        if type(current).__name__ in ("ModelRateLimitError", "GoogleRateLimitError"):
            return True
        code = getattr(current, "code", None) or getattr(current, "status_code", None)
        if isinstance(code, int) and code in _TRANSIENT_CODES:
            return True
        text = str(current)
        if any(t.lower() in text.lower() for t in _TRANSIENT_TEXT):
            return True
    return False


# Who hears about a retry besides the log: the evaluation sets a listener; an agent run inside the LangGraph
# graph gets a "retry" event on its custom stream (see stream_agent in graph.py).
retry_listener: ContextVar[Callable[[dict[str, Any]], None] | None] = ContextVar("retry_listener", default=None)


def _short_reason(exc: BaseException) -> str:
    """"503 UNAVAILABLE: This model is currently experiencing high demand", from the provider's error when
    it is in the chain of causes, otherwise the first line of the message."""
    current: BaseException | None = exc
    for _ in range(5):
        if current is None:
            break
        code, status, message = (getattr(current, k, None) for k in ("code", "status", "message"))
        if isinstance(code, int) and isinstance(message, str) and message:
            # First sentence only: Google appends billing links and advice to every error.
            first = re.split(r"(?<=\.)\s", message.strip().splitlines()[0], maxsplit=1)[0]
            return f"{code} {status or ''}".strip() + f": {first[:160]}"
        current = current.__cause__
    text = str(exc).strip()
    return text.splitlines()[0][:200] if text else type(exc).__name__


def _announce_retry(notice: dict[str, Any]) -> None:
    listener = retry_listener.get()
    if listener is not None:
        listener({"type": "retry", **notice})
    try:
        from langgraph.config import get_stream_writer

        get_stream_writer()({"type": "retry", **notice})
    except Exception:  # not inside a graph run (the evaluation): nothing to stream to
        pass


async def _wait_before_retry(exc: BaseException, attempt: int) -> None:
    notice = {
        "attempt": attempt + 1,  # the attempt that failed
        "delaySeconds": RETRY_DELAY_S,
        "reason": _short_reason(exc),
    }
    _log.warning(
        "Remote model call failed (%s), attempt %d: retrying in %s s",
        notice["reason"],
        notice["attempt"],
        RETRY_DELAY_S,
    )
    _announce_retry(notice)
    await asyncio.sleep(RETRY_DELAY_S)  # cancellable: Stop still ends the run during the wait


async def retry_transient(make: Callable[[], Awaitable[T]]) -> T:
    """Await make() again, after RETRY_DELAY_S, for as long as it fails with a transient error (until the
    task is cancelled). Other errors surface at once."""
    for attempt in itertools.count():
        try:
            result = await make()
        except Exception as exc:
            if is_quota_exhausted(exc):
                raise _quota_error(exc) from exc
            if not is_transient(exc):
                raise
            await _wait_before_retry(exc, attempt)
            continue
        if attempt > 0:
            # The provider answered again: the dashboard stops showing "Provider is busy" for this call.
            listener = retry_listener.get()
            if listener is not None:
                listener({"type": "recovered"})
        return result
    raise AssertionError("unreachable")


@lru_cache(maxsize=1)
def _retrying_gemini() -> type[BaseChatModel]:
    """ChatGoogleGenerativeAI whose async calls retry transient failures (see RETRY_DELAY_S)."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    class RetryingChatGoogleGenerativeAI(ChatGoogleGenerativeAI):
        async def _agenerate(self, *args: Any, **kwargs: Any):
            return await retry_transient(lambda: super(RetryingChatGoogleGenerativeAI, self)._agenerate(*args, **kwargs))

        async def _astream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
            for attempt in itertools.count():
                started = False
                try:
                    async for chunk in super()._astream(*args, **kwargs):
                        started = True
                        yield chunk
                    return
                except Exception as exc:
                    # Once a chunk has gone out, a new attempt would repeat the reply's start: fail instead.
                    if is_quota_exhausted(exc):
                        raise _quota_error(exc) from exc
                    if started or not is_transient(exc):
                        raise
                    await _wait_before_retry(exc, attempt)

    return RetryingChatGoogleGenerativeAI


@lru_cache(maxsize=32)
def _ollama_thinks(base_url: str, model: str) -> bool:
    """True when Ollama lists the "thinking" capability for the model. Unknown (server down): False."""
    try:
        res = httpx.post(f"{base_url}/api/show", json={"model": model}, timeout=2)
        res.raise_for_status()
    except httpx.HTTPError:
        return False
    return "thinking" in (res.json().get("capabilities") or [])


def build_llm(cfg: ModelConfig, temperature: float = 0, show_thinking: bool = False) -> BaseChatModel:
    """`show_thinking` asks the provider to return the model's thinking separately, so the dashboard can
    stream it. It never turns thinking on or off: a model thinks (or not) exactly as it would anyway."""
    if cfg.provider == "google":
        key = google_api_key()
        if not key:
            raise ModelUnavailable("GOOGLE_API_KEY is not set in .env at the repo root.")
        # include_thoughts only returns the thought summaries Gemini already produces; the thinking level stays
        # the model's default (Flash Lite usually returns none). max_retries=1 turns off the SDK's own quick
        # retries: ours wait RETRY_DELAY_S between attempts.
        return _retrying_gemini()(
            model=cfg.model,
            temperature=temperature,
            google_api_key=key,
            include_thoughts=show_thinking,
            max_retries=1,
        )

    if cfg.provider == "ollama":
        from langchain_ollama import ChatOllama

        base_url = ollama_base_url()
        # With reasoning=None langchain-ollama drops Ollama's `thinking` field; True keeps it in
        # additional_kwargs["reasoning_content"]. Only for models that think anyway: True on any other
        # model is an Ollama error.
        reasoning = True if show_thinking and _ollama_thinks(base_url, cfg.model) else None
        return ChatOllama(
            model=cfg.model,
            temperature=temperature,
            base_url=base_url,
            num_ctx=cfg.num_ctx or DEFAULT_NUM_CTX,
            num_predict=cfg.num_predict or DEFAULT_NUM_PREDICT,
            reasoning=reasoning,
        )

    raise ModelUnavailable(f"Unknown provider: {cfg.provider}")


async def availability(cfg: ModelConfig) -> tuple[bool, str | None]:
    """Cheap check shown in the model picker. Remote: the key exists. Local: Ollama runs and has the model."""
    if cfg.provider == "google":
        return (True, None) if google_api_key() else (False, "GOOGLE_API_KEY missing in .env")
    if cfg.provider == "ollama":
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                res = await client.get(f"{ollama_base_url()}/api/tags")
                res.raise_for_status()
        except httpx.HTTPError:
            return False, f"Ollama is not running at {ollama_base_url()} (run: ollama serve)"
        names = {m.get("name") for m in res.json().get("models", [])}
        wanted = cfg.model if ":" in cfg.model else f"{cfg.model}:latest"
        if wanted not in names:
            return False, f"Model not pulled (run: ollama pull {cfg.model})"
        return True, None
    return False, f"Unknown provider: {cfg.provider}"
