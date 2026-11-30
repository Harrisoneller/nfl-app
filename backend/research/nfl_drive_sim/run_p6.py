"""P6 runner.

It replays one player-stat through the opportunity model. It does not
score, it does not compute d, and it does not write P6_PREREG.md.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

from . import skill_roster
from .calendar import parse_wall_kickoff
from .models import crps_ensemble
from .opp_replay import coefficients_for_season
from .opp_replay import replay_one as _replay_one
from .player_layer import allocate_team
from .run_p3 import assign_quarterbacks
from .run_p5 import _reconcile, _roster, p6_roster
from .skill_roster import load_pinned_depth_charts
from .teams import canon
from .v5_replay import bootstrap_rng, sim_seed, webb_mean_interval

ROOT = Path(__file__).resolve().parent
PREREG = ROOT / "P6_PREREG.md"
P3_MANIFEST = ROOT / "outputs" / "p3" / "manifest.sha256"
PER_PLAYER_NAME = "per_player.csv"
REPORT_NAME = "report.md"
ELIGIBLE = ROOT / "outputs" / "p5" / "eligible_player_games.csv"
NOISE_CONFIG = ROOT / "player_layer_config.py"
PREREG_SHA256 = "b52770f09dca146cfa19b5f15b3f66cefa85af23be6112c607d596b49edcc77d"
ELIGIBLE_SHA256 = "9ba913512e13f41db49be7340520ff68d2683f5d6a6c98d3fdc76333c4f2d181"
ELIGIBLE_N = 44788
NOISE_SHA256 = "d535c987fe5f9cb1b3e2a2d5fbf2563bf490c4b310724896a11ff4c35acb21e6"
DEPTH_DIR_SHA256 = "abc6177dfc016689d59a6374dbe068f8347bde30634296cff46ae6e6a524835a"
SCHEDULE_PATH = ROOT / "outputs" / "totals" / "freezes" / "2026_w12_20261125T2000_update_sidecar" / "games.parquet"
SCHEDULE_SHA256 = "255e7c524e53d66ce8cf1cdfe0d5a2ec21d8241d2e4393e918b26012b8e8ba1b"
PLAYER_STAT_FILES = {
    "outputs/p5/player_stats.parquet": "f04616ea1afbe7c0a5d5e2708386dacfbf999f62af15b45a4dc3e8e8e93abae4",
    "outputs/p5/raw/player_stats.parquet": "4f05a9c5c6df6cc91647365c569c04707ce8c54b547b2ffdb7fe60647e0751df",
    "outputs/p5/raw/stats_player_week_2025.parquet": "2a461becaa9adb3c93a3074a3a31f1e960162a50163371a2d34e28393b5fff10",
    "outputs/p5/raw/stats_player_week_2026.parquet": "3568803029fcb57997e6e75a4779113b15269dbbd48a021d4efa3da9fcdd60b2",
}
DROP_RATE_LIMIT = 0.02
SCALES = {
    "attempts": 7.919426873056551,
    "completions": 5.333967488229941,
    "passing_yards": 66.09428612717566,
    "carries": 3.8045639106802724,
    "rushing_yards": 21.940320338089172,
    "targets": 1.9521408590205456,
    "receptions": 1.4665992517917101,
    "receiving_yards": 21.03790194146438,
}


class PinError(RuntimeError):
    """A pinned P6 input does not match the locked hash."""


def depth_charts() -> pd.DataFrame:
    """Pinned P6 depth charts. This does not read ``.cache`` or the network."""
    return load_pinned_depth_charts()


def roster(state, season, week, team, game_type, cutoff, fallback_qb=None, kickoff=None) -> pd.DataFrame:
    """P6 skill roster from the pinned charts only."""
    return p6_roster(state, season, week, team, game_type, cutoff, fallback_qb, kickoff)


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
    """The real replay arm. Arguments are sim means, not a line."""
    return _replay_one(
        history, scores,
        season=season, week=week, player_id=player_id, stat=stat,
        sim_margin_mean=sim_margin_mean, sim_total_mean=sim_total_mean, home=home,
        coefficients=coefficients,
    )


def prereg_is_locked(path: Path | None = None) -> bool:
    text = (path or PREREG).read_text()
    return any(line.strip() == "Status: locked" for line in text.splitlines())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(
    directory: Path,
    per_player: pd.DataFrame,
    report: str,
    p3_manifest: Path,
    prereg: Path,
) -> Path:
    """Write the named P6 outputs. A locked preregistration aborts before any write.

    The manifest starts with the locked P3 lines. Those lines are copied.
    The P3 manifest file is not opened for writing, and neither is the preregistration.
    """
    prereg_bytes = prereg.read_bytes()
    p3_bytes = p3_manifest.read_bytes()
    if prereg_is_locked(prereg):
        raise RuntimeError("P6_PREREG.md is locked")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    player_path = directory / PER_PLAYER_NAME
    report_path = directory / REPORT_NAME
    per_player.to_csv(player_path, index=False)
    report_path.write_text(report)
    locked = p3_bytes.decode()
    if not locked.endswith("\n"):
        locked += "\n"
    lines = [
        locked,
        f"{_sha(player_path)}  outputs/p6/{PER_PLAYER_NAME}\n",
        f"{_sha(report_path)}  outputs/p6/{REPORT_NAME}\n",
    ]
    manifest = directory / "manifest.sha256"
    manifest.write_text("".join(lines))
    if prereg.read_bytes() != prereg_bytes:
        raise RuntimeError("P6_PREREG.md was overwritten")
    if p3_manifest.read_bytes() != p3_bytes:
        raise RuntimeError("the P3 manifest was overwritten")
    return directory


def _rows(path: Path) -> int:
    with path.open() as handle:
        return max(sum(1 for _ in handle) - 1, 0)


def assert_pins(
    prereg: Path | None = None,
    eligible: Path | None = None,
    config: Path | None = None,
    depth_dir: Path | None = None,
) -> None:
    """Abort before any scoring when a pinned input hash does not match."""
    prereg_path = PREREG if prereg is None else Path(prereg)
    eligible_path = ELIGIBLE if eligible is None else Path(eligible)
    config_path = NOISE_CONFIG if config is None else Path(config)
    charts = skill_roster.PINNED_DEPTH_DIR if depth_dir is None else Path(depth_dir)
    if not prereg_path.is_file() or _sha(prereg_path) != PREREG_SHA256:
        raise PinError("P6_PREREG.md hash mismatch")
    if not eligible_path.is_file() or _sha(eligible_path) != ELIGIBLE_SHA256:
        raise PinError("eligible set hash mismatch")
    if _rows(eligible_path) != ELIGIBLE_N:
        raise PinError(f"eligible n {_rows(eligible_path)} != {ELIGIBLE_N}")
    if not config_path.is_file() or _sha(config_path) != NOISE_SHA256:
        raise PinError("noise scales hash mismatch")
    listing = charts / "SHA256SUMS"
    if not listing.is_file() or hashlib.sha256(listing.read_bytes()).hexdigest() != DEPTH_DIR_SHA256:
        raise PinError("depth dir hash mismatch")
    if not SCHEDULE_PATH.is_file() or _sha(SCHEDULE_PATH) != SCHEDULE_SHA256:
        raise PinError("schedule hash mismatch")
    for relative, digest in PLAYER_STAT_FILES.items():
        path = ROOT / relative
        if not path.is_file() or _sha(path) != digest:
            raise PinError(f"player stats hash mismatch: {relative}")


def _gated(row) -> list[str]:
    stats = []
    position = str(row.position)
    if position == "QB" and int(row.att_ok):
        stats.extend(("attempts", "completions", "passing_yards"))
    if position == "RB" and int(row.car_ok):
        stats.extend(("carries", "rushing_yards"))
    if position in {"RB", "WR", "TE"} and int(row.tgt_ok):
        stats.extend(("targets", "receptions", "receiving_yards"))
    return stats


def _covered(sample: np.ndarray, actual: float) -> dict[str, int]:
    low90, low80, low50, high50, high80, high90 = np.quantile(sample, [0.05, 0.10, 0.25, 0.75, 0.90, 0.95])
    return {
        "p50": int(low50 <= actual <= high50),
        "p80": int(low80 <= actual <= high80),
        "p90": int(low90 <= actual <= high90),
    }


def _call(mean: float | None, low: float | None, high: float | None, void: bool) -> str:
    if void:
        return "VOID"
    if mean is None or low is None or high is None:
        return "INCONCLUSIVE"
    if mean < 0 and high < 0:
        return "SUCCESS"
    if low > 0:
        return "FAILURE"
    return "INCONCLUSIVE"


def score_prepared(
    games: pd.DataFrame,
    panel: pd.DataFrame,
    eligible: pd.DataFrame,
    history: pd.DataFrame,
    team_scores: pd.DataFrame,
    simulate,
    state: dict | None = None,
    rates: dict | None = None,
    noise: dict | None = None,
    full_schedule: pd.DataFrame | None = None,
) -> dict:
    """Score one slate. Charts come only from ``load_pinned_depth_charts``.

    ``simulate(game_id)`` returns home_plays, away_plays, margin, and total.
    This function does not read ``.cache`` and does not call the cache loader.
    """
    games = games.copy()
    games["game_id"] = games["game_id"].astype(str)
    charts = skill_roster.load_pinned_depth_charts()
    identified = assign_quarterbacks(games, charts).set_index("game_id")
    state = {} if state is None else state
    rates = {"pass_rate": 0.58, "sack_rate": 0.06} if rates is None else rates
    cuts = {}
    clock = games if full_schedule is None else full_schedule
    regular = clock[clock["game_type"].astype(str).eq("REG")]
    for (season, week), part in regular.groupby(["season", "week"]):
        cuts[(int(season), int(week))] = pd.to_datetime(part["kickoff_et"], utc=True).min()
    actual_index = {}
    for rec in panel.itertuples(index=False):
        actual_index[(str(rec.game_id), str(rec.player_id))] = rec
    coefficients: dict = {}
    player_rows = []
    dropped = []
    game_ids = list(dict.fromkeys(eligible["game_id"].astype(str)))
    schedule = games.set_index("game_id")
    for gid in game_ids:
        if gid not in schedule.index or gid not in identified.index:
            dropped.append({"game_id": gid, "reason": "model_failure"})
            continue
        game = schedule.loc[gid]
        info = identified.loc[gid]
        season, week = int(game.season), int(game.week)
        cutoff = cuts[(season, week)]
        home_qb = info["home_qb"] if isinstance(info["home_qb"], str) else None
        away_qb = info["away_qb"] if isinstance(info["away_qb"], str) else None
        if not home_qb or not away_qb:
            dropped.append({"game_id": gid, "reason": "missing_qb"})
            continue
        draw = simulate(gid)
        failed = False
        packed_sides = []
        for team, qb, plays in (
            (canon(game.home_team), home_qb, draw["home_plays"]),
            (canon(game.away_team), away_qb, draw["away_plays"]),
        ):
            side = _roster(
                charts, state, season, week, team, "REG", cutoff,
                qb, game.kickoff_et,
            )
            if len(side) == 0 or not (side["position"].eq("QB").any() and side["position"].eq("RB").any()):
                failed = True
                break
            side_rates = rates(team, cutoff) if callable(rates) else rates
            if side_rates is None:
                side_rates = {"pass_rate": 0.58, "sack_rate": 0.06}
            noise_rng = None if noise is None else np.random.default_rng(sim_seed(gid) + 1)
            packed = allocate_team(np.rint(plays).astype(int), side, side_rates, noise_rng, noise)
            if _reconcile(packed) > 1e-6:
                failed = True
                break
            packed_sides.append((team, packed))
        if failed:
            dropped.append({"game_id": gid, "reason": "allocation"})
            continue
        margin = float(np.mean(draw["margin"]))
        total = float(np.mean(draw["total"]))
        if season not in coefficients:
            coefficients[season] = coefficients_for_season(history, team_scores, season)
        by_team = dict(packed_sides)
        home_name = canon(game.home_team)
        for row in eligible[eligible["game_id"].astype(str).eq(gid)].itertuples(index=False):
            team = canon(row.team)
            packed = by_team.get(team)
            if packed is None or str(row.player_id) not in packed:
                continue
            seen = actual_index.get((gid, str(row.player_id)))
            scaled = []
            for stat in _gated(row):
                sample = np.asarray(packed[str(row.player_id)][stat], dtype=float)
                sim_mean = float(sample.mean())
                actual = 0.0 if seen is None else float(getattr(seen, stat, 0.0))
                opp = _replay_one(
                    history, team_scores,
                    season=season, week=week, player_id=str(row.player_id), stat=stat,
                    sim_margin_mean=margin, sim_total_mean=total, home=team == home_name,
                    coefficients=coefficients[season],
                )
                if opp is None:
                    continue
                error = abs(sim_mean - actual) - abs(opp - actual)
                scaled.append(error / SCALES[stat])
                band = _covered(sample, actual)
                player_rows.append({
                    "player_id": str(row.player_id), "game_id": gid, "season": season, "week": week,
                    "team": team, "position": str(row.position), "stat": stat,
                    "sim_mean": sim_mean, "opp_mean": opp, "actual": actual, "d": error,
                    "crps": crps_ensemble(sample, actual),
                    "in_50": band["p50"], "in_80": band["p80"], "in_90": band["p90"],
                })
            if scaled:
                player_rows.append({
                    "player_id": str(row.player_id), "game_id": gid, "season": season, "week": week,
                    "team": team, "position": str(row.position), "stat": "player_game",
                    "sim_mean": np.nan, "opp_mean": np.nan, "actual": np.nan,
                    "d": float(np.mean(scaled)), "crps": np.nan,
                    "in_50": np.nan, "in_80": np.nan, "in_90": np.nan,
                })
    frame = pd.DataFrame(player_rows)
    scores = frame[frame["stat"].eq("player_game")] if len(frame) else frame
    values = scores["d"].to_numpy(dtype=float) if len(scores) else np.array([])
    clusters = scores.apply(lambda row: f"{int(row.season)}-{int(row.week)}", axis=1).to_numpy() if len(scores) else np.array([])
    interval = webb_mean_interval(values, clusters, bootstrap_rng()) if len(values) else None
    mean, low, high = (None, None, None) if interval is None else interval
    n_games = len(game_ids)
    void = n_games == 0 or (len(dropped) / n_games) > DROP_RATE_LIMIT
    return {
        "rows": frame,
        "dropped": dropped,
        "n_games": n_games,
        "drop_rate": None if n_games == 0 else len(dropped) / n_games,
        "void": void,
        "mean": mean,
        "low": low,
        "high": high,
        "call": _call(mean, low, high, void),
        "quarterbacks": identified["home_qb"].astype(str).to_dict(),
        "cutoffs": cuts,
    }


def _report(result: dict) -> str:
    lines = [
        "# P6 report",
        "",
        f"Call: {result['call']}",
        f"Mean d: {result['mean']}",
        f"90% interval: {result['low']} {result['high']}",
        f"Games: {result['n_games']}",
        f"Dropped: {len(result['dropped'])}",
        f"Drop rate: {result['drop_rate']}",
        "",
        "Coverage and CRPS below are reported only. They are not the call.",
        "",
    ]
    rows = result["rows"]
    if len(rows):
        for stat, part in rows[rows["stat"].ne("player_game")].groupby("stat"):
            lines.append(
                f"- {stat}: n {len(part)}, CRPS {float(part['crps'].mean())}, "
                f"50% {float(part['in_50'].mean())}, 80% {float(part['in_80'].mean())}, "
                f"90% {float(part['in_90'].mean())}"
            )
    return "\n".join(lines) + "\n"


def _require(path: Path, digest: str, label: str) -> None:
    if not path.is_file() or _sha(path) != digest:
        raise PinError(f"{label} hash mismatch")


def load_pinned_schedule() -> pd.DataFrame:
    """The committed schedule. Kickoffs are parsed here. ``_schedule`` is not called."""
    _require(SCHEDULE_PATH, SCHEDULE_SHA256, "schedule")
    games = pd.read_parquet(SCHEDULE_PATH)
    kicks = []
    for rec in games.itertuples(index=False):
        kick, _filled = parse_wall_kickoff(rec.gameday, rec.gametime)
        kicks.append(kick)
    games = games.copy()
    games["kickoff_et"] = kicks
    games["game_id"] = games["game_id"].astype(str)
    return games.dropna(subset=["kickoff_et"])


def load_pinned_player_stats() -> pd.DataFrame:
    """The committed player-stat parquet. Raw files are checked and not rewritten."""
    for relative, digest in PLAYER_STAT_FILES.items():
        _require(ROOT / relative, digest, f"player stats {relative}")
    return pd.read_parquet(ROOT / "outputs" / "p5" / "player_stats.parquet")


def load_pinned_inputs() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Schedule and player stats for P6. No cache, no download, and no write-back."""
    return load_pinned_schedule(), load_pinned_player_stats()


def score(publish_dir: Path | None = None) -> dict:
    """Score P6. Pins are checked before any chart load or simulation.

    Run from ``backend`` with ``python3 -m research.nfl_drive_sim.run_p6``.
    """
    assert_pins()
    from . import sim_config as cfg
    from .opp_replay import scores_from_schedule
    from .p3_sources import DERIVED
    from .player_layer_config import NOISE_SCALES
    from .run_p5 import (
        _asof_index,
        _attach_games,
        _card_for,
        _featured,
        _post_state,
        _rate_asof,
        _team_rates,
    )
    from .simulate import simulate_game

    charts = skill_roster.load_pinned_depth_charts()
    eligible = pd.read_csv(ELIGIBLE)
    schedule, stats = load_pinned_inputs()
    schedule["season"] = schedule["season"].astype(int)
    schedule["week"] = schedule["week"].astype(int)
    available = {int(path.stem) for path in (DERIVED / "pbp_model").glob("*.parquet")}
    years = {year for year in range(2015, int(eligible["season"].max()) + 1) if year in available}
    featured, _identified = _featured(schedule, charts, years)
    panel = _attach_games(stats, schedule)
    state = _asof_index(_post_state(panel))
    rate_index = _team_rates(panel)
    cards: dict = {}

    def _simulate(game_id: str) -> dict:
        game = schedule[schedule["game_id"].astype(str).eq(str(game_id))].iloc[0]
        card = _card_for(featured, game, cards)
        if card is None:
            raise RuntimeError(str(game_id))
        return simulate_game(card, cfg.N_SIMS, np.random.default_rng(sim_seed(str(game_id))))

    wanted = set(eligible["game_id"].astype(str))
    games = schedule[schedule["game_id"].astype(str).isin(wanted)].copy()
    history = panel[panel["position"].isin(["QB", "RB", "WR", "TE"])].copy()
    result = score_prepared(
        games, panel, eligible, history, scores_from_schedule(schedule), _simulate,
        state=state, rates=lambda team, cutoff: _rate_asof(rate_index, team, cutoff), noise=NOISE_SCALES,
        full_schedule=schedule,
    )
    if publish_dir is not None:
        publish(Path(publish_dir), result["rows"], _report(result), P3_MANIFEST, PREREG)
    return result


def main() -> None:
    score(ROOT / "outputs" / "p6")


if __name__ == "__main__":
    main()
