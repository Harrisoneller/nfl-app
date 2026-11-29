"""Schedule release failures stay loud and never call habitatring.

``nfl_data_py.import_schedules`` downloads http://www.habitatring.com/games.csv.
That host is down. ``schedules_df`` reads the nflverse release and, if that
read fails, serves the last good frame.
"""
from __future__ import annotations

import pandas as pd
import pytest

from app.adapters.data import nfl_data_py_adapter as adapter_mod
from app.config import get_settings
from app.jobs import scheduler as scheduler_mod
from app.services import scores_service

_RELEASE = pd.DataFrame([
    {
        "season": 2025,
        "game_id": "2025_01_BUF_KC",
        "week": 1,
        "home_team": "KC",
        "away_team": "BUF",
        "home_score": 21,
        "away_score": 17,
    },
    {
        "season": 2024,
        "game_id": "2024_01_DAL_PHI",
        "week": 1,
        "home_team": "PHI",
        "away_team": "DAL",
        "home_score": 24,
        "away_score": 20,
    },
])


@pytest.fixture
def schedule_cache(monkeypatch, tmp_path):
    """Keep last-good frames off the real home-directory cache and the breaker."""
    monkeypatch.setattr(adapter_mod, "_last_good_schedules", None)
    monkeypatch.setattr(adapter_mod, "_last_schedule_source_id", None)
    monkeypatch.setattr(
        adapter_mod, "_schedule_cache_path", lambda: tmp_path / "schedules_release.csv",
    )
    adapter_mod._recent_failures.pop("schedules_release:", None)
    adapter_mod._cooldown_until.pop("schedules_release:", None)
    yield
    adapter_mod._recent_failures.pop("schedules_release:", None)
    adapter_mod._cooldown_until.pop("schedules_release:", None)


def _block_habitatring(monkeypatch) -> dict[str, list]:
    """Fail the test if the habitatring downloader or URL is used."""
    seen: dict[str, list] = {"import_schedules": [], "read_csv": []}

    def import_schedules(*args, **kwargs):
        seen["import_schedules"].append((args, kwargs))
        raise AssertionError("habitatring import_schedules must not be called")

    original_read_csv = pd.read_csv

    def read_csv(path, *args, **kwargs):
        text = str(path)
        seen["read_csv"].append(text)
        if "habitatring" in text.lower():
            raise AssertionError(f"habitatring url: {text}")
        return original_read_csv(path, *args, **kwargs)

    monkeypatch.setattr(adapter_mod.nfl, "import_schedules", import_schedules)
    monkeypatch.setattr(adapter_mod.pd, "read_csv", read_csv)
    return seen


def _warnings(monkeypatch) -> list[tuple[str, dict]]:
    found: list[tuple[str, dict]] = []

    def warning(event, **kwargs):
        found.append((event, kwargs))

    monkeypatch.setattr(adapter_mod.log, "warning", warning)
    return found


@pytest.mark.asyncio
@pytest.mark.usefixtures("schedule_cache")
async def test_release_failure_serves_cached_frame_and_never_calls_habitatring(monkeypatch):
    seen = _block_habitatring(monkeypatch)
    warnings = _warnings(monkeypatch)
    state = {"n": 0}

    def release():
        state["n"] += 1
        if state["n"] == 1:
            return _RELEASE.copy()
        return None

    monkeypatch.setattr(adapter_mod, "_release_schedule", release)
    adapter = adapter_mod.NflDataPyAdapter()

    first = await adapter.schedules_df(2025)
    assert list(first["game_id"]) == ["2025_01_BUF_KC"]
    assert seen["import_schedules"] == []
    assert not any("habitatring" in path.lower() for path in seen["read_csv"])
    assert adapter_mod._schedule_cache_path().is_file()

    # In-process last-good frame.
    second = await adapter.schedules_df(2025)
    assert list(second["game_id"]) == ["2025_01_BUF_KC"]

    # Process restart: memory empty, disk still has the frame.
    adapter_mod._last_good_schedules = None
    adapter_mod._last_schedule_source_id = None
    third = await adapter.schedules_df(2025)
    assert list(third["game_id"]) == ["2025_01_BUF_KC"]

    cached_warnings = [kw for event, kw in warnings if event == "schedules_release_cached"]
    assert len(cached_warnings) == 2
    assert all(kw.get("fn") == "schedules" for kw in cached_warnings)
    assert all(kw.get("season") == 2025 for kw in cached_warnings)
    assert all("serving cached schedule" in str(kw.get("error")) for kw in cached_warnings)
    assert seen["import_schedules"] == []
    assert not any("habitatring" in path.lower() for path in seen["read_csv"])


@pytest.mark.asyncio
@pytest.mark.usefixtures("schedule_cache")
async def test_release_failure_without_cache_warns_and_returns_empty(monkeypatch):
    seen = _block_habitatring(monkeypatch)
    warnings = _warnings(monkeypatch)
    monkeypatch.setattr(adapter_mod, "_release_schedule", lambda: None)

    df = await adapter_mod.NflDataPyAdapter().schedules_df(2025)
    assert df is not None and len(df) == 0
    assert seen["import_schedules"] == []
    assert any(
        event == "schedules_release_empty"
        and kw.get("fn") == "schedules"
        and kw.get("season") == 2025
        and "no cached schedule" in str(kw.get("error"))
        for event, kw in warnings
    )


@pytest.mark.asyncio
async def test_refresh_season_schedule_warns_on_zero_rows(monkeypatch):
    warnings: list[tuple[str, dict]] = []

    def warning(event, **kwargs):
        warnings.append((event, kwargs))

    async def schedules(_season):
        return []

    monkeypatch.setattr(scores_service.log, "warning", warning)
    monkeypatch.setattr(scores_service._nfl_data, "schedules", schedules)

    assert await scores_service.refresh_season_schedule(None, 2026) == 0
    assert ("season_schedule_empty", 2026, 0) in [
        (event, kw.get("season"), kw.get("games")) for event, kw in warnings
    ]


@pytest.mark.asyncio
async def test_derive_log_includes_schedules(monkeypatch):
    infos: list[tuple[str, dict]] = []

    def info(event, **kwargs):
        infos.append((event, kwargs))

    async def sync_all(_db):
        return 12

    async def materialize(_db):
        return {"teams": 1, "players": 2}

    async def metric(_db):
        return {"team_rows": 3, "player_rows": 4}

    async def elo(_db):
        return 5

    async def profiles(_db):
        return {"teams": 6}

    async def predictions(_db):
        return {"status": "ok", "season": "2026"}

    async def h2h(_db):
        return 7

    monkeypatch.setattr(scheduler_mod.log, "info", info)
    monkeypatch.setattr(scheduler_mod, "_sync_schedules_all", sync_all)
    monkeypatch.setattr(scheduler_mod, "_materialize_nflverse", materialize)
    monkeypatch.setattr(scheduler_mod, "_sync_metric_index", metric)
    monkeypatch.setattr(scheduler_mod, "_rebuild_elo", elo)
    monkeypatch.setattr(scheduler_mod, "_build_profiles", profiles)
    monkeypatch.setattr(scheduler_mod, "_warmup_predictions", predictions)
    monkeypatch.setattr(scheduler_mod, "_warmup_h2h", h2h)

    result = await scheduler_mod._daily_derive_pipeline(None)
    assert "schedules=12" in result["message"]
    logged = [kw for event, kw in infos if event == "derive_pipeline_complete"]
    assert len(logged) == 1
    assert logged[0]["schedules"] == 12
    assert "schedules=12" in logged[0]["message"]


def test_boot_schedules_current_tolerates_a_short_misfire(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "boot_warmup_level", "minimal")
    monkeypatch.setattr(settings, "app_role", "worker")
    monkeypatch.setattr(scheduler_mod.AsyncIOScheduler, "start", lambda self, *a, **k: None)
    scheduler_mod._scheduler = None
    try:
        scheduler_mod.start_scheduler()
        sched = scheduler_mod._scheduler
        assert sched is not None
        job = sched.get_job("boot_schedules_current")
        assert job is not None
        # Explicit grace is stored before start. The 1s default is applied
        # only once the scheduler is running, which is what skipped a ~2s miss.
        assert job.misfire_grace_time == 30
    finally:
        scheduler_mod._scheduler = None
