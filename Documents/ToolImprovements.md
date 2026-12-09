# Tool improvements

This log records every improvement to the agent's tools (`agent/f1agent/tools.py`, `json_tools.py`, `openf1_tools.py`), to how the agent uses them (system prompt, answer checks in `graph.py`, model call settings in `llms.py`) and to the tool tests (`web/src/data/queries.test.json`). Each entry says what went wrong, how we saw it and what changed, so runs before and after can be compared.

Improvements are grouped under the git tag that marks them (`improvement-N`, an annotated tag on the last commit of the group). New entries go under **Unreleased** until the next tag. To compare a model before and after a tag, run the tool tests (or the preset queries) on both commits.

## Unreleased

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| `sum`, `avg` (new) | Models added and averaged figures by hand | Sums and means over the per Grand Prix breakdowns of `query_updates` | Two math tools, always on: `sum` and `avg` take a list of numbers and return the result with the working; the prompt says never to add or average by hand. Tool tests `t-sum`, `t-avg` | `70da581` |
| `sum`, `avg` | A wrong `numbers` got LangChain's generic validation error, and the model wrote the call as text | Llama 3.2 3B on `t-avg` passed `numbers="query_updates"` (a tool name) with the filters of `query_updates`, then answered with the call as JSON text | `numbers` also accepts a string or strings ("4, 5, 5"); with no number in it the tool says to pass the figures and that it reads no data. Descriptions say to get the figures from the other tools first | `59cfc66` |
| `query_updates` | `reason_category="all"` filtered out every row and returned TOTAL 0 | Llama 3.2 3B on `t-sum` answered 0 for McLaren at the 2025 Australian GP (4 updates) | `all`, `any`, `every`, `*` and empty filters mean no filter; an unknown reason category gets the list of valid ones | `59cfc66` |
| Tool tests | Isolating the tool under test left `sum` and `avg` with no figures | Merging main into the math tools branch: the isolated settings ran math tests on the PDF source with only the math tool on | `t-sum` and `t-avg` run on the JSON data source with its tools on beside the math tool | `a7b5913` |

## improvement-7 (2026-12-09)

Goal re-injection: the original request is re-sent at the tail of every model call, with the fixes found while testing it.

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| ReAct prompt | The agent can drift from the requested metric, team, Grand Prix, season, or filters after tool calls | Tested a three-race Ferrari question on Gemini Flash Lite and Ollama Qwen3.5 4B, with a three-result batch on both and a simulated Gemini retry | LangGraph's per-call prompt ends with one reminder containing the verbatim query and an evidence check. The reminder stays out of saved messages and JSON exports. | `4796e3c` |
| ReAct prompt and tool dispatch | Llama treated the reminder as a new user turn and repeated lookups until the step limit | `f1-agent-runs-2026-12-08-17-20.json` has 18 repeated calls in `t-list-documents` and 16 in `t-read-document`; replaying the tool observations reproduced the effect | Append the reminder to a copy of the last tool result. Skip duplicate tool requests and make one tool-free answer call after a batch of duplicates. Both queries completed with one tool call. | `1554696` |
| Stream cancellation | A provider could keep retrying after the client disconnected | Reproduced on `main` by closing a streaming HTTP connection after a simulated busy response | Cancel the streaming task once and explicitly close the event iterators so LangGraph can stop the provider call. | `926ace2` |
| `list_events` | Llama recounted the event list and answered 23 despite the tool reporting 24 | First completed replay of `t-list-events` from the attached export | The prompt tells the model to use the event total at the start of the result. The replay answered 24 in three steps. | `1554696` |

## improvement-6 (2026-12-08)

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| `query_updates` | Raw rows and repeated PDF paths filled the model context for a simple count | McLaren 2024 returned 14,619 characters for a total of 55 upgrades | Return the total and one optional `group_by` breakdown. Use the FIA collection label in the observation and keep the PDF references in the artifact. The same count now takes 93 characters and retains all 24 references. | `8806e60` |

## improvement-5 (2026-12-08)

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| Tool tests | A test could run a tool unrelated to its question | Llama called `read_document` in `t-pit-stops` with race data on | Enable the target tool for single runs, batches, and retries. The `web_search` test also enables `read_web_page` to open the result. Verified the available tools for all 19 test settings. | `10d0613` |
| OpenF1 driver filter | Reversing the order of the full name hid an existing driver | Isolated `t-pit-stops` sent `Leclerc, Charles` and received a no-match result | Match the given and family names in either order. The rerun called only `pit_stops` and returned Leclerc's stop on lap 15. | `6d035d3` |

## improvement-3 (2026-12-08)

Found by the first batches on improvement-2: Qwen3.5 4B 18 of 19, Llama 3.2 3B 10 of 19 (4 on improvement-1).

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| `position_changes` | The model had to find the worst position in 25 rows | Qwen on `t-position-changes` answered P3: the output listed P9, but it took "lowest" as the smallest number after the start | The first line gives start, finish, best (highest) and worst (lowest) position | `bb54ee1` |
| OpenF1 tools | Cited URLs were invented | Qwen cited `openf1.com/race/2024/italian/...` pages: the API URL was only in the sources, never in the text the model reads | Every output ends with `Source: <API URL>` | `bb54ee1` |
| OpenF1 descriptions | The wrong tool was picked | Llama answered "fastest lap" with `session_result` (it gives a time: the race time) and "lowest running position" with `session_result` | Descriptions and prompt sentences open with the question the tool answers ("Who finished where… It has no lap times", "The fastest lap of a session", "best and worst (lowest) position") | `bb54ee1` |
| `tyre_stints` | The last stint had to be worked out | Llama answered "medium" for the final stint (hard, laps 16 to 53) | The last stint of each driver is marked "final stint" | `bb54ee1` |
| OpenF1 driver filter | A finishing position was passed as a driver | Llama passed driver "2" for "second place", and driver 16 with team "Alpine" | The no-match message says what driver is (car number, surname or code, not a position) and to leave the filters out for every car | `bb54ee1` |
| `read_document`, `read_web_page` | `team` was ignored when `page` came too | Llama called `read_web_page(team="Aston Martin", page=1)` and got the cover | `team` wins over `page` | `01a1ed5` |
| `read_event` | The JSON path had to be found first | Llama invented `Data/Extracted/2025/Monaco/front-corner-update.json` in every batch | Takes `season`, `grand_prix`, `team`; `path` optional. Ambiguous or unknown Grand Prix get the list of events | `01a1ed5` |
| Tool tests | `t-read-event` needed two calls | Follows the change above | `minSteps` 3 | `01a1ed5` |
| Tool tests | `t-list-events` asked a question `query_updates` answers better | Llama answered "which team declared the most updates at the 2025 Australian GP" with `query_updates`, the right tool for a count, and the test marked it as not calling the tool | New question only `list_events` answers: how many 2025 events the extracted data covers (24; `query_updates` counts 22 Grand Prix with updates) | `003260f` |

## improvement-2 (2026-12-04)

Found by two more Llama 3.2 3B batches on improvement-1. From here on tools take what a person would say (a team name, a season and a Grand Prix) instead of ids to look up first, so step counts and latency are not comparable with improvement-1.

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| `read_document`, `read_web_page` | The page index showed table header words, quoted as data | Llama 3.2 3B batch after improvement-1: it read page 1 and answered "Primary reason Geometric" from the index line of pages 4 and 7 (layout mode puts the header right after the team name) | Each index line is the page heading only (its first lines, stopping at the table header), e.g. "p.4: SCUDERIA FERRARI" | `8741c74` |
| `read_document`, `read_web_page` | Reading a team's submission took two calls (index, then the page) | Llama 3.2 3B made one call in all 19 runs: it read the cover and invented the rest | New `team` argument returns all the pages of that team (each page belongs to the last team heading before it; checked on the 710 team entries of the extracted JSON: all found, on the right pages) | `d0eeaeb` |
| OpenF1 tools | Every tool needed a `session_key` from `find_sessions` first | Llama 3.2 3B wrote `"session_key": find_sessions(…)` instead of chaining the calls (10 of 11 OpenF1 tests) | The 11 session tools take `season`, `grand_prix`, `session_name` (default Race); `session_key` stays optional. Ambiguous names, missing sessions and rescheduled races are handled | `e2ec787` |
| Tool tests | `minSteps` assumed the two-call chains | Follows the two changes above | `minSteps` 3 for `t-read-document`, `t-read-web-page` and the OpenF1 tests, 5 for `t-web-search` | `ab08194` |

Seen in the same batch, not a tool problem: Llama 3.2 3B made exactly one tool call in all 19 runs and answered from it, even when it was an error or a list of suggested paths. 4 of 19 answers held the verified value (none of the tests that need two calls).

## improvement-1 (2026-12-04)

Found by the first tool test batches (Llama 3.2 3B and Qwen3.5 4B on Ollama, 19 tool tests).

| Area | Problem | How we saw it | Change | Commit |
| --- | --- | --- | --- | --- |
| `starting_grid` | Returned no grid for a race | OpenF1 files the grid under the qualifying session; checked on the API while writing `t-starting-grid` | Given a race or sprint, falls back to the Qualifying or Sprint Qualifying of the same meeting | `541fdb3` |
| Ollama model calls | One call ran for over 12 minutes | Llama 3.2 3B on `t-read-document`: 8,600+ tokens in one turn, 121 tool calls (an invented path, pages 1 to 120) | `num_predict` defaults to 4096 (per model in `models.json`); a cut reply is reported as incomplete | `5b99d81` |
| `read_document`, `read_web_page` | Models stopped at the cover page | Llama read page 1 only and said Ferrari declared nothing | Every page read ends with a short index of the document's other pages | `202d420` |
| `read_document`, `read_event` | Invented paths ended the search | Llama asked for `Data/Extracted/2025/Monaco/front-corner-update.json` | A path that does not exist gets the 3 closest existing paths | `202d420` |
| System prompt (web) | Search found the PDF, the model never opened it | Llama on `t-web-search` answered "not found" with the fia.com PDF in the results | Rule: a search snippet is not the document; open the most relevant result before saying the data is unavailable | `82b34dd` |
| Final answer | A tool call written as JSON text was shown as the answer | Llama on 10 of 11 OpenF1 tests wrote `{"name": …, "parameters": …}` with another call as `session_key` | Such a reply is reported as "No answer", with the reply quoted | `82b34dd` |
| `read_document`, `read_web_page` | The wrong table column was quoted | Qwen quoted the start of "Brief description" as the "Geometric differences" (plain extraction runs the cells together) | Pages are extracted in pypdf's layout mode, columns kept apart; plain text when layout mode loses text (69 of 819 pages, mostly covers) | `147c2fe` |
| Tool tests | `t-read-document` needed `list_documents` too | Review of the Llama batch | The question gives the PDF path | `3143b32` |
| Tool tests | `t-read-web-page` read the local copy | Qwen called `read_document` instead of `read_web_page` | Web tests run without the PDF tools | `74fd6c0` |

Still open after improvement-1:

- Small models struggle with the two-step OpenF1 chain (`find_sessions`, then the tool with its `session_key`). Letting the OpenF1 tools take a season and Grand Prix instead would remove it.
- The provisional accuracy check (answer contains the expected value) scored the wrong Ferrari quote as correct: read the answers, or turn on the judge.
- The extracted JSON of the 2024 Australian GP has no Red Bull entry, while page 2 of the PDF reads "No updates submitted".
