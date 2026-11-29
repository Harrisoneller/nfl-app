"""H2H resolves a current-week meeting from the nflverse schedule release.

``nfl_data_py.import_schedules`` still reads habitatring.com/games.csv, which
404s. The week slate already has the game because it reads the games table.
These tests use a fixture shaped like the 2026 week-12 release and never call
that dead URL.
"""
from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd
import pytest

from app.adapters.data import nfl_data_py_adapter as adapter_mod
from app.adapters.data import nflverse_stats
from app.adapters.data.nfl_data_py_adapter import NflDataPyAdapter, nfl
from app.services import betting_service, h2h_service

WEEK12 = datetime(2026, 11, 29, 15, tzinfo=UTC)
WEEK7 = datetime(2026, 10, 26, 12, tzinfo=UTC)
WEEK1 = datetime(2026, 9, 13, 15, tzinfo=UTC)


def _rows() -> list[dict]:
    return [
        # Preseason week numbers overlap the regular season. They are not the meeting.
        {
            "game_id": "2026_01_PHI_DAL_PRE",
            "season": 2026,
            "game_type": "PRE",
            "week": 1,
            "gameday": "2026-08-15",
            "gametime": "16:00",
            "home_team": "DAL",
            "away_team": "PHI",
            "home_score": 10,
            "away_score": 7,
            "stadium": "AT&T Stadium",
            "location": "Home",
        },
        {
            "game_id": "2026_01_BUF_KC",
            "season": 2026,
            "game_type": "REG",
            "week": 1,
            "gameday": "2026-09-13",
            "gametime": "13:00",
            "home_team": "KC",
            "away_team": "BUF",
            "home_score": None,
            "away_score": None,
            "stadium": "Arrowhead",
            "location": "Home",
        },
        {
            "game_id": "2026_07_DAL_PHI",
            "season": 2026,
            "game_type": "REG",
            "week": 7,
            "gameday": "2026-10-26",
            "gametime": "20:15",
            "home_team": "PHI",
            "away_team": "DAL",
            "home_score": None,
            "away_score": None,
            "stadium": "Lincoln Financial Field",
            "location": "Home",
        },
        {
            "game_id": "2026_12_PHI_DAL",
            "season": 2026,
            "game_type": "REG",
            "week": 12,
            "gameday": "2026-11-26",
            "gametime": "16:30",
            "home_team": "DAL",
            "away_team": "PHI",
            "home_score": 38,
            "away_score": 39,
            "stadium": "AT&T Stadium",
            "location": "Home",
        },
        {
            "game_id": "2026_12_GB_LA",
            "season": 2026,
            "game_type": "REG",
            "week": 12,
            "gameday": "2026-11-25",
            "gametime": "20:00",
            "home_team": "LA",
            "away_team": "GB",
            "home_score": 26,
            "away_score": 13,
            "stadium": "SoFi Stadium",
            "location": "Home",
        },
        {
            "game_id": "2026_12_NYG_IND",
            "season": 2026,
            "game_type": "REG",
            "week": 12,
            "gameday": "2026-11-29",
            "gametime": "13:00",
            "home_team": "IND",
            "away_team": "NYG",
            "home_score": None,
            "away_score": None,
            "stadium": "Lucas Oil Stadium",
            "location": "Home",
        },
        {
            "game_id": "2024_16_PHI_DAL",
            "season": 2024,
            "game_type": "REG",
            "week": 16,
            "gameday": "2024-12-29",
            "gametime": "16:25",
            "home_team": "DAL",
            "away_team": "PHI",
            "home_score": 7,
            "away_score": 41,
            "spread_line": 7.5,
            "total_line": 43.5,
            "stadium": "AT&T Stadium",
            "location": "Home",
        },
    ]


def _patch(monkeypatch: pytest.MonkeyPatch, rows: list[dict] | None = None) -> dict[str, int]:
    calls = {"legacy": 0}
    frame = pd.DataFrame(rows if rows is not None else _rows())

    def _release():
        return frame.copy()

    def _legacy(years):
        calls["legacy"] += 1
        raise AssertionError(f"habitatring import_schedules({years}) must not run")

    monkeypatch.setattr(nflverse_stats, "load_schedules", _release)
    monkeypatch.setattr(nfl, "import_schedules", _legacy)
    return calls


def _assert_no_market_math(payload: dict) -> None:
    blob = str(payload).lower()
    assert "cover_prob" not in blob
    assert "over_prob" not in blob
    assert "under_prob" not in blob
    assert "'edge'" not in blob


@pytest.mark.asyncio
async def test_week12_meeting_either_order_is_the_real_game(monkeypatch):
    calls = _patch(monkeypatch)
    for away, home in (("DAL", "PHI"), ("PHI", "DAL")):
        meeting = await h2h_service._scheduled_meeting(2026, away, home, now=WEEK12)
        assert meeting is not None
        assert meeting["hypothetical"] is False
        assert meeting["neutral_site"] is False
        assert meeting["game_id"] == "2026_12_PHI_DAL"
        assert meeting["week"] == 12
        assert meeting["home_team"] == "DAL"
        assert meeting["away_team"] == "PHI"
        assert meeting["gameday"] == "2026-11-26"
        assert meeting["gametime"] == "16:30"
        # 4:30 PM EST, not 16:30 labeled as UTC.
        assert meeting["kickoff"] == "2026-11-26T21:30:00+00:00"
        assert meeting["start_time"] == meeting["kickoff"]
        assert meeting["played"] is True
        assert meeting["home_score"] == 38
        assert meeting["away_score"] == 39
        assert meeting["game_id"] != "2026_07_DAL_PHI"
        assert meeting["game_id"] != "2026_01_PHI_DAL_PRE"
        _assert_no_market_math(meeting)
    assert calls["legacy"] == 0


@pytest.mark.asyncio
async def test_rams_abbreviation_matches_either_order(monkeypatch):
    """The release still says LA. The week page links LAR."""
    _patch(monkeypatch)
    for a, b in (("GB", "LAR"), ("LAR", "GB"), ("GB", "LA"), ("LA", "GB")):
        meeting = await h2h_service._scheduled_meeting(2026, a, b, now=WEEK12)
        assert meeting is not None
        assert meeting["hypothetical"] is False
        assert meeting["game_id"] == "2026_12_GB_LA"
        assert meeting["home_team"] == "LAR"
        assert meeting["away_team"] == "GB"
        # 8:00 PM EST is 01:00 UTC the next day.
        assert meeting["kickoff"] == "2026-11-26T01:00:00+00:00"


@pytest.mark.asyncio
async def test_single_week12_game_resolves_with_sunday_kickoff(monkeypatch):
    _patch(monkeypatch)
    meeting = await h2h_service._scheduled_meeting(2026, "IND", "NYG", now=WEEK12)
    assert meeting is not None
    assert meeting["hypothetical"] is False
    assert meeting["game_id"] == "2026_12_NYG_IND"
    assert meeting["home_team"] == "IND"
    assert meeting["away_team"] == "NYG"
    assert meeting["played"] is False
    # 1:00 PM EST.
    assert meeting["kickoff"] == "2026-11-29T18:00:00+00:00"


@pytest.mark.asyncio
async def test_during_the_earlier_meeting_that_game_is_the_one(monkeypatch):
    """Week 7 is current on Oct 26, so the later Thanksgiving game is not it."""
    rows = _rows()
    for row in rows:
        if row["game_id"] == "2026_07_DAL_PHI":
            row["home_score"] = None
            row["away_score"] = None
    _patch(monkeypatch, rows)
    meeting = await h2h_service._scheduled_meeting(2026, "PHI", "DAL", now=WEEK7)
    assert meeting is not None
    assert meeting["game_id"] == "2026_07_DAL_PHI"
    assert meeting["week"] == 7
    assert meeting["home_team"] == "PHI"
    assert meeting["away_team"] == "DAL"
    assert meeting["hypothetical"] is False
    assert meeting["kickoff"] == "2026-10-27T00:15:00+00:00"


@pytest.mark.asyncio
async def test_previous_meeting_still_resolves_when_it_is_the_only_one(monkeypatch):
    rows = [r for r in _rows() if r["game_id"] != "2026_12_PHI_DAL"]
    for row in rows:
        if row["game_id"] == "2026_07_DAL_PHI":
            row["home_score"] = 21
            row["away_score"] = 38
    _patch(monkeypatch, rows)
    meeting = await h2h_service._scheduled_meeting(2026, "DAL", "PHI", now=WEEK12)
    assert meeting is not None
    assert meeting["hypothetical"] is False
    assert meeting["game_id"] == "2026_07_DAL_PHI"
    assert meeting["week"] == 7
    assert meeting["played"] is True
    assert meeting["home_score"] == 21
    assert meeting["away_score"] == 38


@pytest.mark.asyncio
async def test_september_kickoff_is_eastern_daylight_not_utc(monkeypatch):
    _patch(monkeypatch)
    meeting = await h2h_service._scheduled_meeting(2026, "BUF", "KC", now=WEEK1)
    assert meeting is not None
    assert meeting["game_id"] == "2026_01_BUF_KC"
    # 1:00 PM EDT is 17:00 UTC. The old label was 13:00Z.
    assert meeting["kickoff"] == "2026-09-13T17:00:00+00:00"
    assert meeting["kickoff"] != "2026-09-13T13:00:00+00:00"


@pytest.mark.asyncio
async def test_unscheduled_pair_is_missing(monkeypatch):
    calls = _patch(monkeypatch)
    assert await h2h_service._scheduled_meeting(2026, "BUF", "DAL", now=WEEK12) is None
    assert calls["legacy"] == 0


@pytest.mark.asyncio
async def test_schedules_df_reads_the_release_for_a_prior_season(monkeypatch):
    calls = _patch(monkeypatch)
    df = await NflDataPyAdapter().schedules_df(2024)
    assert df is not None
    assert list(df["game_id"]) == ["2024_16_PHI_DAL"]
    assert calls["legacy"] == 0
    empty = await NflDataPyAdapter().schedules_df(2019)
    assert empty is not None and len(empty) == 0
    assert calls["legacy"] == 0


@pytest.mark.asyncio
async def test_schedules_df_does_not_call_habitatring_when_the_release_is_missing(
    monkeypatch, tmp_path,
):
    """A missing release used to download habitatring. It must not."""
    warnings: list[str] = []

    def _missing():
        return None

    def _legacy(years):
        raise AssertionError(f"habitatring import_schedules({years}) must not run")

    monkeypatch.setattr(nflverse_stats, "load_schedules", _missing)
    monkeypatch.setattr(nfl, "import_schedules", _legacy)
    monkeypatch.setattr(adapter_mod, "_last_good_schedules", None)
    monkeypatch.setattr(adapter_mod, "_last_schedule_source_id", None)
    monkeypatch.setattr(
        adapter_mod, "_schedule_cache_path", lambda: tmp_path / "schedules_release.csv",
    )
    monkeypatch.setattr(
        adapter_mod.log, "warning", lambda event, **_kw: warnings.append(event),
    )
    adapter_mod._recent_failures.pop("schedules_release:", None)
    adapter_mod._cooldown_until.pop("schedules_release:", None)

    df = await NflDataPyAdapter().schedules_df(2024)
    assert df is not None and len(df) == 0
    assert "schedules_release_empty" in warnings


@pytest.mark.asyncio
async def test_prior_season_history_still_finds_the_meeting(monkeypatch):
    calls = _patch(monkeypatch)
    monkeypatch.setattr(h2h_service, "latest_completed_season", lambda: 2025)
    seasons = list(range(2018, 2026))
    betting_service.cache.delete(
        "completed_games_with_lines:" + ",".join(str(s) for s in seasons)
    )
    history = await h2h_service._historical_h2h("DAL", "PHI", n_seasons=8)
    assert history["b_wins"] == 1
    assert history["a_wins"] == 0
    assert history["games"][0]["season"] == 2024
    assert history["games"][0]["home_team"] == "DAL"
    assert history["games"][0]["away_team"] == "PHI"
    assert history["games"][0]["winner"] == "PHI"
    assert calls["legacy"] == 0
    _assert_no_market_math(history)
