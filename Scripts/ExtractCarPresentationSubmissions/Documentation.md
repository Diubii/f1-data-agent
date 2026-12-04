# FIA Car Presentation Submissions: PDF to JSON

Turns the PDFs downloaded by `DownloadCarPresentationSubmissions` into one JSON file per Grand Prix, with the updates of each team.

## Setup and usage

Uses the same venv as the downloader, plus `pdfplumber`:

```bash
python3 -m venv Scripts/.venv
Scripts/.venv/bin/pip install pdfplumber
```

From the repository root:

```bash
# every PDF in Data/UpdateData (batch)
Scripts/.venv/bin/python Scripts/ExtractCarPresentationSubmissions/ExtractCarPresentationSubmissions.py

# some files or folders (folders are searched recursively)
Scripts/.venv/bin/python Scripts/ExtractCarPresentationSubmissions/ExtractCarPresentationSubmissions.py Data/UpdateData/2025

# a single PDF to a chosen file
Scripts/.venv/bin/python Scripts/ExtractCarPresentationSubmissions/ExtractCarPresentationSubmissions.py <pdf> -o out.json
```

Each PDF becomes `Data/Extracted/<season>/<pdf name>.json`. A PDF that fails does not stop the batch; the exit code is 1 if any failed.

## Warnings

After each file the script prints `[WARN]` lines for what needs a human check:

| Warning | Meaning |
| --- | --- |
| `content is an image, no text to read` | The team pasted its table as a picture: transcribe it into `ManualEntries.json` |
| `no update table found` | The page has text but no table was recognised |
| `says 'no updates' but a table was read` | Contradiction on the page |
| `item numbers are not 1..N` | Gaps or repeats in the numbering (often in the PDF itself): fix it in `ManualEntries.json` |
| `item N: empty <fields>` | A cell came out empty |
| `unknown team` | A team name not in `TEAM_PATTERNS` |

The last full run (68 PDFs, 2024 to 2026) ends with no warnings: the numbering quirks in the documents are fixed in `ManualEntries.json`.

Not every problem raises a warning: a row the team left without a number is read as the continuation of the item above it. Such tables are fixed by hand too.

## Manual entries

`ManualEntries.json` holds team pages the script cannot read correctly, transcribed or fixed by hand, keyed by PDF file name and team id. On every run the script replaces that team's updates with the hand version and adds `manualEntry` (a note on what was fixed). Today:

- Tables pasted as images: Williams 2024 Las Vegas ("No updates submitted") and Williams 2026 Australia (4 updates).
- Numbering printed wrong, renumbered 1..N with the printed number in `itemAsPrinted`: Racing Bulls 2024 Saudi Arabia (two items 3), Haas 2024 China (1 to 4, then 12), Red Bull 2025 Australia and Aston Martin 2026 Australia (gaps).
- Rows merged by the script, split again: Red Bull 2025 Great Britain and 2026 Austria (a row with no number), Mercedes 2024 Great Britain (the numbers' font has wrong vertical metrics, so they were read one row low).

## How it reads the tables

The tables come from Word/Excel with merged cells, so text extraction alone mixes the columns. The script reads the drawn borders instead:

1. Columns: vertical rulings that cover at least 75% of the table height (borders are thin filled or outlined rectangles; light cell backgrounds and white grid lines are ignored).
2. Rows: horizontal rulings crossing the number column. The table edges also count, for tables continued from the previous page.
3. Each cell is the text inside its box. In a column with no ruling at the top of a row, the cell is merged with the row above: the value is copied and noted in `mergedFrom`.
4. A row without a number continues the last item; a numbered row with every cell empty is dropped.

A team page starts with `Car Presentation – <Grand Prix>` followed by the team name, or (some 2024 documents) with the team name alone.

## JSON fields (`schema: f1-car-presentation/v1`)

| Field | Meaning |
| --- | --- |
| `source.file`, `source.path` | The PDF the data comes from |
| `season` | Championship year (from the folder name) |
| `event` | Grand Prix as printed on the cover, e.g. `2025 BAHRAIN GRAND PRIX` |
| `eventDates` | Race weekend dates as printed |
| `documentNumber` | FIA document number of the weekend |
| `publishedDate`, `publishedTime` | When the FIA published the document (ISO date, local time as printed) |
| `teams[]` | One entry per team page, in document order |
| `teams[].team` | Stable team id: `red-bull`, `ferrari`, `mercedes`, `mclaren`, `aston-martin`, `alpine`, `williams`, `racing-bulls`, `haas`, `sauber`, `audi`, `cadillac` |
| `teams[].teamLabel` | Short display name |
| `teams[].teamNameAsPrinted` | Team name exactly as on the page (sponsors change between seasons) |
| `teams[].pages` | 1-based PDF pages of the team, diagram pages included: cite these as sources |
| `teams[].noUpdates` | The team declared no updates for this event |
| `teams[].updates[]` | One entry per table row |
| `item` | Position of the update in the team's list, 1..N |
| `itemAsPrinted` | Only when the PDF prints another number than `item`: that number, or `null` when the row has none |
| `component` | Updated component (`Floor Edge`, `Rear Wing`…) |
| `reason` | Primary reason for the update, as printed |
| `reasonCategory` | Part before the dash: `Performance`, `Circuit specific`, `Reliability`, `Other`; free text when the team wrote something else |
| `reasonDetail` | Part after the dash (`Flow Conditioning`, `Drag Range`…), `null` if none |
| `geometricDifferences` | Geometric differences compared to the previous version |
| `description` | How the update works |
| `teams[].manualEntry` | Present only when the team was transcribed by hand from `ManualEntries.json`: why and from which page |
| `mergedFrom` | Only when a cell was merged with rows above: `{ "<field>": <item that holds the text> }`. The text is copied, so each item is complete on its own |

Not extracted: the car diagrams (images with the changed parts circled); their page numbers are in `pages`.
