"""Generate an editable multi-tab diagrams.net (.drawio) schematic of the F1 Data Agent architecture.

Produces `documents/architecture.drawio` with two coordinated views:
1. End-to-End Architecture: offline data ingestion, 24-tool ecosystem, FastAPI + LangGraph backend,
   LLM providers, post-hoc RAGAS/Judge evaluation, SolidJS dashboard, and experiment runners.
2. Runtime & Evaluation Detail: streaming request lifecycle, LangGraph StateGraph ReAct loop,
   duplicate suppression, transient retry policy, response assembly, and parallel evaluation.

Usage (from repository root):
    python results/scripts/generate_architecture_drawio.py
    python results/scripts/generate_architecture_drawio.py --out documents/architecture.drawio
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
import xml.etree.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_OUT = REPO_ROOT / "documents" / "architecture.drawio"


# ---------------------------------------------------------------------------
# Palette (high-contrast, slide-friendly colors)
# ---------------------------------------------------------------------------

PALETTE = {
    "banner": {"fill": "#0F172A", "stroke": "#0F172A", "font": "#FFFFFF"},
    "amber": {"fill": "#FFFBEB", "stroke": "#D97706", "head": "#FEF3C7", "box": "#FFFFFF"},
    "cyan": {"fill": "#F0F9FF", "stroke": "#0284C7", "head": "#E0F2FE", "box": "#FFFFFF"},
    "green": {"fill": "#F0FDF4", "stroke": "#15803D", "head": "#DCFCE7", "box": "#FFFFFF"},
    "indigo": {"fill": "#EEF2FF", "stroke": "#3730A3", "head": "#E0E7FF", "box": "#FFFFFF"},
    "purple": {"fill": "#F5F3FF", "stroke": "#6D28D9", "head": "#EDE9FE", "box": "#FFFFFF"},
    "rose": {"fill": "#FFF1F2", "stroke": "#BE123C", "head": "#FFE4E6", "box": "#FFFFFF"},
    "slate": {"fill": "#F8FAFC", "stroke": "#334155", "head": "#E2E8F0", "box": "#FFFFFF"},
    "orange": {"fill": "#FFF7ED", "stroke": "#EA580C", "head": "#FFEDD5", "box": "#FFFFFF"},
}


# ---------------------------------------------------------------------------
# Minimal mxGraph builder with geometry & reference validation
# ---------------------------------------------------------------------------


@dataclass
class Node:
    id: str
    parent: str
    value: str
    x: int
    y: int
    w: int
    h: int
    style: str
    is_container: bool = False
    children: list[Node] = field(default_factory=list)


@dataclass
class Edge:
    id: str
    parent: str
    source: str
    target: str
    label: str
    style: str
    waypoints: list[tuple[int, int]] = field(default_factory=list)


class DrawioPage:
    """Builds one <diagram> page in a .drawio file."""

    def __init__(self, page_id: str, name: str, width: int, height: int) -> None:
        self.page_id = page_id
        self.name = name
        self.width = width
        self.height = height
        self._counter = 10
        self.nodes: dict[str, Node] = {}
        self.edges: list[Edge] = []

    def _next_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{self.page_id}_{prefix}_{self._counter}"

    def add_banner(self, title: str, subtitle: str) -> str:
        c = PALETTE["banner"]
        html = (
            f'<div style="text-align:left;padding:6px 14px;">'
            f'<div style="font-size:20px;font-weight:700;color:{c["font"]};">{escape(title)}</div>'
            f'<div style="font-size:12px;color:#CBD5E1;margin-top:4px;">{escape(subtitle)}</div>'
            f"</div>"
        )
        style = (
            f"rounded=0;whiteSpace=wrap;html=1;fillColor={c['fill']};strokeColor={c['stroke']};"
            f"align=left;verticalAlign=middle;fontFamily=Helvetica;"
        )
        return self.add_box("1", 30, 20, self.width - 60, 68, html, style, id_hint="banner")

    def add_container(
        self,
        parent: str,
        x: int,
        y: int,
        w: int,
        h: int,
        title: str,
        theme: str,
        *,
        dashed: bool = False,
        id_hint: str = "grp",
    ) -> str:
        c = PALETTE[theme]
        node_id = self._next_id(id_hint)
        dash = "dashed=1;dashPattern=6 4;" if dashed else ""
        style = (
            f"swimlane;whiteSpace=wrap;html=1;rounded=1;arcSize=8;startSize=32;"
            f"fillColor={c['fill']};strokeColor={c['stroke']};strokeWidth=1.8;"
            f"swimlaneFillColor={c['fill']};fontColor=#0F172A;fontSize=13;fontStyle=1;"
            f"fontFamily=Helvetica;collapsible=0;{dash}"
        )
        # Swimlane header background tint via HTML span or standard swimlane fill
        style = style.replace(f"fillColor={c['fill']}", f"fillColor={c['head']}")
        node = Node(
            id=node_id,
            parent=parent,
            value=escape(title),
            x=x,
            y=y,
            w=w,
            h=h,
            style=style,
            is_container=True,
        )
        self.nodes[node_id] = node
        if parent != "1":
            self.nodes[parent].children.append(node)
        return node_id

    def add_box(
        self,
        parent: str,
        x: int,
        y: int,
        w: int,
        h: int,
        html_value: str,
        style: str | None = None,
        *,
        theme: str = "slate",
        accent: bool = False,
        rounded: bool = True,
        id_hint: str = "box",
    ) -> str:
        node_id = self._next_id(id_hint)
        if style is None:
            c = PALETTE[theme]
            fill = c["head"] if accent else c["box"]
            arc = "rounded=1;arcSize=6;" if rounded else "rounded=0;"
            style = (
                f"{arc}whiteSpace=wrap;html=1;fillColor={fill};strokeColor={c['stroke']};"
                f"strokeWidth=1.4;align=left;verticalAlign=top;spacingTop=7;spacingLeft=10;"
                f"spacingRight=10;spacingBottom=6;fontFamily=Helvetica;fontSize=11;fontColor=#0F172A;"
            )
        node = Node(id=node_id, parent=parent, value=html_value, x=x, y=y, w=w, h=h, style=style)
        self.nodes[node_id] = node
        if parent != "1":
            self.nodes[parent].children.append(node)
        return node_id

    def add_diamond(self, parent: str, x: int, y: int, w: int, h: int, html_value: str, theme: str = "indigo") -> str:
        c = PALETTE[theme]
        style = (
            f"rhombus;whiteSpace=wrap;html=1;fillColor={c['head']};strokeColor={c['stroke']};"
            f"strokeWidth=1.6;align=center;verticalAlign=middle;fontFamily=Helvetica;fontSize=11;fontColor=#0F172A;"
        )
        return self.add_box(parent, x, y, w, h, html_value, style, id_hint="cond")

    def add_edge(
        self,
        source: str,
        target: str,
        label: str = "",
        *,
        color: str = "#334155",
        dashed: bool = False,
        bidirectional: bool = False,
        stroke_width: float = 1.6,
        exit_xy: tuple[float, float] | None = None,
        entry_xy: tuple[float, float] | None = None,
        waypoints: list[tuple[int, int]] | None = None,
        label_pos: float = 0.0,
    ) -> str:
        edge_id = self._next_id("edge")
        parts = [
            "edgeStyle=orthogonalEdgeStyle",
            "rounded=1",
            "orthogonalLoop=1",
            "jettySize=auto",
            "html=1",
            f"strokeColor={color}",
            f"strokeWidth={stroke_width}",
            "fontFamily=Helvetica",
            "fontSize=10",
            "fontColor=#1E293B",
            "labelBackgroundColor=#FFFFFF",
        ]
        if dashed:
            parts.extend(["dashed=1", "dashPattern=5 4"])
        if bidirectional:
            parts.extend(["startArrow=classic", "startFill=1", "endArrow=classic", "endFill=1"])
        else:
            parts.extend(["endArrow=classic", "endFill=1"])
        if exit_xy is not None:
            parts.extend([f"exitX={exit_xy[0]}", f"exitY={exit_xy[1]}", "exitDx=0", "exitDy=0"])
        if entry_xy is not None:
            parts.extend([f"entryX={entry_xy[0]}", f"entryY={entry_xy[1]}", "entryDx=0", "entryDy=0"])

        self.edges.append(
            Edge(
                id=edge_id,
                parent="1",
                source=source,
                target=target,
                label=escape(label),
                style=";".join(parts) + ";",
                waypoints=waypoints or [],
            )
        )
        return edge_id

    def validate(self) -> None:
        """Verify all edge endpoints exist and no sibling boxes overlap."""
        for e in self.edges:
            if e.source not in self.nodes:
                raise ValueError(f"[{self.name}] Edge {e.id} references unknown source {e.source}")
            if e.target not in self.nodes:
                raise ValueError(f"[{self.name}] Edge {e.id} references unknown target {e.target}")

        # Group nodes by parent to check sibling overlaps and parent bounds
        by_parent: dict[str, list[Node]] = {}
        for n in self.nodes.values():
            by_parent.setdefault(n.parent, []).append(n)
            if n.parent != "1":
                p = self.nodes[n.parent]
                if n.x < 0 or n.y < 28 or n.x + n.w > p.w or n.y + n.h > p.h:
                    raise ValueError(
                        f"[{self.name}] Child {n.id} ({n.x},{n.y},{n.w},{n.h}) exceeds parent {p.id} ({p.w},{p.h})"
                    )

        for parent_id, siblings in by_parent.items():
            for i, a in enumerate(siblings):
                for b in siblings[i + 1 :]:
                    overlap_x = a.x < b.x + b.w and a.x + a.w > b.x
                    overlap_y = a.y < b.y + b.h and a.y + a.h > b.y
                    if overlap_x and overlap_y:
                        raise ValueError(
                            f"[{self.name}] Overlap under parent {parent_id}: {a.id} ({a.x},{a.y},{a.w},{a.h}) "
                            f"and {b.id} ({b.x},{b.y},{b.w},{b.h})"
                        )

    def to_xml(self) -> ET.Element:
        self.validate()
        diagram = ET.Element("diagram", id=self.page_id, name=self.name)
        model = ET.SubElement(
            diagram,
            "mxGraphModel",
            dx="1800",
            dy="1100",
            grid="1",
            gridSize="10",
            guides="1",
            tooltips="1",
            connect="1",
            arrows="1",
            fold="1",
            page="1",
            pageScale="1",
            pageWidth=str(self.width),
            pageHeight=str(self.height),
            math="0",
            shadow="0",
        )
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")

        for n in self.nodes.values():
            cell = ET.SubElement(
                root,
                "mxCell",
                id=n.id,
                value=n.value,
                style=n.style,
                vertex="1",
                parent=n.parent,
            )
            ET.SubElement(
                cell,
                "mxGeometry",
                x=str(n.x),
                y=str(n.y),
                width=str(n.w),
                height=str(n.h),
                **{"as": "geometry"},
            )

        for e in self.edges:
            cell = ET.SubElement(
                root,
                "mxCell",
                id=e.id,
                value=e.label,
                style=e.style,
                edge="1",
                parent=e.parent,
                source=e.source,
                target=e.target,
            )
            geom = ET.SubElement(cell, "mxGeometry", relative="1", **{"as": "geometry"})
            if e.waypoints:
                arr = ET.SubElement(geom, "Array", **{"as": "points"})
                for wx, wy in e.waypoints:
                    ET.SubElement(arr, "mxPoint", x=str(wx), y=str(wy))

        return diagram


def box_html(
    title: str,
    subtitle: str = "",
    bullets: list[str] | None = None,
    title_color: str = "#0F172A",
    *,
    title_size: int = 12,
    subtitle_size: int = 10,
    body_size: float = 10.5,
) -> str:
    """Render clean HTML for a diagram node."""
    parts = [f'<div style="font-size:{title_size}px;font-weight:700;color:{title_color};">{escape(title)}</div>']
    if subtitle:
        parts.append(f'<div style="font-size:{subtitle_size}px;color:#475569;margin-top:2px;"><i>{escape(subtitle)}</i></div>')
    if bullets:
        items = "".join(f'<div style="margin-top:3px;">• {b}</div>' for b in bullets)
        parts.append(f'<div style="font-size:{body_size}px;color:#1E293B;margin-top:6px;line-height:1.35;">{items}</div>')
    return "".join(parts)


def mono(text: str, size: int = 10) -> str:
    return f'<font face="Courier New" style="font-size:{size}px;"><b>{escape(text)}</b></font>'


# ---------------------------------------------------------------------------
# Tab 1: End-to-End Architecture
# ---------------------------------------------------------------------------


def build_end_to_end_page() -> DrawioPage:
    page = DrawioPage("end-to-end", "1. End-to-End Architecture", 2140, 1260)
    page.add_banner(
        "F1 Data Agent — End-to-End System Architecture",
        "FIA Car Presentation Submissions (2024–2026)  |  FastAPI + LangGraph ReAct Loop + 24 Tools  |  Post-Hoc RAGAS & LLM Judge  |  SolidJS Dashboard & Campaign Runner",
    )

    # ---- Column 1: Offline Ingestion & External Live Sources (x=30..420) ----
    grp_ing = page.add_container("1", 30, 108, 390, 710, "1. Offline Data Pipeline & FIA Corpora", "amber")
    ext_fia = page.add_box(
        grp_ing, 20, 44, 350, 76,
        box_html(
            "FIA Official Documents Portal",
            "https://www.fia.com (2024–2026 seasons)",
            ["Car Presentation Submissions + 2024 Bahrain Car Display Procedure", "Dynamic JS/AJAX dropdowns per season & Grand Prix"],
            "#92400E",
        ),
        theme="amber",
    )
    scr_dl = page.add_box(
        grp_ing, 20, 140, 350, 92,
        box_html(
            "FIA PDF Scraper",
            "scripts/download-sources/downloadSources.py",
            ["Python + Playwright (headless Chromium)", "Zero-padded round prefixes; skips cached past seasons", f"Incremental backward scan via {mono('--latest')}"],
            "#92400E",
        ),
        theme="amber",
    )
    corp_pdf = page.add_box(
        grp_ing, 20, 254, 350, 82,
        box_html(
            "Local FIA PDF Corpus",
            "sources/pdf/<season>/ (git-ignored)",
            [f"<b>71 official PDFs</b>: {mono('2024')} (24), {mono('2025')} (24), {mono('2026')} (23)", "Raw submission tables + circled car diagram pages"],
            "#92400E",
        ),
        theme="amber", accent=True,
    )
    scr_conv = page.add_box(
        grp_ing, 20, 358, 350, 118,
        box_html(
            "PDF-to-JSON Table Extractor",
            "scripts/convert-to-json/convertToJson.py",
            [f"{mono('pdfplumber')} border detection (75% vertical rulings, merged cells)", f"Applies {mono('manual-entries.json')} (image tables, numbering fixes)", f"Splits {mono('reason')} → {mono('reasonCategory')} + {mono('reasonDetail')}"],
            "#92400E",
        ),
        theme="amber",
    )
    corp_json = page.add_box(
        grp_ing, 20, 498, 350, 112,
        box_html(
            "Extracted JSON Corpus",
            "sources/json/<season>/ (schema: f1-car-presentation/v1)",
            [f"<b>71 Grand Prix JSONs</b>: {mono('2024')} (24), {mono('2025')} (24), {mono('2026')} (23)", f"Canonical {mono('teams[]')} (12 IDs), {mono('noUpdates')}, {mono('updates[]')}", f"Retains source PDF {mono('path')} & 1-based {mono('pages[]')} for traceability"],
            "#92400E",
        ),
        theme="amber", accent=True,
    )
    scope_note = page.add_box(
        grp_ing, 20, 628, 350, 62,
        box_html(
            "Dataset Scope Guard (2024–2026)",
            "Enforced in tools & system prompt",
            ["Out-of-scope seasons declared explicitly (never invented)", "2024–25: 10 teams; 2026: 11 teams (Audi replaces Sauber; Cadillac joins)"],
            "#78350F",
        ),
        theme="orange",
    )
    page.add_edge(ext_fia, scr_dl, color="#B45309", exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(scr_dl, corp_pdf, color="#B45309", exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(corp_pdf, scr_conv, color="#B45309", exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(scr_conv, corp_json, color="#B45309", exit_xy=(0.5, 1), entry_xy=(0.5, 0))

    grp_ext = page.add_container("1", 30, 840, 390, 380, "2. External Live & Web Sources", "cyan")
    ext_openf1 = page.add_box(
        grp_ext, 20, 46, 350, 150,
        box_html(
            "OpenF1 REST API",
            "https://api.openf1.org/v1 (historical, no API key)",
            ["On-track data (2024–2026): meetings, sessions, drivers", "Endpoints: session_result, starting_grid, championship_*,", "laps, position, overtakes, pit, stints, weather, race_control", "Free-tier rate limit: 3 req/s, 30 req/min"],
            "#075985",
        ),
        theme="cyan",
    )
    ext_web = page.add_box(
        grp_ext, 20, 214, 350, 144,
        box_html(
            "Web Search & Online FIA PDFs",
            "DuckDuckGo (ddgs) + HTTP fetch (httpx)",
            ["Fallback only when local FIA corpora lack data (opt-in)", "Prefers fia.com, team sites & reliable motorsport sources", f"Auto-rewrites {mono('+')} to {mono('%20')} on fia.com 404 PDF URLs"],
            "#075985",
        ),
        theme="cyan",
    )

    # ---- Column 2: 24-Tool Ecosystem (x=490..950) ----
    grp_tools = page.add_container("1", 490, 108, 460, 1112, "3. Agent Tool Ecosystem — 24 Tools in 5 Groups (f1agent/tools.py)", "green")
    tool_router = page.add_box(
        grp_tools, 20, 44, 420, 82,
        box_html(
            "Dynamic Tool Binding & Catalogue",
            "get_tools(web_search, data_source, disabled, race_data)  |  GET /tools",
            ["Selects active toolset per run and builds matching system prompt rules", "Disabled tools are removed completely (never named to the LLM)"],
            "#14532D",
        ),
        theme="green", accent=True,
    )
    t_pdf = page.add_box(
        grp_tools, 20, 142, 420, 112,
        box_html(
            "PDF Tools  [group: pdf — 2 tools, default dataSource='pdf']",
            "agent/f1agent/tools.py",
            [f"{mono('list_documents(season, grand_prix)')}: enumerates local PDFs", f"{mono('read_document(path, team, page)')}: {mono('pypdf')} layout-mode extraction,", f"  {mono('_team_pages()')} page-to-team attribution, {mono('did_you_mean()')} hints"],
            "#14532D",
        ),
        theme="green",
    )
    t_json = page.add_box(
        grp_tools, 20, 270, 420, 126,
        box_html(
            "JSON Tools  [group: json — 3 tools, dataSource='json']",
            "agent/f1agent/json_tools.py (cached via @lru_cache)",
            [f"{mono('list_events(season, grand_prix)')}: GP list & per-team counts", f"{mono('query_updates(..., group_by)')}: deterministic totals & breakdowns", f"{mono('read_event(season, grand_prix, team)')}: full upgrade rows", "Returns text + PDF path/page references via LangChain artifact"],
            "#14532D",
        ),
        theme="green",
    )
    t_math = page.add_box(
        grp_tools, 20, 412, 420, 96,
        box_html(
            "Arithmetic Tools  [group: math — 4 tools, always on*]",
            "agent/f1agent/math_tools.py",
            [f"{mono('sum(numbers)')}, {mono('avg(numbers)')}, {mono('mul(numbers)')}, {mono('div(a, b)')}", "Shows explicit step-by-step working (*skipped for Llama in campaign)"],
            "#14532D",
        ),
        theme="green",
    )
    t_web = page.add_box(
        grp_tools, 20, 524, 420, 108,
        box_html(
            "Web Tools  [group: web — 2 tools, opt-in webSearch=true]",
            "agent/f1agent/tools.py",
            [f"{mono('web_search(query)')}: DuckDuckGo (max 5 hits, 1 retry) + URL artifacts", f"{mono('read_web_page(url, team, page)')}: online PDF (layout) or HTML text", "Capped at 8,000 chars / 15 MB; @lru_cache(32) on fetches"],
            "#14532D",
        ),
        theme="green",
    )
    t_openf1 = page.add_container(
        grp_tools, 20, 650, 420, 444,
        "OpenF1 Race Data Tools  [group: openf1 — 13 tools, opt-in raceData=true]",
        "green",
        id_hint="openf1_sub",
    )
    o_sess = page.add_box(
        t_openf1, 14, 42, 190, 74,
        box_html("Sessions (2)", "", [f"{mono('find_sessions')}", f"{mono('session_drivers')}"], "#14532D"),
        theme="green",
    )
    o_res = page.add_box(
        t_openf1, 216, 42, 190, 74,
        box_html("Results (3)", "", [f"{mono('session_result')}, {mono('starting_grid')}", f"{mono('championship_standings')}"], "#14532D"),
        theme="green",
    )
    o_time = page.add_box(
        t_openf1, 14, 128, 190, 90,
        box_html("Timing (4)", "", [f"{mono('lap_times')}, {mono('supertimes')}", f"{mono('position_changes')}, {mono('overtakes')}"], "#14532D"),
        theme="green",
    )
    o_strat = page.add_box(
        t_openf1, 216, 128, 190, 90,
        box_html("Strategy & Conditions (4)", "", [f"{mono('pit_stops')}, {mono('tyre_stints')}", f"{mono('weather')}, {mono('race_control')}"], "#14532D"),
        theme="green",
    )
    o_mw = page.add_box(
        t_openf1, 14, 232, 392, 196,
        box_html(
            "OpenF1 Client Middleware (openf1_tools.py)",
            "Reliability, caching & natural-language resolution",
            [
                f"{mono('_resolve_session()')}: maps (season, grand_prix, session_name) → key",
                "  (handles cancelled races & Qualifying fallback for starting_grid)",
                f"{mono('supertimes()')}: aggregates all weekend sessions (% of fastest lap)",
                f"{mono('_Throttle')}: thread-safe 3 req/s & 30 req/min + 429 backoff",
                f"{mono('@lru_cache(256)')} on HTTP GET responses",
                f"{mono('_guard')}: converts API errors to observations + appends {mono('Source: <url>')}",
            ],
            "#14532D",
        ),
        theme="green", accent=True,
    )

    # ---- Column 3: FastAPI + LangGraph Backend, Providers & Post-Hoc Evaluation (x=1020..1510) ----
    grp_be = page.add_container("1", 1020, 108, 490, 560, "4. Agent Backend — FastAPI & LangGraph (agent/f1agent/)", "indigo")
    be_server = page.add_box(
        grp_be, 20, 44, 450, 118,
        box_html(
            "FastAPI HTTP & Streaming Server",
            "agent/f1agent/server.py",
            [
                f"{mono('GET /models')} (live availability)  ·  {mono('GET /tools')} (tool catalogue)",
                f"{mono('POST /run')} (sync JSON)  ·  {mono('POST /run/stream')} (NDJSON via {mono('AgentStreamingResponse')})",
                f"{mono('POST /evaluate')} (NDJSON via {mono('asyncio.Queue')})",
                "Disconnect watcher & asyncio.shield cancel tasks cleanly on UI Stop",
            ],
            "#312E81",
        ),
        theme="indigo", accent=True,
    )
    be_graph = page.add_box(
        grp_be, 20, 178, 450, 240,
        box_html(
            "LangGraph ReAct Agent Engine",
            "agent/f1agent/graph.py — StateGraph(AgentState)",
            [
                f"Nodes: {mono('agent (call_model)')} ↔ {mono('tools (call_tools)')} via {mono('Command')}",
                f"Dynamic {mono('system_prompt()')} + per-turn {mono('GOAL_REMINDER')} injection",
                f"Duplicate suppression: {mono('_tool_key()')} skips repeats; {mono('MAX_DUPLICATE_BATCHES=2')} → {mono('answer_only')}",
                f"Guards: {mono('RECURSION_LIMIT=200')}, {mono('truncated()')}, {mono('TEXT_TOOL_CALL')} regex",
                f"Streams {mono('thinking, text, turn_end, tool_result, retry, done')}",
                f"Assembles {mono('AgentResponse')}: reasoning, answer, sources, toolCalls, usage, loop, contexts",
            ],
            "#312E81",
        ),
        theme="indigo",
    )
    be_llms = page.add_box(
        grp_be, 20, 434, 450, 110,
        box_html(
            "LLM Factory, Availability & Retry Policy",
            "agent/f1agent/llms.py + config.py + models.json",
            [
                f"{mono('build_llm(cfg, show_thinking)')} & {mono('availability(cfg)')}",
                f"Remote retry: {mono('retry_transient()')} retries 429/5xx every {mono('RETRY_DELAY_S=5s')} until Stop",
                f"Fail-fast {mono('QuotaExhausted')} on daily quota ({mono('PerDay')}, {mono('limit: 0')}, {mono('402')})",
            ],
            "#312E81",
        ),
        theme="indigo",
    )

    grp_prov = page.add_container("1", 1020, 686, 490, 242, "5. LLM & Embedding Providers (agent/models.json — 7 models)", "purple")
    prov_google = page.add_box(
        grp_prov, 20, 44, 215, 180,
        box_html(
            "Google Gemini API (Remote)",
            "ChatGoogleGenerativeAI (_retrying_gemini)",
            [
                f"{mono('gemini-4-hydrogen')}",
                f"{mono('gemini-3.5-flash')}",
                f"{mono('gemini-3.5-flash-lite')}",
                f"Flags: {mono('include_thoughts')}, {mono('max_retries=1')}",
                f"Embeddings: {mono('gemini-embedding-001')}",
            ],
            "#4C1D95",
        ),
        theme="purple",
    )
    prov_ollama = page.add_box(
        grp_prov, 255, 44, 215, 180,
        box_html(
            "Ollama Local Server (Local)",
            "ChatOllama (OLLAMA_BASE_URL)",
            [
                f"{mono('gemma4:e4b')}, {mono('llama3.2:3b')}",
                f"{mono('qwen3.5:2b')}, {mono('qwen3.5:4b')}",
                f"Defaults: {mono('num_ctx=65536')}, {mono('num_predict=65536')}",
                f"{mono('reasoning=True')} if /api/show lists thinking",
                f"Embeddings: {mono('nomic-embed-text')}",
            ],
            "#4C1D95",
        ),
        theme="purple",
    )

    grp_eval = page.add_container("1", 1020, 946, 490, 274, "6. Post-Hoc Evaluation Engine (agent/f1agent/evaluation.py)", "rose")
    ev_judge = page.add_box(
        grp_eval, 20, 44, 215, 212,
        box_html(
            "LLM Judge (Structured Output)",
            "Runs in suite='judge' & 'full'",
            [
                f"Remote: {mono('JudgeVerdict')} (32k cap)",
                f"Local: {mono('LocalJudgeVerdict')} (16k cap, grammar maxLength 300/600)",
                f"Fallback: retry once with {mono('thinking=False')} if empty/cut",
                "6 criteria (1–5): Groundedness, Completeness, Scope, Interpretation, Citation, Correctness",
                f"Outputs {mono('judgeScore, judgePass, feedback')}",
            ],
            "#881337",
        ),
        theme="rose",
    )
    ev_ragas = page.add_box(
        grp_eval, 255, 44, 215, 212,
        box_html(
            "RAGAS 0.4 Suite (suite='full')",
            "ragas.metrics.collections + instructor",
            [
                "4 parallel independent metrics:",
                f"  1. {mono('Faithfulness')} (vs contexts)",
                f"  2. {mono('AnswerRelevancy')} (embeddings)",
                f"  3. {mono('ContextUtilization')} (vs contexts)",
                f"  4. {mono('FactualCorrectness')} (vs expected)",
                f"Ollama adapter: {mono('_ollama_native_transport')} (/api/chat preserves num_ctx)",
            ],
            "#881337",
        ),
        theme="rose",
    )

    # ---- Column 4: SolidJS Dashboard, Headless Runners & Analysis (x=1580..2110) ----
    grp_web = page.add_container("1", 1580, 108, 530, 560, "7. Evaluation Dashboard — SolidJS + TypeScript (web/src/)", "slate")
    w_cfg = page.add_box(
        grp_web, 20, 44, 490, 118,
        box_html(
            "Configuration & Query Sets",
            "ConfigPanel.tsx + lib/settings.ts + data/queries*.json",
            [
                "URL search params sync: model, judge, dataSource, web, race, off, eval, suite",
                f"Query sets: {mono('queries.json')} (10), {mono('queries.analytic.json')} (6), {mono('queries.test.json')} (24 tool tests)",
                "Per-tool disable checkboxes populated dynamically from GET /tools",
            ],
            "#0F172A",
        ),
        theme="slate",
    )
    w_run = page.add_box(
        grp_web, 20, 178, 490, 128,
        box_html(
            "Runner, HTTP Client & Live Streaming",
            "lib/runner.ts + agent/httpClient.ts + store/live.ts + LiveRun.tsx",
            [
                "TanStack Query (useQuery for models/tools, useMutation for runs)",
                f"{mono('createHttpAgentClient')} reads NDJSON streams; {mono('mockClient.ts')} fallback if {mono('VITE_AGENT_URL')} empty",
                "Measures E2E latency client-side (performance.now(), excludes evaluation)",
                "Shared AbortController cancels active agent run, evaluation & batch via Stop",
            ],
            "#0F172A",
        ),
        theme="slate", accent=True,
    )
    w_met = page.add_box(
        grp_web, 20, 322, 490, 116,
        box_html(
            "Metrics Registry & Scoring",
            "metrics/definitions.ts + evaluate.ts + OutputPanel.tsx",
            [
                "16 metrics in 4 groups: Run (7), Agent loop (3), RAGAS (4), LLM judge (2)",
                f"Includes manual {mono('supervisedScore')} (0–10) & provisional {mono('isCorrect()')}",
                "Hallmark Manifesto UI: MetricsStrip, collapsible Reasoning, Sources, Tool output",
            ],
            "#0F172A",
        ),
        theme="slate",
    )
    w_store = page.add_box(
        grp_web, 20, 454, 490, 90,
        box_html(
            "Browser Persistence & Export/Import",
            "store/runs.ts + store/exportPayload.ts + lib/exportName.ts",
            [
                f"Persists {mono('RunRecord[]')} in {mono('localStorage')} ({mono('f1-agent.runs.v1')})",
                f"JSON Import/Export ({mono('f1-agent-runs/v1')}): 5%-trimmed & untrimmed metric means",
            ],
            "#0F172A",
        ),
        theme="slate",
    )

    grp_exp = page.add_container("1", 1580, 686, 530, 534, "8. Experimentation & Thesis Plotting (web/scripts/ & results/)", "slate")
    exp_camp = page.add_box(
        grp_exp, 20, 44, 490, 160,
        box_html(
            "Cross-Version Campaign Runner",
            "web/scripts/campaign.ts + results/plan.json",
            [
                "Executes matrix across models, query sets, data sources & tool configs",
                f"Checks out {mono('improvement-1..3')} & {mono('main')}; spawns {mono('uvicorn :8765')} per tag",
                "Phase 1: runs agent on target tag (skips math tools for Llama)",
                f"Phase 2: checks out {mono('main')} & runs evaluation with {mono('main')} judge",
                f"Resumable JSON exports written per query to {mono('results/campaign/')}",
            ],
            "#0F172A",
        ),
        theme="slate",
    )
    exp_batch = page.add_box(
        grp_exp, 20, 222, 490, 92,
        box_html(
            "Headless Batch Runner",
            "web/scripts/batch.ts + web/scripts/lib/agentRun.ts",
            [
                "Runs a query set against an already-running backend (--repeat K, --suite)",
                "Shares runner, toolSettings & exportPayload logic with the web dashboard",
            ],
            "#0F172A",
        ),
        theme="slate",
    )
    exp_plots = page.add_box(
        grp_exp, 20, 332, 490, 184,
        box_html(
            "Result Aggregation & Thesis Charts",
            "results/scripts/ (Python + Matplotlib + NumPy)",
            [
                f"{mono('naming.py')}: parses {mono('<id>_<set>_imp<N>_<tools>_<model>.json')}",
                f"{mono('plotsImprovements.py')}: generates {mono('means-improvements.csv')} & metric plots",
                f"{mono('highlightedScoresPlots.py')}: flags queries below threshold",
                f"{mono('plot_01')}–{mono('plot_05')} + {mono('plot_style.py')}: 300 DPI PNG & vector PDF → {mono('results/graphs/')}",
            ],
            "#0F172A",
        ),
        theme="slate", accent=True,
    )

    # ---- Cross-Container Connections ----
    # Data -> Tools
    page.add_edge(corp_pdf, t_pdf, "reads PDFs", color="#B45309", exit_xy=(1, 0.5), entry_xy=(0, 0.5), waypoints=[(455, 403), (455, 306)])
    page.add_edge(corp_json, t_json, "reads JSONs", color="#B45309", exit_xy=(1, 0.5), entry_xy=(0, 0.5), waypoints=[(465, 662), (465, 441)])
    page.add_edge(ext_openf1, o_mw, "HTTPS GET", color="#0284C7", exit_xy=(1, 0.5), entry_xy=(0, 0.5), waypoints=[(450, 961), (450, 1088)])
    page.add_edge(ext_web, t_web, "search / fetch", color="#0284C7", exit_xy=(1, 0.5), entry_xy=(0, 0.5), waypoints=[(475, 1126), (475, 686)])

    # Tools <-> LangGraph
    page.add_edge(tool_router, be_graph, "bind_tools / ToolNode", color="#15803D", bidirectional=True, exit_xy=(1, 0.5), entry_xy=(0, 0.25), waypoints=[(985, 193), (985, 346)])

    # Backend internals
    page.add_edge(be_server, be_graph, "stream_agent()", color="#3730A3", exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(be_graph, be_llms, "ainvoke / astream", color="#3730A3", bidirectional=True, exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(be_llms, prov_google, "remote", color="#6D28D9", bidirectional=True, exit_xy=(0.25, 1), entry_xy=(0.5, 0))
    page.add_edge(be_llms, prov_ollama, "local", color="#6D28D9", bidirectional=True, exit_xy=(0.75, 1), entry_xy=(0.5, 0))

    # Server -> Evaluation -> Providers (routed cleanly along x=1530 gap)
    page.add_edge(
        be_server,
        ev_ragas,
        "POST /evaluate",
        color="#BE123C",
        exit_xy=(1, 0.78),
        entry_xy=(1, 0.25),
        waypoints=[(1530, 244), (1530, 1043)],
    )
    page.add_edge(ev_judge, prov_google, "Judge model", color="#BE123C", dashed=True, exit_xy=(0.5, 0), entry_xy=(0.35, 1), waypoints=[(1147, 937), (1116, 937)])
    page.add_edge(ev_ragas, prov_ollama, "or Local Judge/Embed", color="#BE123C", dashed=True, exit_xy=(0.5, 0), entry_xy=(0.65, 1), waypoints=[(1382, 937), (1415, 937)])

    # Dashboard <-> Server
    page.add_edge(
        w_run,
        be_server,
        "HTTP / NDJSON",
        color="#0F172A",
        bidirectional=True,
        stroke_width=2.0,
        exit_xy=(0, 0.35),
        entry_xy=(1, 0.35),
        waypoints=[(1546, 331), (1546, 193)],
    )
    page.add_edge(w_cfg, w_run, "", color="#475569", exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(w_run, w_met, "", color="#475569", exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(w_met, w_store, "", color="#475569", exit_xy=(0.5, 1), entry_xy=(0.5, 0))

    # Headless Runners -> Server & Results
    page.add_edge(
        exp_camp,
        be_server,
        "uvicorn :8765",
        color="#334155",
        bidirectional=True,
        dashed=True,
        exit_xy=(0, 0.5),
        entry_xy=(1, 0.56),
        waypoints=[(1562, 810), (1562, 218)],
    )
    page.add_edge(exp_batch, exp_plots, "JSON exports", color="#334155", exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(exp_camp, exp_plots, "", color="#334155", exit_xy=(0.94, 1), entry_xy=(0.94, 0), waypoints=[(2098, 890), (2098, 1018)])
    page.add_edge(
        w_store,
        exp_plots,
        "Export JSON (f1-agent-runs/v1)",
        color="#475569",
        dashed=True,
        exit_xy=(1, 0.5),
        entry_xy=(1, 0.5),
        waypoints=[(2122, 607), (2122, 1110)],
    )

    return page


# ---------------------------------------------------------------------------
# Tab 2: Runtime Execution & Evaluation Detail
# ---------------------------------------------------------------------------


def build_runtime_detail_page() -> DrawioPage:
    page = DrawioPage("runtime-eval", "2. Runtime & Evaluation Detail", 2140, 1380)
    page.add_banner(
        "F1 Data Agent — Runtime Execution, LangGraph ReAct Loop & Post-Hoc Evaluation",
        "Control & data flow for one query: NDJSON streaming, duplicate tool-call suppression, 5s transient retry policy, response extraction, and parallel RAGAS + LLM Judge",
    )

    # ---- Band 1: Client Request & FastAPI Streaming Bridge (y=108..296) ----
    grp_bridge = page.add_container("1", 30, 108, 2080, 190, "Phase 1 — Client Trigger, HTTP NDJSON Stream & FastAPI Preparation", "slate")
    rt_ui = page.add_box(
        grp_bridge, 20, 44, 380, 128,
        box_html(
            "1. Client Runner (web/src/lib/runner.ts)",
            "useRunner.runOne() / runBatch()",
            [
                f"Creates {mono('RunRecord(status=\"running\")')} in {mono('store/runs.ts')}",
                f"Starts {mono('performance.now()')} clock (E2E latency; excludes eval)",
                f"Creates {mono('AbortController')} shared with {mono('Stop')} button",
            ],
        ),
        theme="slate",
    )
    rt_http = page.add_box(
        grp_bridge, 440, 44, 410, 128,
        box_html(
            "2. Streaming Client (web/src/agent/httpClient.ts)",
            "POST /run/stream + TextDecoderStream",
            [
                f"Sends {mono('{query, modelId, webSearch, raceData, dataSource, disabledTools}')}",
                f"Parses NDJSON lines → forwards events to {mono('store/live.ts')}",
                f"{mono('LiveRun.tsx')} renders live thinking, tool calls & retry countdown",
            ],
        ),
        theme="slate",
    )
    rt_prep = page.add_box(
        grp_bridge, 890, 44, 460, 128,
        box_html(
            "3. FastAPI Endpoint (agent/f1agent/server.py)",
            "_prepare(body) & AgentStreamingResponse",
            [
                f"Validates {mono('modelId')} (404/503) & {mono('disabledTools')} (422)",
                f"Calls {mono('build_llm(cfg, show_thinking=True)')}",
                f"{mono('asyncio.shield')} lets LangGraph unwind cleanly when Stop cancels",
            ],
        ),
        theme="indigo", accent=True,
    )
    rt_events = page.add_box(
        grp_bridge, 1390, 44, 670, 128,
        box_html(
            "NDJSON Stream Events (stream_agent() in graph.py)",
            "Media type: application/x-ndjson  |  X-Accel-Buffering: no",
            [
                f"{mono('thinking')} / {mono('text')}: token deltas  ·  {mono('turn_end')}: authoritative full text, thinking & toolCalls",
                f"{mono('tool_result')}: tool output capped at 4,000 chars (full output in final {mono('toolCalls')}, 20k cap)",
                f"{mono('retry')}: {{attempt, delaySeconds=5, reason}}  ·  {mono('done')}: full AgentResponse  ·  {mono('error')}: post-200 failure",
            ],
        ),
        theme="indigo",
    )
    page.add_edge(rt_ui, rt_http, "request + signal", color="#334155", exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(rt_http, rt_prep, "POST /run/stream", color="#3730A3", exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(rt_prep, rt_events, "yields lines", color="#3730A3", bidirectional=True, exit_xy=(1, 0.5), entry_xy=(0, 0.5))

    # ---- Band 2 Left: LangGraph ReAct Loop (x=30..1360, y=322..900) ----
    grp_lg = page.add_container("1", 30, 322, 1330, 580, "Phase 2 — LangGraph ReAct Loop (build_agent() in agent/f1agent/graph.py)", "indigo")
    lg_start = page.add_box(
        grp_lg, 20, 48, 220, 96,
        box_html(
            "START",
            "stream_agent()",
            [f"Initial state: {mono('[HumanMessage(query)]')}", f"Config: {mono('recursion_limit=200')}", f"Sets {mono('retry_label')} ContextVar"],
            "#312E81",
        ),
        theme="indigo", accent=True,
    )
    lg_prompt = page.add_box(
        grp_lg, 20, 174, 290, 210,
        box_html(
            "Prompt & Goal Reminder",
            "system_prompt() + GOAL_REMINDER",
            [
                f"Assembles rules ONLY for active tools: {mono('_tools_rule')}, {mono('_missing_rule')}, {mono('_race_rule')}, {mono('_math_rule')}",
                "Appends 2024–2026 scope & team facts (10 vs 11 teams)",
                f"If {mono('history[-1]')} is a {mono('ToolMessage')}: appends {mono('GOAL_REMINDER')} to a <b>copy</b> sent to the LLM (saved history stays clean)",
            ],
            "#312E81",
        ),
        theme="indigo",
    )
    lg_agent = page.add_box(
        grp_lg, 360, 48, 430, 232,
        box_html(
            "agent Node — call_model(state, config)",
            "LangGraph StateGraph(AgentState)",
            [
                f"Checks {mono('answer_only = duplicate_batches >= MAX_DUPLICATE_BATCHES (2)')}",
                f"Selects {mono('llm')} + {mono('final_system')} (tools OFF) if {mono('answer_only')}, else {mono('llm.bind_tools(tools)')}",
                f"Calls {mono('await model.ainvoke(...)')} (streams via {mono('stream_mode=[\"messages\",\"updates\",\"custom\"]')})",
                f"If {mono('answer_only')} returns text + tool_calls: strips tool_calls, keeps text",
                f"Budget guard: if {mono('tool_calls')} & {mono('remaining_steps <= 2')} → {mono('STEP_LIMIT_TEXT')}",
                f"Returns {mono('Command(update={messages}, goto=\"tools\" | END)')}",
            ],
            "#312E81",
        ),
        theme="indigo", accent=True,
    )
    lg_retry = page.add_box(
        grp_lg, 360, 316, 430, 240,
        box_html(
            "LLM Call Resilience & Thinking (llms.py)",
            "ChatGoogleGenerativeAI (_retrying_gemini)  |  ChatOllama",
            [
                f"<b>Transient errors</b> (429, 500, 502, 503, 504, {mono('RESOURCE_EXHAUSTED')}, etc.):",
                f"  {mono('_Retries')} emits {mono('retry')} on custom stream, sleeps {mono('RETRY_DELAY_S=5s')} (no max attempts, Stop-cancellable), emits {mono('recovered')} on answer",
                "  Streamed calls retry only if zero tokens emitted yet",
                f"<b>Fail-fast quota</b>: {mono('PerDay')}, {mono('limit: 0')}, {mono('402')} → raises {mono('QuotaExhausted')}",
                f"<b>Local Ollama</b>: {mono('num_ctx=65536')}, {mono('num_predict=65536')}, {mono('reasoning=True')} when /api/show supports thinking",
            ],
            "#4C1D95",
        ),
        theme="purple",
    )
    lg_cond = page.add_diamond(
        grp_lg, 855, 108, 150, 110,
        "<b>response.tool_calls</b><br/>present?",
        theme="indigo",
    )
    lg_end = page.add_box(
        grp_lg, 1080, 123, 220, 80,
        box_html("END of Graph", "Final AIMessage produced", ["Stream finishes → _response()"], "#14532D"),
        theme="green", accent=True,
    )
    lg_tools = page.add_box(
        grp_lg, 855, 286, 445, 270,
        box_html(
            "tools Node — call_tools(state, config)",
            "ToolNode(tools) + Duplicate Call Guard",
            [
                f"Builds {mono('seen')} keys from prior {mono('AIMessage.tool_calls')} via {mono('_tool_key()')} (Pydantic schema coercion + sorted JSON args)",
                f"<b>Duplicate call</b>: returns {mono('ToolMessage(DUPLICATE_TOOL_RESULT, duplicate_tool_call=True)')} without executing",
                f"<b>New calls (pending)</b>: executed via {mono('await tool_node.ainvoke(pending)')} (errors returned as text observations)",
                f"Updates {mono('duplicate_batches = 0 if pending else duplicate_batches + 1')}",
                "  (1 duplicate-only batch tolerated; 2 consecutive → disables tools)",
            ],
            "#14532D",
        ),
        theme="green",
    )
    page.add_edge(lg_start, lg_agent, "", color="#3730A3", exit_xy=(1, 0.5), entry_xy=(0, 0.21))
    page.add_edge(lg_prompt, lg_agent, "system + history copy", color="#3730A3", exit_xy=(1, 0.5), entry_xy=(0, 0.72), waypoints=[(362, 601), (362, 537)])
    page.add_edge(lg_agent, lg_retry, "ainvoke / astream", color="#6D28D9", bidirectional=True, exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(lg_agent, lg_cond, "Command", color="#3730A3", exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(lg_cond, lg_end, "No (answer)", color="#15803D", exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(lg_cond, lg_tools, "Yes (goto='tools')", color="#3730A3", exit_xy=(0.5, 1), entry_xy=(0.17, 0))
    page.add_edge(
        lg_tools,
        lg_agent,
        "ToolMessages → agent",
        color="#15803D",
        exit_xy=(0, 0.18),
        entry_xy=(1, 0.78),
        waypoints=[(852, 657), (852, 551)],
    )

    # ---- Band 2 Right: Response Assembly & Client Metrics (x=1390..2110, y=322..900) ----
    grp_resp = page.add_container("1", 1390, 322, 720, 580, "Phase 3 — Response Assembly (_response()) & Client Metrics", "amber")
    resp_build = page.add_box(
        grp_resp, 20, 48, 680, 290,
        box_html(
            "AgentResponse Assembly (graph.py → _response())",
            "Emitted in final 'done' NDJSON event",
            [
                f"{mono('_final_answer()')}: checks {mono('STEP_LIMIT_TEXT')}, {mono('truncated()')} ({mono('done_reason=length')}), {mono('TEXT_TOOL_CALL')} JSON-in-text guard, and empty-reply fallback to {mono('thinking_of()')}",
                f"{mono('_attempt_steps()')}: maps {mono('retry_step')}, {mono('Thinking')}, {mono('Thought')}, {mono('Action')}, {mono('Observation')} (2k cap), {mono('TRUNCATED_STEP')}",
                f"{mono('_sources()')}: extracts PDF (path, page), JSON artifact PDF refs, OpenF1 URLs, opened {mono('read_web_page')} URLs (or {mono('web_search')} fallback)",
                f"{mono('_contexts()')}: non-duplicate {mono('ToolMessage')} observations capped at {mono('6,000')} chars each (sent to evaluator)",
                f"{mono('_tool_calls()')}: full tool args & outputs capped at {mono('20,000')} chars",
                f"{mono('_usage()')} & {mono('_loop_stats()')}: token sums (null if any call omits), {mono('llmCalls, toolCalls, redundantToolCalls, stepLimitHit, retries')}",
            ],
            "#92400E",
        ),
        theme="amber",
    )
    resp_client = page.add_box(
        grp_resp, 20, 360, 680, 198,
        box_html(
            "Client Finalization & Local Metrics (runner.ts + metrics/evaluate.ts + store/runs.ts)",
            "Executed on 'done' event in browser / headless script",
            [
                f"Stops {mono('performance.now()')} → {mono('e2eLatencyMs')} (exact client-measured run time)",
                f"{mono('computeMetrics()')}: {mono('steps')} (llmCalls + toolCalls), {mono('stepEfficiency')} (min(1, minSteps/steps)),",
                f"  {mono('executionAccuracy')} (provisional {mono('isCorrect()')} vs {mono('expected.answer')})",
                f"Updates {mono('RunRecord(status=\"ok\")')} in {mono('localStorage')} ({mono('f1-agent.runs.v1')}); clears {mono('store/live.ts')}",
                "Manual review optional anytime: supervisedScore (0–10) stored alongside automated metrics",
            ],
            "#0F172A",
        ),
        theme="slate", accent=True,
    )
    page.add_edge(resp_build, resp_client, "done event", color="#B45309", exit_xy=(0.5, 1), entry_xy=(0.5, 0))

    # Link Phase 2 END -> Phase 3 Response
    page.add_edge(lg_end, resp_build, "_response()", color="#15803D", exit_xy=(1, 0.5), entry_xy=(0, 0.25), waypoints=[(1372, 485), (1372, 443)])

    # ---- Band 3: Post-Hoc Evaluation (y=924..1350) ----
    grp_eval = page.add_container("1", 30, 924, 2080, 426, "Phase 4 — Post-Hoc Evaluation (POST /evaluate → agent/f1agent/evaluation.py)  [Outside Run Latency & Tokens]", "rose")
    ev_trigger = page.add_box(
        grp_eval, 20, 56, 360, 322,
        box_html(
            "Evaluation Trigger & NDJSON Stream",
            "runner.ts → server.py (/evaluate)",
            [
                "Runs ONLY after RunRecord status == 'ok' & answer non-empty (skipped if eval=off)",
                "In batches, each answer is evaluated before the next query starts",
                f"Payload: {mono('{question, answer, contexts, reference: expected.answer, judgeModelId, suite}')}",
                f"{mono('evaluate_answer()')} spawns jobs in {mono('asyncio.gather(..., return_exceptions=True)')}",
                f"Per-task {mono('ContextVar')} ({mono('retry_listener')}, {mono('retry_label')}) tags {mono('retry')}/{mono('recovered')} NDJSON events with {mono('metric')} name",
                "Isolated failure handling: one failing metric stays null with reason in errors[metric]",
            ],
            "#881337",
        ),
        theme="rose",
    )
    ev_judge = page.add_box(
        grp_eval, 415, 56, 510, 322,
        box_html(
            "LLM Judge — _judge()  [Runs in suite='judge' and 'full']",
            "Single structured-output call using JUDGE_PROMPT (independent judgeModelId)",
            [
                "Strict grounding instruction: judge ONLY against [TOOL OBSERVATIONS], never prior F1 knowledge",
                f"<b>Remote (Google)</b>: {mono('JudgeVerdict')} schema, {mono('JUDGE_MAX_TOKENS=32768')}",
                f"<b>Local (Ollama)</b>: {mono('LocalJudgeVerdict')} ({mono('LOCAL_JUDGE_MAX_TOKENS=16384')}, Ollama grammar enforces {mono('maxLength')} 300/600 to prevent loops)",
                f"<b>Local thinking fallback</b>: if {mono('verdict is None')} & {mono('ollama_thinks()')} → retries once with {mono('thinking=False')} ({mono('reasoning=False')}); sums usage & sets {mono('note')}",
                "<b>6 Rubric Criteria (1–5 or null)</b>: Groundedness, Completeness, Scope, Interpretation, Citation, Correctness",
                f"Outputs: {mono('judgeScore')} (mean rescaled 0–1), {mono('judgePass')} (1/0), {mono('feedback')}",
            ],
            "#881337",
        ),
        theme="rose", accent=True,
    )
    ev_ragas = page.add_box(
        grp_eval, 960, 56, 650, 322,
        box_html(
            "RAGAS 0.4 Suite  [Runs only when suite == 'full']",
            "ragas.metrics.collections via instructor + retry_transient()",
            [
                f"1. {mono('Faithfulness(ragas_llm)')}: share of answer claims supported by {mono('contexts')} (null if no contexts)",
                f"2. {mono('AnswerRelevancy(ragas_llm, embeddings)')}: question alignment via embeddings ({mono('gemini-embedding-001')} or {mono('nomic-embed-text')})",
                f"3. {mono('ContextUtilization(ragas_llm)')}: usefulness of retrieved observations (null if no contexts)",
                f"4. {mono('FactualCorrectness(ragas_llm)')}: claim F1 vs {mono('expected.answer')} (null if no verified reference)",
                f"<b>Ollama RAGAS Transport ({mono('_ollama_native_transport')})</b>: custom {mono('httpx.AsyncHTTPTransport')} intercepts {mono('/v1/chat/completions')} → rewrites to native {mono('/api/chat')} so {mono('options.num_ctx=65536')} is honored (avoiding Ollama /v1's 4096 silent truncation)",
            ],
            "#881337",
        ),
        theme="rose",
    )
    ev_merge = page.add_box(
        grp_eval, 1645, 56, 415, 322,
        box_html(
            "EvaluationResponse & Persistence",
            "evaluation.py → runner.ts → store/runs.ts",
            [
                f"Returns {mono('{judgeModelId, suite, metrics, judge, errors, retries, latencyMs}')}",
                f"{mono('runner.ts')} clears prior judged scores before re-evaluating, then merges {mono('evaluationMetrics(result)')} into {mono('RunRecord.metrics')}",
                "Saves full rubric, errors & retries in RunRecord.evaluation (localStorage + JSON Export)",
                "Supports manual re-evaluation anytime with another judge or suite",
            ],
            "#0F172A",
        ),
        theme="slate", accent=True,
    )

    page.add_edge(resp_client, ev_trigger, "if evaluate=on", color="#BE123C", exit_xy=(0.2, 1), entry_xy=(0.5, 0), waypoints=[(1546, 912), (230, 912)])
    page.add_edge(ev_trigger, ev_judge, "parallel task", color="#BE123C", exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(ev_trigger, ev_ragas, "if suite=='full'", color="#BE123C", exit_xy=(0.5, 1), entry_xy=(0.5, 1), waypoints=[(230, 1324), (1315, 1324)])
    page.add_edge(ev_judge, ev_merge, "judgeScore/Pass", color="#BE123C", exit_xy=(0.5, 0), entry_xy=(0.5, 0), waypoints=[(700, 968), (1882, 968)])
    page.add_edge(ev_ragas, ev_merge, "4 RAGAS scores", color="#BE123C", exit_xy=(1, 0.5), entry_xy=(0, 0.5))

    return page


# ---------------------------------------------------------------------------
# File assembly & CLI
# ---------------------------------------------------------------------------


def build_drawio(pages: tuple[DrawioPage, ...] | list[DrawioPage] | None = None, agent_name: str = "generate_architecture_drawio.py") -> ET.ElementTree:
    mxfile = ET.Element(
        "mxfile",
        host="Electron",
        agent=agent_name,
        version="24.0.0",
        type="device",
    )
    for page in pages or (build_end_to_end_page(), build_runtime_detail_page()):
        mxfile.append(page.to_xml())
    tree = ET.ElementTree(mxfile)
    ET.indent(tree, space="  ")
    return tree


def write_drawio(pages: list[DrawioPage] | tuple[DrawioPage, ...], out_path: Path, agent_name: str) -> Path:
    resolved = out_path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    tree = build_drawio(pages, agent_name=agent_name)
    tree.write(resolved, encoding="utf-8", xml_declaration=True)
    print(f"Generated {resolved}")
    return resolved


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate documents/architecture.drawio from the codebase structure.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"Output .drawio path (default: {DEFAULT_OUT})")
    args = parser.parse_args()
    write_drawio((build_end_to_end_page(), build_runtime_detail_page()), args.out, "generate_architecture_drawio.py")


if __name__ == "__main__":
    main()
