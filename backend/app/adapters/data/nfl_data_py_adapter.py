"""nfl-data-py adapter.

Wraps the synchronous nfl-data-py library. Calls are run in a thread because
the library is sync and can be slow on first hit (it caches parquet files
locally under ~/.nfl_data_py_cache).

Robustness:
- **Upstream NameError patch**: nfl_data_py 0.3.x has a bug where some
  except clauses reference an undefined `Error` symbol. When the protected
  call fails (e.g. asking for a season that nflverse hasn't published),
  the except clause itself raises `NameError: name 'Error' is not defined`
  instead of the expected error. We inject `Error = Exception` into the
  module namespace at import time so their `except Error:` clauses
  resolve correctly.
- **Per-call timeout** via `asyncio.wait_for` so a stuck download can't
  pin a request thread forever.
- **Circuit breaker** per (fn_name, season) — after a small number of
  failures within a window we fast-fail subsequent calls for a cool-off
  period, sparing the user, our logs, and the upstream from a cascade.
- **Failure log demotion** — known upstream issues (NameError from the
  monkey-patched module, missing-season errors) log at debug instead
  of warning so the access log isn't drowned in noise.
"""
from __future__ import annotations

import asyncio
import functools
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

from ...logging_config import get_logger
from . import nflverse_stats

log = get_logger(__name__)

try:
    import nfl_data_py as nfl  # type: ignore

    # Patch the upstream NameError bug — see module docstring.
    if not hasattr(nfl, "Error"):
        nfl.Error = Exception  # type: ignore[attr-defined]

    _AVAILABLE = True
except Exception as e:  # pragma: no cover
    log.warning("nfl_data_py_unavailable", error=str(e))
    nfl = None  # type: ignore
    _AVAILABLE = False


DEFAULT_TIMEOUT_S = 45.0  # First-call parquet downloads can be slow.

# Memory control: a full season of play-by-play is ~50k rows × ~390 columns,
# which is 700MB–1GB+ as a pandas DataFrame. Every consumer of PBP only needs a
# couple dozen columns, so we project to just those at load time. This is the
# single biggest lever on the backend's resident memory (the rest of the app is
# small). Keep this list a superset of every column referenced in
# analytics_service._team_pbp_aggregates and ml_predictions_service.
PBP_COLUMNS: list[str] = [
    "game_id", "week", "posteam", "defteam", "home_team", "away_team",
    "play_type", "epa", "success", "yards_gained", "yardline_100",
    "touchdown", "drive", "down", "first_down", "posteam_score",
    "wp", "qtr", "interception", "fumble_lost", "sack",
    # Adjusted-EPA core (epa_adjust_service): QB accuracy over expectation,
    # pass-rate over expected, and clock context for neutral-situation pace.
    "cpoe", "pass_oe", "game_seconds_remaining",
    # v5 team ratings (team_ratings_v5): scrimmage flags, kneel/spike filter,
    # garbage-time state, special teams, and the primary passer for the QB layer.
    "pass", "rush", "qb_kneel", "qb_spike", "qb_dropback", "passer_player_id",
    "score_differential", "special_teams_play",
]


def _import_pbp_lean(season: int):
    """Load play-by-play with only the columns we use + float downcast.

    Reads the nflverse release parquet directly. ``nfl_data_py.import_pbp_data``
    defaults to ``include_participation=True`` and treats a missing
    participation file as "season unavailable" — nflverse publishes
    participation late (2026: not at all by October), so every in-season PBP
    load returned nothing and the live season silently ran on last year's
    efficiency numbers. The library path stays as a fallback, with
    participation off.
    """
    try:
        url = f"https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{season}.parquet"
        try:
            df = pd.read_parquet(url, columns=PBP_COLUMNS)
        except Exception:  # noqa: BLE001 — a column missing in an old season
            df = pd.read_parquet(url)
            df = df[[c for c in PBP_COLUMNS if c in df.columns]]
        df = df.copy()
        df["season"] = season
        f64 = df.select_dtypes(include=["float64"]).columns
        df[f64] = df[f64].astype("float32")
        if len(df):
            return df
    except Exception as e:  # noqa: BLE001
        log.debug("pbp_direct_failed", season=season, error=str(e)[:160])
    try:
        return nfl.import_pbp_data(
            [season], columns=PBP_COLUMNS, downcast=True, include_participation=False)
    except Exception:  # noqa: BLE001 — column set mismatch on an odd season
        log.debug("pbp_columns_fallback", season=season)
        return nfl.import_pbp_data([season], downcast=True, include_participation=False)


# Circuit breaker: if a given (fn, args-key) fails this many times within the
# window, subsequent calls fast-fail for the cooldown duration.
_CB_FAILURE_THRESHOLD = 3
_CB_FAILURE_WINDOW_S = 120.0
_CB_COOLDOWN_S = 180.0

# Recent-failure ledger: key → list[unix_ts]
_recent_failures: dict[str, list[float]] = defaultdict(list)
# Cooldown ledger: key → unix_ts the cooldown ends
_cooldown_until: dict[str, float] = {}


def _cb_key(fn_name: str, args: tuple) -> str:
    return f"{fn_name}:{','.join(str(a) for a in args)}"


def _cb_should_fast_fail(key: str) -> bool:
    until = _cooldown_until.get(key, 0.0)
    if until and time.monotonic() < until:
        return True
    return False


def _cb_record_failure(key: str) -> None:
    now = time.monotonic()
    lst = _recent_failures[key]
    # Drop stale entries
    cutoff = now - _CB_FAILURE_WINDOW_S
    while lst and lst[0] < cutoff:
        lst.pop(0)
    lst.append(now)
    if len(lst) >= _CB_FAILURE_THRESHOLD:
        _cooldown_until[key] = now + _CB_COOLDOWN_S
        lst.clear()
        log.info("nfl_data_py_circuit_open", key=key, cooldown_s=_CB_COOLDOWN_S)


def _cb_record_success(key: str) -> None:
    # Clear any pending failure history on success
    _recent_failures.pop(key, None)
    _cooldown_until.pop(key, None)


async def _run_sync_safe(
    fn, *args, timeout: float = DEFAULT_TIMEOUT_S, fn_name: str = "",
):
    """Run a sync nfl-data-py call in a thread with timeout + error capture.

    Returns None on any failure (network error, missing season, timeout,
    circuit-breaker-open). Logs at warning for real surprises, debug for
    expected upstream noise.
    """
    if not _AVAILABLE:
        return None

    key = _cb_key(fn_name or getattr(fn, "__name__", "?"), args)
    if _cb_should_fast_fail(key):
        log.debug("nfl_data_py_fast_failed_circuit_open", key=key)
        return None

    loop = asyncio.get_event_loop()
    try:
        result = await asyncio.wait_for(
            loop.run_in_executor(None, functools.partial(fn, *args)),
            timeout=timeout,
        )
        _cb_record_success(key)
        return result
    except asyncio.TimeoutError:
        log.warning("nfl_data_py_timeout", fn=fn_name or getattr(fn, "__name__", "?"))
        _cb_record_failure(key)
        return None
    except Exception as e:  # noqa: BLE001
        # Common case: requested season doesn't exist yet on nflverse, OR
        # upstream's NameError-bug except clause fired. Both are expected
        # noise — debug, not warning.
        msg = str(e)[:200]
        if "not defined" in msg or "404" in msg or "no such" in msg.lower():
            log.debug(
                "nfl_data_py_expected_miss",
                fn=fn_name or getattr(fn, "__name__", "?"),
                error=msg,
            )
        else:
            log.warning(
                "nfl_data_py_failed",
                fn=fn_name or getattr(fn, "__name__", "?"),
                error=msg,
            )
        _cb_record_failure(key)
        return None


def circuit_breaker_status() -> dict[str, Any]:
    """Snapshot for the admin diagnostic endpoint."""
    now = time.monotonic()
    return {
        "open_circuits": {
            k: round(v - now, 1) for k, v in _cooldown_until.items() if v > now
        },
        "recent_failures": {
            k: len([t for t in lst if t > now - _CB_FAILURE_WINDOW_S])
            for k, lst in _recent_failures.items()
        },
    }


def _current_season() -> int:
    from ...utils.seasons import current_or_upcoming_season

    return current_or_upcoming_season()


def _release_schedule() -> pd.DataFrame | None:
    """Full nflverse games table, or None when the release file cannot be read."""
    return nflverse_stats.load_schedules()


def _filter_schedule_season(df: pd.DataFrame, season: int) -> pd.DataFrame:
    """Rows for ``season``. A copy, so callers can edit without touching the cache."""
    seasons = pd.to_numeric(df["season"], errors="coerce")
    return df.loc[seasons == int(season)].reset_index(drop=True).copy()


# Last good release frame. ``load_schedules`` drops a stale hit when its TTL
# expires and the refetch fails; this keeps that frame for schedules_df.
# The file sits next to nfl_data_py's own cache so a restarted worker can
# still serve it. ``schedules_all_df`` does not read this copy.
_last_good_schedules: pd.DataFrame | None = None
_last_schedule_source_id: int | None = None


def _schedule_cache_path() -> Path:
    return Path.home() / ".nfl_data_py_cache" / "schedules_release.csv"


def _usable_schedule_frame(df: pd.DataFrame | None) -> bool:
    return df is not None and len(df) > 0 and "season" in df.columns


def _remember_schedule_frame(df: pd.DataFrame) -> None:
    """Store a release frame that loaded. Same object is not written twice."""
    global _last_good_schedules, _last_schedule_source_id
    if id(df) == _last_schedule_source_id:
        return
    _last_schedule_source_id = id(df)
    snapshot = df.copy()
    _last_good_schedules = snapshot
    _write_schedule_cache(snapshot)


def _write_schedule_cache(df: pd.DataFrame) -> None:
    path = _schedule_cache_path()
    tmp = path.with_suffix(".csv.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(tmp, index=False)
        tmp.replace(path)
    except Exception as e:  # noqa: BLE001 — cache IO must not fail the read
        log.warning("schedules_cache_write_failed", fn="schedules", error=str(e)[:160])


def _read_schedule_cache() -> pd.DataFrame | None:
    path = _schedule_cache_path()
    try:
        if not path.is_file():
            return None
        df = pd.read_csv(path)
    except Exception as e:  # noqa: BLE001
        log.warning("schedules_cache_read_failed", fn="schedules", error=str(e)[:160])
        return None
    if not _usable_schedule_frame(df):
        return None
    return df


def _cached_schedule_frame() -> pd.DataFrame | None:
    global _last_good_schedules, _last_schedule_source_id
    if _usable_schedule_frame(_last_good_schedules):
        return _last_good_schedules
    loaded = _read_schedule_cache()
    if loaded is None:
        return None
    _last_good_schedules = loaded
    _last_schedule_source_id = id(loaded)
    return loaded


async def _run_direct(fn, *args, timeout: float = 90.0, fn_name: str = "", **kwargs):
    """Thread + timeout + circuit breaker for direct nflverse reads.

    Independent of nfl_data_py being importable — these loaders only need pandas.
    """
    key = _cb_key(fn_name or getattr(fn, "__name__", "?"), args)
    if _cb_should_fast_fail(key):
        return None
    loop = asyncio.get_event_loop()
    try:
        result = await asyncio.wait_for(
            loop.run_in_executor(None, functools.partial(fn, *args, **kwargs)),
            timeout=timeout,
        )
    except Exception as e:  # noqa: BLE001
        log.warning("nflverse_direct_failed", fn=fn_name, error=str(e)[:200])
        _cb_record_failure(key)
        return None
    if result is None:
        _cb_record_failure(key)
    else:
        _cb_record_success(key)
    return result


class NflDataPyAdapter:
    available = _AVAILABLE

    # ---- raw frame accessors -------------------------------------------------

    async def weekly_df(self, season: int):
        """Weekly player stats (legacy nfl_data_py schema).

        Reads nflverse's ``stats_player`` release first: nfl_data_py still
        points at ``player_stats/``, which nflverse stopped publishing after
        2024 (2025+ → 404). See ``nflverse_stats`` for the full story.
        """
        df = await _run_direct(
            nflverse_stats.load_weekly, season,
            current=season >= _current_season(), fn_name="weekly_direct",
        )
        if df is not None and len(df):
            return df
        return await _run_sync_safe(nfl.import_weekly_data, [season], fn_name="weekly")

    async def seasonal_df(self, season: int):
        """Seasonal player stats, rebuilt from the weekly release (same columns
        as ``nfl_data_py.import_seasonal_data``), legacy loader as fallback."""
        wk = await self.weekly_df(season)
        if wk is not None and len(wk) and "player_id" in wk.columns:
            try:
                out = nflverse_stats.seasonal_from_weekly(wk, "REG")
                if out is not None and len(out):
                    return out
            except Exception as e:  # noqa: BLE001
                log.warning("seasonal_from_weekly_failed", season=season, error=str(e)[:160])
        return await _run_sync_safe(nfl.import_seasonal_data, [season], fn_name="seasonal")

    async def schedules_all_df(self):
        """Every season's schedule from nflverse games.csv (closing lines,
        scores, starting QB ids, roof/location). None on failure."""
        return await _run_direct(nflverse_stats.load_schedules, fn_name="schedules_all")

    async def rosters_df(self, season: int):
        return await _run_sync_safe(nfl.import_seasonal_rosters, [season], fn_name="rosters")

    async def schedules_df(self, season: int):
        """One season of the nflverse release schedule.

        ``nfl_data_py.import_schedules`` downloads
        ``http://www.habitatring.com/games.csv`` (HTTP 500, earlier 404) and
        is not called. A failed release read serves the last good frame, in
        memory or on disk, and logs a warning. With no cached frame, this
        returns an empty frame and logs a warning.
        """
        full = await _run_direct(_release_schedule, fn_name="schedules_release")
        if _usable_schedule_frame(full):
            _remember_schedule_frame(full)
            return _filter_schedule_season(full, season)
        cached = _cached_schedule_frame()
        if _usable_schedule_frame(cached):
            filtered = _filter_schedule_season(cached, season)
            log.warning(
                "schedules_release_cached",
                fn="schedules",
                season=int(season),
                rows=len(filtered),
                error="release fetch failed; serving cached schedule",
            )
            return filtered
        log.warning(
            "schedules_release_empty",
            fn="schedules",
            season=int(season),
            error="release fetch failed; no cached schedule",
        )
        return pd.DataFrame()

    async def ids_df(self):
        """Cross-provider id crosswalk (gsis_id ↔ sleeper_id ↔ espn_id …).

        Used to backfill Player.gsis_id after Sleeper syncs — Sleeper's own
        gsis_id field is null for many players and whitespace-padded for
        others, so the crosswalk is the reliable source."""
        return await _run_sync_safe(nfl.import_ids, fn_name="ids")

    async def snap_counts_df(self, season: int):
        """Weekly snap counts (offense_snaps / offense_pct per player-game).

        Feeds the model-inputs layer's snap-rate baselines. Best-effort like
        every other frame — None on failure."""
        return await _run_sync_safe(nfl.import_snap_counts, [season], fn_name="snap_counts")

    async def injuries_df(self, season: int):
        """Official NFL injury report, one row per player-week.

        The columns that matter for the context layer are ``report_status``
        (Out / Doubtful / Questionable — the game-status tag) and the practice
        participation fields (``practice_status`` / the Wed-Thu-Fri sequence).
        The participation *trajectory* is the more predictive of the two and is
        why we store all three days rather than only the headline designation.

        Best-effort like every other frame — None on failure, and the
        availability provider treats None as "unreported", never as "healthy".
        """
        return await _run_sync_safe(nfl.import_injuries, [season], fn_name="injuries")

    async def depth_charts_df(self, season: int):
        """Weekly depth charts.

        Used only as a *secondary* signal for the QB layer: nflverse depth
        charts have been intermittently unavailable across seasons, and a
        posted depth chart is in any case a weaker statement about who plays
        than the snap and attempt counts. See ``qb_adjustment_service``, which
        derives the pecking order from usage first and consults this second.
        """
        return await _run_sync_safe(
            nfl.import_depth_charts, [season], fn_name="depth_charts")

    async def pbp_df(self, season: int):
        """Play-by-play, projected to PBP_COLUMNS to keep memory bounded.

        First call is slow (parquet download) — longer leash. Column projection
        cuts the resident frame from ~700MB-1GB to ~50-80MB per season.
        """
        return await _run_sync_safe(_import_pbp_lean, season, timeout=120.0, fn_name="pbp")

    # ---- dict variants for places that don't need DataFrames -----------------

    async def weekly_player_stats(self, season: int) -> list[dict[str, Any]]:
        df = await self.weekly_df(season)
        return df.to_dict(orient="records") if df is not None and len(df) else []

    async def seasonal_player_stats(self, season: int) -> list[dict[str, Any]]:
        df = await self.seasonal_df(season)
        return df.to_dict(orient="records") if df is not None and len(df) else []

    async def rosters(self, season: int) -> list[dict[str, Any]]:
        df = await self.rosters_df(season)
        return df.to_dict(orient="records") if df is not None and len(df) else []

    async def schedules(self, season: int) -> list[dict[str, Any]]:
        df = await self.schedules_df(season)
        return df.to_dict(orient="records") if df is not None and len(df) else []
