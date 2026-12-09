
# AI-Use and Error-Analysis 

## 1. Executive Summary of AI Tools Used
In accordance with academic integrity and reproducibility standards, this document logs our team's use of generative AI tools throughout the project lifecycle, our verification protocols, and an analysis of model errors and limitations.

(da template)
| Tool / Model | Primary Purpose | Project Phase(s) |
| :--- | :--- | :--- |
| **[Gemini Hydrogen]** | Brainstorming research questions, structuring report sections, drafting boilerplate text | Ideation, Writing |

---

## 2. Project Diary: Chronological AI Usage Log
*This diary documents our high-level workflow and how AI assistance was integrated across each stage of the project.*

### Phase 1: Ideation & Literature Exploration
* **Timeframe:** [nov 12 – October 19]
* **What we did :** Used AI conversational assistants to refine our initial research question, identify potential public datasets, and summarize key concepts in agentic pipelines and Data Agents specialized in F1 data.
* **Human vs. AI contribution:** AI provided broad topic overviews and keyword suggestions; the team independently formulated the final research hypothesis and selected the primary data sources.
* **Verification:** 
* **Daily Report:**
   - 18/11/2026 
      - Exploratory analysis by asking Gemini (Hydrogen and Flash-lite) various natural language prompts about f1 data: historic, recent race, specific, general (such as which team is more efficient in bringing updates) Observed that the models differ by a lot and Retrival of recent information and analysis methodology is lacking in Flash-Lite when compared to other model.
      - Initial formatting of the documents (this and Readme) using Gemini to create a template
      - Script for downloading the FIA documents on upgrades ( to be reviewed)
   - 19/11/2026
      - Used Claude Code (Claude Opus 5.5) to connect real models to the dashboard: a Python backend in `agent/` (FastAPI + LangChain/LangGraph, following the course notebooks) with a ReAct agent for the direct approach and a Solver/Validator graph for the validated one, remote Gemini and local Ollama (Gemma) models, a Remote/Local badge in the model picker, `.env`/`.env.example`.
      - Verification: graphs tested with a scripted fake model (steps, tokens, retry loop), backend endpoints smoke-tested, `bun run lint` and `bun run build` pass; real model runs still to be checked once the API key and the PDFs are in place.
   - 24/11/2026
      - Used Claude Code (Claude Opus 5.5) to add a web search toggle (DuckDuckGo search plus a page/PDF reader tool) and AirLLM as a second way to run local models (Hugging Face weights streamed layer by layer, prompt-based tool calling wrapped as a LangChain chat model).
      - Verification: a web-enabled run on Gemini 3.5 Flash Lite answered "9 Ferrari upgrades at the 2024 Italian GP", checked by hand against the FIA PDF (items 1 to 9, pages 6 and 7). The AirLLM pipeline was run end to end on Qwen3-0.6B (tool calls, structured validator output, token counts); the 0.6B model is too small to reason well, as expected.
      - AirLLM was then removed: on small models (2B to 4B, which fit in the 8 GB GPU) it was far too slow, because it copies every layer to the GPU for each generated token, and Qwen3.5's linear attention ran without its fast kernels. Small local models now run through Ollama (e.g. qwen3.5:2b).
      - Used Claude Code (Claude Opus 5.5) to write the "Getting started" section of the README: prerequisites, PDF download, `.env`, backend, Ollama models, dashboard and troubleshooting. Verification: commands, paths and UI labels checked against the code (scraper output path, `agent/models.json`, availability messages in `llms.py`, button labels in the components).
      - Used Claude Code (Claude Opus 5.5) to download the FIA PDFs with the scraper (68 files, 2024 to 2026; the 2024 Bahrain GP document is missing) and to write a first extractor (`Scripts/ExtractCarPresentationSubmissions`, pdfplumber) that turns one PDF into JSON grouped by team. Tried on the 2025 Bahrain GP document. Verification: the JSON was compared with the rendered pages of the PDF (Ferrari and Red Bull tables checked on the page images, the other teams against the PDF text), including the Ferrari description cell merged across items 1 to 4. The script was then made to run in batch over the whole folder: 68 PDFs, 1,209 updates, but 149 suspicious items (empty cells, tables not found, mostly Red Bull and Williams 2024, Aston Martin 2026) still to fix. The parser was then rewritten to read cells from the drawn table borders instead of pdfplumber's cell indices, with per-item warnings: 6 warnings left, all checked against the PDFs (numbering quirks in the documents, two Williams tables pasted as images). Spot checks on the page images: Ferrari 2025 Bahrain and 2026 Miami (merged cells, table split across pages), Haas 2024 China, Williams 2024 Italy, Red Bull 2024 Britain and 2026 Barcelona. The two Williams pages pasted as images were transcribed by Claude from high-resolution renders into `ManualEntries.json` (2024 Las Vegas: no updates; 2026 Australia: 4 updates), applied by the script on every run; to be double-checked by a team member against the PDF.
   - 02/12/2026
      - Used Claude Code (Claude Opus 5.5) to add post-hoc evaluation: RAGAS 0.4 metrics (faithfulness, answer relevancy, context utilization, factual correctness) and an LLM judge with a 1 to 5 rubric and pass/fail, run by a judge model picked separately, only once the agent has written its answer (`POST /evaluate`). The in-loop Solver/Validator approach was removed by our choice; the agent now reports loop statistics (loop count, tool calls, repeated calls) shown as new metrics.
      - Verification: a real run on Gemini 3.5 Flash Lite ("Ferrari upgrades at Monaco 2024": 4 loops, 3 tool calls) evaluated end to end through the backend; a local judge (qwen3.5:2b on Ollama) ran too but is slow (about 3 minutes) and needs an embedding model pulled for answer relevancy. `bun run lint`, `bun run build` and sloplint pass. The judge's scores are themselves model output: they still need to be checked by hand against verified answers.
   - 04/12/2026
      - Used Claude Code (Claude Opus 5.5) to fix the item numbering of the extracted JSON (issue #7). Claude first changed the parser (sequential numbers, rows without a number read as new items, numbers read by their baseline), which found two more merged tables than the issue listed but also lost a correct number elsewhere; at the team's request the parser was left as it was and the seven tables were fixed by hand in `ManualEntries.json`: `item` is now always 1..N and the number printed in the PDF is kept in `itemAsPrinted`. Cases: Racing Bulls 2024 Saudi Arabia, Haas 2024 China, Red Bull 2025 Australia, Aston Martin 2026 Australia (renumbered), Red Bull 2025 Great Britain and 2026 Austria (an unnumbered row had been merged into the item above), Mercedes 2024 Great Britain (four items merged into one because the numbers' font has wrong vertical metrics).
      - Verification: the split tables were compared with the rendered pages (Red Bull 2025 Great Britain page 5, Red Bull 2026 Austria page 6, Mercedes 2024 Great Britain page 4); for the renumbered tables a diff confirmed that only `item` changed. A full re-run of the extractor ends with 0 warnings.
      - Used Claude Code (Claude Opus 5.5) to fix issue #18 (missing 2024 Bahrain GP data): the FIA published that document as "Car Display Procedure", a title the scraper excludes. Added a single exception for that exact URL, downloaded it and converted it to JSON (10 teams, 71 updates, no warnings).
      - Verification: the JSON header (event, dates, document number 4) and the team list were checked against the PDF; the full sync also re-downloaded 2026 PDFs under new race numbers (the FIA dropdown changed order), which were byte-compared with the existing files and deleted. The new 2026 Qatar and Abu Dhabi documents were left out on purpose.
      - Used Claude Code (Claude Opus 5.5) to write `web/src/data/queries.test.json`: one question per agent tool (19: PDF, JSON, web and OpenF1), each with its verified `expected` answer, plus a "Tool tests" section in the dashboard that runs them as a batch, switching on for each query what its tool needs (data source, web search, race data). The OpenF1 answers were read from the API itself (2024 Italian GP race, session 9590; 2025 Abu Dhabi for the standings), the others from the extracted JSON. While checking, Claude found that OpenF1 files the starting grid under the qualifying session, so `starting_grid` returned nothing for a race; the tool now falls back to the qualifying session of the same weekend.
      - Verification: every tool was called directly with the arguments the agent needs and its output contained the expected value (19 of 19; DuckDuckGo needed a second query wording); both query files validate against `queries.schema.json`; `bun run lint` and `bun run build` pass. Not yet checked: full agent runs of the test batch. Noted while checking: the extracted JSON of the 2024 Australian GP has no Red Bull entry, although page 2 of the PDF reads "No updates submitted".
      - Running the tool tests on Llama 3.2 3B, the `t-read-document` run hung for over twelve minutes. Claude checked with us: `read_document` answers in about 2 s, the time went into one model call that Ollama never stopped (8,600 tokens generated, no output cap; 18 of 29 layers on the GPU). With a 4096-token cap (`num_predict`, now the default for Ollama models) the run ended at the cap: in that single turn the model had asked for 121 tool calls, `list_documents` plus `read_document` on an invented path for pages 1 to 120, then answered that the value was not in the documents. We decided to give the document path in the test question, so the test exercises `read_document` alone.
      - We reviewed the exported Llama 3.2 3B tool test batch with Claude Code (Claude Opus 5.5). The failures were mostly the model's: it read only page 1 (the cover) of the PDF and concluded Ferrari declared nothing; it invented the JSON path of the Monaco event; it found the fia.com PDF with web search but did not open it; on the OpenF1 tests it wrote the tool call as JSON text, with another call as the session_key, so the call never ran and the JSON was shown as the answer. Claude added help in the tools (every page read ends with an index of the other pages; a wrong path gets the closest existing paths), a prompt line that a search snippet is not the document, and a check that reports a tool call written as text as "No answer". Verification: the new tool outputs were checked on the invented paths from the batch, and the check was replayed on the 11 OpenF1 answers of the export (10 flagged, the find_sessions answer kept).
      - The same batch on Qwen3.5 4B: 19 of 19 answers held the verified value, 18 with the tool under test. Reading the answers showed two problems the score hid. The `t-read-document` quote was the wrong column: pypdf's plain extraction runs the table cells together, so the start of the "Brief description" read like the "Geometric differences"; the provisional text match still scored it correct because the right text appeared later in the answer. Claude switched the PDF tools to pypdf's layout mode (columns kept apart; plain text when layout mode loses text, 69 of 819 pages with text, mostly covers). And `t-read-web-page` read the local copy of the document instead of the web: web tests now run without the PDF tools.
      - After two more Llama 3.2 3B batches (always one tool call per run, so 4 of 19), we decided with Claude Code (Claude Opus 5.5) to make the tools "human": arguments a person would use instead of ids to look up first. `read_document` and `read_web_page` take a team name and return that team's pages; the OpenF1 tools take season, Grand Prix and session name instead of a session_key. Verification: the team pages were checked against the 710 team entries of the extracted JSON (all found, on the right pages); every OpenF1 tool was called with season and Grand Prix and returned the verified value of its test, plus the edge cases (ambiguous "Spain" in 2026, the rescheduled 2026 Bahrain GP, season 2023, unknown Grand Prix). This changes step counts, so runs before and after are compared through the improvement tags.
      - First batches on improvement-2: Llama 3.2 3B went from 4 to 10 of 19, Qwen3.5 4B 18 of 19. We asked Claude Code (Claude Opus 5.5) whether the tool descriptions were unclear, since Llama picked the wrong tool on two tests. Its view: clear enough for Qwen, not for Llama, because they said what a tool returns rather than which question it answers, and the model had to compute things (the worst position among 25 rows, the final stint) that the tool can compute. Qwen's P3 instead of P9 was such a computation, and its invented openf1.com URLs came from the API URL never appearing in the text it read. Changes: question-first descriptions, best and worst position and the final stint computed in the tools, the API URL in every output, a clearer driver filter message, team over page, and read_event by season and Grand Prix. Verification: the 19 tools called directly, all returned the verified value.
      - Used Claude Code (Claude Opus 5.5) to add an "Import JSON" button to the dashboard header: it loads a file written by "Export JSON" and replaces the run history, after a dialog that warns the current runs will be deleted and offers to export them first. Verification: the parser was run on a valid export and on broken files (not JSON, no or wrong schema, no runs, a run missing a field, a repeated id), each refused with its own message; `bun run lint` and `bun run build` pass.

   - 08/12/2026
      - Used Codex to add a manual supervised score (0–10) to dashboard answers. The score is saved with each run and included in exported metrics. The output list can show answers at or below a threshold, at or above a threshold, or awaiting review.
      - Verification: lint and build pass. A store smoke test covered persistence, import/export, clearing, range validation and keeping the score through a judge update.
      - Used Codex to add both arithmetic and 10% trimmed metric means to the JSON export. Verified both calculations with 20 values, the rounding for smaller samples, missing scores, and compatibility with the JSON importer. Lint and build pass.
      - Used Codex to anchor each ReAct turn to the original question. LangGraph adds the verbatim request and an evidence checklist to the end of the model prompt after each tool batch.
      - Verification covered live Gemini 3.5 Flash Lite on the streaming endpoint and live Ollama Qwen3.5 4B on the JSON endpoint. Both received one reminder after a three-result batch and counted Ferrari's 2024 upgrades correctly at Monaco (1), Belgium (2), and Italy (9). The FIA PDFs confirmed all three counts. Both answers cited page 6 for Italy, where the ninth row continues on page 7. A simulated Gemini retry resent the same prompt. A regression test checked the saved history, and a dashboard export check confirmed the reminder was absent from the file.
      - The disconnect check found that the streaming endpoint could leave a retry running on `main`. Codex updated cancellation so LangGraph closes its event iterators and stops the provider call. Verified disconnects on both run endpoints, including a streaming disconnect during an unfinished event send and a closed HTTP connection.
      - Used Codex to investigate the Llama 3.2 tool loops in `f1-agent-runs-2026-12-08-17-20.json`. Replaying the same tool observations showed that a second user message triggered another lookup. With the reminder appended to the last tool observation, Llama answered from the evidence. The graph now skips duplicate calls and requests a tool-free final answer when a batch adds no new evidence.
      - Verification covered all three questions in the export on live Ollama. Llama returned 21 documents, Ferrari's rear wing pylon side winglets, and 24 events, each in two model calls and one tool call. Scripted checks covered duplicate and mixed batches, the step limit for distinct calls, streaming cancellation, and Gemini's serialization of the reminder. Dashboard lint and build passed.
      - Used Codex to isolate the tools in the dashboard's tool tests after Llama chose `read_document` for `t-pit-stops`. Each test enables its target tool. The web search test also enables the page reader because its question needs the PDF it finds. The isolated test exposed a second problem with `Leclerc, Charles`, so the OpenF1 driver filter now accepts the full name in both orders.
      - Verification covered all 19 test settings against the backend catalogue. The live Llama 3.2 rerun called only `pit_stops` and answered lap 15. The dashboard tests, driver filter test, lint, and build passed.
      - Used Codex to shorten the output of `query_updates` after the McLaren 2024 count returned 55 raw rows with repeated PDF paths. The tool now reports a total and an optional breakdown. Aggregates use the FIA collection label and keep PDF paths and pages in their structured sources. The judge accepts the collection label for aggregates.
      - The McLaren result went from 14,619 characters to 93. Llama 3.2 answered 55 upgrades and the run kept 24 PDF references. Five Python tests passed, including the breakdowns and access to individual declarations.

   - dasdas



# (da template rivedere)

### Phase 2: Data Collection & Preprocessing
* **Timeframe:** [e.g., October 15 – November 2]
* **What we did (broadly speaking):** Leveraged AI coding assistants to generate boilerplate scripts for parsing raw files, handling missing values, and writing regular expressions for text/date normalization.
* **Human vs. AI contribution:** We designed the data schema and cleaning rules; AI accelerated the syntax writing for `pandas` and data validation checks.
* **Verification:** Ran unit assertions, inspected summary statistics (`df.describe()`, null counts) before and after transformations, and manually spot-checked random subsets of cleaned rows against raw records.

### Phase 3: Modeling, Analysis & Visualization
* **Timeframe:** [e.g., November 3 – November 24]
* **What we did (broadly speaking):** Used AI to troubleshoot library errors, optimize slow loops, and generate initial `matplotlib`/`seaborn` chart layouts for exploratory data analysis.
* **Human vs. AI contribution:** All model selection decisions, hyperparameter tuning strategies, and statistical interpretations were executed by the team.
* **Verification:** Cross-checked all AI-suggested evaluation metric implementations against official `scikit-learn` / `scipy` documentation and verified plotted values directly against raw summary tables.

* **Local model failures (Nov 24):** Claude Code diagnosed why small Ollama models (Llama 3.2 3B, Qwen3.5 2B) crashed or returned blank answers: an invented PDF path raised an exception, and Ollama ran them with a 4096-token context that silently cut long prompts. Fixes: tool errors returned to the model as text, `num_ctx` raised to 32768 (configurable per model), truncated or empty replies flagged in the answer. Verified with `ollama ps` and unit calls on the backend functions.
* **JSON reading tool (Nov 25, issue #8):** Claude Code added a data source switch (PDF or extracted JSON) to the backend and the dashboard, with tools that filter and count the extracted rows in Python so the model only reads the totals. Checked on the Ferrari 2024 question with Qwen3.5 2B: blank answer from the PDFs, 39 updates in 3 steps from the JSON, every row traceable to its PDF page. The 39 is the extractor's count and is not yet a verified gold answer.
* **Race data tools (Dec 3):** Claude Code added twelve tools over the OpenF1 API (results, standings, lap times, overtakes, pit stops, tyres, weather, race control), behind a "Race data" toggle and grouped by category in the Tools list, each citing the API URL it read. It probed the endpoints first, found the free rate limit (3 requests/s, 30/min) and built a throttle and cache for it. Checked every tool on the 2024 Italian Grand Prix and two end-to-end questions with Gemini Flash Lite (Ferrari's finishing positions and tyres; upgrades plus result in one answer). The figures match OpenF1; they were not cross-checked against the official FIA classification.
* **Retry on busy remote models (Dec 4):** Claude Code made every remote model call (the agent and the judge, RAGAS included) wait 5 seconds and send the same prompt again when Gemini answers with high demand or rate limiting (429, 5xx), with no limit until the user presses Stop, now on every running row and evaluation. Checked with simulated 429 and 503 errors on both the plain and the streamed call, and that other errors (a bad key) still fail at once, and that cancelling ends an endless retry; not yet seen against a real overloaded Gemini. It then made the retries visible in the dashboard: a live "Provider busy" line while the run streams, a reasoning step and a header note on the saved run, and a list under the evaluation for judge retries (try it with `[busy]` in a query on the mock).
* **Evaluation suite choice (Dec 9):** Claude Code added a choice between the LLM judge alone and the full suite (RAGAS + LLM judge) for the post-hoc evaluation, so a batch can be judged with one model call per answer when the RAGAS scores are not needed. Checked with backend unit tests (the judge-only suite never builds the RAGAS components and leaves their scores null with no error), lint and build; not yet run against a real judge model.

### Phase 4: Report Writing, Documentation & Presentation
* **Timeframe:** [e.g., November 25 – December 16]
* **What we did (broadly speaking):** Used AI for grammar checking, improving clarity and flow in our own draft paragraphs, formatting LaTeX tables, and structuring the `README.md` file.
* **Human vs. AI contribution:** All analytical claims, results discussions, and conclusions were written by team members first; AI acted strictly as a copy-editor and formatting assistant.
* **Verification:** Read every edited paragraph line-by-line to ensure no unintended factual changes, overstated claims, or tone shifts were introduced.

---

## 3. Error Analysis & AI Limitations
During the project, we observed several recurring failure modes in AI-generated outputs. Below is a breakdown of the errors encountered and how we resolved them.

### 3.1 Categorization of Observed Errors
1. **Hallucinated References & API Methods:**
   * *Context:* During literature search and coding with newer library versions.
   * *Issue:* The model occasionally cited plausible-sounding papers that did not exist or suggested deprecated function arguments.
   * *Resolution:* Enforced a strict rule to never cite a source without reading the primary PDF and always check official library docs when encountering warnings.
2. **Subtle Data Leakage in Preprocessing:**
   * *Context:* Generating a train/test split and feature scaling pipeline.
   * *Issue:* An AI-suggested snippet applied normalization across the entire dataset prior to splitting into train and test sets.
   * *Resolution:* Caught during code review; refactored the pipeline using `sklearn.pipeline.Pipeline` so scalers fit strictly on training folds.
3. **Overconfident Statistical Interpretation:**
   * *Context:* Asking for feedback on preliminary correlation results.
   * *Issue:* The AI framed weak correlations as causal relationships.
   * *Resolution:* Rewrote the Results and Limitations sections to reflect strict statistical caveats and potential confounding variables.

### 3.2 Overall Limitations of AI in Our Workflow
* **Context Window & Project Scope:** AI tools struggled to maintain awareness across multiple files in our repository, requiring us to break tasks into isolated, well-scoped subproblems.
* **Domain Nuance:** While effective at standard coding patterns, AI could not judge whether an outlier in our specific dataset was a measurement error or a meaningful domain anomaly—requiring human domain judgment throughout.

---

## 4. Verification Checklist (Team Protocol)
Before committing AI-assisted code or text to the repository, we applied the following checks:
- [x] **Code Execution:** All AI-assisted code runs cleanly from scratch in a fresh virtual environment.
- [x] **Data Integrity:** Input/output row counts and data types are explicitly verified after every transformation.
- [x] **Citation Audit:** 100% of external references have been opened and verified by a team member.
- [ ] **Authorship:** Team members can explain every line of code and every analytical claim during the December 17 presentation.
