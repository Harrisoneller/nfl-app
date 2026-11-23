"""Pre-kickoff skill-player rosters.

Weekly charts are the published chart for that week. The as-of stamp is
kickoff minus one hour, the same stamp the quarterback rule uses. Snapshot
charts (2025+) have ``dt``. The roster is every skill player on the latest
snapshot whose ``dt`` is strictly before kickoff. An equal timestamp is out.
The in-game passer is not an input.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from .pregame import QB_ASOF_LEAD
from .teams import canon

SKILL = ("QB", "RB", "WR", "TE")
ASOF_LEAD = QB_ASOF_LEAD


def _aware(value: object) -> pd.Timestamp | None:
    stamp = pd.Timestamp(value)
    if pd.isna(stamp):
        return None
    if stamp.tzinfo is None:
        return None
    return stamp.tz_convert("UTC")


def index_skill(charts: pd.DataFrame) -> tuple[dict, dict]:
    """Weekly lists and, separately, snapshot lists ordered by ``dt``."""
    weekly: dict[tuple, list[tuple[str, str]]] = {}
    snapshots: dict[str, list[tuple[pd.Timestamp, tuple[tuple[str, str], ...]]]] = {}
    if charts is None or len(charts) == 0:
        return weekly, snapshots
    if "week" in charts.columns and "position" in charts.columns:
        frame = charts[charts["gsis_id"].notna() & charts["week"].notna()].copy()
        frame["position"] = frame["position"].astype(str).str.upper()
        frame = frame[frame["position"].isin(SKILL)]
        if "club_code" in frame.columns:
            frame["team"] = frame["club_code"].map(canon)
        elif "team" in frame.columns:
            frame["team"] = frame["team"].map(canon)
        else:
            frame = frame.iloc[0:0]
        frame["season"] = pd.to_numeric(frame["season"], errors="coerce")
        frame["week"] = pd.to_numeric(frame["week"], errors="coerce")
        has_type = "game_type" in frame.columns
        for row in frame.itertuples(index=False):
            if pd.isna(row.season) or pd.isna(row.week) or row.team == "":
                continue
            game_type = str(row.game_type).upper() if has_type and pd.notna(row.game_type) else "REG"
            key = (int(row.season), int(row.week), str(row.team), game_type)
            weekly.setdefault(key, [])
            pair = (str(row.gsis_id), str(row.position))
            if pair not in weekly[key]:
                weekly[key].append(pair)
    if "dt" in charts.columns and "pos_abb" in charts.columns and "team" in charts.columns:
        snap = charts[charts["dt"].notna() & charts["gsis_id"].notna() & charts["team"].notna()].copy()
        snap["position"] = snap["pos_abb"].astype(str).str.upper()
        snap = snap[snap["position"].isin(SKILL)]
        snap["team"] = snap["team"].map(canon)
        snap = snap[snap["team"].ne("")]
        snap["dt"] = pd.to_datetime(snap["dt"], utc=True)
        grouped: dict[tuple[str, pd.Timestamp], list[tuple[str, str]]] = {}
        for row in snap.itertuples(index=False):
            stamp = _aware(row.dt)
            if stamp is None:
                continue
            key = (str(row.team), stamp)
            grouped.setdefault(key, [])
            pair = (str(row.gsis_id), str(row.position))
            if pair not in grouped[key]:
                grouped[key].append(pair)
        for (team, stamp), players in grouped.items():
            snapshots.setdefault(team, []).append((stamp, tuple(players)))
        for rows in snapshots.values():
            rows.sort(key=lambda item: item[0])
    return weekly, snapshots


def skill_roster(
    weekly: dict,
    snapshots: dict,
    *,
    season: int,
    week: int,
    team: str,
    game_type: str,
    kickoff,
) -> tuple[list[tuple[str, str]], datetime | None]:
    """Players and the as-of stamp. Empty when the chart is missing."""
    kick = _aware(kickoff)
    if kick is None:
        return [], None
    listed = weekly.get((int(season), int(week), canon(team), str(game_type).upper()))
    if listed:
        asof = (kick - pd.Timedelta(ASOF_LEAD)).to_pydatetime()
        return list(listed), asof
    snaps = snapshots.get(canon(team), [])
    if not snaps:
        return [], None
    stamps = [item[0].value for item in snaps]
    end = int(np.searchsorted(stamps, kick.value, side="left")) - 1
    if end < 0:
        return [], None
    stamp, players = snaps[end]
    if stamp >= kick:
        return [], None
    return list(players), stamp.to_pydatetime()


def coverage_by_season(games: pd.DataFrame, charts: pd.DataFrame, seasons: set[int]) -> dict[int, dict]:
    """Share of team-games with a non-empty pre-kickoff skill roster."""
    weekly, snapshots = index_skill(charts)
    out: dict[int, dict] = {}
    use = games[games["season"].astype(int).isin(seasons) & games["game_type"].astype(str).eq("REG")]
    for season, part in use.groupby(use["season"].astype(int)):
        covered = 0
        sides = 0
        for game in part.itertuples(index=False):
            for team in (game.home_team, game.away_team):
                sides += 1
                players, _asof = skill_roster(
                    weekly, snapshots,
                    season=int(game.season), week=int(game.week), team=str(team),
                    game_type=str(game.game_type), kickoff=game.kickoff_et,
                )
                covered += int(len(players) > 0)
        out[int(season)] = {"team_games": sides, "covered": covered, "coverage": covered / sides if sides else None}
    return out


def asof_lead() -> timedelta:
    return ASOF_LEAD
