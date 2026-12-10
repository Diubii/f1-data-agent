"""Tools the ReAct agent can call.

The data source is chosen per run: the FIA PDFs in Data/UpdateData ("pdf", the default) or the
JSON extracted from them in Data/Extracted ("json", see json_tools.py). Web search and race data
(OpenF1, see openf1_tools.py) are optional and off by default: with both off, the answer can only come
from the FIA documents.
"""

from __future__ import annotations

import html
import io
import re
import time
from typing import Literal
from functools import lru_cache
from pathlib import Path

import httpx
from ddgs import DDGS
from langchain_core.tools import tool
from pypdf import PageObject, PdfReader

from .config import DATA_DIR, REPO_ROOT

DataSource = Literal["pdf", "json"]

SEASONS = (2024, 2025, 2026)
MAX_PAGE_CHARS = 6000
WEB_RESULTS = 5
MAX_WEB_CHARS = 8000
MAX_WEB_BYTES = 15_000_000


def _rel(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def _resolve(path: str) -> Path:
    """Accept a repo-relative path of an FIA PDF and refuse anything outside Data/UpdateData."""
    candidate = (REPO_ROOT / path).resolve()
    if not candidate.is_relative_to(DATA_DIR.resolve()) or candidate.suffix.lower() != ".pdf":
        raise ValueError(f"Not an FIA document path: {path}. Use the repo-relative path of an existing document, e.g. Data/UpdateData/<season>/<file>.pdf.")
    if not candidate.is_file():
        raise ValueError(f"Document not found: {path}" + did_you_mean(path, [_rel(f) for f in DATA_DIR.rglob("*.pdf")]))
    return candidate


_STOP_WORDS = {"data", "updatedata", "extracted", "pdf", "json", "grand", "prix", "car", "presentation", "submissions"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in _STOP_WORDS}


def did_you_mean(wanted: str, paths: list[str], limit: int = 3) -> str:
    """The existing paths closest to an invented one (small models make up file names), as a hint to retry."""
    words = _words(wanted)
    scored = sorted(((len(words & _words(p)), p) for p in paths), key=lambda x: (-x[0], x[1]))
    best = [p for score, p in scored[:limit] if score > 0]
    return (". Closest existing paths:\n" + "\n".join(f"- {p}" for p in best)) if best else ""


def _page_text(page: PageObject) -> str:
    """The page with its table columns kept apart. The plain extraction runs the cells of a row together
    ("Geometric differences" and "Brief description" read as one sentence), so a model quotes the wrong
    column. Layout mode drops rotated text: when it loses content, the plain text is used instead."""
    plain = (page.extract_text() or "").replace("\xa0", " ").strip()
    try:
        layout = page.extract_text(extraction_mode="layout") or ""
    except Exception:  # layout mode is newer and fails on some odd pages
        return plain
    layout = "\n".join(line.rstrip() for line in layout.replace("\xa0", " ").splitlines())
    layout = re.sub(r"\n{3,}", "\n\n", layout).strip("\n")
    def chars(text: str) -> int:
        return len(re.sub(r"\s", "", text))
    return layout if chars(layout) >= 0.95 * chars(plain) else plain


def _pdf_pages(source: Path | io.BytesIO) -> tuple[str, ...]:
    return tuple(_page_text(page) for page in PdfReader(source).pages)


@lru_cache(maxsize=64)
def _pages(path: Path) -> tuple[str, ...]:
    return _pdf_pages(path)


def _heading(text: str, limit: int = 70) -> str:
    """What a page is about, for the page index: its first lines (the team name on a team's page), stopping
    at the table header. The header words ("Updated component", "Primary reason") are not data, and a small
    model quoted them as if they were."""
    lines = []
    for line in text.splitlines():
        line = " ".join(line.split())
        if not line:
            continue
        if line.lower().startswith(("updated", "primary reason", "geometric")) or len(lines) == 2:
            break
        lines.append(line)
    return " ".join(lines)[:limit]


# How each team's page is headed in the FIA documents (normalised: lower case, letters and digits only).
TEAM_HEADINGS: dict[str, tuple[str, ...]] = {
    "Red Bull": ("redbull",),
    "Racing Bulls": ("racingbulls", "visacashapprb"),
    "Ferrari": ("ferrari",),
    "Mercedes": ("mercedes",),
    "McLaren": ("mclaren",),
    "Aston Martin": ("astonmartin",),
    "Alpine": ("alpine",),
    "Williams": ("williams",),
    "Haas": ("haas",),
    "Sauber": ("sauber", "stakef1"),
    "Audi": ("audi",),
    "Cadillac": ("cadillac",),
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _team_of_heading(heading: str) -> str | None:
    h = _norm(heading)
    return next((team for team, keys in TEAM_HEADINGS.items() if any(k in h for k in keys)), None)


def _wanted_team(team: str) -> str | None:
    """The team a free-text name means: "Ferrari", "Red Bull", "RB", "Kick Sauber", "Aston Martin Aramco"…"""
    w = _norm(team)
    if w in ("rb", "vcarb", "alphatauri"):
        return "Racing Bulls"
    for name, keys in TEAM_HEADINGS.items():
        if w == _norm(name) or any(k in w or (len(w) >= 4 and w in k) for k in keys):
            return name
    return None


def _team_pages(pages: tuple[str, ...]) -> list[str | None]:
    """The team each page belongs to: a team's page opens with its name, and the pages after it without a
    heading of their own (drawings, the rest of the table) are still that team's."""
    owners: list[str | None] = []
    current: str | None = None
    for text in pages:
        found = _team_of_heading(_heading(text, 200)) if text.strip() else None
        current = found or current
        owners.append(current)
    return owners


def _page_block(name: str, pages: tuple[str, ...], page: int) -> str:
    text = pages[page - 1] or "(no extractable text on this page: drawings only)"
    if len(text) > MAX_PAGE_CHARS:
        text = text[:MAX_PAGE_CHARS] + "\n[truncated]"
    return f"{name}, PDF page {page} of {len(pages)}:\n{text}"


def _read_team(name: str, pages: tuple[str, ...], team: str) -> str:
    owners = _team_pages(pages)
    present = list(dict.fromkeys(o for o in owners if o))
    wanted = _wanted_team(team)
    if wanted is None or wanted not in present:
        return f"{name} has no pages of the team '{team}'. Teams in this document: {', '.join(present) or 'none found'}."
    numbers = [i for i, o in enumerate(owners, 1) if o == wanted]
    return "\n\n".join(_page_block(name, pages, i) for i in numbers)


def _read_pdf(name: str, pages: tuple[str, ...], page: int | None, team: str | None = None) -> str:
    """With a page: that page's text. Without: an index, one line per page, so the agent can jump to the
    right page (in Car Presentation Submissions each team's page opens with the team name)."""
    if team:  # a team wins over a page: small models pass page=1 out of habit
        return _read_team(name, pages, team)
    if page is None:
        lines = []
        for i, text in enumerate(pages, 1):
            head = _heading(text, 110)
            lines.append(f"p.{i}: {head or '(no text)'}")
        return (
            f"{name}, index of {len(pages)} page(s). Call again with a team name, or with page=N to read one page:\n"
            + "\n".join(lines)
        )
    if not 1 <= page <= len(pages):
        return f"{name} has {len(pages)} page(s); page {page} does not exist."
    # Small models often read page 1 (the cover) and stop there: every page ends with a short index of the
    # others, so the page they need is one call away.
    others = [f"p.{i}: {_heading(t, 90)}" for i, t in enumerate(pages, 1) if i != page and t.strip()]
    index = "\n\nOther pages of this document:\n" + "\n".join(others) if others else ""
    return f"{_page_block(name, pages, page)}{index}"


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
def read_document(path: str, team: str | None = None, page: int | None = None) -> str:
    """Read one FIA Car Presentation Submissions PDF: a team's submission, one page, or the page index.

    Args:
        path: the repo-relative path of the PDF, e.g. Data/UpdateData/<season>/<file>.pdf.
        team: the team whose submission you want, e.g. "Ferrari" or "Red Bull": returns all its pages.
        page: 1-based page number, to read one page. With neither team nor page: an index of the pages
            (one line each, with the team each page belongs to).
    """
    # Return the error as text instead of raising: an exception ends the whole run, while a message
    # lets the model (small local ones often invent file names) look the path up again and retry.
    # Neither the docstrings nor the messages name other tools: a tool the user switched off must stay unknown.
    try:
        resolved = _resolve(path)
    except ValueError as exc:
        return str(exc)
    return _read_pdf(path, _pages(resolved), page, team)


@tool(response_format="content_and_artifact")
def web_search(query: str) -> tuple[str, list[dict[str, str]]]:
    """Search the web (DuckDuckGo). Use it only for what the FIA documents do not contain,
    and prefer official sources (fia.com, team sites). Returns titles, URLs and snippets.

    Args:
        query: the search query, in English.
    """
    results: list[dict] = []
    error: Exception | None = None
    for attempt in range(2):  # DuckDuckGo often returns nothing on the first try: retry once
        try:
            results = DDGS().text(query, max_results=WEB_RESULTS) or []
            error = None
        except Exception as exc:  # network errors become an observation, not a crash
            error = exc
        if results:
            break
        if attempt == 0:
            time.sleep(1.0)
    if error and "no results" not in str(error).lower():
        return f"Web search failed: {error}", []
    hits = [{"title": r.get("title", ""), "url": r.get("href", ""), "snippet": r.get("body", "")} for r in results]
    if not hits:
        return "No web results.", []
    text = "\n\n".join(f"[{i}] {h['title']}\n{h['url']}\n{h['snippet']}" for i, h in enumerate(hits, 1))
    return text, hits


def _html_to_text(markup: str) -> str:
    markup = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6])>", "\n", markup)
    text = html.unescape(re.sub(r"<[^>]+>", " ", markup))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


@lru_cache(maxsize=32)
def _fetch(url: str) -> tuple[str, bytes]:
    with httpx.Client(follow_redirects=True, timeout=20, headers={"User-Agent": "Mozilla/5.0 (f1-data-agent)"}) as client:
        res = client.get(url)
        res.raise_for_status()
        if len(res.content) > MAX_WEB_BYTES:
            raise ValueError("page too large")
        return res.headers.get("content-type", ""), res.content


@tool
def read_web_page(url: str, team: str | None = None, page: int | None = None) -> str:
    """Open a web page or an online PDF (for example an FIA document published on fia.com) and return its text.

    Args:
        url: an http(s) URL.
        team: for an FIA Car Presentation Submissions PDF, the team whose submission you want, e.g.
            "Ferrari": returns all its pages.
        page: for PDFs, the 1-based page number. With neither team nor page, a PDF gives an index of its pages.
    """
    if not re.match(r"^https?://", url):
        return "Only http(s) URLs can be opened."
    try:
        content_type, body = _fetch(url)
    except httpx.HTTPStatusError as exc:
        # Search engines often give fia.com links with "+" for spaces, which fia.com answers with 404.
        path = url.split("?", 1)[0]
        if exc.response.status_code != 404 or "+" not in path:
            return f"Could not open {url}: HTTP {exc.response.status_code}"
        try:
            content_type, body = _fetch(path.replace("+", "%20") + url[len(path):])
        except Exception as retry_exc:
            return f"Could not open {url}: {retry_exc}"
    except Exception as exc:
        return f"Could not open {url}: {exc}"
    if "pdf" in content_type or body[:5] == b"%PDF-":
        return _read_pdf(url, _pdf_pages(io.BytesIO(body)), page, team)
    text = _html_to_text(body.decode("utf-8", errors="replace"))
    if len(text) > MAX_WEB_CHARS:
        text = text[:MAX_WEB_CHARS] + "\n[truncated]"
    return f"{url}:\n{text}"


PDF_TOOLS = [list_documents, read_document]
WEB_TOOLS = [web_search, read_web_page]


def tool_catalogue() -> list[dict[str, str]]:
    """Every tool the agent can get, for the dashboard's Tools list: name, label, first paragraph of the docstring,
    group (`pdf`, `json`, `web`, `math`, `openf1`) and, for the math and race data tools, the category they are listed under."""
    from .json_tools import JSON_TOOLS
    from .math_tools import MATH_TOOLS
    from .openf1_tools import OPENF1_CATEGORIES

    groups: list[tuple[str, str | None, list]] = [("pdf", None, PDF_TOOLS), ("json", None, JSON_TOOLS), ("web", None, WEB_TOOLS), ("math", "Math tools", MATH_TOOLS)]
    groups += [("openf1", category, tools) for category, tools in OPENF1_CATEGORIES.items()]
    catalogue = []
    for group, category, tools in groups:
        for t in tools:
            entry = {
                "name": t.name,
                "label": t.name.replace("_", " ").capitalize(),
                "description": " ".join(t.description.strip().split("\n\n")[0].split()),
                "group": group,
            }
            if category:
                entry["category"] = category
            catalogue.append(entry)
    return catalogue


def all_tool_names() -> set[str]:
    return {t["name"] for t in tool_catalogue()}


def get_tools(
    web_search_enabled: bool,
    data_source: DataSource = "pdf",
    disabled: frozenset[str] = frozenset(),
    race_data: bool = False,
) -> list:
    """Tools for one run: the data source's set, the math tools (always), the web and race data (OpenF1) sets when enabled, minus the
    tools the user switched off."""
    from .json_tools import JSON_TOOLS
    from .math_tools import MATH_TOOLS
    from .openf1_tools import OPENF1_TOOLS

    tools = [*(JSON_TOOLS if data_source == "json" else PDF_TOOLS), *MATH_TOOLS]
    if web_search_enabled:
        tools = [*tools, *WEB_TOOLS]
    if race_data:
        tools = [*tools, *OPENF1_TOOLS]
    return [t for t in tools if t.name not in disabled]
