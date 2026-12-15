# F1 Data Agent

Ask questions in natural language about the technical upgrades Formula 1 teams declared to the FIA in **2024, 2025 and 2026**. The dashboard shows the answer, the tools the model called and the sources you can use to check its claims.

> How many upgrades did Ferrari declare in the 2024 season?

The [first preset question](web/src/data/queries.json) has a reference answer of **42**. You can reproduce that count from the extracted data included in this repository, then compare how different models answer the same question from the original PDFs.

## Research question

How do the model, the format of the evidence and the tools available to the agent affect answer accuracy, traceability, latency and token use?

The Python backend uses FastAPI, LangChain and a LangGraph ReAct loop. The model requests tools, reads their results and decides whether to request more evidence or answer. The SolidJS dashboard streams the run and records its metrics. An optional judge evaluates the completed answer separately. Its feedback never goes back into the agent loop.

## Run your first query

Install [Python](https://www.python.org/downloads/) 3.11 or newer, [Bun](https://bun.sh/) and a [Node.js](https://nodejs.org/) version supported by Vite (20.19+ on Node 20, or 22.12+). Choose either Gemini or Ollama below.

```bash
git clone https://github.com/Diubii/f1-data-agent.git
cd f1-data-agent
```

From the repository root, create the backend environment and copy the configuration template.

**macOS or Linux**

```bash
python3 -m venv agent/.venv
agent/.venv/bin/python -m pip install -r agent/requirements.txt
cp .env.example .env
```

**Windows PowerShell**

```powershell
py -m venv agent\.venv
agent\.venv\Scripts\python.exe -m pip install -r agent\requirements.txt
Copy-Item .env.example .env
```

Configure one provider from the [model catalogue](agent/models.json).

- **Gemini** — Set `GOOGLE_API_KEY` in the root `.env` file to a key from [Google AI Studio](https://aistudio.google.com/apikey). Keep this file private.
- **Ollama** — Install [Ollama](https://ollama.com/download) and start it with `ollama serve` if it is not already running. In another terminal, run `ollama pull qwen3.5:4b`. The backend connects to `OLLAMA_BASE_URL`, which defaults to `http://localhost:11434`.

Run **`./dev.sh`** on macOS or Linux, or **`.\dev.ps1`** in PowerShell. The launcher installs dashboard dependencies on first use and starts both services. Press Ctrl+C to stop them.

1. Open [the dashboard with Extracted JSON and evaluation off](http://localhost:5173/?source=json&eval=off). This lets you try a single model without a judge or local PDFs.
2. Select an available model and run the Ferrari question above, or type it in the composer and press Enter.
3. Expand the run to inspect the tool arguments and results. With `query_updates`, look for the filters `season=2024, team=ferrari` and the total of 42.

To try the interface alone, leave `VITE_AGENT_URL` empty and run `bun install` followed by `bun run dev` from [web](web/). The mock returns simulated responses.

## Data and scope

The [extracted dataset](sources/json/) contains 71 FIA submissions, one JSON file per event. There are 24 files for 2024, 24 for 2025 and 23 for 2026. Counts cover the events in the repository. Questions about other seasons are out of scope.

An **upgrade** counts as one item in a team's list of declared updates. A team that reports no updates contributes zero. The same component can appear in several declarations. Counts measure declared activity and cannot establish how much lap time a change gained.

| Dashboard setting | Evidence available to the agent |
| --- | --- |
| **Extracted JSON** | Structured declarations, with counts and breakdowns by team, season, Grand Prix, component or reason. Records retain the original PDF path and team pages. |
| **PDF documents** (default) | Text from the original FIA Car Presentation Submissions. Requires the local files below. |
| **Web search** (optional) | Search results and web pages for information missing from the FIA documents. |
| **Race data** (optional) | [OpenF1](https://openf1.org/) historical data, including results, lap times, tyres, pit stops and weather. Upgrade declarations still come from the FIA. |

### Download the PDFs or rebuild the JSON

The PDFs are excluded from Git. To use PDF mode, run the following from the repository root on macOS or Linux. On Windows, use `py` to create the environment and `scripts\.venv\Scripts\python.exe` for the remaining commands.

```bash
python3 -m venv scripts/.venv
scripts/.venv/bin/python -m pip install playwright
scripts/.venv/bin/python -m playwright install chromium
scripts/.venv/bin/python scripts/download-sources/downloadSources.py
```

The [downloader](scripts/download-sources/README.md) saves files under `sources/pdf/<season>/`. Use `--latest` for incremental downloads. To regenerate the tracked JSON files, run the following and review the warnings and Git diff before keeping changes.

```bash
scripts/.venv/bin/python -m pip install pdfplumber
scripts/.venv/bin/python scripts/convert-to-json/convertToJson.py
```

The [extraction guide](scripts/convert-to-json/README.md) documents the schema, conversion warnings and manual corrections for tables that could not be read reliably. Restart the backend after replacing data to refresh cached records.

## Evaluate and compare runs

Choose a [standard question](web/src/data/queries.json), an [analytical question](web/src/data/queries.analytic.json) or a [tool test](web/src/data/queries.test.json). For a controlled comparison, keep the questions and judge fixed while changing one setting, such as the model or data source. **Run all and save** runs the selected preset set. **Stop** cancels the active run and the rest of the batch.

| Measure | How to interpret it |
| --- | --- |
| Latency and usage | End-to-end agent time includes provider retries. Evaluation time is separate. Missing token counts are unknown. |
| Agent loop | Inspect model calls, tool calls and skipped duplicates. Step efficiency is the reference minimum divided by actual steps, capped at 1. |
| Execution accuracy | A provisional normalized substring check against the reference answer. For example, `42` also matches `142`. Check the evidence before treating a match as correct. Missing references give `n/a`. |
| Tool tests | A full pass requires both a call to the target tool and a matching answer. Meeting only one condition gives a partial pass. |
| Supervised score | A reviewer can assign a score from 0 to 10 and filter answers for further review. |

**Evaluate answers** is enabled by default. Select a judge independently of the answering model. **LLM judge** scores the answer against a rubric. **RAGAS + LLM judge** also measures faithfulness, answer relevancy, context utilization and, where a reference exists, factual correctness. For answer relevancy with an Ollama judge, run `ollama pull nomic-embed-text`. The [environment template](.env.example) lists embedding overrides for both providers.

Runs stay in browser storage. Use **Export JSON** to save a portable copy before clearing history. **Import JSON** opens saved runs for review.

### Reproduce the analysis

The [saved runs](results/runs/) let you regenerate figures without calling a model. From the repository root on macOS or Linux, use the backend environment to install the plotting dependencies and compare answers across models for each question.

```bash
agent/.venv/bin/python -m pip install matplotlib numpy pandas
agent/.venv/bin/python results/scripts/plot_09_model_comparison_queries.py
```

Figures go under `results/graphs/09_model_comparison_queries/`. See the [plotting guide](results/scripts/README.md) for other comparisons. To regenerate all figures, run the scripts individually and answer the prompts for scripts 02–05. The batch runner currently misses the extra prompt in script 02 about including improvement 1.

To collect new answers, inspect the [campaign plan](results/plan.json) and preview two questions from run 15.

```bash
cd web
bun scripts/campaign.ts --only 15 --limit 2 --dry-run
```

Removing `--dry-run` starts the [campaign runner](web/scripts/campaign.ts). It switches Git revisions, starts its own backend on port 8765 and writes resumable exports under `results/campaign/`. Use a clean checkout with the required tags and models available. Improvements 1–3 use tagged revisions. Improvement 4 and the judge use the plan's `mainRef`, so rerunning against a newer branch can change the results.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Placeholder answers | Set `VITE_AGENT_URL=http://localhost:8000` in the root `.env` and restart the dashboard. |
| Model unavailable | Check the [backend model list](http://localhost:8000/models), the Gemini key or the model name in `ollama list`. Restart the backend after changing configuration. |
| No documents found | Select **Extracted JSON** or download the PDFs for **PDF documents** mode. |
| Browser reports a CORS error | Include the exact dashboard origin in `AGENT_CORS_ORIGINS`. The default is `http://localhost:5173`. If you change `AGENT_PORT`, update `VITE_AGENT_URL` too. |

For implementation details, see the [developer guide](AGENTS.md), [architecture diagram](documents/architecture.drawio), [tool improvement log](documents/tool-improvements.md) and [AI usage diary](documents/ai-usage-diary.md).
