"""Week slate flattening — model vs market fields the /week page reads."""
from datetime import datetime, timezone

import pandas as pd

from app.services.predictions_service import (
    _flatten_slate_game,
    _next_unplayed_reg_week,
    _reg_weeks_from_sched,
    _slate_week_menu,
)

U = timezone.utc


def test_flatten_lifts_market_and_edge():
    row = _flatten_slate_game({
        "id": "2026_01_NE_SEA",
        "season": 2026,
        "week": 1,
        "gameday": "2026-09-10",
        "gametime": "20:20",
        "home_team_id": "SEA",
        "away_team_id": "NE",
        "home_score": None,
        "away_score": None,
        "home_elo": 1610.4,
        "away_elo": 1480.1,
        "prediction": {
            "predicted_spread": -4.5,
            "predicted_total": 43.0,
            "predicted_home_score": 23.8,
            "predicted_away_score": 19.2,
            "home_win_prob": 0.64,
            "confidence_tier": "medium",
            "game_script": "Defensive grind",
            "model_only": {"predicted_spread": -6.2},
            "market": {"spread_home": -3.5, "total": 44.5},
            "edge": {"spread": -1.0, "total": -1.5},
            "distribution": {"margin_interval_80": [-18.0, 9.0]},
        },
    })
    assert row["model_spread"] == -4.5
    assert row["market_spread"] == -3.5
    assert row["spread_edge"] == -1.0
    assert row["market_total"] == 44.5
    assert row["elo_gap"] == 130.3
    assert row["model_raw_spread"] == -6.2
    assert row["distribution"]["margin_interval_80"] == [-18.0, 9.0]


def test_flatten_missing_prediction_does_not_crash():
    row = _flatten_slate_game({
        "id": "x",
        "home_team_id": "KC",
        "away_team_id": "BUF",
    })
    assert row["model_spread"] is None
    assert row["market_spread"] is None
    assert row["elo_gap"] is None


def test_next_unplayed_reg_week_skips_preseason():
    sched = pd.DataFrame([
        {"week": 1, "game_type": "PRE", "home_score": None, "away_score": None},
        {"week": 1, "game_type": "REG", "home_score": None, "away_score": None},
        {"week": 2, "game_type": "REG", "home_score": None, "away_score": None},
    ])
    assert _next_unplayed_reg_week(sched) == 1


def test_next_unplayed_reg_week_advances_past_finals():
    sched = pd.DataFrame([
        {"week": 1, "game_type": "REG", "home_score": 24, "away_score": 17},
        {"week": 2, "game_type": "REG", "home_score": None, "away_score": None},
        {"week": 19, "game_type": "POST", "home_score": None, "away_score": None},
    ])
    assert _next_unplayed_reg_week(sched) == 2


def test_next_unplayed_reg_week_falls_back_to_last_when_final():
    sched = pd.DataFrame([
        {"week": 1, "game_type": "REG", "home_score": 24, "away_score": 17},
        {"week": 18, "game_type": "REG", "home_score": 31, "away_score": 14},
        {"week": 19, "game_type": "POST", "home_score": None, "away_score": None},
    ])
    assert _next_unplayed_reg_week(sched) == 18


def _week_12_and_13() -> pd.DataFrame:
    """2026 Thanksgiving week (week 12, Nov 25–30) and the following week.

    Week 13 is Dec 3–7 and already has a line posted. That must not pull the
    default off week 12 while Sunday and Monday are still ahead.
    """
    return pd.DataFrame([
        {  # Wednesday, Nov 25, 8:00pm ET — final
            "week": 12, "game_type": "REG",
            "home_score": 26, "away_score": 13,
            "start_time": "2026-11-26T01:00:00+00:00",
        },
        {  # Sunday, Nov 29, 1:00pm ET — not kicked off on Sunday morning
            "week": 12, "game_type": "REG",
            "home_score": None, "away_score": None,
            "start_time": "2026-11-29T18:00:00+00:00",
        },
        {  # Monday, Nov 30, 8:15pm ET
            "week": 12, "game_type": "REG",
            "home_score": None, "away_score": None,
            "start_time": "2026-12-01T01:15:00+00:00",
        },
        {  # Thursday, Dec 3 — next week, line already up
            "week": 13, "game_type": "REG",
            "home_score": None, "away_score": None,
            "start_time": "2026-12-04T01:15:00+00:00",
            "market_spread": 1.5,
        },
    ])


def test_sunday_of_week_12_stays_current_when_week_13_markets_are_posted():
    """Nov 29, 2026 is NFL week 12 (Thanksgiving week runs Nov 25–30).

    Week 13 is Dec 3–7. Lines for that week do not make it the current week
    while Sunday's slate and Monday night have not been played.
    """
    sunday_morning = datetime(2026, 11, 29, 14, 30, tzinfo=U)  # 9:30am ET
    assert _next_unplayed_reg_week(_week_12_and_13(), now=sunday_morning) == 12


def test_monday_night_in_progress_stays_on_week_12():
    during_mnf = datetime(2026, 12, 1, 2, 0, tzinfo=U)  # 9:00pm ET, kickoff was 8:15
    assert _next_unplayed_reg_week(_week_12_and_13(), now=during_mnf) == 12


def test_advances_to_week_13_after_the_last_game_even_if_the_score_is_blank():
    """Tuesday after Monday night. The score row is still empty — a missed
    ingest must not leave the board on the week that is over."""
    tuesday = datetime(2026, 12, 1, 18, 0, tzinfo=U)  # 1:00pm ET
    assert _next_unplayed_reg_week(_week_12_and_13(), now=tuesday) == 13


def test_final_score_advances_without_waiting_for_the_grace_window():
    sched = _week_12_and_13()
    sched.loc[sched["week"] == 12, "home_score"] = 20
    sched.loc[sched["week"] == 12, "away_score"] = 17
    during_what_would_have_been_mnf = datetime(2026, 12, 1, 2, 0, tzinfo=U)
    assert _next_unplayed_reg_week(sched, now=during_what_would_have_been_mnf) == 13


def test_week_menu_uses_deduped_schedule_counts():
    sched = pd.DataFrame([
        {"week": 12, "game_type": "REG"},
        {"week": 13, "game_type": "REG"},
        {"week": 13, "game_type": "REG"},
    ])
    raw_table = [{"week": 12, "games": 32}, {"week": 13, "games": 14}]
    assert _slate_week_menu(sched, raw_table) == [
        {"week": 12, "games": 1},
        {"week": 13, "games": 2},
    ]


def test_week_menu_falls_back_to_table_counts_without_a_schedule():
    raw_table = [{"week": 12, "games": 16}]
    assert _slate_week_menu(None, raw_table) == raw_table


def test_reg_weeks_from_sched_ignores_preseason():
    sched = pd.DataFrame([
        {"week": 1, "game_type": "PRE"},
        {"week": 1, "game_type": "REG"},
        {"week": 1, "game_type": "REG"},
        {"week": 2, "game_type": "REG"},
    ])
    assert _reg_weeks_from_sched(sched) == [
        {"week": 1, "games": 2},
        {"week": 2, "games": 1},
    ]
