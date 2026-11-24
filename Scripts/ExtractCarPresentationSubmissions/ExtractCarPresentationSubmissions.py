"""Convert an FIA "Car Presentation Submissions" PDF into JSON, grouped by team.

Usage (from the repository root):
    Scripts/.venv/bin/python Scripts/ExtractCarPresentationSubmissions/ExtractCarPresentationSubmissions.py            # every PDF in Data/UpdateData
    Scripts/.venv/bin/python Scripts/ExtractCarPresentationSubmissions/ExtractCarPresentationSubmissions.py <pdf|folder> ...
    Scripts/.venv/bin/python Scripts/ExtractCarPresentationSubmissions/ExtractCarPresentationSubmissions.py <pdf> -o <json>

Each PDF becomes Data/Extracted/<season>/<pdf name>.json.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import pdfplumber

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
INPUT_ROOT = REPO_ROOT / "Data" / "UpdateData"
OUTPUT_ROOT = REPO_ROOT / "Data" / "Extracted"
SCHEMA = "f1-car-presentation/v1"

# Canonical team ids. Order matters: "racing bulls" must win over "red bull".
TEAM_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("racing-bulls", "Racing Bulls", re.compile(r"racing bulls|visa cash app rb|\brb\b", re.I)),
    ("red-bull", "Red Bull Racing", re.compile(r"red bull", re.I)),
    ("mclaren", "McLaren", re.compile(r"mclaren", re.I)),
    ("ferrari", "Ferrari", re.compile(r"ferrari", re.I)),
    ("mercedes", "Mercedes", re.compile(r"mercedes", re.I)),
    ("aston-martin", "Aston Martin", re.compile(r"aston martin", re.I)),
    ("alpine", "Alpine", re.compile(r"alpine", re.I)),
    ("haas", "Haas", re.compile(r"haas", re.I)),
    ("williams", "Williams", re.compile(r"williams", re.I)),
    ("sauber", "Sauber", re.compile(r"sauber|kick|stake", re.I)),
    ("audi", "Audi", re.compile(r"audi", re.I)),
    ("cadillac", "Cadillac", re.compile(r"cadillac", re.I)),
]

NO_UPDATES = re.compile(r"no updates submitted", re.I)
FIELDS = ("component", "reason", "geometricDifferences", "description")


def clean(text: str | None) -> str:
    """Join wrapped lines and collapse whitespace."""
    return re.sub(r"\s+", " ", text or "").strip()


def canonical_team(name: str) -> tuple[str | None, str | None]:
    for team_id, label, pattern in TEAM_PATTERNS:
        if pattern.search(name):
            return team_id, label
    return None, None


def split_reason(reason: str) -> tuple[str, str | None]:
    """'Performance - Flow Conditioning' -> ('Performance', 'Flow Conditioning')."""
    head, sep, tail = reason.partition(" - ")
    return (head.strip(), tail.strip() or None) if sep else (reason, None)


def parse_cover(page: pdfplumber.page.Page) -> dict:
    text = page.extract_text() or ""
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    # The cover is a two-column layout: "Document" and "Date" share lines with "From" and "To".
    doc = re.search(r"\bDocument\s+(\d+)", text)
    date = re.search(r"\bDate\s+(\d{1,2} \w+ \d{4})", text)
    time = re.search(r"\bTime\s+(\d{1,2}:\d{2})", text)
    iso = None
    if date:
        try:
            iso = datetime.strptime(date.group(1), "%d %B %Y").date().isoformat()
        except ValueError:
            pass
    return {
        "event": lines[0] if lines else None,
        "eventDates": lines[1] if len(lines) > 1 else None,
        "documentNumber": int(doc.group(1)) if doc else None,
        "publishedDate": iso,
        "publishedTime": time.group(1) if time else None,
    }


def parse_table(table: list[list[str | None]]) -> list[dict]:
    """Rows of the team table -> list of updates.

    pdfplumber returns one row per text line inside tall cells: a row whose first
    cell is a number starts a new update, the following rows (first cell None)
    continue its cells. A description cell that is None on a numbered row is a
    merged cell shared with the update above.
    """
    updates: list[dict] = []
    starts: list[int] = []  # cell index where each field begins, from the first numbered row
    for row in table:
        first = clean(row[0]) if row else ""
        if first.isdigit():
            filled = [i for i, c in enumerate(row) if c is not None]
            if not starts:
                starts = filled[1:5]
            values = {f: [] for f in FIELDS}
            missing_description = True
            for i, cell in enumerate(row[1:], 1):
                if cell is None:
                    continue
                field = FIELDS[min(sum(1 for s in starts if s <= i) - 1, 3)]
                if field == "description":
                    missing_description = False
                if clean(cell):
                    values[field].append(clean(cell))
            update = {"item": int(first), **{f: " ".join(v) for f, v in values.items()}}
            if missing_description and updates:
                update["description"] = None
                update["sharedDescriptionWith"] = updates[-1].get("sharedDescriptionWith", updates[-1]["item"])
            updates.append(update)
        elif updates and starts:
            for i, cell in enumerate(row):
                if cell is None or not clean(cell) or i < starts[0]:
                    continue
                field = FIELDS[min(sum(1 for s in starts if s <= i) - 1, 3)]
                updates[-1][field] = clean(f"{updates[-1][field] or ''} {cell}")

    by_item = {u["item"]: u for u in updates}
    for u in updates:
        if "sharedDescriptionWith" in u:
            u["description"] = by_item[u["sharedDescriptionWith"]]["description"]
        category, detail = split_reason(u["reason"])
        u["reasonCategory"], u["reasonDetail"] = category, detail
    return updates


def parse_pdf(path: Path) -> dict:
    with pdfplumber.open(path) as pdf:
        cover = parse_cover(pdf.pages[0])
        teams: list[dict] = []
        for number, page in enumerate(pdf.pages[1:], 2):
            lines = [l.strip() for l in (page.extract_text() or "").splitlines() if l.strip()]
            if lines and lines[0].startswith("Car Presentation"):
                name = lines[1].strip("* .") if len(lines) > 1 else ""
                team_id, label = canonical_team(name)
                team = {
                    "team": team_id,
                    "teamLabel": label,
                    "teamNameAsPrinted": name,
                    "pages": [number],
                    "noUpdates": any(NO_UPDATES.search(l) for l in lines),
                    "updates": [],
                }
                for table in page.extract_tables():
                    if table and len(table[0]) > 4:
                        team["updates"].extend(parse_table(table))
                teams.append(team)
            elif teams and not lines:
                teams[-1]["pages"].append(number)  # diagram page of the team above
            elif teams:
                # A table that overflows onto the next page.
                for table in page.extract_tables():
                    if table and len(table[0]) > 4:
                        teams[-1]["updates"].extend(parse_table(table))
                teams[-1]["pages"].append(number)

    season = int(path.parent.name) if path.parent.name.isdigit() else None
    return {
        "schema": SCHEMA,
        "source": {"file": path.name, "path": str(path.relative_to(REPO_ROOT)) if path.is_relative_to(REPO_ROOT) else str(path)},
        "season": season,
        **cover,
        "teams": teams,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "paths", type=Path, nargs="*", default=[INPUT_ROOT],
        help="PDF files or folders (searched recursively). Default: Data/UpdateData",
    )
    parser.add_argument("-o", "--output", type=Path, help="output file, only with a single PDF")
    args = parser.parse_args()

    pdfs: list[Path] = []
    for p in args.paths:
        p = p.resolve()
        pdfs.extend(sorted(p.rglob("*.pdf")) if p.is_dir() else [p])
    if not pdfs:
        print("No PDF found.", file=sys.stderr)
        return 1
    if args.output and len(pdfs) > 1:
        parser.error("-o works with a single PDF only")

    failed = 0
    for pdf in pdfs:
        try:
            data = parse_pdf(pdf)
        except Exception as exc:  # keep going: one broken PDF must not stop the batch
            failed += 1
            print(f"[ERROR] {pdf.name}: {exc}", file=sys.stderr)
            continue
        out = args.output or OUTPUT_ROOT / str(data["season"]) / (pdf.stem + ".json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        total = sum(len(t["updates"]) for t in data["teams"])
        unknown = [t["teamNameAsPrinted"] for t in data["teams"] if t["team"] is None]
        warn = f"  [WARN] unknown teams: {unknown}" if unknown else ""
        print(f"[OK] {pdf.name}: {len(data['teams'])} teams, {total} updates{warn}")

    print(f"\nDone: {len(pdfs) - failed} converted, {failed} failed -> {OUTPUT_ROOT}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
