"""Market-blind unit edges for the head-to-head page.

Percentile gap
--------------
Both percentiles are already "higher = better for that unit." Defense
percentiles are inverted when the profile is built, so a stingy defense
ranks high. The gap is:

    offense percentile − defense percentile

Positive means the offense is the stronger unit. Negative means the defense.

Labels
------
These are display bands, not a betting signal. A 12-point gap is about the
width of a mid-pack cluster; 25 points is a clear separation (about a
quartile of the league).

    |gap| <  12  →  Even
    |gap| <  25  →  Edge
    |gap| >= 25  →  Big edge

``EDGE_EVEN_BELOW`` and ``EDGE_BIG_AT`` are the constants. The same numbers
live in ``frontend/lib/h2h-edges.ts``.

What this module does not do
----------------------------
It does not compute cover probabilities, over/under probabilities, or any
model-versus-market edge. Posted lines, when present, are opener versus
current only.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from statistics import median
from typing import Any

# |gap| below this is Even. At this value the label becomes Edge.
EDGE_EVEN_BELOW = 12.0
# |gap| at or above this is Big edge. Between the two constants is Edge.
EDGE_BIG_AT = 25.0

# Full-game NFL numbers only. A live total (the DAL/PHI 74.5, in a game that
# finished 77) or an alt/team/half total falls outside this and is not shown.
FULL_GAME_TOTAL_MIN = 30.0
FULL_GAME_TOTAL_MAX = 65.0
FULL_GAME_SPREAD_ABS_MAX = 25.0
# Movement past this is hidden. Each endpoint stays when it is inside the bounds.
# A 7.5-point pregame spread move (NYG @ IND, Aug 31 to week 12) is shown.
TOTAL_MOVEMENT_ABS_MAX = 10.0
SPREAD_MOVEMENT_ABS_MAX = 10.0
# Odds-snapshot rows are full-game when the writer stored no market key.
# Anything else (alternate, team total, half, quarter, player prop) is ignored.
FULL_GAME_MARKET_KEYS = frozenset({"h2h", "spreads", "totals"})
# A capture inside this window is in-play. GB @ LAR's "current" number was
# 1.6s after the 7:00 PM CT kickoff, still before the odds commence time.
PREGAME_BUFFER = timedelta(minutes=5)
# An Edge or Big edge on an EPA lane also needs this much EPA/play between units.
EPA_EDGE_MIN = 0.05
# Fewer played games than this and a Big edge is capped at Edge.
EARLY_SEASON_GAMES = 4
NOTE_MAX = 5

# Keys removed from every H2H response. Unit-edge labels use "label", not "edge".
FORBIDDEN_PAYLOAD_KEYS = frozenset({
    "edge",
    "market_delta",
    "edge_spread",
    "edge_total",
    "edge_win_prob",
    "spread_edge",
    "total_edge",
    "cover_prob",
    "cover_probability",
    "over_prob",
    "under_prob",
    "over_probability",
    "under_probability",
})

HISTOGRAM_BINS = 16
_HISTOGRAM_SD = 2.2

# Each phase tries options in order. The first pair whose percentiles both
# exist wins. Later options are honest substitutes for metrics the stored
# aggregate does not split. ``substitute_note`` is appended to matchup notes
# and shown under the bar.
_PHASES: list[dict[str, Any]] = [
    {
        "id": "pass",
        "label": "Pass",
        "coming_soon": (
            "Coming soon. Pass defense is its own opponent-adjusted split "
            "(dropbacks, including sacks and scrambles), and that split is not "
            "in this aggregate yet."
        ),
        "lanes": [
            {
                "id": "epa",
                "metric_label": "EPA / play",
                "options": [
                    {
                        "off": "adj_off_pass_epa_per_play",
                        "def": "adj_def_pass_epa_per_play",
                        "epa": True,
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted EPA per dropback (sacks and scrambles "
                            "included). Garbage time, win probability outside 10–90%, "
                            "is excluded. Higher is a better unit."
                        ),
                        "note": "",
                    },
                ],
            },
            {
                "id": "success",
                "metric_label": "Success rate",
                "options": [
                    {
                        "off": "adj_off_pass_success_rate",
                        "def": "adj_def_pass_success_rate",
                        "epa": False,
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted success rate on dropbacks. "
                            "Higher is a better unit."
                        ),
                        "note": "",
                    },
                ],
            },
        ],
    },
    {
        "id": "rush",
        "label": "Rush",
        "coming_soon": (
            "Coming soon. Rush defense is its own opponent-adjusted split "
            "(scrimmage plays that are not dropbacks), and that split is not "
            "in this aggregate yet."
        ),
        "lanes": [
            {
                "id": "epa",
                "metric_label": "EPA / play",
                "options": [
                    {
                        "off": "adj_off_rush_epa_per_play",
                        "def": "adj_def_rush_epa_per_play",
                        "epa": True,
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted EPA per rush. Scrambles are dropbacks, "
                            "not rushes. Garbage time is excluded. Higher is a better unit."
                        ),
                        "note": "",
                    },
                ],
            },
            {
                "id": "success",
                "metric_label": "Success rate",
                "options": [
                    {
                        "off": "adj_off_rush_success_rate",
                        "def": "adj_def_rush_success_rate",
                        "epa": False,
                        "substitute": False,
                        "tooltip": "Opponent-adjusted success rate on rushes. Higher is a better unit.",
                        "note": "",
                    },
                ],
            },
        ],
    },
    {
        "id": "early",
        "label": "Early downs",
        "lanes": [
            {
                "id": "epa",
                "metric_label": "EPA / play",
                "options": [
                    {
                        "off": "adj_off_early_epa_per_play",
                        "def": "adj_def_early_epa_per_play",
                        "epa": True,
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted EPA on 1st and 2nd down. "
                            "Higher is a better unit."
                        ),
                        "note": "",
                    },
                    {
                        "off": "off_epa_per_play",
                        "def": "def_epa_per_play",
                        "epa": True,
                        "phase_label": "Overall offense",
                        "substitute": False,
                        "tooltip": (
                            "EPA per play for the whole offense and the whole defense. "
                            "This is not a 1st-and-2nd-down split."
                        ),
                        "note": "",
                    },
                ],
            },
            {
                "id": "success",
                "metric_label": "Success rate",
                "missing": "Early-down success rate is not in this aggregate.",
                "options": [
                    {
                        "off": "adj_off_early_success_rate",
                        "def": "adj_def_early_success_rate",
                        "epa": False,
                        "substitute": False,
                        "tooltip": "Opponent-adjusted success rate on 1st and 2nd down.",
                        "note": "",
                    },
                    {
                        "off": "off_success_rate",
                        "def": "def_success_rate",
                        "epa": False,
                        "phase_label": "Overall offense",
                        "substitute": False,
                        "tooltip": (
                            "Success rate for the whole offense and the whole defense. "
                            "This is not a 1st-and-2nd-down split."
                        ),
                        "note": "",
                    },
                ],
            },
        ],
    },
    {
        "id": "late",
        "label": "3rd down",
        "lanes": [
            {
                "id": "conv",
                "metric_label": "3rd-down conv %",
                "options": [
                    {
                        "off": "off_third_down_pct",
                        "def": "def_third_down_pct",
                        "epa": False,
                        "substitute": False,
                        "tooltip": (
                            "Share of 3rd-down plays that convert. 4th down is not "
                            "included. Higher is a better unit."
                        ),
                        "note": "",
                    },
                ],
            },
        ],
    },
    {
        "id": "redzone",
        "label": "Red zone",
        "lanes": [
            {
                "id": "td",
                "metric_label": "TD rate per trip",
                "options": [
                    {
                        "off": "off_red_zone_td_pct",
                        "def": "def_red_zone_td_pct",
                        "epa": False,
                        "substitute": False,
                        "tooltip": (
                            "Touchdowns per red-zone trip. A trip is one drive with a "
                            "play inside the opponent 20, counted once."
                        ),
                        "note": "",
                    },
                ],
            },
        ],
    },
    {
        "id": "explosive",
        "label": "Explosives",
        "coming_soon": (
            "Coming soon. The explosive rate counts rushes of 10 or more yards "
            "and dropbacks of 20 or more, and that rate is not in this aggregate yet."
        ),
        "lanes": [
            {
                "id": "rate",
                "metric_label": "Explosive rate",
                "options": [
                    {
                        "off": "off_explosive_split_rate",
                        "def": "def_explosive_split_rate",
                        "epa": False,
                        "substitute": False,
                        "tooltip": (
                            "Rushes of 10 or more yards and dropbacks of 20 or more, "
                            "as one rate. Offense and defense use the same thresholds."
                        ),
                        "note": "",
                    },
                ],
            },
        ],
    },
]


_STYLE: list[dict[str, Any]] = [
    {
        "id": "neutral_pass",
        "label": "Neutral pass rate",
        "missing": "Neutral-situation pass rate is not in this aggregate.",
        "options": [
            {
                "key": "pass_rate_neutral",
                "fmt": "pct",
                "substitute": False,
                "tooltip": (
                    "Pass rate on 1st down in close games (win probability 20–80%, "
                    "quarters 1–3). The percentile is versus the league, not a quality grade."
                ),
                "note": "",
            },
        ],
    },
    {
        "id": "volume",
        "label": "Volume",
        "hide_if_missing": False,
        "missing": "Offensive plays per game are not in this aggregate.",
        "options": [
            {
                "key": "off_plays_per_game",
                "fmt": "num1",
                "substitute": False,
                "tooltip": "Offensive plays per game. This is volume, not seconds between snaps.",
                "note": "",
            },
        ],
    },
    {
        "id": "fourth",
        "label": "4th-down go rate",
        "hide_if_missing": True,
        "missing": "",
        "options": [
            {
                "key": "fourth_down_go_rate",
                "fmt": "pct",
                "substitute": False,
                "tooltip": (
                    "Share of 4th-and-1-to-4 snaps between the opponent 45 and the "
                    "opponent 25, when not trailing by more than 16, that are a pass "
                    "or a run. The chip is hidden until this rate is stored."
                ),
                "note": "",
            },
        ],
    },
    {
        "id": "explosive",
        "label": "Explosive play rate",
        "hide_if_missing": True,
        "missing": "",
        "options": [
            {
                "key": "off_explosive_split_rate",
                "fmt": "pct",
                "substitute": False,
                "tooltip": "Rushes of 10 or more yards and dropbacks of 20 or more, as one rate.",
                "note": "",
            },
        ],
    },
    {
        "id": "sack",
        "label": "Sack rate",
        "hide_if_missing": True,
        "missing": "",
        "options": [
            {
                "key": "sack_rate",
                "fmt": "pct",
                "substitute": False,
                "tooltip": "Sacks per dropback faced, including scrambles in the denominator.",
                "note": "",
            },
        ],
    },
]


def label_for_gap(gap: float | None) -> str | None:
    """Map a percentile gap to Even, Edge, or Big edge.

    ``None`` stays ``None`` (the lane is missing). The sign does not matter;
    which unit is favored is ``favored_side``.
    """
    if gap is None or isinstance(gap, bool) or not isinstance(gap, (int, float)):
        return None
    if math.isnan(float(gap)):
        return None
    magnitude = abs(float(gap))
    if magnitude < EDGE_EVEN_BELOW:
        return "Even"
    if magnitude < EDGE_BIG_AT:
        return "Edge"
    return "Big edge"


def favored_side(gap: float | None) -> str | None:
    """``offense``, ``defense``, or ``even``. ``None`` when the gap is missing."""
    label = label_for_gap(gap)
    if label is None or gap is None:
        return None
    if label == "Even":
        return "even"
    return "offense" if float(gap) > 0 else "defense"


def ordinal(percentile: float) -> str:
    """82.8 → ``83rd``. Ties the note text to a readable rank."""
    n = round(float(percentile))
    n = max(0, min(100, n))
    if 10 <= (n % 100) <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _pct(profile: dict | None, key: str) -> float | None:
    metrics = (profile or {}).get("metrics") or {}
    card = metrics.get(key) or {}
    raw = card.get("percentile")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    if math.isnan(float(raw)):
        return None
    return float(raw)


def _metric_value(profile: dict | None, key: str) -> float | None:
    metrics = (profile or {}).get("metrics") or {}
    card = metrics.get(key) or {}
    raw = card.get("value")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw)


def _games_played(profile: dict | None) -> int | None:
    rec = (profile or {}).get("record") if isinstance(profile, dict) else None
    if not isinstance(rec, dict) or not any(k in rec for k in ("wins", "losses", "ties")):
        return None
    return int(rec.get("wins") or 0) + int(rec.get("losses") or 0) + int(rec.get("ties") or 0)


def finalize_label(
    gap: float | None,
    *,
    off_value: float | None,
    def_value: float | None,
    epa: bool,
    games_a: int | None,
    games_b: int | None,
) -> tuple[str | None, str | None]:
    """Percentile label, plus the EPA-gap floor and the early-season cap.

    An EPA lane is Even unless the two units differ by at least
    ``EPA_EDGE_MIN`` EPA/play. Big edge becomes Edge until both teams have
    ``EARLY_SEASON_GAMES`` games.
    """
    label = label_for_gap(gap)
    if label is None or gap is None:
        return None, None
    raw_gap = None if off_value is None or def_value is None else abs(float(off_value) - float(def_value))
    if label != "Even" and epa and (raw_gap is None or raw_gap < EPA_EDGE_MIN):
        label = "Even"
    if label == "Big edge" and (
        (isinstance(games_a, int) and games_a < EARLY_SEASON_GAMES)
        or (isinstance(games_b, int) and games_b < EARLY_SEASON_GAMES)
    ):
        label = "Edge"
    favored = "even" if label == "Even" else ("offense" if float(gap) > 0 else "defense")
    return label, favored


def _side_matchup(
    *,
    offense: str,
    defense: str,
    off_profile: dict | None,
    def_profile: dict | None,
    option: dict[str, Any],
    games_a: int | None,
    games_b: int | None,
) -> dict[str, Any] | None:
    off_pct = _pct(off_profile, option["off"])
    def_pct = _pct(def_profile, option["def"])
    if off_pct is None or def_pct is None:
        return None
    off_value = _metric_value(off_profile, option["off"])
    def_value = _metric_value(def_profile, option["def"])
    gap = off_pct - def_pct
    label, side = finalize_label(
        gap,
        off_value=off_value,
        def_value=def_value,
        epa=bool(option.get("epa")),
        games_a=games_a,
        games_b=games_b,
    )
    if label is None or side is None:
        return None
    favored_team = None
    if side == "offense":
        favored_team = offense
    elif side == "defense":
        favored_team = defense
    return {
        "offense": offense,
        "defense": defense,
        "offense_metric": option["off"],
        "defense_metric": option["def"],
        "offense_percentile": round(off_pct, 1),
        "defense_percentile": round(def_pct, 1),
        "offense_value": None if off_value is None else round(off_value, 4),
        "defense_value": None if def_value is None else round(def_value, 4),
        "gap": round(gap, 1),
        "label": label,
        "favored": side,
        "favored_team": favored_team,
    }


def build_unit_edges(
    profile_a: dict | None,
    profile_b: dict | None,
    team_a: str,
    team_b: str,
) -> dict[str, Any]:
    """Paired phase bars: A on offense versus B's defense, and the reverse."""
    profile_a = profile_a or {}
    profile_b = profile_b or {}
    season = profile_a.get("season") or profile_b.get("season")
    games_a = _games_played(profile_a)
    games_b = _games_played(profile_b)
    phases: list[dict[str, Any]] = []
    shared_defense = {"def_epa_per_play", "def_success_rate"}
    for phase in _PHASES:
        lanes: list[dict[str, Any]] = []
        missing: list[str] = []
        used_fallback_label = False
        used_primary = False
        for lane in phase["lanes"]:
            chosen = None
            chosen_option = None
            for option in lane["options"]:
                # Pass and rush never borrow the overall defense. That made
                # the two bars identical.
                if phase["id"] in {"pass", "rush"} and option["def"] in shared_defense:
                    continue
                a_side = _side_matchup(
                    offense=team_a, defense=team_b,
                    off_profile=profile_a, def_profile=profile_b, option=option,
                    games_a=games_a, games_b=games_b,
                )
                b_side = _side_matchup(
                    offense=team_b, defense=team_a,
                    off_profile=profile_b, def_profile=profile_a, option=option,
                    games_a=games_a, games_b=games_b,
                )
                if a_side is None or b_side is None:
                    continue
                chosen_option = option
                chosen = (a_side, b_side)
                break
            if chosen is None or chosen_option is None:
                if lane.get("missing"):
                    missing.append(lane["missing"])
                continue
            a_side, b_side = chosen
            if chosen_option.get("phase_label"):
                used_fallback_label = True
            else:
                used_primary = True
            lanes.append({
                "id": lane["id"],
                "metric_label": chosen_option.get("metric_label") or lane["metric_label"],
                "tooltip": chosen_option["tooltip"],
                "substitute": bool(chosen_option["substitute"]),
                "substitute_note": chosen_option.get("note") or "",
                "a": a_side,
                "b": b_side,
            })
        coming = phase.get("coming_soon") if not lanes else None
        if used_primary:
            phase_label = phase["label"]
        elif used_fallback_label:
            phase_label = "Overall offense"
        else:
            phase_label = phase["label"]
        phases.append({
            "id": phase["id"],
            "label": phase_label,
            "lanes": lanes,
            "missing": [] if coming else missing,
            "coming_soon": coming,
        })
    return {
        "team_a": team_a,
        "team_b": team_b,
        "profile_season": season,
        "thresholds": {
            "even_below": EDGE_EVEN_BELOW,
            "big_at": EDGE_BIG_AT,
            "epa_min": EPA_EDGE_MIN,
            "early_games": EARLY_SEASON_GAMES,
        },
        "phases": phases,
    }


def _article(label: str) -> str:
    if label == "Big edge":
        return "a big edge"
    if label == "Edge":
        return "an edge"
    return "even footing"


def render_note(
    *,
    offense: str,
    defense: str,
    phase_label: str,
    metric_label: str,
    label: str,
    favored: str,
    offense_percentile: float,
    defense_percentile: float,
    substitute_note: str = "",
) -> str:
    """One plain-English sentence. No cover, total, or market language."""
    off_rank = ordinal(offense_percentile)
    def_rank = ordinal(defense_percentile)
    subject = f"{phase_label} {metric_label}"
    if label == "Even" or favored == "even":
        sentence = (
            f"{offense} and {defense} are even in {subject}: "
            f"{off_rank} offense versus {def_rank} defense."
        )
    elif favored == "offense":
        sentence = (
            f"{offense} has {_article(label)} in {subject} against {defense}'s defense: "
            f"{off_rank} offense versus {def_rank} defense."
        )
    else:
        sentence = (
            f"{defense}'s defense has {_article(label)} in {subject} against {offense}: "
            f"{def_rank} defense versus {off_rank} offense."
        )
    note = (substitute_note or "").strip()
    if note:
        sentence = f"{sentence} {note}"
    return sentence


def matchup_notes(unit_edges: dict[str, Any]) -> list[str]:
    """Up to ``NOTE_MAX`` notes, largest absolute percentile gap first.

    Fewer than three gaps means fewer notes. Nothing is invented to fill
    the range.
    """
    rows: list[tuple[float, int, int, str]] = []
    for phase_i, phase in enumerate(unit_edges.get("phases") or []):
        for lane_i, lane in enumerate(phase.get("lanes") or []):
            for side_key in ("a", "b"):
                side = lane.get(side_key) or {}
                gap = side.get("gap")
                label = side.get("label")
                if not isinstance(gap, (int, float)) or not label:
                    continue
                text = render_note(
                    offense=side.get("offense") or "",
                    defense=side.get("defense") or "",
                    phase_label=phase.get("label") or "",
                    metric_label=lane.get("metric_label") or "",
                    label=label,
                    favored=side.get("favored") or "",
                    offense_percentile=side.get("offense_percentile") or 0,
                    defense_percentile=side.get("defense_percentile") or 0,
                    substitute_note=lane.get("substitute_note") or "",
                )
                rows.append((abs(float(gap)), phase_i, lane_i if side_key == "a" else lane_i + 1, text))
    rows.sort(key=lambda row: (-row[0], row[1], row[2]))
    # Stable unique text, largest gap first. A tie keeps phase order.
    seen: set[str] = set()
    notes: list[str] = []
    for _gap, _p, _l, text in rows:
        if text in seen:
            continue
        seen.add(text)
        notes.append(text)
        if len(notes) >= NOTE_MAX:
            break
    return notes


def _fmt_style(value: float | None, kind: str) -> str:
    if value is None:
        return "—"
    if kind == "pct":
        n = value * 100 if abs(value) <= 1 else value
        return f"{n:.1f}%"
    if kind == "seconds":
        return f"{value:.1f}s"
    if kind == "num1":
        return f"{value:.1f}"
    return f"{value:.2f}"


def _style_team(profile: dict | None, team: str) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for slot in _STYLE:
        chosen = None
        for option in slot["options"]:
            pct = _pct(profile, option["key"])
            value = _metric_value(profile, option["key"])
            if pct is None and value is None:
                continue
            chosen = {
                "id": slot["id"],
                "label": slot["label"],
                "metric": option["key"],
                "value": None if value is None else round(value, 4),
                "display": _fmt_style(value, option["fmt"]),
                "percentile": None if pct is None else round(pct, 1),
                "substitute": bool(option["substitute"]),
                "tooltip": option["tooltip"],
                "note": option.get("note") or "",
            }
            break
        if chosen is None:
            if slot.get("hide_if_missing"):
                continue
            chosen = {
                "id": slot["id"],
                "label": slot["label"],
                "metric": None,
                "value": None,
                "display": "—",
                "percentile": None,
                "substitute": True,
                "tooltip": slot["missing"],
                "note": slot["missing"],
            }
        items.append(chosen)
    return {"team": team, "items": items}


def build_style(profile_a: dict | None, profile_b: dict | None, team_a: str, team_b: str) -> dict[str, Any]:
    return {
        "a": _style_team(profile_a, team_a),
        "b": _style_team(profile_b, team_b),
    }


def margin_histogram(distribution: dict | None, bins: int = HISTOGRAM_BINS) -> dict[str, Any]:
    """Density bars for the distribution the model already returned.

    Heights are the normal curve at each bin center (the constant factor
    cancels when the chart scales to the tallest bar). This is not a cover
    probability and not an over/under probability.
    """
    distribution = distribution or {}
    mu = distribution.get("expected_margin")
    sd = distribution.get("margin_sd")
    interval = distribution.get("margin_interval_80")
    empty = {
        "bins": [],
        "expected_margin": mu if isinstance(mu, (int, float)) else None,
        "margin_sd": sd if isinstance(sd, (int, float)) else None,
        "interval_80": interval if isinstance(interval, list) else None,
        "home_score_range_80": distribution.get("home_score_range_80"),
        "away_score_range_80": distribution.get("away_score_range_80"),
    }
    if not isinstance(mu, (int, float)) or not isinstance(sd, (int, float)):
        return empty
    if sd <= 0 or math.isnan(float(sd)) or math.isnan(float(mu)):
        return empty
    lo = float(mu) - _HISTOGRAM_SD * float(sd)
    hi = float(mu) + _HISTOGRAM_SD * float(sd)
    width = (hi - lo) / bins
    i_lo = interval[0] if isinstance(interval, list) and len(interval) == 2 else None
    i_hi = interval[1] if isinstance(interval, list) and len(interval) == 2 else None
    out_bins: list[dict[str, Any]] = []
    for i in range(bins):
        a = lo + i * width
        b = a + width
        mid = (a + b) / 2
        z = (mid - float(mu)) / float(sd)
        density = math.exp(-0.5 * z * z)
        inside = (
            isinstance(i_lo, (int, float))
            and isinstance(i_hi, (int, float))
            and float(i_lo) <= mid <= float(i_hi)
        )
        out_bins.append({
            "lo": round(a, 2),
            "hi": round(b, 2),
            "mid": round(mid, 2),
            "density": round(density, 4),
            "in_interval_80": inside,
        })
    empty["bins"] = out_bins
    empty["expected_margin"] = round(float(mu), 2)
    empty["margin_sd"] = round(float(sd), 2)
    return empty


def _qb_names(pred: dict) -> dict[str, Any] | None:
    """Starting quarterbacks from the v5 inputs, when the slate named them."""
    inputs = pred.get("inputs")
    if not isinstance(inputs, dict):
        return None
    v5 = inputs.get("v5")
    if not isinstance(v5, dict):
        return None
    qb = v5.get("qb")
    if not isinstance(qb, dict):
        return None
    home = qb.get("home_qb_name")
    away = qb.get("away_qb_name")
    home = home.strip() if isinstance(home, str) and home.strip() else None
    away = away.strip() if isinstance(away, str) and away.strip() else None
    if home is None and away is None:
        return None
    return {"home_qb_name": home, "away_qb_name": away}


def build_projection(predicted: dict | None) -> dict[str, Any] | None:
    """Score, win probability, and the existing margin distribution. No market."""
    if not isinstance(predicted, dict):
        return None
    pred = predicted.get("prediction") if isinstance(predicted.get("prediction"), dict) else {}
    dist = pred.get("distribution") if isinstance(pred.get("distribution"), dict) else {}
    return {
        "home_team": predicted.get("home_team"),
        "away_team": predicted.get("away_team"),
        "hypothetical": bool(predicted.get("hypothetical")),
        "neutral_site": bool(predicted.get("neutral_site")),
        "week": predicted.get("week"),
        "game_id": predicted.get("game_id") or None,
        "gameday": predicted.get("gameday"),
        "gametime": predicted.get("gametime") or None,
        "kickoff": predicted.get("kickoff") or predicted.get("start_time") or None,
        "played": bool(predicted.get("played")),
        "final_home_score": predicted.get("home_score"),
        "final_away_score": predicted.get("away_score"),
        "home_score": pred.get("predicted_home_score"),
        "away_score": pred.get("predicted_away_score"),
        "home_win_prob": pred.get("home_win_prob"),
        "away_win_prob": pred.get("away_win_prob"),
        "game_script": pred.get("game_script"),
        "expected_margin": dist.get("expected_margin"),
        "histogram": margin_histogram(dist),
        "model_version": pred.get("model_version"),
        "prediction_basis": pred.get("prediction_basis"),
        "projection_source": pred.get("projection_source") or predicted.get("projection_source"),
        "computed_at": pred.get("computed_at") or predicted.get("computed_at"),
        "qb": _qb_names(pred),
    }


def _games(record: dict | None) -> int | None:
    if not isinstance(record, dict):
        return None
    if not any(k in record for k in ("wins", "losses", "ties")):
        return None
    return int(record.get("wins") or 0) + int(record.get("losses") or 0) + int(record.get("ties") or 0)


def _record_block(profile: dict | None, fallback: dict | None) -> dict[str, Any]:
    rec = profile.get("record") if isinstance(profile, dict) else None
    games = _games(rec if isinstance(rec, dict) else None)
    if not games:
        fb_games = _games(fallback if isinstance(fallback, dict) else None)
        if fb_games:
            rec = fallback
            games = fb_games
    rec = rec if isinstance(rec, dict) else {}
    return {
        "wins": rec.get("wins"),
        "losses": rec.get("losses"),
        "ties": rec.get("ties"),
        "games": games,
    }


def build_sample(payload: dict[str, Any]) -> dict[str, Any]:
    profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
    top = payload.get("record") if isinstance(payload.get("record"), dict) else {}
    a = _record_block(profile.get("a") if isinstance(profile, dict) else None, top.get("a"))
    b = _record_block(profile.get("b") if isinstance(profile, dict) else None, top.get("b"))
    season = payload.get("profile_season")
    if not isinstance(season, int):
        season = None
    if season is None and isinstance(profile, dict):
        season = (profile.get("a") or {}).get("season") if isinstance(profile.get("a"), dict) else None
        if season is None and isinstance(profile.get("b"), dict):
            season = profile["b"].get("season")
    if season is None:
        season = top.get("season")

    def _early(games: int | None) -> bool:
        return isinstance(games, int) and games < EARLY_SEASON_GAMES

    return {
        "season": season,
        "a": a,
        "b": b,
        "early": _early(a.get("games")) or _early(b.get("games")),
        "early_below": EARLY_SEASON_GAMES,
    }


def _line_number(v: float | None) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    number = float(v)
    if not math.isfinite(number):
        return None
    return round(number, 2)


def _bounded_spread(v: float | None) -> float | None:
    number = _line_number(v)
    if number is None or abs(number) > FULL_GAME_SPREAD_ABS_MAX:
        return None
    return number


def _bounded_total(v: float | None) -> float | None:
    number = _line_number(v)
    if number is None or number < FULL_GAME_TOTAL_MIN or number > FULL_GAME_TOTAL_MAX:
        return None
    return number


def _as_utc(value: Any) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def is_full_game_snapshot(row: Any) -> bool:
    """True when this row is a full-game spread/total, not an alt or a prop.

    Rows written by the odds snapshot capture have no market key: that path
    only copies the ``spreads`` and ``totals`` markets. A key that names
    another market drops the row.
    """
    raw = getattr(row, "raw", None)
    if not isinstance(raw, dict):
        return True
    market = raw.get("market") or raw.get("market_key")
    if market is None or market == "":
        return True
    return str(market) in FULL_GAME_MARKET_KEYS


def _clock(value: Any) -> datetime | None:
    """A datetime or ISO string as UTC. Anything else is no clock."""
    if isinstance(value, datetime):
        return _as_utc(value)
    if isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return _as_utc(parsed)
    return None


def capture_is_pregame(row: Any, kickoff: datetime | str | None = None) -> bool:
    """True when this capture is still the pregame number.

    The deadline is five minutes before the resolved game's kickoff. A
    capture 1.6s after that kickoff is in-play even when the odds
    ``commence_time`` is later. With no kickoff, the deadline is that
    commence time and the five minutes are not applied.
    """
    captured = _as_utc(getattr(row, "captured_at", None))
    if captured is None:
        return False
    if kickoff is not None:
        clock = _clock(kickoff)
        if clock is not None:
            return captured <= clock - PREGAME_BUFFER
    commence = _as_utc(getattr(row, "commence_time", None))
    if commence is None:
        return False
    return captured <= commence


def capture_in_season(row: Any, season: int) -> bool:
    """True when the capture falls in this NFL season or its playoffs.

    January of the next calendar year still belongs to the season. A prior
    season's row does not, even if it shares a team pair.
    """
    captured = _as_utc(getattr(row, "captured_at", None))
    if captured is None:
        return False
    return season <= captured.year <= season + 1


def _median_attr(group: list[Any], attr: str) -> float | None:
    vals = []
    for row in group:
        number = _line_number(getattr(row, attr, None))
        if number is not None:
            vals.append(number)
    if not vals:
        return None
    return float(median(vals))


def consensus_line_history(rows: list[Any]) -> dict[str, Any]:
    """Opener and current as the median across books at the first and last capture.

    ``rows`` must already be one event's pre-game full-game lines. Median, not
    a blend across captures. An empty list leaves every field unset.
    """
    groups: dict[Any, list[Any]] = defaultdict(list)
    for row in rows:
        if not is_full_game_snapshot(row):
            continue
        if getattr(row, "home_spread", None) is None and getattr(row, "total", None) is None:
            continue
        captured = getattr(row, "captured_at", None)
        if captured is None:
            continue
        groups[captured].append(row)
    if not groups:
        return {}
    times = sorted(groups, key=lambda t: _as_utc(t) or datetime.min.replace(tzinfo=UTC))

    def _iso(value: Any) -> str:
        return value.isoformat() if hasattr(value, "isoformat") else str(value)

    return {
        "open_spread": _median_attr(groups[times[0]], "home_spread"),
        "open_total": _median_attr(groups[times[0]], "total"),
        "open_at": _iso(times[0]),
        "current_spread": _median_attr(groups[times[-1]], "home_spread"),
        "current_total": _median_attr(groups[times[-1]], "total"),
        "current_at": _iso(times[-1]),
    }


def assemble_market_lines(
    *,
    current_spread: float | None = None,
    current_total: float | None = None,
    open_spread: float | None = None,
    open_total: float | None = None,
    open_at: str | None = None,
    current_at: str | None = None,
) -> dict[str, Any]:
    """Opener versus current spread and total. Movement is the line, not a model gap.

    A number outside the full-game bounds is dropped, so it is not shown as
    the current line. Movement wider than the bound is hidden and the sane
    endpoints stay.
    """
    cur_s, open_s = _bounded_spread(current_spread), _bounded_spread(open_spread)
    cur_t, open_t = _bounded_total(current_total), _bounded_total(open_total)
    spread_movement = None if cur_s is None or open_s is None else round(cur_s - open_s, 2)
    total_movement = None if cur_t is None or open_t is None else round(cur_t - open_t, 2)
    if spread_movement is not None and abs(spread_movement) > SPREAD_MOVEMENT_ABS_MAX:
        spread_movement = None
    if total_movement is not None and abs(total_movement) > TOTAL_MOVEMENT_ABS_MAX:
        total_movement = None
    return {
        "current_spread": cur_s,
        "current_total": cur_t,
        "open_spread": open_s,
        "open_total": open_t,
        "spread_movement": spread_movement,
        "total_movement": total_movement,
        "open_at": open_at,
        "as_of": current_at,
    }


def _strip(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for key, value in obj.items():
            if key in FORBIDDEN_PAYLOAD_KEYS:
                continue
            out[key] = _strip(value)
        metrics = out.get("decision_metrics")
        if isinstance(metrics, list):
            out["decision_metrics"] = [
                row for row in metrics
                if not (
                    isinstance(row, dict)
                    and (
                        "market" in str(row.get("key") or "")
                        or row.get("key") == "injury_adjusted_spread_proxy"
                    )
                )
            ]
        return out
    if isinstance(obj, list):
        return [_strip(item) for item in obj]
    return obj


def sanitize_h2h_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Drop cover, total, and model-versus-market fields wherever they sit."""
    return _strip(payload)


def present_h2h(payload: Any) -> Any:
    """Enrich a cached H2H payload. Pure: no database and no play-by-play."""
    if not isinstance(payload, dict):
        return payload
    if payload.get("error") and "profile" not in payload:
        return sanitize_h2h_payload(payload)
    import copy
    out = sanitize_h2h_payload(copy.deepcopy(payload))
    profile = out.get("profile") if isinstance(out.get("profile"), dict) else {}
    team_a = str(out.get("team_a") or "")
    team_b = str(out.get("team_b") or "")
    profile_a = profile.get("a") if isinstance(profile, dict) else None
    profile_b = profile.get("b") if isinstance(profile, dict) else None
    if "unit_edges" not in out and team_a and team_b:
        out["unit_edges"] = build_unit_edges(profile_a, profile_b, team_a, team_b)
    if "matchup_notes" not in out and isinstance(out.get("unit_edges"), dict):
        out["matchup_notes"] = matchup_notes(out["unit_edges"])
    if "style" not in out and team_a and team_b:
        out["style"] = build_style(profile_a, profile_b, team_a, team_b)
    if "projection" not in out:
        out["projection"] = build_projection(out.get("predicted_matchup"))
    if "sample" not in out:
        out["sample"] = build_sample(out)
    if isinstance(out.get("market_lines"), dict):
        # Cached payloads already stored the line. Run the bounds again so a
        # live total saved before this filter does not keep rendering.
        cached = out["market_lines"]
        out["market_lines"] = assemble_market_lines(
            current_spread=cached.get("current_spread"),
            current_total=cached.get("current_total"),
            open_spread=cached.get("open_spread"),
            open_total=cached.get("open_total"),
            open_at=cached.get("open_at") if isinstance(cached.get("open_at"), str) else None,
            current_at=cached.get("as_of") if isinstance(cached.get("as_of"), str) else None,
        )
    else:
        market = out.get("market_context") if isinstance(out.get("market_context"), dict) else {}
        posted = market.get("market") if isinstance(market, dict) else None
        posted = posted if isinstance(posted, dict) else {}
        pred = out.get("predicted_matchup") if isinstance(out.get("predicted_matchup"), dict) else {}
        pred_market = {}
        if isinstance(pred.get("prediction"), dict):
            raw_market = pred["prediction"].get("market")
            if isinstance(raw_market, dict):
                pred_market = raw_market
        out["market_lines"] = assemble_market_lines(
            current_spread=posted.get("market_spread_home", pred_market.get("spread_home")),
            current_total=posted.get("market_total", pred_market.get("total")),
        )
    return out
