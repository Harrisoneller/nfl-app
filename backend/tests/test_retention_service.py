"""Bounded retention: batching, protected rows, trims, error isolation, scheduling."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.jobs import scheduler as scheduler_mod
from app.models.data_sync_run import DataSyncRun
from app.models.endpoint_slo_snapshot import EndpointSloSnapshot
from app.models.news import NewsItem
from app.models.team_context import PlayerAvailability, TeamContextSnapshot
from app.services import retention_service
from app.services.retention_service import MESSAGE_KEEP_CHARS, run_retention

NOW = datetime.now(timezone.utc)


def _ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


# model_artifacts / experiment_events use Postgres JSONB, which SQLite cannot
# compile, so those two tables are created with raw DDL (same column names).
_RAW_DDL = [
    """CREATE TABLE model_artifacts (
        id INTEGER PRIMARY KEY, kind TEXT, key TEXT, payload TEXT,
        valid_until TIMESTAMP, created_at TIMESTAMP, updated_at TIMESTAMP)""",
    """CREATE TABLE experiment_events (
        id INTEGER PRIMARY KEY, experiment_key TEXT, variant TEXT, event_type TEXT,
        session_id TEXT, page TEXT, card_key TEXT, payload TEXT, created_at TIMESTAMP)""",
]


@pytest.fixture()
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    for model in (DataSyncRun, EndpointSloSnapshot, NewsItem, PlayerAvailability, TeamContextSnapshot):
        model.__table__.create(engine)
    with engine.begin() as conn:
        for ddl in _RAW_DDL:
            conn.execute(text(ddl))
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def cfg():
    s = get_settings().model_copy(
        update={
            "retention_enabled": True,
            "retention_batch_size": 10,
            "retention_max_batches_per_policy": 50,
            "retention_batch_pause_seconds": 0.0,
        }
    )
    return s


def _run(domain, days_ago, status="ok", message=None):
    t = _ago(days_ago)
    return DataSyncRun(
        domain=domain, status=status, started_at=t, finished_at=t, message=message,
        rows_affected=1,
    )


def _count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def test_disabled_is_a_noop(db, cfg):
    db.add(_run("scores", 400))
    db.commit()
    out = run_retention(db, settings=cfg.model_copy(update={"retention_enabled": False}))
    assert out["status"] == "disabled"
    assert _count(db, DataSyncRun) == 1


def test_sync_runs_delete_old_in_batches_and_keep_recent(db, cfg):
    db.add_all([_run("scores", 40) for _ in range(35)])  # old, 4 batches of 10
    db.add_all([_run("scores", 1) for _ in range(5)])  # recent
    db.commit()
    out = run_retention(db, settings=cfg)
    assert out["policies"]["data_sync_runs_delete"] == 35
    # Newest row and newest ok row per domain are protected; both are recent here.
    assert _count(db, DataSyncRun) == 5


def test_sync_runs_keep_latest_and_latest_ok_per_domain(db, cfg):
    # 'news' went quiet 60 days ago: its newest row and newest ok row must survive.
    db.add_all([_run("news", 90), _run("news", 70), _run("news", 60, status="error")])
    db.add_all([_run("odds", 80, status="error"), _run("odds", 75, status="error")])
    db.commit()
    run_retention(db, settings=cfg)
    rows = db.execute(
        select(DataSyncRun.domain, DataSyncRun.status).order_by(DataSyncRun.id)
    ).all()
    assert ("news", "ok") in rows and ("news", "error") in rows
    assert sum(1 for d, _ in rows if d == "news") == 2  # the 90-day ok row is gone
    assert sum(1 for d, _ in rows if d == "odds") == 1  # newest only; no ok row exists


def test_running_rows_not_trimmed_and_old_messages_trimmed(db, cfg):
    long = "x" * 4000
    db.add_all(
        [
            _run("a", 10, message=long),  # old finished -> trimmed
            _run("a", 0.1, message=long),  # recent -> untouched
            _run("b", 10, status="running", message=long),  # running -> untouched
            _run("c", 10, message="short"),  # short -> untouched
        ]
    )
    db.commit()
    run_retention(db, settings=cfg)
    msgs = {r.id: r.message for r in db.scalars(select(DataSyncRun)).all()}
    lens = sorted(len(m) for m in msgs.values())
    assert lens == [5, MESSAGE_KEEP_CHARS, 4000, 4000]


def test_other_policies_only_touch_old_rows(db, cfg):
    db.add_all(
        [
            EndpointSloSnapshot(
                endpoint_key="k", method="GET", status_bucket="2xx", sample_size=1,
                p50_ms=1, p95_ms=1, p99_ms=1, cache_hit_rate=0,
                window_started_at=_ago(d), window_ended_at=_ago(d), created_at=_ago(d),
            )
            for d in (30, 20, 1)
        ]
        + [
            NewsItem(id="old", source="rss", source_label="x", title="t", link="l",
                     published_at=_ago(200)),
            NewsItem(id="old-nopub", source="rss", source_label="x", title="t", link="l",
                     published_at=None, created_at=_ago(200)),
            NewsItem(id="new", source="rss", source_label="x", title="t", link="l",
                     published_at=_ago(1)),
        ]
    )
    db.execute(text("INSERT INTO model_artifacts (kind,key,valid_until) VALUES "
                    "('a','expired',:old),('a','fresh',:future),('a','forever',NULL)"),
               {"old": _ago(30), "future": NOW + timedelta(days=1)})
    db.execute(text("INSERT INTO experiment_events (experiment_key,variant,event_type,session_id,created_at) "
                    "VALUES ('e','v','view','s',:old),('e','v','view','s',:new)"),
               {"old": _ago(200), "new": _ago(1)})
    db.commit()
    out = run_retention(db, settings=cfg)
    assert _count(db, EndpointSloSnapshot) == 1
    assert sorted(db.scalars(select(NewsItem.id)).all()) == ["new"]
    assert sorted(r[0] for r in db.execute(text("SELECT key FROM model_artifacts"))) == [
        "forever", "fresh"
    ]
    assert db.scalar(text("SELECT count(*) FROM experiment_events")) == 1
    assert out["status"] == "ok"


def test_non_expiring_artifacts_only_pruned_when_max_age_set(db, cfg):
    db.execute(text("INSERT INTO model_artifacts (kind,key,valid_until,updated_at) "
                    "VALUES ('a','old',NULL,:old),('a','new',NULL,:new)"),
               {"old": _ago(400), "new": _ago(1)})
    db.commit()
    run_retention(db, settings=cfg)
    assert db.scalar(text("SELECT count(*) FROM model_artifacts")) == 2
    run_retention(db, settings=cfg.model_copy(update={"retention_artifact_max_age_days": 365}))
    assert [r[0] for r in db.execute(text("SELECT key FROM model_artifacts"))] == ["new"]


def test_batch_cap_leaves_remainder_for_next_run(db, cfg):
    db.add_all([_run("x", 90) for _ in range(40)] + [_run("x", 0.5)])
    db.commit()
    small = cfg.model_copy(update={"retention_max_batches_per_policy": 2})
    out = run_retention(db, settings=small)
    assert "capped" in out["message"]
    assert _count(db, DataSyncRun) == 21  # 20 deleted this run, 1 recent, 20 old left
    run_retention(db, settings=cfg)
    assert _count(db, DataSyncRun) == 1


def test_failed_policy_is_isolated(db, cfg, monkeypatch):
    db.add(_run("x", 90))
    db.add(_run("y", 0.1))
    db.add(NewsItem(id="old", source="rss", source_label="x", title="t", link="l",
                    published_at=_ago(200)))
    db.commit()
    db.execute(text("DROP TABLE endpoint_slo_snapshots"))  # this policy will fail
    db.commit()
    out = run_retention(db, settings=cfg)
    assert "endpoint_slo_snapshots" in out["message"] and "errors" in out["message"]
    assert _count(db, NewsItem) == 0  # later policies still ran
    assert out["status"] == "ok"


def test_postgres_statements_set_local_timeouts(monkeypatch, cfg):
    """On Postgres each batch sets statement_timeout and lock_timeout locally."""
    seen: list[str] = []

    class _Res:
        rowcount = 0

    class _Dialect:
        name = "postgresql"

    class _Bind:
        dialect = _Dialect()

    class _Sess:
        def get_bind(self):
            return _Bind()

        def execute(self, stmt, *a, **k):
            seen.append(str(stmt))
            return _Res()

        def scalars(self, *_a, **_k):
            class _S:
                def all(self):
                    return []
            return _S()

        def commit(self):
            pass

        def rollback(self):
            pass

    run_retention(_Sess(), settings=cfg)  # type: ignore[arg-type]
    assert any("SET LOCAL statement_timeout = 10000" in s for s in seen)
    assert any("SET LOCAL lock_timeout = 2000" in s for s in seen)


def test_scheduler_registers_daily_retention(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "boot_warmup_level", "none")
    monkeypatch.setattr(scheduler_mod, "is_nfl_live_period", lambda: False)
    monkeypatch.setattr(scheduler_mod.AsyncIOScheduler, "start", lambda self, *a, **k: None)
    scheduler_mod._scheduler = None
    try:
        scheduler_mod.start_scheduler()
        job = scheduler_mod._scheduler.get_job("retention_daily")
        assert job is not None and job.func is scheduler_mod._job_retention
        assert isinstance(job.trigger, CronTrigger)
        assert job.max_instances == 1 and job.coalesce is True
    finally:
        scheduler_mod._scheduler = None


def test_scheduler_skips_retention_when_disabled(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "boot_warmup_level", "none")
    monkeypatch.setattr(settings, "retention_enabled", False)
    monkeypatch.setattr(scheduler_mod, "is_nfl_live_period", lambda: False)
    monkeypatch.setattr(scheduler_mod.AsyncIOScheduler, "start", lambda self, *a, **k: None)
    scheduler_mod._scheduler = None
    try:
        scheduler_mod.start_scheduler()
        assert scheduler_mod._scheduler.get_job("retention_daily") is None
    finally:
        scheduler_mod._scheduler = None
