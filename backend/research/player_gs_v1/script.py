"""Drive simulation with a play-level pass call on every snap.

The drive loop is the frozen simulator. Pass calls are drawn inside it from
the score, the clock, a sampled down, and one game-level PROE shock per team.
"""

from __future__ import annotations

import numpy as np

from research.nfl_drive_sim import sim_config as cfg
from research.nfl_drive_sim.simulate import (
    EOH,
    KICKOFF_OUTCOMES,
    SAFETY,
    TD,
    TURNOVER,
    _draw,
    _next_yard,
    _outcomes,
    _pace,
    _points,
    situation_array,
)

from .fit import LATE4_SECONDS, LATE_LEAD_PASS_CAP, LATE_PASS_FLOOR, SCORE_CLIP, TRAIL_MARGIN, TWO_MINUTE_SECONDS


def _sigmoid(eta: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-np.clip(eta, -20.0, 20.0)))


def _pass_count(
    rng: np.random.Generator,
    plays: np.ndarray,
    diff: np.ndarray,
    half_left: np.ndarray,
    proe: np.ndarray,
    coef: dict[str, float],
    down_table: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Integer pass calls and late-leading run calls for one drive step."""
    max_plays = int(cfg.MAX_PLAYS_PER_DRIVE)
    counted = np.clip(np.rint(plays).astype(int), 0, max_plays)
    n = len(counted)
    slots = np.arange(max_plays)
    active = slots[None, :] < counted[:, None]
    draw_down = rng.random((n, max_plays))
    cdf = np.cumsum(down_table, axis=1)
    # down_table is (14, 4). Play slot picks the row.
    slot_cdf = cdf[np.clip(slots, 0, 13)]
    down = (draw_down[:, :, None] > slot_cdf[None, :, :]).sum(axis=2) + 1
    sec_each = np.divide(np.maximum(half_left, 0.0), np.maximum(counted, 1))
    clock = half_left[:, None] - slots[None, :] * sec_each[:, None]
    score = np.clip(diff, -SCORE_CLIP, SCORE_CLIP)
    eta = (
        coef["intercept"]
        + coef["score"] * score[:, None]
        + coef["two_min"] * (clock <= TWO_MINUTE_SECONDS)
        + coef["last4"] * ((clock <= LATE4_SECONDS) & (clock > TWO_MINUTE_SECONDS))
        + coef["down2"] * (down == 2)
        + coef["down3"] * (down == 3)
        + coef["down4"] * (down == 4)
        + proe[:, None]
    )
    prob = _sigmoid(eta)
    late = clock <= LATE4_SECONDS
    prob = np.where(late & (score[:, None] < TRAIL_MARGIN), np.maximum(prob, LATE_PASS_FLOOR), prob)
    prob = np.where(
        late & (score[:, None] > 8.0) & (clock <= TWO_MINUTE_SECONDS),
        np.minimum(prob, LATE_LEAD_PASS_CAP),
        prob,
    )
    called = (rng.random((n, max_plays)) < prob) & active
    runs = active & ~called
    late_lead = (diff > 3.0) & (half_left <= LATE4_SECONDS)
    late_runs = (runs & late_lead[:, None]).sum(axis=1)
    return called.sum(axis=1).astype(int), late_runs.astype(int)


def simulate_script(
    card: dict,
    n: int,
    rng: np.random.Generator,
    coef: dict[str, float],
    down_table: list[list[float]],
    home_proe: float,
    away_proe: float,
    proe_sd: float,
) -> dict[str, np.ndarray]:
    """One game, ``n`` joint draws. Team pass volume varies with the script."""
    card = dict(card)
    down = np.asarray(down_table, dtype=float)
    down = down / down.sum(axis=1, keepdims=True)
    home_shock = rng.normal(home_proe, proe_sd, n)
    away_shock = rng.normal(away_proe, proe_sd, n)
    home_pts = np.zeros(n)
    away_pts = np.zeros(n)
    home_plays = np.zeros(n, dtype=int)
    away_plays = np.zeros(n, dtype=int)
    home_pass = np.zeros(n, dtype=int)
    away_pass = np.zeros(n, dtype=int)
    home_late_runs = np.zeros(n, dtype=int)
    away_late_runs = np.zeros(n, dtype=int)
    home_td = np.zeros(n, dtype=int)
    away_td = np.zeros(n, dtype=int)
    home_to = np.zeros(n, dtype=int)
    away_to = np.zeros(n, dtype=int)
    home_trail_db = np.zeros(n, dtype=int)
    away_trail_db = np.zeros(n, dtype=int)
    half_left = np.full(n, cfg.REGULATION_HALF_SECONDS)
    half_id = np.ones(n, dtype=int)
    if "receive_home" in card:
        receive_home0 = np.full(n, bool(card["receive_home"]))
    else:
        receive_home0 = rng.random(n) < 0.5
    offense_home = receive_home0.copy()
    starts_with_kick = np.ones(n, dtype=bool)
    yard = _draw(rng, card.get("banks", {}).get("KICKOFF", np.array([75.0])), n)
    home_timeouts = np.full(n, 3.0)
    away_timeouts = np.full(n, 3.0)
    shock_sd = float(card.get("clock", {}).get("sec_shock_sd") or 0.0) if card.get("clock") else 0.0
    if shock_sd > 0 and not card.get("oracle"):
        card["home_sec_shock"] = rng.normal(0.0, shock_sd, n)
        card["away_sec_shock"] = rng.normal(0.0, shock_sd, n)
    alive = np.ones(n, dtype=bool)
    ot_poss = np.zeros(n, dtype=int)
    ot_flag = np.zeros(n, dtype=bool)
    for _step in range(int(card.get("max_drives", cfg.MAX_DRIVES))):
        if not np.any(alive):
            break
        to_second = alive & (half_left <= 0) & (half_id == 1)
        if np.any(to_second):
            half_id = np.where(to_second, 2, half_id)
            half_left = np.where(to_second, cfg.REGULATION_HALF_SECONDS, half_left)
            offense_home = np.where(to_second, ~receive_home0, offense_home)
            yard = np.where(to_second, _draw(rng, card.get("banks", {}).get("KICKOFF", np.array([75.0])), n), yard)
            home_timeouts = np.where(to_second, 3.0, home_timeouts)
            away_timeouts = np.where(to_second, 3.0, away_timeouts)
            starts_with_kick = np.where(to_second, True, starts_with_kick)
        reg_done = alive & (half_left <= 0) & (half_id == 2)
        if np.any(reg_done):
            tied = reg_done & np.isclose(home_pts, away_pts)
            ot_flag = ot_flag | tied
            alive = (alive & ~reg_done) | tied
            half_id = np.where(tied, 3, half_id)
            half_left = np.where(tied, cfg.OT_SECONDS, half_left)
            coin = rng.random(n) < 0.5 if card.get("ot_receive_home") is None else np.full(n, bool(card["ot_receive_home"]))
            offense_home = np.where(tied, coin, offense_home)
            ot_poss = np.where(tied, 0, ot_poss)
            starts_with_kick = np.where(tied, True, starts_with_kick)
        ot_clock_out = alive & (half_left <= 0) & (half_id >= 3)
        if np.any(ot_clock_out):
            alive = alive & ~ot_clock_out
        active = alive & (half_left > 0)
        if not np.any(active):
            break
        diff = np.where(offense_home, home_pts - away_pts, away_pts - home_pts)
        state = situation_array(diff, half_left)
        outcome = _outcomes(
            card, n, rng, offense_home, yard, diff, half_left, home_timeouts, away_timeouts, active,
        )
        plays, sec, _scrimmage, outcome = _pace(
            card, offense_home, state, half_left, rng, n, outcome=outcome, kickoff=starts_with_kick,
        )
        proe = np.where(offense_home, home_shock, away_shock)
        pass_n, late_runs = _pass_count(rng, np.where(active, plays, 0.0), diff, half_left, proe, coef, down)
        play_n = np.clip(np.rint(np.where(active, plays, 0.0)).astype(int), 0, None)
        pass_n = np.minimum(pass_n, play_n)
        off_pts, def_pts = _points(card, outcome, n, rng)
        off_pts = np.where(active, off_pts, 0.0)
        def_pts = np.where(active, def_pts, 0.0)
        home_pts = home_pts + np.where(offense_home, off_pts, def_pts)
        away_pts = away_pts + np.where(offense_home, def_pts, off_pts)
        home_plays = home_plays + np.where(offense_home, play_n, 0)
        away_plays = away_plays + np.where(~offense_home, play_n, 0)
        home_pass = home_pass + np.where(offense_home, pass_n, 0)
        away_pass = away_pass + np.where(~offense_home, pass_n, 0)
        home_late_runs = home_late_runs + np.where(offense_home, late_runs, 0)
        away_late_runs = away_late_runs + np.where(~offense_home, late_runs, 0)
        td = active & (outcome == TD)
        turnover = active & (outcome == TURNOVER)
        trailing = diff < TRAIL_MARGIN
        home_td = home_td + np.where(offense_home & td, 1, 0)
        away_td = away_td + np.where(~offense_home & td, 1, 0)
        home_to = home_to + np.where(offense_home & turnover, 1, 0)
        away_to = away_to + np.where(~offense_home & turnover, 1, 0)
        home_trail_db = home_trail_db + np.where(offense_home & trailing, pass_n, 0)
        away_trail_db = away_trail_db + np.where(~offense_home & trailing, pass_n, 0)
        half_left = np.maximum(0.0, half_left - np.where(active, sec, 0.0))
        half_left = np.where(active & (outcome == EOH), 0.0, half_left)
        in_ot = (half_id >= 3) & active
        first_poss = in_ot & (ot_poss == 0)
        later_poss = in_ot & (ot_poss >= 1)
        first_ends = first_poss & ((outcome == TD) | (outcome == SAFETY) | (def_pts >= 6))
        broke_tie = ~np.isclose(home_pts, away_pts)
        later_ends = later_poss & ((off_pts + def_pts) > 0) & broke_tie
        alive = alive & ~first_ends & ~later_ends
        ot_poss = ot_poss + np.where(in_ot, 1, 0)
        yard = _next_yard(card, outcome, n, rng)
        starts_with_kick = np.where(active, np.isin(outcome, KICKOFF_OUTCOMES), starts_with_kick)
        offense_home = np.where(active, ~offense_home, offense_home)
    return {
        "home_points": home_pts,
        "away_points": away_pts,
        "margin": home_pts - away_pts,
        "total": home_pts + away_pts,
        "home_plays": home_plays,
        "away_plays": away_plays,
        "home_pass": home_pass,
        "away_pass": away_pass,
        "home_late_runs": home_late_runs,
        "away_late_runs": away_late_runs,
        "home_td": home_td,
        "away_td": away_td,
        "home_to": home_to,
        "away_to": away_to,
        "home_trail_db": home_trail_db,
        "away_trail_db": away_trail_db,
        "ot": ot_flag.astype(float),
    }


def _would_raise(box: dict[str, np.ndarray]) -> np.ndarray:
    """Draws whose touchdown or interception counts cannot be allocated.

    A passing touchdown or an interception with zero attempts cannot be
    placed. A passing touchdown with zero targets cannot be matched by a
    receiving touchdown. Any other draw is left alone.
    """
    attempts = np.asarray(box["attempts"], dtype=int)
    targets = np.asarray(box["targets"], dtype=int)
    pass_td = np.asarray(box["pass_td"], dtype=int)
    interceptions = np.asarray(box["interceptions"], dtype=int)
    carries = np.asarray(box["carries"], dtype=int)
    rush_td = np.asarray(box["rush_td"], dtype=int)
    no_attempt = ((pass_td + interceptions) > 0) & (attempts == 0)
    no_target = (pass_td > 0) & (targets == 0)
    no_carry = (rush_td > 0) & (carries == 0)
    return no_attempt | no_target | no_carry


def enforce_attempt_floor(box: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Repair only draws that would fail reconciliation. No random numbers.

    When attempts are zero and a passing touchdown or interception is
    present, add one attempt from a scramble, else a sack, else a designed
    run, else a kneel, else a new attempt. A passing touchdown with zero
    targets gets one target. A rushing touchdown with zero carries gets one
    designed carry. Any other draw is not copied and is not changed.
    ``fallback_fires`` is the number of draws that were changed.
    """
    fired = _would_raise(box)
    n_fired = int(np.sum(fired))
    if n_fired == 0:
        out = dict(box)
        out["fallback_fires"] = 0
        out["fallback_branch"] = np.full(len(np.asarray(box["attempts"])), "", dtype=object)
        return out
    attempts = np.asarray(box["attempts"], dtype=int).copy()
    sacks = np.asarray(box["sacks"], dtype=int).copy()
    scrambles = np.asarray(box["scrambles"], dtype=int).copy()
    targets = np.asarray(box["targets"], dtype=int).copy()
    designed = np.asarray(box["designed"], dtype=int).copy()
    kneels = np.asarray(box["kneels"], dtype=int).copy()
    pass_td = np.asarray(box["pass_td"], dtype=int)
    short = fired & (attempts == 0)
    from_scramble = short & (scrambles > 0)
    from_sack = short & ~from_scramble & (sacks > 0)
    from_designed = short & ~from_scramble & ~from_sack & (designed > 0)
    from_kneel = short & ~from_scramble & ~from_sack & ~from_designed & (kneels > 0)
    forced = short & ~from_scramble & ~from_sack & ~from_designed & ~from_kneel
    scrambles = scrambles - from_scramble.astype(int)
    sacks = sacks - from_sack.astype(int)
    designed = designed - from_designed.astype(int)
    kneels = kneels - from_kneel.astype(int)
    attempts = attempts + (from_scramble | from_sack | from_designed | from_kneel | forced).astype(int)
    need_target = fired & (pass_td > 0) & (targets == 0)
    targets = targets + need_target.astype(int)
    targets = np.minimum(targets, np.maximum(attempts, 0))
    rush_td = np.asarray(box["rush_td"], dtype=int)
    carries_now = designed + kneels + scrambles
    need_carry = fired & (rush_td > 0) & (carries_now == 0)
    designed = designed + need_carry.astype(int)
    labels = np.full(attempts.shape[0], "", dtype=object)
    for index in np.flatnonzero(fired):
        parts: list[str] = []
        if from_scramble[index]:
            parts.append("scramble")
        elif from_sack[index]:
            parts.append("sack")
        elif from_designed[index]:
            parts.append("designed")
        elif from_kneel[index]:
            parts.append("kneel")
        elif forced[index]:
            parts.append("forced")
        if need_target[index]:
            parts.append("target")
        if need_carry[index]:
            parts.append("carry")
        labels[index] = "+".join(parts)
    out = dict(box)
    out["attempts"] = attempts
    out["sacks"] = sacks
    out["scrambles"] = scrambles
    out["designed"] = designed
    out["kneels"] = kneels
    out["targets"] = targets
    out["carries"] = designed + kneels + scrambles
    out["fallback_fires"] = n_fired
    out["fallback_branch"] = labels
    return out


def team_box(side: dict[str, np.ndarray], params: dict, rng: np.random.Generator) -> dict[str, np.ndarray]:
    """Sacks, scrambles, attempts, carries, targets, and touchdowns for one team."""
    plays = side["plays"].astype(int)
    dropbacks = np.minimum(side["pass"].astype(int), plays)
    runs = plays - dropbacks
    sack_p = float(np.clip(params["sack_rate"], 0.0, 0.25))
    sacks = rng.binomial(dropbacks, sack_p)
    remaining = dropbacks - sacks
    scramble_p = float(np.clip(params["scramble_given_nosack"], 0.0, 0.5))
    scrambles = rng.binomial(remaining, scramble_p)
    attempts = remaining - scrambles
    late_runs = np.minimum(side["late_runs"].astype(int), runs)
    kneel_p = float(np.clip(params["kneel_rate"], 0.0, 0.95))
    kneels = rng.binomial(late_runs, kneel_p)
    designed = runs - kneels
    throwaway = float(np.clip(params["throwaway_rate"], 0.0, 0.25))
    targets = rng.binomial(attempts, 1.0 - throwaway)
    off_td = side["td"].astype(int)
    pass_share = np.divide(dropbacks, np.maximum(plays, 1))
    pass_td = rng.binomial(off_td, np.clip(pass_share, 0.05, 0.95))
    rush_td = off_td - pass_td
    int_p = float(np.clip(params["int_per_dropback"], 0.0, 0.15))
    interceptions = rng.binomial(dropbacks, int_p)
    trail = side["trail_db"].astype(int)
    return enforce_attempt_floor({
        "plays": plays,
        "dropbacks": dropbacks,
        "attempts": attempts,
        "sacks": sacks,
        "scrambles": scrambles,
        "kneels": kneels,
        "designed": designed,
        "carries": designed + kneels + scrambles,
        "targets": targets,
        "off_td": off_td,
        "pass_td": pass_td,
        "rush_td": rush_td,
        "interceptions": interceptions,
        "trail_frac": np.divide(trail, np.maximum(dropbacks, 1)),
    })
