"""Chat model factory: remote (Gemini API) or local (Ollama), as LangChain chat models."""

from __future__ import annotations

from functools import lru_cache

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
        from langchain_google_genai import ChatGoogleGenerativeAI

        # include_thoughts only returns the thought summaries Gemini already produces; the thinking level stays
        # the model's default (Flash Lite usually returns none).
        return ChatGoogleGenerativeAI(
            model=cfg.model, temperature=temperature, google_api_key=key, include_thoughts=show_thinking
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
