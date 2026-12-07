"""Snapshot depth-chart roster. No fits and no 2019-2025 scoring."""

from __future__ import annotations

import pandas as pd

from research.player_gs_v1.roster_index import _index_roster, _listed, _roster, cutoff_ns


class _History:
    """Enough for the roster frame. Share math is not under test."""

    def player_row(self, player_id, cutoff, position, depth):
        return {"games": 0}


def _snap(when, pid, pos, rank, team="BUF") -> dict:
    return {"dt": when, "team": team, "gsis_id": pid, "pos_abb": pos, "pos_rank": rank}


def test_snapshot_without_a_week_column_resolves_the_player():
    kick = pd.Timestamp("2025-09-07T17:00:00Z")
    charts = pd.DataFrame([
        _snap(kick - pd.Timedelta(days=2), "qb-snap", "QB", 1),
        _snap(kick - pd.Timedelta(days=2), "wr-snap", "WR", 1),
    ])
    assert "week" not in charts.columns
    index = _index_roster(charts)
    roster = _roster(index, _History(), 2025, 1, "BUF", "REG", kick, kickoff=kick)
    assert set(roster["player_id"]) == {"qb-snap", "wr-snap"}
    assert roster["position"].eq("QB").any()


def test_snapshot_at_or_after_kickoff_is_not_used():
    kick = pd.Timestamp("2025-09-07T17:00:00Z")
    later = kick + pd.Timedelta(hours=1)
    charts = pd.DataFrame([
        _snap(kick - pd.Timedelta(days=1), "early-qb", "QB", 1),
        _snap(kick, "same-wr", "WR", 1),
        _snap(later, "late-qb", "QB", 1),
    ])
    index = _index_roster(charts)
    listed = _listed(index, 2025, 1, "BUF", "REG", kick)
    assert {pid for pid, _pos, _depth in listed} == {"early-qb"}
    stored = index.snapshots["BUF"][-1][0]
    us = int(pd.to_datetime(pd.Series([later]), utc=True).astype("int64").iloc[0])
    assert stored == int(pd.Timestamp(later).value)
    assert stored == cutoff_ns(later)
    assert stored != us
    assert us < cutoff_ns(kick)
    only_late = pd.DataFrame([_snap(kick, "same-qb", "QB", 1), _snap(later, "late-qb", "QB", 1)])
    assert _listed(_index_roster(only_late), 2025, 1, "BUF", "REG", kick) == []


def test_weekly_chart_seasons_ignore_snapshots():
    kick = pd.Timestamp("2019-09-08T17:00:00Z")
    charts = pd.DataFrame([
        {"season": 2019, "week": 1, "club_code": "BUF", "game_type": "REG", "gsis_id": "week-qb",
         "position": "QB", "depth_team": "1"},
        {"season": 2019, "week": 1, "club_code": "BUF", "game_type": "REG", "gsis_id": "week-wr",
         "position": "WR", "depth_team": "2"},
        {"season": 2019, "week": 1, "club_code": "BUF", "game_type": "reg", "gsis_id": "week-qb",
         "position": "QB", "depth_team": "3"},
        _snap(kick - pd.Timedelta(hours=2), "snap-qb", "QB", 1),
    ])
    listed = _listed(_index_roster(charts), 2019, 1, "BUF", "REG", kick)
    assert listed == [("week-qb", "QB", 1), ("week-wr", "WR", 2)]
    no_snap = charts.drop(columns=["dt", "team", "pos_abb", "pos_rank"])
    assert _listed(_index_roster(no_snap), 2019, 1, "BUF", "REG", kick) == listed
