"""Player shares, the quarterback-exit mixture, and exact team reconciliation."""

from __future__ import annotations

import numpy as np
import pandas as pd

from research.nfl_drive_sim.player_layer import largest_remainder

from .fit import INJURY_REASSIGN, QUESTIONABLE_SNAP

TOLERANCE = 1e-6
QUANTILES = (0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95)


def apply_injury(shares: np.ndarray, status: np.ndarray, positions: np.ndarray) -> np.ndarray:
    """Out and Doubtful go to zero. Questionable keeps a locked snap fraction.

    ``INJURY_REASSIGN`` of a removed share moves to the next charted player at
    the same position. The rest is spread across the remaining players.
    """
    out = np.array(shares, dtype=float, copy=True)
    status = np.asarray(status)
    positions = np.asarray(positions)
    removed = np.zeros(len(out))
    for index, label in enumerate(status):
        text = str(label).lower()
        if text in {"out", "doubtful"}:
            removed[index] = out[index]
            out[index] = 0.0
        elif text == "questionable":
            removed[index] = out[index] * (1.0 - QUESTIONABLE_SNAP)
            out[index] *= QUESTIONABLE_SNAP
    if float(removed.sum()) <= 0:
        return out
    for index, amount in enumerate(removed):
        if amount <= 0:
            continue
        same = np.where((positions == positions[index]) & (np.arange(len(out)) > index) & (out > 0))[0]
        target = int(same[0]) if len(same) else None
        moved = amount * INJURY_REASSIGN
        if target is not None:
            out[target] += moved
            leftover = amount - moved
        else:
            leftover = amount
        pool = np.where(out > 0)[0]
        if len(pool) and leftover > 0:
            out[pool] += leftover * out[pool] / out[pool].sum()
    total = float(out.sum())
    if total > 0:
        out = out / total
    return out


def _place(weights: np.ndarray, total: np.ndarray, cap: np.ndarray) -> np.ndarray:
    """Integers that sum to ``total`` and stay inside ``cap`` when that is feasible."""
    weights = np.clip(np.asarray(weights, dtype=float), 0.0, None)
    cap = np.maximum(np.asarray(cap, dtype=int), 0)
    total = np.minimum(np.asarray(total, dtype=int), cap.sum(axis=1))
    weights = np.where(cap > 0, weights, 0.0)
    empty = weights.sum(axis=1) <= 0
    weights[empty] = np.where(cap[empty] > 0, 1.0, 0.0)
    share = weights / np.maximum(weights.sum(axis=1, keepdims=True), 1e-12)
    raw = share * total[:, None]
    alloc = np.minimum(np.floor(raw).astype(int), cap)
    rows = np.arange(len(total))
    for _ in range(int(total.max()) + 1 if len(total) else 0):
        short = total - alloc.sum(axis=1)
        if int(short.max()) <= 0:
            break
        room = cap - alloc
        score = np.where(room > 0, raw - alloc + 1000.0, -1.0)
        pick = np.argmax(score, axis=1)
        can = (short > 0) & (room[rows, pick] > 0)
        if not np.any(can):
            break
        alloc[rows[can], pick[can]] += 1
    return alloc


def _dirichlet(rng: np.random.Generator, mean: np.ndarray, kappa: float, n: int) -> np.ndarray:
    alpha = np.clip(mean, 1e-6, None) * max(kappa, 0.5)
    gamma = rng.gamma(alpha, 1.0, size=(n, len(alpha)))
    return gamma / gamma.sum(axis=1, keepdims=True)


def _exit_fraction(rng: np.random.Generator, n: int, params: dict, has_backup: bool) -> np.ndarray:
    if not has_backup:
        return np.ones(n)
    exit = rng.random(n) < float(params["qb_exit_prob"])
    sit = exit & (rng.random(n) < float(params["qb_sit_given_exit"]))
    fraction = np.ones(n)
    fraction = np.where(
        exit & ~sit,
        rng.beta(float(params["qb_exit_beta_a"]), float(params["qb_exit_beta_b"]), n),
        fraction,
    )
    return np.where(sit, 0.0, fraction)


def _log_rate(base: np.ndarray, n: int, rng, team_sd: float, player_sd: float, shift: np.ndarray) -> np.ndarray:
    level = np.broadcast_to(np.clip(base, 1e-3, None), (n, len(base))).astype(float).copy()
    team = rng.normal(0.0, team_sd, size=n) if team_sd > 0 else np.zeros(n)
    player = rng.normal(0.0, player_sd, size=level.shape) if player_sd > 0 else 0.0
    return level * np.exp(team[:, None] + player + shift[:, None])


def _add_rate(base: np.ndarray, n: int, rng, sd: float, lo: float, hi: float) -> np.ndarray:
    level = np.broadcast_to(np.clip(base, lo, hi), (n, len(base))).astype(float).copy()
    if sd > 0:
        level = np.clip(level + rng.normal(0.0, sd, size=level.shape), lo, hi)
    return level


def allocate_players(
    box: dict[str, np.ndarray],
    roster: pd.DataFrame,
    params: dict,
    rng: np.random.Generator,
) -> dict[str, dict[str, np.ndarray]]:
    """Joint draws. Player sums equal the team box on every reconciled stat."""
    roster = roster.reset_index(drop=True)
    n = len(box["attempts"])
    if len(roster) == 0 or n == 0:
        raise RuntimeError("empty roster or empty draw")
    ids = roster["player_id"].astype(str).tolist()
    pos = roster["position"].astype(str).to_numpy()
    status = roster["status"].astype(str).to_numpy() if "status" in roster.columns else np.array(["active"] * len(roster))
    qb = np.where(pos == "QB")[0]
    if len(qb) == 0:
        raise RuntimeError("roster has no quarterback")
    order = np.argsort(roster["depth"].to_numpy(dtype=float)[qb])
    qb = qb[order]
    qb1, qb2 = int(qb[0]), (int(qb[1]) if len(qb) > 1 else None)
    fraction = _exit_fraction(rng, n, params, qb2 is not None)
    attempt_w = np.zeros((n, len(roster)))
    attempt_w[:, qb1] = fraction
    if qb2 is not None:
        attempt_w[:, qb2] = 1.0 - fraction
    attempts = largest_remainder(attempt_w, box["attempts"])
    scramble_w = np.zeros((n, len(roster)))
    scramble_w[:, qb1] = fraction
    if qb2 is not None:
        scramble_w[:, qb2] = 1.0 - fraction
    scrambles = largest_remainder(scramble_w, box["scrambles"])
    kneels = largest_remainder(scramble_w, box["kneels"])
    car_mean = apply_injury(roster["car_share"].to_numpy(dtype=float), status, pos)
    car_mean = np.where(np.isin(pos, ["RB", "QB"]), np.clip(car_mean, 0.0, None), 0.0)
    if car_mean.sum() <= 0:
        car_mean = np.where(pos == "RB", 1.0, 0.0)
        if car_mean.sum() <= 0:
            car_mean[qb1] = 1.0
    designed = largest_remainder(
        _dirichlet(rng, car_mean / car_mean.sum(), float(params["kappa_car"]), n),
        box["designed"],
    )
    carries = designed + scrambles + kneels
    tgt_mean = apply_injury(roster["tgt_share"].to_numpy(dtype=float), status, pos)
    tgt_mean = np.where(np.isin(pos, ["RB", "WR", "TE"]), np.clip(tgt_mean, 0.0, None), 0.0)
    if tgt_mean.sum() <= 0:
        skill = np.isin(pos, ["RB", "WR", "TE"])
        tgt_mean = np.where(skill, 1.0, 0.0)
    targets = largest_remainder(
        _dirichlet(rng, tgt_mean / tgt_mean.sum(), float(params["kappa_tgt"]), n),
        box["targets"],
    )
    shift = float(params["script_ypa_beta"]) * (box["trail_frac"] - float(params["script_trail_center"]))
    shift = shift + float(params["funnel_pass_gamma"]) * float(params.get("funnel_pass_z", 0.0))
    ypa = _log_rate(
        roster["ypa"].to_numpy(dtype=float), n, rng,
        float(params["team_log_sd"]), float(params["player_ypa_sd"]), shift,
    )
    ypt = _log_rate(
        roster["ypt"].to_numpy(dtype=float), n, rng,
        float(params["team_log_sd"]), float(params["player_ypt_sd"]), shift,
    )
    ypc = _log_rate(
        roster["ypc"].to_numpy(dtype=float), n, rng,
        0.0, float(params["ypc_sd"]), np.zeros(n),
    )
    comp = _add_rate(roster["comp"].to_numpy(dtype=float), n, rng, float(params["comp_sd"]), 0.05, 0.90)
    catch = _add_rate(roster["cr"].to_numpy(dtype=float), n, rng, float(params["catch_sd"]), 0.05, 0.95)
    att_sum = np.maximum(attempts.sum(axis=1), 1)
    team_comp_p = np.clip((attempts * comp).sum(axis=1) / att_sum, 0.05, 0.90)
    team_completions = rng.binomial(box["targets"], team_comp_p)
    completions = _place(attempts * comp, team_completions, attempts)
    receptions = _place(targets * catch, team_completions, targets)
    pass_yd = attempts * ypa
    team_pass_yd = pass_yd.sum(axis=1)
    rec_weight = targets * ypt
    rec_sum = rec_weight.sum(axis=1)
    scale = np.ones(n)
    np.divide(team_pass_yd, rec_sum, out=scale, where=rec_sum > 1e-8)
    rec_yd = rec_weight * scale[:, None]
    empty = rec_sum <= 1e-8
    if np.any(empty):
        rec_yd[empty] = 0.0
        rec_yd[empty, np.argmax(np.where(np.isin(pos, ["WR", "TE", "RB"]), 1.0, 0.0))] = team_pass_yd[empty]
    rush_yd = carries * ypc
    pass_td = largest_remainder(
        np.divide(attempts, np.maximum(attempts.sum(axis=1, keepdims=True), 1)),
        box["pass_td"],
    )
    rush_td = largest_remainder(
        np.divide(carries, np.maximum(carries.sum(axis=1, keepdims=True), 1)),
        box["rush_td"],
    )
    rec_td = largest_remainder(
        np.divide(targets, np.maximum(targets.sum(axis=1, keepdims=True), 1)),
        box["pass_td"],
    )
    interceptions = largest_remainder(
        np.divide(attempts, np.maximum(attempts.sum(axis=1, keepdims=True), 1)),
        box["interceptions"],
    )
    columns = {
        "attempts": attempts,
        "completions": completions,
        "passing_yards": pass_yd,
        "passing_tds": pass_td,
        "interceptions": interceptions,
        "carries": carries,
        "rushing_yards": rush_yd,
        "rushing_tds": rush_td,
        "targets": targets,
        "receptions": receptions,
        "receiving_yards": rec_yd,
        "receiving_tds": rec_td,
    }
    columns["fantasy_ppr"] = (
        columns["passing_yards"] / 25.0
        + columns["passing_tds"] * 4.0
        - columns["interceptions"] * 2.0
        + columns["rushing_yards"] / 10.0
        + columns["rushing_tds"] * 6.0
        + columns["receptions"]
        + columns["receiving_yards"] / 10.0
        + columns["receiving_tds"] * 6.0
    )
    packed: dict[str, dict[str, np.ndarray]] = {}
    for index, pid in enumerate(ids):
        packed[pid] = {name: values[:, index] for name, values in columns.items()}
    team = {name: values.sum(axis=1) for name, values in columns.items()}
    team["plays"] = box["plays"]
    team["attempts_from_box"] = box["attempts"]
    team["carries_from_box"] = box["carries"]
    team["targets_from_box"] = box["targets"]
    team["pass_td_from_box"] = box["pass_td"]
    team["rush_td_from_box"] = box["rush_td"]
    team["interceptions_from_box"] = box["interceptions"]
    packed["_team"] = team
    gap = reconciliation_gap(packed)
    if gap > TOLERANCE:
        raise RuntimeError(f"reconciliation failed: {gap}; {_gap_detail(packed)}")
    return packed


def _gap_detail(packed: dict[str, dict[str, np.ndarray]]) -> str:
    team = packed["_team"]
    ids = [pid for pid in packed if pid != "_team"]
    parts = []
    for stat, source in (
        ("attempts", "attempts_from_box"),
        ("carries", "carries_from_box"),
        ("targets", "targets_from_box"),
        ("passing_tds", "pass_td_from_box"),
        ("rushing_tds", "rush_td_from_box"),
        ("interceptions", "interceptions_from_box"),
    ):
        total = sum(packed[pid][stat] for pid in ids)
        delta = np.abs(total - team[source])
        if float(np.max(delta)) > TOLERANCE:
            index = int(np.argmax(delta))
            parts.append(f"{stat}[{index}]={float(total[index])} box={float(team[source][index])}")
    rec = sum(packed[pid]["receiving_tds"] for pid in ids)
    pas = sum(packed[pid]["passing_tds"] for pid in ids)
    delta = np.abs(rec.astype(float) - pas.astype(float))
    if float(np.max(delta)) > TOLERANCE:
        index = int(np.argmax(delta))
        parts.append(f"rec_td[{index}]={int(rec[index])} pass_td={int(pas[index])}")
    return " ".join(parts)


def reconciliation_gap(packed: dict[str, dict[str, np.ndarray]]) -> float:
    """Max absolute gap between player sums and the team box."""
    team = packed["_team"]
    ids = [pid for pid in packed if pid != "_team"]
    worst = 0.0
    checks = (
        ("attempts", "attempts_from_box"),
        ("carries", "carries_from_box"),
        ("targets", "targets_from_box"),
        ("passing_tds", "pass_td_from_box"),
        ("rushing_tds", "rush_td_from_box"),
        ("interceptions", "interceptions_from_box"),
    )
    for stat, source in checks:
        total = sum(packed[pid][stat] for pid in ids)
        worst = max(worst, float(np.max(np.abs(total - team[source]))))
    rec_yd = sum(packed[pid]["receiving_yards"] for pid in ids)
    pass_yd = sum(packed[pid]["passing_yards"] for pid in ids)
    worst = max(worst, float(np.max(np.abs(rec_yd - pass_yd))))
    rec = sum(packed[pid]["receptions"] for pid in ids)
    comp = sum(packed[pid]["completions"] for pid in ids)
    worst = max(worst, float(np.max(np.abs(rec.astype(float) - comp.astype(float)))))
    rec_td = sum(packed[pid]["receiving_tds"] for pid in ids)
    pass_td = sum(packed[pid]["passing_tds"] for pid in ids)
    worst = max(worst, float(np.max(np.abs(rec_td.astype(float) - pass_td.astype(float)))))
    return worst


def summarize(draws: dict[str, np.ndarray]) -> dict[str, float]:
    out: dict[str, float] = {}
    for stat, values in draws.items():
        sample = np.asarray(values, dtype=float)
        if not np.isfinite(sample).all():
            raise RuntimeError(f"non-finite draws for {stat}")
        out[f"{stat}_mean"] = float(sample.mean())
        quant = np.quantile(sample, QUANTILES)
        for level, value in zip(QUANTILES, quant, strict=True):
            out[f"{stat}_q{round(level * 100):02d}"] = float(value)
    return out
