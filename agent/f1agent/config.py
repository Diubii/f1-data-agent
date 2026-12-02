"""Paths, environment and the model registry (`agent/models.json`)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

AGENT_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = AGENT_DIR.parent
DATA_DIR = REPO_ROOT / "Data" / "UpdateData"
# JSON written by Scripts/ExtractCarPresentationSubmissions, one file per Grand Prix.
EXTRACTED_DIR = REPO_ROOT / "Data" / "Extracted"

# One .env at the repo root, shared with the dashboard (Vite reads only VITE_* from it).
load_dotenv(REPO_ROOT / ".env")

Provider = Literal["google", "ollama", "azure"]
Location = Literal["remote", "local"]


@dataclass(frozen=True)
class ModelConfig:
    id: str
    label: str
    provider: Provider
    location: Location
    model: str
    description: str = ""
    num_ctx: int | None = None  # Ollama only: context window in tokens; None means DEFAULT_NUM_CTX
    endpoint_env: str | None = None  # Azure only: env var with the endpoint URL (default AZURE_AI_ENDPOINT)
    api_key_env: str | None = None  # Azure only: env var with the API key (default AZURE_AI_API_KEY)


def load_models() -> list[ModelConfig]:
    raw = json.loads((AGENT_DIR / "models.json").read_text(encoding="utf-8"))
    if raw.get("version") != 1:
        raise ValueError("agent/models.json: unsupported version")
    models = [ModelConfig(**m) for m in raw["models"]]
    ids = [m.id for m in models]
    if len(ids) != len(set(ids)):
        raise ValueError("agent/models.json: duplicate model id")
    return models


def env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name, default)
    return value.strip() if value and value.strip() else default


def google_api_key() -> str | None:
    return env("GOOGLE_API_KEY")


def ollama_base_url() -> str:
    return env("OLLAMA_BASE_URL", "http://localhost:11434") or "http://localhost:11434"


def azure_endpoint(env_name: str | None = None) -> str | None:
    return env(env_name or "AZURE_AI_ENDPOINT")


def azure_api_key(env_name: str | None = None) -> str | None:
    return env(env_name or "AZURE_AI_API_KEY")


FRONTEND_ORIGINS = [o.strip() for o in (env("AGENT_CORS_ORIGINS", "http://localhost:5173") or "").split(",") if o.strip()]
