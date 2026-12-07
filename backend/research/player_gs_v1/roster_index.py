"""Pre-kickoff skill roster from a weekly chart or a snapshot chart.

Weekly rows are keyed by season, week, team, and game type. The pinned 2025
depth chart has no ``week`` column. Those rows are a season snapshot. The
roster is the latest snapshot whose ``dt`` is strictly before that game's
kickoff. An equal timestamp is out. A later one is out.

This pandas build stores aware instants as microseconds. ``Timestamp.value``
is always nanoseconds. Both sides go through ``kickoff_ns`` / ``cutoff_ns``.
``datetime64[us].astype("int64")`` is not compared with ``Timestamp.value``.
A weekly key wins over a snapshot for the same team-week.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SKILL = ("QB", "RB", "WR", "TE")
_NS_PER_UNIT = {"ns": 1, "us": 1_000, "ms": 1_000_000, "s": 1_000_000_000}
_CANON = {"STL": "LA", "LAR": "LA", "SD": "LAC", "OAK": "LV", "JAC": "JAX", "WSH": "WAS"}


def canon(team: object) -> str:
    text = "" if team is None else str(team).strip()
    if text in ("", "nan", "None", "NaN"):
        return ""
    return _CANON.get(text, text)


def kickoff_ns(values) -> np.ndarray:
    """Nanoseconds since the epoch. The source unit is scaled and checked."""
    stamps = pd.to_datetime(values, utc=True)
    if isinstance(stamps, pd.Timestamp):
        stamps = pd.Series([stamps])
    unit = getattr(stamps.dtype, "unit", None)
    if unit not in _NS_PER_UNIT:
        raise RuntimeError(f"kickoff dtype {stamps.dtype} has unit {unit}")
    raw = stamps.astype("int64").to_numpy(dtype=np.int64, copy=True)
    scaled = raw * np.int64(_NS_PER_UNIT[unit])
    if len(stamps):
        expected = int(pd.Timestamp(stamps.iloc[0]).value)
        if int(scaled[0]) != expected:
            raise RuntimeError(f"kickoff ns {int(scaled[0])} != Timestamp.value {expected}")
        back = pd.to_datetime(scaled[:1], utc=True, unit="ns")
        if getattr(back.dtype, "unit", None) != "ns":
            raise RuntimeError(f"normalized kickoff unit is {back.dtype}, expected ns")
    return scaled


def cutoff_ns(cutoff) -> int:
    """The cutoff as nanoseconds, through the same conversion as stored kicks."""
    return int(kickoff_ns(pd.Series([cutoff]))[0])


class RosterIndex:
    """Weekly lists plus snapshot lists ordered by nanosecond ``dt``."""

    def __init__(self, weekly: dict, snapshots: dict):
        self.weekly = weekly
        self.snapshots = snapshots


def _index_weekly(charts: pd.DataFrame) -> dict[tuple, list[tuple[str, str, int]]]:
    if charts is None or len(charts) == 0 or "week" not in charts.columns or "club_code" not in charts.columns:
        return {}
    weekly = charts[charts["week"].notna() & charts["gsis_id"].notna()].copy()
    if len(weekly) == 0 or "position" not in weekly.columns:
        return {}
    weekly["position"] = weekly["position"].astype(str).str.upper()
    weekly = weekly[weekly["position"].isin(SKILL)]
    weekly["team"] = weekly["club_code"].map(canon)
    weekly["season"] = pd.to_numeric(weekly["season"], errors="coerce")
    weekly["week"] = pd.to_numeric(weekly["week"], errors="coerce")
    weekly["depth"] = pd.to_numeric(weekly["depth_team"], errors="coerce").fillna(9)
    weekly["game_type"] = weekly["game_type"].astype(str).str.upper()
    index: dict[tuple, dict[str, tuple[str, int]]] = {}
    for row in weekly.itertuples(index=False):
        if pd.isna(row.season) or pd.isna(row.week) or row.team == "":
            continue
        key = (int(row.season), int(row.week), str(row.team), str(row.game_type))
        slot = index.setdefault(key, {})
        pid = str(row.gsis_id)
        depth = int(row.depth)
        if pid not in slot or depth < slot[pid][1]:
            slot[pid] = (str(row.position), depth)
    return {key: [(pid, pos, depth) for pid, (pos, depth) in players.items()] for key, players in index.items()}


def _index_snapshots(charts: pd.DataFrame) -> dict[str, list[tuple[int, tuple]]]:
    if charts is None or len(charts) == 0 or "dt" not in charts.columns or "pos_abb" not in charts.columns:
        return {}
    snap = charts
    if "week" in snap.columns:
        snap = snap[snap["week"].isna()]
    if "gsis_id" not in snap.columns or len(snap) == 0:
        return {}
    snap = snap[snap["dt"].notna() & snap["gsis_id"].notna()].copy()
    if len(snap) == 0:
        return {}
    snap["position"] = snap["pos_abb"].astype(str).str.upper()
    snap = snap[snap["position"].isin(SKILL)]
    team_col = "team" if "team" in snap.columns else "club_code"
    if team_col not in snap.columns:
        return {}
    snap["team"] = snap[team_col].map(canon)
    snap = snap[snap["team"].ne("")]
    depth_col = "pos_rank" if "pos_rank" in snap.columns else "depth_team"
    if depth_col in snap.columns:
        snap["depth"] = pd.to_numeric(snap[depth_col], errors="coerce").fillna(9)
    else:
        snap["depth"] = 9
    snap["gsis_id"] = snap["gsis_id"].astype(str)
    snap = snap[~snap["gsis_id"].isin(["", "nan", "None", "NaN"])]
    if len(snap) == 0:
        return {}
    snap = snap.reset_index(drop=True)
    snap["dt_ns"] = kickoff_ns(snap["dt"])
    snap = snap.sort_values(["dt_ns", "depth", "position", "gsis_id"])
    snapshots: dict[str, list[tuple[int, tuple]]] = {}
    for (team, dt_ns), part in snap.groupby(["team", "dt_ns"], sort=False):
        chosen: dict[str, tuple[str, int]] = {}
        for row in part.itertuples(index=False):
            pid = str(row.gsis_id)
            if pid not in chosen:
                chosen[pid] = (str(row.position), int(row.depth))
        players = tuple((pid, pos, depth) for pid, (pos, depth) in chosen.items())
        snapshots.setdefault(str(team), []).append((int(dt_ns), players))
    for rows in snapshots.values():
        rows.sort(key=lambda item: item[0])
    return snapshots


def _index_roster(charts: pd.DataFrame) -> RosterIndex:
    return RosterIndex(_index_weekly(charts), _index_snapshots(charts))


def _listed(index: RosterIndex, season, week, team, game_type, kickoff) -> list[tuple[str, str, int]]:
    """Weekly chart when that key exists, else the latest snapshot before kickoff."""
    key = (int(season), int(week), canon(team), str(game_type).upper())
    weekly = index.weekly.get(key, [])
    if weekly:
        return list(weekly)
    snaps = index.snapshots.get(canon(team), [])
    if not snaps or kickoff is None:
        return []
    kick_ns = cutoff_ns(kickoff)
    stamps = [item[0] for item in snaps]
    end = int(np.searchsorted(np.asarray(stamps, dtype=np.int64), np.int64(kick_ns), side="left")) - 1
    if end < 0:
        return []
    stamp, players = snaps[end]
    if int(stamp) >= int(kick_ns):
        return []
    return list(players)


def _roster(index, history, season, week, team, game_type, cutoff, kickoff=None) -> pd.DataFrame:
    """Players on the chart. ``history.player_row`` fills shares. Kickoff selects the snapshot.

    ``cutoff`` is the week cutoff for shares. ``kickoff`` is this game. When
    kickoff is omitted, a missing weekly chart does not fall back to a snapshot.
    """
    listed = _listed(index, season, week, team, game_type, kickoff)
    rows = []
    for pid, pos, depth in listed:
        state = history.player_row(pid, cutoff, pos, depth)
        rows.append({
            "player_id": pid,
            "position": pos,
            "depth": depth,
            "status": "active",
            **state,
        })
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)
