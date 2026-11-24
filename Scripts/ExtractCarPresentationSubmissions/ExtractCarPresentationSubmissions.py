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
MANUAL_ENTRIES = Path(__file__).resolve().parent / "ManualEntries.json"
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

NO_UPDATES = re.compile(r"\bno (updates?|upgrades?)\b", re.I)
CATEGORIES = {c.lower(): c for c in ("Performance", "Circuit specific", "Reliability", "Other")}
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
    head, sep, tail = re.sub(r"\s+[-\u2013\u2014]\s*|\s*[-\u2013\u2014]\s+", " - ", reason).partition(" - ")
    head = head.strip() if sep else reason
    # Same category, different capitalisation ("Circuit Specific"): use the form on the FIA template.
    head = CATEGORIES.get(head.lower(), head)
    return head, (tail.strip() or None) if sep else None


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


def is_white(obj: dict) -> bool:
    color = obj.get("non_stroking_color") if obj.get("fill") else obj.get("stroking_color")
    values = color if isinstance(color, (list, tuple)) else [color]
    return bool(values) and all(isinstance(v, (int, float)) and v >= 0.95 for v in values)


def rulings(page: pdfplumber.page.Page) -> list[dict]:
    """Edges of drawn lines, thin filled rectangles and outlined rectangles: the table borders.

    Cell background fills are rectangles too; their edges would add false cuts.
    """
    edges = [e for e in page.edges if e.get("object_type") != "rect_edge"]
    for rect in page.rects:
        thin_fill = rect.get("fill") and (rect["width"] <= 2.5 or rect["height"] <= 2.5) and not is_white(rect)
        outlined = rect.get("stroke") and not is_white({"stroking_color": rect.get("stroking_color")})
        if thin_fill or outlined:
            edges.extend(pdfplumber.utils.rect_to_edges(rect))
    return edges


def column_edges(page: pdfplumber.page.Page, bbox: tuple[float, float, float, float]) -> list[float]:
    """x of the vertical rulings that run through (almost) the whole table height."""
    x0, top, x1, bottom = bbox
    segments = sorted(
        (e["x0"], max(e["top"], top), min(e["bottom"], bottom))
        for e in rulings(page)
        if e["orientation"] == "v" and x0 - 4 <= e["x0"] <= x1 + 4 and e["bottom"] > top and e["top"] < bottom
    )
    groups: list[list[tuple[float, float, float]]] = []
    for seg in segments:  # rulings drawn as thin rectangles give two edges a fraction of a point apart
        if groups and seg[0] - groups[-1][-1][0] <= 4:
            groups[-1].append(seg)
        else:
            groups.append([seg])
    xs = []
    for group in groups:
        covered, reach = 0.0, top
        for _, a, b in sorted(group, key=lambda s: s[1]):
            if b > reach:
                covered += b - max(a, reach)
                reach = b
        if covered >= 0.75 * (bottom - top):
            xs.append(sum(s[0] for s in group) / len(group))
    return xs


def row_cuts(page: pdfplumber.page.Page, left: float, right: float, top: float, bottom: float) -> list[float]:
    """y of the horizontal rulings that cross the column [left, right]."""
    return dedupe(
        e["top"]
        for e in rulings(page)
        if e["orientation"] == "h" and e["x0"] <= left + 4 and e["x1"] >= right - 4 and top - 3 <= e["top"] <= bottom + 3
    )


def dedupe(values) -> list[float]:
    """Sort and merge values closer than 4pt (a ruling drawn as a thin rectangle has two edges)."""
    out: list[float] = []
    for v in sorted(values):
        if out and v - out[-1] <= 4:
            continue
        out.append(v)
    return out


def cell_text(page: pdfplumber.page.Page, left: float, top: float, right: float, bottom: float) -> str:
    if right - left < 2 or bottom - top < 2:
        return ""
    # crop keeps characters whose font box pokes slightly past the cell; the inset
    # keeps out text of the neighbouring cells.
    return clean(page.crop((left + 1.5, top + 1.5, right - 1.5, bottom - 1.5)).extract_text())


def parse_table(page: pdfplumber.page.Page, table, previous: list[dict]) -> tuple[list[dict], list[str]]:
    """One team table -> updates, read cell by cell from the table rulings.

    Item rows are the bands between the rulings of the number column. In the other
    columns a missing ruling at the top of a band means the cell is merged with the
    item above: the value is copied and recorded in `mergedFrom`. A band without a
    number continues the last item (a table split across pages). `previous` is the
    list of updates already read for the team, used for that continuation.
    """
    _, top, _, bottom = table.bbox
    xs = column_edges(page, table.bbox)
    if len(xs) != 6:
        return [], [f"page {page.page_number}: expected 5 columns, found {max(len(xs) - 1, 0)}"]
    columns = list(zip(xs, xs[1:]))
    # The table edges count as cuts too: a table continued from the previous page
    # may have no ruling above its first row.
    cuts = [dedupe([top, *row_cuts(page, l, r, top, bottom), bottom]) for l, r in columns]
    bands = list(zip(cuts[0], cuts[0][1:]))

    updates: list[dict] = []
    for band_top, band_bottom in bands:
        number = cell_text(page, columns[0][0], band_top, columns[0][1], band_bottom)
        texts = []
        for (l, r), col_cuts in zip(columns[1:], cuts[1:]):
            starts_here = any(abs(c - band_top) <= 4 for c in col_cuts)
            if not starts_here:
                texts.append(None)  # merged with the cell above
                continue
            end = next((c for c in col_cuts if c > band_top + 4), band_bottom)
            texts.append(cell_text(page, l, band_top, r, end))
        if not number.isdigit():
            joined = " ".join(t for t in texts if t)
            if not joined or re.search(r"updated\s+component|primary reason", joined, re.I):
                continue  # header or empty band
            target = updates or previous
            if target:
                for field, text in zip(FIELDS, texts):
                    if text:
                        target[-1][field] = clean(f"{target[-1][field] or ''} {text}")
            continue
        if all(t == "" for t in texts):
            continue  # numbered but blank row of the form
        update: dict = {"item": int(number)}
        above = updates or previous
        for field, text in zip(FIELDS, texts):
            if text is None and above:
                source = above[-1]
                update[field] = source[field]
                update.setdefault("mergedFrom", {})[field] = source.get("mergedFrom", {}).get(field, source["item"])
            else:
                update[field] = text or ""
        updates.append(update)
    return updates, []


def finish_updates(team: dict) -> list[str]:
    """Split the reason and list what looks wrong in the team's updates."""
    warnings: list[str] = []
    label = team["teamLabel"] or team["teamNameAsPrinted"]
    if not team["noUpdates"] and not team["updates"]:
        if team.pop("_imageOnly", False):
            warnings.append(f"{label}: content is an image, no text to read (pages {team['pages']}): fill in by hand")
        else:
            warnings.append(f"{label}: no update table found (pages {team['pages']})")
    team.pop("_imageOnly", None)
    if team["noUpdates"] and team["updates"]:
        warnings.append(f"{label}: says 'no updates' but a table was read")
    seen = [u["item"] for u in team["updates"]]
    if seen and seen != list(range(1, len(seen) + 1)):
        warnings.append(f"{label}: item numbers are not 1..{len(seen)}: {seen}")
    for u in team["updates"]:
        u["reasonCategory"], u["reasonDetail"] = split_reason(u["reason"])
        empty = [f for f in FIELDS if not u[f]]
        if empty:
            warnings.append(f"{label} item {u['item']}: empty {', '.join(empty)}")
    return warnings


def apply_manual_entries(pdf_name: str, teams: list[dict]) -> None:
    """Replace unreadable team pages with the hand transcription in ManualEntries.json."""
    if not MANUAL_ENTRIES.exists():
        return
    entries = json.loads(MANUAL_ENTRIES.read_text(encoding="utf-8")).get(pdf_name, {})
    for team in teams:
        entry = entries.get(team["team"])
        if entry:
            team["noUpdates"] = entry["noUpdates"]
            team["updates"] = [dict(u) for u in entry["updates"]]
            team["manualEntry"] = entry["note"]
            team.pop("_imageOnly", None)


def team_tables(page: pdfplumber.page.Page) -> list:
    """The update tables of a page: wide tables, top to bottom (text boxes inside cells are skipped)."""
    tables = [t for t in page.find_tables() if t.bbox[2] - t.bbox[0] > 0.5 * page.width]
    return sorted(tables, key=lambda t: t.bbox[1])


def parse_pdf(path: Path) -> tuple[dict, list[str]]:
    warnings: list[str] = []
    with pdfplumber.open(path) as pdf:
        cover = parse_cover(pdf.pages[0])
        teams: list[dict] = []
        for number, page in enumerate(pdf.pages[1:], 2):
            lines = [l.strip() for l in (page.extract_text() or "").splitlines() if l.strip()]
            # A team page starts with "Car Presentation – <GP>" then the team name, or
            # (some 2024 documents) directly with the team name.
            name = None
            if lines and lines[0].startswith("Car Presentation"):
                name = lines[1].strip("* .") if len(lines) > 1 else ""
            elif lines and len(lines[0]) < 60 and canonical_team(lines[0])[0]:
                name = lines[0].strip("* .")
            if name is not None:
                team_id, label = canonical_team(name)
                if team_id is None:
                    warnings.append(f"page {number}: unknown team {name!r}")
                teams.append({
                    "team": team_id,
                    "teamLabel": label,
                    "teamNameAsPrinted": name,
                    "pages": [number],
                    "noUpdates": any(NO_UPDATES.search(l) for l in lines),
                    "updates": [],
                    # Only the title as text, plus an image below it: a pasted screenshot.
                    "_imageOnly": len(lines) <= 2 and any(im["top"] > 100 for im in page.images),
                })
            elif not teams:
                continue
            else:
                teams[-1]["pages"].append(number)  # diagram page, or a table that overflows
            for table in team_tables(page):
                updates, table_warnings = parse_table(page, table, teams[-1]["updates"])
                teams[-1]["updates"].extend(updates)
                warnings.extend(f"{teams[-1]['teamLabel']}: {w}" for w in table_warnings)
        apply_manual_entries(path.name, teams)
        for team in teams:
            warnings.extend(finish_updates(team))

    season = int(path.parent.name) if path.parent.name.isdigit() else None
    return {
        "schema": SCHEMA,
        "source": {"file": path.name, "path": str(path.relative_to(REPO_ROOT)) if path.is_relative_to(REPO_ROOT) else str(path)},
        "season": season,
        **cover,
        "teams": teams,
    }, warnings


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

    failed = warned = warning_count = 0
    for pdf in pdfs:
        try:
            data, warnings = parse_pdf(pdf)
        except Exception as exc:  # keep going: one broken PDF must not stop the batch
            failed += 1
            print(f"[ERROR] {pdf.name}: {exc}", file=sys.stderr)
            continue
        out = args.output or OUTPUT_ROOT / str(data["season"]) / (pdf.stem + ".json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        total = sum(len(t["updates"]) for t in data["teams"])
        print(f"[OK] {pdf.name}: {len(data['teams'])} teams, {total} updates")
        for w in warnings:
            print(f"    [WARN] {w}")
        warned += bool(warnings)
        warning_count += len(warnings)

    print(f"\nDone: {len(pdfs) - failed} converted, {failed} failed, {warning_count} warnings in {warned} files -> {OUTPUT_ROOT}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
