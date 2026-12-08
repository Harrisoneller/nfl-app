"""Bounded retention for tables that otherwise grow forever.

Why this exists: on Dec 6 2026 the 500 MB Postgres volume filled and the
database crash-looped for ~29 hours. Nothing pruned `data_sync_runs` (one row
every 30 s per live job, with error text up to 4000 chars), the news,
snapshot and telemetry tables, or non-expiring `model_artifacts`.

Design rules:

* Deletes run in small batches (`DELETE ... WHERE pk IN (SELECT pk ... LIMIT n)`),
  one transaction per batch, with a per-batch `statement_timeout` and
  `lock_timeout` on Postgres, so a prune can never hold a lock or run long.
* A per-run cap on batches bounds the work. A big backlog drains over several
  daily runs instead of one long transaction storm.
* A failed policy is logged and skipped; the others still run.
* Rows that other code depends on are protected (see `_sync_run_protected_ids`).
* Tables used for closing-line / CLV / grading history are deliberately NOT
  pruned here: odds_snapshots, player_prop_snapshots, feature_snapshots,
  sparky_*. Add a policy only with a measured need.
* Plain DELETE leaves dead tuples; autovacuum reuses that space. Returning
  space to the OS needs VACUUM FULL, which is an operator decision.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Column, delete, func, select, text, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..logging_config import get_logger
from ..models.data_sync_run import DataSyncRun
from ..models.endpoint_slo_snapshot import EndpointSloSnapshot
from ..models.experiment_event import ExperimentEvent
from ..models.model_artifact import ModelArtifact
from ..models.news import NewsItem
from ..models.team_context import PlayerAvailability, TeamContextSnapshot

log = get_logger(__name__)

# data_sync_runs.message is capped at 4000 chars on write. Finished rows older
# than the message window keep this many leading chars (status line, error type).
MESSAGE_KEEP_CHARS = 200


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_postgres(db: Session) -> bool:
    bind = db.get_bind()
    return bind.dialect.name == "postgresql"


@dataclass
class PolicyResult:
    name: str
    rows: int = 0
    batches: int = 0
    capped: bool = False
    error: str | None = None


@dataclass
class Policy:
    """One bounded prune: rows matching `where` are deleted (or trimmed)."""

    name: str
    model: type
    pk: Column
    where: Callable[[datetime, set[int]], list[Any]]
    days: Callable[[Settings], int]
    # When set, UPDATE these values instead of DELETE (column trim).
    trim: Callable[[], dict[str, Any]] | None = None
    protect: Callable[[Session], set[int]] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Batch runner
# --------------------------------------------------------------------------- #


def _run_batches(
    db: Session,
    policy: Policy,
    *,
    cutoff: datetime,
    protected: set[int],
    batch_size: int,
    max_batches: int,
    statement_timeout_ms: int,
    lock_timeout_ms: int,
    pause_seconds: float,
) -> PolicyResult:
    result = PolicyResult(policy.name)
    pg = _is_postgres(db)
    clauses = policy.where(cutoff, protected)
    pk = policy.pk
    for _ in range(max_batches):
        ids = select(pk).where(*clauses).order_by(pk).limit(batch_size)
        if policy.trim is not None:
            stmt = update(policy.model).where(pk.in_(ids)).values(**policy.trim())
        else:
            stmt = delete(policy.model).where(pk.in_(ids))
        try:
            if pg:
                # SET LOCAL lasts until this transaction ends. Values are ints
                # we built ourselves; SET cannot take bind parameters.
                db.execute(text(f"SET LOCAL statement_timeout = {int(statement_timeout_ms)}"))
                db.execute(text(f"SET LOCAL lock_timeout = {int(lock_timeout_ms)}"))
            res = db.execute(stmt.execution_options(synchronize_session=False))
            n = int(res.rowcount or 0)
            db.commit()
        except SQLAlchemyError as e:
            db.rollback()
            result.error = f"{type(e).__name__}: {str(e)[:160]}"
            log.warning("retention_batch_failed", policy=policy.name, error=result.error)
            return result
        result.rows += n
        result.batches += 1
        if n < batch_size:
            return result
        if pause_seconds > 0:
            time.sleep(pause_seconds)
    result.capped = True
    return result


# --------------------------------------------------------------------------- #
# Policies
# --------------------------------------------------------------------------- #


def _sync_run_protected_ids(db: Session) -> set[int]:
    """Newest row per domain, and newest *ok* row per domain.

    data_freshness_service reads max(finished_at) of status='ok' per domain and
    sync_run_service.last_runs reads the newest row per domain, so neither may
    be pruned away even when a job has been quiet for longer than the window.
    """
    ids: set[int] = set()
    for where in (None, DataSyncRun.status == "ok"):
        q = select(func.max(DataSyncRun.id)).group_by(DataSyncRun.domain)
        if where is not None:
            q = q.where(where)
        ids.update(int(i) for i in db.scalars(q).all() if i is not None)
    return ids


def _policies(settings: Settings) -> list[Policy]:
    s = settings
    pols: list[Policy] = []

    def add(days: int, policy: Policy) -> None:
        if days > 0:
            pols.append(policy)

    # 1) Trim big text on finished sync-run rows first, then delete old rows.
    add(
        s.retention_sync_run_message_days,
        Policy(
            name="data_sync_runs_trim_message",
            model=DataSyncRun,
            pk=DataSyncRun.id,
            where=lambda cutoff, _p: [
                DataSyncRun.started_at < cutoff,
                DataSyncRun.status != "running",
                func.length(DataSyncRun.message) > MESSAGE_KEEP_CHARS,
            ],
            days=lambda st: st.retention_sync_run_message_days,
            trim=lambda: {"message": func.substr(DataSyncRun.message, 1, MESSAGE_KEEP_CHARS)},
        ),
    )
    add(
        s.retention_sync_run_days,
        Policy(
            name="data_sync_runs_delete",
            model=DataSyncRun,
            pk=DataSyncRun.id,
            where=lambda cutoff, protected: [
                DataSyncRun.started_at < cutoff,
                *([DataSyncRun.id.notin_(protected)] if protected else []),
            ],
            days=lambda st: st.retention_sync_run_days,
            protect=_sync_run_protected_ids,
        ),
    )
    # 2) Artifacts: only rows whose TTL ran out long ago. Optionally also very
    # old rows that never expire (off by default: completed-season artifacts
    # are expensive to recompute and the key space is bounded).
    add(
        s.retention_artifact_expired_days,
        Policy(
            name="model_artifacts_expired",
            model=ModelArtifact,
            pk=ModelArtifact.id,
            where=lambda cutoff, _p: [
                ModelArtifact.valid_until.isnot(None),
                ModelArtifact.valid_until < cutoff,
            ],
            days=lambda st: st.retention_artifact_expired_days,
        ),
    )
    add(
        s.retention_artifact_max_age_days,
        Policy(
            name="model_artifacts_stale_no_ttl",
            model=ModelArtifact,
            pk=ModelArtifact.id,
            where=lambda cutoff, _p: [
                ModelArtifact.valid_until.is_(None),
                ModelArtifact.updated_at < cutoff,
            ],
            days=lambda st: st.retention_artifact_max_age_days,
        ),
    )
    # 3) Telemetry and feeds.
    add(
        s.retention_endpoint_slo_days,
        Policy(
            name="endpoint_slo_snapshots",
            model=EndpointSloSnapshot,
            pk=EndpointSloSnapshot.id,
            where=lambda cutoff, _p: [EndpointSloSnapshot.created_at < cutoff],
            days=lambda st: st.retention_endpoint_slo_days,
        ),
    )
    add(
        s.retention_experiment_event_days,
        Policy(
            name="experiment_events",
            model=ExperimentEvent,
            pk=ExperimentEvent.id,
            where=lambda cutoff, _p: [ExperimentEvent.created_at < cutoff],
            days=lambda st: st.retention_experiment_event_days,
        ),
    )
    add(
        s.retention_news_days,
        Policy(
            name="news_items",
            model=NewsItem,
            pk=NewsItem.id,
            where=lambda cutoff, _p: [
                func.coalesce(NewsItem.published_at, NewsItem.created_at) < cutoff
            ],
            days=lambda st: st.retention_news_days,
        ),
    )
    # 4) Append-only context snapshots (a new batch every refresh). Readers ask
    # for "latest at or before as_of", so only history older than a full season
    # of look-back is dropped.
    add(
        s.retention_context_snapshot_days,
        Policy(
            name="player_availability_snapshots",
            model=PlayerAvailability,
            pk=PlayerAvailability.id,
            where=lambda cutoff, _p: [PlayerAvailability.captured_at < cutoff],
            days=lambda st: st.retention_context_snapshot_days,
        ),
    )
    add(
        s.retention_context_snapshot_days,
        Policy(
            name="team_context_snapshots",
            model=TeamContextSnapshot,
            pk=TeamContextSnapshot.id,
            where=lambda cutoff, _p: [TeamContextSnapshot.captured_at < cutoff],
            days=lambda st: st.retention_context_snapshot_days,
        ),
    )
    return pols


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def run_retention(db: Session, *, settings: Settings | None = None) -> dict[str, Any]:
    """Run every enabled policy once. Safe to call repeatedly (idempotent)."""
    s = settings or get_settings()
    if not s.retention_enabled:
        return {"status": "disabled", "deleted": 0, "message": "retention disabled"}

    now = _now()
    results: list[PolicyResult] = []
    for policy in _policies(s):
        cutoff = now - timedelta(days=policy.days(s))
        protected: set[int] = set()
        try:
            if policy.protect is not None:
                protected = policy.protect(db)
        except SQLAlchemyError as e:
            db.rollback()
            results.append(PolicyResult(policy.name, error=f"{type(e).__name__}: {str(e)[:160]}"))
            continue
        results.append(
            _run_batches(
                db,
                policy,
                cutoff=cutoff,
                protected=protected,
                batch_size=max(1, s.retention_batch_size),
                max_batches=max(1, s.retention_max_batches_per_policy),
                statement_timeout_ms=s.retention_statement_timeout_ms,
                lock_timeout_ms=s.retention_lock_timeout_ms,
                pause_seconds=max(0.0, s.retention_batch_pause_seconds),
            )
        )

    deleted = sum(r.rows for r in results if not r.name.endswith("_trim_message"))
    trimmed = sum(r.rows for r in results if r.name.endswith("_trim_message"))
    errors = [f"{r.name}: {r.error}" for r in results if r.error]
    capped = [r.name for r in results if r.capped]
    summary = ", ".join(f"{r.name}={r.rows}" for r in results if r.rows) or "nothing to prune"
    if capped:
        summary += f"; capped (more next run): {','.join(capped)}"
    if errors:
        summary += f"; errors: {'; '.join(errors)}"
    log.info(
        "retention_done",
        deleted=deleted,
        trimmed=trimmed,
        capped=capped,
        errors=len(errors),
    )
    return {
        "status": "error" if errors and not deleted and not trimmed else "ok",
        "deleted": deleted,
        "trimmed": trimmed,
        "policies": {r.name: r.rows for r in results},
        "message": summary[:3500],
    }
