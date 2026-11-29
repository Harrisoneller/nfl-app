"""H2H unit bars and the W-L record follow the in-progress season.

Before week 4 (fewer than MIN_COMPLETED_REG_WEEKS_FOR_CURRENT_PROFILE
regular-season weeks behind the slate) the page keeps the prior season.
The same fallback applies when the current season's team aggregates are
not materialized yet. These tests monkeypatch the schedule release the
way tests/test_h2h_schedule.py does, and never call habitatring.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import pytest

from app.adapters.data.nfl_data_py_adapter import nfl
from app.services import h2h_service

WEEK12 = datetime(2026, 11, 29, 15, tzinfo=UTC)
WEEK3 = datetime(2026, 9, 27, 15, tzinfo=UTC)

CURRENT_AGGS = {
    "SEA": {"off_epa_per_play": 0.12, "points_per_game": 27.0},
    "SF": {"off_epa_per_play": 0.04, "points_per_game": 23.0},
}
PRIOR_AGGS = {
    "SEA": {"off_epa_per_play": 0.2, "points_per_game": 28.0},
    "SF": {"off_epa_per_play": 0.08, "points_per_game": 24.0},
}


def _record_for(team: str, season: int) -> dict[str, int]:
    table = {
        (2026, "SEA"): {"wins": 8, "losses": 3, "ties": 0},
        (2026, "SF"): {"wins": 6, "losses": 5, "ties": 0},
        (2025, "SEA"): {"wins": 17, "losses": 3, "ties": 0},
        (2025, "SF"): {"wins": 13, "losses": 6, "ties": 0},
    }
    return dict(table.get((season, team), {"wins": 0, "losses": 0, "ties": 0}))


def _rows(open_week: int) -> list[dict]:
    """One REG game per week. Weeks before ``open_week`` are final."""
    rows = [
        {
            "game_id": "2026_01_SF_SEA_PRE",
            "season": 2026,
            "game_type": "PRE",
            "week": 3,
            "gameday": "2026-08-22",
            "gametime": "16:00",
            "home_team": "SF",
            "away_team": "SEA",
            "home_score": 17,
            "away_score": 13,
            "stadium": "Levi's Stadium",
            "location": "Home",
        }
    ]
    for week in range(1, 19):
        final = week < open_week
        if week == 12:
            gameday = "2026-11-29"
        elif week == 3:
            gameday = "2026-09-27"
        elif week < 3:
            gameday = f"2026-09-{6 + (week - 1) * 7:02d}"
        else:
            gameday = f"2026-10-{min(4 + (week - 4) * 7, 25):02d}"
        rows.append({
            "game_id": f"2026_{week:02d}_SEA_SF",
            "season": 2026,
            "game_type": "REG",
            "week": week,
            "gameday": gameday,
            "gametime": "13:00",
            "home_team": "SF",
            "away_team": "SEA",
            "home_score": 24 if final else None,
            "away_score": 20 if final else None,
            "stadium": "Levi's Stadium",
            "location": "Home",
        })
    return rows


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    *,
    rows: list[dict],
    now: datetime,
    aggs_by_season: dict[int, dict],
) -> dict[str, list]:
    seen: dict[str, list] = {"profile": [], "record": [], "legacy": []}
    frame = pd.DataFrame(rows)

    async def _schedules(season: int):
        out = frame[frame["season"] == int(season)].copy()
        return out.reset_index(drop=True)

    def _legacy(*_args, **_kwargs):
        seen["legacy"].append(1)
        raise AssertionError("habitatring import_schedules must not run")

    async def _aggs(season: int, allow_live_fallback: bool = True):
        assert allow_live_fallback is False or season in aggs_by_season
        return dict(aggs_by_season.get(int(season)) or {})

    async def _profile(team_id: str, season: int):
        seen["profile"].append(int(season))
        return {
            "team_id": team_id,
            "season": int(season),
            "metrics": {},
            "record": _record_for(team_id, int(season)),
        }

    async def _record(team_id: str, season: int):
        seen["record"].append((team_id, int(season)))
        return _record_for(team_id, int(season))

    async def _revision(season: int) -> str:
        return f"rev{int(season)}"

    async def _market(*_args, **_kwargs):
        return None

    async def _history(*_args, **_kwargs):
        return {"a_wins": 0, "b_wins": 0, "ties": 0, "games": []}

    def _predict(*_args, **_kwargs):
        return {
            "predicted_home_score": 24.0,
            "predicted_away_score": 21.0,
            "home_win_prob": 0.55,
            "away_win_prob": 0.45,
            "predicted_spread": -3.0,
            "model_version": "epa-elo-ctx-v4",
        }

    async def _week(*_args, **_kwargs):
        return {"season": 2026, "week": 12, "games": []}

    monkeypatch.setattr(h2h_service, "latest_completed_season", lambda: 2025)
    monkeypatch.setattr(h2h_service, "_profile_clock", lambda: now)
    monkeypatch.setattr(h2h_service._nfl, "schedules_df", _schedules)
    monkeypatch.setattr(nfl, "import_schedules", _legacy)
    monkeypatch.setattr(h2h_service.analytics_service, "_team_pbp_aggregates", _aggs)
    monkeypatch.setattr(h2h_service.analytics_service, "team_profile", _profile)
    monkeypatch.setattr(h2h_service.analytics_service, "_team_record", _record)
    monkeypatch.setattr(h2h_service.analytics_service, "_aggregate_revision", _revision)
    monkeypatch.setattr(h2h_service.elo_service, "current_ratings", lambda _db: {"SEA": 1600.0, "SF": 1550.0})
    monkeypatch.setattr(h2h_service.elo_service, "rating_to_grade", lambda _r: "B")
    monkeypatch.setattr(h2h_service.elo_service, "rating_history", lambda _db, _team: [])
    monkeypatch.setattr(h2h_service.betting_service, "matchup_market_context", _market)
    monkeypatch.setattr(h2h_service.predictions_service, "predict_game", _predict)
    monkeypatch.setattr(h2h_service.predictions_service, "predict_week", _week)
    monkeypatch.setattr(h2h_service, "_historical_h2h", _history)
    monkeypatch.setattr(h2h_service, "_posted_line_history", lambda *_a, **_k: {})
    monkeypatch.setattr(h2h_service, "_final_games_count", lambda _db, _season: 48)
    monkeypatch.setattr(h2h_service, "_latest_cached_h2h", lambda *_a, **_k: None)
    return seen


def _assert_no_cover(payload: dict) -> None:
    blob = str(payload).lower()
    assert "cover_prob" not in blob
    assert "over_prob" not in blob
    assert "under_prob" not in blob


async def _payload(monkeypatch: pytest.MonkeyPatch, **kwargs) -> tuple[dict, dict]:
    seen = _patch(monkeypatch, **kwargs)
    payload = await h2h_service._compute_head_to_head(object(), "SEA", "SF", 2026)
    return payload, seen


async def _cache_key(monkeypatch: pytest.MonkeyPatch) -> str:
    captured: dict[str, str] = {}

    async def _get_or_compute(**kwargs):
        captured["key"] = kwargs["key"]
        return {"team_a": "SEA", "team_b": "SF", "season": 2026, "profile": {}}

    monkeypatch.setattr(h2h_service.artifact_cache, "get_or_compute", _get_or_compute)
    await h2h_service.head_to_head(object(), "SEA", "SF", 2026)
    return captured["key"]


@pytest.mark.asyncio
async def test_week12_profile_and_record_use_the_current_season(monkeypatch):
    """Mid-season: three or more regular-season weeks are complete."""
    assert h2h_service.MIN_COMPLETED_REG_WEEKS_FOR_CURRENT_PROFILE == 3
    payload, seen = await _payload(
        monkeypatch,
        rows=_rows(open_week=12),
        now=WEEK12,
        aggs_by_season={2026: CURRENT_AGGS, 2025: PRIOR_AGGS},
    )
    assert payload["profile_season"] == 2026
    assert payload["profile_basis"] == "current"
    assert payload["record"]["season"] == 2026
    assert payload["record"]["a"] == {"wins": 8, "losses": 3, "ties": 0}
    assert payload["record"]["b"] == {"wins": 6, "losses": 5, "ties": 0}
    assert payload["profile"]["a"]["season"] == 2026
    assert payload["profile"]["b"]["season"] == 2026
    assert set(seen["profile"]) == {2026}
    assert {season for _team, season in seen["record"]} == {2026}
    assert payload["record"]["a"]["wins"] != 17
    key = await _cache_key(monkeypatch)
    assert key.endswith(":lines3:sched:cs1:hl1")
    assert "aggrev2026" in key
    _assert_no_cover(payload)


@pytest.mark.asyncio
async def test_before_week4_profile_falls_back_to_the_prior_season(monkeypatch):
    """Week 3 is the current slate, so only two regular-season weeks are complete."""
    payload, seen = await _payload(
        monkeypatch,
        rows=_rows(open_week=3),
        now=WEEK3,
        aggs_by_season={2026: CURRENT_AGGS, 2025: PRIOR_AGGS},
    )
    assert payload["profile_season"] == 2025
    assert payload["profile_basis"] == "prior_season_fallback"
    assert payload["record"]["season"] == 2025
    assert payload["record"]["a"] == {"wins": 17, "losses": 3, "ties": 0}
    assert payload["record"]["b"] == {"wins": 13, "losses": 6, "ties": 0}
    assert payload["profile"]["a"]["season"] == 2025
    assert set(seen["profile"]) == {2025}
    assert {season for _team, season in seen["record"]} == {2025}
    key = await _cache_key(monkeypatch)
    assert key.endswith(":cs1:hl1")
    assert "aggrev2025" in key
    _assert_no_cover(payload)


@pytest.mark.asyncio
async def test_missing_current_aggregates_fall_back_with_the_prior_label(monkeypatch):
    """Week 12, but the derive has not materialized 2026 team aggregates."""
    payload, seen = await _payload(
        monkeypatch,
        rows=_rows(open_week=12),
        now=WEEK12,
        aggs_by_season={2026: {}, 2025: PRIOR_AGGS},
    )
    assert payload["profile_season"] == 2025
    assert payload["profile_basis"] == "prior_season_fallback"
    assert payload["record"]["season"] == 2025
    assert payload["record"]["a"]["wins"] == 17
    assert payload["record"]["b"]["wins"] == 13
    assert payload["profile"]["a"]["season"] == 2025
    assert payload["profile"]["b"]["record"]["wins"] == 13
    assert 2026 not in seen["profile"]
    key = await _cache_key(monkeypatch)
    assert key.endswith(":cs1:hl1")
    assert "aggrev2025" in key
    _assert_no_cover(payload)
    assert seen["legacy"] == []
