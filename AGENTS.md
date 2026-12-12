# AGENTS.md: guide for coding agents

This file is for coding agents (Claude Code, Codex, Cursor…) and for anyone joining the project. `CLAUDE.md` imports it: edit **only this file**.

## The project

A **data agent for Formula 1 teams**. It answers natural-language questions with **objective, verifiable** information about the **technical upgrades** each team declared in the **2024, 2025 and 2026** seasons. We only have data for these three seasons: a question outside that range must be declared out of scope, never answered with an invented value.

The data source is the FIA **Car Presentation Submissions** documents: at every Grand Prix, teams declare the updated components and the reason (performance, circuit specific, reliability…).

### The original brief and how we adapt it

> Build a data agent that allows users to query business data in natural language and generate analyses, key performance indicators (KPIs), and insights. Use a defined dataset and document the meaning of its fields and business metrics.
> Focus and evaluation. Evaluate the agent on questions with verified queries and answers. Assess numerical correctness, interpretation of ambiguous requests, and the traceability of results to the underlying data. Compare approaches such as direct query generation and a workflow with explicit validation steps.

| Brief | In our domain |
| --- | --- |
| Business data | Dataset of F1 upgrades 2024–2026, extracted from the FIA PDFs |
| KPIs and insights | Upgrades per team, per Grand Prix, per component, per reason; development pace through the season |
| Verified questions | `web/src/data/queries.json`, field `expected` (gold answer, SQL, minimum steps, sources) |
| Numerical correctness | `executionAccuracy` metric |
| Ambiguous requests | Queries in the `ambiguous` category (e.g. "Which team is the most active?"): the agent must state its interpretation |
| Traceability | Every answer carries `sources` (FIA document, path, page) |
| Direct query vs validation | The agent answers directly (ReAct loop); validation happens **only once the answer is written**: a judge model scores it with RAGAS and a rubric (`POST /evaluate`). The in-loop Solver/Validator approach was removed |

We compare several LLMs on **end-to-end latency, token usage, execution accuracy, step efficiency**, the **agent loop** (loop count, tool calls, repeated calls), **RAGAS** scores and an **LLM judge**.

## Repository layout

```text
├── AGENTS.md                 # this guide (CLAUDE.md imports it)
├── CLAUDE.md                 # just "@AGENTS.md"
├── README.md                 # course README (template, to be completed)
├── documents/
│   ├── ai-usage-diary.md     # AI-use diary, a course deliverable: keep it updated
│   └── tool-improvements.md  # log of tool improvements, grouped by git tag (improvement-N)
├── .env.example             # template of .env (API keys, backend URL); .env is git-ignored
├── agent/                    # Python backend: FastAPI + LangChain/LangGraph agent, see "The agent backend"
├── data-elaboration/         # run exports (runs/, campaign/, archive/), charts (results/) and plot scripts (scripts/)
├── runs/plan.json            # run combinations for web/scripts/campaign.ts (see "Run campaign")
├── scripts/
│   ├── download-sources/     # Python + Playwright scraper for the FIA PDFs (see its README.md)
│   └── convert-to-json/      # PDF to JSON extractor (see its README.md)
├── sources/
│   ├── pdf/<year>/           # PDFs downloaded by the scraper, ignored by git
│   └── json/<year>/          # JSON extracted from the PDFs
├── web/                      # evaluation dashboard (STEP 0), see below
├── .claude/skills/hallmark   # design skill (symlink to .agents/skills/hallmark)
├── .hallmark/                # Hallmark build log
└── skills-lock.json
```

Downloaded PDFs are named `YYYY-MM-DD-RR - <Grand Prix> - Doc N - Car Presentation Submissions.pdf`, inside `sources/pdf/<season>/`.

## Roadmap

- **STEP 0 (`Diubii/website`, merged)**: "Automatically take a set of prompts, submit them to the agent and save the output somewhere." The dashboard in `web/` runs the preset queries (one at a time or all as a batch), shows reasoning and answer, saves the outputs in `localStorage` and exports them as JSON. The agent was a **mock**.
- **Model branch (`Diubii/models`)**: real models behind a Python backend (`agent/`), remote (Gemini API) and local (Ollama), each tagged with a Remote/Local badge in the model picker. The mock stays as fallback when `VITE_AGENT_URL` is empty.
- **Dataset** (to do): extract the PDFs into a documented table (fields and their meaning), add verified answers to `queries.json`.
- **Charts** (to do): one view per metric comparing the models. The data is already shaped for it, see "Metrics".

### Still out of scope

- Model comparison charts.
- A real execution-accuracy evaluator (today there is a provisional text match).
- Server-side saving to disk: outputs live in the browser and in the JSON export.

## The dashboard (`web/`)

### Stack

- **SolidJS** 1.9 + **Vite** 8 + **TypeScript** 6 (not 7: typescript-eslint does not support TS 7 yet)
- **Kobalte** (`@kobalte/core`) for accessible components: Select, RadioGroup, TextField, Collapsible, AlertDialog
- **TanStack Query** (`@tanstack/solid-query`): `useQuery` for the model list, `useMutation` for every run
- **Tailwind CSS v4** (`@tailwindcss/vite` plugin, no `tailwind.config`: tokens live in CSS)
- **ESLint** 10 flat config + `typescript-eslint` + `eslint-plugin-solid`
- Package manager: **Bun** (`bun.lock` is the lockfile; do not use npm, pnpm or yarn in `web/`)

There is no TanStack Router yet: there is a single screen. Model, judge model, data source, web search, race data, switched-off tools and evaluation live in the query string (`?model=…&judge=…&source=json&web=on&race=on&off=read_event&eval=off&suite=judge`, see `src/lib/settings.ts`). When the charts page arrives, add `@tanstack/solid-router` and move these into the route's typed search params.

### Commands

All from `web/`:

```bash
bun install        # dependencies
bun run dev        # dev server on http://localhost:5173
bun run build      # tsc -b + vite build into web/dist
bun run lint       # eslint
bun run typecheck  # tsc -b only
bun run preview    # serve the build
```

Before finishing any work in `web/`, run `bun run lint` and `bun run build`: both must pass with no errors.

### Layout

```text
┌──────────────────────────────────────────────────────────────┐
│ F1 UPGRADE AGENT          [Import JSON] [Export JSON] [Clear] │  AppHeader
├══════════════════════════════════════════════════════════════┤  4px ink bar
│ Model (Select)    ││ METRICS [Run|Agent loop|RAGAS|Judge] tabs │  MetricsStrip
│ Web search        │├──────────────────────────────────────────┤
│ Evaluate, Judge   ││ OUTPUT                                    │
│ Preset queries    ││ 01  question                              │
│ [Run all]         ││     ▸ Reasoning, N steps (collapsed)      │
│ 01 …              ││     Answer, Sources, Evaluation, metrics  │
│ 02 …              │├──────────────────────────────────────────┤
│                   ││ [Ask the agent…               ] [Send]    │  ChatComposer
└───────────────────┴┴─────────────────────────────────────────┘
   ConfigPanel      ↑ draggable divider         OutputPanel
```

- **Divider** (`ResizableSplit`): drag it with mouse or touch; with the keyboard use the arrows (Shift for big steps), Home and End; double-click resets to 400px. Minimums: 300px left, 420px right. The width is kept in `localStorage` (`f1-agent.split.left`). Below 60rem the panels stack and the divider goes away.
- **Output panel, chat style**: the metrics strip sits at the top of the output panel and never scrolls; the run record scrolls under it and follows new answers while you are at the bottom; the free query box (`ChatComposer`) is pinned at the bottom. Enter sends, Shift+Enter adds a new line. Each output row repeats its own metrics in small type, so no value is lost during a batch.
- **Supervised score**: assign or clear a manual score from 0 to 10 on any completed answer. The Output filter shows unscored answers or applies an inclusive score threshold. The score is kept in `metrics.supervisedScore` in browser storage and JSON exports, including when a run is evaluated again.
- **Exported metric means** use finite values from successful runs across all models. For each metric, `metricSummary.means` averages the values after dropping the bottom and top 5% (round down to whole observations per tail). `metricSummary.untrimmedMeans` averages all finite values for the same metric. Both fields use `null` for a metric with no values.
- Every region that loads data has its states: **loading** (skeleton), **empty** (what will appear and the button that fills it), **error** (message + Retry), **full**.

### File map

| File | Role |
| --- | --- |
| `src/agent/types.ts` | **The contract** `AgentClient` and the request and response types |
| `src/agent/index.ts` | The single place that picks the implementation (the mock today) |
| `src/agent/mockClient.ts` | Fake agent: simulated latency, placeholder steps, no invented F1 data. Put `[error]` in the query text to simulate an error |
| `src/data/queries.json` | Preset queries (schema in `queries.schema.json`) |
| `src/data/queries.test.json` | Tool tests: one verified query per agent tool, with its `tool` (same schema) |
| `src/data/queries.ts` | Loads and validates `queries.json` and `queries.test.json` (`TEST_QUERIES`) |
| `src/lib/toolTests.ts` | Settings a tool test needs (`settingsForTool`) and the outcome of its latest run (`toolTestResult`) |
| `src/agent/httpClient.ts` | Real client: calls the Python backend at `VITE_AGENT_URL` |
| `src/data/models.json` | Mock model list (the real list is `agent/models.json`) |
| `src/metrics/definitions.ts` | **Metric registry** (`METRICS`) |
| `src/metrics/evaluate.ts` | Computes the metrics of one run (`computeMetrics`) |
| `src/metrics/aggregate.ts` | Per-metric, per-model series, ready for charts |
| `src/store/runs.ts` | Run history (Solid store + `localStorage`), JSON export |
| `src/store/live.ts` | What a running run has streamed so far (in memory only, never saved), shown by `LiveRun` |
| `src/lib/runner.ts` | `useRunner`: single and batch runs through `useMutation`, then the post-hoc evaluation; abort |
| `src/lib/settings.ts` | Model, judge, web search and evaluation toggle in the query string |
| `src/components/*` | UI: `AppHeader`, `ConfigPanel`, `OutputPanel` (holds `MetricsStrip`, the `RunEntry` list and `ChatComposer`), `ResizableSplit`, `icons` |
| `src/styles/tokens.css`, `base.css` | Generated by Hallmark (Manifesto theme). Do not edit by hand |
| `src/styles/app.css` | Hallmark stamp, token→Tailwind bridge, `.btn`, `.field`, `.label`, `.panel-head` classes |

## Preset queries (`web/src/data/queries.json`)

```json
{
  "$schema": "./queries.schema.json",
  "version": 1,
  "queries": [
    {
      "id": "q08",
      "text": "Which team is the most active?",
      "category": "ambiguous",
      "seasons": [],
      "teams": [],
      "notes": "Deliberately ambiguous: …",
      "expected": null
    }
  ]
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Stable identifier (`[a-z0-9-]+`), unique. Links every output to its question: do not rename it once results are saved |
| `text` | yes | The question sent to the agent, as is |
| `category` | yes | `count`, `ranking`, `comparison`, `distribution`, `trend`, `kpi`, `ambiguous`, `traceability` |
| `seasons`, `teams` | no | Metadata to filter and analyse results |
| `notes` | no | Why the question is in the set; shown as a tooltip |
| `expected` | yes, may be `null` | Verified answer: `answer`, `sql`, `minSteps`, `sources`. Stays `null` until someone has checked it by hand against the PDFs |

**Never put an unverified value in `expected`.** Without `expected`, accuracy and step efficiency read `n/a`: that is the correct behaviour.

The order in the file is the batch order. `queries.ts` checks on load that `version` is 1 and that every `id` is present and unique.

### Tool tests (`web/src/data/queries.test.json`)

Same schema, plus `tool`: the agent tool the query exercises (a name from `GET /tools`). One query per tool, ids prefixed `t-` and never shared with `queries.json`. The OpenF1 answers come from the API (mostly the 2024 Italian GP race, session 9590), the others from `sources/json`. The **Tool tests** section of the configuration panel lists them with **Run all tool tests**. Each run uses `settingsForTool` to enable the target tool and its source settings. The `web_search` test also enables `read_web_page` so the model can open the PDF it finds, the math tests (`sum`, `avg`, `mul`, `div`) run on the JSON data source with its tools on, so the model has figures to work on, and the `mul` test also has `div`, since its percentage takes a division first. A real test requires its tools in the backend catalogue, including when a saved test is retried. A test **passes** when the run called the tool and the answer holds `expected.answer`. It passes **partly** when only one of the two holds. When you add a tool, add its test query.

### Tool improvements (`documents/tool-improvements.md`)

**Design tools the way a person asks**: arguments are what a person would say (a team name, a season and a Grand Prix), not internal keys or page numbers the model must look up first. A tool that needs an id another tool returns forces a chain of calls, and small models do not chain. Keep ids as an optional alternative. The same goes for descriptions: open with the question the tool answers ("Who finished where", "The fastest lap of a session"), say what it does not hold when a neighbour could be mistaken for it, and compute in the tool what a question asks (totals, best and worst position, the final stint) instead of leaving it to the model.

Every improvement to the tools, to how the agent uses them (system prompt, answer checks, model call settings) or to the tool tests gets a row in `documents/tool-improvements.md`: area, problem, how it was seen (which run or test), change, commit. New rows go under **Unreleased**.

**After each tool improvement is committed, ask the user** whether to tag that commit now or to keep accumulating for a later tag. Tags are annotated, named `improvement-N` (next free number, see `git tag -l "improvement-*"`), on the last commit of the group, and pushed to `origin`. When tagging, move the Unreleased rows under a new `## improvement-N (date)` heading (the tag itself names the commit), commit that change, and tag that commit so the log is part of what the tag marks.

## The agent interface

```ts
// web/src/agent/types.ts
interface AgentClient {
  listModels(): Promise<ModelInfo[]>;
  listTools(): Promise<ToolInfo[]>;   // GET /tools; [] for the mock
  run(request: AgentRequest): Promise<AgentResponse>;
}

interface AgentRequest {
  query: string;
  modelId: string;
  webSearch?: boolean;           // off by default: answers come only from the FIA PDFs
  raceData?: boolean;            // off by default: race data tools over the OpenF1 API
  dataSource?: "pdf" | "json";   // "pdf" by default: raw PDF text, or the JSON extracted from it
  disabledTools?: string[];      // tools switched off for this run (names from listTools())
  signal?: AbortSignal;          // must be honoured: the Stop button relies on it
  onEvent?: (e: AgentStreamEvent) => void;  // live events while the agent works (see "Streaming")
}

interface AgentResponse {
  reasoning: AgentStep[];        // { kind: "thought" | "query" | "result" | "validation", title, content }
  answer: string;
  sources: SourceRef[];          // { label, path?, page?, excerpt? }
  toolCalls?: ToolCall[];        // { name, args, output }: every tool call with its full output (cut at 20,000 chars)
  usage: { inputTokens: number | null; outputTokens: number | null };
  stepCount?: number;            // LLM + tool calls; falls back to reasoning.length
  loop?: LoopStats;              // { llmCalls, toolCalls, redundantToolCalls, stepLimitHit, retries? }
  contexts?: string[];           // full tool observations: what the evaluator checks the answer against
  raw?: unknown;                 // saved as-is in the export
}

// AgentClient.evaluate(request): scores a written answer (see "Post-hoc evaluation")
interface EvaluationRequest { question; answer; contexts; reference?; judgeModelId; suite?: "judge" | "full"; signal? }
interface EvaluationResponse {
  judgeModelId: string;
  suite?: "judge" | "full";   // what ran; missing means full
  metrics: { faithfulness, answerRelevancy, contextUtilization, factualCorrectness, judgeScore, judgePass };  // number | null
  judge: { criteria: { id, label, score /* 1-5 | null */, comment }[]; passed; feedback; score; usage } | null;
  errors: Record<string, string>;   // why a score is null
  latencyMs: number;
}
```

The UI measures **end-to-end latency** around `run()` (`src/lib/runner.ts`): the client must not measure it.

### Replacing the mock with a real model

Done on the model branch, see "The agent backend". The rules it follows, for any other client:

1. Never call an LLM from the browser with a plain-text key: go through the backend. Its URL is `VITE_AGENT_URL` in the `.env` at the repo root (Vite reads it through `envDir: ".."`).
2. `src/agent/index.ts` picks `createHttpAgentClient` when `VITE_AGENT_URL` is set, the mock otherwise.
3. `listModels()` returns the real models with `location` (`remote`, `local`, `simulated`) and `available`: the selector shows the badge and disables what cannot run, with the reason.
4. Map the provider's chain of thought onto `reasoning`, tokens onto `usage` (`null` when the provider does not expose them, never silently estimated) and the documents used onto `sources`.
5. Throw an error with a readable message: the UI shows it on the row, with Retry.

Components, store, metrics and export stay untouched.

## The agent backend (`agent/`)

Python, built like the course notebooks: LangChain chat models and a LangGraph `StateGraph` for the ReAct loop. RAGAS and a structured-output LLM judge evaluate the written answer.

| File | Role |
| --- | --- |
| `agent/models.json` | **The model list**: `id`, `label`, `provider` (`google` or `ollama`), `location` (`remote` or `local`), `model` (the provider's model name), `description`, optional `num_ctx` (Ollama context window, default 32768: Ollama's own default of 4096 silently cuts the prompt). and `num_predict` (Ollama output cap per model call, thinking included, default 65536: without it a small model stuck repeating itself can generate for many minutes; the cut reply is reported as incomplete). Add a model here and it appears in the picker |
| `f1agent/config.py` | Paths, loads the root `.env`, reads `models.json` |
| `f1agent/llms.py` | `ChatGoogleGenerativeAI` (remote) or `ChatOllama` (local); availability check for the picker. `show_thinking=True` (agent only, not the judge) returns the thinking separately: `include_thoughts` for Gemini, `reasoning=True` for Ollama models whose `/api/show` lists the `thinking` capability. A remote call that fails with a transient error (429, 5xx, high demand, rate limiting) is sent again after `RETRY_DELAY_S` (5 s), with no limit on attempts, until it succeeds or the user presses **Stop** (the server cancels the task, which ends the wait), for the agent and the judge alike (`retry_transient`, `is_transient`; the SDK's own retries are off). A streamed reply is retried only if no token has gone out yet; other errors surface at once. A 429 for a used-up **daily** quota (quota id `…PerDay…`) or a model with no quota on the key (`limit: 0`) is not retried (`is_quota_exhausted`): it fails at once with a `QuotaExhausted` message; the per-minute rate limit is still retried. Each retry is announced (`_Retries`, `_announce`): a `retry` event on the agent's stream, a `retry_listener` for the evaluation, then `recovered` when the provider answers. The log gets one line when a call is first refused and one when it goes through, named by `retry_label` (the agent model, or the judge and score), not one per attempt; instructor's own error log is muted |
| `f1agent/tools.py` | `get_tools(web_search, data_source, disabled)`. PDF tools: `list_documents(season, grand_prix)` and `read_document(path, team, page)` over `sources/pdf` (`team` returns that team's pages: each page is assigned to the last team heading before it, `_team_pages`); `web_search(query)` and `read_web_page(url, team, page)` only when the run has web search on |
| `f1agent/json_tools.py` | JSON tools over `sources/json` (schema in `scripts/convert-to-json/README.md`): `list_events`, `query_updates(season, team, grand_prix, reason_category, component, group_by)` for a total and an optional breakdown, and `read_event(season, grand_prix, team, path)` for declaration details. Aggregates use the FIA collection label in the model context. PDF paths and pages are passed to the dashboard as `sources` |
| `f1agent/math_tools.py` | Math tools, always on whatever the data source (group `math`): `sum(numbers)`, `avg(numbers)` and `mul(numbers)` add, average and multiply a list of numbers, `div(dividend, divisor)` divides two, and all show the working, so the agent never computes by hand. The system prompt tells it so (`_math_rule` in `graph.py`) |
| `f1agent/openf1_tools.py` | Race data tools over the [OpenF1 API](https://openf1.org/docs/), grouped in `OPENF1_CATEGORIES`: Sessions (`find_sessions`, `session_drivers`), Results (`session_result`, `starting_grid`, `championship_standings`), Timing (`lap_times`, `supertimes`, `position_changes`, `overtakes`), Strategy (`pit_stops`, `tyre_stints`), Conditions (`weather`, `race_control`). Every tool but `find_sessions` takes the session the way a person names it, `season`, `grand_prix` and `session_name` (default `Race`), or a `session_key` (`_resolve_session`: an ambiguous Grand Prix, a missing session or a season out of scope is answered with a message, a cancelled and rescheduled race resolves to the one that ran). `supertimes(season, grand_prix, sessions)` takes a whole race weekend instead of one session: each team’s best lap of the weekend as a percentage of the fastest lap overall (100% = fastest), over every session (`weekend`, the usual definition) or only qualifying, sprint and race (`competitive`). Each returns the API URL it read as its source. A shared throttle keeps to OpenF1’s free limits (3 requests/s, 30/min), retries when throttled and caches every response |
| `f1agent/graph.py` | The ReAct agent. Maps messages to `reasoning`, `sources`, `usage`, `stepCount`, `loop`, `contexts` |
| `f1agent/evaluation.py` | Post-hoc evaluation: RAGAS metrics (`ragas.metrics.collections`) and the LLM judge rubric, with the judge model the user picked; `suite="judge"` runs the judge alone |
| `f1agent/server.py` | FastAPI: `GET /models`, `GET /tools`, `POST /run`, `POST /run/stream` (NDJSON events), `POST /evaluate` (NDJSON: retry events, then the result); cancels the work when the browser aborts (Stop) |

Environment (`.env` at the repo root, template in `.env.example`): `GOOGLE_API_KEY` for remote Gemini models; local Ollama models need no key, only `OLLAMA_BASE_URL`; `GOOGLE_EMBED_MODEL` / `OLLAMA_EMBED_MODEL` for RAGAS answer relevancy (defaults `gemini-embedding-001` / `nomic-embed-text`); `VITE_AGENT_URL` for the dashboard; `AGENT_CORS_ORIGINS`.

```bash
cd agent
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn f1agent.server:app --port 8000 --reload
# local models: ollama serve, then ollama pull gemma4:e4b
```

To start backend and dashboard together, from the repo root: `./dev.sh` on macOS/Linux, `.\dev.ps1` on Windows (PowerShell). Ctrl+C stops both; `AGENT_PORT` changes the backend port.

**Data source** is a selector in the configuration panel: `PDF documents` (default) gives the agent the PDF tools, `Extracted JSON` the JSON tools. The system prompt changes with it; the judge does not. Each run records `dataSource` (missing means `pdf`), so the two can be compared on the same questions and models.

**Tools** is a list of checkboxes in the configuration panel, one per tool of the current set (data source, plus web tools when web search is on). A tool switched off is removed from the agent and is never named to the model: the system prompt's tool rules are assembled from the tools the run has (`_tools_rule`, `_missing_rule` in `graph.py`), and tool docstrings and error messages never mention other tools. Keep it that way when adding a tool. The dashboard reads the list from `GET /tools` (`tool_catalogue()` in `tools.py`: name, label, first paragraph of the docstring, group `pdf`/`json`/`web`/`math`/`openf1`, and a `category` for the math tools (`Math tools`) and the race data tools, shown as one collapsible heading each with a checkbox for the whole category), so a new tool shows up with no change in `web/`; the backend rejects unknown names with 422. The choice is in the query string (`?off=read_event,web_search`) and each run records `disabledTools` (missing means none).

**Web search** is a toggle in the configuration panel, off by default. Off: the agent gets only the PDF tools. On: it also gets `web_search`, the system prompt allows it only for what the PDFs lack, web pages appear in `sources` with their `url`, and the judge accepts web figures only if the answer says so and cites the URL. Each run records `webSearch`, so runs with and without web can be compared.

**Race data** is a toggle in the configuration panel, off by default (`?race=on`). On: the agent also gets the OpenF1 tools, for what happened on track in 2024–2026 (results, standings, lap times, overtakes, pit stops, tyres, weather, race control). The FIA documents stay the only source for upgrades. The system prompt gets one sentence per race data tool the run has (`_race_rule` in `graph.py`), each OpenF1 call is a source with its `url`, and each run records `raceData` (missing means off). OpenF1 needs no key; without an account it serves only historical data, which is all the agent needs. Some endpoints have no data for every session (`championship_*` for older races): the tool says so instead of failing. OpenF1 files the starting grid under the qualifying session, so `starting_grid` given a race or sprint falls back to the Qualifying or Sprint Qualifying of the same meeting.

### Streaming

The dashboard calls `POST /run/stream` (`stream_agent` in `graph.py`): one JSON object per line, as the agent works.

| Event | Meaning |
| --- | --- |
| `thinking` / `text` | A piece of the model's thinking or reply, token by token |
| `turn_end` | One model call finished: its full `text` and `thinking` (authoritative, also for providers that do not stream) and the `toolCalls` it asked for. A turn with no tool calls is the answer |
| `tool_result` | A tool's output, cut at 4,000 characters (the full output is in `toolCalls` of the final response) |
| `done` | The complete `AgentResponse`, the same `POST /run` returns (`run_agent` reads the same stream) |
| `retry` | The provider refused a model call (busy, rate limited): `attempt`, `delaySeconds`, `reason`. The same prompt goes again after the pause, as many times as needed |
| `error` | The run failed after the stream started (the status is already 200) |

`httpClient.run` forwards each event to `request.onEvent` and resolves with `done`. The runner puts the events in `store/live.ts` and `LiveRun` shows them in place of the skeleton: thinking as it is written, each tool call with its output, the reply, and what the agent is doing with the elapsed seconds. While a model call the provider refused waits, the status line reads "Provider is busy, retrying in 5", 4, 3, 2, 1, then "retrying…" until the model answers (`BusyCountdown`; the error is its tooltip). Every running row has a **Stop** button (next to the status line, and in the evaluation while it is judged): retries have no limit, so it is the way out. It aborts the shared controller (`runner.cancel`), so during a batch it stops the batch too. When the run ends the saved record replaces it: each refused model call is one `validation` step titled "Provider busy: retried N times" in `reasoning`, at the point it happened, with the last error, `loop.retries` counts them and the row header says "provider busy, retried N times" (retries add their wait to the E2E latency). The model's thinking is also saved as `thought` steps titled "Thinking" in `reasoning`. Latency is still measured around `run()`, so streaming does not change it. Stop aborts the fetch; Starlette then cancels the generator and the model call. The mock streams simulated events too.

What you see depends on the model: local thinking models (Qwen3.5) stream their thinking; Gemini returns thought summaries only when it produces them (Flash Lite at its default thinking level usually does not), so for it you see tool calls and the reply.

A reply the provider cut at the token limit (`done_reason`/`finish_reason` = `length`) gets a warning step in `reasoning` and is marked incomplete in the answer; an empty final reply is reported as "No answer", never shown blank. A final reply that is a tool call written as JSON text (`TEXT_TOOL_CALL` in `graph.py`, a habit of small local models) is reported as "No answer" too, with the reply quoted: that call never ran.

`read_document` and `read_web_page` extract each PDF page in pypdf's layout mode, so the columns of the submission tables stay apart (plain extraction runs the cells of a row together and models quote the wrong column); when layout mode loses text (rotated text, most cover pages) the plain text is used. Help for small models in the tools: a page read with `read_document` or `read_web_page` ends with a short index of the document's other pages, and a path that does not exist (`read_document`, `read_event`) gets the closest existing paths (`did_you_mean` in `tools.py`). Every OpenF1 tool writes its API URL in its output (`Source: …`), so the model cites the real URL.

After a tool batch, the prompt appends the original question reminder to a copy of the last tool result. The saved conversation keeps the original query and tool results. The graph skips requests for the same tool and validated arguments within a run, including duplicates in a single batch. One batch made only of duplicates is tolerated: the model sees the skip notices and keeps its tools. After two such batches in a row the model is called with tools disabled and asked to answer. If it still asks for a tool, any text it wrote is kept as the answer; with no text, the calls go through as usual (new ones run, repeats are skipped again) and the step limit ends the loop, so the run never ends in a blanket "No answer".

`stepCount` counts LLM calls plus tool requests sent for execution. Skipped duplicates are reported in `loop.redundantToolCalls` and excluded from the evaluation contexts. Token usage is the sum reported by the provider over every call. If any call does not report it, both counts are `null`.

## Post-hoc evaluation (RAGAS + LLM judge)

Validation happens **only once the answer is written**: the agent never sees the judge and never retries. With **Evaluate answers** on (default, `?eval=off` turns it off), after each run the dashboard calls `POST /evaluate` with the question, the answer, the run's `contexts` and, for preset queries with one, `expected.answer` as reference. In a batch each answer is judged before the next query runs. Rows not evaluated (or evaluated with another judge) have an **Evaluate** / **Evaluate again** button.

- **Evaluation suite**: a two-way choice under the toggle, **RAGAS + LLM judge** (default, `full`) or **LLM judge** alone (`judge`, `?suite=judge`, request field `suite`). The judge alone is one model call per answer and needs no embedding model; its RAGAS scores are `null` with no entry in `errors`, so they read `n/a` and stay out of the means. The suite is read when each evaluation starts and saved as `evaluation.suite` (missing means `full`); the row says which ran.
- **Judge model**: its own picker in the configuration panel, independent of the agent's model (default: the first available remote model). Each run records `evaluation.judgeModelId`, so comparisons stay fair: compare models under the same judge.
- **RAGAS** (0.4, `ragas.metrics.collections`, through instructor): Gemini via the `google-genai` client, Ollama via its OpenAI-compatible `/v1` API. Answer relevancy also needs an embedding model from the same provider.
- **LLM judge**: one structured-output call (`JudgeVerdict` in `evaluation.py`) scoring groundedness, completeness, scope, interpretation, citation and correctness from 1 to 5 (`null` when a criterion does not apply), plus pass/fail and feedback. The rubric is shown under each answer. On a local model the judge's output cap is `LOCAL_JUDGE_MAX_TOKENS` (16,384, thinking included): a small thinking model can otherwise think until the context is full and write no JSON. A local judge also answers with `LocalJudgeVerdict`, the same rubric with each comment capped at 300 characters and the feedback at 600 (`maxLength`, which Ollama's grammar enforces), so it cannot repeat itself inside a string until the cap. When a local thinking model's reply gives no verdict (cut at the cap, empty, or JSON that does not fit the rubric), the judge is asked once more with thinking off; the verdict then carries a `note` saying so, shown under it, and its `usage` adds up both calls. The error in `errors.judge` says why a reply gave no verdict.
- A judge or RAGAS call that fails because the remote provider is busy or rate limiting is retried after 5 seconds (`retry_transient` in `llms.py`), like the agent's model calls. `POST /evaluate` streams NDJSON ( `retry` and `recovered` events with the score's `metric`, then `done` with the EvaluationResponse, or `error`), so while a score waits the running evaluation reads "Provider is busy, retrying in N" in place of "… is judging the answer". The response lists the retries in `retries`; once done the row shows a single line under the evaluation: how many, for which scores, and the last error.
- Every score is computed on its own: a failure leaves only that score `null`, with the reason in `errors` (shown on the row as "… not scored: …").
- The evaluation runs outside the measured latency and its tokens are not added to the run's tokens.

## Evaluation metrics

| id | Name | Unit | Better | Origin | Meaning |
| --- | --- | --- | --- | --- | --- |
| `e2eLatencyMs` | E2E latency | ms | lower | measured by the UI | From sending the query to the complete answer |
| `inputTokens` | Input tokens | tokens | lower | reported by the provider | Prompt: instructions, schema, question, context |
| `outputTokens` | Output tokens | tokens | lower | reported by the provider | Generated tokens, reasoning included |
| `steps` | Steps | count | lower | reported by the provider | Model and tool calls |
| `stepEfficiency` | Step efficiency | 0–1 | higher | evaluated | `min(1, expected.minSteps / steps)`; `n/a` without `minSteps` |
| `executionAccuracy` | Execution accuracy | 0–1 | higher | evaluated | 1 when the answer matches `expected.answer`, otherwise 0. The mean is the share of correct answers |
| `loops` | Loop count | count | lower | reported | Iterations of the ReAct loop (one model call each) |
| `toolCalls` | Tool calls | count | lower | reported | Tools called by the agent |
| `redundantToolCalls` | Repeated calls | count | lower | reported | Duplicate tool requests skipped within the run |
| `faithfulness` | Faithfulness | 0–1 | higher | judged | RAGAS: share of the answer's claims supported by the tool observations |
| `answerRelevancy` | Answer relevancy | 0–1 | higher | judged | RAGAS: how directly the answer addresses the question (embeddings) |
| `contextUtilization` | Context utilization | 0–1 | higher | judged | RAGAS: how useful the retrieved observations were for the answer |
| `factualCorrectness` | Factual correctness | 0–1 | higher | judged | RAGAS: claim F1 against `expected.answer`; `n/a` without it |
| `judgeScore` | Judge score | 0–1 | higher | judged | LLM judge rubric, mean of the 1–5 criteria rescaled to 0–1 |
| `judgePass` | Judge pass | 0–1 | higher | judged | 1 when the judge accepts the answer; the mean is the pass rate |

Each metric belongs to a `group` (`run`, `loop`, `ragas`, `judge`): the metrics strip shows one group per tab and each output row lists them by group.

`isCorrect()` in `src/metrics/evaluate.ts` is **provisional**: it checks that the answer contains the expected value. The final evaluator will compare the query result with the verified SQL's result, with numeric tolerances; the signature stays the same.

### Adding a metric

1. Add the id to `METRIC_IDS` in `src/metrics/definitions.ts`.
2. Add the definition to `METRICS` (`group`, label, description, unit, `better`, `origin`, `format`).
3. Compute it in `computeMetrics`, or in `evaluationMetrics` if the judge produces it (`src/metrics/evaluate.ts`).

The metrics strip, the output rows and the export show it with no other change. Never hard-code metrics in components.

### Ready for charts

`seriesByMetric(runs, metricId)` in `src/metrics/aggregate.ts` returns one series per model (`{ modelId, modelLabel, points: [{ runId, queryId, at, value }], runs, mean }`): one metric, one chart, one series per model. `better` in `METRICS` tells which way to read the axis. For the charts page, also read the `dataviz` skill if it is available.

## Saving and export

- Each run is a `RunRecord` (`src/store/runs.ts`): `id`, `batchId` (shared by the runs of one batch), `queryId` (`null` for free queries), `query`, `modelId`, `modelLabel`, `webSearch` (optional, missing means off), `raceData` (optional, missing means off), `dataSource` (optional, missing means `pdf`), `disabledTools` (optional, missing means none), `startedAt`, `finishedAt`, `status` (`running`/`ok`/`error`), `reasoning`, `answer`, `sources`, `toolCalls` (optional), `metrics`, `error`, `loop`, `contexts`, `evaluation` (`{ status, judgeModelId, judgeModelLabel, suite, startedAt, finishedAt, result, error }`), `raw`. `approach` exists only on runs saved before the in-loop validator was removed. An evaluation left `running` when the page closed is dropped on load.
- The history lives in `localStorage` under the key `f1-agent.runs.v1`. Runs left `running` (page closed mid-run) are dropped on load.
- **Export JSON** downloads `<querySet>_imp<N>_<tools>_<model>.json` (`exportFileName` in `src/lib/exportName.ts`): `querySet` is `standard`, `analytic` or `test` when every run comes from `queries.json`, `queriesAnalythic.json` or `queries.test.json`, else `mixed`; `N` is the latest `## improvement-N` heading of `documents/tool-improvements.md`, read at build time; `tools` is `pdf`, `json`, `web` joined by `-` for what the runs could use, `alltools` with race data on or all three used, `custom` when a run switched off part of a tool group; `model` is the agent model id (several joined by `+`). `data-elaboration/scripts/naming.py` parses the same name for `PlotsImprovements.py`, and a `-run<K>` suffix marks repeated runs. The file holds:

  ```json
  { "schema": "f1-agent-runs/v1", "exportedAt": "…", "metricDefinitions": [ … ], "runs": [ … ] }
  ```

  If you change the shape of `RunRecord` in an incompatible way, bump the version of both the `localStorage` key and `schema`.
- **Import JSON** (header) reads a file written by Export JSON and **replaces** the whole history (`parseExport` and `replaceRuns` in `src/store/runs.ts`). The file must have `schema` equal to `EXPORT_SCHEMA` and a `runs` list whose rows have the fields of a `RunRecord` and unique ids; otherwise a dialog says why and the history is left as it is. Runs saved as `running` are dropped, as on load. When the browser already holds runs, a dialog warns that they will be deleted and offers **Export first** before **Replace history**. Disabled while a run is in progress.

## Run campaign (`runs/plan.json`, `web/scripts/campaign.ts`)

The run combinations to compare live in `runs/plan.json`, one entry per run: `id` (prefix of the output file), `owner`, `model`, `improvement` (1 to 3 are the tags `improvement-N`; 4 is the `mainRef` branch, `main`, not the tag), `querySet` (a file of `web/src/data`), `dataSource`, `web`, `race`, `tools` (the tool groups left on: every other tool is switched off), `evaluation` (`toolTest`: no judge, the tool test outcome; `judge`: LLM judge alone; `full`: RAGAS + LLM judge) and `status` (`todo`, `done`, `skip`). The plan's `judge` scores every run. Llama models never get the math tools, whatever the plan says, and skip the math tool tests.

```bash
cd web
bun scripts/campaign.ts --who Alessandro --dry-run   # what would run, in order
bun scripts/campaign.ts --who Alessandro             # the todo runs of one owner
bun scripts/campaign.ts --only 15 --limit 2          # one run, first 2 queries (status ignored)
```

The script reads the plan and every query file first, then, one improvement at a time (oldest first, main last): `git checkout` of the tag, uvicorn started from it on port 8765 (`--port`), the agent phase; then `git checkout main`, the backend restarted, the evaluation phase with the judge of main. Older tags lack some tools (no math tools before improvement-3) and query files (`queriesAnalythic.json`): the questions come from the files read at the start, and the switched-off tools are worked out from each backend's `GET /tools`. At the end, on Ctrl+C or on error it stops the backend and checks out the branch it started on. The tracked files must be committed (a checkout refuses local changes) and nothing else may listen on the port.

Output: one Export JSON per run in `data-elaboration/campaign/` (git-ignored), `<id>_<set>_imp<N>_<tools>_<model>.json`, written after every query, with backend logs in `logs/`. Run the same command to resume: answered queries are kept, errored queries and failed evaluations are tried again. `web/scripts/batch.ts` runs one query set against a backend already running (`--help`), with no checkout. Both scripts share `web/scripts/lib/agentRun.ts`, which does what `src/lib/runner.ts` does for one query, and the pure modules `src/lib/exportNameParts.ts`, `src/lib/toolSettings.ts` and `src/store/exportPayload.ts`, so their files match the dashboard's export.

## Theme and components: Hallmark, Manifesto theme

The UI follows the **Hallmark** skill (`.claude/skills/hallmark`) with the **Manifesto** theme, in *app screen* mode. For a major design change invoke the skill (`/hallmark`); small changes follow the rules below.

- **Tokens, never literal values.** Colours and fonts come from `tokens.css` (generated with `node .claude/skills/hallmark/scripts/theme.mjs scaffold manifesto --scope app --dir web/src/styles`). `app.css` exposes them to Tailwind via `@theme inline`: use `bg-paper`, `bg-paper-2`, `bg-paper-3`, `text-ink`, `text-ink-2`, `text-muted`, `border-rule`, `bg-accent`, `text-accent-text`, `text-error`, `font-display`, `font-body`. Tailwind's default palette is switched off. No hex or `oklch()` in components.
- **Spacing**: Tailwind's scale (multiples of 4px) matches the `--space-*` tokens (`p-2` = 8px, `p-4` = 16px, `p-6` = 24px, `p-16` = 64px).
- **Palette**: warm near-black ground, warm off-white ink, **one red**. Red marks only the primary action, selection, focus and the "F1" in the wordmark: under 5% of the screen.
- **Type**: Anton (`font-display`) in capitals for the wordmark, panel heads (`.panel-head`) and the record numbering; Public Sans (`font-body`) for everything else. Values and figures in Public Sans with `tabular-nums`, never in Anton.
- **Labels**: body face, one step smaller, sentence case, no letter-spacing, no small caps.
- **Surfaces**: radius 0 everywhere, no shadows, no card inside a card. Sections are divided by 1px rules (`border-rule`); one 4px bar under the header.
- **Buttons**: `.btn` + `.btn-primary` (solid red, **one per screen**: "Run all and save"), `.btn-secondary` (outline), `.btn-quiet` (text only). Always `type="button"` or `type="submit"`.
- **Fields**: `.field` (constant 1px border, inset focus ring).
- **States**: every control has hover, visible focus, active, disabled (`opacity: .55` + `cursor: not-allowed` + `disabled` attribute), loading and error.
- **Motion**: only `transform`, `opacity` or colours, durations `--dur-micro`/`--dur-short`. Never `transition: all`. `base.css` honours `prefers-reduced-motion`.
- **Copy**: no dashes as punctuation, typographic apostrophes (’) in UI text, no middle dots between metadata.
- **Kobalte**: unstyled components, styled with classes and `data-*` attributes (`data-expanded`, `data-checked`, `data-highlighted`, `data-disabled`). Watch out: `AlertDialog.CloseButton` forces `aria-label="Dismiss"`, so for buttons with visible text use a plain `<button>` and a controlled dialog (see `AppHeader.tsx`).
- **Solid**: do not destructure props; inside `<Show>{(x) => …}</Show>` return JSX, not a computed string, or the value will not update.

Before handing over visual changes:

```bash
node .claude/skills/hallmark/scripts/sloplint.mjs web/src web/index.html --genre editorial --scope app
```

It must report `0 FAIL`. The `--render` tier needs `puppeteer-core`, which is not installed.

## Conventions

- **Everything in English**: code, comments, UI copy, queries, documentation and commit messages.
- Commit messages follow **[Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)**: `<type>(<optional scope>): <description>`, imperative mood, lower case, no trailing full stop, subject under 72 characters.
  - Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`.
  - Scopes in use: `web`, `agent`, `metrics`, `data`, `scripts`, `docs`.
  - Breaking changes: `!` after the type/scope (`feat(agent)!: …`) and a `BREAKING CHANGE:` footer, e.g. when `RunRecord` or the export schema changes incompatibly.
  - Examples: `feat(web): add per-metric comparison chart`, `fix(metrics): handle null token usage`, `docs: document the dataset fields`.
- Small, focused commits; never commit `web/node_modules`, `web/dist`, `agent/.venv`, the PDFs in `sources/pdf/`, or `.env` (`.env.example` is committed and holds no secrets).
- Commits are signed (SSH): never bypass signing with `-c commit.gpgsign=false` or `--no-gpg-sign`.
- Update `documents/ai-usage-diary.md` whenever AI is used in a meaningful way: it is a course deliverable.
