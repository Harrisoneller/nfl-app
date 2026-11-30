"""Walk-forward replay of the player opportunity model.

Coefficients are refit on seasons strictly before the test season.
Profiles and team volume use weeks strictly before the test week.
The sim mean margin and the sim mean total fill the spread and implied
points slots. A closing line, an opener, and a market mean are not read.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

import app.services.player_opportunity_model as opp

from .market import assert_no_market_columns
from .teams import canon

VOLUME_KINDS = ("t_tgt", "t_car", "t_att")
QUANTILE_LEVELS = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)
SHARE_HALF = {"tgt_sh": 4.0, "car_sh": 2.0, "att_sh": 3.0}
TEAM_HALF = 6.0
STATS = (
    "targets", "receptions", "receiving_yards", "carries", "rushing_yards",
    "attempts", "completions", "passing_yards",
)


def sim_side(sim_margin_mean: float, sim_total_mean: float, home: bool) -> tuple[float, float]:
    """Side spread and implied points from the sim means. Home margin is home minus away."""
    margin = float(sim_margin_mean) if home else -float(sim_margin_mean)
    return margin, (float(sim_total_mean) + margin) / 2.0


def before_week(frame: pd.DataFrame, season: int, week: int) -> pd.DataFrame:
    """Rows in an earlier season, or an earlier week of the test season."""
    season_n = frame["season"].astype(int)
    week_n = frame["week"].astype(int)
    keep = (season_n < int(season)) | ((season_n == int(season)) & (week_n < int(week)))
    return frame.loc[keep].copy()


def before_season(frame: pd.DataFrame, season: int) -> pd.DataFrame:
    return frame.loc[frame["season"].astype(int) < int(season)].copy()


def _team_weeks(weekly: pd.DataFrame) -> pd.DataFrame:
    return (
        weekly.groupby(["team", "season", "week"], as_index=False)[list(VOLUME_KINDS)]
        .first()
        .sort_values(["team", "season", "week"])
    )


def fit_volume(weekly: pd.DataFrame, scores: pd.DataFrame) -> dict[str, dict[str, float]]:
    """OLS of team volume on pre-week volume, margin, and points. Actual scores only."""
    assert_no_market_columns(scores)
    weeks = _team_weeks(weekly)
    scored = weeks.merge(scores, on=["team", "season", "week"], how="inner")
    pieces = []
    for _team, part in scored.groupby("team", sort=False):
        part = part.sort_values(["season", "week"]).copy()
        for column in (*VOLUME_KINDS, "points", "margin"):
            part[f"{column}_e"] = part[column].ewm(halflife=TEAM_HALF, min_periods=1).mean().shift(1)
        pieces.append(part.dropna())
    train = pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame()
    fitted = {}
    for kind in VOLUME_KINDS:
        if len(train) < 4:
            fitted[kind] = {"const": 0.0, "ewm": 1.0, "spread_team": 0.0, "imp_pts": 0.0}
            continue
        design = np.column_stack([
            np.ones(len(train)),
            train[f"{kind}_e"].to_numpy(dtype=float),
            train["margin_e"].to_numpy(dtype=float),
            train["points_e"].to_numpy(dtype=float),
        ])
        beta = np.linalg.lstsq(design, train[kind].to_numpy(dtype=float), rcond=None)[0]
        fitted[kind] = {
            "const": float(beta[0]), "ewm": float(beta[1]),
            "spread_team": float(beta[2]), "imp_pts": float(beta[3]),
        }
    return fitted


def _pinball(hat: np.ndarray, actual: np.ndarray, tau: float) -> tuple[float, float]:
    design = np.column_stack([np.ones(len(hat)), hat])
    weight = np.ones(len(hat))
    beta = np.array([0.0, 1.0])
    for _ in range(25):
        scale = np.sqrt(weight)
        beta = np.linalg.lstsq(design * scale[:, None], actual * scale, rcond=None)[0]
        resid = actual - design @ beta
        weight = np.where(resid >= 0.0, tau, 1.0 - tau) / np.maximum(np.abs(resid), 1e-4)
    return float(beta[0]), float(beta[1])


def _prior_features(weekly: pd.DataFrame) -> pd.DataFrame:
    rates = (
        ("receptions", "targets", "cr"),
        ("receiving_yards", "targets", "ypt"),
        ("rushing_yards", "carries", "ypc"),
        ("completions", "attempts", "comp"),
        ("passing_yards", "attempts", "ypa"),
    )
    pieces = []
    for _pid, part in weekly.groupby("player_id", sort=False):
        part = part.sort_values(["season", "week"]).copy()
        for column, half in SHARE_HALF.items():
            part[f"{column}_e"] = part[column].ewm(halflife=half, min_periods=1).mean().shift(1)
        for numerator, denominator, name in rates:
            num = part[numerator].rolling(24, min_periods=1).sum().shift(1)
            den = part[denominator].rolling(24, min_periods=1).sum().shift(1)
            part[name] = np.divide(num, den, out=np.zeros(len(part)), where=den.to_numpy() > 0)
        pieces.append(part)
    return pd.concat(pieces, ignore_index=True) if pieces else weekly.iloc[0:0]


def _volume(volume: dict[str, dict[str, float]], kind: str, ewm, margin, points) -> np.ndarray:
    coef = volume[kind]
    raw = coef["const"] + coef["ewm"] * ewm + coef["spread_team"] * margin + coef["imp_pts"] * points
    return np.maximum(0.0, np.asarray(raw, dtype=float))


def _hat(stat: str, frame: pd.DataFrame, volume: dict[str, dict[str, float]]) -> np.ndarray:
    margin = frame["margin_e"].to_numpy(dtype=float)
    points = frame["points_e"].to_numpy(dtype=float)
    if stat in {"targets", "receptions", "receiving_yards"}:
        base = frame["tgt_sh_e"].to_numpy(dtype=float) * _volume(volume, "t_tgt", frame["t_tgt_e"], margin, points)
        if stat == "receptions":
            return base * frame["cr"].to_numpy(dtype=float)
        if stat == "receiving_yards":
            return base * frame["ypt"].to_numpy(dtype=float)
        return base
    if stat in {"carries", "rushing_yards"}:
        base = frame["car_sh_e"].to_numpy(dtype=float) * _volume(volume, "t_car", frame["t_car_e"], margin, points)
        return base * frame["ypc"].to_numpy(dtype=float) if stat == "rushing_yards" else base
    base = frame["att_sh_e"].to_numpy(dtype=float) * _volume(volume, "t_att", frame["t_att_e"], margin, points)
    if stat == "completions":
        return base * frame["comp"].to_numpy(dtype=float)
    if stat == "passing_yards":
        return base * frame["ypa"].to_numpy(dtype=float)
    return base


def fit_quantiles(weekly: pd.DataFrame, volume: dict[str, dict[str, float]], scores: pd.DataFrame) -> dict:
    """Pinball regression of actual on the structural hat. Seasons already filtered."""
    assert_no_market_columns(scores)
    weeks = _team_weeks(weekly)
    pieces = []
    for _team, part in weeks.groupby("team", sort=False):
        part = part.sort_values(["season", "week"]).copy()
        for kind in VOLUME_KINDS:
            part[f"{kind}_e"] = part[kind].ewm(halflife=TEAM_HALF, min_periods=1).mean().shift(1)
        pieces.append(part)
    team = pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame()
    team = team.merge(scores, on=["team", "season", "week"], how="left")
    team = team.sort_values(["team", "season", "week"])
    for column in ("points", "margin"):
        shifted = team.groupby("team", sort=False)[column].transform(
            lambda series: series.ewm(halflife=TEAM_HALF, min_periods=1).mean().shift(1)
        )
        team[f"{column}_e"] = shifted
    players = _prior_features(weekly)
    keep = ["team", "season", "week", "t_tgt_e", "t_car_e", "t_att_e", "margin_e", "points_e"]
    merged = players.merge(team[keep], on=["team", "season", "week"], how="left")
    merged = merged.dropna(subset=["tgt_sh_e", "t_tgt_e", "margin_e", "points_e"])
    fitted = {}
    for stat in STATS:
        hat = _hat(stat, merged, volume)
        actual = merged[stat].to_numpy(dtype=float)
        ok = np.isfinite(hat) & np.isfinite(actual)
        if int(ok.sum()) < 8:
            fitted[stat] = tuple((0.0, 1.0) for _ in QUANTILE_LEVELS)
            continue
        fitted[stat] = tuple(_pinball(hat[ok], actual[ok], tau) for tau in QUANTILE_LEVELS)
    return fitted


def coefficients_for_season(history: pd.DataFrame, scores: pd.DataFrame, season: int) -> tuple[dict, dict]:
    """Refit on seasons strictly before ``season``. The test season is excluded."""
    assert_no_market_columns(history)
    train = before_season(history, season)
    if len(train) == 0:
        raise RuntimeError(f"no seasons strictly before {season}")
    if set(train["season"].astype(int)) & {int(season)}:
        raise RuntimeError("test season leaked into the coefficient fit")
    weekly = opp.prepare_weekly([train])
    volume = fit_volume(weekly, scores)
    quantiles = fit_quantiles(weekly, volume, scores)
    return volume, quantiles


def replay_one(
    history: pd.DataFrame,
    scores: pd.DataFrame,
    *,
    season: int,
    week: int,
    player_id: str,
    stat: str,
    sim_margin_mean: float,
    sim_total_mean: float,
    home: bool,
    coefficients: tuple[dict, dict] | None = None,
) -> float | None:
    """One player-stat mean. Call order is fixed. Returns None outside the role gate."""
    assert_no_market_columns(history)
    assert_no_market_columns(scores)
    past = before_week(history, season, week)
    if len(past) and (past["season"].astype(int).eq(int(season)) & past["week"].astype(int).ge(int(week))).any():
        raise RuntimeError("the test week was passed to the profile")
    volume, quantiles = coefficients or coefficients_for_season(history, scores, season)
    weekly = opp.prepare_weekly([past])
    profiles = opp.player_profiles(weekly, int(season))
    team_ewm = opp.team_volume_ewm(weekly)
    profile = profiles.get(str(player_id))
    if profile is None:
        return None
    spread_team, imp_pts = sim_side(sim_margin_mean, sim_total_mean, home)
    saved_volume = opp.TEAM_VOLUME
    saved_quantiles = opp.QUANTILE_COEFS
    try:
        opp.TEAM_VOLUME = volume
        opp.QUANTILE_COEFS = quantiles
        projected = opp.project(
            profile, stat, team_ewm.get(str(profile["team"]), {}),
            imp_pts=imp_pts, spread_team=spread_team,
        )
    finally:
        opp.TEAM_VOLUME = saved_volume
        opp.QUANTILE_COEFS = saved_quantiles
    if projected is None:
        return None
    return float(opp.mean_from_quantiles(projected["quantiles"]))


def scores_from_schedule(schedule: pd.DataFrame) -> pd.DataFrame:
    """Actual points and margin for each team-week. Margin is that team's points minus the opponent."""
    rows = []
    for game in schedule.itertuples(index=False):
        if str(getattr(game, "game_type", "REG")) != "REG":
            continue
        home = canon(game.home_team)
        away = canon(game.away_team)
        home_points = float(game.home_score)
        away_points = float(game.away_score)
        rows.append({
            "team": home, "season": int(game.season), "week": int(game.week),
            "points": home_points, "margin": home_points - away_points,
        })
        rows.append({
            "team": away, "season": int(game.season), "week": int(game.week),
            "points": away_points, "margin": away_points - home_points,
        })
    return pd.DataFrame(rows)
