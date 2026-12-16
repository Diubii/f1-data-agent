# F1 Upgrade Agent

**An LLM agent for verifiable questions on the technical upgrades of Formula 1 teams**

This project was developed at the Politecnico di Milano by **Alessandro Giuseppe Gioia** and **Mattia Marra**, under the supervision of Prof. **Francesco Pierri** and **Mathyas Giudici**.

The agent answers natural-language questions about the technical upgrades that Formula 1 teams declared to the FIA in the **2024, 2025 and 2026** seasons. Every answer cites the FIA document and page it relies on, so each figure can be traced back to its source. Questions outside these three seasons are declared out of scope rather than answered.

## 1. Project summary

**Research question.** How do the choice of language model, the format of the evidence and the set of tools available to the agent affect answer accuracy, traceability, latency and token usage?

**Dataset.** At every Grand Prix, each team submits a *Car Presentation Submission* to the FIA, listing the updated components and the reason for each change (performance, circuit specific, reliability and others). We collected these documents with a scraper and converted them into structured JSON: 71 events in total (24 in 2024, 24 in 2025, 23 in 2026), kept in [`sources/json/`](sources/json/). Each record retains the path and page of the original PDF. The schema and the manual corrections applied to unreadable tables are documented in the [extraction guide](scripts/convert-to-json/README.md). One upgrade is one item in a team's list of declared updates; counts therefore measure declared development activity, not its effect on lap time.

**Agent.** The backend ([`agent/`](agent/)) implements a ReAct loop with LangChain and LangGraph behind a FastAPI server. At each step the model either calls a tool or writes the final answer. Four groups of tools can be enabled independently:

| Tool group | Evidence available to the agent |
| --- | --- |
| PDF documents | Text of the original FIA submissions, page by page |
| Extracted JSON | Structured declarations, with totals and breakdowns by team, season, Grand Prix, component or reason |
| Web search | Search results and web pages, for information the FIA documents do not contain |
| Race data | Historical results, lap times, tyres, pit stops and weather from the [OpenF1](https://openf1.org/) API |

Arithmetic tools (sum, average, product, division) are always available, so that the model does not compute figures by hand.

**Evaluation.** A SolidJS dashboard ([`web/`](web/)) submits sets of preset questions to the agent, streams its reasoning and tool calls, and records the metrics of every run. We used three question sets: [standard questions](web/src/data/queries.json) with verified reference answers, [analytical questions](web/src/data/queries.analytic.json), and [tool tests](web/src/data/queries.test.json) with one question per tool. Each run is measured on:

- **efficiency**: end-to-end latency, input and output tokens, number of model and tool calls, repeated calls, step efficiency against a reference minimum;
- **correctness**: execution accuracy against the verified answer, and a supervised score from 0 to 10 assigned by a human reviewer;
- **answer quality**: RAGAS metrics (faithfulness, answer relevancy, context utilization, factual correctness) and an LLM judge that scores groundedness, completeness, scope, interpretation, citation and correctness.

Evaluation takes place only after the answer is written: the judge never feeds back into the agent loop.

**Experiments.** We compared three models, Llama 3.2 3B and Qwen 3.5 4B running locally with Ollama and Gemini 3.5 Flash Lite as a remote model, across data sources (PDF, PDF with web search, JSON) and across four successive versions of the tools (git tags `improvement-1` to `improvement-4`). The changes made between versions, and the runs that motivated them, are recorded in the [tool improvement log](documents/tool-improvements.md). The 30 run combinations are defined in [`results/plan.json`](results/plan.json); their exports are in [`results/runs/`](results/runs/) and the plotting scripts in [`results/scripts/`](results/scripts/).

The use of AI assistants during development is documented in the [AI usage diary](documents/ai-usage-diary.md), as required by the course.

## 2. Getting started

### Requirements

- [Python](https://www.python.org/downloads/) 3.11 or newer
- [Bun](https://bun.sh/) and [Node.js](https://nodejs.org/) 20.19+ or 22.12+ (required by Vite)
- At least one model provider: a [Gemini API key](https://aistudio.google.com/apikey) for the remote models, or [Ollama](https://ollama.com/download) for the local ones

### Installation

```bash
git clone https://github.com/Diubii/f1-data-agent.git
cd f1-data-agent
python3 -m venv agent/.venv
agent/.venv/bin/python -m pip install -r agent/requirements.txt
cp .env.example .env
```

On Windows (PowerShell):

```powershell
py -m venv agent\.venv
agent\.venv\Scripts\python.exe -m pip install -r agent\requirements.txt
Copy-Item .env.example .env
```

### Configuration

Edit the `.env` file at the repository root (see [`.env.example`](.env.example)):

- **Gemini**: set `GOOGLE_API_KEY`. The file is ignored by git and must stay private.
- **Ollama**: start the server with `ollama serve` and download a model, for example `ollama pull qwen3.5:4b`. The backend reads `OLLAMA_BASE_URL`, which defaults to `http://localhost:11434`.

The full list of models is in [`agent/models.json`](agent/models.json).

### Running the agent

```bash
./dev.sh        # macOS or Linux
.\dev.ps1       # Windows PowerShell
```

The script installs the dashboard dependencies on first use, then starts the backend on port 8000 and the dashboard on port 5173. Press Ctrl+C to stop both.

To try a first question without the PDFs and without a judge model, open <http://localhost:5173/?source=json&eval=off>, select a model and ask:

> How many upgrades did Ferrari declare in the 2024 season?

The verified answer is **42**. Expanding the run shows the `query_updates` call with the filters `season=2024, team=ferrari` and the total it returned.

### Using the PDF documents

The PDFs are not stored in the repository. The *PDF documents* data source requires downloading them first:

```bash
python3 -m venv scripts/.venv
scripts/.venv/bin/python -m pip install playwright pdfplumber
scripts/.venv/bin/python -m playwright install chromium
scripts/.venv/bin/python scripts/download-sources/downloadSources.py
```

The files are saved under `sources/pdf/<season>/` ([downloader guide](scripts/download-sources/README.md)). To regenerate the JSON dataset from them, run `scripts/.venv/bin/python scripts/convert-to-json/convertToJson.py`, then review the warnings and the git diff before keeping the changes.

### Evaluating answers

With **Evaluate answers** enabled (the default), every answer is scored by a judge model chosen independently of the agent's model. The *LLM judge* suite makes a single call per answer; the *RAGAS + LLM judge* suite also computes the RAGAS metrics and needs an embedding model from the same provider (`ollama pull nomic-embed-text` for Ollama). For a fair comparison, keep the question set and the judge fixed and change one setting at a time. Runs are kept in the browser: **Export JSON** saves them to a file and **Import JSON** loads them back.

### Reproducing the analysis

The figures can be regenerated from the saved runs without calling any model:

```bash
agent/.venv/bin/python -m pip install matplotlib numpy pandas
agent/.venv/bin/python results/scripts/plot_09_model_comparison_queries.py
```

Output is written to `results/graphs/`. The other scripts are described in the [plotting guide](results/scripts/README.md).

New runs can be collected with the campaign runner, which checks out each tagged version, starts its own backend on port 8765 and writes resumable exports to `results/campaign/`:

```bash
cd web
bun scripts/campaign.ts --only 15 --limit 2 --dry-run   # preview; drop --dry-run to run
```

It requires a clean working tree, since it switches git revisions.

## 3. Troubleshooting

| Symptom | Cause and solution |
| --- | --- |
| Answers are placeholders | The dashboard is using the mock agent. Set `VITE_AGENT_URL=http://localhost:8000` in `.env` and restart. |
| `./dev.sh` reports a missing `agent/.venv` | The backend environment was not created. Follow the installation steps above. |
| A model is disabled in the picker | Its provider is not reachable. Check `GOOGLE_API_KEY`, or that Ollama is running and the model appears in `ollama list`. The backend's view is at <http://localhost:8000/models>. Restart after changing `.env`. |
| The provider is busy or rate limited | Remote calls are retried every 5 seconds without limit. Press **Stop** to give up. A used-up daily quota fails immediately. |
| The agent finds no documents | The PDFs have not been downloaded. Download them, or switch the data source to *Extracted JSON*. |
| CORS error in the browser | Add the dashboard's origin to `AGENT_CORS_ORIGINS`. If you changed `AGENT_PORT`, update `VITE_AGENT_URL` to match. |
| Answer relevancy is not scored | The judge's provider has no embedding model. Run `ollama pull nomic-embed-text`, or set `GOOGLE_EMBED_MODEL` / `OLLAMA_EMBED_MODEL`. |
| `run_all_plots.py` stops at script 02 | Script 02 asks an extra question (whether to include improvement 1) that the batch runner does not answer. Run it on its own: `printf 'n\n7\n' \| agent/.venv/bin/python results/scripts/plot_02_configs_metrics_comparison.py`. |
| The campaign runner refuses to start | It needs committed changes (it runs `git checkout`) and a free port 8765. |

Further implementation details are in the [developer guide](AGENTS.md).
