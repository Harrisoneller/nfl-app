"""Live player numbers are market-blind.

The weekly board, next-game projection, season leaderboard, and over-prob
path must not call the prop-anchor or ADP-anchor helpers, and they must not
call the odds/props fetchers. Changing the market inputs must not change the
projected distribution. A direct call to the retired math is the positive
control: that call does move a number, so the invariance above is not vacuous.
"""
from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path

import pandas as pd
import pytest

from app.adapters.data.odds_api import TheOddsApiAdapter
from app.models.player import Player
from app.services import fantasy_market_service as fm
from app.services import param_registry
from app.services import player_predictions_service as pps
from app.services import player_projection_engine as engine
from app.services import player_props_service as props
from app.utils.seasons import latest_completed_season

_TEAMS = ["T1", "T2", "T3"]
_LINE = 250.5


class _StubResult:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return self

    def all(self):
        return list(self._items)


class _StubDB:
    def __init__(self, players):
        self._players = list(players)
        self._by_id = {p.id: p for p in players}

    def execute(self, _stmt):
        return _StubResult(self._players)

    def get(self, _model, pid):
        return self._by_id.get(pid)

    def query(self, *_a, **_k):
        raise RuntimeError("stub session has no overrides table")


def _mk_player(pid, name, pos, team, gsis=None, depth=None, status="Active"):
    return Player(
        id=pid, gsis_id=gsis, full_name=name, position=pos, team_id=team,
        status=status,
        metadata_json={"depth_chart_order": depth} if depth is not None else {},
    )


def _weekly_frame(_season: int) -> pd.DataFrame:
    rows = []
    stat_zero = {s: 0.0 for s in pps._ALL_STATS}
    for week in range(1, 6):
        rows.append({
            **stat_zero, "player_id": "00-001", "player_display_name": "Aaron Vet",
            "position": "QB", "week": week, "recent_team": "T1", "opponent_team": "T2",
            "attempts": 35.0, "completions": 24.0, "passing_yards": 280.0,
            "passing_tds": 2.0, "interceptions": 0.7, "carries": 3.0,
            "rushing_yards": 12.0, "rushing_tds": 0.1, "fantasy_points_ppr": 21.0,
        })
        rows.append({
            **stat_zero, "player_id": "00-003", "player_display_name": "Wide Guy",
            "position": "WR", "week": week, "recent_team": "T1", "opponent_team": "T3",
            "targets": 9.0, "receptions": 6.0, "receiving_yards": 82.0,
            "receiving_tds": 0.5, "fantasy_points_ppr": 20.0,
        })
    return pd.DataFrame(rows)


def _envs():
    out = {}
    for team in _TEAMS:
        opp = "T2" if team != "T2" else "T1"
        out[team] = [
            {
                "week": w, "gameday": "2099-01-01", "game_id": f"g{team}{w}",
                "game_script": "neutral", "predicted_total": 45.0,
                "opponent": opp, "is_home": True,
                "exp_pts_for": 23.0, "exp_pts_against": 22.0,
            }
            for w in (1, 2)
        ]
    return out


def _roster():
    return [
        _mk_player("s1", "Aaron Vet", "QB", "T1", gsis="00-001", depth=1),
        _mk_player("s4", "Wide Guy", "WR", "T1", gsis="00-003", depth=1),
    ]


def _projection_numbers(weekly, nxt, board, over):
    """The fields that are the model's numbers, not the display-only market block."""
    weekly_nums = [
        {
            "name": r["name"],
            "predicted": r.get("predicted"),
            "fantasy": r.get("fantasy"),
        }
        for r in weekly["players"]
        if not r.get("bye")
    ]
    season_nums = [
        {
            "name": r["name"],
            "stats": r.get("stats"),
            "fantasy_ppr": r.get("fantasy_ppr"),
            "fantasy_half_ppr": r.get("fantasy_half_ppr"),
            "fantasy_standard": r.get("fantasy_standard"),
        }
        for r in board["players"]
    ]
    game = (nxt.get("games") or [{}])[0]
    return {
        "weekly": weekly_nums,
        "next": {"predicted": game.get("predicted"), "fantasy": game.get("fantasy")},
        "season": season_nums,
        "over": {
            "mean": over.get("mean"),
            "sd": over.get("sd"),
            "median": over.get("median"),
            "over_prob": over.get("over_prob"),
            "under_prob": over.get("under_prob"),
        },
    }


@pytest.fixture()
def market_world(monkeypatch):
    """Stub the slate and expose a mutable market payload the paths must ignore."""
    season = latest_completed_season() + 1
    frames = {
        latest_completed_season(): _weekly_frame(latest_completed_season()),
        latest_completed_season() - 1: _weekly_frame(latest_completed_season() - 1),
    }
    market = {"line": 180.5, "over_prob": 0.22, "adp_pos_rank": 1, "books": 8}

    async def fake_frame(s):
        return frames.get(s)

    async def fake_envs(_db, _season):
        return _envs()

    async def fake_def(_season):
        return {}

    async def fake_adp(_db, _scoring, _season):
        rank = int(market["adp_pos_rank"])
        return {
            "aaron vet": {
                "adp": float(rank), "adp_overall_rank": rank, "adp_pos_rank": rank,
                "position": "QB", "trending_adds": 4,
            },
            "wide guy": {
                "adp": 12.0, "adp_overall_rank": 12, "adp_pos_rank": 6,
                "position": "WR", "trending_adds": 1,
            },
        }

    calls = {
        "market_anchors": 0,
        "bulk_anchors": 0,
        "anchor_target": 0,
        "anchor_from_item": 0,
        "implied_mean": 0,
        "poisson": 0,
        "adp_anchor": 0,
        "props_rows": 0,
        "odds_fetch": 0,
    }

    def _count(key, fn):
        def wrapped(*a, **k):
            calls[key] += 1
            return fn(*a, **k)
        return wrapped

    def fake_latest_rows(_db, player_name=None):
        calls["props_rows"] += 1
        # A shape the old anchor path would have consumed, if it still ran.
        return [{
            "market": "player_pass_yds",
            "player_name": player_name or "Aaron Vet",
            "line": market["line"],
            "books": market["books"],
            "market_over_prob": market["over_prob"],
        }]

    async def fake_odds(self, event_id, markets):  # noqa: ARG001
        calls["odds_fetch"] += 1
        raise AssertionError("live projection paths must not call the Odds API")

    monkeypatch.setattr(pps, "_player_weekly_frame", fake_frame)
    monkeypatch.setattr(pps, "league_game_environments", fake_envs)
    monkeypatch.setattr(pps, "positional_defense_factors", fake_def)
    monkeypatch.setattr(fm, "adp_board", fake_adp)
    monkeypatch.setattr(pps.cache, "get", lambda *_a, **_k: None)
    monkeypatch.setattr(pps.cache, "set", lambda *_a, **_k: None)
    monkeypatch.setattr(pps, "_market_anchors", _count("market_anchors", pps._market_anchors))
    monkeypatch.setattr(pps, "_bulk_market_anchors", _count("bulk_anchors", pps._bulk_market_anchors))
    monkeypatch.setattr(pps, "_anchor_target", _count("anchor_target", pps._anchor_target))
    monkeypatch.setattr(
        pps, "_anchor_from_consensus_item",
        _count("anchor_from_item", pps._anchor_from_consensus_item),
    )
    monkeypatch.setattr(engine, "market_implied_mean", _count("implied_mean", engine.market_implied_mean))
    monkeypatch.setattr(
        engine, "poisson_rate_from_over_prob",
        _count("poisson", engine.poisson_rate_from_over_prob),
    )
    monkeypatch.setattr(fm, "apply_adp_anchor", _count("adp_anchor", fm.apply_adp_anchor))
    monkeypatch.setattr(props, "_latest_rows", fake_latest_rows)
    monkeypatch.setattr(TheOddsApiAdapter, "fetch_event_player_props", fake_odds)
    return season, market, calls


# Projection numbers from this fixture on main (bb7e11a), before the display
# field was removed. The live paths must still produce these values.
_MAIN_NUMBERS = Path(__file__).parent / "fixtures" / "player_proj_main_numbers.json"


def _has_key(obj, key: str) -> bool:
    if isinstance(obj, dict):
        if key in obj:
            return True
        return any(_has_key(v, key) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_key(v, key) for v in obj)
    return False


def _json_roundtrip(obj):
    return json.loads(json.dumps(obj, sort_keys=True))


def _run_paths(db, season):
    weekly = asyncio.run(pps.weekly_projection_board(db, season=season, scoring="ppr"))
    nxt = asyncio.run(pps.player_game_predictions(db, "s1", season))
    board = asyncio.run(pps.projection_leaderboard(db, season=season, scoring="ppr"))
    over = asyncio.run(pps.stat_over_probability(db, "s1", "passing_yards", _LINE, season))
    return weekly, nxt, board, over


def test_live_paths_ignore_market_inputs(market_world):
    season, market, calls = market_world
    db = _StubDB(_roster())

    weekly_a, nxt_a, board_a, over_a = _run_paths(db, season)
    nums_a = _projection_numbers(weekly_a, nxt_a, board_a, over_a)

    market["line"] = 340.5
    market["over_prob"] = 0.81
    market["adp_pos_rank"] = 28
    market["books"] = 2
    weekly_b, nxt_b, board_b, over_b = _run_paths(db, season)
    nums_b = _projection_numbers(weekly_b, nxt_b, board_b, over_b)

    assert nums_a == nums_b
    assert all(n == 0 for n in calls.values()), calls
    assert nxt_a.get("error") is None and nxt_a.get("games")
    assert nums_a["next"]["predicted"]["passing_yards"]["mean"] > 0
    assert nums_a["over"]["over_prob"] is not None
    assert any(r["fantasy_ppr"]["mean"] > 0 for r in nums_a["season"])
    assert any(r["predicted"] for r in nums_a["weekly"])

    game = nxt_a["games"][0]["predicted"]["passing_yards"]
    assert "market_anchor" not in game
    assert "quantiles" not in game or "market_anchor" not in game
    assert engine.projection_over_prob(game, _LINE) == pytest.approx(over_a["over_prob"], abs=1e-4)
    label = "player-proj-v2+player-opp-v1+market-blind+team-ctx-v5(mkt)"
    assert nxt_a["model_version"] == label
    assert nxt_a["projection_basis"].endswith("+team-ctx-v5(mkt)")
    assert weekly_a["model_version"] == label
    assert board_a["model_version"] == label
    assert over_a["model_version"] == label
    for row in board_a["players"]:
        for fmt in ("fantasy_ppr", "fantasy_half_ppr", "fantasy_standard"):
            assert "adp_anchor" not in (row.get(fmt) or {})
    # The book line is still a threshold on the finished distribution: a
    # different line changes P(over) without changing the mean.
    other = asyncio.run(pps.stat_over_probability(db, "s1", "passing_yards", _LINE + 40, season))
    assert other["mean"] == over_a["mean"]
    assert other["over_prob"] != over_a["over_prob"]


def test_response_omits_adp_weight_and_matches_main_fixture(market_world):
    """The response has no adp_weight key, and the numbers match main."""
    season, _market, calls = market_world
    db = _StubDB(_roster())
    weekly, nxt, board, over = _run_paths(db, season)
    label = "player-proj-v2+player-opp-v1+market-blind+team-ctx-v5(mkt)"
    assert nxt["model_version"] == label
    assert weekly["model_version"] == label
    assert board["model_version"] == label
    assert over["model_version"] == label

    for payload in (weekly, nxt, board, over):
        assert not _has_key(payload, "adp_weight")

    for row in board["players"]:
        market = row["market"]
        assert "adp_weight" not in market
        assert "adp" in market
        assert "trending_adds" in market
        assert "value_vs_adp" in market
    assert weekly["players"]
    for row in weekly["players"]:
        assert set(row["market"]) == {"adp", "adp_pos_rank", "trending_adds"}

    nums = _projection_numbers(weekly, nxt, board, over)
    expected = json.loads(_MAIN_NUMBERS.read_text())
    assert _json_roundtrip(nums) == expected

    consensus = asyncio.run(
        pps.projection_leaderboard(db, season=season, scoring="ppr", sort="consensus")
    )
    assert consensus["sort"] == "fantasy"
    assert not _has_key(consensus, "adp_weight")
    assert [p["name"] for p in consensus["players"]] == [p["name"] for p in expected["season"]]
    for row, snap in zip(consensus["players"], expected["season"]):
        assert _json_roundtrip({
            "stats": row["stats"],
            "fantasy_ppr": row["fantasy_ppr"],
            "fantasy_half_ppr": row["fantasy_half_ppr"],
            "fantasy_standard": row["fantasy_standard"],
        }) == {
            "stats": snap["stats"],
            "fantasy_ppr": snap["fantasy_ppr"],
            "fantasy_half_ppr": snap["fantasy_half_ppr"],
            "fantasy_standard": snap["fantasy_standard"],
        }
    assert all(n == 0 for n in calls.values()), calls


def test_registry_cannot_turn_anchors_back_on(market_world):
    season, _market, calls = market_world
    db = _StubDB(_roster())
    base = _projection_numbers(*_run_paths(db, season))
    with param_registry.overlay({
        "props.anchor_weight_per_book": 0.4,
        "props.anchor_weight_cap": 0.9,
        "props.anchor_weight_cap_scoring": 0.9,
        "props.price_shift_cap_sd": 2.0,
        "adp.weight_preseason": 1.0,
        "adp.weight_decay_per_week": 0.0,
        "adp.weight_floor": 1.0,
    }):
        moved = _projection_numbers(*_run_paths(db, season))
    assert base == moved
    assert all(n == 0 for n in calls.values()), calls


def test_consensus_sort_falls_back_to_model_order(market_world):
    """sort=consensus no longer reorders the season board by ADP."""
    season, market, _calls = market_world
    db = _StubDB(_roster())
    model = asyncio.run(
        pps.projection_leaderboard(db, season=season, scoring="ppr", sort="fantasy")
    )
    model_names = [p["name"] for p in model["players"]]
    assert len(model_names) >= 2

    def names_for(sort: str) -> list[str]:
        resp = asyncio.run(
            pps.projection_leaderboard(db, season=season, scoring="ppr", sort=sort)
        )
        assert resp["sort"] == "fantasy"
        for row in resp["players"]:
            assert "consensus_rank" not in row
            assert "consensus_rank_score" not in row
            assert "market" in row  # ADP and trending stay display-only
        return [p["name"] for p in resp["players"]]

    market["adp_pos_rank"] = 1
    assert names_for("consensus") == model_names
    market["adp_pos_rank"] = 250
    assert names_for("consensus") == model_names
    assert names_for("fantasy") == model_names

    # Positive control: the retired blend would reorder these ranks.
    early = [
        fm.consensus_rank_score(i, 1 if i == 1 else 250, 0)
        for i, _name in enumerate(model_names, start=1)
    ]
    flipped = [
        fm.consensus_rank_score(i, 250 if i == 1 else 1, 0)
        for i, _name in enumerate(model_names, start=1)
    ]
    assert sorted(range(len(early)), key=early.__getitem__) != sorted(
        range(len(flipped)), key=flipped.__getitem__,
    )


def test_projection_functions_have_no_anchor_argument():
    assert "anchor" not in inspect.signature(pps._project_stat_for_game).parameters
    assert "anchor" not in inspect.signature(pps._project_stat_opportunity).parameters


def test_positive_control_retired_math_still_moves_a_number():
    """The spies above would be vacuous if the retired functions were no-ops."""
    cheap = engine.market_implied_mean(250.5, 0.35, 60.0)
    juiced = engine.market_implied_mean(250.5, 0.70, 60.0)
    assert cheap < 250.5 < juiced

    low = pps._anchor_target(
        "passing_yards", {"line": 200.5, "books": 6, "over_prob": 0.35}, 40.0,
    )
    high = pps._anchor_target(
        "passing_yards", {"line": 320.5, "books": 6, "over_prob": 0.70}, 40.0,
    )
    assert low is not None and high is not None
    assert low[0] != high[0]

    def _old_blend(mean: float, target: float, books: int = 6) -> float:
        k = min(0.40, 0.12 * books)
        return mean + k * (target - mean)

    raw = 240.0
    assert _old_blend(raw, low[0]) != pytest.approx(_old_blend(raw, high[0]))

    def _row(name: str, per_game: float) -> dict:
        mean = per_game * 17
        band = {"mean": mean, "p10": mean * 0.7, "p90": mean * 1.3, "per_game": per_game}
        return {
            "name": name, "position": "RB", "games_remaining": 17,
            "fantasy_ppr": dict(band),
            "fantasy_half_ppr": dict(band),
            "fantasy_standard": dict(band),
        }

    rows = [_row(f"RB Guy{i}", pg) for i, pg in enumerate([20, 18, 16, 14, 12, 10])]
    favored = {
        "rb guy0": {"adp": 1.0, "adp_overall_rank": 1, "adp_pos_rank": 1, "position": "RB"},
    }
    faded = {
        "rb guy0": {"adp": 40.0, "adp_overall_rank": 40, "adp_pos_rank": 5, "position": "RB"},
    }
    as_rb1 = fm.apply_adp_anchor(rows, favored, weeks_played=0)[0]["fantasy_ppr"]["per_game"]
    as_rb5 = fm.apply_adp_anchor(rows, faded, weeks_played=0)[0]["fantasy_ppr"]["per_game"]
    assert as_rb1 == pytest.approx(20.0)
    assert as_rb5 < as_rb1

    # After the projection, the book price may move the displayed edge only.
    distribution = {"mean": raw, "sd": 40.0}
    model_p = engine.projection_over_prob(distribution, 250.5)
    assert round(model_p - 0.40, 4) != round(model_p - 0.62, 4)
