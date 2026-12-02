# f1-data-agent

> (da template) A brief, one-sentence description of what your project does and its main goal.

## (Da template) Overview
Provide a clear summary of the project context, the problem you are addressing, and your core research question. 

- **Research Question:** [Insert your main research question here]
- **Course / Context:** [Insert course name or academic year, e.g., Data Science Project 2026]
- **Team Members:** [Name 1], [Name 2], [Name 3]

---

## Required Deliverables
The final deliverables are:
- Technical report (6–8 pages): explain your research question, data sources, methods, results, evaluation, and limitations.
- AI-use and error-analysis document: acknowledge how you used AI tools, explain how you checked their outputs, and discuss errors and limitations.
- Public GitHub repository: include the code, documentation, and materials needed to understand and reproduce your work. If the data cannot be shared, provide instructions for obtaining it.
- (Optional) interactive website: where appropriate, provide a website that allows users to explore your data, visualisations, or results.
- Final presentation on 17 December: present your work and take part in peer evaluation.

---

## Getting started: run the dashboard and the models

The project has three parts that run on your machine: the **FIA PDFs** (the data), the **Python backend** in `agent/` (it runs the models) and the **dashboard** in `web/` (the website). Follow the steps in order; every command starts from the repository root unless stated otherwise.

### 1. Prerequisites

| Tool | Needed for | Install |
| --- | --- | --- |
| Python 3.10+ | backend and PDF downloader | [python.org](https://www.python.org/downloads/) |
| [Bun](https://bun.sh) | dashboard (do not use npm, pnpm or yarn) | macOS/Linux: `curl -fsSL https://bun.sh/install \| bash`<br>Windows: `powershell -c "irm bun.sh/install.ps1 \| iex"` |
| [Ollama](https://ollama.com/download) | local models only (optional) | see the link |
| Gemini API key | remote models only (optional) | [Google AI Studio](https://aistudio.google.com/apikey), free tier is enough |

You need at least one of the two: a Gemini key **or** Ollama with a pulled model.

### 2. Clone the repository

```bash
git clone https://github.com/Diubii/f1-data-agent.git
cd f1-data-agent
```

### 3. Download the FIA documents

The PDFs are not in git. Download them with the scraper (details in [`Scripts/DownloadCarPresentationSubmissions/Documentation.md`](Scripts/DownloadCarPresentationSubmissions/Documentation.md)):

```bash
python3 -m pip install playwright
python3 -m playwright install chromium
python3 Scripts/DownloadCarPresentationSubmissions/DownloadCarPresentationSubmissions.py
```

The files land in `Data/UpdateData/<season>/`. On race weekends, `--latest` fetches only the new documents.

### 4. Configure the environment

```bash
cp .env.example .env
```

Open `.env` and fill in:

| Variable | Value |
| --- | --- |
| `GOOGLE_API_KEY` | your Gemini key (leave empty if you only use local models) |
| `OLLAMA_BASE_URL` | `http://localhost:11434` (the default) |
| `VITE_AGENT_URL` | `http://localhost:8000`, the backend address. **Leave it empty** to run the dashboard with the mock agent, without any model |
| `AGENT_CORS_ORIGINS` | `http://localhost:5173`, the dashboard address |

`.env` is ignored by git: never commit it.

### 5. Start the backend

```bash
cd agent
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn f1agent.server:app --port 8000 --reload
```

On Windows use `.venv\Scripts\pip` and `.venv\Scripts\uvicorn`. Check that it works by opening <http://localhost:8000/models>: you should see the model list as JSON. Leave this terminal open.

### 6. (Optional) Set up the local models

In a second terminal:

```bash
ollama serve                 # skip it if Ollama already runs as a service
ollama pull gemma4:e4b
ollama pull llama3.2:3b
ollama pull qwen3.5:2b
```

Pull only the models you want to use. The model list lives in [`agent/models.json`](agent/models.json): add an entry there (provider `google` or `ollama`) and it appears in the dashboard after a backend restart.

### 7. Start the dashboard

In another terminal:

```bash
cd web
bun install
bun run dev
```

Open <http://localhost:5173>.

### 8. Use the dashboard

1. **Model**: pick a model in the left panel. The badge says whether it is *Remote* (Gemini API) or *Local* (Ollama). A model that cannot run is disabled and tells you why (missing key, Ollama not running, model not pulled).
2. **Evaluation**: with **Evaluate answers** on (default), once the agent has written its answer a **Judge model** (picked separately, default Gemini) scores it with RAGAS (faithfulness, answer relevancy, context utilization, factual correctness) and a 1 to 5 rubric (groundedness, completeness, scope, interpretation, citation, correctness). For RAGAS answer relevancy with a local judge, also run `ollama pull nomic-embed-text`.
3. **Web search**: off by default, so answers come only from the FIA PDFs. Turn it on to let the agent search the web for what the PDFs lack; web pages then appear among the sources.
4. **Run the queries**: click a preset query to run it alone, or **Run all and save** to run the whole set as a batch. You can also type your own question in the box at the bottom (Enter sends, Shift+Enter adds a new line). **Stop** cancels the run in progress.
5. **Read the results**: every answer shows the reasoning steps (collapsed), the answer, the sources (FIA document and page) its evaluation (judge verdict, rubric, why a score is missing) and its metrics: latency, tokens, steps, step efficiency, execution accuracy, loop count, tool calls, repeated calls, RAGAS and judge scores. The strip at the top, one tab per metric group, shows the metrics of the last run, each with that model’s mean over all its runs.
6. **Save**: results stay in the browser. **Export JSON** downloads them all (`f1-agent-runs-<date>.json`) to compare models offline; **Clear** deletes the history.

### Troubleshooting

| Problem | Fix |
| --- | --- |
| Every model is disabled, or the answers are placeholders | `VITE_AGENT_URL` is empty or the backend is not running: check step 5, then restart `bun run dev` (Vite reads `.env` only at startup) |
| The browser console shows a CORS error | `AGENT_CORS_ORIGINS` must contain the exact dashboard address, e.g. `http://localhost:5173` |
| Gemini models are disabled | `GOOGLE_API_KEY` is missing in `.env`; restart the backend after setting it |
| A local model says “Model not pulled” | run `ollama pull <model>` with the name shown in the message |
| The agent finds no documents | the PDFs are missing in `Data/UpdateData/`: run step 3 |

---

## (Da template) Repository Structure
```text
├── data/               # Raw and processed datasets (or instructions on how to download them)
├── docs/               # Technical report, AI-use & error-analysis document, presentation slides
├── notebooks/          # Jupyter notebooks for exploratory analysis and prototyping
├── src/                # Source code for data processing, modeling, and evaluation
├── website/            # (Optional) Source code for the interactive web app/visualizations
├── .gitignore          # Files and folders excluded from version control
├── requirements.txt    # Python dependencies (or environment.yml / package.json)
└── README.md           # Project documentation