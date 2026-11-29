"""Dispersion and rate fits. Every fit uses regular-season 2015, 2016, and 2017 only.

Locked scalars are named in ``LOCKED``. They are not estimated.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from research.nfl_drive_sim.teams import canon

from .pins import PBP_SHA256, read_parquet
from .pins import DERIVED

FIT_SEASONS = (2015, 2016, 2017)
SHRINK_K = 8.0
SHARE_HALF_LIFE = {"targets": 4.0, "carries": 2.0, "attempts": 3.0}
TEAM_HALF_LIFE = 6.0
EFF_PRIOR = {"ypt": 50.0, "cr": 50.0, "ypc": 80.0, "ypa": 150.0, "comp": 100.0}
INJURY_REASSIGN = 0.675
QUESTIONABLE_SNAP = 0.90
SCORE_CLIP = 10.0
LATE4_SECONDS = 240.0
TWO_MINUTE_SECONDS = 120.0
TRAIL_MARGIN = -3.0
LEAD_MARGIN = 3.0
LATE_PASS_FLOOR = 0.92
LATE_LEAD_PASS_CAP = 0.15
N_SIMS = 10_000
NAIVE_HALF_LIFE = 4.0
NAIVE_MIN_GAMES = 2
ROLE_MIN_GAMES = 2
ATT_FLOOR = 0.40
CAR_FLOOR = 0.08
TGT_FLOOR = 0.04
K_GRID = (1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0, 12.0, 16.0)
PBP_COLUMNS = (
    "game_id", "season", "week", "season_type", "posteam", "defteam", "play_type",
    "pass", "rush", "sack", "qb_spike", "qb_kneel", "down", "score_differential",
    "half_seconds_remaining", "passer_player_id", "rusher_player_id", "interception",
    "epa", "fixed_drive", "qtr",
)

LOCKED = {
    "n_sims": N_SIMS,
    "shrink_k_games": SHRINK_K,
    "share_half_life": SHARE_HALF_LIFE,
    "team_half_life": TEAM_HALF_LIFE,
    "eff_prior_pseudo": EFF_PRIOR,
    "injury_reassign_fraction": INJURY_REASSIGN,
    "questionable_snap_multiplier": QUESTIONABLE_SNAP,
    "doubtful_equals_out": True,
    "score_clip_points": SCORE_CLIP,
    "late4_seconds": LATE4_SECONDS,
    "two_minute_seconds": TWO_MINUTE_SECONDS,
    "late_trailing_pass_floor": LATE_PASS_FLOOR,
    "late_leading_pass_cap": LATE_LEAD_PASS_CAP,
    "naive_ewma_half_life_games": NAIVE_HALF_LIFE,
    "naive_min_games": NAIVE_MIN_GAMES,
    "role_min_games": ROLE_MIN_GAMES,
    "attempt_share_floor": ATT_FLOOR,
    "carry_share_floor": CAR_FLOOR,
    "target_share_floor": TGT_FLOOR,
}


def _logit(p: np.ndarray) -> np.ndarray:
    clipped = np.clip(p, 1e-4, 1.0 - 1e-4)
    return np.log(clipped / (1.0 - clipped))


def _sigmoid(eta: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(eta, -20.0, 20.0)))


def load_pbp(seasons: tuple[int, ...]) -> pd.DataFrame:
    frames = []
    for season in seasons:
        if int(season) not in PBP_SHA256:
            raise RuntimeError(f"no pinned pbp for {season}")
        path = DERIVED / "pbp_model" / f"{int(season)}.parquet"
        frames.append(read_parquet(path, columns=list(PBP_COLUMNS)))
    plays = pd.concat(frames, ignore_index=True)
    plays["season"] = pd.to_numeric(plays["season"], errors="coerce").astype("Int64")
    plays["week"] = pd.to_numeric(plays["week"], errors="coerce").astype("Int64")
    plays["posteam"] = plays["posteam"].map(canon)
    plays["defteam"] = plays["defteam"].map(canon)
    return plays


def _scrimmage(plays: pd.DataFrame) -> pd.DataFrame:
    """Regular-season called plays, with sacks, scrambles, and kneels labeled.

    A scramble is a rush by a player who threw or was sacked for that team
    in that game. Designed quarterback runs are inside that label. Attempts
    are non-sack passes, so the box score still separates them.
    """
    reg = plays[plays["season_type"].astype(str).str.upper().eq("REG")].copy()
    reg = reg[reg["posteam"].ne("") & reg["posteam"].notna()].reset_index(drop=True)
    reg["sack_play"] = reg["sack"].fillna(0).eq(1).astype(int)
    reg["spike"] = reg["qb_spike"].fillna(0).eq(1)
    reg["kneel"] = (reg["play_type"].astype(str).eq("qb_kneel") | reg["qb_kneel"].fillna(0).eq(1)).astype(int)
    is_pass = reg["play_type"].astype(str).eq("pass")
    is_run = reg["play_type"].astype(str).eq("run")
    reg["attempt"] = (is_pass & reg["sack_play"].eq(0) & ~reg["spike"]).astype(int)
    passers = reg.loc[reg["attempt"].eq(1) | reg["sack_play"].eq(1), ["game_id", "posteam", "passer_player_id"]]
    passers = passers.dropna().drop_duplicates()
    keys = set(zip(passers["game_id"], passers["posteam"], passers["passer_player_id"], strict=True))
    reg["is_qb_rusher"] = [
        (game, team, rusher) in keys
        for game, team, rusher in zip(reg["game_id"], reg["posteam"], reg["rusher_player_id"], strict=True)
    ]
    reg["qb_rush"] = (is_run & reg["is_qb_rusher"] & reg["kneel"].eq(0)).astype(int)
    reg["skill_run"] = (is_run & ~reg["is_qb_rusher"] & reg["kneel"].eq(0)).astype(int)
    keep = (reg["attempt"] + reg["sack_play"] + reg["qb_rush"] + reg["skill_run"] + reg["kneel"]) > 0
    out = reg.loc[keep].copy()
    out["pass_call"] = ((out["attempt"] + out["sack_play"] + out["qb_rush"]) > 0).astype(int)
    out["down"] = pd.to_numeric(out["down"], errors="coerce").fillna(1).clip(1, 4).astype(int)
    out["score"] = pd.to_numeric(out["score_differential"], errors="coerce").fillna(0.0)
    out["half_seconds"] = pd.to_numeric(out["half_seconds_remaining"], errors="coerce").fillna(900.0)
    out["pidx"] = out.groupby(["game_id", "posteam", "fixed_drive"], sort=False).cumcount()
    return out


def fit_pass_logit(scrim: pd.DataFrame) -> dict[str, float]:
    """Newton binomial logit. Named procedure ``fit_pass_logit``."""
    score = np.clip(scrim["score"].to_numpy(dtype=float), -SCORE_CLIP, SCORE_CLIP)
    half = scrim["half_seconds"].to_numpy(dtype=float)
    down = scrim["down"].to_numpy(dtype=int)
    x = np.column_stack([
        np.ones(len(scrim)),
        score,
        (half <= TWO_MINUTE_SECONDS).astype(float),
        ((half <= LATE4_SECONDS) & (half > TWO_MINUTE_SECONDS)).astype(float),
        (down == 2).astype(float),
        (down == 3).astype(float),
        (down == 4).astype(float),
    ])
    y = scrim["pass_call"].to_numpy(dtype=float)
    coef = np.zeros(x.shape[1])
    penalty = 1e-4
    for _ in range(40):
        mu = _sigmoid(x @ coef)
        var = np.clip(mu * (1.0 - mu), 1e-4, None)
        grad = x.T @ (y - mu)
        grad[1:] -= penalty * coef[1:]
        hess = x.T @ (x * var[:, None])
        hess[1:, 1:] += penalty * np.eye(x.shape[1] - 1)
        step = np.linalg.solve(hess, grad)
        coef = coef + step
        if float(np.max(np.abs(step))) < 1e-8:
            break
    names = ("intercept", "score", "two_min", "last4", "down2", "down3", "down4")
    return {name: float(value) for name, value in zip(names, coef, strict=True)}


def fit_down_table(scrim: pd.DataFrame) -> list[list[float]]:
    """Empirical down mix by play index inside a drive. Named ``fit_down_table``."""
    table = []
    pidx = np.clip(scrim["pidx"].to_numpy(dtype=int), 0, 13)
    down = scrim["down"].to_numpy(dtype=int)
    for slot in range(14):
        part = down[pidx == slot]
        if len(part) == 0:
            table.append([0.45, 0.30, 0.20, 0.05])
            continue
        counts = np.bincount(part, minlength=5)[1:5].astype(float)
        table.append((counts / counts.sum()).tolist())
    return table


def _team_games(scrim: pd.DataFrame) -> pd.DataFrame:
    grouped = scrim.groupby(["season", "week", "game_id", "posteam"], sort=False)
    rows = grouped.agg(
        plays=("pass_call", "size"),
        pass_calls=("pass_call", "sum"),
        attempts=("attempt", "sum"),
        sacks=("sack_play", "sum"),
        qb_rushes=("qb_rush", "sum"),
        skill_runs=("skill_run", "sum"),
        kneels=("kneel", "sum"),
        interceptions=("interception", "sum"),
    ).reset_index()
    rows = rows.rename(columns={"posteam": "team"})
    late = scrim[(scrim["half_seconds"] <= LATE4_SECONDS) & (scrim["score"] > LEAD_MARGIN) & scrim["pass_call"].eq(0)]
    late_runs = late.groupby(["game_id", "posteam"], sort=False).size()
    rows = rows.merge(
        late_runs.rename("late_lead_runs"),
        left_on=["game_id", "team"], right_index=True, how="left",
    )
    rows["late_lead_runs"] = rows["late_lead_runs"].fillna(0).astype(int)
    trailed = scrim[scrim["pass_call"].eq(1)].copy()
    trailed["tr"] = (trailed["score"] < TRAIL_MARGIN).astype(float)
    trail_db = trailed.groupby(["game_id", "posteam"], sort=False)["tr"].mean()
    rows = rows.merge(
        trail_db.rename("trail_frac"),
        left_on=["game_id", "team"], right_index=True, how="left",
    )
    rows["trail_frac"] = rows["trail_frac"].fillna(0.0)
    return rows


def _epa_allowed(scrim: pd.DataFrame) -> pd.DataFrame:
    part = scrim[scrim["epa"].notna()].copy()
    part["epa"] = pd.to_numeric(part["epa"], errors="coerce")
    rows = []
    for (season, week, game_id, defense), group in part.groupby(
        ["season", "week", "game_id", "defteam"], sort=False,
    ):
        passed = group[group["pass_call"].eq(1)]
        rushed = group[group["pass_call"].eq(0)]
        rows.append({
            "season": int(season), "week": int(week), "game_id": str(game_id), "team": defense,
            "pass_epa_allowed": float(passed["epa"].mean()) if len(passed) else np.nan,
            "rush_epa_allowed": float(rushed["epa"].mean()) if len(rushed) else np.nan,
        })
    return pd.DataFrame(rows)


def _ewma_shift(values: np.ndarray, halflife: float) -> np.ndarray:
    series = pd.Series(values)
    filled = series.ewm(halflife=halflife, min_periods=1).mean().shift(1)
    return filled.to_numpy(dtype=float)


def fit_proe_sd(scrim: pd.DataFrame, coef: dict[str, float]) -> dict[str, float]:
    """Game-level logit innovation sd. Named procedure ``fit_proe_sd``."""
    pred = pass_probability(scrim, coef, proe=0.0)
    scrim = scrim.copy()
    scrim["pred"] = pred
    grouped = scrim.groupby(["season", "week", "game_id", "posteam"], sort=False)
    games = grouped.agg(rate=("pass_call", "mean"), pred=("pred", "mean"), n=("pass_call", "size")).reset_index()
    games = games[games["n"] >= 10].copy()
    games["resid"] = _logit(games["rate"].to_numpy(dtype=float)) - _logit(games["pred"].to_numpy(dtype=float))
    games = games.sort_values(["posteam", "season", "week", "game_id"])
    innov = []
    for _team, part in games.groupby("posteam", sort=False):
        prior = _ewma_shift(part["resid"].to_numpy(dtype=float), TEAM_HALF_LIFE)
        actual = part["resid"].to_numpy(dtype=float)
        ok = np.isfinite(prior)
        innov.append(actual[ok] - prior[ok])
    sample = np.concatenate(innov) if innov else np.array([])
    if len(sample) < 30:
        raise RuntimeError("PROE innovation sample is too small")
    return {"proe_logit_sd": float(sample.std(ddof=1)), "proe_innovation_n": int(len(sample))}


def pass_probability(scrim: pd.DataFrame, coef: dict[str, float], proe: float | np.ndarray) -> np.ndarray:
    score = np.clip(scrim["score"].to_numpy(dtype=float), -SCORE_CLIP, SCORE_CLIP)
    half = scrim["half_seconds"].to_numpy(dtype=float)
    down = scrim["down"].to_numpy(dtype=int)
    eta = (
        coef["intercept"]
        + coef["score"] * score
        + coef["two_min"] * (half <= TWO_MINUTE_SECONDS)
        + coef["last4"] * ((half <= LATE4_SECONDS) & (half > TWO_MINUTE_SECONDS))
        + coef["down2"] * (down == 2)
        + coef["down3"] * (down == 3)
        + coef["down4"] * (down == 4)
        + proe
    )
    prob = _sigmoid(eta)
    late = half <= LATE4_SECONDS
    prob = np.where(late & (score < TRAIL_MARGIN), np.maximum(prob, LATE_PASS_FLOOR), prob)
    prob = np.where(late & (score > 8.0) & (half <= TWO_MINUTE_SECONDS), np.minimum(prob, LATE_LEAD_PASS_CAP), prob)
    return prob


def _beta_moments(samples: np.ndarray) -> tuple[float, float]:
    sample = np.clip(np.asarray(samples, dtype=float), 1e-3, 1.0 - 1e-3)
    mean = float(sample.mean())
    var = float(sample.var(ddof=1))
    if var <= 1e-8 or mean <= 0 or mean >= 1:
        return 2.0, 2.0
    common = mean * (1.0 - mean) / var - 1.0
    if common <= 0.5:
        return 1.0, max(0.5, (1.0 - mean) / mean)
    return max(0.5, mean * common), max(0.5, (1.0 - mean) * common)


def fit_qb_exit(stats: pd.DataFrame, charts: pd.DataFrame) -> dict[str, float]:
    """Starter finish mixture. Named procedure ``fit_qb_exit``."""
    weekly = charts[charts["week"].notna() & charts["position"].astype(str).str.upper().eq("QB")].copy()
    weekly["team"] = weekly["club_code"].map(canon)
    weekly["depth"] = pd.to_numeric(weekly["depth_team"], errors="coerce")
    weekly["season"] = pd.to_numeric(weekly["season"], errors="coerce")
    weekly["week"] = pd.to_numeric(weekly["week"], errors="coerce")
    weekly = weekly[weekly["season"].isin(FIT_SEASONS) & weekly["depth"].eq(1)]
    weekly = weekly.sort_values("depth").drop_duplicates(["season", "week", "team"])
    qb = stats[stats["position"].eq("QB") & stats["season"].isin(FIT_SEASONS) & stats["season_type"].eq("REG")]
    team_att = qb.groupby(["season", "week", "team"], sort=False)["attempts"].sum().rename("team_attempts")
    starter = weekly.merge(qb, left_on=["season", "week", "team", "gsis_id"], right_on=["season", "week", "team", "player_id"], how="left")
    starter = starter.merge(team_att.reset_index(), on=["season", "week", "team"], how="left")
    starter["attempts"] = starter["attempts"].fillna(0.0)
    starter = starter[starter["team_attempts"].fillna(0) >= 10]
    share = starter["attempts"].to_numpy(dtype=float) / starter["team_attempts"].to_numpy(dtype=float)
    exit = share < 0.85
    sat = exit & (share <= 0.02)
    partial = share[exit & ~sat]
    alpha, beta = _beta_moments(partial if len(partial) else np.array([0.45, 0.55]))
    return {
        "qb_exit_prob": float(exit.mean()),
        "qb_sit_given_exit": float(sat.sum() / exit.sum()) if exit.sum() else 0.0,
        "qb_exit_beta_a": float(alpha),
        "qb_exit_beta_b": float(beta),
        "qb_exit_n": int(len(share)),
    }


def fit_slot_priors(stats: pd.DataFrame, charts: pd.DataFrame) -> dict[str, float]:
    """Mean share by position and depth rank. Named procedure ``fit_slot_priors``."""
    skill = stats[stats["position"].isin(["QB", "RB", "WR", "TE"]) & stats["season"].isin(FIT_SEASONS)]
    skill = skill[skill["season_type"].eq("REG")].copy()
    totals = skill.groupby(["season", "week", "team"], sort=False)[["attempts", "carries", "targets"]].sum()
    totals = totals.rename(columns={"attempts": "team_attempts", "carries": "team_carries", "targets": "team_targets"})
    skill = skill.merge(totals, on=["season", "week", "team"], how="left")
    weekly = charts[charts["week"].notna()].copy()
    weekly["position"] = weekly["position"].astype(str).str.upper()
    weekly = weekly[weekly["position"].isin(["QB", "RB", "WR", "TE"])]
    weekly["team"] = weekly["club_code"].map(canon)
    weekly["depth"] = pd.to_numeric(weekly["depth_team"], errors="coerce")
    weekly["season"] = pd.to_numeric(weekly["season"], errors="coerce")
    weekly["week"] = pd.to_numeric(weekly["week"], errors="coerce")
    weekly = weekly.dropna(subset=["depth", "gsis_id"])
    weekly = weekly.sort_values("depth").drop_duplicates(["season", "week", "team", "gsis_id"])
    merged = skill.merge(
        weekly[["season", "week", "team", "gsis_id", "depth"]],
        left_on=["season", "week", "team", "player_id"],
        right_on=["season", "week", "team", "gsis_id"],
        how="inner",
    )
    merged["depth_bin"] = np.minimum(merged["depth"].astype(int), 4)
    priors: dict[str, float] = {}
    for position, share_col, team_col in (
        ("QB", "attempts", "team_attempts"),
        ("RB", "carries", "team_carries"),
        ("WR", "targets", "team_targets"),
        ("TE", "targets", "team_targets"),
        ("RB", "targets", "team_targets"),
    ):
        part = merged[merged["position"].eq(position)]
        label = "car" if share_col == "carries" else ("att" if share_col == "attempts" else "tgt")
        if position == "RB" and share_col == "targets":
            label = "tgt"
        for depth, group in part.groupby("depth_bin"):
            denom = group[team_col].to_numpy(dtype=float)
            share = np.divide(group[share_col].to_numpy(dtype=float), denom, out=np.zeros(len(group)), where=denom > 0)
            priors[f"{position}.{label}.{int(depth)}"] = float(np.mean(share))
        denom = part[team_col].to_numpy(dtype=float)
        share = np.divide(part[share_col].to_numpy(dtype=float), denom, out=np.zeros(len(part)), where=denom > 0)
        priors[f"{position}.{label}.0"] = float(np.mean(share)) if len(share) else 0.0
    return priors


def _share_frame(stats: pd.DataFrame, priors: dict[str, float], charts: pd.DataFrame) -> pd.DataFrame:
    skill = stats[stats["position"].isin(["QB", "RB", "WR", "TE"]) & stats["season"].isin(FIT_SEASONS)]
    skill = skill[skill["season_type"].eq("REG")].copy()
    totals = skill.groupby(["game_id", "team"], sort=False)[["attempts", "carries", "targets"]].transform("sum")
    skill["team_attempts"] = totals["attempts"]
    skill["team_carries"] = totals["carries"]
    skill["team_targets"] = totals["targets"]
    skill["att_sh"] = np.divide(skill["attempts"], skill["team_attempts"].clip(lower=1))
    skill["car_sh"] = np.divide(skill["carries"], skill["team_carries"].clip(lower=1))
    skill["tgt_sh"] = np.divide(skill["targets"], skill["team_targets"].clip(lower=1))
    weekly = charts[charts["week"].notna()].copy()
    weekly["position"] = weekly["position"].astype(str).str.upper()
    weekly["team"] = weekly["club_code"].map(canon)
    weekly["depth"] = pd.to_numeric(weekly["depth_team"], errors="coerce")
    weekly["season"] = pd.to_numeric(weekly["season"], errors="coerce")
    weekly["week"] = pd.to_numeric(weekly["week"], errors="coerce")
    weekly = weekly.dropna(subset=["depth"]).sort_values("depth")
    weekly = weekly.drop_duplicates(["season", "week", "team", "gsis_id"])
    skill = skill.merge(
        weekly[["season", "week", "team", "gsis_id", "depth"]],
        left_on=["season", "week", "team", "player_id"],
        right_on=["season", "week", "team", "gsis_id"],
        how="left",
    )
    skill["depth_bin"] = np.minimum(skill["depth"].fillna(0).astype(int), 4)

    def _prior(row, kind: str) -> float:
        key = f"{row.position}.{kind}.{int(row.depth_bin)}"
        fallback = f"{row.position}.{kind}.0"
        return float(priors.get(key, priors.get(fallback, 0.0)))

    skill = skill.sort_values(["player_id", "kickoff_et", "game_id"])
    for kind, column, half in (
        ("att", "att_sh", SHARE_HALF_LIFE["attempts"]),
        ("car", "car_sh", SHARE_HALF_LIFE["carries"]),
        ("tgt", "tgt_sh", SHARE_HALF_LIFE["targets"]),
    ):
        skill[f"{kind}_prior_slot"] = [_prior(row, kind) for row in skill.itertuples(index=False)]
        skill[f"{kind}_ewm"] = skill.groupby("player_id", sort=False)[column].transform(
            lambda series, hl=half: series.ewm(halflife=hl, min_periods=1).mean().shift(1),
        )
        skill[f"{kind}_n"] = skill.groupby("player_id", sort=False).cumcount()
    return skill


def fit_share_k(frame: pd.DataFrame) -> dict[str, float]:
    """Grid-search shrinkage k on next-game share MSE. Named ``fit_share_k``."""
    out = {}
    specs = {
        "car": frame["position"].eq("RB") & frame["car_n"].ge(1),
        "tgt": frame["position"].isin(["RB", "WR", "TE"]) & frame["tgt_n"].ge(1),
    }
    for kind, mask in specs.items():
        part = frame.loc[mask]
        actual = part[f"{kind}_sh"].to_numpy(dtype=float)
        ewm = part[f"{kind}_ewm"].to_numpy(dtype=float)
        slot = part[f"{kind}_prior_slot"].to_numpy(dtype=float)
        n = part[f"{kind}_n"].to_numpy(dtype=float)
        best_k, best_mse = K_GRID[0], float("inf")
        for k in K_GRID:
            weight = n / (n + k)
            pred = weight * ewm + (1.0 - weight) * slot
            mse = float(np.mean((pred - actual) ** 2))
            if mse < best_mse:
                best_k, best_mse = k, mse
        out[f"share_k_{kind}"] = float(best_k)
        out[f"share_mse_{kind}"] = float(best_mse)
    out["share_k_att"] = float(SHARE_HALF_LIFE["attempts"])
    return out


def fit_share_concentration(frame: pd.DataFrame, k: dict[str, float]) -> dict[str, float]:
    """Dirichlet concentration from shrunk-share residuals. Named ``fit_share_concentration``."""
    out = {}
    specs = {
        "car": (frame["position"].eq("RB") & frame["car_n"].ge(2), "share_k_car"),
        "tgt": (frame["position"].isin(["RB", "WR", "TE"]) & frame["tgt_n"].ge(2), "share_k_tgt"),
    }
    for kind, (mask, key) in specs.items():
        part = frame.loc[mask]
        n = part[f"{kind}_n"].to_numpy(dtype=float)
        weight = n / (n + float(k[key]))
        pred = weight * part[f"{kind}_ewm"].to_numpy(dtype=float) + (1.0 - weight) * part[f"{kind}_prior_slot"].to_numpy(dtype=float)
        pred = np.clip(pred, 0.02, 0.98)
        resid = part[f"{kind}_sh"].to_numpy(dtype=float) - pred
        ratio = resid ** 2 / (pred * (1.0 - pred))
        kappa = 1.0 / float(np.mean(ratio)) - 1.0
        out[f"kappa_{kind}"] = float(np.clip(kappa, 0.5, 500.0))
    out["kappa_att"] = 1.0
    return out


def _efficiency_frame(stats: pd.DataFrame) -> pd.DataFrame:
    skill = stats[stats["position"].isin(["QB", "RB", "WR", "TE"]) & stats["season"].isin(FIT_SEASONS)]
    return skill[skill["season_type"].eq("REG")].copy()


def fit_efficiency(stats: pd.DataFrame, scrim: pd.DataFrame, games: pd.DataFrame) -> dict[str, float]:
    """Variance components, script slope, and funnel slope. Named ``fit_efficiency``."""
    skill = _efficiency_frame(stats)
    qb = skill[(skill["position"].eq("QB")) & (skill["attempts"] >= 5)].copy()
    qb["log_ypa"] = np.log(np.clip(qb["passing_yards"] / qb["attempts"], 0.5, None))
    league_ypa = float(np.exp(qb["log_ypa"].mean()))
    qb["resid"] = qb["log_ypa"] - np.log(league_ypa)
    ypa_sd = float(qb["resid"].std(ddof=1))
    rec = skill[(skill["position"].isin(["RB", "WR", "TE"])) & (skill["targets"] >= 3)].copy()
    rec["log_ypt"] = np.log(np.clip(rec["receiving_yards"] / rec["targets"].clip(lower=1), 0.5, None))
    league_ypt = float(np.exp(rec["log_ypt"].mean()))
    rec["resid"] = rec["log_ypt"] - np.log(league_ypt)
    team_rec = rec.groupby(["game_id", "team"], sort=False)["resid"].mean()
    qb_key = list(zip(qb["game_id"], qb["team"], strict=True))
    paired_qb = []
    paired_rec = []
    for key, resid in zip(qb_key, qb["resid"].to_numpy(dtype=float), strict=True):
        if key in team_rec.index:
            paired_qb.append(resid)
            paired_rec.append(float(team_rec.loc[key]))
    paired_qb = np.asarray(paired_qb)
    paired_rec = np.asarray(paired_rec)
    if len(paired_qb) < 30:
        corr = 0.3
    else:
        corr = float(np.corrcoef(paired_qb, paired_rec)[0, 1])
    corr = float(np.clip(0.0 if not np.isfinite(corr) else corr, 0.0, 0.95))
    rec_sd = float(rec["resid"].std(ddof=1))
    # The shared shock is a component of the quarterback residual, so its
    # variance cannot exceed the quarterback marginal variance.
    team_sd = float(ypa_sd * np.sqrt(corr))
    player_ypa_sd = float(ypa_sd * np.sqrt(1.0 - corr))
    player_ypt_sd = float(np.sqrt(max(rec_sd ** 2 - team_sd ** 2, 1e-8)))
    rb = skill[(skill["position"].eq("RB")) & (skill["carries"] >= 5)]
    ypc = np.log(np.clip(rb["rushing_yards"] / rb["carries"], 0.3, None))
    ypc_sd = float((ypc - ypc.mean()).std(ddof=1))
    comp = skill[(skill["position"].eq("QB")) & (skill["attempts"] >= 5)]
    comp_rate = comp["completions"] / comp["attempts"]
    comp_sd = float((comp_rate - comp_rate.mean()).std(ddof=1))
    catch = skill[(skill["position"].isin(["RB", "WR", "TE"])) & (skill["targets"] >= 3)]
    catch_rate = catch["receptions"] / catch["targets"]
    catch_sd = float((catch_rate - catch_rate.mean()).std(ddof=1))

    trail = games[["game_id", "team", "trail_frac"]].drop_duplicates()
    joined = qb.merge(trail, on=["game_id", "team"], how="inner")
    x = joined["trail_frac"].to_numpy(dtype=float)
    y = joined["resid"].to_numpy(dtype=float)
    center = float(np.nanmean(x))
    xc = x - center
    beta = float(np.dot(xc, y) / np.dot(xc, xc)) if np.dot(xc, xc) > 0 else 0.0

    defense = _epa_allowed(scrim)
    defense = defense.sort_values(["team", "season", "week"])
    defense["pass_prior"] = defense.groupby("team", sort=False)["pass_epa_allowed"].transform(
        lambda series: series.ewm(halflife=TEAM_HALF_LIFE, min_periods=1).mean().shift(1),
    )
    opp = defense.rename(columns={"team": "defteam"})
    # Opponent on a play is the defense. Join the defense's pre-game EPA to the offense's game.
    off = joined.merge(
        opp[["game_id", "defteam", "pass_prior"]],
        left_on=["game_id", "team"],
        right_on=["game_id", "defteam"],
        how="left",
    )
    # The merge above matches the offense to a row where defteam equals the offense.
    # That is the offense's own allowed EPA, not the opponent's. Rebuild from the schedule side.
    return {
        "league_ypa": league_ypa,
        "league_ypt": league_ypt,
        "ypa_sd": ypa_sd,
        "ypt_sd": rec_sd,
        "team_log_sd": team_sd,
        "player_ypa_sd": player_ypa_sd,
        "player_ypt_sd": player_ypt_sd,
        "ypc_sd": ypc_sd,
        "comp_sd": comp_sd,
        "catch_sd": catch_sd,
        "script_ypa_beta": beta,
        "script_trail_center": center,
        "ypa_rec_corr": corr,
        "funnel_pass_gamma": _funnel_gamma(joined, defense),
        "funnel_pass_center": _funnel_center(defense),
    }


def _funnel_center(defense: pd.DataFrame) -> float:
    return float(defense["pass_epa_allowed"].mean())


def _funnel_gamma(joined: pd.DataFrame, defense: pd.DataFrame) -> float:
    """Slope of log YPA residual on the opponent's pre-game pass EPA allowed.

    The intercept is not used at prediction time. The covariate is centered,
    so a league-average defense does not move the mean.
    """
    prior = defense[["season", "week", "team", "pass_prior"]].dropna()
    # Opponent of the offense is not stored on ``joined``. Use the other side
    # of the same game: the defense row whose team is not the offense.
    sides = defense[["game_id", "team", "pass_prior"]].rename(columns={"team": "opp", "pass_prior": "opp_pass"})
    both = joined.merge(sides, on="game_id", how="left")
    both = both[both["team"] != both["opp"]]
    both = both.dropna(subset=["opp_pass", "resid"])
    if len(both) < 30:
        return 0.0
    x = both["opp_pass"].to_numpy(dtype=float)
    y = both["resid"].to_numpy(dtype=float)
    xc = x - float(np.mean(x))
    denom = float(np.dot(xc, xc))
    if denom <= 0:
        return 0.0
    return float(np.dot(xc, y) / denom)


def fit_rates(games: pd.DataFrame, stats: pd.DataFrame) -> dict[str, float]:
    """League sack, scramble, throwaway, kneel, and INT rates. Named ``fit_rates``."""
    dropbacks = (games["attempts"] + games["sacks"] + games["qb_rushes"]).to_numpy(dtype=float)
    ok = dropbacks > 0
    sack_rate = float(np.average(games.loc[ok, "sacks"] / dropbacks[ok], weights=dropbacks[ok]))
    scramble_rate = float(np.average(games.loc[ok, "qb_rushes"] / dropbacks[ok], weights=dropbacks[ok]))
    nosack = (games["attempts"] + games["qb_rushes"]).to_numpy(dtype=float)
    nosack_ok = nosack > 0
    scramble_given_nosack = float(
        np.average(games.loc[nosack_ok, "qb_rushes"] / nosack[nosack_ok], weights=nosack[nosack_ok]),
    )
    late = games["late_lead_runs"].to_numpy(dtype=float)
    kneel_rate = float(games["kneels"].sum() / late.sum()) if late.sum() else 0.2
    skill = stats[stats["season"].isin(FIT_SEASONS) & stats["season_type"].eq("REG")]
    team = skill.groupby(["game_id", "team"], sort=False)[["attempts", "targets"]].sum()
    team = team[team["attempts"] > 0]
    throwaway = float(np.clip(1.0 - team["targets"].sum() / team["attempts"].sum(), 0.0, 0.2))
    turnovers = games["interceptions"].sum()  # placeholder replaced below
    return {
        "sack_rate": sack_rate,
        "scramble_rate": scramble_rate,
        "scramble_given_nosack": scramble_given_nosack,
        "throwaway_rate": throwaway,
        "kneel_rate": float(np.clip(kneel_rate, 0.0, 0.95)),
        "interceptions_observed": float(turnovers),
    }


def fit_int_and_td(scrim: pd.DataFrame, stats: pd.DataFrame) -> dict[str, float]:
    """INT per dropback and the pass share of offensive TDs. Named ``fit_int_and_td``."""
    dropbacks = int(scrim["pass_call"].sum())
    interceptions = int(pd.to_numeric(scrim["interception"], errors="coerce").fillna(0).sum())
    skill = stats[stats["season"].isin(FIT_SEASONS) & stats["season_type"].eq("REG")]
    pass_td = float(skill["passing_tds"].sum())
    rush_td = float(skill["rushing_tds"].sum())
    rec_td = float(skill["receiving_tds"].sum())
    return {
        "int_per_dropback": interceptions / dropbacks if dropbacks else 0.025,
        "pass_td_share": pass_td / (pass_td + rush_td) if (pass_td + rush_td) else 0.65,
        "pass_td_total": pass_td,
        "rush_td_total": rush_td,
        "rec_td_total": rec_td,
    }


def fit_crps_scales(stats: pd.DataFrame) -> dict[str, float]:
    """Sample sd of actuals on role-gated 2015-17 rows. Named ``fit_crps_scales``.

    A player-game is in the scale sample when it has at least two prior
    regular-season games and clears the role floor. 2018 is not in the sample.
    """
    skill = stats[stats["position"].isin(["QB", "RB", "WR", "TE"]) & stats["season"].isin(FIT_SEASONS)]
    skill = skill[skill["season_type"].eq("REG")].copy()
    skill = skill.sort_values(["player_id", "kickoff_et"])
    skill["n_prior"] = skill.groupby("player_id", sort=False).cumcount()
    totals = skill.groupby(["game_id", "team"], sort=False)[["attempts", "carries", "targets"]].transform("sum")
    skill["att_sh"] = np.divide(skill["attempts"], totals["attempts"].clip(lower=1))
    skill["car_sh"] = np.divide(skill["carries"], totals["carries"].clip(lower=1))
    skill["tgt_sh"] = np.divide(skill["targets"], totals["targets"].clip(lower=1))
    skill["att_prior"] = skill.groupby("player_id", sort=False)["att_sh"].transform(
        lambda series: series.ewm(halflife=SHARE_HALF_LIFE["attempts"], min_periods=1).mean().shift(1),
    )
    skill["car_prior"] = skill.groupby("player_id", sort=False)["car_sh"].transform(
        lambda series: series.ewm(halflife=SHARE_HALF_LIFE["carries"], min_periods=1).mean().shift(1),
    )
    skill["tgt_prior"] = skill.groupby("player_id", sort=False)["tgt_sh"].transform(
        lambda series: series.ewm(halflife=SHARE_HALF_LIFE["targets"], min_periods=1).mean().shift(1),
    )
    gated = skill[skill["n_prior"] >= ROLE_MIN_GAMES]
    scales = {}
    specs = {
        "attempts": gated["position"].eq("QB") & gated["att_prior"].ge(ATT_FLOOR),
        "completions": gated["position"].eq("QB") & gated["att_prior"].ge(ATT_FLOOR),
        "passing_yards": gated["position"].eq("QB") & gated["att_prior"].ge(ATT_FLOOR),
        "passing_tds": gated["position"].eq("QB") & gated["att_prior"].ge(ATT_FLOOR),
        "interceptions": gated["position"].eq("QB") & gated["att_prior"].ge(ATT_FLOOR),
        "carries": gated["position"].eq("RB") & gated["car_prior"].ge(CAR_FLOOR),
        "rushing_yards": gated["position"].eq("RB") & gated["car_prior"].ge(CAR_FLOOR),
        "rushing_tds": gated["position"].eq("RB") & gated["car_prior"].ge(CAR_FLOOR),
        "targets": gated["position"].isin(["RB", "WR", "TE"]) & gated["tgt_prior"].ge(TGT_FLOOR),
        "receptions": gated["position"].isin(["RB", "WR", "TE"]) & gated["tgt_prior"].ge(TGT_FLOOR),
        "receiving_yards": gated["position"].isin(["RB", "WR", "TE"]) & gated["tgt_prior"].ge(TGT_FLOOR),
        "receiving_tds": gated["position"].isin(["RB", "WR", "TE"]) & gated["tgt_prior"].ge(TGT_FLOOR),
    }
    for stat, mask in specs.items():
        values = gated.loc[mask, stat].to_numpy(dtype=float)
        values = values[np.isfinite(values)]
        if len(values) < 30:
            raise RuntimeError(f"scale sample for {stat} is too small")
        scales[stat] = float(values.std(ddof=1))
        scales[f"{stat}_n"] = int(len(values))
    return scales


def fit_all(stats: pd.DataFrame, charts: pd.DataFrame) -> dict:
    """Run every named 2015-17 procedure and return one parameter dict."""
    seasons = set(stats["season"].astype(int).unique())
    if not seasons <= set(FIT_SEASONS):
        raise RuntimeError(f"fit_all refuses seasons {sorted(seasons)}")
    print("fitting pass model", flush=True)
    plays = load_pbp(FIT_SEASONS)
    scrim = _scrimmage(plays)
    print(f"scrimmage plays {len(scrim)}", flush=True)
    if not set(scrim["season"].astype(int).unique()) <= set(FIT_SEASONS):
        raise RuntimeError("scrimmage seasons left the fit window")
    coef = fit_pass_logit(scrim)
    down = fit_down_table(scrim)
    proe = fit_proe_sd(scrim, coef)
    games = _team_games(scrim)
    rates = fit_rates(games, stats)
    scoring = fit_int_and_td(scrim, stats)
    print("fitting exit and slots", flush=True)
    exit_mix = fit_qb_exit(stats, charts)
    priors = fit_slot_priors(stats, charts)
    shares = _share_frame(stats, priors, charts)
    k_hat = fit_share_k(shares)
    kappa = fit_share_concentration(shares, k_hat)
    efficiency = fit_efficiency(stats, scrim, games)
    scales = fit_crps_scales(stats)
    return {
        "fit_seasons": list(FIT_SEASONS),
        "locked": LOCKED,
        "procedures": {
            "fit_pass_logit": "Newton binomial logit on 2015-17 REG scrimmage plays",
            "fit_down_table": "empirical down mix by play index, 2015-17 REG",
            "fit_proe_sd": "sd of team-game logit pass-rate innovations after an 6-game EWMA, 2015-17",
            "fit_qb_exit": "depth-chart QB1 attempt share < 0.85, beta moments on partial games, 2015-17",
            "fit_slot_priors": "mean share by position and depth bin, 2015-17 REG",
            "fit_share_k": "grid MSE of shrunk next-game share, k in {1,2,3,4,6,8,10,12,16}",
            "fit_share_concentration": "Dirichlet kappa from shrunk-share second moments",
            "fit_efficiency": "log-rate variance split, script slope, opponent pass-EPA slope",
            "fit_rates": "attempt-weighted league sack, scramble, throwaway, and kneel rates",
            "fit_int_and_td": "INT per dropback and pass share of offensive touchdowns",
            "fit_crps_scales": "sample sd of role-gated actuals, 2015-17 REG",
        },
        "pass_logit": coef,
        "down_table": down,
        **proe,
        **rates,
        **scoring,
        **exit_mix,
        "slot_priors": priors,
        **k_hat,
        **kappa,
        **efficiency,
        "crps_scales": {key: value for key, value in scales.items() if not key.endswith("_n")},
        "crps_scale_n": {key: value for key, value in scales.items() if key.endswith("_n")},
    }


def write_fit(params: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(params, indent=2, sort_keys=True) + "\n")
