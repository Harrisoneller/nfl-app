"""Depth-chart QB override: narrow, point-in-time, upcoming games only."""
from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd

from app.services import qb_starter_depth as qsd

MILTON = "00-0039398"
MCKEE = "00-0038400"
NOW = datetime(2026, 12, 23, 18, 5, tzinfo=UTC)  # 12:05 PM CT


def _sched(home_score=None, qb=MILTON, gameday="2026-12-24", gametime="20:15"):
    return pd.DataFrame([{
        "season": 2026, "week": 16, "gameday": gameday, "gametime": gametime,
        "home_team": "PHI", "away_team": "HOU", "home_qb_id": qb,
        "away_qb_id": "00-0039163", "home_score": home_score,
    }])


def _depth(rows):
    return pd.DataFrame([
        {"dt": dt, "team": "PHI", "player_name": name, "pos_abb": "QB",
         "pos_rank": 1, "gsis_id": qid}
        for dt, qid, name in rows
    ])


DEPTH = _depth([
    ("2026-12-23T07:01:09Z", MILTON, "Joe Milton III"),
    ("2026-12-23T17:01:25Z", MCKEE, "Tanner McKee"),
])


def _inj(milton_practice="Did Not Participate In Practice", mckee_practice="Full Participation in Practice",
         milton_status=None):
    return pd.DataFrame([
        {"week": 16, "team": "PHI", "gsis_id": MILTON, "report_status": milton_status,
         "practice_status": milton_practice},
        {"week": 16, "team": "PHI", "gsis_id": MCKEE, "report_status": None,
         "practice_status": mckee_practice},
    ])


def test_phi_switches_to_mckee_when_milton_did_not_practice():
    starters, changes = qsd.resolve_starters(_sched(), 2026, 16, DEPTH, _inj(), now=NOW)
    assert starters[("PHI", "HOU")][0] == MCKEE
    assert starters[("PHI", "HOU")][1] == "00-0039163"
    assert len(changes) == 1 and changes[0]["depth_chart_qb_name"] == "Tanner McKee"


def test_future_depth_chart_snapshot_is_not_used():
    # As of 10:00 UTC the newest snapshot still lists Milton, so no switch.
    early = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)
    starters, changes = qsd.resolve_starters(_sched(), 2026, 16, DEPTH, _inj(), now=early)
    assert starters[("PHI", "HOU")][0] == MILTON
    assert changes == []


def test_no_switch_when_schedule_qb_is_available():
    starters, _ = qsd.resolve_starters(
        _sched(), 2026, 16, DEPTH, _inj(milton_practice="Full Participation in Practice"), now=NOW)
    assert starters[("PHI", "HOU")][0] == MILTON


def test_no_switch_when_depth_chart_qb_is_also_unavailable():
    starters, _ = qsd.resolve_starters(
        _sched(), 2026, 16, DEPTH,
        _inj(mckee_practice="Did Not Participate In Practice"), now=NOW)
    assert starters[("PHI", "HOU")][0] == MILTON


def test_completed_game_is_never_changed():
    starters, changes = qsd.resolve_starters(_sched(home_score=17.0), 2026, 16, DEPTH, _inj(), now=NOW)
    assert starters[("PHI", "HOU")][0] == MILTON
    assert changes == []


def test_game_already_kicked_off_is_never_changed():
    later = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    starters, _ = qsd.resolve_starters(_sched(), 2026, 16, DEPTH, _inj(), now=later)
    assert starters[("PHI", "HOU")][0] == MILTON


def test_stale_depth_chart_is_ignored():
    old = _depth([("2026-12-10T17:01:25Z", MCKEE, "Tanner McKee")])
    starters, _ = qsd.resolve_starters(_sched(), 2026, 16, old, _inj(), now=NOW)
    assert starters[("PHI", "HOU")][0] == MILTON


def test_missing_inputs_keep_schedule_qb():
    for depth, inj in ((None, _inj()), (DEPTH, None), (pd.DataFrame(), _inj())):
        starters, changes = qsd.resolve_starters(_sched(), 2026, 16, depth, inj, now=NOW)
        assert starters[("PHI", "HOU")][0] == MILTON
        assert changes == []


def test_old_weekly_depth_chart_format_is_ignored():
    weekly = pd.DataFrame([{"season": 2024, "club_code": "PHI", "week": 16,
                            "depth_team": 1, "position": "QB", "gsis_id": MCKEE}])
    starters, _ = qsd.resolve_starters(_sched(), 2026, 16, weekly, _inj(), now=NOW)
    assert starters[("PHI", "HOU")][0] == MILTON


def test_team_map_joins_la_and_lar():
    sched = _sched()
    sched["home_team"] = "LAR"
    depth = DEPTH.assign(team="LA")
    inj = _inj().assign(team="LA")
    starters, _ = qsd.resolve_starters(
        sched, 2026, 16, depth, inj, now=NOW,
        team_map=lambda t: "LAR" if t in ("LA", "LAR") else t)
    assert starters[("LAR", "HOU")][0] == MCKEE
