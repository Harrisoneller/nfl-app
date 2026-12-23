"""Starting-QB override from a fresh depth chart, for upcoming games only.

qb-ridge-v5 takes each team's starter from the nflverse schedule
(home_qb_id / away_qb_id). For a game that has not been played, that id is the
expected starter, and it can lag the depth chart. Example: on 2026-12-23 the
schedule still listed PHI with Joe Milton III for Week 16 after the depth chart
had moved PHI QB1 to Tanner McKee and Milton was reported out for the season.

The override is deliberately narrow, because the depth chart is often wrong
when it simply disagrees with the schedule:

* only games that have not kicked off and have no score;
* only when the schedule QB is unavailable on that week's injury report
  (Out, Doubtful, or did not practice) and the depth-chart QB1 is not;
* only with a depth-chart snapshot taken before now and no more than
  MAX_DEPTH_AGE_DAYS old.

For completed games the schedule QB is the QB who started, so they are never
changed. Any missing input leaves the schedule QB as it is.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd

MAX_DEPTH_AGE_DAYS = 7.0
_UNAVAILABLE_STATUS = {"out", "doubtful"}


def _s(v: Any) -> str:
    if v is None:
        return ""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return str(v).strip()


def unavailable(report_status: Any, practice_status: Any) -> bool:
    """Out, Doubtful, or did not practice on the weekly injury report."""
    if _s(report_status).lower() in _UNAVAILABLE_STATUS:
        return True
    return _s(practice_status).lower().startswith("did not")


def kickoff_utc(gameday: Any, gametime: Any) -> datetime | None:
    """nflverse gameday/gametime are US Eastern."""
    day = _s(gameday)
    if not day:
        return None
    tm = _s(gametime) or "13:00"
    try:
        ts = pd.Timestamp(f"{day} {tm}").tz_localize("America/New_York")
    except Exception:  # noqa: BLE001
        return None
    return ts.tz_convert("UTC").to_pydatetime()


def depth_chart_qb1(
    depth: pd.DataFrame | None, as_of: datetime, team_map=None,
) -> tuple[dict[str, tuple[str, str | None]], datetime | None]:
    """{team: (qb1 gsis id, name)} from the newest snapshot strictly before as_of.

    Returns the mapping and that snapshot's timestamp. Empty when the frame is
    missing, is the older weekly format without dt, or has no QB1 ids.
    """
    if depth is None or len(depth) == 0:
        return {}, None
    need = {"dt", "team", "pos_abb", "pos_rank", "gsis_id"}
    if not need.issubset(depth.columns):
        return {}, None
    d = depth[depth["pos_abb"].astype(str).str.upper() == "QB"].copy()
    d = d[pd.to_numeric(d["pos_rank"], errors="coerce") == 1]
    if d.empty:
        return {}, None
    d["_dt"] = pd.to_datetime(d["dt"], utc=True, errors="coerce")
    cutoff = pd.Timestamp(as_of if as_of.tzinfo else as_of.replace(tzinfo=UTC))
    d = d[d["_dt"].notna() & (d["_dt"] < cutoff)]
    if d.empty:
        return {}, None
    snap = d["_dt"].max()
    d = d[d["_dt"] == snap]
    out: dict[str, tuple[str, str | None]] = {}
    for r in d.itertuples():
        qid = _s(r.gsis_id)
        team = _team(r.team, team_map)
        if qid and team:
            name = _s(getattr(r, "player_name", None)) or None
            out[team] = (qid, name)
    return out, snap.to_pydatetime()


def _team(t: Any, team_map=None) -> str:
    t = _s(t)
    if team_map is not None and t:
        try:
            return _s(team_map(t)) or t
        except Exception:  # noqa: BLE001
            return t
    return t


def injury_flags(
    injuries: pd.DataFrame | None, week: int, team_map=None,
) -> dict[tuple[str, str], bool]:
    """{(team, gsis_id): unavailable} for one week of the injury report."""
    out: dict[tuple[str, str], bool] = {}
    if injuries is None or len(injuries) == 0:
        return out
    if not {"team", "gsis_id", "week"}.issubset(injuries.columns):
        return out
    w = injuries[pd.to_numeric(injuries["week"], errors="coerce") == int(week)]
    for r in w.itertuples():
        team, pid = _team(r.team, team_map), _s(r.gsis_id)
        if team and pid:
            out[(team, pid)] = unavailable(
                getattr(r, "report_status", None), getattr(r, "practice_status", None))
    return out


def resolve_starters(
    sched: pd.DataFrame | None,
    season: int,
    week: int,
    depth: pd.DataFrame | None,
    injuries: pd.DataFrame | None,
    *,
    now: datetime | None = None,
    team_map=None,
) -> tuple[dict[tuple[str, str], tuple[str | None, str | None]], list[dict[str, Any]]]:
    """Starters for one week, with the depth-chart override applied.

    Returns ({(home, away): (home_qb, away_qb)}, changes). Keys use the
    schedule's team ids, as starters_for_week does.
    """
    base: dict[tuple[str, str], tuple[str | None, str | None]] = {}
    changes: list[dict[str, Any]] = []
    if sched is None or len(sched) == 0 or "home_qb_id" not in sched.columns:
        return base, changes
    wk = sched[(sched["season"] == season) & (sched["week"] == week)]
    for _, g in wk.iterrows():
        hq = g.get("home_qb_id")
        aq = g.get("away_qb_id")
        base[(g["home_team"], g["away_team"])] = (
            hq if isinstance(hq, str) and hq else None,
            aq if isinstance(aq, str) and aq else None,
        )
    if not base or depth is None or injuries is None:
        return base, changes

    now = now or datetime.now(UTC)
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    qb1, snap = depth_chart_qb1(depth, now, team_map)
    if not qb1 or snap is None or (now - snap) > timedelta(days=MAX_DEPTH_AGE_DAYS):
        return base, changes
    flags = injury_flags(injuries, week, team_map)
    if not flags:
        return base, changes

    def dteam(t: Any) -> str:
        return _team(t, team_map)

    for _, g in wk.iterrows():
        ko = kickoff_utc(g.get("gameday"), g.get("gametime"))
        played = pd.notna(g.get("home_score")) if "home_score" in wk.columns else False
        if played or ko is None or ko <= now or snap >= ko:
            continue
        key = (g["home_team"], g["away_team"])
        cur = list(base[key])
        for i, side in enumerate(("home", "away")):
            sq = cur[i]
            team = dteam(g[f"{side}_team"])
            dc = qb1.get(team)
            if not sq or dc is None or dc[0] == sq:
                continue
            if not flags.get((team, sq), False):
                continue
            if flags.get((team, dc[0]), False):
                continue
            cur[i] = dc[0]
            changes.append({
                "home": key[0], "away": key[1], "side": side, "team": team,
                "schedule_qb": sq, "depth_chart_qb": dc[0], "depth_chart_qb_name": dc[1],
                "depth_chart_at": snap.isoformat(),
            })
        base[key] = (cur[0], cur[1])
    return base, changes
