"""Walk-forward 2019-2025 scorer. Called only after the prereg hash matches.

Dispersion parameters stay at the locked 2015-17 fit. Shares, the PROE mean,
and the naive residual quantiles use kickoffs strictly before the week cutoff.
"""

from __future__ import annotations

import csv
import hashlib
import json
import time

import numpy as np
import pandas as pd

from app.services.player_opportunity_model import player_profiles, prepare_weekly, project, team_volume_ewm
from research.nfl_drive_sim.p3_sources import DERIVED
from research.nfl_drive_sim.run_p5 import _card_for, _featured
from research.nfl_drive_sim.v5_replay import (
    BOOTSTRAP_REPS,
    WEBB_PROBS,
    WEBB_VALUES,
    bootstrap_rng,
    sim_seed,
)

from .allocate import allocate_players, summarize
from .data import History, load_charts, load_schedule, load_stats, team_prior, week_cutoffs
from .dev2018 import (
    SCORED,
    _defense_table,
    _funnel_at,
    _gated,
    _index_roster,
    _proe_at,
    _proe_series,
    _roster,
)
from .fit import ATT_FLOOR, ROLE_MIN_GAMES

REPORT_STATS = SCORED + ("fantasy_ppr",)


def _fantasy_actual(seen) -> float:
    """PPR points from the box score. The draw summary uses the same weights."""
    return (
        float(getattr(seen, "passing_yards")) / 25.0
        + float(getattr(seen, "passing_tds")) * 4.0
        - float(getattr(seen, "interceptions")) * 2.0
        + float(getattr(seen, "rushing_yards")) / 10.0
        + float(getattr(seen, "rushing_tds")) * 6.0
        + float(getattr(seen, "receptions"))
        + float(getattr(seen, "receiving_yards")) / 10.0
        + float(getattr(seen, "receiving_tds")) * 6.0
    )


def _reported(info: dict, stat: str) -> bool:
    """Section 7.2 cells. Quarterback rushing uses the attempt-share gate."""
    if int(info["games"]) < ROLE_MIN_GAMES:
        return False
    if stat == "fantasy_ppr":
        return (
            (info["position"] == "QB" and info["att_share"] >= ATT_FLOOR)
            or _gated(info, "targets")
            or _gated(info, "carries")
        )
    if info["position"] == "QB" and stat in {"carries", "rushing_yards", "rushing_tds"}:
        return info["att_share"] >= ATT_FLOOR
    return _gated(info, stat)
from .fit import NAIVE_HALF_LIFE, NAIVE_MIN_GAMES, _scrimmage, load_pbp
from .pins import (
    ELIGIBLE_PARQUET_PATH,
    FIT_PATH,
    assert_allow,
    assert_pins,
    assert_v5_replay,
    read_parquet,
    read_pinned_text,
)
from .run_p7 import (
    NAIVE_STATS,
    OPP_STATS,
    QUANTILE_GRID,
    call_from_interval,
    coverage_block,
    crps_from_quantiles,
    ensemble_quantiles,
    holm_success,
    pit_midrank,
    pit_uniformity,
    primary_verdict,
    write_result,
)
from .run_p7 import OUT as P7_OUT
from .script import simulate_script, team_box

DROP_LIMIT = 0.02


def webb_draws(values: np.ndarray, clusters: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Same weights and centering as ``webb_mean_interval``. Returns the 999 means."""
    sample = np.asarray(values, dtype=float)
    labels = np.asarray(clusters)
    order: list = []
    for label in labels:
        if label not in order:
            order.append(label)
    center = float(sample.mean())
    shifted = sample - center
    boots = np.empty(BOOTSTRAP_REPS)
    for draw in range(BOOTSTRAP_REPS):
        weights = rng.choice(WEBB_VALUES, size=len(order), p=WEBB_PROBS)
        by_cluster = dict(zip(order, weights, strict=True))
        applied = np.array([by_cluster[label] for label in labels])
        boots[draw] = center + float(np.mean(shifted * applied))
    return boots


def _naive_frame(stats: pd.DataFrame) -> pd.DataFrame:
    frame = stats.sort_values(["player_id", "kickoff_et", "game_id"]).copy()
    frame["n_prior"] = frame.groupby("player_id", sort=False).cumcount()
    for stat in NAIVE_STATS:
        frame[f"{stat}_ewm"] = frame.groupby("player_id", sort=False)[stat].transform(
            lambda series: series.ewm(halflife=NAIVE_HALF_LIFE, min_periods=1).mean().shift(1),
        )
    return frame


def _residual_quantiles(history: pd.DataFrame) -> dict[tuple[str, str], np.ndarray]:
    table = {}
    usable = history[history["n_prior"] >= NAIVE_MIN_GAMES]
    for position, part in usable.groupby("position", sort=False):
        for stat in NAIVE_STATS:
            resid = part[stat].to_numpy(dtype=float) - part[f"{stat}_ewm"].to_numpy(dtype=float)
            resid = resid[np.isfinite(resid)]
            if len(resid) < 30:
                continue
            table[(str(position), stat)] = np.quantile(resid, QUANTILE_GRID)
    return table


def _opp_quantiles(profile, stat: str, volume: dict, imp: float, margin: float) -> dict[float, float] | None:
    if profile is None:
        return None
    projected = project(profile, stat, volume, imp_pts=imp, spread_team=margin)
    if projected is None:
        return None
    return {float(level): float(value) for level, value in projected["quantiles"].items()}


def run_score() -> dict:
    assert_pins()
    assert_v5_replay()
    params = json.loads(read_pinned_text(FIT_PATH))
    eligible = read_parquet(ELIGIBLE_PARQUET_PATH)
    schedule = load_schedule()
    cuts = week_cutoffs(schedule)
    stats = load_stats(schedule)
    stats = stats[stats["season_type"].eq("REG")].copy()
    charts = load_charts()
    seasons = set(range(2015, 2026))
    for season in seasons:
        assert_allow(DERIVED / "pbp_model" / f"{season}.parquet")
    plays = load_pbp(tuple(sorted(seasons)))
    plays = plays.merge(schedule[["game_id", "kickoff_et"]], on="game_id", how="left")
    scrim = _scrimmage(plays)
    proe = _proe_series(scrim, params["pass_logit"])
    defense = _defense_table(scrim)
    history = History(stats, None, params)
    roster_index = _index_roster(charts)
    featured, _identified = _featured(schedule, charts[charts["week"].notna()].copy(), seasons)
    cards: dict = {}
    naive = _naive_frame(stats)
    actual = {(str(rec.game_id), str(rec.player_id)): rec for rec in stats.itertuples(index=False)}
    d_a: list[float] = []
    d_b: list[float] = []
    clusters_a: list[str] = []
    clusters_b: list[str] = []
    pit_values: dict[tuple[str, str], list[float]] = {}
    reported_rows: list[dict] = []
    stat_rows: list[dict] = []
    player_rows: list[dict] = []
    started = time.process_time()
    wall_started = time.perf_counter()
    reasons = {
        "missing_prior": 0,
        "missing_card": 0,
        "simulation": 0,
        "no_roster": 0,
        "reconciliation": 0,
        "allocation": 0,
        "player_missing": 0,
        "non_finite_quantile": 0,
        "reconciliation_games": 0,
    }
    dropped = 0
    scored_a = 0
    scored_b = 0
    for (season, week), week_rows in eligible.groupby(["season", "week"], sort=True):
        cutoff = cuts[(int(season), int(week))]
        prior = team_prior(schedule, int(season), int(week), cutoff)
        kicks = pd.to_datetime(naive["kickoff_et"], utc=True)
        limit = pd.Timestamp(cutoff).tz_convert("UTC")
        residual_q = _residual_quantiles(naive.loc[kicks < limit])
        past_stats = stats[pd.to_datetime(stats["kickoff_et"], utc=True) < limit]
        prepared = prepare_weekly([past_stats])
        profiles = player_profiles(prepared, int(season))
        volumes = team_volume_ewm(prepared)
        prior_map = {} if prior is None else prior.set_index(prior["game_id"].astype(str))
        for game_id, players in week_rows.groupby("game_id", sort=False):
            gid = str(game_id)
            game = schedule[schedule["game_id"].astype(str).eq(gid)]
            if len(game) != 1 or gid not in prior_map.index:
                dropped += len(players)
                reasons["missing_prior"] += len(players)
                continue
            game = game.iloc[0]
            card_path = DERIVED / "cards" / f"{int(season)}_{int(week)}_0.pkl"
            try:
                assert_allow(card_path)
                card = _card_for(featured, game, cards)
            except (RuntimeError, FileNotFoundError, KeyError, ValueError):
                card = None
            if card is None:
                dropped += len(players)
                reasons["missing_card"] += len(players)
                continue
            rng = np.random.default_rng(sim_seed(gid))
            try:
                script = simulate_script(
                    card, int(params["locked"]["n_sims"]), rng, params["pass_logit"], params["down_table"],
                    _proe_at(proe, game.home_team, cutoff), _proe_at(proe, game.away_team, cutoff),
                    float(params["proe_logit_sd"]),
                )
            except (RuntimeError, ValueError):
                dropped += len(players)
                reasons["simulation"] += len(players)
                continue
            side_pack = {}
            fail_reason = None
            for team, opp, plays_n, passes, late, td, trail in (
                (game.home_team, game.away_team, script["home_plays"], script["home_pass"], script["home_late_runs"], script["home_td"], script["home_trail_db"]),
                (game.away_team, game.home_team, script["away_plays"], script["away_pass"], script["away_late_runs"], script["away_td"], script["away_trail_db"]),
            ):
                roster = _roster(
                    roster_index, history, int(season), int(week), team, "REG", cutoff, kickoff=game.kickoff_et,
                )
                if len(roster) == 0 or not roster["position"].eq("QB").any():
                    fail_reason = "no_roster"
                    break
                local = dict(params)
                local["funnel_pass_z"] = _funnel_at(defense, opp, cutoff, float(params["funnel_pass_center"]))
                try:
                    box = team_box(
                        {"plays": plays_n, "pass": passes, "late_runs": late, "td": td, "trail_db": trail},
                        local, rng,
                    )
                    side_pack[canon_team(team)] = (roster, allocate_players(box, roster, local, rng))
                except (RuntimeError, ValueError) as exc:
                    fail_reason = "reconciliation" if str(exc).startswith("reconciliation failed") else "allocation"
                    break
            if fail_reason:
                dropped += len(players)
                reasons[fail_reason] += len(players)
                if fail_reason == "reconciliation":
                    reasons["reconciliation_games"] += 1
                continue
            margin = float(prior_map.loc[gid, "v5_margin"])
            home_pts = float(prior_map.loc[gid, "v5_home_points"])
            away_pts = float(prior_map.loc[gid, "v5_away_points"])
            for player in players.itertuples(index=False):
                team = canon_team(player.team)
                if team not in side_pack or str(player.player_id) not in side_pack[team][1]:
                    dropped += 1
                    reasons["player_missing"] += 1
                    continue
                roster, packed = side_pack[team]
                info = roster[roster["player_id"].astype(str).eq(str(player.player_id))]
                if len(info) != 1:
                    dropped += 1
                    reasons["player_missing"] += 1
                    continue
                info = info.iloc[0].to_dict()
                summary = summarize(packed[str(player.player_id)])
                if not np.isfinite(np.fromiter(summary.values(), dtype=float)).all():
                    dropped += 1
                    reasons["non_finite_quantile"] += 1
                    continue
                seen = actual.get((gid, str(player.player_id)))
                if seen is None:
                    continue
                home = team == canon_team(game.home_team)
                imp = home_pts if home else away_pts
                signed = margin if home else -margin
                profile = profiles.get(str(player.player_id))
                volume = volumes.get(team, {})
                row_a = []
                row_b = []
                details = []
                for stat in REPORT_STATS:
                    if not _reported(info, stat):
                        continue
                    value = _fantasy_actual(seen) if stat == "fantasy_ppr" else float(getattr(seen, stat))
                    draws = packed[str(player.player_id)][stat]
                    if not np.isfinite(value):
                        continue
                    pit_values.setdefault((str(player.position), stat), []).append(pit_midrank(draws, value))
                    q50 = summary.get(f"{stat}_q50")
                    if all(f"{stat}_q{level}" in summary for level in ("05", "10", "25", "50", "75", "90", "95")):
                        reported_rows.append({
                            "stat": stat,
                            "position": str(player.position),
                            "actual": value,
                            "q05": summary[f"{stat}_q05"],
                            "q10": summary[f"{stat}_q10"],
                            "q25": summary[f"{stat}_q25"],
                            "q50": summary[f"{stat}_q50"],
                            "q75": summary[f"{stat}_q75"],
                            "q90": summary[f"{stat}_q90"],
                            "q95": summary[f"{stat}_q95"],
                        })
                    if stat == "fantasy_ppr" or not _gated(info, stat):
                        continue
                    scale = float(params["crps_scales"][stat])
                    new_q = ensemble_quantiles(draws)
                    new_crps = crps_from_quantiles(new_q, value)
                    d_row_a = None
                    opp_q50 = None
                    if stat in OPP_STATS:
                        opp_q = _opp_quantiles(profile, stat, volume, imp, signed)
                        if opp_q is None:
                            continue
                        d_row_a = (new_crps - crps_from_quantiles(opp_q, value)) / scale
                        row_a.append(d_row_a)
                        opp_q50 = float(opp_q[0.5])
                    ewm = history.stat_ewma(str(player.player_id), cutoff, stat, NAIVE_HALF_LIFE)
                    resid = residual_q.get((str(player.position), stat))
                    d_row_b = None
                    if ewm is None or resid is None:
                        if d_row_a is not None:
                            details.append(_detail(
                                season, week, gid, player, team, stat, value, q50, summary, opp_q50, d_row_a, None,
                            ))
                        continue
                    naive_q = {level: float(ewm + shift) for level, shift in zip(QUANTILE_GRID, resid, strict=True)}
                    if stat in NAIVE_STATS:
                        d_row_b = (new_crps - crps_from_quantiles(naive_q, value)) / scale
                        row_b.append(d_row_b)
                    if d_row_a is not None or d_row_b is not None:
                        details.append(_detail(
                            season, week, gid, player, team, stat, value, q50, summary, opp_q50, d_row_a, d_row_b,
                        ))
                label = f"{int(season)}-{int(week)}"
                stat_rows.extend(details)
                if row_a:
                    d_value = float(np.mean(row_a))
                    d_a.append(d_value)
                    clusters_a.append(label)
                    scored_a += 1
                    player_rows.append(_player_d(season, week, gid, player, team, "a", d_value, len(row_a)))
                if row_b:
                    d_value = float(np.mean(row_b))
                    d_b.append(d_value)
                    clusters_b.append(label)
                    scored_b += 1
                    player_rows.append(_player_d(season, week, gid, player, team, "b", d_value, len(row_b)))
            print(f"scored {gid}", flush=True)
    n_eligible = int(len(eligible))
    drop_rate = dropped / n_eligible if n_eligible else 1.0
    compute = {
        "cpu_seconds": float(time.process_time() - started),
        "wall_seconds": float(time.perf_counter() - wall_started),
    }
    _write_contrast_files(stat_rows, player_rows)
    if drop_rate > DROP_LIMIT or not d_b:
        payload = {
            "verdict": "VOID",
            "call_a": "VOID",
            "call_b": "VOID",
            "drop_rate": drop_rate,
            "n_dropped": int(dropped),
            "n_eligible": n_eligible,
            "n_scored_a": scored_a,
            "n_scored_b": scored_b,
            "reported": coverage_block(reported_rows),
            "g4_drop_reasons": reasons,
            "compute": compute,
        }
        write_result(payload)
        _write_sha_manifest()
        return payload
    rng = bootstrap_rng()
    boots_a = webb_draws(np.asarray(d_a), np.asarray(clusters_a), rng)
    boots_b = webb_draws(np.asarray(d_b), np.asarray(clusters_b), rng)
    mean_a, low_a, high_a = float(np.mean(d_a)), *np.quantile(boots_a, [0.05, 0.95])
    mean_b, low_b, high_b = float(np.mean(d_b)), *np.quantile(boots_b, [0.05, 0.95])
    call_a = call_from_interval(mean_a, float(low_a), float(high_a))
    call_b = call_from_interval(mean_b, float(low_b), float(high_b))
    p_a = (1.0 + float(np.sum(boots_a >= 0))) / (BOOTSTRAP_REPS + 1)
    p_b = (1.0 + float(np.sum(boots_b >= 0))) / (BOOTSTRAP_REPS + 1)
    holm = holm_success(p_a, mean_a, p_b, mean_b)
    verdict = primary_verdict(call_a, call_b, holm["b"])
    payload = {
        "verdict": verdict,
        "call_a": call_a,
        "call_b": call_b,
        "mean_d_a": mean_a,
        "mean_d_b": mean_b,
        "ci90_a": [float(low_a), float(high_a)],
        "ci90_b": [float(low_b), float(high_b)],
        "p_one_sided_a": p_a,
        "p_one_sided_b": p_b,
        "holm_success_b": bool(holm["b"]),
        "drop_rate": drop_rate,
        "n_dropped": int(dropped),
        "n_eligible": n_eligible,
        "n_scored_a": scored_a,
        "n_scored_b": scored_b,
        "bootstrap_reps": BOOTSTRAP_REPS,
        "seed": 20261115,
        "pit": {
            f"{position}|{stat}": pit_uniformity(np.asarray(values, dtype=float))
            for (position, stat), values in sorted(pit_values.items())
        },
        "reported": coverage_block(reported_rows),
        "g4_drop_reasons": reasons,
        "compute": compute,
    }
    write_result(payload)
    _write_sha_manifest()
    return payload


def _detail(season, week, gid, player, team, stat, value, q50, summary, opp_q50, d_row_a, d_row_b) -> dict:
    def cell(item):
        return "" if item is None else item

    return {
        "season": int(season),
        "week": int(week),
        "game_id": gid,
        "player_id": str(player.player_id),
        "position": str(player.position),
        "team": team,
        "stat": stat,
        "actual": value,
        "q10": cell(summary.get(f"{stat}_q10")),
        "q25": cell(summary.get(f"{stat}_q25")),
        "q50": cell(q50),
        "q75": cell(summary.get(f"{stat}_q75")),
        "q90": cell(summary.get(f"{stat}_q90")),
        "opp_q50": cell(opp_q50),
        "d_row_a": cell(d_row_a),
        "d_row_b": cell(d_row_b),
    }


def _player_d(season, week, gid, player, team, comparator, d_value, n_stats) -> dict:
    return {
        "season": int(season),
        "week": int(week),
        "game_id": gid,
        "player_id": str(player.player_id),
        "position": str(player.position),
        "team": team,
        "comparator": comparator,
        "d": d_value,
        "n_stats": int(n_stats),
    }


def _write_rows(path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) if rows else ["row"]
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _write_contrast_files(stat_rows: list[dict], player_rows: list[dict]) -> None:
    _write_rows(P7_OUT / "per_stat_row_d.csv", stat_rows)
    _write_rows(P7_OUT / "per_player_game_d.csv", player_rows)


def _file_sha(path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_sha_manifest() -> None:
    names = ("per_stat_row_d.csv", "per_player_game_d.csv", "results.json", "report.md")
    lines = [f"{_file_sha(P7_OUT / name)}  {name}\n" for name in names if (P7_OUT / name).is_file()]
    (P7_OUT / "sha256.txt").write_text("".join(lines))


def canon_team(team: object) -> str:
    from research.nfl_drive_sim.teams import canon
    return canon(team)
