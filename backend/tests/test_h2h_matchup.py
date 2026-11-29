"""Percentile gaps, unit-edge labels, and H2H note text."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from app.services.analytics_service import _add_phase_rates, _add_style_rates
from app.services.h2h_matchup import (
    EARLY_SEASON_GAMES,
    EDGE_BIG_AT,
    EDGE_EVEN_BELOW,
    NOTE_MAX,
    assemble_market_lines,
    build_sample,
    build_style,
    build_unit_edges,
    favored_side,
    label_for_gap,
    margin_histogram,
    matchup_notes,
    present_h2h,
    render_note,
)

_FORBIDDEN = (
    "sasser",
    "cover",
    "over/under",
    "over prob",
    "under prob",
    "market edge",
    "vs market",
    "model-versus-market",
)


def _card(percentile: float, value: float = 0.0) -> dict:
    return {"percentile": percentile, "value": value, "higher_is_better": True}


def test_gap_thresholds_are_the_documented_constants():
    assert EDGE_EVEN_BELOW == 12
    assert EDGE_BIG_AT == 25
    assert EARLY_SEASON_GAMES == 4
    assert label_for_gap(None) is None
    assert label_for_gap(0) == "Even"
    assert label_for_gap(11.99) == "Even"
    assert label_for_gap(-11.99) == "Even"
    assert label_for_gap(12) == "Edge"
    assert label_for_gap(-12) == "Edge"
    assert label_for_gap(24.99) == "Edge"
    assert label_for_gap(25) == "Big edge"
    assert label_for_gap(-25) == "Big edge"
    assert label_for_gap(40) == "Big edge"
    assert favored_side(11) == "even"
    assert favored_side(12) == "offense"
    assert favored_side(-18) == "defense"
    assert favored_side(None) is None


def test_notes_use_the_biggest_gaps_and_name_substitutes():
    profile_a = {
        "season": 2025,
        "record": {"wins": 10, "losses": 6, "ties": 0},
        "metrics": {
            "adj_off_pass_epa_per_play": _card(90, 0.20),
            "adj_def_pass_epa_per_play": _card(80, -0.05),
        },
    }
    profile_b = {
        "season": 2025,
        "record": {"wins": 11, "losses": 6, "ties": 0},
        "metrics": {
            "adj_off_pass_epa_per_play": _card(40, 0.02),
            "adj_def_pass_epa_per_play": _card(20, 0.12),
        },
    }
    edges = build_unit_edges(profile_a, profile_b, "DAL", "PHI")
    assert edges["phases"][0]["coming_soon"] is None
    pass_lane = edges["phases"][0]["lanes"][0]
    assert pass_lane["substitute"] is False
    assert pass_lane["a"]["gap"] == 70.0
    assert pass_lane["a"]["label"] == "Big edge"
    assert pass_lane["a"]["favored"] == "offense"
    assert pass_lane["b"]["gap"] == -40.0
    assert pass_lane["b"]["label"] == "Big edge"
    assert pass_lane["b"]["favored"] == "defense"
    assert pass_lane["b"]["favored_team"] == "DAL"

    notes = matchup_notes(edges)
    assert 1 <= len(notes) <= NOTE_MAX
    assert notes == [
        render_note(
            offense="DAL",
            defense="PHI",
            phase_label="Pass",
            metric_label="EPA / play",
            label="Big edge",
            favored="offense",
            offense_percentile=90,
            defense_percentile=20,
            substitute_note=pass_lane["substitute_note"],
        ),
        render_note(
            offense="PHI",
            defense="DAL",
            phase_label="Pass",
            metric_label="EPA / play",
            label="Big edge",
            favored="defense",
            offense_percentile=40,
            defense_percentile=80,
            substitute_note=pass_lane["substitute_note"],
        ),
    ]
    assert notes[0].startswith("DAL has a big edge in Pass EPA / play against PHI's defense:")
    assert "90th offense versus 20th defense" in notes[0]
    assert "overall EPA allowed" not in notes[0]
    blob = " ".join(notes).lower()
    for banned in _FORBIDDEN:
        assert banned not in blob


def test_note_generator_caps_at_five_and_orders_by_gap():
    profile_a = {"season": 2025, "metrics": {}}
    profile_b = {"season": 2025, "metrics": {}}
    # Six lanes that both catalogs can fill from the stored aggregate.
    pairs = [
        ("off_pass_epa_per_play", "def_epa_per_play", 90, 10, 40, 80),
        ("off_rush_epa_per_play", "def_epa_per_play", 70, 10, 55, 80),
        ("off_epa_per_play", "def_epa_per_play", 60, 10, 50, 80),
        ("off_success_rate", "def_success_rate", 88, 20, 44, 70),
        ("off_third_down_pct", "def_third_down_pct", 95, 5, 30, 60),
        ("off_red_zone_td_pct", "def_red_zone_td_pct", 77, 15, 48, 62),
        ("off_explosive_play_rate", "def_explosive_play_rate", 66, 22, 41, 58),
    ]
    for off_key, def_key, a_off, b_def, b_off, a_def in pairs:
        profile_a["metrics"][off_key] = _card(a_off)
        profile_a["metrics"][def_key] = _card(a_def)
        profile_b["metrics"][off_key] = _card(b_off)
        profile_b["metrics"][def_key] = _card(b_def)
    notes = matchup_notes(build_unit_edges(profile_a, profile_b, "DAL", "PHI"))
    assert len(notes) == NOTE_MAX
    # Largest gap is DAL 3rd-down offense 95 vs PHI defense 5.
    assert notes[0].startswith("DAL has a big edge in 3rd down 3rd-down conv %")
    assert "95th" in notes[0]


def test_even_note_does_not_say_an_edge():
    text = render_note(
        offense="DAL",
        defense="PHI",
        phase_label="Rush",
        metric_label="EPA / play",
        label="Even",
        favored="even",
        offense_percentile=51.2,
        defense_percentile=49.4,
    )
    assert text == (
        "DAL and PHI are even in Rush EPA / play: 51st offense versus 49th defense."
    )
    assert "edge" not in text.lower()


def test_histogram_marks_the_existing_interval_and_skips_market_probs():
    hist = margin_histogram({
        "expected_margin": 2.0,
        "margin_sd": 10.0,
        "margin_interval_80": [-10.8, 14.8],
        "home_score_range_80": [14.0, 30.0],
        "away_score_range_80": [12.0, 28.0],
    })
    assert len(hist["bins"]) == 16
    peak = max(hist["bins"], key=lambda b: b["density"])
    width = hist["bins"][0]["hi"] - hist["bins"][0]["lo"]
    assert abs(peak["mid"] - 2.0) <= width
    assert any(b["in_interval_80"] for b in hist["bins"])
    assert all(b["density"] <= 1 for b in hist["bins"])
    blob = json.dumps(hist).lower()
    assert "cover" not in blob
    assert "over_prob" not in blob
    assert "under_prob" not in blob


def test_market_lines_are_opener_versus_current_only():
    lines = assemble_market_lines(
        current_spread=-3.5,
        current_total=47.0,
        open_spread=-2.5,
        open_total=45.5,
        open_at="2026-11-01T12:00:00+00:00",
        current_at="2026-11-20T12:00:00+00:00",
    )
    assert lines["spread_movement"] == -1.0
    assert lines["total_movement"] == 1.5
    assert "edge" not in lines
    assert set(lines) == {
        "current_spread", "current_total", "open_spread", "open_total",
        "spread_movement", "total_movement", "open_at", "as_of",
    }


def test_implausible_line_is_dropped_and_wide_movement_is_hidden():
    # The production DAL/PHI number: live total 74.5 against an opener of 49.5.
    lines = assemble_market_lines(
        current_spread=-7.5,
        current_total=74.5,
        open_spread=-1.25,
        open_total=49.5,
    )
    assert lines["current_total"] is None
    assert lines["open_total"] == 49.5
    assert lines["total_movement"] is None
    assert lines["current_spread"] == -7.5
    assert lines["spread_movement"] == -6.25
    assert "edge" not in lines
    assert "cover" not in json.dumps(lines).lower()

    # A 7.5-point pregame spread move is inside the cap of 10.
    shown = assemble_market_lines(
        current_spread=5.0,
        open_spread=-2.5,
        current_total=42.0,
        open_total=47.5,
    )
    assert shown["spread_movement"] == 7.5
    assert shown["current_spread"] == 5.0
    assert shown["open_spread"] == -2.5
    assert shown["total_movement"] == -5.5

    at_bound = assemble_market_lines(
        current_spread=7.0,
        open_spread=-3.0,
        current_total=45.0,
        open_total=35.0,
    )
    assert at_bound["spread_movement"] == 10.0
    assert at_bound["total_movement"] == 10.0

    over = assemble_market_lines(
        current_spread=8.0,
        open_spread=-3.0,
        current_total=56.0,
        open_total=45.0,
    )
    assert over["spread_movement"] is None
    assert over["total_movement"] is None
    assert over["current_spread"] == 8.0
    assert over["open_spread"] == -3.0
    assert over["current_total"] == 56.0

    outside = assemble_market_lines(
        current_spread=26.0,
        current_total=29.5,
        open_spread=0.0,
        open_total=66.0,
    )
    assert outside["current_spread"] is None
    assert outside["current_total"] is None
    assert outside["open_spread"] == 0.0
    assert outside["open_total"] is None
    assert outside["spread_movement"] is None
    assert outside["total_movement"] is None


def test_cached_payload_drops_a_stored_live_total():
    payload = {
        "team_a": "DAL",
        "team_b": "PHI",
        "unit_edges": {},
        "matchup_notes": [],
        "style": {},
        "projection": {},
        "sample": {},
        "market_lines": {
            "current_spread": -7.5,
            "current_total": 74.5,
            "open_spread": -1.25,
            "open_total": 49.5,
            "spread_movement": -6.25,
            "total_movement": 25.0,
            "open_at": "2026-08-31T01:00:01+00:00",
            "as_of": "2026-11-27T01:00:00+00:00",
        },
    }
    out = present_h2h(payload)
    assert out["market_lines"]["current_total"] is None
    assert out["market_lines"]["total_movement"] is None
    assert out["market_lines"]["open_total"] == 49.5
    assert "edge" not in out["market_lines"]


def test_early_sample_uses_games_played():
    payload = {
        "team_a": "DAL",
        "team_b": "PHI",
        "record": {"a": {"wins": 0, "losses": 0, "ties": 0}, "b": {"wins": 0, "losses": 0}, "season": 2025},
        "profile": {
            "a": {"season": 2025, "record": {"wins": 1, "losses": 1, "ties": 0}},
            "b": {"season": 2025, "record": {"wins": 2, "losses": 0, "ties": 0}},
        },
    }
    sample = build_sample(payload)
    assert sample["a"]["games"] == 2
    assert sample["early"] is True
    payload["profile"]["a"]["record"] = {"wins": 3, "losses": 1, "ties": 0}
    payload["profile"]["b"]["record"] = {"wins": 4, "losses": 0, "ties": 0}
    assert build_sample(payload)["early"] is False


def test_style_is_volume_and_hides_missing_chips():
    style = build_style(
        {"metrics": {
            "pass_rate_neutral": _card(73.4, 0.483),
            "off_plays_per_game": _card(95.3, 64.8824),
            "sacks_per_game": _card(29.7, 2.0588),
            "sack_rate": _card(80, 0.07),
        }},
        {"metrics": {}},
        "DAL",
        "PHI",
    )
    by_id = {item["id"]: item for item in style["a"]["items"]}
    assert by_id["neutral_pass"]["display"] == "48.3%"
    assert by_id["volume"]["label"] == "Volume"
    assert by_id["volume"]["display"] == "64.9"
    assert "fourth" not in by_id
    assert "pressure" not in by_id
    assert by_id["sack"]["label"] == "Sack rate"
    assert by_id["sack"]["display"] == "7.0%"
    assert "fourth" not in {item["id"] for item in style["b"]["items"]}
    assert "sack" not in {item["id"] for item in style["b"]["items"]}


def test_present_strips_market_edges_and_adds_unit_edges():
    payload = {
        "team_a": "DAL",
        "team_b": "PHI",
        "profile": {
            "a": {"season": 2025, "metrics": {
                "adj_off_pass_epa_per_play": _card(90, 0.20),
                "adj_def_pass_epa_per_play": _card(80, -0.05),
            }, "record": {"wins": 7, "losses": 9, "ties": 1}},
            "b": {"season": 2025, "metrics": {
                "adj_off_pass_epa_per_play": _card(40, 0.02),
                "adj_def_pass_epa_per_play": _card(20, 0.12),
            }, "record": {"wins": 11, "losses": 6, "ties": 0}},
        },
        "predicted_matchup": {
            "home_team": "DAL",
            "away_team": "PHI",
            "hypothetical": True,
            "prediction": {
                "predicted_home_score": 23.0,
                "predicted_away_score": 21.0,
                "home_win_prob": 0.56,
                "away_win_prob": 0.44,
                "distribution": {
                    "expected_margin": 2.0,
                    "margin_sd": 13.0,
                    "margin_interval_80": [-14.0, 18.0],
                    "home_score_range_80": [14.0, 31.0],
                    "away_score_range_80": [12.0, 29.0],
                },
                "market": {"spread_home": -3.0, "total": 47.5},
                "edge": {"spread": 1.5, "total": -2.0, "home_win_prob": 0.04},
            },
        },
        "market_context": {
            "market": {"market_spread_home": -3.0, "market_total": 47.5},
            "market_delta": {"spread": 1.5, "total": -2.0},
        },
        "decision_metrics": [
            {"key": "epa_diff", "label": "Offensive EPA diff", "value": 0.1},
            {"key": "market_delta_spread", "label": "Model vs market spread delta", "value": 1.5},
        ],
        "matchup_breakdown": {
            "when_a_has_ball": {"rows": [{"metric": "off_epa_per_play", "edge": 0.2, "edge_z": 0.4}]},
        },
    }
    out = present_h2h(payload)
    keys = _keys(out)
    assert "edge" not in keys
    assert "market_delta" not in keys
    assert "edge_z" in keys
    assert all(row["key"] != "market_delta_spread" for row in out["decision_metrics"])
    assert out["matchup_notes"][0].startswith("DAL has a big edge")
    assert out["projection"]["home_score"] == 23.0
    assert out["projection"]["histogram"]["bins"]
    assert out["market_lines"]["current_spread"] == -3.0
    assert out["market_lines"]["open_spread"] is None
    assert "edge" not in out["market_lines"]
    # The cached source is not mutated.
    assert "edge" in payload["predicted_matchup"]["prediction"]


def test_h2h_ui_sources_have_no_market_edge_language():
    root = Path(__file__).resolve().parents[2]
    files = [
        root / "frontend" / "app" / "h2h" / "[a]" / "[b]" / "page.tsx",
        root / "frontend" / "lib" / "h2h-edges.ts",
    ]
    files.extend((root / "frontend" / "components" / "h2h").glob("*.tsx"))
    blob = "\n".join(path.read_text() for path in files).lower()
    for banned in (
        "sasser",
        "cover prob",
        "over/under",
        "over probability",
        "under probability",
        "model − market",
        "model - market",
        "vs market",
        "market edge",
        "spread edge",
        "total edge",
        "edge (model",
    ):
        assert banned not in blob, banned


def test_pass_and_rush_do_not_share_overall_defense_and_tiny_epa_is_even():
    bare = {
        "season": 2025,
        "record": {"wins": 8, "losses": 8, "ties": 0},
        "metrics": {
            "off_pass_epa_per_play": _card(90, 0.2),
            "off_rush_epa_per_play": _card(40, 0.0),
            "def_epa_per_play": _card(10, 0.1),
            "off_epa_per_play": _card(70, 0.08),
            "def_success_rate": _card(40, 0.45),
            "off_success_rate": _card(60, 0.44),
        },
    }
    edges = build_unit_edges(bare, bare, "DAL", "PHI")
    by_id = {phase["id"]: phase for phase in edges["phases"]}
    assert by_id["pass"]["lanes"] == []
    assert by_id["pass"]["coming_soon"].startswith("Coming soon")
    assert by_id["rush"]["lanes"] == []
    assert by_id["early"]["label"] == "Overall offense"
    assert by_id["early"]["lanes"]
    # Same raw EPA on both sides of a real split is not an edge.
    split = {
        "season": 2025,
        "record": {"wins": 2, "losses": 0, "ties": 0},
        "metrics": {
            "adj_off_pass_epa_per_play": _card(95, 0.11),
            "adj_def_pass_epa_per_play": _card(10, 0.09),
        },
    }
    other = {
        "season": 2025,
        "record": {"wins": 8, "losses": 4, "ties": 0},
        "metrics": {
            "adj_off_pass_epa_per_play": _card(40, 0.00),
            "adj_def_pass_epa_per_play": _card(20, 0.10),
        },
    }
    lane = build_unit_edges(split, other, "DAL", "PHI")["phases"][0]["lanes"][0]
    # 95 - 20 = 75 percentile points, but EPA gap is 0.02 and DAL has 2 games.
    assert lane["a"]["label"] == "Even"
    wide = {
        "season": 2025,
        "record": {"wins": 2, "losses": 0, "ties": 0},
        "metrics": {
            "adj_off_pass_epa_per_play": _card(95, 0.30),
            "adj_def_pass_epa_per_play": _card(80, 0.00),
        },
    }
    wide_b = {
        "season": 2025,
        "record": {"wins": 8, "losses": 4, "ties": 0},
        "metrics": {
            "adj_off_pass_epa_per_play": _card(40, 0.00),
            "adj_def_pass_epa_per_play": _card(15, 0.10),
        },
    }
    capped = build_unit_edges(wide, wide_b, "DAL", "PHI")["phases"][0]["lanes"][0]
    assert capped["a"]["gap"] == 80.0
    assert capped["a"]["label"] == "Edge"


def test_phase_and_style_rates_from_a_small_play_frame():
    rows = []
    for i in range(80):
        rows.append({
            "posteam": "DAL",
            "defteam": "PHI",
            "play_type": "pass" if i % 2 == 0 else "run",
            "down": (i % 4) + 1,
            "yardline_100": 10 if i % 5 == 0 else 50,
            "epa": 0.2 if i % 2 == 0 else -0.1,
            "success": 1 if i % 2 == 0 else 0,
            "qb_hit": 1 if i % 4 == 0 else 0,
        })
    for i in range(10):
        rows.append({
            "posteam": "DAL",
            "defteam": "PHI",
            "play_type": "punt" if i < 6 else "pass",
            "down": 4,
            "yardline_100": 60,
            "epa": 0.0,
            "success": 0,
            "qb_hit": 0,
        })
    raw = pd.DataFrame(rows)
    plays = raw[raw["play_type"].isin(["pass", "run"])]
    out: dict = {}
    _add_phase_rates(out, plays)
    _add_style_rates(out, raw)
    assert "off_pass_success_rate" in out["DAL"]
    assert "def_pass_epa_per_play" in out["PHI"]
    assert "off_early_epa_per_play" in out["DAL"]
    assert "def_rz_success_rate" in out["PHI"]
    assert "off_pass_epa_per_play" not in out["DAL"]
    situational = pd.DataFrame([
        {
            "posteam": "DAL", "defteam": "PHI", "play_type": "pass" if i < 3 else "punt",
            "down": 4, "ydstogo": 2, "yardline_100": 35,
            "posteam_score": 14, "defteam_score": 17,
        }
        for i in range(6)
    ])
    styled: dict = {}
    _add_style_rates(styled, situational)
    assert 0 < styled["DAL"]["fourth_down_go_rate"] < 1


def _keys(obj, found=None):
    found = found if found is not None else set()
    if isinstance(obj, dict):
        for key, value in obj.items():
            found.add(key)
            _keys(value, found)
    elif isinstance(obj, list):
        for item in obj:
            _keys(item, found)
    return found
