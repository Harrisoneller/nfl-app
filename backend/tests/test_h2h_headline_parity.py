"""H2H and the week slate share one qb-ridge-v5 headline.

The week page reads the cached week artifact. H2H used to recompute the same
game with the legacy v4 model and cache that for up to a day. These tests
pin the shared row: margin, win probability, total, and model version.
"""
from __future__ import annotations

import time

import pandas as pd
import pytest

from app.services import h2h_service, predictions_service

GAME_ID = "2026_12_SEA_SF"
COMPUTED_AT = "2026-11-29T15:04:00+00:00"


def _v5_prediction() -> dict:
    return {
        "home_win_prob": 0.392,
        "away_win_prob": 0.608,
        "predicted_spread": 4.2,
        "predicted_total": 42.9,
        "predicted_home_score": 19.4,
        "predicted_away_score": 23.5,
        "model_version": "qb-ridge-v5",
        "prediction_basis": "model_only",
        "computed_at": COMPUTED_AT,
        "distribution": {
            "expected_margin": -4.2,
            "expected_total": 42.9,
            "margin_sd": 13.5,
            "margin_interval_80": [-21.5, 13.1],
        },
        "inputs": {
            "v5": {
                "model_version": "qb-ridge-v5",
                "qb": {
                    "home_qb_name": "Mac Jones",
                    "away_qb_name": "Sam Darnold",
                },
            },
        },
    }


def _week_payload(games: list[dict] | None = None) -> dict:
    if games is None:
        games = [{
            "id": GAME_ID,
            "season": 2026,
            "week": 12,
            "gameday": "2026-11-29",
            "gametime": "16:25",
            "home_team_id": "SF",
            "away_team_id": "SEA",
            "home_elo": 1520.0,
            "away_elo": 1600.0,
            "prediction": _v5_prediction(),
        }]
    return {
        "season": 2026,
        "week": 12,
        "computed_at": COMPUTED_AT,
        "games": games,
    }


def _meeting() -> dict:
    return {
        "game_id": GAME_ID,
        "season": 2026,
        "week": 12,
        "gameday": "2026-11-29",
        "gametime": "16:25",
        "kickoff": "2026-11-29T21:25:00+00:00",
        "start_time": "2026-11-29T21:25:00+00:00",
        "home_team": "SF",
        "away_team": "SEA",
        "neutral_site": False,
        "hypothetical": False,
        "played": False,
        "home_score": None,
        "away_score": None,
    }


def _legacy_prediction() -> dict:
    return {
        "model_version": "epa-elo-ctx-v4",
        "home_win_prob": 0.58,
        "away_win_prob": 0.42,
        "predicted_spread": -2.5,
        "predicted_total": 46.0,
        "predicted_home_score": 24.2,
        "predicted_away_score": 21.8,
        "distribution": {"expected_margin": 2.5, "margin_sd": 13.5},
    }


def _stale_v4() -> dict:
    return {
        "team_a": "SEA",
        "team_b": "SF",
        "season": 2026,
        "predicted_matchup": {
            "home_team": "SF",
            "away_team": "SEA",
            "week": 12,
            "game_id": GAME_ID,
            "hypothetical": False,
            "neutral_site": False,
            "prediction": {
                "model_version": "epa-elo-ctx-v4",
                "prediction_basis": "model_only",
                "projection_source": "legacy_fallback",
                "home_win_prob": 0.61,
                "away_win_prob": 0.39,
                "predicted_spread": -3.0,
                "predicted_total": 47.0,
                "predicted_home_score": 25.0,
                "predicted_away_score": 22.0,
                "distribution": {"expected_margin": 3.0, "margin_sd": 13.5},
            },
        },
        "projection": {
            "home_team": "SF",
            "away_team": "SEA",
            "home_win_prob": 0.61,
            "expected_margin": 3.0,
            "model_version": "epa-elo-ctx-v4",
            "projection_source": "legacy_fallback",
            "home_score": 25.0,
            "away_score": 22.0,
        },
        "decision_metrics": [{
            "key": "injury_adjusted_spread_proxy",
            "label": "Availability-adjusted spread proxy",
            "value": -2.55,
        }],
    }


def _quiet(monkeypatch: pytest.MonkeyPatch, *, meeting, week_payload, legacy) -> dict:
    calls: dict = {"predict_game": 0, "predict_week": 0, "neutral": None, "week_arg": None}

    async def _rev(_season):
        return "rev1"

    async def _record(_team, _season):
        return {"wins": 1, "losses": 1, "ties": 0}

    async def _aggs(_season, allow_live_fallback=False):
        return {}

    async def _profile(_team, season=None):
        return {"season": season, "metrics": {}}

    async def _meet(_season, _a, _b, now=None):
        return meeting

    async def _history(*_args, **_kwargs):
        return {"a_wins": 0, "b_wins": 0, "ties": 0, "games": []}

    async def _market(_db, **_kwargs):
        return None

    async def _predict_week(_db, _season, week):
        calls["predict_week"] += 1
        calls["week_arg"] = week
        return week_payload

    def _predict_game(*_args, **kwargs):
        calls["predict_game"] += 1
        calls["neutral"] = kwargs.get("neutral_site", False)
        return dict(legacy)

    async def _cache(**kwargs):
        calls["cache_key"] = kwargs.get("key")
        return await kwargs["compute"]()

    async def _peek(season, week, game_id):
        calls["peek"] = (season, week, game_id)
        return week_payload

    async def _profile_season(season, now=None):
        return season, "current"

    monkeypatch.setattr(h2h_service, "_final_games_count", lambda _db, _season: 40)
    monkeypatch.setattr(h2h_service, "resolve_profile_season", _profile_season)
    monkeypatch.setattr(h2h_service.analytics_service, "_aggregate_revision", _rev)
    monkeypatch.setattr(h2h_service.analytics_service, "_team_record", _record)
    monkeypatch.setattr(h2h_service.analytics_service, "_team_pbp_aggregates", _aggs)
    monkeypatch.setattr(h2h_service.analytics_service, "team_profile", _profile)
    monkeypatch.setattr(
        h2h_service.elo_service,
        "current_ratings",
        lambda _db, season=None: {"SEA": 1500.0, "SF": 1520.0, "GB": 1500.0, "DAL": 1510.0},
    )
    monkeypatch.setattr(h2h_service.elo_service, "rating_history", lambda _db, _team: [])
    monkeypatch.setattr(h2h_service, "_scheduled_meeting", _meet)
    monkeypatch.setattr(h2h_service, "_historical_h2h", _history)
    monkeypatch.setattr(h2h_service, "_posted_line_history", lambda *_a, **_k: {})
    monkeypatch.setattr(h2h_service.betting_service, "matchup_market_context", _market)
    monkeypatch.setattr(h2h_service.predictions_service, "predict_week", _predict_week)
    monkeypatch.setattr(h2h_service.predictions_service, "predict_game", _predict_game)
    monkeypatch.setattr(h2h_service.artifact_cache, "get_or_compute", _cache)
    monkeypatch.setattr(h2h_service, "_latest_cached_h2h", lambda *_a, **_k: None)
    monkeypatch.setattr(h2h_service, "_read_week_headline", _peek)
    return calls


def _no_proxy(payload: dict) -> None:
    metrics = payload.get("decision_metrics") or []
    assert all(row.get("key") != "injury_adjusted_spread_proxy" for row in metrics)


@pytest.mark.asyncio
async def test_week_slate_and_h2h_share_the_v5_headline(monkeypatch):
    week = _week_payload()
    calls = _quiet(
        monkeypatch,
        meeting=_meeting(),
        week_payload=week,
        legacy=_legacy_prediction(),
    )
    result = await h2h_service.head_to_head(object(), "SEA", "SF", 2026)
    row = predictions_service._flatten_slate_game(week["games"][0])
    proj = result["projection"]

    assert proj["expected_margin"] == row["distribution"]["expected_margin"] == -4.2
    assert proj["home_win_prob"] == row["home_win_prob"] == 0.392
    assert result["predicted_matchup"]["prediction"]["predicted_total"] == row["predicted_total"] == 42.9
    assert proj["model_version"] == row["model_version"] == "qb-ridge-v5"
    assert proj["prediction_basis"] == row["prediction_basis"] == "model_only"
    assert proj["projection_source"] == "week_predictions"
    assert proj["computed_at"] == COMPUTED_AT
    assert proj["qb"]["home_qb_name"] == "Mac Jones"
    assert proj["home_score"] == 19.4
    assert proj["away_score"] == 23.5
    assert calls["predict_game"] == 0
    assert calls["predict_week"] == 1
    assert calls["week_arg"] == 12
    assert str(calls["cache_key"]).endswith(":lines3:sched:cs1:hl1")
    assert "projection_source" not in week["games"][0]["prediction"]
    _no_proxy(result)
    assert "cover_prob" not in str(result).lower()


@pytest.mark.asyncio
async def test_stale_v4_cache_is_overlaid_with_v5(monkeypatch):
    stale = _stale_v4()
    week = _week_payload()

    async def _rev(_season):
        return "rev1"

    async def _fail(**kwargs):
        calls["cache_key"] = kwargs.get("key")
        raise RuntimeError("cold compute")

    async def _peek(_season, _week, _game_id):
        return week

    async def _profile_season(season, now=None):
        return season, "current"

    calls: dict = {}
    monkeypatch.setattr(h2h_service, "_final_games_count", lambda _db, _season: 40)
    monkeypatch.setattr(h2h_service, "resolve_profile_season", _profile_season)
    monkeypatch.setattr(h2h_service.analytics_service, "_aggregate_revision", _rev)
    monkeypatch.setattr(
        h2h_service,
        "_latest_cached_h2h",
        lambda *_a, **_k: {"key": "SEA:SF:2026:v1:agg0:lines3:sched", "payload": stale},
    )
    monkeypatch.setattr(h2h_service.artifact_cache, "get_or_compute", _fail)
    monkeypatch.setattr(h2h_service, "_read_week_headline", _peek)

    result = await h2h_service.head_to_head(object(), "SEA", "SF", 2026)
    proj = result["projection"]
    assert proj["model_version"] == "qb-ridge-v5"
    assert proj["home_win_prob"] == 0.392
    assert proj["expected_margin"] == -4.2
    assert proj["projection_source"] == "week_predictions"
    assert proj["computed_at"] == COMPUTED_AT
    assert proj["qb"]["home_qb_name"] == "Mac Jones"
    assert result["predicted_matchup"]["prediction"]["predicted_total"] == 42.9
    assert stale["projection"]["model_version"] == "epa-elo-ctx-v4"
    assert stale["predicted_matchup"]["prediction"]["projection_source"] == "legacy_fallback"
    assert stale["decision_metrics"][0]["key"] == "injury_adjusted_spread_proxy"
    _no_proxy(result)
    assert str(calls["cache_key"]).endswith(":lines3:sched:cs1:hl1")
    assert result["_cache"]["served_stale"] is True


@pytest.mark.asyncio
async def test_missing_week_row_is_legacy_fallback(monkeypatch):
    week = _week_payload(games=[{
        "id": "2026_12_NYJ_MIA",
        "home_team_id": "MIA",
        "away_team_id": "NYJ",
        "prediction": _v5_prediction(),
    }])
    calls = _quiet(
        monkeypatch,
        meeting=_meeting(),
        week_payload=week,
        legacy=_legacy_prediction(),
    )
    result = await h2h_service.head_to_head(object(), "SEA", "SF", 2026)
    proj = result["projection"]
    assert proj["projection_source"] == "legacy_fallback"
    assert proj["model_version"] == "epa-elo-ctx-v4"
    assert proj["home_win_prob"] == 0.58
    assert proj["expected_margin"] == 2.5
    assert result["predicted_matchup"]["prediction"]["predicted_total"] == 46.0
    assert calls["predict_game"] == 1
    assert calls["predict_week"] == 1
    _no_proxy(result)


@pytest.mark.asyncio
async def test_hypothetical_pair_stays_v4(monkeypatch):
    week = _week_payload()
    calls = _quiet(
        monkeypatch,
        meeting=None,
        week_payload=week,
        legacy=_legacy_prediction(),
    )
    result = await h2h_service.head_to_head(object(), "GB", "DAL", 2026)
    proj = result["projection"]
    matchup = result["predicted_matchup"]
    assert matchup["hypothetical"] is True
    assert matchup["neutral_site"] is True
    assert matchup["home_team"] == "GB"
    assert matchup["away_team"] == "DAL"
    assert proj["projection_source"] == "hypothetical_v4"
    assert proj["model_version"] == "epa-elo-ctx-v4"
    assert proj["home_win_prob"] == 0.58
    assert calls["neutral"] is True
    assert calls["predict_week"] == 0
    assert calls.get("peek") is None
    _no_proxy(result)


@pytest.mark.asyncio
async def test_unread_week_artifact_keeps_the_embedded_label(monkeypatch):
    async def _none(_season, _week, _game_id):
        return None

    monkeypatch.setattr(h2h_service, "_read_week_headline", _none)
    payload = _stale_v4()
    out = await h2h_service._overlay_week_headline(payload)
    assert out is payload
    assert out["predicted_matchup"]["prediction"]["projection_source"] == "legacy_fallback"
    assert out["predicted_matchup"]["prediction"]["model_version"] == "epa-elo-ctx-v4"


@pytest.mark.asyncio
async def test_headline_peek_timeout_does_not_wait_out_the_caller(monkeypatch):
    def _slow(_season, _week, _game_id):
        time.sleep(2)

    monkeypatch.setattr(h2h_service, "_peek_week_artifact_sync", _slow)
    monkeypatch.setattr(h2h_service, "_HEADLINE_PEEK_TIMEOUT_SECONDS", 0.05)
    started = time.monotonic()
    got = await h2h_service._read_week_headline(2026, 12, GAME_ID)
    elapsed = time.monotonic() - started
    assert got is None
    assert elapsed < 1.0


@pytest.mark.asyncio
async def test_week_slate_returns_computed_at_without_bumping_the_cache_tag(monkeypatch):
    payload = _week_payload()

    async def _week(_db, _season, _week):
        return payload

    async def _sched(_season, db=None):
        return pd.DataFrame([{
            "week": 12,
            "game_type": "REG",
            "home_team": "SF",
            "away_team": "SEA",
            "home_score": None,
            "away_score": None,
        }])

    monkeypatch.setattr(predictions_service, "predict_week", _week)
    monkeypatch.setattr(predictions_service, "_season_schedule", _sched)
    monkeypatch.setattr(predictions_service, "_reg_weeks_from_db", lambda _db, _season: [])
    slate = await predictions_service.week_slate(object(), 2026, 12)
    assert slate["computed_at"] == COMPUTED_AT
    assert slate["model_version"] == "qb-ridge-v5"
    game = slate["games"][0]
    assert game["model_version"] == "qb-ridge-v5"
    assert game["prediction_basis"] == "model_only"
    assert game["home_win_prob"] == 0.392
    assert game["predicted_total"] == 42.9
    assert predictions_service._HEADLINE_CACHE_TAG == "headline-model"
    assert (
        predictions_service.week_predictions_cache_key(2026, None)
        == "2026:next:qb-ridge-v5:headline-model"
    )


@pytest.mark.asyncio
async def test_uncached_week_stamps_computed_at(monkeypatch):
    async def _no(_season, db=None):
        return None

    monkeypatch.setattr(predictions_service, "_season_schedule", _no)
    out = await predictions_service._predict_week_uncached(object(), 2026, 12)
    assert out["games"] == []
    assert isinstance(out["computed_at"], str)
    assert out["computed_at"].endswith("+00:00")
    assert "T" in out["computed_at"]
