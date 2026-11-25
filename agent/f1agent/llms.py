"""Chat model factory: remote (Gemini API) or local (Ollama), as LangChain chat models."""

from __future__ import annotations

import httpx
from langchain_core.language_models.chat_models import BaseChatModel

from .config import ModelConfig, google_api_key, ollama_base_url


# Ollama loads models with a 4096-token window unless told otherwise, and silently drops the start of
# longer prompts (system prompt and question included). A few PDF pages already exceed that.
DEFAULT_NUM_CTX = 32768


class ModelUnavailable(RuntimeError):
    """The model cannot run right now (missing key, local server down, model not pulled)."""


def build_llm(cfg: ModelConfig, temperature: float = 0) -> BaseChatModel:
    if cfg.provider == "google":
        key = google_api_key()
        if not key:
            raise ModelUnavailable("GOOGLE_API_KEY is not set in .env at the repo root.")
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=cfg.model, temperature=temperature, google_api_key=key)

    if cfg.provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=cfg.model,
            temperature=temperature,
            base_url=ollama_base_url(),
            num_ctx=cfg.num_ctx or DEFAULT_NUM_CTX,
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
