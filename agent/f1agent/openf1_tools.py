"""Race data tools over the OpenF1 API (https://openf1.org): sessions, results, timing, strategy, conditions.

They are optional, like web search: a run gets them only with "Race data" on. The FIA documents stay the
only source for upgrades; these tools add what happened on track. Every call returns the API URL it read
as its source, so each figure stays traceable.

OpenF1 allows 3 requests per second and 30 per minute without an account: the client spaces its requests,
waits and retries when it is throttled, and caches every response (historical data does not change).
"""

from __future__ import annotations

import functools
import re
import statistics
import threading
import time
from collections import deque
from functools import lru_cache
from typing import Any, Literal

import httpx
from langchain_core.tools import tool

API = "https://api.openf1.org/v1"
SEASONS = (2024, 2025, 2026)
MAX_ROWS = 80

ToolOutput = tuple[str, list[dict[str, Any]]]


class OpenF1Error(Exception):
    pass


# ---------------------------------------------------------------- HTTP client


class _Throttle:
    """At most 3 requests per second and 30 per minute, shared by every thread (tools run in parallel)."""

    def __init__(self, per_second: int = 3, per_minute: int = 30) -> None:
        self.per_second, self.per_minute = per_second, per_minute
        self.sent: deque[float] = deque()
        self.lock = threading.Lock()

    def wait(self) -> None:
        with self.lock:
            while True:
                now = time.monotonic()
                while self.sent and now - self.sent[0] >= 60:
                    self.sent.popleft()
                last_second = sum(1 for t in self.sent if now - t < 1)
                if len(self.sent) < self.per_minute and last_second < self.per_second:
                    self.sent.append(now)
                    return
                if len(self.sent) >= self.per_minute:
                    delay = 60 - (now - self.sent[0])
                else:
                    delay = 1 - (now - self.sent[-last_second])
                time.sleep(max(delay, 0.05))


_throttle = _Throttle()


@lru_cache(maxsize=256)
def _get_cached(url: str) -> tuple[dict[str, Any], ...]:
    for attempt in range(4):
        _throttle.wait()
        try:
            res = httpx.get(url, timeout=30, headers={"User-Agent": "f1-data-agent"})
        except httpx.HTTPError as exc:
            if attempt == 3:
                raise OpenF1Error(f"OpenF1 could not be reached: {exc}") from exc
            time.sleep(1)
            continue
        if res.status_code == 429:  # throttled anyway (another client on the same IP): wait and retry
            time.sleep(20 if "minute" in res.text else 1.5)
            continue
        if res.status_code == 404 or (res.status_code == 200 and '"No results found."' in res.text[:200]):
            return ()
        if res.status_code >= 400:
            raise OpenF1Error(f"OpenF1 answered HTTP {res.status_code}: {res.text[:200]}")
        data = res.json()
        return tuple(data) if isinstance(data, list) else ()
    raise OpenF1Error("OpenF1 is rate limiting requests; try again in a minute.")


def _get(endpoint: str, **params: Any) -> tuple[list[dict[str, Any]], str]:
    """Rows of one endpoint and the URL they came from. Keys ending in an operator (`position<`) keep it."""
    parts = []
    for key, value in params.items():
        if value is None:
            continue
        op = "="
        for suffix, sym in (("__lte", "<="), ("__gte", ">="), ("__lt", "<"), ("__gt", ">")):
            if key.endswith(suffix):
                key, op = key[: -len(suffix)], sym
                break
        parts.append(f"{key}{op}{value}")
    url = f"{API}/{endpoint}" + ("?" + "&".join(parts) if parts else "")
    return list(_get_cached(url)), url


def _source(label: str, url: str) -> dict[str, Any]:
    return {"label": f"OpenF1: {label}", "url": url}


def _guard(fn):
    """Errors become an observation the model can read, never an exception that ends the run."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> ToolOutput:
        try:
            text, sources = fn(*args, **kwargs)
        except OpenF1Error as exc:
            return str(exc), []
        # The URL goes in the text too: the model cites only what it reads, and invented URLs otherwise.
        urls = [src["url"] for src in sources if src.get("url")]
        return (text + "\n\nSource: " + ", ".join(urls) if urls else text), sources

    return wrapper


# ---------------------------------------------------------------- sessions and drivers


def _norm(text: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


@lru_cache(maxsize=512)
def _session(session_key: int) -> dict[str, Any] | None:
    rows, _ = _get("sessions", session_key=session_key)
    return rows[0] if rows else None


@lru_cache(maxsize=16)
def _meetings(season: int) -> tuple[dict[str, Any], ...]:
    rows, _ = _get("meetings", year=season)
    return tuple(rows)


def _session_label(session_key: int) -> str:
    s = _session(session_key)
    if not s:
        return f"session {session_key}"
    meeting = next((m for m in _meetings(s["year"]) if m["meeting_key"] == s["meeting_key"]), None)
    name = meeting["meeting_name"] if meeting else s.get("location", "")
    return f"{s['year']} {name}, {s['session_name']}"


def _check_session(session_key: int) -> str | None:
    s = _session(session_key)
    if s is None:
        return f"No session with session_key {session_key}."
    if s["year"] not in SEASONS:
        return f"Out of scope: session {session_key} is from {s['year']}; only {', '.join(map(str, SEASONS))} are available."
    return None


@lru_cache(maxsize=128)
def _drivers(session_key: int) -> dict[int, dict[str, Any]]:
    rows, _ = _get("drivers", session_key=session_key)
    return {r["driver_number"]: r for r in rows}


def _who(session_key: int, number: Any) -> str:
    if number is None:
        return "-"
    d = _drivers(session_key).get(number)
    return f"#{number} {d['full_name']} ({d['team_name']})" if d else f"#{number}"


def _numbers(session_key: int, driver: str | None, team: str | None) -> set[int] | None:
    """The car numbers a driver/team filter means in this session; None when there is no filter."""
    if not driver and not team:
        return None
    wanted_driver = _norm(driver)
    wanted_team = _norm(team)
    found = set()
    for number, d in _drivers(session_key).items():
        if driver:
            first, last = _norm(d.get("first_name")), _norm(d.get("last_name"))
            identifiers = (
                str(number), _norm(d.get("full_name")), last, _norm(d.get("name_acronym")), first + last, last + first,
            )
            if not wanted_driver or wanted_driver not in identifiers:
                continue
        if team and wanted_team not in _norm(d.get("team_name")):
            continue
        found.add(number)
    return found


def _no_match(driver: str | None, team: str | None) -> str:
    what = " and ".join(x for x in (f"driver {driver!r}" if driver else "", f"team {team!r}" if team else "") if x)
    return (
        f"No car matches {what} in this session's entry list. Use the number on the car, a driver name or a three-letter code "
        "(e.g. 16, Charles Leclerc, LEC). Leave driver and team out to get every car."
    )


def _time(seconds: Any) -> str:
    if not isinstance(seconds, (int, float)):
        return "-"
    h, rest = divmod(float(seconds), 3600)
    m, s = divmod(rest, 60)
    return f"{int(h)}:{int(m):02d}:{s:06.3f}" if h else f"{int(m)}:{s:06.3f}" if m else f"{s:.3f}"


def _gap(value: Any) -> str:
    if isinstance(value, (int, float)):
        return "leader" if value == 0 else f"+{value:.3f}s"
    return str(value) if value is not None else "-"


def _gp_matches(session: dict[str, Any], meetings: dict[int, dict[str, Any]], grand_prix: str) -> bool:
    """The session belongs to the Grand Prix named by its meeting name, circuit, city or country."""
    g = _norm(grand_prix.lower().replace("grand prix", "").replace(" gp", ""))
    fields = (
        meetings.get(session["meeting_key"], {}).get("meeting_name"),
        session.get("circuit_short_name"),
        session.get("location"),
        session.get("country_name"),
    )
    return bool(g) and any(g in _norm(v) for v in fields)


def _resolve_session(
    session_key: int | None, season: int | None, grand_prix: str | None, session_name: str | None
) -> tuple[int, str | None]:
    """The session a tool reads, given as season + Grand Prix + session name (how a person names it) or
    as a session_key. Returns the key and, when it cannot be found, a message saying why."""
    if session_key is None:
        if season is None or not grand_prix:
            return 0, 'Say which session: season, grand_prix and session_name (e.g. 2024, "Italian", "Race").'
        if season not in SEASONS:
            return 0, f"Out of scope: only the seasons {', '.join(map(str, SEASONS))} are available."
        rows, _ = _get("sessions", year=season)
        meetings = {m["meeting_key"]: m for m in _meetings(season)}
        name = session_name or "Race"
        found = [r for r in rows if _gp_matches(r, meetings, grand_prix) and _norm(r.get("session_name")) == _norm(name)]
        live = [r for r in found if not r.get("is_cancelled")] or found  # a cancelled date may have been rescheduled
        events = {meetings.get(r["meeting_key"], {}).get("meeting_name", r.get("location")) for r in live}
        if not live:
            names = sorted({m["meeting_name"] for m in meetings.values() if "Grand Prix" in m.get("meeting_name", "")})
            return 0, f"No {season} {name} session for '{grand_prix}'. Grand Prix of {season}: {', '.join(names)}."
        if len(events) > 1:
            return 0, f"'{grand_prix}' matches several {season} Grand Prix: {', '.join(sorted(events))}. Name one."
        session_key = live[0]["session_key"]
    return session_key, _check_session(session_key)


@tool(response_format="content_and_artifact")
@_guard
def find_sessions(season: int, grand_prix: str | None = None, session_name: str | None = None) -> ToolOutput:
    """List the sessions of a season (Grand Prix weekends), with their dates and session_key.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: optional filter on the Grand Prix, circuit, city or country, e.g. "Monza", "Italian", "Japan".
        session_name: optional filter: Practice 1, Practice 2, Practice 3, Sprint Qualifying, Sprint, Qualifying, Race.
    """
    if season not in SEASONS:
        return f"Out of scope: only the seasons {', '.join(map(str, SEASONS))} are available.", []
    rows, url = _get("sessions", year=season)
    meetings = {m["meeting_key"]: m for m in _meetings(season)}
    if grand_prix:
        rows = [r for r in rows if _gp_matches(r, meetings, grand_prix)]
    if session_name:
        rows = [s for s in rows if _norm(session_name) == _norm(s.get("session_name"))]
    if not rows:
        return f"No {season} session matches.", [_source(f"{season} sessions", url)]
    lines = [f"{len(rows)} session(s) in {season}:"]
    for s in rows[:MAX_ROWS]:
        meeting = meetings.get(s["meeting_key"], {}).get("meeting_name", s.get("location", ""))
        cancelled = " (cancelled)" if s.get("is_cancelled") else ""
        lines.append(f"session_key {s['session_key']}: {meeting}, {s['session_name']}, {s['date_start'][:10]}{cancelled}")
    if len(rows) > MAX_ROWS:
        lines.append(f"[{len(rows) - MAX_ROWS} more; narrow the filters]")
    return "\n".join(lines), [_source(f"{season} sessions", url)]


@tool(response_format="content_and_artifact")
@_guard
def session_drivers(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    team: str | None = None,
    session_key: int | None = None,
) -> ToolOutput:
    """Who drove which car in a session: the entry list with car number, driver and team.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default), Qualifying, Sprint, Sprint Qualifying, Practice 1, Practice 2 or Practice 3.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        team: optional team filter, e.g. "Ferrari".
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    rows, url = _get("drivers", session_key=session_key)
    if team:
        rows = [r for r in rows if _norm(team) in _norm(r.get("team_name"))]
    lines = [f"{_session_label(session_key)}: {len(rows)} driver(s)"]
    lines += [f"#{r['driver_number']} {r['full_name']} ({r['name_acronym']}), {r['team_name']}" for r in rows]
    return "\n".join(lines), [_source(f"drivers, {_session_label(session_key)}", url)]


# ---------------------------------------------------------------- results


@tool(response_format="content_and_artifact")
@_guard
def session_result(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    driver: str | None = None,
    team: str | None = None,
    session_key: int | None = None,
) -> ToolOutput:
    """Who finished where: the final classification of a session (position, laps, total race time or gap to the
    winner, points, DNF/DNS/DSQ). It has no lap times.

    For qualifying, the times and gaps are given per part (Q1, Q2, Q3).

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default), Qualifying, Sprint, Sprint Qualifying, Practice 1, Practice 2 or Practice 3.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        driver: optional driver filter: car number, surname or three-letter code, e.g. "16", "Leclerc", "LEC".
        team: optional team filter, e.g. "Ferrari".
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    rows, url = _get("session_result", session_key=session_key)
    label = _session_label(session_key)
    sources = [_source(f"result, {label}", url)]
    if not rows:
        return f"OpenF1 has no classification for {label}.", sources
    numbers = _numbers(session_key, driver, team)
    if numbers is not None:
        if not numbers:
            return _no_match(driver, team), sources
        rows = [r for r in rows if r["driver_number"] in numbers]
    rows.sort(key=lambda r: r.get("position") or 99)
    lines = [f"{label}, classification:"]
    for r in rows:
        status = "DSQ" if r.get("dsq") else "DNS" if r.get("dns") else "DNF" if r.get("dnf") else ""
        duration, gap = r.get("duration"), r.get("gap_to_leader")
        if isinstance(duration, list):  # qualifying: one value per part
            timing = ", ".join(f"Q{i} {_time(t)}" for i, t in enumerate(duration, 1) if t is not None)
        else:
            timing = _time(duration) if gap == 0 else _gap(gap)
        points = f", {r['points']:g} pts" if r.get("points") else ""
        pos = r.get("position") or "NC"
        lines.append(f"P{pos} {_who(session_key, r['driver_number'])}: {r.get('number_of_laps', '-')} laps, {timing}{points} {status}".rstrip())
    return "\n".join(lines), sources


def _qualifying_for(session_key: int) -> int | None:
    """The qualifying session that set the grid of a race (Qualifying) or sprint (Sprint Qualifying)."""
    s = _session(session_key)
    if not s or s.get("session_name") not in ("Race", "Sprint"):
        return None
    wanted = "Qualifying" if s["session_name"] == "Race" else "Sprint Qualifying"
    rows, _ = _get("sessions", meeting_key=s["meeting_key"], session_name=wanted)
    return rows[0]["session_key"] if rows else None


@tool(response_format="content_and_artifact")
@_guard
def starting_grid(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    team: str | None = None,
    session_key: int | None = None,
) -> ToolOutput:
    """Who started where: the starting grid of a race or sprint (grid position, driver, qualifying lap time).

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default) or Sprint.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        team: optional team filter, e.g. "McLaren".
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    rows, url = _get("starting_grid", session_key=session_key)
    if not rows:
        # OpenF1 files the grid under the qualifying session that set it, not under the race or sprint.
        qualifying = _qualifying_for(session_key)
        if qualifying is not None:
            rows, url = _get("starting_grid", session_key=qualifying)
    label = _session_label(session_key)
    sources = [_source(f"starting grid, {label}", url)]
    if not rows:
        return f"OpenF1 has no starting grid for {label}. The qualifying classification gives the qualifying order (penalties excluded).", sources
    numbers = _numbers(session_key, None, team)
    if numbers is not None:
        rows = [r for r in rows if r["driver_number"] in numbers]
    rows.sort(key=lambda r: r.get("position") or 99)
    lines = [f"{label}, starting grid:"]
    lines += [f"P{r.get('position')} {_who(session_key, r['driver_number'])}, lap {_time(r.get('lap_duration'))}" for r in rows]
    return "\n".join(lines), sources


@tool(response_format="content_and_artifact")
@_guard
def championship_standings(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    kind: Literal["drivers", "teams"] = "drivers",
    session_key: int | None = None,
) -> ToolOutput:
    """The drivers' or teams' (constructors') championship standings after a race: position and points.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default): the standings after that race; the season's last Grand Prix gives the final standings.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        kind: "drivers" or "teams" (constructors).
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    endpoint = "championship_teams" if kind == "teams" else "championship_drivers"
    rows, url = _get(endpoint, session_key=session_key)
    label = _session_label(session_key)
    sources = [_source(f"{kind} championship, {label}", url)]
    if not rows:
        return f"OpenF1 has no {kind} standings for {label} (they exist only for race sessions, and not for every season).", sources
    rows.sort(key=lambda r: r.get("position_current") or 99)
    lines = [f"{kind.capitalize()} championship after {label}:"]
    for r in rows:
        who = r.get("team_name") if kind == "teams" else _who(session_key, r.get("driver_number"))
        lines.append(
            f"P{r.get('position_current')} {who}: {r.get('points_current', 0):g} pts "
            f"(before: P{r.get('position_start')}, {r.get('points_start', 0):g} pts)"
        )
    return "\n".join(lines), sources


# ---------------------------------------------------------------- timing


@tool(response_format="content_and_artifact")
@_guard
def lap_times(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    driver: str | None = None,
    lap_number: int | None = None,
    session_key: int | None = None,
) -> ToolOutput:
    """The fastest lap of a session: each driver's fastest lap, quickest first, with sectors and speed trap.

    With a driver: every lap (or one lap), plus the fastest and the average of the green-flag laps.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default), Qualifying, Sprint, Sprint Qualifying, Practice 1, Practice 2 or Practice 3.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        driver: optional driver: car number, surname or three-letter code.
        lap_number: optional single lap.
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    label = _session_label(session_key)
    number = None
    if driver:
        numbers = _numbers(session_key, driver, None) or set()
        if len(numbers) != 1:
            return _no_match(driver, None), []
        number = next(iter(numbers))
    rows, url = _get("laps", session_key=session_key, driver_number=number, lap_number=lap_number)
    sources = [_source(f"laps, {label}", url)]
    timed = [r for r in rows if isinstance(r.get("lap_duration"), (int, float))]
    if not timed:
        return f"OpenF1 has no timed laps for this request in {label}.", sources

    def line(r: dict[str, Any]) -> str:
        sectors = "/".join(_time(r.get(f"duration_sector_{i}")) for i in (1, 2, 3))
        pit = ", pit out lap" if r.get("is_pit_out_lap") else ""
        trap = f", trap {r['st_speed']} km/h" if r.get("st_speed") else ""
        return f"lap {r['lap_number']}: {_time(r['lap_duration'])} (S {sectors}){trap}{pit}"

    if number is None:
        best: dict[int, dict[str, Any]] = {}
        for r in timed:
            n = r["driver_number"]
            if n not in best or r["lap_duration"] < best[n]["lap_duration"]:
                best[n] = r
        ranked = sorted(best.values(), key=lambda r: r["lap_duration"])
        lines = [f"{label}, fastest lap per driver:"]
        lines += [f"{i}. {_who(session_key, r['driver_number'])}, {line(r)}" for i, r in enumerate(ranked, 1)]
        return "\n".join(lines), sources

    timed.sort(key=lambda r: r["lap_number"])
    fastest = min(timed, key=lambda r: r["lap_duration"])
    clean = [r["lap_duration"] for r in timed if not r.get("is_pit_out_lap") and r["lap_number"] > 1]
    lines = [f"{label}, {_who(session_key, number)}: {len(timed)} timed lap(s)", f"Fastest: {line(fastest)}"]
    if len(clean) > 1:
        lines.append(f"Average without lap 1 and pit out laps: {_time(statistics.mean(clean))} over {len(clean)} laps")
    lines += [line(r) for r in timed[:MAX_ROWS]]
    if len(timed) > MAX_ROWS:
        lines.append(f"[{len(timed) - MAX_ROWS} more laps; ask for one lap_number]")
    return "\n".join(lines), sources


COMPETITIVE_SESSIONS = ("Sprint Qualifying", "Sprint", "Qualifying", "Race")


@tool(response_format="content_and_artifact")
@_guard
def supertimes(
    season: int | None = None,
    grand_prix: str | None = None,
    sessions: Literal["weekend", "competitive"] = "weekend",
    session_key: int | None = None,
) -> ToolOutput:
    """How fast each team was over a race weekend: its supertime, the team's best lap as a percentage of the weekend's fastest lap.

    For every team it takes the fastest lap set by either of its cars in the weekend's sessions; the supertime is
    that lap divided by the fastest lap of anyone, times 100. 100% is the fastest team; 101% is 1% slower. It also
    gives the gap in seconds and who set the lap, in which session. Teams ranked quickest first.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        sessions: "weekend" (default): every session, practice included (the usual supertime); "competitive":
            qualifying, sprint qualifying, sprint and race only.
        session_key: instead of season and grand_prix, the numeric key of any session of that weekend.
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, "Race")
    if error:
        return error, []
    meeting_key = _session(session_key)["meeting_key"]
    rows, sessions_url = _get("sessions", meeting_key=meeting_key)
    chosen = [
        r for r in sorted(rows, key=lambda r: r.get("date_start") or "")
        if not r.get("is_cancelled") and (sessions == "weekend" or r.get("session_name") in COMPETITIVE_SESSIONS)
    ]
    weekend = _session_label(session_key).rsplit(",", 1)[0]
    sources = [_source(f"sessions, {weekend}", sessions_url)]
    best: dict[str, tuple[float, int, int, str]] = {}  # team -> (lap, car number, session key, session name)
    read = []
    for s in chosen:
        key = s["session_key"]
        laps, url = _get("laps", session_key=key)
        sources.append(_source(f"laps, {weekend}, {s['session_name']}", url))
        read.append(s["session_name"])
        drivers = _drivers(key)
        for lap in laps:
            duration = lap.get("lap_duration")
            team = (drivers.get(lap.get("driver_number")) or {}).get("team_name")
            if not isinstance(duration, (int, float)) or not team:
                continue
            if team not in best or duration < best[team][0]:
                best[team] = (float(duration), lap["driver_number"], key, s["session_name"])
    if not best:
        return f"OpenF1 has no timed laps for {weekend}.", sources
    ranked = sorted(best.items(), key=lambda item: item[1][0])
    fastest = ranked[0][1][0]
    scope = "every session" if sessions == "weekend" else "competitive sessions only"
    lines = [
        f"{weekend}, supertimes ({scope}: {', '.join(read)}). Supertime = team's best lap / fastest lap x 100.",
        f"Fastest lap of the weekend: {_time(fastest)} ({ranked[0][1][0]:.3f} s).",
    ]
    for i, (team, (lap, number, key, name)) in enumerate(ranked, 1):
        gap = "fastest" if lap == fastest else f"+{lap - fastest:.3f}s"
        lines.append(f"{i}. {team}: {lap / fastest * 100:.3f}% ({_time(lap)}, {gap}), {_who(key, number)}, {name}")
    lines.append("Lap times as OpenF1 records them: laps later deleted for track limits are not marked.")
    return "\n".join(lines), sources


@tool(response_format="content_and_artifact")
@_guard
def position_changes(
    driver: str,
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    session_key: int | None = None,
) -> ToolOutput:
    """A driver's running position through a session: start, finish, best and worst (lowest) position, and
    every change with its time.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default), Qualifying, Sprint, Sprint Qualifying, Practice 1, Practice 2 or Practice 3.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        driver: car number, surname or three-letter code.
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    numbers = _numbers(session_key, driver, None) or set()
    if len(numbers) != 1:
        return _no_match(driver, None), []
    number = next(iter(numbers))
    label = _session_label(session_key)
    rows, url = _get("position", session_key=session_key, driver_number=number)
    sources = [_source(f"positions, {label}", url)]
    if not rows:
        return f"OpenF1 has no position data for {_who(session_key, number)} in {label}.", sources
    rows.sort(key=lambda r: r["date"])
    positions = [r["position"] for r in rows if isinstance(r.get("position"), int)]
    lines = [
        f"{label}, {_who(session_key, number)}: {len(rows)} position record(s). Start P{rows[0]['position']}, "
        f"finish P{rows[-1]['position']}, best (highest) P{min(positions)}, worst (lowest) P{max(positions)}.",
        "Every change:",
    ]
    lines += [f"{r['date'][11:19]} UTC: P{r['position']}" for r in rows[:MAX_ROWS]]
    return "\n".join(lines), sources


@tool(response_format="content_and_artifact")
@_guard
def overtakes(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    driver: str | None = None,
    session_key: int | None = None,
) -> ToolOutput:
    """How many overtakes a driver made or suffered in a race, and who passed whom for which position.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default) or Sprint.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        driver: optional driver: car number, surname or three-letter code.
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    label = _session_label(session_key)
    rows, url = _get("overtakes", session_key=session_key)
    sources = [_source(f"overtakes, {label}", url)]
    if not rows:
        return f"OpenF1 has no overtake data for {label}.", sources
    if driver:
        numbers = _numbers(session_key, driver, None) or set()
        if len(numbers) != 1:
            return _no_match(driver, None), sources
        n = next(iter(numbers))
        made = [r for r in rows if r["overtaking_driver_number"] == n]
        lost = [r for r in rows if r["overtaken_driver_number"] == n]
        lines = [f"{label}, {_who(session_key, n)}: {len(made)} overtake(s) made, {len(lost)} suffered"]
        lines += [f"{r['date'][11:19]} UTC: passed {_who(session_key, r['overtaken_driver_number'])} for P{r['position']}" for r in made]
        lines += [f"{r['date'][11:19]} UTC: passed by {_who(session_key, r['overtaking_driver_number'])}, P{r['position']} lost" for r in lost]
        return "\n".join(lines[: MAX_ROWS + 1]), sources
    per_driver: dict[int, int] = {}
    for r in rows:
        per_driver[r["overtaking_driver_number"]] = per_driver.get(r["overtaking_driver_number"], 0) + 1
    lines = [f"{label}: {len(rows)} overtake(s). Overtakes made per driver:"]
    lines += [f"{_who(session_key, n)}: {c}" for n, c in sorted(per_driver.items(), key=lambda x: -x[1])]
    return "\n".join(lines), sources


# ---------------------------------------------------------------- strategy


@tool(response_format="content_and_artifact")
@_guard
def pit_stops(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    driver: str | None = None,
    team: str | None = None,
    session_key: int | None = None,
) -> ToolOutput:
    """When drivers pitted: the lap of each pit stop, pit lane time and, when available, stationary time.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default), Qualifying, Sprint, Sprint Qualifying, Practice 1, Practice 2 or Practice 3.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        driver: optional driver: car number, full name, surname or three-letter code.
        team: optional team filter.
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    label = _session_label(session_key)
    rows, url = _get("pit", session_key=session_key)
    sources = [_source(f"pit stops, {label}", url)]
    numbers = _numbers(session_key, driver, team)
    if numbers is not None:
        if not numbers:
            return _no_match(driver, team), sources
        rows = [r for r in rows if r["driver_number"] in numbers]
    if not rows:
        return f"No pit stops recorded for this request in {label}.", sources
    rows.sort(key=lambda r: (r.get("lap_number") or 0, r["driver_number"]))
    lines = [f"{label}: {len(rows)} pit stop(s)"]
    for r in rows[:MAX_ROWS]:
        lane = r.get("lane_duration") or r.get("pit_duration")
        stop = f", stationary {r['stop_duration']:.1f}s" if isinstance(r.get("stop_duration"), (int, float)) else ""
        lines.append(f"lap {r.get('lap_number')}: {_who(session_key, r['driver_number'])}, pit lane {_time(lane)}s{stop}")
    return "\n".join(lines), sources


@tool(response_format="content_and_artifact")
@_guard
def tyre_stints(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    driver: str | None = None,
    team: str | None = None,
    session_key: int | None = None,
) -> ToolOutput:
    """Which tyres each driver used: compound of every stint (the last one marked final), its laps and tyre age.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default), Qualifying, Sprint, Sprint Qualifying, Practice 1, Practice 2 or Practice 3.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        driver: optional driver: car number, surname or three-letter code.
        team: optional team filter.
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    label = _session_label(session_key)
    rows, url = _get("stints", session_key=session_key)
    sources = [_source(f"stints, {label}", url)]
    numbers = _numbers(session_key, driver, team)
    if numbers is not None:
        if not numbers:
            return _no_match(driver, team), sources
        rows = [r for r in rows if r["driver_number"] in numbers]
    if not rows:
        return f"No stints recorded for this request in {label}.", sources
    by_driver: dict[int, list[dict[str, Any]]] = {}
    for r in rows:
        by_driver.setdefault(r["driver_number"], []).append(r)
    lines = [f"{label}, tyre stints:"]
    for n, stints in by_driver.items():
        stints.sort(key=lambda r: r.get("stint_number") or 0)
        parts = [
            f"{(s.get('compound') or '?').lower()} laps {s.get('lap_start')}-{s.get('lap_end')} (age {s.get('tyre_age_at_start')})"
            + (", final stint" if i == len(stints) - 1 and len(stints) > 1 else "")
            for i, s in enumerate(stints)
        ]
        lines.append(f"{_who(session_key, n)}: {'; '.join(parts)}")
    return "\n".join(lines), sources


# ---------------------------------------------------------------- conditions


@tool(response_format="content_and_artifact")
@_guard
def weather(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    session_key: int | None = None,
) -> ToolOutput:
    """Weather during a session: highest, lowest and mean air and track temperature, humidity, wind, and
    whether it rained.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default), Qualifying, Sprint, Sprint Qualifying, Practice 1, Practice 2 or Practice 3.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    label = _session_label(session_key)
    rows, url = _get("weather", session_key=session_key)
    sources = [_source(f"weather, {label}", url)]
    if not rows:
        return f"OpenF1 has no weather data for {label}.", sources

    def stats(key: str, unit: str) -> str:
        values = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        if not values:
            return f"{key.replace('_', ' ')}: n/a"
        return f"{key.replace('_', ' ')}: min {min(values):g}{unit}, mean {statistics.mean(values):.1f}{unit}, max {max(values):g}{unit}"

    rain = sum(1 for r in rows if r.get("rainfall"))
    lines = [
        f"{label}, {len(rows)} weather reading(s) (about one a minute):",
        stats("air_temperature", " °C"),
        stats("track_temperature", " °C"),
        stats("humidity", "%"),
        stats("wind_speed", " m/s"),
        f"rainfall: {'yes, in ' + str(rain) + ' reading(s)' if rain else 'none'}",
    ]
    return "\n".join(lines), sources


@tool(response_format="content_and_artifact")
@_guard
def race_control(
    season: int | None = None,
    grand_prix: str | None = None,
    session_name: str = "Race",
    category: str | None = None,
    flag: str | None = None,
    session_key: int | None = None,
) -> ToolOutput:
    """Race control messages: flags (e.g. how many blue flags), safety car, penalties, investigations, track limits.

    Args:
        season: 2024, 2025 or 2026.
        grand_prix: the Grand Prix, circuit, city or country, e.g. "Italian", "Monza", "Abu Dhabi".
        session_name: Race (default), Qualifying, Sprint, Sprint Qualifying, Practice 1, Practice 2 or Practice 3.
        session_key: instead of season, grand_prix and session_name, the session's numeric key if you have it.
        category: optional filter: Flag, SafetyCar, Drs, CarEvent, Other.
        flag: optional filter: GREEN, YELLOW, DOUBLE YELLOW, RED, BLUE, CHEQUERED, BLACK AND WHITE, CLEAR.
    """
    session_key, error = _resolve_session(session_key, season, grand_prix, session_name)
    if error:
        return error, []
    label = _session_label(session_key)
    rows, url = _get("race_control", session_key=session_key)
    sources = [_source(f"race control, {label}", url)]
    if category:
        rows = [r for r in rows if _norm(r.get("category")) == _norm(category)]
    if flag:
        rows = [r for r in rows if _norm(r.get("flag")) == _norm(flag)]
    if not rows:
        return f"No race control messages for this request in {label}.", sources
    rows.sort(key=lambda r: r["date"])
    lines = [f"{label}: {len(rows)} message(s)"]
    for r in rows[:MAX_ROWS]:
        lap = f"lap {r['lap_number']}, " if r.get("lap_number") else ""
        lines.append(f"{lap}{r['date'][11:19]} UTC [{r.get('category')}]: {r.get('message')}")
    if len(rows) > MAX_ROWS:
        lines.append(f"[{len(rows) - MAX_ROWS} more; filter by category or flag]")
    return "\n".join(lines), sources


# Grouped by kind for the dashboard's Tools list (one heading per category).
OPENF1_CATEGORIES: dict[str, list] = {
    "Sessions": [find_sessions, session_drivers],
    "Results": [session_result, starting_grid, championship_standings],
    "Timing": [lap_times, supertimes, position_changes, overtakes],
    "Strategy": [pit_stops, tyre_stints],
    "Conditions": [weather, race_control],
}
OPENF1_TOOLS = [t for tools in OPENF1_CATEGORIES.values() for t in tools]
OPENF1_NAMES = frozenset(t.name for t in OPENF1_TOOLS)
