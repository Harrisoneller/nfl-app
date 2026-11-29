"""Opponent-adjusted EPA core — the fundamentals layer under game predictions.

Why this exists
---------------
Raw per-play means (EPA/play, success rate) are contaminated by schedule: a
+0.10 EPA offense that has faced five bottom-10 defenses is not a +0.10
offense. This module solves the standard fix — a ridge regression on
game-level observations:

    epa_ij  =  intercept  +  off_i  +  def_j  +  hfa · home_ij  +  ε

where ``off_i`` / ``def_j`` are one-hot team effects. Every team's offensive
effect is estimated *simultaneously* with every defense it faced, so strength
of schedule falls out of the coefficients directly (same family as DVOA's
iterative opponent pass and rbsdm-style adjusted EPA).

Ridge (L2) shrinkage doubles as the early-season stabilizer: with few games,
coefficients shrink toward 0 (league average) instead of chasing noise. The
lambda is expressed in *pseudo-games* — an effect needs roughly that many
games of evidence before it's trusted at full strength. A prior-season blend
(also in pseudo-games) covers weeks 1–4 before in-season data dominates.

Outputs are **deviations from league average** in the metric's own units
(EPA/play, success-rate points). Offense: positive = good. Defense: positive
= allows more than average = bad. ``predictions_service`` converts these to
points; this module never touches points.

Also computed here (not opponent-adjusted — they're already stable/contextual):
CPOE (QB accuracy over expectation), PROE (pass-rate over expected, neutral
situations), and neutral-situation pace (seconds per snap).

Pure numpy — the design matrix is ~(games·2) × 65, closed-form solve.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..logging_config import get_logger

log = get_logger(__name__)

# Import-safe fallbacks — live values resolve through param_registry at call
# time (never at import; see param_registry module docstring).
RIDGE_LAMBDA_GAMES = 6.0     # pseudo-games of shrinkage toward league average
PRIOR_SEASON_GAMES = 3.0     # pseudo-games of last season's adjusted values

# Neutral situation: competitive game state, first 3 quarters.
_NEUTRAL_WP = (0.20, 0.80)

ADJUSTED_KEYS = (
    "adj_off_epa_per_play", "adj_def_epa_per_play",
    "adj_off_success_rate", "adj_def_success_rate",
)


def _ridge_lambda() -> float:
    try:
        from . import param_registry
        return param_registry.value("epa.ridge_lambda")
    except Exception:  # noqa: BLE001 — pipeline must run in scripts/tests without DB
        return RIDGE_LAMBDA_GAMES


def _prior_games() -> float:
    try:
        from . import param_registry
        return param_registry.value("epa.prior_weight_games")
    except Exception:  # noqa: BLE001
        return PRIOR_SEASON_GAMES


# ---- Game-level observation table ------------------------------------------


def game_level_rows(pbp: pd.DataFrame) -> pd.DataFrame:
    """One row per (game_id, posteam): mean EPA/play, success rate, plays, home flag.

    Expects pbp already filtered to pass/run plays with canonical team codes.
    """
    need = {"game_id", "posteam", "defteam", "epa", "success", "home_team"}
    if not need.issubset(pbp.columns):
        return pd.DataFrame()
    g = (
        pbp.dropna(subset=["posteam", "defteam", "epa"])
        .groupby(["game_id", "posteam", "defteam"], as_index=False)
        .agg(
            epa=("epa", "mean"),
            success=("success", "mean"),
            plays=("epa", "size"),
            home_team=("home_team", "first"),
        )
    )
    g["is_home"] = (g["posteam"] == g["home_team"]).astype(float)
    return g


def ridge_adjust(
    rows: pd.DataFrame, metric: str, lam_games: float,
) -> tuple[dict[str, float], dict[str, float]]:
    """Fit off/def team effects for one metric. Returns (off_dev, def_dev).

    Weighted ridge: each game-row weighted by play count, penalty scaled so
    ``lam_games`` reads as pseudo-games of average length. Effects are
    recentered to mean 0 (deviation from league average).
    """
    if rows.empty:
        return {}, {}
    teams = sorted(set(rows["posteam"]) | set(rows["defteam"]))
    t_idx = {t: i for i, t in enumerate(teams)}
    n_t = len(teams)
    n = len(rows)

    # Columns: [off effects | def effects | intercept | home]
    x = np.zeros((n, 2 * n_t + 2))
    y = rows[metric].to_numpy(dtype=float)
    w = rows["plays"].to_numpy(dtype=float)
    x[np.arange(n), [t_idx[t] for t in rows["posteam"]]] = 1.0
    x[np.arange(n), [n_t + t_idx[t] for t in rows["defteam"]]] = 1.0
    x[:, 2 * n_t] = 1.0
    x[:, 2 * n_t + 1] = rows["is_home"].to_numpy(dtype=float)

    avg_plays = float(w.mean()) if n else 1.0
    lam = lam_games * avg_plays  # pseudo-games → play-weight units
    penalty = np.full(2 * n_t + 2, lam)
    penalty[2 * n_t:] = 1e-6  # don't shrink intercept / HFA

    xtw = x.T * w
    a = xtw @ x + np.diag(penalty)
    b = xtw @ y
    try:
        coef = np.linalg.solve(a, b)
    except np.linalg.LinAlgError:  # pragma: no cover — penalty makes A PD
        coef = np.linalg.lstsq(a, b, rcond=None)[0]

    off = {t: float(coef[t_idx[t]]) for t in teams}
    deff = {t: float(coef[n_t + t_idx[t]]) for t in teams}
    off_mean = float(np.mean(list(off.values())))
    def_mean = float(np.mean(list(deff.values())))
    return (
        {t: v - off_mean for t, v in off.items()},
        {t: v - def_mean for t, v in deff.items()},
    )


# ---- Context metrics: CPOE / PROE / neutral pace ---------------------------


def context_metrics(pbp: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Per-team CPOE, PROE (neutral), and neutral-situation seconds per snap."""
    out: dict[str, dict[str, float]] = {}
    lo, hi = _NEUTRAL_WP
    has_wp = "wp" in pbp.columns
    neutral = (
        pbp[(pbp["wp"].between(lo, hi)) & (pbp["qtr"] <= 3)]
        if has_wp and "qtr" in pbp.columns else pbp.iloc[0:0]
    )

    for tm, plays in pbp.groupby("posteam"):
        if not tm:
            continue
        row = out.setdefault(tm, {})
        if "cpoe" in plays.columns:
            cpoe = plays["cpoe"].dropna()
            if len(cpoe):
                row["off_cpoe"] = float(cpoe.mean())

    for tm, plays in neutral.groupby("posteam"):
        if not tm:
            continue
        row = out.setdefault(tm, {})
        if "pass_oe" in plays.columns:
            proe = plays["pass_oe"].dropna()
            if len(proe):
                row["off_proe"] = float(proe.mean())  # pct points over expected
        # Pace: elapsed clock between consecutive snaps within the same drive.
        if {"game_seconds_remaining", "game_id", "drive"}.issubset(plays.columns):
            p = plays.sort_values("game_seconds_remaining", ascending=False)
            deltas = p.groupby(["game_id", "drive"])["game_seconds_remaining"].diff(-1)
            deltas = deltas.dropna()
            deltas = deltas[(deltas > 0) & (deltas <= 60)]  # drop breaks/timeouts
            if len(deltas) >= 20:
                row["off_neutral_sec_per_play"] = float(deltas.mean())
    return out


# ---- Top-level entry --------------------------------------------------------


def compute_adjusted_metrics(
    pbp: pd.DataFrame,
    prior: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, float]]:
    """Full adjusted-EPA pass for one season of (pass/run-filtered) PBP.

    ``prior`` is last season's aggregates dict; its adjusted values are blended
    in at ``epa.prior_weight_games`` pseudo-games so week-2 numbers aren't pure
    small-sample ridge output. Returns {team: {metric: value}} ready to merge
    into the season aggregates.
    """
    rows = game_level_rows(pbp)
    if rows.empty:
        return {}
    lam = _ridge_lambda()
    off_epa, def_epa = ridge_adjust(rows, "epa", lam)
    off_sr, def_sr = ridge_adjust(rows, "success", lam)

    games_played = rows.groupby("posteam")["game_id"].nunique().to_dict()

    out: dict[str, dict[str, float]] = {}
    for tm in off_epa:
        out[tm] = {
            "adj_off_epa_per_play": off_epa[tm],
            "adj_def_epa_per_play": def_epa.get(tm, 0.0),
            "adj_off_success_rate": off_sr.get(tm, 0.0),
            "adj_def_success_rate": def_sr.get(tm, 0.0),
            "adj_games_played": float(games_played.get(tm, 0)),
        }

    # Prior-season blend: pseudo-game weighting, prior regressed 50% toward
    # league average (year-over-year team correlation is well under 1.0).
    pw = _prior_games()
    if prior and pw > 0:
        for tm, row in out.items():
            p = prior.get(tm) or {}
            gp = row["adj_games_played"]
            w_prior = pw / (pw + gp) if (pw + gp) > 0 else 0.0
            for k in ADJUSTED_KEYS:
                pv = p.get(k)
                if pv is not None:
                    row[k] = (1 - w_prior) * row[k] + w_prior * (0.5 * float(pv))

    # Context metrics ride along un-adjusted.
    for tm, ctx in context_metrics(pbp).items():
        out.setdefault(tm, {}).update(ctx)

    # H2H phase splits use simple_phase_metrics (v1), not this ridge. Ridge
    # phase effects stay available as phase_adjusted_metrics for a later pass.
    if prior and pw > 0:
        for tm, row in out.items():
            p = prior.get(tm) or {}
            gp = row.get("adj_games_played") or 0
            w_prior = pw / (pw + gp) if (pw + gp) > 0 else 0.0
            for key, value in list(row.items()):
                if key in ADJUSTED_KEYS or not str(key).startswith("adj_"):
                    continue
                pv = p.get(key)
                if isinstance(pv, (int, float)) and isinstance(value, (int, float)):
                    row[key] = (1 - w_prior) * float(value) + w_prior * (0.5 * float(pv))
    return out


# v1 opponent adjustment for H2H phases. Not ridge.
# adjusted = raw − (play-weighted average of opponents' raw rates) + league average.
# Garbage time (win probability outside 10–90%) is dropped before the rates.
_GARBAGE_WP = (0.10, 0.90)
_MIN_PHASE_PLAYS = 20


def _dropback_and_rush(frame: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """Pass = dropbacks, including sacks and scrambles. Everything else is a rush.

    nflverse types sacks as pass plays. Scrambles are typed as runs and pulled
    into the dropback set when ``qb_scramble`` is present.
    """
    play = frame["play_type"]
    if "qb_scramble" in frame.columns:
        scramble = pd.to_numeric(frame["qb_scramble"], errors="coerce").fillna(0) > 0
    else:
        scramble = pd.Series(False, index=frame.index)
    dropback = (play == "pass") | scramble
    rush = (play == "run") & ~scramble
    return dropback, rush


def _garbage_time_off(frame: pd.DataFrame) -> pd.DataFrame:
    """Keep plays with win probability from 10% to 90%. Empty if ``wp`` is missing."""
    if frame is None or len(frame) == 0 or "wp" not in frame.columns:
        return frame.iloc[0:0] if frame is not None else frame
    wp = pd.to_numeric(frame["wp"], errors="coerce")
    lo, hi = _GARBAGE_WP
    return frame[wp.between(lo, hi)]


def _rates_by_team(frame: pd.DataFrame, team_col: str) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}
    if frame is None or len(frame) == 0 or team_col not in frame.columns or "epa" not in frame.columns:
        return out
    has_sr = "success" in frame.columns
    for tm, plays in frame.groupby(team_col):
        if not tm or len(plays) < _MIN_PHASE_PLAYS:
            continue
        epa = pd.to_numeric(plays["epa"], errors="coerce").dropna()
        if len(epa) < _MIN_PHASE_PLAYS:
            continue
        row: dict[str, float] = {"epa": float(epa.mean()), "plays": float(len(epa))}
        if has_sr:
            sr = pd.to_numeric(plays["success"], errors="coerce").dropna()
            if len(sr) >= _MIN_PHASE_PLAYS:
                row["success"] = float(sr.mean())
        out[str(tm)] = row
    return out


def _play_weighted_opponent(
    frame: pd.DataFrame, team_col: str, opp_col: str, opp_rates: dict[str, dict[str, float]], metric: str,
) -> dict[str, float]:
    """Each play contributes the opponent's season rate. Mean is play-weighted."""
    if frame is None or len(frame) == 0:
        return {}
    rate = frame[opp_col].map(lambda opp: (opp_rates.get(str(opp)) or {}).get(metric))
    usable = frame.assign(_rate=rate).dropna(subset=["_rate"])
    if len(usable) == 0:
        return {}
    return {str(tm): float(vals.mean()) for tm, vals in usable.groupby(team_col)["_rate"]}


def _adjust_phase(frame: pd.DataFrame, name: str) -> dict[str, dict[str, float]]:
    """Simple opponent adjustment for one phase slice. Keys are ``adj_*_{name}_*``."""
    if frame is None or len(frame) == 0 or "epa" not in frame.columns:
        return {}
    off = _rates_by_team(frame, "posteam")
    deff = _rates_by_team(frame, "defteam")
    if not off or not deff:
        return {}
    league_epa = float(pd.to_numeric(frame["epa"], errors="coerce").mean())
    league_sr = None
    if "success" in frame.columns:
        sr = pd.to_numeric(frame["success"], errors="coerce").dropna()
        if len(sr):
            league_sr = float(sr.mean())
    opp_def_epa = _play_weighted_opponent(frame, "posteam", "defteam", deff, "epa")
    opp_off_epa = _play_weighted_opponent(frame, "defteam", "posteam", off, "epa")
    opp_def_sr = _play_weighted_opponent(frame, "posteam", "defteam", deff, "success")
    opp_off_sr = _play_weighted_opponent(frame, "defteam", "posteam", off, "success")
    out: dict[str, dict[str, float]] = {}
    for tm, row in off.items():
        if tm not in opp_def_epa:
            continue
        slot = out.setdefault(tm, {})
        slot[f"adj_off_{name}_epa_per_play"] = row["epa"] - opp_def_epa[tm] + league_epa
        if league_sr is not None and "success" in row and tm in opp_def_sr:
            slot[f"adj_off_{name}_success_rate"] = row["success"] - opp_def_sr[tm] + league_sr
    for tm, row in deff.items():
        if tm not in opp_off_epa:
            continue
        slot = out.setdefault(tm, {})
        slot[f"adj_def_{name}_epa_per_play"] = row["epa"] - opp_off_epa[tm] + league_epa
        if league_sr is not None and "success" in row and tm in opp_off_sr:
            slot[f"adj_def_{name}_success_rate"] = row["success"] - opp_off_sr[tm] + league_sr
    return out


def simple_phase_metrics(pbp: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Opponent-adjusted EPA and success rate for pass, rush, and early downs.

    Pass plays are dropbacks (sacks and scrambles included). Rush is every
    other scrimmage play. Early downs are 1st and 2nd down inside the same
    10–90% win-probability window. The adjustment is

        raw − average raw rate of opponents faced + league average

    Ridge team effects are not used here.
    """
    if pbp is None or len(pbp) == 0 or "play_type" not in pbp.columns:
        return {}
    kept = _garbage_time_off(pbp)
    if kept is None or len(kept) == 0:
        return {}
    dropback, rush = _dropback_and_rush(kept)
    slices = {
        "pass": kept[dropback],
        "rush": kept[rush],
    }
    if "down" in kept.columns:
        down = pd.to_numeric(kept["down"], errors="coerce")
        slices["early"] = kept[down.isin([1, 2])]
    out: dict[str, dict[str, float]] = {}
    for name, frame in slices.items():
        for tm, metrics in _adjust_phase(frame, name).items():
            out.setdefault(tm, {}).update(metrics)
    return out


def explosive_split_rates(pbp: pd.DataFrame) -> dict[str, dict[str, float]]:
    """One explosive rate: rushes of 10+ and dropbacks of 20+, over those plays.

    Scrambles count as dropbacks, same as the pass/rush split. Offense and
    defense use the same thresholds.
    """
    if pbp is None or len(pbp) == 0 or "play_type" not in pbp.columns or "yards_gained" not in pbp.columns:
        return {}
    dropback, rush = _dropback_and_rush(pbp)
    yards = pd.to_numeric(pbp["yards_gained"], errors="coerce")
    explosive = (dropback & (yards >= 20)) | (rush & (yards >= 10))
    denom = dropback | rush
    out: dict[str, dict[str, float]] = {}

    def _rate(team_col: str, key: str) -> None:
        if team_col not in pbp.columns:
            return
        flags = pd.DataFrame({team_col: pbp[team_col], "exp": explosive, "keep": denom})
        flags = flags[flags["keep"] & flags[team_col].notna()]
        for tm, plays in flags.groupby(team_col):
            if not tm or len(plays) < _MIN_PHASE_PLAYS:
                continue
            out.setdefault(str(tm), {})[key] = float(plays["exp"].mean())

    _rate("posteam", "off_explosive_split_rate")
    _rate("defteam", "def_explosive_split_rate")
    return out


def sack_rates(pbp: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Sacks per dropback faced. The denominator matches the pass split."""
    if pbp is None or len(pbp) == 0 or "sack" not in pbp.columns or "defteam" not in pbp.columns:
        return {}
    dropback, _rush = _dropback_and_rush(pbp)
    faced = pbp[dropback]
    if len(faced) == 0:
        return {}
    out: dict[str, dict[str, float]] = {}
    sacks = pd.to_numeric(faced["sack"], errors="coerce").fillna(0)
    for tm, plays in faced.groupby("defteam"):
        if not tm or len(plays) < _MIN_PHASE_PLAYS:
            continue
        out[str(tm)] = {"sack_rate": float(sacks.loc[plays.index].mean())}
    return out


def phase_adjusted_metrics(pbp: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Opponent-adjusted EPA and success rate by phase.

    Keys match the H2H unit-edge catalog (``adj_off_pass_epa_per_play`` and
    the rush / early / late / rz twins). ``late`` is 3rd and 4th down.
    ``rz`` is inside the opponent 20.
    """
    if pbp is None or len(pbp) == 0:
        return {}
    slices: dict[str, pd.DataFrame] = {}
    if "play_type" in pbp.columns:
        slices["pass"] = pbp[pbp["play_type"] == "pass"]
        slices["rush"] = pbp[pbp["play_type"] == "run"]
    if "down" in pbp.columns:
        down = pd.to_numeric(pbp["down"], errors="coerce")
        slices["early"] = pbp[down.isin([1, 2])]
        slices["late"] = pbp[down.isin([3, 4])]
    if "yardline_100" in pbp.columns:
        yard = pd.to_numeric(pbp["yardline_100"], errors="coerce")
        slices["rz"] = pbp[yard <= 20]

    lam = _ridge_lambda()
    out: dict[str, dict[str, float]] = {}
    for name, frame in slices.items():
        rows = game_level_rows(frame)
        if rows.empty or len(rows) < 16:
            continue
        if rows["epa"].notna().sum() < 16 or rows["success"].notna().sum() < 16:
            continue
        off_epa, def_epa = ridge_adjust(rows, "epa", lam)
        off_sr, def_sr = ridge_adjust(rows, "success", lam)
        for tm in set(off_epa) | set(def_epa) | set(off_sr) | set(def_sr):
            row = out.setdefault(tm, {})
            row[f"adj_off_{name}_epa_per_play"] = off_epa.get(tm, 0.0)
            row[f"adj_def_{name}_epa_per_play"] = def_epa.get(tm, 0.0)
            row[f"adj_off_{name}_success_rate"] = off_sr.get(tm, 0.0)
            row[f"adj_def_{name}_success_rate"] = def_sr.get(tm, 0.0)
    return out
