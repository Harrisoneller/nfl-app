"""ESPN refusals (403/429) are not retried and trigger a scoreboard cooldown."""
from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.adapters.data.espn import ESPNBlockedError, ESPNScoreboardAdapter
from app.jobs import scheduler
from app.models.game import Game
from app.models.team import Team
from app.services import scores_service, sync_run_service


def _adapter(handler) -> ESPNScoreboardAdapter:
    adapter = ESPNScoreboardAdapter(base_url="https://espn.test/nfl")
    adapter.client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return adapter


@pytest.fixture(autouse=True)
def _no_retry_sleep(monkeypatch):
    async def _nap(_seconds: float) -> None:
        return None

    monkeypatch.setattr(ESPNScoreboardAdapter._get.retry, "sleep", _nap)
    scores_service._espn_blocked_until = None
    yield
    scores_service._espn_blocked_until = None


@pytest.mark.parametrize("status", [403, 429])
def test_refusal_raises_blocked_without_retry(status):
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(status)

    adapter = _adapter(handler)
    with pytest.raises(ESPNBlockedError) as err:
        asyncio.run(adapter.fetch_current_scoreboard())
    assert err.value.status_code == status
    assert len(calls) == 1


def test_server_error_is_still_retried():
    codes = iter([503, 200])
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        code = next(codes)
        calls.append(code)
        return httpx.Response(code, json={"events": []})

    events = asyncio.run(_adapter(handler).fetch_current_scoreboard())
    assert events == []
    assert calls == [503, 200]


def test_not_found_is_not_retried():
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(404)

    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(_adapter(handler).fetch_current_scoreboard())
    assert len(calls) == 1


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", future=True)
    Team.__table__.create(bind=engine)
    Game.__table__.create(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)()
    scores_service._last_espn_fetch_at = None
    try:
        yield session
    finally:
        session.close()
        scores_service._last_espn_fetch_at = None
        engine.dispose()


class _BlockedAdapter:
    async def fetch_current_scoreboard(self):
        raise ESPNBlockedError(403, "https://espn.test/nfl/scoreboard")

    async def aclose(self):
        return None


class _EmptyAdapter:
    async def fetch_current_scoreboard(self):
        return []

    async def aclose(self):
        return None


def test_refresh_sets_cooldown_on_refusal_and_success_clears_it(db, monkeypatch):
    monkeypatch.setattr(scores_service, "ESPNScoreboardAdapter", _BlockedAdapter)
    assert not scores_service.espn_cooldown_active()
    with pytest.raises(ESPNBlockedError):
        asyncio.run(scores_service.refresh_scoreboard(db, force=True))
    assert scores_service.espn_cooldown_active()
    later = scores_service._now() + scores_service.ESPN_BLOCK_COOLDOWN + timedelta(seconds=1)
    assert not scores_service.espn_cooldown_active(later)

    monkeypatch.setattr(scores_service, "ESPNScoreboardAdapter", _EmptyAdapter)
    asyncio.run(scores_service.refresh_scoreboard(db, force=True))
    assert not scores_service.espn_cooldown_active()


def test_job_skips_run_during_cooldown_and_swallows_refusal(monkeypatch):
    runs: list[str] = []

    async def fake_run_job(domain, job, **_kw):
        runs.append(domain)
        raise ESPNBlockedError(403, "https://espn.test/nfl/scoreboard")

    monkeypatch.setattr(sync_run_service, "run_job", fake_run_job)

    asyncio.run(scheduler._job_refresh_scores())  # refusal swallowed, no traceback
    assert runs == ["scores"]

    scores_service._espn_blocked_until = scores_service._now() + timedelta(minutes=5)
    asyncio.run(scheduler._job_refresh_scores())  # cooldown: no run, no error row
    assert runs == ["scores"]
