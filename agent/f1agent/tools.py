"""Tools the ReAct agent can call. They only read the FIA PDFs in Data/UpdateData: no web, no memory."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from langchain_core.tools import tool
from pypdf import PdfReader

from .config import DATA_DIR, REPO_ROOT

SEASONS = (2024, 2025, 2026)
MAX_PAGE_CHARS = 6000


def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _resolve(path: str) -> Path:
    """Accept a repo-relative path from list_documents and refuse anything outside Data/UpdateData."""
    candidate = (REPO_ROOT / path).resolve()
    if not candidate.is_relative_to(DATA_DIR.resolve()) or candidate.suffix.lower() != ".pdf":
        raise ValueError(f"Not an FIA document path: {path}. Use a path returned by list_documents.")
    if not candidate.is_file():
        raise ValueError(f"Document not found: {path}")
    return candidate


@lru_cache(maxsize=64)
def _pages(path: Path) -> tuple[str, ...]:
    reader = PdfReader(path)
    return tuple((page.extract_text() or "").strip() for page in reader.pages)


@tool
def list_documents(season: int | None = None, grand_prix: str | None = None) -> str:
    """List the FIA Car Presentation Submissions PDFs available locally.

    Args:
        season: 2024, 2025 or 2026. Omit to list every season.
        grand_prix: optional case-insensitive filter on the Grand Prix name, e.g. "Monaco".
    """
    if season is not None and season not in SEASONS:
        return f"Out of scope: only the seasons {', '.join(map(str, SEASONS))} are available."
    seasons = [season] if season else list(SEASONS)
    lines: list[str] = []
    for s in seasons:
        folder = DATA_DIR / str(s)
        files = sorted(folder.glob("*.pdf")) if folder.is_dir() else []
        if grand_prix:
            files = [f for f in files if re.search(re.escape(grand_prix), f.name, re.IGNORECASE)]
        lines.append(f"Season {s}: {len(files)} document(s)")
        lines.extend(f"- {_rel(f)}" for f in files)
    if not any(line.startswith("- ") for line in lines):
        lines.append("No documents found. The PDFs may not have been downloaded yet (Scripts/DownloadCarPresentationSubmissions).")
    return "\n".join(lines)


@tool
def read_document(path: str, page: int | None = None) -> str:
    """Read the text of one FIA Car Presentation Submissions PDF.

    Args:
        path: a path exactly as returned by list_documents.
        page: 1-based page number. Omit to get the page count and the first page.
    """
    file = _resolve(path)
    pages = _pages(file)
    number = page or 1
    if not 1 <= number <= len(pages):
        return f"{path} has {len(pages)} page(s); page {number} does not exist."
    text = pages[number - 1] or "(no extractable text on this page)"
    if len(text) > MAX_PAGE_CHARS:
        text = text[:MAX_PAGE_CHARS] + "\n[truncated]"
    return f"{path}, page {number} of {len(pages)}:\n{text}"


TOOLS = [list_documents, read_document]
