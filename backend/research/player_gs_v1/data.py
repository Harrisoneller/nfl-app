"""Pinned schedule, stats, charts, and the no-market team prior."""

from __future__ import annotations

import numpy as np
import pandas as pd

from research.nfl_drive_sim.calendar import parse_wall_kickoff
from research.nfl_drive_sim.skill_roster import load_pinned_depth_charts
from research.nfl_drive_sim.teams import canon
from research.nfl_drive_sim.v5_replay import replay_week

from .fit import (
    EFF_PRIOR,
    FIT_SEASONS,
    SHARE_HALF_LIFE,
    SHRINK_K,
    TEAM_HALF_LIFE,
)
from .pins import (
    FEATURES_PATH,
    PLAYER_STATS_PATH,
    RAW_PLAYER_STATS_PATH,
    SCHEDULE_PATH,
    assert_pins,
    assert_v5_replay,
    read_parquet,
)

STAT_COLUMNS = (
    "attempts", "completions", "passing_yards", "passing_tds", "sacks",
    "carries", "rushing_yards", "rushing_tds",
    "targets", "receptions", "receiving_yards", "receiving_tds",
)

# Integer epochs from ``astype("int64")`` keep the source resolution.
# This pandas build stores tz-aware instants as microseconds, while
# ``Timestamp.value`` is always nanoseconds. Both sides of a cutoff go
# through ``kickoff_ns`` so the comparison is nanoseconds either way.
_NS_PER_UNIT = {"ns": 1, "us": 1_000, "ms": 1_000_000, "s": 1_000_000_000}


def kickoff_ns(values) -> np.ndarray:
    """Nanoseconds since the epoch. The source unit is scaled and checked."""
    stamps = pd.to_datetime(values, utc=True)
    if isinstance(stamps, pd.Timestamp):
        stamps = pd.Series([stamps])
    unit = getattr(stamps.dtype, "unit", None)
    if unit not in _NS_PER_UNIT:
        raise RuntimeError(f"kickoff dtype {stamps.dtype} has unit {unit}")
    raw = stamps.astype("int64").to_numpy(dtype=np.int64, copy=True)
    scaled = raw * np.int64(_NS_PER_UNIT[unit])
    if len(stamps):
        expected = int(pd.Timestamp(stamps.iloc[0]).value)
        if int(scaled[0]) != expected:
            raise RuntimeError(f"kickoff ns {int(scaled[0])} != Timestamp.value {expected}")
        back = pd.to_datetime(scaled[:1], utc=True, unit="ns")
        if getattr(back.dtype, "unit", None) != "ns":
            raise RuntimeError(f"normalized kickoff unit is {back.dtype}, expected ns")
    return scaled


def cutoff_ns(cutoff) -> int:
    """The cutoff as nanoseconds, through the same conversion as stored kicks."""
    return int(kickoff_ns(pd.Series([cutoff]))[0])


def load_schedule() -> pd.DataFrame:
    games = read_parquet(SCHEDULE_PATH)
    kicks = []
    for rec in games.itertuples(index=False):
        kick, _filled = parse_wall_kickoff(rec.gameday, rec.gametime)
        kicks.append(kick)
    games = games.copy()
    games["kickoff_et"] = kicks
    games["game_id"] = games["game_id"].astype(str)
    games["home_team"] = games["home_team"].map(canon)
    games["away_team"] = games["away_team"].map(canon)
    games["season"] = games["season"].astype(int)
    games["week"] = games["week"].astype(int)
    return games.dropna(subset=["kickoff_et"])


def week_cutoffs(schedule: pd.DataFrame) -> dict[tuple[int, int], pd.Timestamp]:
    regular = schedule[schedule["game_type"].astype(str).eq("REG")]
    cuts = {}
    for (season, week), part in regular.groupby(["season", "week"]):
        cuts[(int(season), int(week))] = pd.to_datetime(part["kickoff_et"], utc=True).min()
    return cuts


def load_stats(schedule: pd.DataFrame) -> pd.DataFrame:
    """Processed weekly stats plus interceptions from the pinned raw file."""
    frame = read_parquet(PLAYER_STATS_PATH)
    raw = read_parquet(
        RAW_PLAYER_STATS_PATH,
        columns=["player_id", "season", "week", "season_type", "interceptions", "recent_team"],
    )
    raw["player_id"] = raw["player_id"].astype(str)
    raw["season"] = pd.to_numeric(raw["season"], errors="coerce")
    raw["week"] = pd.to_numeric(raw["week"], errors="coerce")
    raw["season_type"] = raw["season_type"].astype(str).str.upper()
    raw["interceptions"] = pd.to_numeric(raw["interceptions"], errors="coerce").fillna(0.0)
    raw = raw.drop_duplicates(["player_id", "season", "week", "season_type"])
    frame["player_id"] = frame["player_id"].astype(str)
    frame["position"] = frame["position"].astype(str).str.upper()
    frame["team"] = frame["team"].map(canon)
    frame["season"] = pd.to_numeric(frame["season"], errors="coerce").astype(int)
    frame["week"] = pd.to_numeric(frame["week"], errors="coerce").astype(int)
    frame["season_type"] = frame["season_type"].astype(str).str.upper()
    for column in STAT_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce").fillna(0.0)
    frame = frame.merge(
        raw[["player_id", "season", "week", "season_type", "interceptions"]],
        on=["player_id", "season", "week", "season_type"],
        how="left",
    )
    frame["interceptions"] = frame["interceptions"].fillna(0.0)
    home = schedule.rename(columns={"home_team": "team"})
    away = schedule.rename(columns={"away_team": "team"})
    sides = pd.concat([home, away], ignore_index=True)
    sides = sides[["season", "week", "team", "game_id", "kickoff_et", "game_type"]].drop_duplicates(
        ["season", "week", "team", "game_type"],
    )
    merged = frame.merge(sides, on=["season", "week", "team"], how="inner")
    merged = merged[merged["season_type"].eq(merged["game_type"].astype(str).str.upper())]
    return merged


def load_charts() -> pd.DataFrame:
    assert_pins()
    assert_v5_replay()
    return load_pinned_depth_charts()


def future_2026_weeks(schedule: pd.DataFrame, asof: pd.Timestamp) -> list[int]:
    """Regular-season weeks whose first kickoff is strictly after ``asof``."""
    regular = schedule[schedule["season"].eq(2026) & schedule["game_type"].astype(str).eq("REG")]
    weeks = []
    stamp = pd.Timestamp(asof)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    for week, part in regular.groupby(regular["week"].astype(int)):
        first = pd.to_datetime(part["kickoff_et"], utc=True).min()
        if first > stamp:
            weeks.append(int(week))
    return weeks


def team_prior(schedule: pd.DataFrame, season: int, week: int, cutoff) -> pd.DataFrame | None:
    """No-market margin and total from ``replay_week``. Market ratings are not called."""
    assert_v5_replay()
    features = read_parquet(FEATURES_PATH)
    features["game_id"] = features["game_id"].astype(str)
    meta = schedule[["game_id", "season", "week", "kickoff_et", "home_score", "away_score", "game_type"]].copy()
    frame = features.merge(meta, on="game_id", how="inner", suffixes=("", "_sched"))
    if "season_sched" in frame.columns:
        frame["season"] = frame["season_sched"]
    kicks = pd.to_datetime(frame["kickoff_et"], utc=True)
    limit = pd.Timestamp(cutoff)
    if limit.tzinfo is None:
        limit = limit.tz_localize("UTC")
    limit = limit.tz_convert("UTC")
    train_mask = (kicks < limit) & frame["home_score"].notna() & frame["away_score"].notna()
    train = frame.loc[train_mask].copy()
    train["margin"] = train["home_score"].astype(float) - train["away_score"].astype(float)
    train["total"] = train["home_score"].astype(float) + train["away_score"].astype(float)
    test = frame[frame["season"].astype(int).eq(int(season)) & frame["week"].astype(int).eq(int(week))].copy()
    if len(test) == 0:
        return None
    result = replay_week(train, test)
    if not result["ok"]:
        return None
    test = test.copy()
    test["v5_margin"] = result["margin"]
    test["v5_total"] = result["total"]
    test["v5_home_points"] = (test["v5_total"] + test["v5_margin"]) / 2.0
    test["v5_away_points"] = (test["v5_total"] - test["v5_margin"]) / 2.0
    return test[["game_id", "v5_margin", "v5_total", "v5_home_points", "v5_away_points"]]


def _slot(priors: dict[str, float], position: str, kind: str, depth: int) -> float:
    rank = min(int(depth), 4) if depth else 0
    return float(priors.get(f"{position}.{kind}.{rank}", priors.get(f"{position}.{kind}.0", 0.0)))


class History:
    """Pre-kickoff shares and rates. A row at the cutoff is excluded."""

    def __init__(self, stats: pd.DataFrame, plays: pd.DataFrame | None, params: dict):
        self.params = params
        self.player = self._players(stats)
        self.team = self._teams(stats, plays)

    def _players(self, stats: pd.DataFrame) -> dict[str, dict[str, np.ndarray]]:
        frame = stats[stats["position"].isin(["QB", "RB", "WR", "TE"])].copy()
        frame = frame.sort_values(["player_id", "kickoff_et", "game_id"])
        totals = frame.groupby(["game_id", "team"], sort=False)[["attempts", "carries", "targets"]].transform("sum")
        frame["att_sh"] = np.divide(frame["attempts"], totals["attempts"].clip(lower=1))
        frame["car_sh"] = np.divide(frame["carries"], totals["carries"].clip(lower=1))
        frame["tgt_sh"] = np.divide(frame["targets"], totals["targets"].clip(lower=1))
        out: dict[str, dict[str, np.ndarray]] = {}
        for pid, part in frame.groupby("player_id", sort=False):
            kicks = kickoff_ns(part["kickoff_et"])
            out[str(pid)] = {
                "kick": kicks,
                "att_sh": part["att_sh"].to_numpy(dtype=float),
                "car_sh": part["car_sh"].to_numpy(dtype=float),
                "tgt_sh": part["tgt_sh"].to_numpy(dtype=float),
                "attempts": part["attempts"].to_numpy(dtype=float),
                "carries": part["carries"].to_numpy(dtype=float),
                "targets": part["targets"].to_numpy(dtype=float),
                "passing_yards": part["passing_yards"].to_numpy(dtype=float),
                "completions": part["completions"].to_numpy(dtype=float),
                "rushing_yards": part["rushing_yards"].to_numpy(dtype=float),
                "receiving_yards": part["receiving_yards"].to_numpy(dtype=float),
                "receptions": part["receptions"].to_numpy(dtype=float),
                "passing_tds": part["passing_tds"].to_numpy(dtype=float),
                "rushing_tds": part["rushing_tds"].to_numpy(dtype=float),
                "receiving_tds": part["receiving_tds"].to_numpy(dtype=float),
                "interceptions": part["interceptions"].to_numpy(dtype=float),
                "position": part["position"].astype(str).to_numpy(),
            }
        return out

    def _teams(self, stats: pd.DataFrame, plays: pd.DataFrame | None) -> dict[str, dict[str, np.ndarray]]:
        skill = stats[stats["position"].isin(["QB", "RB", "WR", "TE"])]
        grouped = skill.groupby(["team", "kickoff_et", "game_id"], sort=False)[
            ["attempts", "sacks", "carries"]
        ].sum().reset_index()
        out: dict[str, dict[str, np.ndarray]] = {}
        for team, part in grouped.groupby("team", sort=False):
            part = part.sort_values("kickoff_et")
            kicks = kickoff_ns(part["kickoff_et"])
            att = part["attempts"].to_numpy(dtype=float)
            sacks = part["sacks"].to_numpy(dtype=float)
            out[str(team)] = {"kick": kicks, "attempts": att, "sacks": sacks}
        if plays is None:
            return out
        return out

    def player_row(self, player_id: str, cutoff, position: str, depth: int) -> dict[str, float]:
        priors = self.params["slot_priors"]
        base = {
            "games": 0,
            "att_share": _slot(priors, position, "att", depth),
            "car_share": _slot(priors, position, "car", depth),
            "tgt_share": _slot(priors, position, "tgt", depth),
            "ypa": float(self.params["league_ypa"]),
            "ypc": 4.3,
            "ypt": float(self.params["league_ypt"]),
            "comp": 0.64,
            "cr": 0.65,
            "ptd": 0.045,
            "rutd": 0.03,
            "retd": 0.04,
            "int_rate": float(self.params["int_per_dropback"]),
        }
        state = self.player.get(str(player_id))
        if state is None:
            return base
        end = int(np.searchsorted(state["kick"], cutoff_ns(cutoff), side="left"))
        if end <= 0:
            return base
        base["games"] = end
        for kind, column, half, k_name in (
            ("att", "att_sh", SHARE_HALF_LIFE["attempts"], "share_k_att"),
            ("car", "car_sh", SHARE_HALF_LIFE["carries"], "share_k_car"),
            ("tgt", "tgt_sh", SHARE_HALF_LIFE["targets"], "share_k_tgt"),
        ):
            series = pd.Series(state[column][:end])
            ewm = float(series.ewm(halflife=half, min_periods=1).mean().iloc[-1])
            k = float(self.params[k_name])
            weight = end / (end + k)
            base[f"{kind}_share"] = weight * ewm + (1.0 - weight) * _slot(priors, position, kind, depth)
        last = slice(max(0, end - 24), end)
        att = float(state["attempts"][last].sum())
        car = float(state["carries"][last].sum())
        tgt = float(state["targets"][last].sum())
        base["ypa"] = (float(state["passing_yards"][last].sum()) + EFF_PRIOR["ypa"] * base["ypa"]) / (att + EFF_PRIOR["ypa"])
        base["comp"] = (float(state["completions"][last].sum()) + EFF_PRIOR["comp"] * base["comp"]) / (att + EFF_PRIOR["comp"])
        base["ypc"] = (float(state["rushing_yards"][last].sum()) + EFF_PRIOR["ypc"] * base["ypc"]) / (car + EFF_PRIOR["ypc"])
        base["ypt"] = (float(state["receiving_yards"][last].sum()) + EFF_PRIOR["ypt"] * base["ypt"]) / (tgt + EFF_PRIOR["ypt"])
        base["cr"] = (float(state["receptions"][last].sum()) + EFF_PRIOR["cr"] * base["cr"]) / (tgt + EFF_PRIOR["cr"])
        base["ptd"] = float(state["passing_tds"][last].sum()) / att if att else base["ptd"]
        base["rutd"] = float(state["rushing_tds"][last].sum()) / car if car else base["rutd"]
        base["retd"] = float(state["receiving_tds"][last].sum()) / tgt if tgt else base["retd"]
        return base

    def stat_ewma(self, player_id: str, cutoff, stat: str, halflife: float = 4.0) -> float | None:
        """Trailing mean of one stat. None when the player has fewer than two prior games."""
        state = self.player.get(str(player_id))
        if state is None or stat not in state:
            return None
        end = int(np.searchsorted(state["kick"], cutoff_ns(cutoff), side="left"))
        if end < 2:
            return None
        return float(pd.Series(state[stat][:end]).ewm(halflife=halflife, min_periods=1).mean().iloc[-1])

    def team_proe(self, team: str, cutoff, plays: pd.DataFrame, coef: dict[str, float]) -> float:
        """Shrunk pre-cutoff pass-rate residual. Zero when the team has no history."""
        from .fit import _logit, pass_probability

        part = plays[(plays["posteam"].eq(team)) & (pd.to_datetime(plays["kickoff_et"], utc=True) < pd.Timestamp(cutoff).tz_convert("UTC") if False else True)]
        return 0.0 if part is None else self._proe_value(team, cutoff, plays, coef, _logit, pass_probability)

    def _proe_value(self, team, cutoff, plays, coef, _logit, pass_probability) -> float:
        limit = pd.Timestamp(cutoff)
        if limit.tzinfo is None:
            limit = limit.tz_localize("UTC")
        limit = limit.tz_convert("UTC")
        kicks = pd.to_datetime(plays["kickoff_et"], utc=True)
        hist = plays[(plays["posteam"].eq(str(team))) & (kicks < limit)]
        if len(hist) < 20:
            return 0.0
        pred = pass_probability(hist, coef, 0.0)
        hist = hist.copy()
        hist["pred"] = pred
        games = hist.groupby(["kickoff_et", "game_id"], sort=True).agg(rate=("pass_call", "mean"), pred=("pred", "mean")).reset_index()
        resid = _logit(games["rate"].to_numpy(dtype=float)) - _logit(games["pred"].to_numpy(dtype=float))
        ewm = float(pd.Series(resid).ewm(halflife=TEAM_HALF_LIFE, min_periods=1).mean().iloc[-1])
        n = len(resid)
        return (n / (n + SHRINK_K)) * ewm

    def funnel_z(self, opponent: str, cutoff, defense: pd.DataFrame) -> float:
        limit = pd.Timestamp(cutoff)
        if limit.tzinfo is None:
            limit = limit.tz_localize("UTC")
        limit = limit.tz_convert("UTC")
        kicks = pd.to_datetime(defense["kickoff_et"], utc=True)
        hist = defense[(defense["team"].eq(str(opponent))) & (kicks < limit)]
        if len(hist) == 0 or hist["pass_epa_allowed"].notna().sum() == 0:
            return 0.0
        ewm = float(hist["pass_epa_allowed"].ewm(halflife=TEAM_HALF_LIFE, min_periods=1).mean().iloc[-1])
        center = float(self.params["funnel_pass_center"])
        return ewm - center


def actual_index(stats: pd.DataFrame) -> dict[tuple[str, str], pd.Series]:
    out = {}
    for rec in stats.itertuples(index=False):
        out[(str(rec.game_id), str(rec.player_id))] = rec
    return out


def fit_window(stats: pd.DataFrame) -> pd.DataFrame:
    """Rows the parameter fit is allowed to see."""
    return stats[stats["season"].isin(FIT_SEASONS) & stats["season_type"].eq("REG")].copy()
