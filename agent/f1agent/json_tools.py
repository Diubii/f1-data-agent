"""Tools over the extracted JSON (Data/Extracted, schema f1-car-presentation/v1).

The extractor (Scripts/ExtractCarPresentationSubmissions) turns each FIA PDF into one JSON file per
Grand Prix. With these tools the agent reads structured rows instead of raw PDF text: counting is done
here, not by the model, and every row keeps the PDF path and page so answers stay traceable to the
FIA document.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, get_args

from langchain_core.tools import tool

from .config import EXTRACTED_DIR, REPO_ROOT
from .tools import did_you_mean

SEASONS = (2024, 2025, 2026)
MAX_SOURCES = 30
GroupBy = Literal["grand_prix", "team", "season", "reason", "component"]
TEAMS = (
    "red-bull, ferrari, mercedes, mclaren, aston-martin, alpine, williams, racing-bulls, haas, sauber, audi, cadillac"
)


@lru_cache(maxsize=1)
def _events() -> tuple[dict[str, Any], ...]:
    """Every extracted event, oldest first, with its repo-relative JSON path."""
    events = []
    for season in SEASONS:
        folder = EXTRACTED_DIR / str(season)
        for file in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            data = json.loads(file.read_text(encoding="utf-8"))
            data["jsonPath"] = file.relative_to(REPO_ROOT).as_posix()
            events.append(data)
    return tuple(events)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _team_matches(team: dict[str, Any], wanted: str) -> bool:
    w = _norm(wanted)
    return bool(w) and any(w in _norm(team.get(k) or "") for k in ("team", "teamLabel", "teamNameAsPrinted"))


def _event_name(event: dict[str, Any]) -> str:
    return event.get("event") or Path(event["source"]["file"]).stem


def _grand_prix_group(event: dict[str, Any]) -> str:
    season, name = str(event["season"]), _event_name(event)
    return name if name.startswith(season) else f"{season} {name}"


def _update_group(group_by: GroupBy, event: dict[str, Any], team: dict[str, Any], update: dict[str, Any]) -> str:
    match group_by:
        case "grand_prix":
            return _grand_prix_group(event)
        case "team":
            return team["team"]
        case "season":
            return str(event["season"])
        case "reason":
            return update.get("reasonCategory") or "unspecified"
        case "component":
            return (update.get("component") or "").strip().casefold() or "unspecified"


def _filter_events(season: int | None, grand_prix: str | None) -> list[dict[str, Any]]:
    events = [e for e in _events() if season is None or e.get("season") == season]
    if grand_prix:
        g = _norm(grand_prix)
        events = [e for e in events if g in _norm(_event_name(e)) or g in _norm(e["source"]["file"])]
    return events


def _source(event: dict[str, Any], team: dict[str, Any]) -> dict[str, Any]:
    pages = team.get("pages") or []
    src: dict[str, Any] = {
        "label": f"{_event_name(event)}, {team.get('teamLabel') or team.get('team')}",
        "path": event["source"]["path"],
    }
    if pages:
        src["page"] = int(pages[0])
    return src


def _out_of_scope(season: int | None) -> str | None:
    if season is not None and season not in SEASONS:
        return f"Out of scope: only the seasons {', '.join(map(str, SEASONS))} are available."
    return None


@tool(response_format="content_and_artifact")
def list_events(season: int | None = None, grand_prix: str | None = None) -> tuple[str, list[dict[str, Any]]]:
    """List the Grand Prix events available as extracted data, with how many updates each team declared.

    Args:
        season: 2024, 2025 or 2026. Omit to list every season.
        grand_prix: optional case-insensitive filter on the Grand Prix name, e.g. "Monaco".
    """
    if msg := _out_of_scope(season):
        return msg, []
    events = _filter_events(season, grand_prix)
    if not events:
        return "No extracted events found. Run Scripts/ExtractCarPresentationSubmissions to create Data/Extracted.", []
    lines = []
    for e in events:
        counts = ", ".join(
            f"{t['team']} {'none' if t.get('noUpdates') else len(t.get('updates') or [])}" for t in e.get("teams", [])
        )
        lines.append(
            f"- {e['jsonPath']}\n  {_event_name(e)} (published {e.get('publishedDate')}, source {e['source']['path']}): "
            f"{counts}"
        )
    # The counts come from these FIA documents: one source per event, so an answer built on them is traceable.
    sources = [{"label": _event_name(e), "path": e["source"]["path"]} for e in events[:MAX_SOURCES]]
    return f"{len(events)} event(s):\n" + "\n".join(lines), sources


REASON_CATEGORIES = ("Performance", "Circuit specific", "Reliability", "Other")
NO_FILTER = {"", "all", "any", "every", "*"}


def _group_by(value: str | None) -> tuple[GroupBy | None, str | None]:
    """The breakdown to compute, read leniently: small models write "None", "" or "Grand Prix"."""
    if value is None or str(value).strip().lower() in NO_FILTER | {"none", "null", "total"}:
        return None, None
    key = re.sub(r"[\s-]+", "_", str(value).strip().lower())
    key = {"gp": "grand_prix", "race": "grand_prix", "event": "grand_prix", "reason_category": "reason"}.get(key, key)
    if key in get_args(GroupBy):
        return key, None
    return None, f"group_by must be one of {', '.join(get_args(GroupBy))}, or left out for a total only."


def _no_filter(value: str | None) -> str | None:
    return None if value is None or str(value).strip().lower() in NO_FILTER else value


@tool(response_format="content_and_artifact")
def query_updates(
    season: int | None = None,
    team: str | None = None,
    grand_prix: str | list[str] | None = None,
    reason_category: str | None = None,
    component: str | None = None,
    group_by: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Count the declared upgrades that match the filters. Returns the complete total and one optional
    breakdown. Each update is one table row in an FIA submission. The dashboard receives its PDF references.

    Args:
        season: 2024, 2025 or 2026. Omit for every season.
        team: team id or name, one of: red-bull, ferrari, mercedes, mclaren, aston-martin, alpine, williams,
            racing-bulls, haas, sauber, audi, cadillac.
        grand_prix: one Grand Prix, a case-insensitive part of its name, e.g. "Monaco" or "Saudi".
        reason_category: "Performance", "Circuit specific", "Reliability" or "Other" (case-insensitive). Omit
            for every reason.
        component: case-insensitive part of the component name, e.g. "floor" or "rear wing".
        group_by: optional breakdown by grand_prix, team, season, reason (reason category), or component.
            Omit for a total only.
    """
    if msg := _out_of_scope(season):
        return msg, []
    # Small models pass several Grand Prix at once: one total per Grand Prix keeps each figure traceable.
    if isinstance(grand_prix, list):
        if len(grand_prix) > 1:
            return (
                "grand_prix takes one Grand Prix. Call query_updates once per Grand Prix ("
                + ", ".join(repr(g) for g in grand_prix) + "), then combine the totals."
            ), []
        grand_prix = grand_prix[0] if grand_prix else None
    group_by, error = _group_by(group_by)
    if error:
        return error, []
    # Small models write "all" or "" for "no filter": that is no filter, not a value nothing matches.
    team, grand_prix, reason_category, component = (_no_filter(v) for v in (team, grand_prix, reason_category, component))
    if reason_category and not any(_norm(reason_category) in _norm(c) for c in REASON_CATEGORIES):
        return (
            f"No reason category matches '{reason_category}'. Use one of: {', '.join(REASON_CATEGORIES)}, "
            "or leave reason_category out for every reason."
        ), []
    rows: list[tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    # A "no updates" declaration is evidence too: a count of 0 must still point to the page that says so.
    no_update_teams: list[tuple[dict[str, Any], dict[str, Any]]] = []
    teams_seen: set[str] = set()
    events = _filter_events(season, grand_prix)
    for event in events:
        for t in event.get("teams", []):
            if team and not _team_matches(t, team):
                continue
            teams_seen.add(t["team"])
            if t.get("noUpdates") and not t.get("updates"):
                no_update_teams.append((event, t))
            for u in t.get("updates") or []:
                if reason_category and _norm(reason_category) not in _norm(u.get("reasonCategory") or u.get("reason") or ""):
                    continue
                if component and _norm(component) not in _norm(u.get("component") or ""):
                    continue
                rows.append((event, t, u))

    if team and not teams_seen:
        return f"No team matches '{team}'. Team ids: {TEAMS}.", []

    filters = ", ".join(
        f"{k}={v}"
        for k, v in (
            ("season", season),
            ("team", team),
            ("grand_prix", grand_prix),
            ("reason_category", reason_category),
            ("component", component),
        )
        if v is not None
    )
    lines = [f"Filters: {filters or 'none'}", f"TOTAL updates: {len(rows)}"]
    if group_by:
        counts = Counter(_update_group(group_by, e, t, u) for e, t, u in rows)
        if group_by == "grand_prix":
            lines.append(f"Grand Prix with at least one update: {len(counts)}")
            for event, _ in no_update_teams:
                counts.setdefault(_grand_prix_group(event), 0)
            groups = dict.fromkeys(_grand_prix_group(event) for event in events)
            breakdown = [(name, counts[name]) for name in groups if name in counts]
        elif group_by == "season":
            breakdown = sorted(counts.items())
        else:
            breakdown = counts.most_common()
        if group_by == "grand_prix":
            # Those with updates first, as one list: an average per Grand Prix with updates reads its figures here.
            with_updates = [(name, count) for name, count in breakdown if count]
            lines.append("By Grand Prix with at least one update: " + (", ".join(f"{name} {count}" for name, count in with_updates) or "none"))
            if without := [name for name, count in breakdown if not count]:
                lines.append("Grand Prix with no update: " + ", ".join(without))
        else:
            lines.append(f"By {group_by}: " + (", ".join(f"{name} {count}" for name, count in breakdown) or "none"))
    lines.append("Source: FIA Car Presentation Submissions")

    sources: list[dict[str, Any]] = []
    seen: set[tuple[str, int | None]] = set()
    for e, t in [(e, t) for e, t, _ in rows] + no_update_teams:
        src = _source(e, t)
        key = (src["path"], src.get("page"))
        if key not in seen and len(sources) < MAX_SOURCES:
            seen.add(key)
            sources.append(src)
    return "\n".join(lines), sources


@tool(response_format="content_and_artifact")
def read_event(
    season: int | None = None,
    grand_prix: str | None = None,
    team: str | None = None,
    path: str | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Read what a team declared at one Grand Prix in full: components, reasons, geometric differences and
    descriptions. Use it when you need the details, not for counting.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, e.g. "Monaco" or "Australian".
        team: optional team name or id to keep only that team, e.g. "Williams".
        path: instead of season and grand_prix, the repo-relative path of the extracted JSON if you have it.
    """
    if path:
        event = next((e for e in _events() if e["jsonPath"] == path), None)
        if event is None:
            hint = did_you_mean(path, [e["jsonPath"] for e in _events()])
            return f"Not an extracted event path: {path}. Give the season and the Grand Prix instead{hint}", []
    else:
        if season is None or not grand_prix:
            return 'Say which event: season and grand_prix (e.g. 2025, "Monaco").', []
        if msg := _out_of_scope(season):
            return msg, []
        found = _filter_events(season, grand_prix)
        if len(found) != 1:
            names = [_event_name(e) for e in (found or _filter_events(season, None))]
            what = "matches several events" if found else "matches no event"
            return f"'{grand_prix}' {what} in {season}. Events: {', '.join(names)}.", []
        event = found[0]
    teams = [t for t in event.get("teams", []) if not team or _team_matches(t, team)]
    if team and not teams:
        return f"No team matches '{team}' at {_event_name(event)}. Team ids: {TEAMS}.", []
    record = {k: event[k] for k in ("season", "event", "eventDates", "publishedDate") if k in event}
    record["pdf"] = event["source"]["path"]
    record["teams"] = teams
    return json.dumps(record, ensure_ascii=False, indent=1), [_source(event, t) for t in teams[:MAX_SOURCES]]


JSON_TOOLS = [list_events, query_updates, read_event]
