"""2015-17 residual scales for the player layer.

Half-lives are not estimated here. The scales are sample standard
deviations of pre-week residuals on regular-season player-games in
2015, 2016, and 2017 with at least two prior games. Attempt noise is
fit on quarterbacks, carry noise on running backs, and target noise on
running backs, wide receivers, and tight ends. Efficiency noise uses
the same positions and requires at least five counted plays.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

FIT_SEASONS = (2015, 2016, 2017)
MIN_PRIOR = 2
MIN_COUNT = 5


def _prior_frame(panel: pd.DataFrame, post: pd.DataFrame) -> pd.DataFrame:
    """Align each game with the previous game's post-game state."""
    ordered = panel.sort_values(["player_id", "kickoff_et", "game_id"]).copy()
    ordered["_i"] = ordered.groupby("player_id", sort=False).cumcount()
    state = post.sort_values(["player_id", "kickoff_et"]).copy()
    state["_i"] = state.groupby("player_id", sort=False).cumcount()
    keep = [
        "player_id", "_i", "prior_games", "att_sh", "car_sh", "tgt_sh",
        "ypa", "ypc", "ypt", "comp", "cr",
    ]
    merged = ordered.merge(state[keep], on=["player_id", "_i"], how="left", suffixes=("", "_post"))
    prior_cols = ["prior_games", "att_sh", "car_sh", "tgt_sh", "ypa", "ypc", "ypt", "comp", "cr"]
    shifted = merged.groupby("player_id", sort=False)[prior_cols].shift(1)
    shifted.columns = [f"{name}_prior" for name in prior_cols]
    return pd.concat([merged.reset_index(drop=True), shifted.reset_index(drop=True)], axis=1)


def _sd(values: np.ndarray) -> float:
    sample = np.asarray(values, dtype=float)
    sample = sample[np.isfinite(sample)]
    if len(sample) < 2:
        raise RuntimeError("noise fit needs at least two residuals")
    return float(sample.std(ddof=1))


def fit_scales(panel: pd.DataFrame, post: pd.DataFrame) -> dict[str, float]:
    """Residual sample standard deviations. ``post`` is the post-game state."""
    seasons = set(panel["season"].astype(int))
    if not seasons <= set(FIT_SEASONS):
        raise RuntimeError(f"noise fit seasons {sorted(seasons)} are outside {FIT_SEASONS}")
    frame = _prior_frame(panel, post)
    frame = frame[frame["prior_games_prior"].ge(MIN_PRIOR)]
    regular = frame["season_type"].astype(str).eq("REG") if "season_type" in frame.columns else True
    frame = frame.loc[regular].copy()
    scales = {}
    groups = {
        "att_sh": (frame["position"].eq("QB"), "attempts", "team_attempts"),
        "car_sh": (frame["position"].eq("RB"), "carries", "team_carries"),
        "tgt_sh": (frame["position"].isin(["RB", "WR", "TE"]), "targets", "team_targets"),
    }
    for key, (mask, actual, team) in groups.items():
        part = frame.loc[mask]
        denom = part[team].to_numpy(dtype=float)
        share = np.divide(part[actual].to_numpy(dtype=float), denom, out=np.zeros(len(part)), where=denom > 0)
        scales[key] = _sd(share - part[f"{key}_prior"].to_numpy(dtype=float))
    rates = {
        "ypa": (frame["position"].eq("QB"), "passing_yards", "attempts", True),
        "ypc": (frame["position"].eq("RB"), "rushing_yards", "carries", True),
        "ypt": (frame["position"].isin(["RB", "WR", "TE"]), "receiving_yards", "targets", True),
        "comp": (frame["position"].eq("QB"), "completions", "attempts", False),
        "cr": (frame["position"].isin(["RB", "WR", "TE"]), "receptions", "targets", False),
    }
    for key, (mask, actual, count_name, log) in rates.items():
        part = frame.loc[mask]
        count = part[count_name].to_numpy(dtype=float)
        rate = np.divide(part[actual].to_numpy(dtype=float), count, out=np.zeros(len(part)), where=count > 0)
        prior = part[f"{key}_prior"].to_numpy(dtype=float)
        if log:
            ok = (count >= MIN_COUNT) & (rate > 0) & (prior > 0)
            gap = np.log(rate[ok]) - np.log(prior[ok])
        else:
            ok = count >= MIN_COUNT
            gap = rate[ok] - prior[ok]
        scales[key] = _sd(gap)
    return scales
