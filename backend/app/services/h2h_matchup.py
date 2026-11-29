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
from typing import Any

# |gap| below this is Even. At this value the label becomes Edge.
EDGE_EVEN_BELOW = 12.0
# |gap| at or above this is Big edge. Between the two constants is Edge.
EDGE_BIG_AT = 25.0
# Fewer played games than this and the profile is an early-season sample.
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
        "lanes": [
            {
                "id": "epa",
                "metric_label": "EPA / play",
                "options": [
                    {
                        "off": "adj_off_pass_epa_per_play",
                        "def": "adj_def_pass_epa_per_play",
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted EPA per pass play, as a percentile "
                            "versus the league this season. Higher is a better unit."
                        ),
                        "note": "",
                    },
                    {
                        "off": "off_pass_epa_per_play",
                        "def": "def_pass_epa_per_play",
                        "substitute": True,
                        "tooltip": (
                            "Raw pass EPA per play for the offense and the defense. "
                            "Not opponent-adjusted."
                        ),
                        "note": "These are raw pass EPA rates, not opponent-adjusted.",
                    },
                    {
                        "off": "off_pass_epa_per_play",
                        "def": "def_epa_per_play",
                        "substitute": True,
                        "tooltip": (
                            "Offense is raw pass EPA. Defense is overall EPA allowed, "
                            "because pass defense is not split in this aggregate. "
                            "Neither rate is opponent-adjusted."
                        ),
                        "note": (
                            "Pass defense is not split in this aggregate, so the defense "
                            "percentile is overall EPA allowed. Neither rate is opponent-adjusted."
                        ),
                    },
                ],
            },
            {
                "id": "success",
                "metric_label": "Success rate",
                "missing": "Pass success rate is not in this aggregate.",
                "options": [
                    {
                        "off": "adj_off_pass_success_rate",
                        "def": "adj_def_pass_success_rate",
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted success rate on pass plays. "
                            "Higher is a better unit."
                        ),
                        "note": "",
                    },
                    {
                        "off": "off_pass_success_rate",
                        "def": "def_pass_success_rate",
                        "substitute": True,
                        "tooltip": "Raw pass success rate. Not opponent-adjusted.",
                        "note": "These are raw pass success rates, not opponent-adjusted.",
                    },
                ],
            },
        ],
    },
    {
        "id": "rush",
        "label": "Rush",
        "lanes": [
            {
                "id": "epa",
                "metric_label": "EPA / play",
                "options": [
                    {
                        "off": "adj_off_rush_epa_per_play",
                        "def": "adj_def_rush_epa_per_play",
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted EPA per rush. Higher is a better unit."
                        ),
                        "note": "",
                    },
                    {
                        "off": "off_rush_epa_per_play",
                        "def": "def_rush_epa_per_play",
                        "substitute": True,
                        "tooltip": "Raw rush EPA per play. Not opponent-adjusted.",
                        "note": "These are raw rush EPA rates, not opponent-adjusted.",
                    },
                    {
                        "off": "off_rush_epa_per_play",
                        "def": "def_epa_per_play",
                        "substitute": True,
                        "tooltip": (
                            "Offense is raw rush EPA. Defense is overall EPA allowed, "
                            "because rush defense is not split in this aggregate. "
                            "Neither rate is opponent-adjusted."
                        ),
                        "note": (
                            "Rush defense is not split in this aggregate, so the defense "
                            "percentile is overall EPA allowed. Neither rate is opponent-adjusted."
                        ),
                    },
                ],
            },
            {
                "id": "success",
                "metric_label": "Success rate",
                "missing": "Rush success rate is not in this aggregate.",
                "options": [
                    {
                        "off": "adj_off_rush_success_rate",
                        "def": "adj_def_rush_success_rate",
                        "substitute": False,
                        "tooltip": "Opponent-adjusted success rate on rushes. Higher is a better unit.",
                        "note": "",
                    },
                    {
                        "off": "off_rush_success_rate",
                        "def": "def_rush_success_rate",
                        "substitute": True,
                        "tooltip": "Raw rush success rate. Not opponent-adjusted.",
                        "note": "These are raw rush success rates, not opponent-adjusted.",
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
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted EPA on 1st and 2nd down. "
                            "Higher is a better unit."
                        ),
                        "note": "",
                    },
                    {
                        "off": "off_early_epa_per_play",
                        "def": "def_early_epa_per_play",
                        "substitute": True,
                        "tooltip": "Raw EPA on 1st and 2nd down. Not opponent-adjusted.",
                        "note": "These are raw early-down EPA rates, not opponent-adjusted.",
                    },
                    {
                        "off": "off_epa_per_play",
                        "def": "def_epa_per_play",
                        "substitute": True,
                        "tooltip": (
                            "Overall EPA per play. Early-down splits are not in this "
                            "aggregate, and the rates are not opponent-adjusted."
                        ),
                        "note": (
                            "Early-down splits are not in this aggregate, so this is "
                            "overall EPA. It is not opponent-adjusted."
                        ),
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
                        "substitute": False,
                        "tooltip": "Opponent-adjusted success rate on 1st and 2nd down.",
                        "note": "",
                    },
                    {
                        "off": "off_early_success_rate",
                        "def": "def_early_success_rate",
                        "substitute": True,
                        "tooltip": "Raw success rate on 1st and 2nd down. Not opponent-adjusted.",
                        "note": "These are raw early-down success rates, not opponent-adjusted.",
                    },
                    {
                        "off": "off_success_rate",
                        "def": "def_success_rate",
                        "substitute": True,
                        "tooltip": (
                            "Overall success rate. Early-down splits are not in this "
                            "aggregate, and the rates are not opponent-adjusted."
                        ),
                        "note": (
                            "Early-down splits are not in this aggregate, so this is "
                            "overall success rate. It is not opponent-adjusted."
                        ),
                    },
                ],
            },
        ],
    },
    {
        "id": "late",
        "label": "3rd/4th down",
        "lanes": [
            {
                "id": "epa",
                "metric_label": "EPA / play",
                "options": [
                    {
                        "off": "adj_off_late_epa_per_play",
                        "def": "adj_def_late_epa_per_play",
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted EPA on 3rd and 4th down. "
                            "Higher is a better unit."
                        ),
                        "note": "",
                    },
                    {
                        "off": "off_late_epa_per_play",
                        "def": "def_late_epa_per_play",
                        "substitute": True,
                        "tooltip": "Raw EPA on 3rd and 4th down. Not opponent-adjusted.",
                        "note": "These are raw 3rd-and-4th-down EPA rates, not opponent-adjusted.",
                    },
                    {
                        "off": "off_third_down_pct",
                        "def": "def_third_down_pct",
                        "substitute": True,
                        "tooltip": (
                            "3rd-down conversion rate. 4th down is not separated, "
                            "and this is not EPA."
                        ),
                        "note": (
                            "This is 3rd-down conversion rate. 4th down is not "
                            "separated, and it is not EPA."
                        ),
                        "metric_label": "Conversion rate",
                    },
                ],
            },
            {
                "id": "success",
                "metric_label": "Success rate",
                "missing": "3rd-and-4th-down success rate is not in this aggregate.",
                "options": [
                    {
                        "off": "adj_off_late_success_rate",
                        "def": "adj_def_late_success_rate",
                        "substitute": False,
                        "tooltip": "Opponent-adjusted success rate on 3rd and 4th down.",
                        "note": "",
                    },
                    {
                        "off": "off_late_success_rate",
                        "def": "def_late_success_rate",
                        "substitute": True,
                        "tooltip": "Raw success rate on 3rd and 4th down. Not opponent-adjusted.",
                        "note": "These are raw 3rd-and-4th-down success rates, not opponent-adjusted.",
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
                "id": "epa",
                "metric_label": "EPA / play",
                "options": [
                    {
                        "off": "adj_off_rz_epa_per_play",
                        "def": "adj_def_rz_epa_per_play",
                        "substitute": False,
                        "tooltip": (
                            "Opponent-adjusted EPA inside the opponent 20. "
                            "Higher is a better unit."
                        ),
                        "note": "",
                    },
                    {
                        "off": "off_rz_epa_per_play",
                        "def": "def_rz_epa_per_play",
                        "substitute": True,
                        "tooltip": "Raw EPA inside the opponent 20. Not opponent-adjusted.",
                        "note": "These are raw red-zone EPA rates, not opponent-adjusted.",
                    },
                    {
                        "off": "off_red_zone_td_pct",
                        "def": "def_red_zone_td_pct",
                        "substitute": True,
                        "tooltip": "Red-zone touchdown rate. This is not EPA.",
                        "note": "This is red-zone touchdown rate, not EPA.",
                        "metric_label": "TD rate",
                    },
                ],
            },
            {
                "id": "success",
                "metric_label": "Success rate",
                "missing": "Red-zone success rate is not in this aggregate.",
                "options": [
                    {
                        "off": "adj_off_rz_success_rate",
                        "def": "adj_def_rz_success_rate",
                        "substitute": False,
                        "tooltip": "Opponent-adjusted success rate inside the opponent 20.",
                        "note": "",
                    },
                    {
                        "off": "off_rz_success_rate",
                        "def": "def_rz_success_rate",
                        "substitute": True,
                        "tooltip": "Raw success rate inside the opponent 20. Not opponent-adjusted.",
                        "note": "These are raw red-zone success rates, not opponent-adjusted.",
                    },
                ],
            },
        ],
    },
    {
        "id": "explosive",
        "label": "Explosives",
        "lanes": [
            {
                "id": "rate",
                "metric_label": "20+ yard rate",
                "missing": "Explosive play rate is not in this aggregate.",
                "options": [
                    {
                        "off": "off_explosive_play_rate",
                        "def": "def_explosive_play_rate",
                        "substitute": True,
                        "tooltip": (
                            "Share of plays that gain 20 or more yards. "
                            "Not opponent-adjusted EPA."
                        ),
                        "note": (
                            "This is explosive play rate on gains of 20 or more yards, "
                            "not opponent-adjusted EPA."
                        ),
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
        "id": "pace",
        "label": "Pace",
        "missing": "Pace is not in this aggregate.",
        "options": [
            {
                "key": "off_neutral_sec_per_play",
                "fmt": "seconds",
                "substitute": False,
                "tooltip": (
                    "Seconds between snaps in neutral situations. "
                    "The percentile treats a faster pace as higher."
                ),
                "note": "",
            },
            {
                "key": "off_plays_per_game",
                "fmt": "num1",
                "substitute": True,
                "tooltip": "Plays per game. Seconds per snap is not in this aggregate.",
                "note": "Seconds per snap is not in this aggregate, so pace is plays per game.",
            },
        ],
    },
    {
        "id": "fourth",
        "label": "4th-down go rate",
        "missing": "4th-down go rate is not in the stored aggregate.",
        "options": [
            {
                "key": "fourth_down_go_rate",
                "fmt": "pct",
                "substitute": False,
                "tooltip": (
                    "Share of 4th downs they play (pass or run) instead of punting "
                    "or kicking. The percentile is how often they go, not whether it works."
                ),
                "note": "",
            },
        ],
    },
    {
        "id": "explosive",
        "label": "Explosive play rate",
        "missing": "Explosive play rate is not in this aggregate.",
        "options": [
            {
                "key": "off_explosive_play_rate",
                "fmt": "pct",
                "substitute": False,
                "tooltip": "Share of offensive plays that gain 20 or more yards.",
                "note": "",
            },
        ],
    },
    {
        "id": "pressure",
        "label": "Pressure",
        "missing": "Pressure rate is not in this aggregate.",
        "options": [
            {
                "key": "pressure_rate",
                "fmt": "pct",
                "substitute": True,
                "tooltip": (
                    "Quarterback-hit rate on pass plays faced, including sacks. "
                    "Havoc rate (tackles for loss, forced fumbles, interceptions) "
                    "is not a separate metric in this feed."
                ),
                "note": (
                    "Havoc rate is not in this feed, so pressure is the quarterback-hit "
                    "rate on pass plays faced."
                ),
            },
            {
                "key": "sacks_per_game",
                "fmt": "num2",
                "substitute": True,
                "tooltip": "Sacks per game. Pressure rate and havoc rate are not in this aggregate.",
                "note": "Pressure rate and havoc rate are not in this aggregate, so this is sacks per game.",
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


def _side_matchup(
    *,
    offense: str,
    defense: str,
    off_profile: dict | None,
    def_profile: dict | None,
    option: dict[str, Any],
) -> dict[str, Any] | None:
    off_pct = _pct(off_profile, option["off"])
    def_pct = _pct(def_profile, option["def"])
    if off_pct is None or def_pct is None:
        return None
    gap = off_pct - def_pct
    label = label_for_gap(gap)
    side = favored_side(gap)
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
    phases: list[dict[str, Any]] = []
    for phase in _PHASES:
        lanes: list[dict[str, Any]] = []
        missing: list[str] = []
        for lane in phase["lanes"]:
            chosen = None
            chosen_option = None
            for option in lane["options"]:
                a_side = _side_matchup(
                    offense=team_a, defense=team_b,
                    off_profile=profile_a, def_profile=profile_b, option=option,
                )
                b_side = _side_matchup(
                    offense=team_b, defense=team_a,
                    off_profile=profile_b, def_profile=profile_a, option=option,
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
            lanes.append({
                "id": lane["id"],
                "metric_label": chosen_option.get("metric_label") or lane["metric_label"],
                "tooltip": chosen_option["tooltip"],
                "substitute": bool(chosen_option["substitute"]),
                "substitute_note": chosen_option.get("note") or "",
                "a": a_side,
                "b": b_side,
            })
        phases.append({
            "id": phase["id"],
            "label": phase["label"],
            "lanes": lanes,
            "missing": missing,
        })
    return {
        "team_a": team_a,
        "team_b": team_b,
        "profile_season": season,
        "thresholds": {"even_below": EDGE_EVEN_BELOW, "big_at": EDGE_BIG_AT},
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
        "gameday": predicted.get("gameday"),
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
    season = None
    if isinstance(profile, dict):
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


def assemble_market_lines(
    *,
    current_spread: float | None = None,
    current_total: float | None = None,
    open_spread: float | None = None,
    open_total: float | None = None,
    open_at: str | None = None,
    current_at: str | None = None,
) -> dict[str, Any]:
    """Opener versus current spread and total. Movement is the line, not a model gap."""

    def _num(v: float | None) -> float | None:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        if math.isnan(float(v)):
            return None
        return round(float(v), 2)

    cur_s, open_s = _num(current_spread), _num(open_spread)
    cur_t, open_t = _num(current_total), _num(open_total)
    return {
        "current_spread": cur_s,
        "current_total": cur_t,
        "open_spread": open_s,
        "open_total": open_t,
        "spread_movement": None if cur_s is None or open_s is None else round(cur_s - open_s, 2),
        "total_movement": None if cur_t is None or open_t is None else round(cur_t - open_t, 2),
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
                    and "market" in str(row.get("key") or "")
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
    if "market_lines" not in out:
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
