"""Lock-candidate tests for player-gs-v1. They do not score 2019-2025."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from research.player_gs_v1 import PLAYER_GS_V1_ENABLED
from research.player_gs_v1.allocate import allocate_players, apply_injury, reconciliation_gap
from research.player_gs_v1.script import enforce_attempt_floor
from research.player_gs_v1.pins import FILE_SHA256, PinError, assert_allow, assert_v5_replay
from research.player_gs_v1.run_p7 import (
    LOCKED_PREREG_SHA256,
    call_from_interval,
    crps_from_quantiles,
    holm_success,
    main,
    pit_midrank,
    pit_uniformity,
    primary_verdict,
    write_result,
)

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "research" / "player_gs_v1"
BANNED = (
    "market_ratings",
    "over_prob",
    "mkt_d",
    "player_props",
    "apply_adp_anchor",
    "the_odds_api",
    "api.the-odds-api.com",
)


def _params() -> dict:
    return {
        "qb_exit_prob": 0.15,
        "qb_sit_given_exit": 0.2,
        "qb_exit_beta_a": 2.0,
        "qb_exit_beta_b": 2.0,
        "kappa_car": 12.0,
        "kappa_tgt": 20.0,
        "team_log_sd": 0.05,
        "player_ypa_sd": 0.1,
        "player_ypt_sd": 0.1,
        "ypc_sd": 0.1,
        "comp_sd": 0.02,
        "catch_sd": 0.02,
        "script_ypa_beta": -0.1,
        "script_trail_center": 0.2,
        "funnel_pass_gamma": 0.0,
        "funnel_pass_z": 0.0,
        "sack_rate": 0.06,
        "scramble_given_nosack": 0.05,
        "throwaway_rate": 0.05,
        "kneel_rate": 0.4,
        "int_per_dropback": 0.02,
    }


def _roster() -> pd.DataFrame:
    return pd.DataFrame([
        {"player_id": "qb1", "position": "QB", "depth": 1, "status": "active",
         "att_share": 0.95, "car_share": 0.08, "tgt_share": 0.0, "ypa": 7.2, "ypc": 4.0,
         "ypt": 7.0, "comp": 0.65, "cr": 0.6, "ptd": 0.04, "rutd": 0.02, "retd": 0.0},
        {"player_id": "qb2", "position": "QB", "depth": 2, "status": "active",
         "att_share": 0.05, "car_share": 0.01, "tgt_share": 0.0, "ypa": 6.4, "ypc": 5.0,
         "ypt": 6.0, "comp": 0.60, "cr": 0.5, "ptd": 0.03, "rutd": 0.04, "retd": 0.0},
        {"player_id": "rb1", "position": "RB", "depth": 1, "status": "active",
         "att_share": 0.0, "car_share": 0.62, "tgt_share": 0.12, "ypa": 7.0, "ypc": 4.4,
         "ypt": 6.5, "comp": 0.64, "cr": 0.75, "ptd": 0.0, "rutd": 0.04, "retd": 0.03},
        {"player_id": "wr1", "position": "WR", "depth": 1, "status": "questionable",
         "att_share": 0.0, "car_share": 0.0, "tgt_share": 0.28, "ypa": 7.0, "ypc": 4.0,
         "ypt": 8.4, "comp": 0.64, "cr": 0.64, "ptd": 0.0, "rutd": 0.0, "retd": 0.05},
        {"player_id": "te1", "position": "TE", "depth": 1, "status": "out",
         "att_share": 0.0, "car_share": 0.0, "tgt_share": 0.16, "ypa": 7.0, "ypc": 4.0,
         "ypt": 7.2, "comp": 0.64, "cr": 0.68, "ptd": 0.0, "rutd": 0.0, "retd": 0.04},
    ])


def _box(n: int, rng: np.random.Generator) -> dict[str, np.ndarray]:
    plays = rng.integers(55, 75, n)
    dropbacks = rng.integers(30, 45, n)
    dropbacks = np.minimum(dropbacks, plays)
    runs = plays - dropbacks
    kneels = np.minimum(rng.integers(0, 3, n), runs)
    designed = runs - kneels
    scrambles = rng.integers(1, 4, n)
    attempts = np.maximum(dropbacks - scrambles, 1)
    targets = np.maximum(attempts - rng.integers(0, 3, n), 1)
    return {
        "plays": plays,
        "dropbacks": dropbacks,
        "attempts": attempts,
        "sacks": dropbacks - scrambles - attempts,
        "scrambles": scrambles,
        "kneels": kneels,
        "designed": designed,
        "carries": designed + kneels + scrambles,
        "targets": targets,
        "off_td": rng.integers(0, 4, n),
        "pass_td": rng.integers(0, 3, n),
        "rush_td": rng.integers(0, 2, n),
        "interceptions": rng.integers(0, 2, n),
        "trail_frac": rng.random(n) * 0.4,
    }


def test_flag_is_off_and_live_code_does_not_import_it():
    assert PLAYER_GS_V1_ENABLED is False
    app = ROOT / "app"
    for path in app.rglob("*.py"):
        text = path.read_text(errors="ignore")
        assert "player_gs_v1" not in text


def test_v5_replay_hash_matches_the_pin():
    assert assert_v5_replay() == FILE_SHA256["backend/research/nfl_drive_sim/v5_replay.py"]


def test_allow_list_refuses_cache_and_unknown_paths():
    with pytest.raises(PinError, match="not on the player-gs-v1 allow-list"):
        assert_allow(ROOT / "research" / "player_gs_v1" / "__init__.py")
    cached = ROOT / "research" / "nfl_drive_sim" / ".cache" / "pbp" / "2018.parquet"
    with pytest.raises(PinError, match=".cache"):
        assert_allow(cached)


def test_package_source_has_no_network_and_no_banned_market_path():
    for path in PACKAGE.rglob("*.py"):
        text = path.read_text()
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for name in names:
                assert not name.startswith(("urllib", "httpx", "requests", "socket"))
        for token in BANNED:
            assert token not in text


def test_runner_refuses_while_the_lock_is_a_placeholder():
    assert LOCKED_PREREG_SHA256 == "PLACEHOLDER_QA_LOCK"
    with pytest.raises(SystemExit, match="refusing to score"):
        main()


def test_injury_cascade_zeros_out_and_keeps_questionable_partial():
    shares = np.array([0.0, 0.5, 0.3, 0.2])
    status = np.array(["active", "out", "questionable", "active"])
    positions = np.array(["QB", "WR", "WR", "WR"])
    adjusted = apply_injury(shares, status, positions)
    assert adjusted[1] == 0.0
    assert adjusted.sum() == pytest.approx(1.0)
    assert adjusted[2] > 0.0


def test_point_mass_crps_is_zero_and_holm_orders_the_two_calls():
    grid = {level: 3.0 for level in (0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95)}
    assert crps_from_quantiles(grid, 3.0) == pytest.approx(0.0, abs=1e-9)
    assert call_from_interval(-0.2, -0.3, -0.1) == "SUCCESS"
    assert call_from_interval(0.2, 0.1, 0.3) == "FAILURE"
    assert call_from_interval(-0.1, -0.2, 0.05) == "INCONCLUSIVE"
    rejected = holm_success(0.01, -0.2, 0.04, -0.1)
    assert rejected["a"] and rejected["b"]
    assert primary_verdict("SUCCESS", "SUCCESS", True) == "SUCCESS"
    assert primary_verdict("FAILURE", "SUCCESS", True) == "INCONCLUSIVE"
    assert primary_verdict("INCONCLUSIVE", "FAILURE", False) == "FAILURE"


def test_pit_midrank_and_chi_square_on_synthetic_draws():
    draws = np.array([0.0, 1.0, 2.0, 3.0])
    assert pit_midrank(draws, 1.0) == pytest.approx(0.375)
    assert pit_midrank(draws, -1.0) == 0.0
    assert pit_midrank(np.arange(10, dtype=float), 9.0) == pytest.approx(0.95)
    uniform = pit_uniformity(np.linspace(0.05, 0.95, 10))
    assert uniform["bins"] == 10
    assert uniform["df"] == 9
    assert sum(uniform["counts"]) == 10
    assert uniform["chi_square"] == pytest.approx(0.0)
    piled = pit_uniformity(np.zeros(20))
    assert piled["counts"][0] == 20
    assert piled["chi_square"] > 0.0


def test_results_and_report_share_one_verdict(tmp_path, monkeypatch):
    monkeypatch.setattr("research.player_gs_v1.run_p7.OUT", tmp_path)
    write_result({"verdict": "INCONCLUSIVE", "call_a": "FAILURE", "call_b": "INCONCLUSIVE"})
    stored = json.loads((tmp_path / "results.json").read_text())
    report = (tmp_path / "report.md").read_text()
    assert stored["verdict"] == "INCONCLUSIVE"
    assert "Verdict: INCONCLUSIVE" in report


def _all_scramble_box() -> dict[str, np.ndarray]:
    """One draw: every dropback is a scramble, and the draw still has a score."""
    return {
        "plays": np.array([40]),
        "dropbacks": np.array([5]),
        "attempts": np.array([0]),
        "sacks": np.array([0]),
        "scrambles": np.array([5]),
        "kneels": np.array([0]),
        "designed": np.array([35]),
        "carries": np.array([40]),
        "targets": np.array([0]),
        "off_td": np.array([1]),
        "pass_td": np.array([1]),
        "rush_td": np.array([0]),
        "interceptions": np.array([1]),
        "trail_frac": np.array([0.0]),
    }


def _sound_box() -> dict[str, np.ndarray]:
    return {
        "plays": np.array([60]),
        "dropbacks": np.array([35]),
        "attempts": np.array([30]),
        "sacks": np.array([2]),
        "scrambles": np.array([3]),
        "kneels": np.array([1]),
        "designed": np.array([24]),
        "carries": np.array([28]),
        "targets": np.array([28]),
        "off_td": np.array([2]),
        "pass_td": np.array([1]),
        "rush_td": np.array([1]),
        "interceptions": np.array([1]),
        "trail_frac": np.array([0.2]),
    }


def test_fallback_fires_only_on_failing_draws_and_skips_rng():
    bad = _all_scramble_box()
    repaired = enforce_attempt_floor(bad)
    assert repaired["fallback_fires"] == 1
    assert repaired["attempts"] is not bad["attempts"]
    sound = _sound_box()
    kept = enforce_attempt_floor(sound)
    assert kept["fallback_fires"] == 0
    assert kept["attempts"] is sound["attempts"]
    assert kept["targets"] is sound["targets"]
    left = np.random.default_rng(5)
    right = np.random.default_rng(5)
    allocate_players(enforce_attempt_floor(_sound_box()), _roster(), _params(), left)
    allocate_players(_sound_box(), _roster(), _params(), right)
    assert left.bit_generator.state == right.bit_generator.state
    assert left.random() == right.random()


def test_all_scramble_draw_gets_one_attempt_and_reconciles():
    raw = _all_scramble_box()
    fixed = enforce_attempt_floor(raw)
    assert int(fixed["attempts"][0]) == 1
    assert int(fixed["scrambles"][0]) == 4
    assert int(fixed["sacks"][0]) == 0
    assert int(fixed["targets"][0]) == 1
    assert int(fixed["carries"][0]) == 39
    assert int(raw["attempts"][0]) == 0
    sack_only = _all_scramble_box()
    sack_only["scrambles"] = np.array([0])
    sack_only["sacks"] = np.array([5])
    sack_only["pass_td"] = np.array([0])
    sack_only["interceptions"] = np.array([1])
    sack_fixed = enforce_attempt_floor(sack_only)
    assert int(sack_fixed["attempts"][0]) == 1
    assert int(sack_fixed["sacks"][0]) == 4
    assert int(sack_fixed["targets"][0]) == 0
    empty = _all_scramble_box()
    empty["scrambles"] = np.array([0])
    empty["sacks"] = np.array([0])
    empty["designed"] = np.array([0])
    empty["kneels"] = np.array([0])
    empty["dropbacks"] = np.array([0])
    empty["carries"] = np.array([0])
    empty["plays"] = np.array([0])
    empty["rush_td"] = np.array([1])
    empty_fixed = enforce_attempt_floor(empty)
    assert int(empty_fixed["attempts"][0]) == 1
    assert int(empty_fixed["targets"][0]) == 1
    assert int(empty_fixed["carries"][0]) >= 1
    packed_empty = allocate_players(empty_fixed, _roster(), _params(), np.random.default_rng(3))
    assert reconciliation_gap(packed_empty) <= 1e-6
    packed = allocate_players(fixed, _roster(), _params(), np.random.default_rng(11))
    assert reconciliation_gap(packed) <= 1e-6
    assert int(packed["_team"]["attempts_from_box"][0]) >= 1


def test_synthetic_draws_reconcile_and_are_finite():
    rng = np.random.default_rng(7)
    packed = allocate_players(_box(300, rng), _roster(), _params(), rng)
    assert reconciliation_gap(packed) <= 1e-6
    summary = packed["qb1"]["attempts"]
    assert np.isfinite(summary).all()
    assert packed["_team"]["attempts_from_box"].sum() == packed["qb1"]["attempts"].sum() + packed["qb2"]["attempts"].sum()
