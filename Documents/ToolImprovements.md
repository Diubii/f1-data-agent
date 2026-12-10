# Tool improvements

This log records the improvements to the agent's tools (`agent/f1agent/tools.py`, `json_tools.py`, `openf1_tools.py`, `math_tools.py`) and to how the agent uses them (system prompt in `graph.py`). Each entry says what went wrong, how we saw it and what changed, so runs before and after can be compared.

Improvements are grouped under the git tag that marks them (`improvement-N`, an annotated tag on the last commit of the group), from the first to the latest. New entries go under **Unreleased**, at the end, until the next tag. To compare a model before and after a tag, run the tool tests (or the preset queries) on both commits.

## improvement-1 (2026-12-04)

Found by the first tool test batches (Llama 3.2 3B and Qwen3.5 4B on Ollama, 19 tool tests).

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| `read_document`, `read_web_page` | Models stopped at the cover page | Llama read page 1 only and said Ferrari declared nothing | Every page read ends with a short index of the document's other pages | `202d420` |
| `read_document`, `read_web_page` | The model quoted the wrong column of the submission tables. Each FIA submission is a table with columns such as "Geometric differences" and "Brief description"; pypdf's plain extraction writes a row's cells one after the other on the same line, so the model could not tell where one column ended and the next began | Qwen quoted the start of the "Brief description" cell as if it were the "Geometric differences" cell | Pages are extracted in pypdf's layout mode, which keeps each column at its horizontal position, so the cells of a row stay apart. When layout mode loses text (rotated text: 69 of 819 pages, mostly covers) the plain text is used | `147c2fe` |
| `read_document`, `read_web_page` | Reading a team's submission took two calls (index, then the page) | Llama 3.2 3B made one call in all 19 runs: it read the cover and invented the rest | New `team` argument returns all the pages of that team (each page belongs to the last team heading before it; checked on the 710 team entries of the extracted JSON: all found, on the right pages) | `d0eeaeb` |

## improvement-2 (2026-12-08)

Found by the batches on improvement-1. Tools now take what a person would say (a season, a Grand Prix, a driver name) instead of ids to look up first, compute what a question asks instead of leaving it to the model, and say which question they answer. Step counts and latency are not comparable with improvement-1.

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| OpenF1 tools | Every race data tool (results, laps, pit stops, tyres, weather…) only accepted a `session_key`, an internal OpenF1 number such as 9590. To get it the model first had to call `find_sessions`, read the key in its output, then call the tool with it: two calls in a chain | Llama 3.2 3B never chained the calls: in 10 of 11 OpenF1 tests it wrote the first call inside the second, `"session_key": find_sessions(…)`, as JSON text, so no tool ran | The 11 session tools take the session the way a person names it: `season`, `grand_prix` and `session_name` (default Race), e.g. `pit_stops(season=2024, grand_prix="Italian", driver="Leclerc")`, and find the key themselves. `session_key` stays as an optional alternative. An ambiguous Grand Prix name gets the list of candidates, a missing session says so, and a cancelled and rescheduled race resolves to the one that ran | `e2ec787` |
| `position_changes` | The tool listed every position change of a driver during the race (25 rows for the test) and left the model to find the worst one. "Worst" or "lowest" position means the largest number (P9 is lower than P3), which the model read the other way round | Qwen on `t-position-changes` answered P3: the output listed P9, but it took "lowest" as the smallest number after the start | The first line of the output is the summary the question needs: start, finish, best (highest, smallest number) and worst (lowest, largest number) position | `bb54ee1` |
| OpenF1 descriptions | The model picked the wrong tool, because descriptions said what a tool returns rather than which question it answers | Llama answered "fastest lap" with `session_result`, which gives a time, but the total race time, not a lap time; it also used `session_result` for "lowest running position", which only has the final classification | Descriptions and prompt sentences open with the question the tool answers and say what it does not hold when a neighbour could be mistaken for it: "Who finished where… It has no lap times", "The fastest lap of a session", "best and worst (lowest) position" | `bb54ee1` |
| `tyre_stints` | The tool listed every stint of each driver (compound and laps) and the model had to work out which one was the last | Llama answered "medium" for the final stint, while the last stint in the output was hard, laps 16 to 53 | The last stint of each driver is marked "final stint" in the output, so the answer is read, not deduced | `bb54ee1` |
| OpenF1 driver filter | The `driver` argument identifies a car (car number, surname or three-letter code), but the model used it for a finishing position or mixed driver and team. "Second place" became driver "2", which the tool reads as car number 2, not P2; driver 16 (Leclerc, Ferrari) came with team "Alpine", which matches no car. The tool answered only "no match", so the model did not know what to fix | Llama on the OpenF1 tests | The no-match message explains the argument: driver is a car number, surname or code (e.g. 16, Leclerc, LEC), not a finishing position, and leaving driver and team out returns every car, from which the model can pick the one in a given position | `bb54ee1` |
| `read_event` | Reading the details of a declaration needed the path of its JSON file, which only `list_events` returns: two calls in a chain, and small models guessed the path instead | Llama invented `Data/Extracted/2025/Monaco/front-corner-update.json` in every batch: a path that does not exist, so the read failed | `read_event` takes the event the way a person names it: `season`, `grand_prix` and optionally `team`, e.g. `read_event(season=2025, grand_prix="Monaco", team="Ferrari")`; `path` stays optional. An ambiguous or unknown Grand Prix gets the list of events of that season to pick from | `01a1ed5` |
| OpenF1 driver filter | A driver's full name was matched only in the order "given name, family name". "Charles Leclerc" found car 16; "Leclerc, Charles" or "Leclerc Charles" found nothing, as if the driver had not raced | `t-pit-stops` run with only `pit_stops` on: the model sent `driver="Leclerc, Charles"` and got a no-match result | The filter accepts the given and family names in either order, as well as the car number, surname and code. The rerun called only `pit_stops` and returned Leclerc's stop on lap 15 | `6d035d3` |

## improvement-3 (2026-12-09)

Compact aggregates and math tools: the model gets totals in a few characters and never adds or averages by hand.

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| `query_updates` | Raw rows and repeated PDF paths filled the model context for a simple count | McLaren 2024 returned 14,619 characters for a total of 55 upgrades | Return the total and one optional `group_by` breakdown. Use the FIA collection label in the observation and keep the PDF references in the artifact. The same count now takes 93 characters and retains all 24 references. | `8806e60` |
| `sum`, `avg` (new) | Models added and averaged figures by hand, and made mistakes | Sums and means over the per Grand Prix breakdowns of `query_updates` | We added two math tools, always on: `sum` adds a list of numbers and `avg` averages it, and both return the result with the working. The prompt says never to add or average by hand | `70da581` |

## improvement-4 (2026-12-09)

Goal re-injection: the original request is re-sent at the tail of every model call.

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| ReAct prompt | The agent can drift from the requested metric, team, Grand Prix, season, or filters after tool calls | Tested a three-race Ferrari question on Gemini Flash Lite and Ollama Qwen3.5 4B, with a three-result batch on both and a simulated Gemini retry | LangGraph's per-call prompt ends with one reminder containing the verbatim query and an evidence check. The reminder stays out of saved messages and JSON exports. | `4796e3c` |

## improvement-5 (2026-12-09)

New tools for pace comparisons and ratios: a weekend pace KPI computed in the tool, and the two arithmetic operations the math tools lacked.

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| `supertimes` (new) | Comparing the teams’ pace over a weekend meant one `lap_times` call per session and a division per team, done by the model | `f1-agent-runs-2026-12-09-16-32.json`: Gemini 4 Hydrogen called `lap_times` 30 times and the math tools about 100 times for an upgrade efficiency question; Qwen3.5 4B never called `lap_times` and answered with no pace figure | One race data tool (Timing) computes the supertime, the usual pace KPI for teams: for each team, its best lap of the weekend divided by the fastest lap overall, times 100 (as defined by F1 Data Junkie and Autosport). `sessions="weekend"` uses every session, `"competitive"` only qualifying, sprint and race. The output gives the percentage, the gap in seconds, the driver and the session, and an API URL per session read. Tool test `t-supertimes` (Williams, 2024 Italian GP: 101.225%) | `56f7851` |
| `mul`, `div` (new) | Shares, ratios and percentages had to be worked out by hand: the math tools only added and averaged | The same run: Gemini’s efficiency figures per update are divisions and percentages it had no tool for | Two math tools, always on: `mul` multiplies a list of numbers, `div` divides a dividend by a divisor (division by zero answered with a message). Both accept figures written as text and show the working; the prompt says never to multiply or divide by hand. Tool tests `t-mul` (share of 2026 performance updates, 81.52%) and `t-div` (Red Bull versus Williams updates in 2026, 1.8125); the `mul` test also has `div` | `56f7851` |

## Unreleased

Math tools with small local models: Llama 3.2 3B failed all four math tool tests (`test_imp5_custom_llama3.2-3b.json`). The same four tests, run locally with Llama 3.2 3B before and after: 0/4 pass before, 2/4 after (`t-sum`, `t-div`); `t-avg` and `t-mul` still fail.

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| Agent loop | Llama writes its tool calls as JSON in the reply (sometimes with `"parameters{"`): the run ended in "No answer" | `t-sum` and `t-div`: the answer is a `query_updates` or `read_event` call as text | `text_tool_calls` turns those replies into real calls of tools the run has, repairing the common slips | `6686791` |
| Agent loop | Llama asks for `sum` in the same batch as the `query_updates` calls that give its figures, so it sums guessed numbers (1, 2, 3) | `t-sum`, local rerun | A math call batched with data calls is not run: the model is told to call it again with the figures it now has | `6686791` |
| Agent loop | Llama answers with the calls described in text (`div(43, 32) = 1.34`, "I need to call query_updates") and figures it never fetched | `t-mul`, `t-div` | `described_calls`: the reply is kept and the model is asked to make the calls, up to twice per run | `6686791` |
| `sum`, `avg`, `mul`, `div` | Figures passed as `a`, `b`, `c` failed with "numbers: Field required" | `t-sum`, local rerun | Extra arguments are read as figures, leaving out data filters (`season`, `team`…) | `6686791` |
| `query_updates` | `grand_prix` as a list and `group_by="None"` failed validation | `t-sum`, `t-avg` | `group_by` read leniently (`None`, `Grand Prix`); a one-item list is a Grand Prix, a longer one gets "call query_updates once per Grand Prix" | `6686791` |
| `query_updates` | An average per Grand Prix with updates needs the counts without the zeros | `t-avg`: the model divided 33 by an invented count | The Grand Prix breakdown lists the Grand Prix with updates on one line and those with none on another | `6686791` |
| Tool prompt | The rule "never compute by hand" was ignored after the tool results | `t-avg`: 33 / 12 written as 2.33 | The reminder after each tool batch also says to call the math tools for any arithmetic | `6686791` |
