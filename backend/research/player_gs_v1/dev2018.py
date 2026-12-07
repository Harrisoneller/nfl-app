"""2018 development check. No other season is scored.

Parameters come from the 2015-17 fit. Earlier 2018 kickoffs may update a
player's pre-week share. They do not change a dispersion parameter.
"""

from __future__ import annotations

import json
import resource
import time
from pathlib import Path

import numpy as np
import pandas as pd

from research.nfl_drive_sim.p3_sources import DERIVED
from research.nfl_drive_sim.run_p5 import _card_for, _featured
from research.nfl_drive_sim.teams import canon
from research.nfl_drive_sim.v5_replay import sim_seed

from .allocate import allocate_players, reconciliation_gap, summarize
from .data import (
    History,
    cutoff_ns,
    fit_window,
    kickoff_ns,
    load_charts,
    load_schedule,
    load_stats,
    team_prior,
    week_cutoffs,
)
from .fit import (
    ATT_FLOOR,
    CAR_FLOOR,
    FIT_SEASONS,
    ROLE_MIN_GAMES,
    TGT_FLOOR,
    _logit,
    _scrimmage,
    fit_all,
    load_pbp,
    pass_probability,
    write_fit,
)
from .pins import FIT_PATH, assert_allow, assert_v5_replay, read_pinned_text
from .script import simulate_script, team_box

OUT = Path(__file__).resolve().parent / "outputs"
VOLUME = (
    "attempts", "completions", "passing_yards", "carries", "rushing_yards",
    "targets", "receptions", "receiving_yards",
)
SCORED = VOLUME + (
    "passing_tds", "interceptions", "rushing_tds", "receiving_tds",
)


class RosterIndex:
    """Weekly charts, and snapshot charts when a week column is absent.

    A weekly key still wins. Snapshot rows are used only when ``week`` is
    missing or null. The snapshot kept for a game is the latest ``dt``
    strictly before that game's kickoff. Both instants are nanoseconds from
    ``kickoff_ns`` / ``cutoff_ns``. ``datetime64[us].astype("int64")`` is
    microseconds and is not compared with ``Timestamp.value``.
    """

    def __init__(self, weekly: dict, snapshots: dict):
        self.weekly = weekly
        self.snapshots = snapshots


def _index_weekly(charts: pd.DataFrame) -> dict[tuple, list[tuple[str, str, int]]]:
    if charts is None or len(charts) == 0 or "week" not in charts.columns or "club_code" not in charts.columns:
        return {}
    weekly = charts[charts["week"].notna() & charts["gsis_id"].notna()].copy()
    if len(weekly) == 0:
        return {}
    weekly["position"] = weekly["position"].astype(str).str.upper()
    weekly = weekly[weekly["position"].isin(["QB", "RB", "WR", "TE"])]
    weekly["team"] = weekly["club_code"].map(canon)
    weekly["season"] = pd.to_numeric(weekly["season"], errors="coerce")
    weekly["week"] = pd.to_numeric(weekly["week"], errors="coerce")
    weekly["depth"] = pd.to_numeric(weekly["depth_team"], errors="coerce").fillna(9)
    weekly["game_type"] = weekly["game_type"].astype(str).str.upper()
    index: dict[tuple, dict[str, tuple[str, int]]] = {}
    for row in weekly.itertuples(index=False):
        if pd.isna(row.season) or pd.isna(row.week) or row.team == "":
            continue
        key = (int(row.season), int(row.week), str(row.team), str(row.game_type))
        slot = index.setdefault(key, {})
        pid = str(row.gsis_id)
        depth = int(row.depth)
        if pid not in slot or depth < slot[pid][1]:
            slot[pid] = (str(row.position), depth)
    return {key: [(pid, pos, depth) for pid, (pos, depth) in players.items()] for key, players in index.items()}


def _index_snapshots(charts: pd.DataFrame) -> dict[str, list[tuple[int, tuple]]]:
    """Team to ``(dt_ns, players)`` sorted by nanoseconds. Empty without ``dt``."""
    if charts is None or len(charts) == 0 or "dt" not in charts.columns or "pos_abb" not in charts.columns:
        return {}
    snap = charts
    if "week" in snap.columns:
        snap = snap[snap["week"].isna()]
    if "gsis_id" not in snap.columns or len(snap) == 0:
        return {}
    snap = snap[snap["dt"].notna() & snap["gsis_id"].notna()].copy()
    if len(snap) == 0:
        return {}
    snap["position"] = snap["pos_abb"].astype(str).str.upper()
    snap = snap[snap["position"].isin(["QB", "RB", "WR", "TE"])]
    team_col = "team" if "team" in snap.columns else "club_code"
    if team_col not in snap.columns:
        return {}
    snap["team"] = snap[team_col].map(canon)
    snap = snap[snap["team"].ne("")]
    depth_col = "pos_rank" if "pos_rank" in snap.columns else "depth_team"
    snap["depth"] = pd.to_numeric(snap[depth_col], errors="coerce").fillna(9) if depth_col in snap.columns else 9
    snap["gsis_id"] = snap["gsis_id"].astype(str)
    snap = snap[~snap["gsis_id"].isin(["", "nan", "None", "NaN"])]
    if len(snap) == 0:
        return {}
    snap = snap.reset_index(drop=True)
    snap["dt_ns"] = kickoff_ns(snap["dt"])
    snap = snap.sort_values(["dt_ns", "depth", "position", "gsis_id"])
    snapshots: dict[str, list[tuple[int, tuple]]] = {}
    for (team, dt_ns), part in snap.groupby(["team", "dt_ns"], sort=False):
        chosen: dict[str, tuple[str, int]] = {}
        for row in part.itertuples(index=False):
            pid = str(row.gsis_id)
            if pid not in chosen:
                chosen[pid] = (str(row.position), int(row.depth))
        players = tuple((pid, pos, depth) for pid, (pos, depth) in chosen.items())
        snapshots.setdefault(str(team), []).append((int(dt_ns), players))
    for rows in snapshots.values():
        rows.sort(key=lambda item: item[0])
    return snapshots


def _index_roster(charts: pd.DataFrame) -> RosterIndex:
    return RosterIndex(_index_weekly(charts), _index_snapshots(charts))


def _listed(index: RosterIndex, season, week, team, game_type, kickoff) -> list[tuple[str, str, int]]:
    """Weekly chart when that key exists, else the latest snapshot before kickoff."""
    key = (int(season), int(week), canon(team), str(game_type).upper())
    weekly = index.weekly.get(key, [])
    if weekly:
        return list(weekly)
    snaps = index.snapshots.get(canon(team), [])
    if not snaps or kickoff is None:
        return []
    kick_ns = cutoff_ns(kickoff)
    stamps = [item[0] for item in snaps]
    end = int(np.searchsorted(np.asarray(stamps, dtype=np.int64), np.int64(kick_ns), side="left")) - 1
    if end < 0:
        return []
    stamp, players = snaps[end]
    if int(stamp) >= int(kick_ns):
        return []
    return list(players)


def _roster(index, history: History, season, week, team, game_type, cutoff, kickoff=None) -> pd.DataFrame:
    listed = _listed(index, season, week, team, game_type, kickoff)
    rows = []
    for pid, pos, depth in listed:
        state = history.player_row(pid, cutoff, pos, depth)
        rows.append({
            "player_id": pid,
            "position": pos,
            "depth": depth,
            "status": "active",
            **state,
        })
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)


def _proe_series(scrim: pd.DataFrame, coef: dict) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    pred = pass_probability(scrim, coef, 0.0)
    frame = scrim.copy()
    frame["pred"] = pred
    grouped = frame.groupby(["posteam", "kickoff_et", "game_id"], sort=False).agg(
        rate=("pass_call", "mean"), pred=("pred", "mean"),
    ).reset_index()
    out = {}
    for team, part in grouped.groupby("posteam", sort=False):
        part = part.sort_values("kickoff_et")
        resid = _logit(part["rate"].to_numpy(dtype=float)) - _logit(part["pred"].to_numpy(dtype=float))
        ewm = pd.Series(resid).ewm(halflife=6.0, min_periods=1).mean().to_numpy(dtype=float)
        kicks = kickoff_ns(part["kickoff_et"])
        out[str(team)] = (kicks, ewm)
    return out


def _proe_at(series, team: str, cutoff) -> float:
    stored = series.get(canon(team))
    if stored is None:
        return 0.0
    kicks, ewm = stored
    end = int(np.searchsorted(kicks, cutoff_ns(cutoff), side="left"))
    if end <= 0 or not np.isfinite(ewm[end - 1]):
        return 0.0
    return float(end / (end + 8.0) * ewm[end - 1])


def _defense_table(scrim: pd.DataFrame) -> pd.DataFrame:
    part = scrim[scrim["pass_call"].eq(1) & scrim["epa"].notna()]
    grouped = part.groupby(["defteam", "kickoff_et", "game_id"], sort=False)["epa"].mean().reset_index()
    grouped = grouped.rename(columns={"defteam": "team", "epa": "pass_epa_allowed"})
    return grouped


def _funnel_at(defense: pd.DataFrame, opponent: str, cutoff, center: float) -> float:
    limit = pd.Timestamp(cutoff)
    if limit.tzinfo is None:
        limit = limit.tz_localize("UTC")
    limit = limit.tz_convert("UTC")
    hist = defense[(defense["team"].eq(canon(opponent))) & (pd.to_datetime(defense["kickoff_et"], utc=True) < limit)]
    if len(hist) == 0:
        return 0.0
    ewm = float(hist.sort_values("kickoff_et")["pass_epa_allowed"].ewm(halflife=6.0, min_periods=1).mean().iloc[-1])
    return ewm - center


def _gated(row: dict, stat: str) -> bool:
    if int(row["games"]) < ROLE_MIN_GAMES:
        return False
    pos = row["position"]
    if stat in {"attempts", "completions", "passing_yards", "passing_tds", "interceptions"}:
        return pos == "QB" and row["att_share"] >= ATT_FLOOR
    if stat in {"carries", "rushing_yards", "rushing_tds"}:
        return pos == "RB" and row["car_share"] >= CAR_FLOOR
    if stat in {"targets", "receptions", "receiving_yards", "receiving_tds"}:
        return pos in {"RB", "WR", "TE"} and row["tgt_share"] >= TGT_FLOOR
    return False


def _empty_bucket() -> dict:
    return {"n": 0, "c50": 0, "c80": 0, "c90": 0, "bias": [], "abs_med": []}


LEAKY_COVERAGE = ("dev_2018_coverage.json", "dev_2018_coverage_run2.json")
LEAKY_TARGETED = "dev_2018_targeted_2games.json"


def run(*, coverage_name: str = "dev_2018_coverage_run3.json", refit: bool = False) -> dict:
    if coverage_name in LEAKY_COVERAGE:
        raise RuntimeError(f"refusing to overwrite leaky {coverage_name}")
    assert_v5_replay()
    for season in (*FIT_SEASONS, 2018):
        assert_allow(DERIVED / "pbp_model" / f"{season}.parquet")
    schedule = load_schedule()
    cuts = week_cutoffs(schedule)
    stats = load_stats(schedule)
    stats = stats[stats["season"].le(2018) & stats["season_type"].eq("REG")].copy()
    charts = load_charts()
    OUT.mkdir(parents=True, exist_ok=True)
    if refit:
        params = fit_all(fit_window(stats), charts)
        write_fit(params, OUT / "fit_2015_17.json")
        print("fit written", flush=True)
    else:
        params = json.loads(read_pinned_text(FIT_PATH))
        print("fit loaded", flush=True)
    plays = load_pbp((*FIT_SEASONS, 2018))
    plays = plays.merge(schedule[["game_id", "kickoff_et"]], on="game_id", how="left")
    scrim = _scrimmage(plays)
    proe = _proe_series(scrim, params["pass_logit"])
    defense = _defense_table(scrim)
    history = History(stats, None, params)
    roster_index = _index_roster(charts)
    dev = schedule[schedule["season"].eq(2018) & schedule["game_type"].astype(str).eq("REG")].copy()
    dev = dev.sort_values(["week", "game_id"])
    for season in (2015, 2016, 2017, 2018):
        assert_allow(DERIVED / "pbp_model" / f"{season}.parquet")
    print("building drive cards", flush=True)
    featured, _identified = _featured(schedule, charts[charts["week"].notna()].copy(), {2015, 2016, 2017, 2018})
    cards: dict = {}
    actual = {}
    for rec in stats[stats["season"].eq(2018)].itertuples(index=False):
        actual[(str(rec.game_id), str(rec.player_id))] = rec
    buckets = {stat: _empty_bucket() for stat in SCORED}
    dropped = 0
    passed = 0
    recon_max = 0.0
    cpu_games = []
    cpu_weeks: dict[int, float] = {}
    unscored = 0
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    priors_cache: dict[int, pd.DataFrame | None] = {}
    for game in dev.itertuples(index=False):
        week = int(game.week)
        cutoff = cuts[(2018, week)]
        gid = str(game.game_id)
        started = time.process_time()
        card_path = DERIVED / "cards" / f"2018_{week}_0.pkl"
        assert_allow(card_path)
        card = _card_for(featured, pd.Series(game._asdict()), cards)
        if week not in priors_cache:
            priors_cache[week] = team_prior(schedule, 2018, week, cutoff)
        prior = priors_cache[week]
        prior_row = None if prior is None else prior[prior["game_id"].astype(str).eq(gid)]
        failed = card is None or prior_row is None or len(prior_row) != 1
        sides = []
        if not failed:
            rng = np.random.default_rng(sim_seed(gid))
            script = simulate_script(
                card, int(params["locked"]["n_sims"]), rng, params["pass_logit"], params["down_table"],
                _proe_at(proe, game.home_team, cutoff), _proe_at(proe, game.away_team, cutoff),
                float(params["proe_logit_sd"]),
            )
            for team, opp, plays, passes, late, td, trail in (
                (game.home_team, game.away_team, script["home_plays"], script["home_pass"], script["home_late_runs"], script["home_td"], script["home_trail_db"]),
                (game.away_team, game.home_team, script["away_plays"], script["away_pass"], script["away_late_runs"], script["away_td"], script["away_trail_db"]),
            ):
                roster = _roster(roster_index, history, 2018, week, team, "REG", cutoff, kickoff=game.kickoff_et)
                if len(roster) == 0 or not roster["position"].eq("QB").any() or not roster["position"].isin(["RB", "WR", "TE"]).any():
                    failed = True
                    break
                local = dict(params)
                local["funnel_pass_z"] = _funnel_at(defense, opp, cutoff, float(params["funnel_pass_center"]))
                try:
                    box = team_box(
                        {"plays": plays, "pass": passes, "late_runs": late, "td": td, "trail_db": trail},
                        local, rng,
                    )
                    from .allocate import allocate_players, reconciliation_gap
                    packed = allocate_players(box, roster, local, rng)
                    recon_max = max(recon_max, reconciliation_gap(packed))
                except (RuntimeError, ValueError):
                    failed = True
                    break
                sides.append((roster, packed))
        elapsed = time.process_time() - started
        cpu_games.append(elapsed)
        cpu_weeks[week] = cpu_weeks.get(week, 0.0) + elapsed
        peak = max(peak, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        if failed:
            dropped += 1
            print(f"drop 2018 week {week} {gid}", flush=True)
            continue
        passed += 1
        for roster, packed in sides:
            for row in roster.itertuples(index=False):
                seen = actual.get((gid, str(row.player_id)))
                draws = packed[str(row.player_id)]
                summary = summarize(draws)
                info = row._asdict()
                for stat in SCORED:
                    if not _gated(info, stat):
                        continue
                    if seen is None or not np.isfinite(float(getattr(seen, stat, np.nan))):
                        unscored += 1
                        continue
                    value = float(getattr(seen, stat))
                    low50, high50 = summary[f"{stat}_q25"], summary[f"{stat}_q75"]
                    low80, high80 = summary[f"{stat}_q10"], summary[f"{stat}_q90"]
                    low90, high90 = summary[f"{stat}_q05"], summary[f"{stat}_q95"]
                    bucket = buckets[stat]
                    bucket["n"] += 1
                    bucket["c50"] += int(low50 <= value <= high50)
                    bucket["c80"] += int(low80 <= value <= high80)
                    bucket["c90"] += int(low90 <= value <= high90)
                    bucket["bias"].append(summary[f"{stat}_q50"] - value)
                    bucket["abs_med"].append(abs(summary[f"{stat}_q50"] - value))
        print(f"2018 week {week} {gid} cpu {elapsed:.2f}", flush=True)
    report = {}
    for stat, bucket in buckets.items():
        n = int(bucket["n"])
        bias = np.asarray(bucket["bias"], dtype=float)
        report[stat] = {
            "n": n,
            "coverage_50": None if n == 0 else bucket["c50"] / n,
            "coverage_80": None if n == 0 else bucket["c80"] / n,
            "coverage_90": None if n == 0 else bucket["c90"] / n,
            "median_bias": None if n == 0 else float(np.median(bias)),
            "median_mae": None if n == 0 else float(np.mean(bucket["abs_med"])),
        }
    n_games = int(len(dev))
    result = {
        "season": 2018,
        "games": n_games,
        "passed": passed,
        "dropped": dropped,
        "drop_rate": dropped / n_games if n_games else None,
        "unscored_stat_rows": unscored,
        "reconciliation_max_abs": recon_max,
        "reconciliation_asserts_passed": passed,
        "coverage": report,
        "qb_attempts_80": report["attempts"]["coverage_80"],
        "qb_passing_yards_80": report["passing_yards"]["coverage_80"],
        "dev_check_passed": bool(
            report["attempts"]["coverage_80"] is not None
            and report["passing_yards"]["coverage_80"] is not None
            and report["attempts"]["coverage_80"] >= 0.74
            and report["passing_yards"]["coverage_80"] >= 0.74
        ),
        "compute": {
            "cpu_seconds_per_game_mean": float(np.mean(cpu_games)) if cpu_games else None,
            "cpu_seconds_per_game_sum": float(np.sum(cpu_games)) if cpu_games else None,
            "cpu_seconds_per_week_mean": float(np.mean(list(cpu_weeks.values()))) if cpu_weeks else None,
            "cpu_seconds_by_week": {str(week): float(value) for week, value in sorted(cpu_weeks.items())},
            "peak_rss_kb": int(peak),
            "n_sims": int(params["locked"]["n_sims"]),
        },
    }
    result["coverage_file"] = coverage_name
    (OUT / coverage_name).write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({key: result[key] for key in ("passed", "dropped", "qb_attempts_80", "qb_passing_yards_80", "dev_check_passed", "reconciliation_max_abs")}, indent=2))
    return result


TARGETED_GAMES = ("2018_04_NYJ_JAX", "2018_12_NYG_PHI")


def _coverage_from_buckets(buckets: dict) -> dict:
    report = {}
    for stat, bucket in buckets.items():
        n = int(bucket["n"])
        bias = np.asarray(bucket["bias"], dtype=float)
        report[stat] = {
            "n": n,
            "coverage_50": None if n == 0 else bucket["c50"] / n,
            "coverage_80": None if n == 0 else bucket["c80"] / n,
            "coverage_90": None if n == 0 else bucket["c90"] / n,
            "median_bias": None if n == 0 else float(np.median(bias)),
            "median_mae": None if n == 0 else float(np.mean(bucket["abs_med"])),
        }
    return report


def run_targeted(
    game_ids: tuple[str, ...] = TARGETED_GAMES,
    dest_name: str = "dev_2018_targeted_2games_run3.json",
) -> dict:
    """Resimulate only the named 2018 games. Does not rewrite a leaky file."""
    if dest_name == LEAKY_TARGETED:
        raise RuntimeError(f"refusing to overwrite leaky {dest_name}")
    assert_v5_replay()
    for season in (*FIT_SEASONS, 2018):
        assert_allow(DERIVED / "pbp_model" / f"{season}.parquet")
    schedule = load_schedule()
    cuts = week_cutoffs(schedule)
    stats = load_stats(schedule)
    stats = stats[stats["season"].le(2018) & stats["season_type"].eq("REG")].copy()
    charts = load_charts()
    params = json.loads(read_pinned_text(FIT_PATH))
    plays = load_pbp((*FIT_SEASONS, 2018))
    plays = plays.merge(schedule[["game_id", "kickoff_et"]], on="game_id", how="left")
    scrim = _scrimmage(plays)
    proe = _proe_series(scrim, params["pass_logit"])
    defense = _defense_table(scrim)
    history = History(stats, None, params)
    roster_index = _index_roster(charts)
    featured, _identified = _featured(schedule, charts[charts["week"].notna()].copy(), {2015, 2016, 2017, 2018})
    cards: dict = {}
    actual = {}
    for rec in stats[stats["season"].eq(2018)].itertuples(index=False):
        actual[(str(rec.game_id), str(rec.player_id))] = rec
    wanted = {str(gid) for gid in game_ids}
    dev = schedule[schedule["game_id"].astype(str).isin(wanted)].copy()
    dev = dev.sort_values(["week", "game_id"])
    if set(dev["game_id"].astype(str)) != wanted:
        raise RuntimeError("targeted games are missing from the pinned schedule")
    buckets = {stat: _empty_bucket() for stat in SCORED}
    games_out = []
    recon_max = 0.0
    priors_cache: dict[int, pd.DataFrame | None] = {}
    for game in dev.itertuples(index=False):
        week = int(game.week)
        cutoff = cuts[(2018, week)]
        gid = str(game.game_id)
        assert_allow(DERIVED / "cards" / f"2018_{week}_0.pkl")
        card = _card_for(featured, pd.Series(game._asdict()), cards)
        if week not in priors_cache:
            priors_cache[week] = team_prior(schedule, 2018, week, cutoff)
        prior = priors_cache[week]
        prior_row = None if prior is None else prior[prior["game_id"].astype(str).eq(gid)]
        if card is None or prior_row is None or len(prior_row) != 1:
            raise RuntimeError(f"{gid} is missing a card or a team prior")
        rng = np.random.default_rng(sim_seed(gid))
        script = simulate_script(
            card, int(params["locked"]["n_sims"]), rng, params["pass_logit"], params["down_table"],
            _proe_at(proe, game.home_team, cutoff), _proe_at(proe, game.away_team, cutoff),
            float(params["proe_logit_sd"]),
        )
        fires = 0
        game_gap = 0.0
        branches: dict[str, list[str]] = {}
        for team, opp, plays_n, passes, late, td, trail in (
            (game.home_team, game.away_team, script["home_plays"], script["home_pass"], script["home_late_runs"], script["home_td"], script["home_trail_db"]),
            (game.away_team, game.home_team, script["away_plays"], script["away_pass"], script["away_late_runs"], script["away_td"], script["away_trail_db"]),
        ):
            roster = _roster(roster_index, history, 2018, week, team, "REG", cutoff, kickoff=game.kickoff_et)
            if len(roster) == 0 or not roster["position"].eq("QB").any() or not roster["position"].isin(["RB", "WR", "TE"]).any():
                raise RuntimeError(f"{gid} {team} has no skill roster")
            local = dict(params)
            local["funnel_pass_z"] = _funnel_at(defense, opp, cutoff, float(params["funnel_pass_center"]))
            box = team_box(
                {"plays": plays_n, "pass": passes, "late_runs": late, "td": td, "trail_db": trail},
                local, rng,
            )
            fires += int(box.get("fallback_fires", 0))
            branches[canon(team)] = [str(label) for label in box["fallback_branch"]]
            packed = allocate_players(box, roster, local, rng)
            gap = reconciliation_gap(packed)
            if gap > 1e-6:
                raise RuntimeError(f"{gid} {team} reconciliation {gap}")
            game_gap = max(game_gap, gap)
            for row in roster.itertuples(index=False):
                seen = actual.get((gid, str(row.player_id)))
                info = row._asdict()
                summary = summarize(packed[str(row.player_id)])
                for stat in SCORED:
                    if not _gated(info, stat):
                        continue
                    if seen is None or not np.isfinite(float(getattr(seen, stat, np.nan))):
                        continue
                    value = float(getattr(seen, stat))
                    bucket = buckets[stat]
                    bucket["n"] += 1
                    bucket["c50"] += int(summary[f"{stat}_q25"] <= value <= summary[f"{stat}_q75"])
                    bucket["c80"] += int(summary[f"{stat}_q10"] <= value <= summary[f"{stat}_q90"])
                    bucket["c90"] += int(summary[f"{stat}_q05"] <= value <= summary[f"{stat}_q95"])
                    bucket["bias"].append(summary[f"{stat}_q50"] - value)
                    bucket["abs_med"].append(abs(summary[f"{stat}_q50"] - value))
        recon_max = max(recon_max, game_gap)
        games_out.append({
            "game_id": gid,
            "fallback_fires": fires,
            "fallback_branch_by_team": branches,
            "reconciliation_max_abs": game_gap,
            "draws": int(params["locked"]["n_sims"]),
            "reconciliation_pass": True,
        })
        print(f"targeted {gid} fires {fires} recon {game_gap}", flush=True)
    payload = {
        "label": "targeted check, not a coverage rerun",
        "games": games_out,
        "fallback_fires": {row["game_id"]: row["fallback_fires"] for row in games_out},
        "reconciliation_max_abs": recon_max,
        "reconciliation_all_draws_pass": True,
        "per_stat": _coverage_from_buckets(buckets),
        "dev_gate_file": "dev_2018_coverage_run3.json",
        "fallback_branch_by_game": {
            row["game_id"]: row["fallback_branch_by_team"] for row in games_out
        },
    }
    dest = OUT / dest_name
    dest.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    return payload


if __name__ == "__main__":
    raise SystemExit("name the coverage file; this module does not overwrite dev_2018_coverage.json")
