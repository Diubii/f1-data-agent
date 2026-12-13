"""Generate a simplified, 3-slide diagrams.net (.drawio) presentation deck for the F1 Data Agent.

Produces `documents/architecture-slides.drawio` with three 16:9 (1600x900) tabs:
1. Slide 1 — Data Pipeline: how FIA documents are scraped, converted to structured JSON, and
   complemented by OpenF1 and Web sources (completely separated from the ReAct runtime).
2. Slide 2 — Agent & ReAct Loop: user configuration, FastAPI + LangGraph ReAct cycle across the
   24 tools, loop guards, and traceable answer output.
3. Slide 3 — Evaluation & Campaign: post-hoc RAGAS + LLM Judge scoring, gold/manual metrics, and
   cross-improvement thesis benchmarking.

Usage (from repository root):
    python results/scripts/generate_architecture_slides_drawio.py
"""

from __future__ import annotations

import argparse
from pathlib import Path

from generate_architecture_drawio import DrawioPage, box_html, mono, write_drawio

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_OUT = REPO_ROOT / "documents" / "architecture-slides.drawio"


def slide_html(title: str, subtitle: str = "", bullets: list[str] | None = None, title_color: str = "#0F172A") -> str:
    return box_html(
        title,
        subtitle,
        bullets,
        title_color,
        title_size=15,
        subtitle_size=12,
        body_size=13,
    )


def smono(text: str) -> str:
    return mono(text, size=12)


# ---------------------------------------------------------------------------
# Slide 1: Data Acquisition, Conversion & Sources
# ---------------------------------------------------------------------------


def build_slide_1_data() -> DrawioPage:
    page = DrawioPage("slide-1-data", "1. Data Pipeline", 1600, 900)
    page.add_banner(
        "1. How Data Is Acquired, Structured & Grounded",
        "Offline FIA Car Presentation Submissions pipeline (2024–2026) + optional live race and web sources",
    )

    grp_main = page.add_container(
        "1", 30, 114, 1540, 420,
        "Offline FIA Upgrades Pipeline (scripts/ → sources/)",
        "amber",
    )
    s1_fia = page.add_box(
        grp_main, 24, 54, 330, 334,
        slide_html(
            "1. FIA Documents Portal",
            "fia.com (2024–2026)",
            [
                "Official <b>Car Presentation Submissions</b> published at every Grand Prix.",
                "Includes 2024 Bahrain <i>Car Display Procedure</i> exception.",
                "Dynamic JS/AJAX portal blocked to standard HTTP clients.",
            ],
            "#92400E",
        ),
        theme="amber",
    )
    s1_dl = page.add_box(
        grp_main, 396, 54, 340, 334,
        slide_html(
            "2. Automated Scraper",
            "downloadSources.py (Playwright)",
            [
                "Headless Chromium navigates season & GP dropdowns.",
                f"Saves round-prefixed PDFs; {smono('--latest')} scans incrementally.",
                f"Output: <b>71 official PDFs</b> in {smono('sources/pdf/')} (24 in 2024, 24 in 2025, 23 in 2026).",
            ],
            "#92400E",
        ),
        theme="amber", accent=True,
    )
    s1_conv = page.add_box(
        grp_main, 778, 54, 360, 334,
        slide_html(
            "3. Table-Border Extractor",
            "convertToJson.py (pdfplumber)",
            [
                "Detects drawn table borders & merged cells (text alone scrambles columns).",
                f"Applies {smono('manual-entries.json')} for image-only tables & numbering fixes.",
                "0 warnings across all 71 documents.",
            ],
            "#92400E",
        ),
        theme="amber",
    )
    s1_json = page.add_box(
        grp_main, 1180, 54, 336, 334,
        slide_html(
            "4. Dual Agent Corpus",
            "sources/pdf/  &  sources/json/",
            [
                f"<b>71 structured JSONs</b> ({smono('f1-car-presentation/v1')}): canonical team IDs, components & {smono('reasonCategory')}.",
                f"Every JSON row keeps its source PDF {smono('path')} & {smono('pages[]')}.",
                "Agent can query raw PDFs or structured JSONs.",
            ],
            "#92400E",
        ),
        theme="amber", accent=True,
    )
    page.add_edge(s1_fia, s1_dl, "Playwright", color="#B45309", stroke_width=2.2, exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(s1_dl, s1_conv, "71 PDFs", color="#B45309", stroke_width=2.2, exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(s1_conv, s1_json, "71 JSONs", color="#B45309", stroke_width=2.2, exit_xy=(1, 0.5), entry_xy=(0, 0.5))

    # Bottom row: complementary sources & scope guard
    grp_extra = page.add_container(
        "1", 30, 560, 1540, 310,
        "Complementary Live Sources (Opt-in) & Scope Guarantees",
        "cyan",
    )
    s1_openf1 = page.add_box(
        grp_extra, 24, 52, 475, 234,
        slide_html(
            "OpenF1 REST API (Race Data)",
            "https://api.openf1.org/v1  [raceData=on]",
            [
                "Historical on-track data (2024–2026): results, grid, standings, lap times, supertimes, overtakes, pit stops, tyres, weather & race control.",
                "Upgrades still come strictly from FIA docs; OpenF1 URLs are cited as sources.",
            ],
            "#075985",
        ),
        theme="cyan",
    )
    s1_web = page.add_box(
        grp_extra, 532, 52, 475, 234,
        slide_html(
            "Web Search Fallback",
            "DuckDuckGo (ddgs) + HTTP PDF/HTML  [webSearch=on]",
            [
                "Used only when local FIA documents lack the answer.",
                "Prefers official FIA PDFs and team releases; cites every URL.",
                f"Auto-fixes {smono('fia.com')} spaces ({smono('+ → %20')}) when opening PDFs.",
            ],
            "#075985",
        ),
        theme="cyan",
    )
    s1_scope = page.add_box(
        grp_extra, 1040, 52, 476, 234,
        slide_html(
            "Scope & Traceability Rules",
            "Enforced in tools and prompt",
            [
                "<b>Seasons 2024–2026 only</b>: out-of-scope years are declared unavailable, never guessed.",
                "2024–2025: 10 teams; 2026: 11 teams (Audi replaces Sauber; Cadillac joins).",
                "No silent approximations: every figure links to a PDF page or URL.",
            ],
            "#9A3412",
        ),
        theme="orange", accent=True,
    )

    return page


# ---------------------------------------------------------------------------
# Slide 2: Agent Architecture & ReAct Loop
# ---------------------------------------------------------------------------


def build_slide_2_agent() -> DrawioPage:
    page = DrawioPage("slide-2-agent", "2. Agent & ReAct Loop", 1600, 900)
    page.add_banner(
        "2. Agent Runtime & LangGraph ReAct Architecture",
        "Dynamic tool binding (24 tools), iterative Reason–Act–Observe loop, resilience guards, and traceable responses",
    )

    # Left: User & Config
    grp_ui = page.add_container("1", 30, 114, 370, 756, "1. Query & Configuration", "slate")
    s2_cfg = page.add_box(
        grp_ui, 20, 52, 330, 320,
        slide_html(
            "Dashboard / CLI Runner",
            "SolidJS UI (web/)  |  FastAPI Backend",
            [
                "Pick <b>Agent Model</b>: 3 Remote Gemini or 4 Local Ollama (64k context).",
                f"Choose Data Source: {smono('PDF')} vs {smono('JSON')}.",
                "Toggle optional <b>Web Search</b>, <b>Race Data</b>, or disable individual tools.",
            ],
        ),
        theme="slate",
    )
    s2_stream = page.add_box(
        grp_ui, 20, 404, 330, 324,
        slide_html(
            "Live NDJSON Streaming",
            "POST /run/stream",
            [
                "Streams thinking, tool calls, tool outputs & retry countdowns in real time.",
                "Client measures end-to-end latency.",
                "<b>Stop</b> button aborts HTTP fetch and cancels LangGraph cleanly.",
            ],
        ),
        theme="slate", accent=True,
    )

    # Center: LangGraph ReAct Loop + Tools
    grp_react = page.add_container("1", 450, 114, 710, 756, "2. LangGraph ReAct Loop (agent/f1agent/graph.py)", "indigo")
    s2_reason = page.add_box(
        grp_react, 28, 52, 654, 184,
        slide_html(
            "Reason — agent Node (call_model)",
            "Dynamic system_prompt() + active tool schemas",
            [
                "Only enabled tools are exposed to the LLM (disabled tools stay unknown).",
                "Decides either to invoke one or more tools or to write the final answer.",
                f"Transient 429/5xx errors retry every {smono('5 s')} until Stop; daily quota fails fast.",
            ],
            "#312E81",
        ),
        theme="indigo", accent=True,
    )
    s2_act = page.add_box(
        grp_react, 28, 280, 654, 240,
        slide_html(
            "Act — tools Node (up to 24 tools in 5 groups)",
            "Parallel execution via LangGraph ToolNode",
            [
                f"<b>Upgrades</b>: {smono('pdf')} (2: list/read layout-mode) or {smono('json')} (3: events/query/read).",
                f"<b>Arithmetic</b>: {smono('math')} (4: sum, avg, mul, div — avoids mental math errors).",
                f"<b>Optional</b>: {smono('web')} (2: DuckDuckGo + page/PDF) & {smono('openf1')} (13 race tools).",
                "Tool errors become readable observations so the model can recover.",
            ],
            "#14532D",
        ),
        theme="green",
    )
    s2_obs = page.add_box(
        grp_react, 28, 562, 654, 166,
        slide_html(
            "Observe & Loop Guards",
            "Preventing infinite loops & drift",
            [
                f"Appends {smono('GOAL_REMINDER')} to the latest observation copy.",
                f"Skips duplicate tool calls; 2 duplicate-only batches force {smono('answer_only')} mode.",
                f"Hard budget cap at {smono('RECURSION_LIMIT = 200')} & JSON-in-text reply check.",
            ],
            "#9A3412",
        ),
        theme="orange",
    )
    page.add_edge(s2_reason, s2_act, "tool_calls", color="#3730A3", stroke_width=2.2, exit_xy=(0.35, 1), entry_xy=(0.35, 0))
    page.add_edge(s2_act, s2_obs, "ToolMessages", color="#15803D", stroke_width=2.2, exit_xy=(0.35, 1), entry_xy=(0.35, 0))
    page.add_edge(
        s2_obs,
        s2_reason,
        "next iteration",
        color="#3730A3",
        stroke_width=2.2,
        exit_xy=(1, 0.5),
        entry_xy=(1, 0.5),
        waypoints=[(1144, 759), (1144, 258)],
    )

    # Right: Output
    grp_out = page.add_container("1", 1210, 114, 360, 756, "3. Traceable Answer", "amber")
    s2_ans = page.add_box(
        grp_out, 20, 52, 320, 320,
        slide_html(
            "Final Answer & Sources",
            "AgentResponse",
            [
                "Concise English answer with figures first.",
                "Explicitly states chosen interpretation for ambiguous queries.",
                "Cites PDF paths & pages or OpenF1 / Web URLs.",
            ],
            "#92400E",
        ),
        theme="amber", accent=True,
    )
    s2_trace = page.add_box(
        grp_out, 20, 404, 320, 324,
        slide_html(
            "Telemetry & Contexts",
            "Captured for evaluation",
            [
                "Full reasoning trace (thinking, actions, observations).",
                "Token usage & loop stats (LLM calls, tool calls, repeated calls, retries).",
                "Retrieved tool contexts saved for post-hoc RAGAS & Judge.",
            ],
            "#92400E",
        ),
        theme="amber",
    )

    page.add_edge(s2_cfg, s2_reason, "query + tools", color="#0F172A", stroke_width=2.2, exit_xy=(1, 0.35), entry_xy=(0, 0.5), waypoints=[(425, 278), (425, 258)])
    page.add_edge(s2_reason, s2_ans, "final answer", color="#B45309", stroke_width=2.2, exit_xy=(1, 0.25), entry_xy=(0, 0.35), waypoints=[(1185, 212), (1185, 278)])
    page.add_edge(s2_ans, s2_trace, "", color="#B45309", exit_xy=(0.5, 1), entry_xy=(0.5, 0))
    page.add_edge(s2_reason, s2_stream, "NDJSON", color="#475569", dashed=True, bidirectional=True, exit_xy=(0, 0.8), entry_xy=(1, 0.35), waypoints=[(432, 313), (432, 631)])

    return page


# ---------------------------------------------------------------------------
# Slide 3: Post-Hoc Evaluation & Benchmarking Campaign
# ---------------------------------------------------------------------------


def build_slide_3_eval() -> DrawioPage:
    page = DrawioPage("slide-3-eval", "3. Evaluation & Campaign", 1600, 900)
    page.add_banner(
        "3. Post-Hoc Evaluation & Multi-Model Benchmarking",
        "Answer validation runs only after completion (outside agent latency/tokens), combining RAGAS, an LLM Judge, and gold/manual checks",
    )

    grp_eval = page.add_container(
        "1", 30, 114, 1540, 400,
        "Post-Hoc Evaluation Pipeline (POST /evaluate → evaluation.py)",
        "rose",
    )
    s3_in = page.add_box(
        grp_eval, 24, 52, 310, 316,
        slide_html(
            "1. Written Answer",
            "Triggered after run completes",
            [
                "Inputs: question, answer, retrieved tool contexts & optional gold reference.",
                "Runs with an independent <b>Judge Model</b>.",
                "Never alters or retries the agent run.",
            ],
            "#881337",
        ),
        theme="rose",
    )
    s3_ragas = page.add_box(
        grp_eval, 376, 52, 390, 316,
        slide_html(
            "2a. RAGAS 0.4 Metrics",
            "suite = 'full'",
            [
                "<b>Faithfulness</b>: claims backed by tool contexts.",
                "<b>Answer Relevancy</b>: alignment with question (via embeddings).",
                "<b>Context Utilization</b>: usefulness of retrieved evidence.",
                "<b>Factual Correctness</b>: F1 vs verified answer.",
            ],
            "#881337",
        ),
        theme="rose",
    )
    s3_judge = page.add_box(
        grp_eval, 808, 52, 390, 316,
        slide_html(
            "2b. LLM Judge Rubric",
            "Structured output (suite = 'judge' / 'full')",
            [
                "6 criteria (1–5): Groundedness, Completeness, Scope, Interpretation, Citation, Correctness.",
                "Produces normalized <b>Judge Score</b> (0–1) & binary <b>Judge Pass</b>.",
                "Local models use grammar caps & thinking-off fallback.",
            ],
            "#881337",
        ),
        theme="rose", accent=True,
    )
    s3_gold = page.add_box(
        grp_eval, 1240, 52, 276, 316,
        slide_html(
            "3. Gold & Human Checks",
            "16 metrics total",
            [
                "<b>Execution Accuracy</b> & <b>Step Efficiency</b> vs verified answers.",
                "<b>Supervised Score</b> (0–10) manual review in UI.",
                "Latency, tokens & loop counts.",
            ],
            "#0F172A",
        ),
        theme="slate", accent=True,
    )
    page.add_edge(s3_in, s3_ragas, "parallel", color="#BE123C", stroke_width=2.2, exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(s3_in, s3_judge, "parallel", color="#BE123C", stroke_width=2.2, exit_xy=(0.5, 1), entry_xy=(0.5, 1), waypoints=[(209, 496), (1033, 496)])
    page.add_edge(s3_ragas, s3_gold, "", color="#BE123C", stroke_width=2.0, exit_xy=(0.5, 0), entry_xy=(0.35, 0), waypoints=[(601, 154), (1366, 154)])
    page.add_edge(s3_judge, s3_gold, "merge scores", color="#BE123C", stroke_width=2.2, exit_xy=(1, 0.5), entry_xy=(0, 0.5))

    # Bottom row: Experimental Campaign & Thesis Charts
    grp_camp = page.add_container(
        "1", 30, 540, 1540, 330,
        "Reproducible Benchmarking Campaign & Thesis Analysis (web/scripts/ & results/)",
        "slate",
    )
    s3_sets = page.add_box(
        grp_camp, 24, 52, 475, 252,
        slide_html(
            "Benchmark Query Sets",
            "web/src/data/",
            [
                f"<b>Standard</b> ({smono('queries.json')}): 10 representative F1 upgrade queries.",
                f"<b>Analytic</b> ({smono('queries.analytic.json')}): 6 complex multi-source queries.",
                f"<b>Tool Tests</b> ({smono('queries.test.json')}): 24 isolated tests (1 per tool).",
            ],
        ),
        theme="slate",
    )
    s3_runner = page.add_box(
        grp_camp, 532, 52, 475, 252,
        slide_html(
            "Automated Campaign Runner",
            "web/scripts/campaign.ts + results/plan.json",
            [
                f"Compares <b>3 Gemini vs 4 Ollama</b> models across {smono('improvement-1..3')} & {smono('main')}.",
                "Checks out each git tag to run the agent, then evaluates all answers uniformly using the main judge.",
                "Saves resumable per-run JSON exports.",
            ],
        ),
        theme="slate", accent=True,
    )
    s3_charts = page.add_box(
        grp_camp, 1040, 52, 476, 252,
        slide_html(
            "Aggregation & Thesis Figures",
            "results/scripts/ → results/graphs/",
            [
                f"Parses exported JSONs ({smono('f1-agent-runs/v1')}) with trimmed & untrimmed means.",
                "Generates summary CSVs, threshold-alert plots, and 300 DPI PNG/PDF charts comparing accuracy, tools & improvements.",
            ],
        ),
        theme="slate",
    )
    page.add_edge(s3_sets, s3_runner, "plan.json", color="#334155", stroke_width=2.0, exit_xy=(1, 0.5), entry_xy=(0, 0.5))
    page.add_edge(s3_runner, s3_charts, "Export JSONs", color="#334155", stroke_width=2.0, exit_xy=(1, 0.5), entry_xy=(0, 0.5))

    return page


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate simplified 3-slide .drawio presentation diagrams.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"Output .drawio path (default: {DEFAULT_OUT})")
    args = parser.parse_args()
    pages = (build_slide_1_data(), build_slide_2_agent(), build_slide_3_eval())
    write_drawio(pages, args.out, "generate_architecture_slides_drawio.py")


if __name__ == "__main__":
    main()
