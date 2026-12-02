"""P6 runner, noise, roster timing, and the banned-path spies."""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import app.services.player_opportunity_model as opp
from research.nfl_drive_sim.opp_replay import before_week, coefficients_for_season, sim_side
from research.nfl_drive_sim.player_layer import allocate_team
from research.nfl_drive_sim.run_p5 import _lookup, _roster
from research.nfl_drive_sim.run_p6 import (
    PER_PLAYER_NAME,
    REPORT_NAME,
    PinError,
    assert_pins,
    depth_charts,
    load_pinned_inputs,
    publish,
    replay_one,
    roster,
    score,
    score_prepared,
)
from research.nfl_drive_sim.skill_roster import (
    PinnedChartError,
    index_skill,
    load_pinned_depth_charts,
    skill_roster,
)


def _history() -> tuple[pd.DataFrame, pd.DataFrame]:
    rows = []
    scores = []
    for week in range(1, 7):
        for team, pid, pos, attempts, carries, targets in (
            ("A", "qb-a", "QB", 35, 2, 0),
            ("A", "rb-a", "RB", 0, 18, 5),
            ("B", "qb-b", "QB", 32, 1, 0),
            ("B", "rb-b", "RB", 0, 16, 4),
        ):
            rows.append({
                "player_id": pid, "position": pos, "team": team, "season": 2016, "week": week,
                "season_type": "REG", "attempts": attempts, "completions": int(attempts * 0.65),
                "passing_yards": attempts * 7, "carries": carries, "rushing_yards": carries * 4,
                "targets": targets, "receptions": int(targets * 0.7), "receiving_yards": targets * 8,
            })
        scores.append({"team": "A", "season": 2016, "week": week, "points": 24.0, "margin": 3.0})
        scores.append({"team": "B", "season": 2016, "week": week, "points": 21.0, "margin": -3.0})
    rows.append({
        "player_id": "qb-a", "position": "QB", "team": "A", "season": 2017, "week": 1,
        "season_type": "REG", "attempts": 40, "completions": 25, "passing_yards": 300,
        "carries": 1, "rushing_yards": 4, "targets": 0, "receptions": 0, "receiving_yards": 0,
    })
    rows.append({
        "player_id": "qb-a", "position": "QB", "team": "A", "season": 2017, "week": 2,
        "season_type": "REG", "attempts": 99, "completions": 70, "passing_yards": 900,
        "carries": 1, "rushing_yards": 4, "targets": 0, "receptions": 0, "receiving_yards": 0,
    })
    scores.append({"team": "A", "season": 2017, "week": 1, "points": 27.0, "margin": 7.0})
    scores.append({"team": "B", "season": 2017, "week": 1, "points": 20.0, "margin": -7.0})
    return pd.DataFrame(rows), pd.DataFrame(scores)


def test_runner_imports():
    tree = ast.parse(Path(__file__).read_text())
    imported = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)
    assert any(name.endswith("run_p6") for name in imported)


def test_sim_side_uses_the_sim_means():
    home_spread, home_points = sim_side(6.0, 44.0, True)
    away_spread, away_points = sim_side(6.0, 44.0, False)
    assert home_spread == 6.0
    assert away_spread == -6.0
    assert home_points == 25.0
    assert away_points == 19.0


def test_coefficient_fit_excludes_the_test_season():
    history, scores = _history()
    with_future, _q = coefficients_for_season(history, scores, 2017)
    earlier, _q2 = coefficients_for_season(history[history["season"].eq(2016)], scores, 2017)
    assert with_future["t_att"]["const"] == pytest.approx(earlier["t_att"]["const"])
    leaked = before_week(history, 2017, 2)
    assert set(leaked.loc[leaked["season"].eq(2017), "week"]) == {1}


def test_replay_call_order_and_strict_week(monkeypatch):
    history, scores = _history()
    calls = []
    seen = []

    def prepare(frames, *args, **kwargs):
        frame = next(iter(frames))
        pairs = zip(frame["season"].astype(int), frame["week"].astype(int), strict=True)
        seen.append(set(pairs))
        calls.append("prepare_weekly")
        return real_prepare(frames, *args, **kwargs)

    def profiles(frame, season):
        calls.append("player_profiles")
        return real_profiles(frame, season)

    def volume(frame):
        calls.append("team_volume_ewm")
        return real_volume(frame)

    def project(*args, **kwargs):
        calls.append("project")
        return real_project(*args, **kwargs)

    def mean(q):
        calls.append("mean_from_quantiles")
        return real_mean(q)

    real_prepare = opp.prepare_weekly
    real_profiles = opp.player_profiles
    real_volume = opp.team_volume_ewm
    real_project = opp.project
    real_mean = opp.mean_from_quantiles
    monkeypatch.setattr(opp, "prepare_weekly", prepare)
    monkeypatch.setattr(opp, "player_profiles", profiles)
    monkeypatch.setattr(opp, "team_volume_ewm", volume)
    monkeypatch.setattr(opp, "project", project)
    monkeypatch.setattr(opp, "mean_from_quantiles", mean)
    original = opp.TEAM_VOLUME
    value = replay_one(
        history, scores, season=2017, week=2, player_id="qb-a", stat="attempts",
        sim_margin_mean=3.0, sim_total_mean=44.0, home=True,
    )
    assert value is not None
    assert calls[:5] == ["prepare_weekly", "prepare_weekly", "player_profiles", "team_volume_ewm", "project"]
    assert calls[-1] == "mean_from_quantiles"
    assert all((2017, 2) not in pairs for pairs in seen)
    assert (2017, 1) not in seen[0]
    assert (2017, 1) in seen[1]
    assert opp.TEAM_VOLUME is original


def test_lookup_excludes_an_equal_kickoff():
    kick = pd.Timestamp("2018-09-09 17:00", tz="UTC")
    frame = pd.DataFrame({
        "player_id": ["p", "p"],
        "kickoff_et": [kick - pd.Timedelta(days=7), kick],
        "att_sh": [0.2, 0.9],
    })
    index = {"p": frame.reset_index(drop=True)}
    assert float(_lookup(index, "p", kick)["att_sh"]) == 0.2
    assert float(_lookup(index, "p", kick + pd.Timedelta(seconds=1))["att_sh"]) == 0.9
    only = {"p": frame.iloc[1:].reset_index(drop=True)}
    assert _lookup(only, "p", kick) is None


def test_noise_still_allocates_when_a_draw_clips_to_zero():
    roster = pd.DataFrame([
        {"player_id": "qb", "position": "QB", "att_sh": 1.0, "car_sh": 0.0, "tgt_sh": 0.0,
         "comp": 0.65, "cr": 0.6, "ypa": 7.0, "ypc": 4.0, "ypt": 8.0, "ptd": 0.04, "rutd": 0.0, "retd": 0.0},
        {"player_id": "rb", "position": "RB", "att_sh": 0.0, "car_sh": 1.0, "tgt_sh": 1.0,
         "comp": 0.0, "cr": 0.7, "ypa": 0.0, "ypc": 4.2, "ypt": 6.0, "ptd": 0.0, "rutd": 0.03, "retd": 0.02},
    ])
    plays = np.full(200, 60)
    noise = {"att_sh": 50.0, "car_sh": 50.0, "tgt_sh": 50.0, "ypa": 0.0, "ypc": 0.0, "ypt": 0.0, "comp": 0.0, "cr": 0.0}
    packed = allocate_team(plays, roster, {"pass_rate": 0.6, "sack_rate": 0.0}, np.random.default_rng(7), noise)
    assert np.array_equal(packed["_team"]["attempts"], packed["_team"]["attempts_from_plays"])
    assert np.array_equal(packed["_team"]["carries"], packed["_team"]["carries_from_plays"])
    assert np.array_equal(packed["_team"]["targets"], packed["_team"]["targets_from_plays"])


def test_noise_preserves_the_team_sum():
    roster = pd.DataFrame([
        {"player_id": "qb", "position": "QB", "att_sh": 1.0, "car_sh": 0.0, "tgt_sh": 0.0,
         "comp": 0.65, "cr": 0.6, "ypa": 7.0, "ypc": 4.0, "ypt": 8.0, "ptd": 0.04, "rutd": 0.0, "retd": 0.0},
        {"player_id": "rb", "position": "RB", "att_sh": 0.0, "car_sh": 1.0, "tgt_sh": 0.4,
         "comp": 0.0, "cr": 0.7, "ypa": 0.0, "ypc": 4.2, "ypt": 6.0, "ptd": 0.0, "rutd": 0.03, "retd": 0.02},
        {"player_id": "wr", "position": "WR", "att_sh": 0.0, "car_sh": 0.0, "tgt_sh": 0.6,
         "comp": 0.0, "cr": 0.65, "ypa": 0.0, "ypc": 0.0, "ypt": 8.0, "ptd": 0.0, "rutd": 0.0, "retd": 0.04},
    ])
    plays = np.full(300, 60)
    noise = {"att_sh": 0.3, "car_sh": 0.2, "tgt_sh": 0.15, "ypa": 0.2, "ypc": 0.2, "ypt": 0.2, "comp": 0.05, "cr": 0.05}
    packed = allocate_team(plays, roster, {"pass_rate": 0.6, "sack_rate": 0.05}, np.random.default_rng(1), noise)
    team = packed["_team"]
    for stat in ("attempts", "carries", "targets", "passing_yards", "rushing_yards", "receiving_yards"):
        total = sum(packed[pid][stat].sum() for pid in ("qb", "rb", "wr"))
        assert total == pytest.approx(team[stat].sum())
    quiet = allocate_team(plays, roster, {"pass_rate": 0.6, "sack_rate": 0.05})
    assert packed["qb"]["passing_yards"].std() > quiet["qb"]["passing_yards"].std()


def test_p6_roster_keeps_only_prekickoff_rows_of_the_pinned_2026_chart():
    path = (
        Path(__file__).resolve().parents[2]
        / "research" / "nfl_drive_sim" / "outputs" / "p6" / "inputs" / "depth_charts" / "2026.parquet"
    )
    charts = pd.read_parquet(path)
    skill = charts[charts["pos_abb"].astype(str).str.upper().isin(["QB", "RB", "WR", "TE"])].copy()
    skill["dt"] = pd.to_datetime(skill["dt"], utc=True)
    team = str(skill["team"].iloc[0])
    part = skill[skill["team"].astype(str).eq(team)]
    stamps = sorted(part["dt"].dropna().unique())
    kick = pd.Timestamp(stamps[len(stamps) // 2])
    roster = _roster(charts, {}, 2026, 1, team, "REG", kick, None, kick)
    allowed = set(part.loc[part["dt"] < kick, "gsis_id"].astype(str))
    chosen = set(roster["player_id"].astype(str))
    assert chosen
    assert chosen <= allowed
    first = part.groupby(part["gsis_id"].astype(str))["dt"].min()
    late = set(first[first >= kick].index)
    assert chosen.isdisjoint(late)


def test_p6_path_reads_the_pinned_charts_and_not_the_cache(monkeypatch):
    import urllib.request

    from research.nfl_drive_sim import p3_features

    hits = []

    def cached(*_args, **_kwargs):
        hits.append("cache")
        raise AssertionError("P6 read .cache depth charts")

    def urlopen(*_args, **_kwargs):
        hits.append("net")
        raise AssertionError("P6 downloaded a chart")

    monkeypatch.setattr(p3_features, "_depth_charts", cached)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    cache = Path(__file__).resolve().parents[2] / "research" / "nfl_drive_sim" / ".cache"
    mode = cache.stat().st_mode if cache.exists() else None
    if mode is not None:
        cache.chmod(0)
    try:
        frame = depth_charts()
        assert len(frame) > 0
        kick = pd.Timestamp("2018-09-09 17:00", tz="UTC")
        listed = roster({}, 2018, 1, "BUF", "REG", kick, None, kick)
        assert len(listed) > 0
    finally:
        if mode is not None:
            cache.chmod(mode)
    assert hits == []


def test_a_tampered_pinned_chart_fails_the_hash_check(tmp_path):
    source = (
        Path(__file__).resolve().parents[2]
        / "research" / "nfl_drive_sim" / "outputs" / "p6" / "inputs" / "depth_charts"
    )
    dest = tmp_path / "depth_charts"
    shutil.copytree(source, dest)
    target = dest / "2015.parquet"
    raw = bytearray(target.read_bytes())
    raw[-1] ^= 0xFF
    target.write_bytes(raw)
    with pytest.raises(PinnedChartError, match="2015.parquet"):
        load_pinned_depth_charts(dest)


def _synthetic_slate():
    kick = pd.Timestamp("2017-09-10 17:00", tz="UTC")
    games = pd.DataFrame([{
        "game_id": "g1", "season": 2017, "week": 1, "game_type": "REG",
        "kickoff_et": kick, "home_team": "HOM", "away_team": "AWY",
        "home_score": 24, "away_score": 17,
    }])
    rows = []
    for team, qb, rb in (("HOM", "qb-h", "rb-h"), ("AWY", "qb-a", "rb-a")):
        rows.append({
            "season": 2017, "week": 1, "club_code": team, "game_type": "REG",
            "gsis_id": qb, "position": "QB", "depth_team": 1,
        })
        rows.append({
            "season": 2017, "week": 1, "club_code": team, "game_type": "REG",
            "gsis_id": rb, "position": "RB", "depth_team": 1,
        })
    charts = pd.DataFrame(rows)
    eligible = pd.DataFrame([{
        "player_id": "qb-h", "game_id": "g1", "season": 2017, "week": 1,
        "team": "HOM", "position": "QB", "prior_games": 3,
        "att_ok": 1, "car_ok": 0, "tgt_ok": 0,
    }])
    panel = pd.DataFrame([{
        "player_id": "qb-h", "game_id": "g1", "position": "QB", "team": "HOM",
        "season": 2017, "week": 1, "attempts": 30, "completions": 20, "passing_yards": 210,
        "carries": 0, "rushing_yards": 0, "targets": 0, "receptions": 0, "receiving_yards": 0,
    }])
    history, team_scores = _history()

    def simulate(_game_id):
        return {
            "home_plays": np.full(8, 60),
            "away_plays": np.full(8, 55),
            "margin": np.full(8, 6.0),
            "total": np.full(8, 44.0),
        }

    return games, panel, eligible, history, team_scores, charts, simulate


def test_p6_scoring_path_assigns_quarterbacks_without_the_cache(monkeypatch):
    import urllib.request

    from research.nfl_drive_sim import p3_features
    from research.nfl_drive_sim import skill_roster as charts_module

    hits = []
    games, panel, eligible, history, team_scores, charts, simulate = _synthetic_slate()

    def cached(*_args, **_kwargs):
        hits.append("cache")
        raise AssertionError("P6 called the cache depth-chart loader")

    def pinned(*_args, **_kwargs):
        hits.append("pinned")
        return charts

    def urlopen(*_args, **_kwargs):
        hits.append("net")
        raise AssertionError("P6 downloaded a file")

    monkeypatch.setattr(p3_features, "_depth_charts", cached)
    monkeypatch.setattr(charts_module, "load_pinned_depth_charts", pinned)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    cache = Path(__file__).resolve().parents[2] / "research" / "nfl_drive_sim" / ".cache"
    mode = cache.stat().st_mode if cache.exists() else None
    if mode is not None:
        cache.chmod(0)
    try:
        result = score_prepared(games, panel, eligible, history, team_scores, simulate)
    finally:
        if mode is not None:
            cache.chmod(mode)
    assert "cache" not in hits
    assert "net" not in hits
    assert "pinned" in hits
    assert result["quarterbacks"]["g1"] == "qb-h"
    assert result["n_games"] == 1


def test_each_hash_guard_aborts(tmp_path):
    prereg = Path(__file__).resolve().parents[2] / "research" / "nfl_drive_sim" / "P6_PREREG.md"
    eligible = Path(__file__).resolve().parents[2] / "research" / "nfl_drive_sim" / "outputs" / "p5" / "eligible_player_games.csv"
    config = Path(__file__).resolve().parents[2] / "research" / "nfl_drive_sim" / "player_layer_config.py"
    bad_prereg = tmp_path / "P6_PREREG.md"
    bad_prereg.write_bytes(prereg.read_bytes() + b"\n")
    with pytest.raises(PinError, match="P6_PREREG"):
        assert_pins(prereg=bad_prereg)
    bad_eligible = tmp_path / "eligible.csv"
    bad_eligible.write_text(eligible.read_text() + "x,g,1,1,H,QB,2,1,0,0\n")
    with pytest.raises(PinError, match="eligible"):
        assert_pins(eligible=bad_eligible)
    bad_config = tmp_path / "player_layer_config.py"
    bad_config.write_bytes(config.read_bytes() + b"\n")
    with pytest.raises(PinError, match="noise"):
        assert_pins(config=bad_config)
    bad_charts = tmp_path / "depth_charts"
    bad_charts.mkdir()
    (bad_charts / "SHA256SUMS").write_text("abc  2015.parquet\n")
    with pytest.raises(PinError, match="depth"):
        assert_pins(depth_dir=bad_charts)


def test_score_aborts_before_the_slate_when_a_pin_fails(monkeypatch, tmp_path):
    bad = tmp_path / "P6_PREREG.md"
    bad.write_text("not the locked text\n")
    monkeypatch.setattr("research.nfl_drive_sim.run_p6.PREREG", bad)
    called = []
    monkeypatch.setattr("research.nfl_drive_sim.run_p6.score_prepared", lambda *args, **kwargs: called.append(1))
    with pytest.raises(PinError):
        score()
    assert called == []


def test_p6_inputs_do_not_call_the_cache_schedule_or_the_network(monkeypatch):
    import urllib.request

    from research.nfl_drive_sim import p3_features, run_p5

    hits = []

    def schedule(*_args, **_kwargs):
        hits.append("schedule")
        raise AssertionError("P6 called _schedule")

    def download(*_args, **_kwargs):
        hits.append("download")
        raise AssertionError("P6 called _download")

    def urlopen(*_args, **_kwargs):
        hits.append("urlopen")
        raise AssertionError("P6 called urlopen")

    monkeypatch.setattr(p3_features, "_schedule", schedule)
    monkeypatch.setattr(run_p5, "_download", download)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    schedule_frame, stats = load_pinned_inputs()
    assert hits == []
    assert len(schedule_frame) > 0
    assert "kickoff_et" in schedule_frame.columns
    assert len(stats) > 0


def test_week_cutoff_is_the_first_kickoff_on_the_full_schedule(monkeypatch):
    from research.nfl_drive_sim import skill_roster as charts_module

    games, panel, eligible, history, team_scores, charts, simulate = _synthetic_slate()
    late = pd.Timestamp(games.loc[0, "kickoff_et"])
    early = late - pd.Timedelta(days=3)
    full = pd.concat([
        games,
        pd.DataFrame([{
            "game_id": "early", "season": 2017, "week": 1, "game_type": "REG",
            "kickoff_et": early, "home_team": "HOM", "away_team": "OTH",
            "home_score": 10, "away_score": 7,
        }]),
    ], ignore_index=True)
    monkeypatch.setattr(charts_module, "load_pinned_depth_charts", lambda *_args, **_kwargs: charts)
    result = score_prepared(
        games, panel, eligible, history, team_scores, simulate, full_schedule=full,
    )
    assert result["cutoffs"][(2017, 1)] == early
    assert result["cutoffs"][(2017, 1)] != late


def test_run_p5_roster_uses_the_prekickoff_skill_rule():
    kick = pd.Timestamp("2025-09-07 17:00", tz="UTC")
    charts = pd.DataFrame([
        {"dt": kick - pd.Timedelta(days=2), "team": "BUF", "gsis_id": "early-qb", "pos_abb": "QB"},
        {"dt": kick - pd.Timedelta(days=2), "team": "BUF", "gsis_id": "early-rb", "pos_abb": "RB"},
        {"dt": kick, "team": "BUF", "gsis_id": "same-wr", "pos_abb": "WR"},
        {"dt": kick + pd.Timedelta(hours=1), "team": "BUF", "gsis_id": "late-wr", "pos_abb": "WR"},
    ])
    weekly, snaps = index_skill(charts)
    players, asof = skill_roster(
        weekly, snaps, season=2025, week=1, team="BUF", game_type="REG", kickoff=kick,
    )
    roster = _roster(charts, {}, 2025, 1, "BUF", "REG", kick, None, kick)
    assert set(roster["player_id"]) == {pid for pid, _pos in players}
    assert "same-wr" not in set(roster["player_id"])
    assert "late-wr" not in set(roster["player_id"])
    assert asof < kick.to_pydatetime()
    weekly_chart = pd.DataFrame([
        {"season": 2018, "week": 1, "club_code": "BUF", "game_type": "REG", "gsis_id": "w-qb",
         "position": "QB"},
        {"season": 2018, "week": 1, "club_code": "BUF", "game_type": "REG", "gsis_id": "w-wr",
         "position": "WR"},
    ])
    indexed, snaps = index_skill(weekly_chart)
    players, asof = skill_roster(
        indexed, snaps, season=2018, week=1, team="BUF", game_type="REG", kickoff=kick,
    )
    roster = _roster(weekly_chart, {}, 2018, 1, "BUF", "REG", kick, "charted-qb", kick)
    assert {pid for pid, _pos in players} <= set(roster["player_id"])
    assert "charted-qb" in set(roster["player_id"])
    assert asof == (kick - pd.Timedelta(hours=1)).to_pydatetime()


def test_snapshot_roster_is_strictly_before_kickoff():
    kick = pd.Timestamp("2025-09-07 17:00", tz="UTC")
    charts = pd.DataFrame([
        {"dt": kick - pd.Timedelta(days=3), "team": "BUF", "gsis_id": "early-qb", "pos_abb": "QB", "pos_rank": 1},
        {"dt": kick - pd.Timedelta(days=3), "team": "BUF", "gsis_id": "early-rb", "pos_abb": "RB", "pos_rank": 1},
        {"dt": kick, "team": "BUF", "gsis_id": "same-qb", "pos_abb": "QB", "pos_rank": 1},
        {"dt": kick + pd.Timedelta(hours=1), "team": "BUF", "gsis_id": "late-wr", "pos_abb": "WR", "pos_rank": 1},
    ])
    weekly, snaps = index_skill(charts)
    players, asof = skill_roster(weekly, snaps, season=2025, week=1, team="BUF", game_type="REG", kickoff=kick)
    ids = {pid for pid, _pos in players}
    assert ids == {"early-qb", "early-rb"}
    assert asof < kick.to_pydatetime()
    weekly_chart = pd.DataFrame([
        {"season": 2018, "week": 1, "club_code": "BUF", "game_type": "REG", "gsis_id": "w-qb",
         "position": "QB", "depth_team": 1},
        {"season": 2018, "week": 1, "club_code": "BUF", "game_type": "REG", "gsis_id": "w-wr",
         "position": "WR", "depth_team": 2},
    ])
    weekly, snaps = index_skill(weekly_chart)
    players, asof = skill_roster(
        weekly, snaps, season=2018, week=1, team="BUF", game_type="REG", kickoff=kick,
    )
    assert {pid for pid, _pos in players} == {"w-qb", "w-wr"}
    assert asof == (kick - pd.Timedelta(hours=1)).to_pydatetime()


def test_publish_keeps_locked_lines_and_refuses_a_locked_prereg(tmp_path):
    p3 = tmp_path / "p3.sha256"
    p3.write_text("abc  outputs/p3/game_set.csv\n")
    draft = tmp_path / "P6_PREREG.md"
    draft.write_text("Status: draft\n")
    before = draft.read_bytes()
    out = publish(tmp_path / "p6", pd.DataFrame({"player_id": ["a"]}), "report\n", p3, draft)
    assert draft.read_bytes() == before
    assert p3.read_text() == "abc  outputs/p3/game_set.csv\n"
    manifest = (out / "manifest.sha256").read_text()
    assert manifest.startswith("abc  outputs/p3/game_set.csv\n")
    assert PER_PLAYER_NAME in manifest
    assert REPORT_NAME in manifest
    locked = tmp_path / "locked.md"
    locked.write_text("Status: locked\n")
    locked_bytes = locked.read_bytes()
    with pytest.raises(RuntimeError, match="locked"):
        publish(tmp_path / "again", pd.DataFrame({"player_id": ["a"]}), "report\n", p3, locked)
    assert locked.read_bytes() == locked_bytes
    assert not (tmp_path / "again").exists()


def test_banned_paths_stay_quiet_and_the_spies_fire(monkeypatch):
    history, scores = _history()
    hits = []

    def over(*args, **kwargs):
        hits.append("over_prob")
        return real_over(*args, **kwargs)

    def anchor(*args, **kwargs):
        hits.append("anchor")

    def props(*args, **kwargs):
        hits.append("player_props")

    def week_model(*args, **kwargs):
        hits.append("build_week_model")

    def market(*args, **kwargs):
        hits.append("market_ratings")

    def backtest(*args, **kwargs):
        hits.append("backtest_v5")

    def urlopen(url, *args, **kwargs):
        hits.append(f"odds:{url}")
        raise AssertionError("network")

    import urllib.request

    from app.services import player_predictions_service, player_props_service, team_ratings_v5
    from scripts import backtest_v5

    real_over = opp.over_prob
    monkeypatch.setattr(opp, "over_prob", over)
    monkeypatch.setattr(player_predictions_service, "_project_stat_opportunity", anchor)
    monkeypatch.setattr(player_props_service, "props_status", props)
    monkeypatch.setattr(team_ratings_v5, "build_week_model", week_model)
    monkeypatch.setattr(team_ratings_v5, "market_ratings", market)
    monkeypatch.setattr(backtest_v5, "main", backtest)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    read_shipped = []

    class Watch(dict):
        def __getitem__(self, key):
            read_shipped.append(key)
            return dict.__getitem__(self, key)

    monkeypatch.setattr(team_ratings_v5, "MARGIN_COEFS", Watch(team_ratings_v5.MARGIN_COEFS))
    monkeypatch.setattr(team_ratings_v5, "TOTAL_COEFS", Watch(team_ratings_v5.TOTAL_COEFS))
    replay_one(
        history, scores, season=2017, week=2, player_id="qb-a", stat="attempts",
        sim_margin_mean=3.0, sim_total_mean=44.0, home=True,
    )
    assert hits == []
    assert read_shipped == []
    opp.over_prob({0.5: 10.0}, 5.0)
    player_predictions_service._project_stat_opportunity()
    player_props_service.props_status()
    team_ratings_v5.build_week_model()
    team_ratings_v5.market_ratings()
    backtest_v5.main()
    _ = team_ratings_v5.MARGIN_COEFS["hfa"]
    _ = team_ratings_v5.TOTAL_COEFS["const"]
    with pytest.raises(AssertionError):
        urllib.request.urlopen("https://api.the-odds-api.com/v4/sports")
    assert hits == [
        "over_prob", "anchor", "player_props", "build_week_model", "market_ratings", "backtest_v5",
        "odds:https://api.the-odds-api.com/v4/sports",
    ]
    assert read_shipped == ["hfa", "const"]
