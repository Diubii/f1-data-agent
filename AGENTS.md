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
| Direct query vs validation | **Approach** selector in the dashboard: `direct` / `validated` |

We compare several LLMs on **end-to-end latency, token usage, execution accuracy, step efficiency**, and more metrics later.

## Repository layout

```text
├── AGENTS.md                 # this guide (CLAUDE.md imports it)
├── CLAUDE.md                 # just "@AGENTS.md"
├── README.md                 # course README (template, to be completed)
├── Documents/
│   └── AiUsageDiary.md       # AI-use diary, a course deliverable: keep it updated
├── .env.example             # template of .env (API keys, backend URL); .env is git-ignored
├── agent/                    # Python backend: FastAPI + LangChain/LangGraph agent, see "The agent backend"
├── Scripts/
│   └── DownloadCarPresentationSubmissions/   # Python + Playwright scraper for the FIA PDFs (see its Documentation.md)
├── Data/UpdateData/<year>/   # PDFs downloaded by the script, ignored by git
├── web/                      # evaluation dashboard (STEP 0), see below
├── .claude/skills/hallmark   # design skill (symlink to .agents/skills/hallmark)
├── .hallmark/                # Hallmark build log
└── skills-lock.json
```

Downloaded PDFs are named `YYYY-MM-DD-RR - <Grand Prix> - Doc N - Car Presentation Submissions.pdf`, inside `Data/UpdateData/<season>/`.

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

There is no TanStack Router yet: there is a single screen. Model, approach, data source and web search live in the query string (`?model=…&approach=validated&source=json&web=on`, see `src/lib/settings.ts`). When the charts page arrives, add `@tanstack/solid-router` and move these into the route's typed search params.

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
│ F1 UPGRADE AGENT                        [Export JSON] [Clear] │  AppHeader
├══════════════════════════════════════════════════════════════┤  4px ink bar
│ Model (Select)    ││ METRICS latency | tokens | steps | …      │  MetricsStrip
│ Approach (Radio)  │├──────────────────────────────────────────┤
│                   ││ OUTPUT                                    │
│ Preset queries    ││ 01  question                              │
│ [Run all]         ││     ▸ Reasoning, N steps (collapsed)      │
│ 01 …              ││     Answer, Sources, row metrics          │
│ 02 …              │├──────────────────────────────────────────┤
│                   ││ [Ask the agent…               ] [Send]    │  ChatComposer
└───────────────────┴┴─────────────────────────────────────────┘
   ConfigPanel      ↑ draggable divider         OutputPanel
```

- **Divider** (`ResizableSplit`): drag it with mouse or touch; with the keyboard use the arrows (Shift for big steps), Home and End; double-click resets to 400px. Minimums: 300px left, 420px right. The width is kept in `localStorage` (`f1-agent.split.left`). Below 60rem the panels stack and the divider goes away.
- **Output panel, chat style**: the metrics strip sits at the top of the output panel and never scrolls; the run record scrolls under it and follows new answers while you are at the bottom; the free query box (`ChatComposer`) is pinned at the bottom. Enter sends, Shift+Enter adds a new line. Each output row repeats its own metrics in small type, so no value is lost during a batch.
- Every region that loads data has its states: **loading** (skeleton), **empty** (what will appear and the button that fills it), **error** (message + Retry), **full**.

### File map

| File | Role |
| --- | --- |
| `src/agent/types.ts` | **The contract** `AgentClient` and the request and response types |
| `src/agent/index.ts` | The single place that picks the implementation (the mock today) |
| `src/agent/mockClient.ts` | Fake agent: simulated latency, placeholder steps, no invented F1 data. Put `[error]` in the query text to simulate an error |
| `src/data/queries.json` | Preset queries (schema in `queries.schema.json`) |
| `src/data/queries.ts` | Loads and validates `queries.json` |
| `src/agent/httpClient.ts` | Real client: calls the Python backend at `VITE_AGENT_URL` |
| `src/data/models.json` | Mock model list (the real list is `agent/models.json`) |
| `src/metrics/definitions.ts` | **Metric registry** (`METRICS`) |
| `src/metrics/evaluate.ts` | Computes the metrics of one run (`computeMetrics`) |
| `src/metrics/aggregate.ts` | Per-metric, per-model series, ready for charts |
| `src/store/runs.ts` | Run history (Solid store + `localStorage`), JSON export |
| `src/lib/runner.ts` | `useRunner`: single and batch runs through `useMutation`, abort |
| `src/lib/settings.ts` | Model and approach in the query string |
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
  approach: "direct" | "validated";
  webSearch?: boolean;           // off by default: answers come only from the FIA PDFs
  dataSource?: "pdf" | "json";   // "pdf" by default: raw PDF text, or the JSON extracted from it
  disabledTools?: string[];      // tools switched off for this run (names from listTools())
  signal?: AbortSignal;          // must be honoured: the Stop button relies on it
}

interface AgentResponse {
  reasoning: AgentStep[];        // { kind: "thought" | "query" | "result" | "validation", title, content }
  answer: string;
  sources: SourceRef[];          // { label, path?, page?, excerpt? }
  toolCalls?: ToolCall[];        // { name, args, output }: every tool call with its full output (cut at 20,000 chars)
  usage: { inputTokens: number | null; outputTokens: number | null };
  stepCount?: number;            // LLM + tool calls; falls back to reasoning.length
  raw?: unknown;                 // saved as-is in the export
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

Python, built like the course notebooks: LangChain chat models, `create_react_agent` from LangGraph for the ReAct loop, a `StateGraph` with a structured-output critic for validation.

| File | Role |
| --- | --- |
| `agent/models.json` | **The model list**: `id`, `label`, `provider` (`google` or `ollama`), `location` (`remote` or `local`), `model` (the provider's model name), `description`, optional `num_ctx` (Ollama context window, default 32768: Ollama's own default of 4096 silently cuts the prompt). Add a model here and it appears in the picker |
| `f1agent/config.py` | Paths, loads the root `.env`, reads `models.json` |
| `f1agent/llms.py` | `ChatGoogleGenerativeAI` (remote) or `ChatOllama` (local); availability check for the picker |
| `f1agent/tools.py` | `get_tools(web_search, data_source, disabled)`. PDF tools: `list_documents(season, grand_prix)` and `read_document(path, page)` over `Data/UpdateData`; `web_search(query)` and `read_web_page(url, page)` only when the run has web search on |
| `f1agent/json_tools.py` | JSON tools over `Data/Extracted` (schema in `Scripts/ExtractCarPresentationSubmissions/Documentation.md`): `list_events`, `query_updates(season, team, grand_prix, reason_category, component)` (rows plus totals and breakdowns computed in Python) and `read_event(path, team)`. Every row carries its PDF path and page, returned as `sources` |
| `f1agent/graph.py` | `direct`: ReAct agent. `validated`: Solver (ReAct) → Validator (structured output) → retry with feedback, at most 2 attempts. Maps messages to `reasoning`, `sources`, `usage`, `stepCount` |
| `f1agent/server.py` | FastAPI: `GET /models`, `GET /tools`, `POST /run`; cancels the run when the browser aborts (Stop) |

Environment (`.env` at the repo root, template in `.env.example`): `GOOGLE_API_KEY` for remote Gemini models; local Ollama models need no key, only `OLLAMA_BASE_URL`; `VITE_AGENT_URL` for the dashboard; `AGENT_CORS_ORIGINS`.

```bash
cd agent
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn f1agent.server:app --port 8000 --reload
# local models: ollama serve, then ollama pull gemma4:e4b
```

To start backend and dashboard together, from the repo root: `./dev.sh` on macOS/Linux, `.\dev.ps1` on Windows (PowerShell). Ctrl+C stops both; `AGENT_PORT` changes the backend port.

**Data source** is a selector in the configuration panel: `PDF documents` (default) gives the agent the PDF tools, `Extracted JSON` the JSON tools. The system prompt changes with it; the validator does not. Each run records `dataSource` (missing means `pdf`), so the two can be compared on the same questions and models.

**Tools** is a list of checkboxes in the configuration panel, one per tool of the current set (data source, plus web tools when web search is on). A tool switched off is removed from the agent and is never named to the model: the system prompt's tool rules are assembled from the tools the run has (`_tools_rule`, `_missing_rule` in `graph.py`), and tool docstrings and error messages never mention other tools. Keep it that way when adding a tool. The dashboard reads the list from `GET /tools` (`tool_catalogue()` in `tools.py`: name, label, first paragraph of the docstring, group `pdf`/`json`/`web`), so a new tool shows up with no change in `web/`; the backend rejects unknown names with 422. The choice is in the query string (`?off=read_event,web_search`) and each run records `disabledTools` (missing means none).

**Web search** is a toggle in the configuration panel, off by default. Off: the agent gets only the PDF tools. On: it also gets `web_search`, the system prompt allows it only for what the PDFs lack, web pages appear in `sources` with their `url`, and the validator accepts web figures only if the answer says so and cites the URL. Each run records `webSearch`, so runs with and without web can be compared.

A reply the provider cut at the token limit (`done_reason`/`finish_reason` = `length`) gets a warning step in `reasoning` and is marked incomplete in the answer; an empty final reply is reported as "No answer", never shown blank.

`stepCount` counts LLM calls plus tool calls (validator calls included). Token usage is the sum reported by the provider over every call; if any call does not report it, both counts are `null`.

## Evaluation metrics

| id | Name | Unit | Better | Origin | Meaning |
| --- | --- | --- | --- | --- | --- |
| `e2eLatencyMs` | E2E latency | ms | lower | measured by the UI | From sending the query to the complete answer |
| `inputTokens` | Input tokens | tokens | lower | reported by the provider | Prompt: instructions, schema, question, context |
| `outputTokens` | Output tokens | tokens | lower | reported by the provider | Generated tokens, reasoning included |
| `steps` | Steps | count | lower | reported by the provider | Model and tool calls |
| `stepEfficiency` | Step efficiency | 0–1 | higher | evaluated | `min(1, expected.minSteps / steps)`; `n/a` without `minSteps` |
| `executionAccuracy` | Execution accuracy | 0–1 | higher | evaluated | 1 when the answer matches `expected.answer`, otherwise 0. The mean is the share of correct answers |

`isCorrect()` in `src/metrics/evaluate.ts` is **provisional**: it checks that the answer contains the expected value. The final evaluator will compare the query result with the verified SQL's result, with numeric tolerances; the signature stays the same.

### Adding a metric

1. Add the id to `METRIC_IDS` in `src/metrics/definitions.ts`.
2. Add the definition to `METRICS` (label, description, unit, `better`, `origin`, `format`).
3. Compute it in `computeMetrics` (`src/metrics/evaluate.ts`).

The metrics strip, the output rows and the export show it with no other change. Never hard-code metrics in components.

### Ready for charts

`seriesByMetric(runs, metricId)` in `src/metrics/aggregate.ts` returns one series per model (`{ modelId, modelLabel, points: [{ runId, queryId, at, value }], runs, mean }`): one metric, one chart, one series per model. `better` in `METRICS` tells which way to read the axis. For the charts page, also read the `dataviz` skill if it is available.

## Saving and export

- Each run is a `RunRecord` (`src/store/runs.ts`): `id`, `batchId` (shared by the runs of one batch), `queryId` (`null` for free queries), `query`, `modelId`, `modelLabel`, `approach`, `webSearch` (optional, missing means off), `dataSource` (optional, missing means `pdf`), `disabledTools` (optional, missing means none), `startedAt`, `finishedAt`, `status` (`running`/`ok`/`error`), `reasoning`, `answer`, `sources`, `toolCalls` (optional), `metrics`, `error`, `raw`.
- The history lives in `localStorage` under the key `f1-agent.runs.v1`. Runs left `running` (page closed mid-run) are dropped on load.
- **Export JSON** downloads `f1-agent-runs-<date>.json`:

  ```json
  { "schema": "f1-agent-runs/v1", "exportedAt": "…", "metricDefinitions": [ … ], "runs": [ … ] }
  ```

  If you change the shape of `RunRecord` in an incompatible way, bump the version of both the `localStorage` key and `schema`.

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
- Small, focused commits; never commit `web/node_modules`, `web/dist`, `agent/.venv`, the PDFs in `Data/`, or `.env` (`.env.example` is committed and holds no secrets).
- Commits are signed (SSH): never bypass signing with `-c commit.gpgsign=false` or `--no-gpg-sign`.
- Update `Documents/AiUsageDiary.md` whenever AI is used in a meaningful way: it is a course deliverable.
