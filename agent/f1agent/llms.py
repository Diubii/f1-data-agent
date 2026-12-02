"""Chat model factory: remote (Gemini API, Azure AI Foundry) or local (Ollama), as LangChain chat models."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import httpx
from langchain_core.language_models.chat_models import BaseChatModel

from .config import ModelConfig, azure_api_key, azure_endpoint, env, google_api_key, ollama_base_url


# Ollama loads models with a 4096-token window unless told otherwise, and silently drops the start of
# longer prompts (system prompt and question included). A few PDF pages already exceed that.
DEFAULT_NUM_CTX = 32768


class ModelUnavailable(RuntimeError):
    """The model cannot run right now (missing key, local server down, model not pulled)."""


def _build_azure_llm(cfg: ModelConfig, temperature: float) -> BaseChatModel:
    endpoint = azure_endpoint(cfg.endpoint_env)
    key = azure_api_key(cfg.api_key_env)
    endpoint_var = cfg.endpoint_env or "AZURE_AI_ENDPOINT"
    key_var = cfg.api_key_env or "AZURE_AI_API_KEY"
    if not endpoint or not key:
        raise ModelUnavailable(f"{endpoint_var} and {key_var} must be set in .env at the repo root.")

    from langchain_openai import AzureChatOpenAI, ChatOpenAI

    parts = urlsplit(endpoint)
    host = parts.netloc.lower()
    path = parts.path.rstrip("/")
    if path.endswith("/chat/completions"):
        path = path[: -len("/chat/completions")].rstrip("/")

    query_version = (parse_qs(parts.query).get("api-version") or [None])[0]
    api_version = query_version or env("AZURE_OPENAI_API_VERSION")

    if ".openai.azure.com" in host and "/openai/v1" not in path:
        return AzureChatOpenAI(
            azure_endpoint=f"{parts.scheme}://{parts.netloc}",
            azure_deployment=cfg.model,
            api_key=key,
            api_version=api_version or "2024-10-21",
            temperature=temperature,
        )

    if ".services.ai.azure.com" in host and (path == "/models" or path.endswith("/models")):
        return ChatOpenAI(
            base_url=f"{parts.scheme}://{parts.netloc}{path}",
            api_key=key,
            model=cfg.model,
            temperature=temperature,
            default_headers={"api-key": key, "extra-parameters": "pass-through"},
            default_query={"api-version": api_version or "2024-05-01-preview"},
        )

    if ".models.ai.azure.com" in host and not path.endswith("/v1"):
        path = f"{path}/v1" if path else "/v1"

    return ChatOpenAI(
        base_url=f"{parts.scheme}://{parts.netloc}{path}",
        api_key=key,
        model=cfg.model,
        temperature=temperature,
        default_headers={"api-key": key, "extra-parameters": "pass-through"},
    )


def build_llm(cfg: ModelConfig, temperature: float = 0) -> BaseChatModel:
    if cfg.provider == "google":
        key = google_api_key()
        if not key:
            raise ModelUnavailable("GOOGLE_API_KEY is not set in .env at the repo root.")
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(model=cfg.model, temperature=temperature, google_api_key=key)

    if cfg.provider == "azure":
        return _build_azure_llm(cfg, temperature)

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
    if cfg.provider == "azure":
        endpoint_var = cfg.endpoint_env or "AZURE_AI_ENDPOINT"
        key_var = cfg.api_key_env or "AZURE_AI_API_KEY"
        missing = [v for v, val in ((endpoint_var, azure_endpoint(cfg.endpoint_env)), (key_var, azure_api_key(cfg.api_key_env))) if not val]
        if missing:
            return False, f"{' and '.join(missing)} missing in .env"
        return True, None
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
