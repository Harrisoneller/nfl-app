"""Application configuration via Pydantic settings.

All config comes from environment variables (or a `.env` file at repo root).
Adapters and services depend on `settings`; nothing references env vars
directly so test overrides stay localized.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def _cors_www_alias(origin: str) -> str | None:
    """Return the www ↔ apex alternate for a site origin, or None if not applicable."""
    parsed = urlparse(origin)
    host = parsed.hostname
    if not host or host in ("localhost", "127.0.0.1") or host.endswith(".vercel.app"):
        return None
    port = f":{parsed.port}" if parsed.port else ""
    scheme = parsed.scheme or "https"
    if host.startswith("www."):
        return f"{scheme}://{host[4:]}{port}"
    return f"{scheme}://www.{host}{port}"


_DNS_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_VERCEL_APP_HOST = re.compile(
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+",
)


def _dns_label(value: str) -> str | None:
    label = (value or "").strip().lower()
    if _DNS_LABEL.fullmatch(label):
        return label
    return None


def _vercel_app_host(value: str) -> str | None:
    host = (value or "").strip().lower().rstrip("/").removeprefix("https://")
    if not host.endswith(".vercel.app") or not _VERCEL_APP_HOST.fullmatch(host):
        return None
    return host


def expand_cors_origins(origins: list[str]) -> list[str]:
    """Dedupe and add www/apex pairs so both https://site.com and https://www.site.com work."""
    seen: set[str] = set()
    out: list[str] = []
    for origin in origins:
        for candidate in (origin, _cors_www_alias(origin)):
            if candidate and candidate not in seen:
                seen.add(candidate)
                out.append(candidate)
    return out


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Core
    # "test" is accepted so the reset script can require an explicit
    # non-production APP_ENV. The default still applies when the variable
    # is absent; the reset script does not use that default.
    app_env: Literal["development", "test", "production"] = "development"
    # web = API only (Railway public service). worker = scheduler + ingest/derive.
    # Local dev: use worker (or two terminals with web + worker) — see RUNBOOK.
    app_role: Literal["web", "worker"] = "worker"
    log_level: str = "INFO"
    secret_key: str = "change-me"

    # Database
    database_url: str = "postgresql+psycopg://localhost/nflapp"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, v: object) -> object:
        """Railway/Heroku inject postgresql://; SQLAlchemy needs the psycopg driver."""
        if isinstance(v, str) and v.startswith("postgresql://"):
            return "postgresql+psycopg://" + v[len("postgresql://") :]
        return v
    db_pool_size: int = 20
    db_max_overflow: int = 10
    db_pool_timeout: int = 30
    # Server-side Postgres statement timeout (ms). Guards against a runaway
    # query pinning a pooled connection and cascading into pool exhaustion
    # under load. Applied ONLY on the request-serving `web` role — the
    # `worker` role runs long derive/materialize queries that must not be
    # killed mid-flight. 0 disables. Postgres-only (ignored on sqlite).
    db_statement_timeout_ms: int = 15000

    # Auth
    multi_user_mode: bool = False
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7
    # Comma-separated list of emails that are treated as admins regardless of
    # the DB `is_admin` flag. Useful when running single-user mode
    # (everyone resolves to system@local) and you want to restrict admin-only
    # routes — Sparky admin/debug, backfill, settle, etc. — to specific people
    # via Authorization: Bearer + the standard /auth flow.
    # Stored as a single string; parsed via the `admin_email_set` helper below.
    admin_emails: str = ""

    # LLM
    llm_provider: Literal["grok", "anthropic", "openai"] = "grok"
    grok_api_key: str = ""
    grok_model: str = "grok-3"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-6"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # Cost controls (USD). Conservative defaults — tighten in prod.
    ai_global_daily_budget_usd: float = 10.0
    ai_per_user_daily_budget_usd: float = 1.0
    ai_cost_per_1k_input_tokens_usd: float = 0.002   # rough Grok-equivalent
    ai_cost_per_1k_output_tokens_usd: float = 0.010

    # Rate limits (per IP)
    rate_limit_default: str = "60/minute"
    rate_limit_ai: str = "20/hour"
    rate_limit_search: str = "120/minute"
    rate_limit_auth: str = "10/minute"

    # Observability
    sentry_dsn: str = ""           # set to enable Sentry
    sentry_traces_sample_rate: float = 0.0  # 0.0 = errors only

    # Cache backend — use redis on multi-replica web tiers (shared L1 for JSON artifacts)
    cache_backend: Literal["memory", "redis"] = "memory"
    redis_url: str = "redis://localhost:6379/0"
    cache_max_entries: int = 2048

    # Data sources
    espn_base_url: str = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
    odds_api_key: str = ""
    odds_api_base: str = "https://api.the-odds-api.com/v4"

    @field_validator("odds_api_key", mode="before")
    @classmethod
    def normalize_odds_api_key(cls, v: object) -> object:
        """Strip whitespace; reject inline comments accidentally pasted into the value."""
        if not isinstance(v, str):
            return v
        key = v.strip()
        if "#" in key:
            key = key.split("#", 1)[0].strip()
        return key

    # Market-aware layer — prediction markets + fantasy ADP (all keyless, all
    # best-effort: any source failing degrades gracefully to model-only).
    kalshi_enabled: bool = True
    kalshi_api_base: str = "https://api.elections.kalshi.com/trade-api/v2"
    kalshi_nfl_series_ticker: str = "KXNFLGAME"
    adp_enabled: bool = True
    ffc_adp_base: str = "https://fantasyfootballcalculator.com/api/v1"

    # News / social
    enable_twitter: bool = False
    twitter_bearer_token: str = ""
    rss_feeds: str = (
        "https://www.espn.com/espn/rss/nfl/news,"
        "https://profootballtalk.nbcsports.com/feed/,"
        "https://www.cbssports.com/rss/headlines/nfl/"
    )
    fantasy_rss_feeds: str = (
        "https://www.fantasypros.com/nfl/rss/news.php,"
        "https://www.rotoballer.com/category/nfl/feed,"
        "https://www.fftoday.com/rss/news.xml,"
        "https://establishtherun.com/feed/"
    )

    # Scheduler (worker role only — see app_role)
    # Boot: none | minimal (seed + current-season schedule) | full (legacy dev warmups)
    boot_warmup_level: Literal["none", "minimal", "full"] = "minimal"
    schedule_scores_seconds: int = 30
    # ESPN is hit on that 30s tick when a numeric ESPN game is live, already
    # started and not final (no duration cutoff), or inside
    # score_live_lookahead_hours of a UTC kickoff. nflverse clocks are
    # Eastern times labeled UTC, so those rows cannot idle the slate. A
    # later ESPN game inside 18 hours ("near") and a quiet trusted slate
    # ("idle") no-op until these floors. Empty, unknown, or no successful
    # fetch yet stays on the fast tick.
    score_live_lookahead_hours: float = 4.0
    score_near_refresh_seconds: int = 180
    score_idle_refresh_seconds: int = 900
    # A game left in settlement_status='settling' is reclaimed after this
    # many seconds. The next scores tick grades it again and logs a warning.
    settlement_claim_ttl_seconds: int = 15 * 60
    schedule_news_seconds: int = 300

    # Bounded retention (daily worker job). Deletes run in small committed
    # batches with per-batch statement/lock timeouts. A window of 0 disables
    # that policy. Odds, prop, feature and sparky history are never pruned
    # here (closing-line / CLV / grading data).
    retention_enabled: bool = True
    retention_batch_size: int = 1000
    retention_max_batches_per_policy: int = 200
    retention_batch_pause_seconds: float = 0.05
    retention_statement_timeout_ms: int = 10_000
    retention_lock_timeout_ms: int = 2_000
    retention_sync_run_days: int = 30
    retention_sync_run_message_days: int = 3
    retention_artifact_expired_days: int = 7
    retention_artifact_max_age_days: int = 0  # non-expiring artifacts: off by default
    retention_endpoint_slo_days: int = 14
    retention_experiment_event_days: int = 90
    retention_news_days: int = 90
    retention_context_snapshot_days: int = 730  # availability + team-context history
    schedule_odds_seconds: int = 900  # deprecated for odds (cron-driven now); kept for back-compat
    # Heavy derive chain (materialize, elo, profiles, MC, awards) — UTC hours
    derive_cron_hours_utc: str = "6,18"
    # H2H prewarm only (separate from derive) — default 03:30 UTC
    h2h_cron_hours_utc: str = "3"

    # Odds budget controls — The Odds API free tier = 500 credits/mo, and each
    # pull costs (markets × regions) credits (our standard pull = 3). Only the
    # scheduled job hits the API; everything user-facing reads the DB snapshot.
    odds_refresh_hours_utc: str = "1,13"   # cron hours (UTC) for the twice-daily pull (~180 credits/mo)
    odds_min_refresh_hours: float = 6.0    # floor: skip an auto-pull if we pulled more recently than this
    odds_lookahead_days: int = 10          # offseason guard: skip auto-pull if no game kicks off within this window

    # Player-prop odds (per-event endpoint; billed per event × market-group).
    # Budget: with defaults (16 events × 1 grouped call, ≤1 pull/day near games)
    # this stays well inside a paid tier and is skipped entirely off-season
    # because there are no events inside the lookahead window.
    player_props_enabled: bool = True
    player_props_markets: str = (
        "player_pass_yds,player_pass_tds,player_rush_yds,player_rush_attempts,"
        "player_receptions,player_reception_yds,player_anytime_td"
    )
    player_props_max_events: int = 16       # cap per refresh run (one week's slate)
    player_props_min_refresh_hours: float = 12.0
    player_props_lookahead_days: int = 7    # only pull props for games this close

    # CORS — browser Origin must match allow_origins and/or cors_origin_regex (see main.py).
    # Production: set CORS_ORIGINS to extra frontend URLs, comma-separated, no trailing slash.
    cors_origins: str = "http://localhost:3000"
    # This project's own sites. Merged into the allowlist (www/apex pairs expanded).
    # Override with CORS_PRODUCTION_ORIGINS. Empty string disables the extra list.
    cors_production_origins: str = "https://statletics.io"
    # Credentialed *.vercel.app origins are an exact list, not a prefix match.
    # https://<project>.vercel.app
    # https://<project>-<team>.vercel.app
    # https://<project>-git-<branch>-<team>.vercel.app
    # https://<deployment-prefix>-<9 char id>-<team>.vercel.app
    # Lookalikes such as <project>-evil.vercel.app do not match.
    cors_vercel_project: str = "nfl-app"
    cors_vercel_team: str = "harrisonellers-projects"
    # Vercel shortens this project's deployment hostname to ``nfl-<id>-<team>``.
    # Empty disables that alternative.
    cors_vercel_deployment_prefix: str = "nfl"
    # Extra exact vercel.app hosts (comma-separated). The assigned production
    # alias is not the bare project name.
    cors_vercel_exact_hosts: str = "nfl-app-wheat.vercel.app"
    cors_allow_vercel_regex: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def normalize_cors_origins(cls, v: object) -> object:
        if not isinstance(v, str):
            return v
        parts = []
        for origin in v.split(","):
            o = origin.strip().rstrip("/")
            if o:
                parts.append(o)
        return ",".join(parts)

    @property
    def rss_feed_list(self) -> list[str]:
        return [u.strip() for u in self.rss_feeds.split(",") if u.strip()]

    @property
    def fantasy_rss_feed_list(self) -> list[str]:
        return [u.strip() for u in self.fantasy_rss_feeds.split(",") if u.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        configured = [u.strip().rstrip("/") for u in self.cors_origins.split(",") if u.strip()]
        production = [
            u.strip().rstrip("/")
            for u in self.cors_production_origins.split(",")
            if u.strip()
        ]
        return expand_cors_origins([*configured, *production])

    @property
    def cors_origin_regex(self) -> str | None:
        """Exact Vercel hosts for this project and team.

        Starlette matches with ``fullmatch``. A name that merely starts with
        the project slug, or a vercel.app host with an extra suffix, does not
        match.
        """
        if not self.cors_allow_vercel_regex:
            return None
        project = _dns_label(self.cors_vercel_project)
        team = _dns_label(self.cors_vercel_team)
        if not project or not team:
            return None
        project_re = re.escape(project)
        team_re = re.escape(team)
        branch = r"(?:[a-z0-9]+(?:-[a-z0-9]+)*)"
        parts = [
            rf"https://{project_re}\.vercel\.app",
            rf"https://{project_re}-{team_re}\.vercel\.app",
            rf"https://{project_re}-git-{branch}-{team_re}\.vercel\.app",
        ]
        prefix = _dns_label(self.cors_vercel_deployment_prefix)
        if prefix:
            parts.append(
                rf"https://{re.escape(prefix)}-[a-z0-9]{{9}}-{team_re}\.vercel\.app"
            )
        for host in self.cors_vercel_exact_hosts.split(","):
            exact = _vercel_app_host(host)
            if exact:
                parts.append(re.escape(f"https://{exact}"))
        return "(?:" + "|".join(parts) + ")"

    @property
    def cors_allows_only_localhost(self) -> bool:
        """True when no production frontend origin is configured."""
        return all(
            "localhost" in o or "127.0.0.1" in o
            for o in self.cors_origin_list
        )

    @property
    def scheduler_enabled(self) -> bool:
        return self.app_role == "worker"

    @property
    def derive_cron_hour_list(self) -> list[int]:
        out: list[int] = []
        for part in self.derive_cron_hours_utc.split(","):
            part = part.strip()
            if part.isdigit():
                h = int(part)
                if 0 <= h <= 23:
                    out.append(h)
        return out or [6, 18]

    @property
    def derive_cron_hours_expr(self) -> str:
        """Comma-separated hours for APScheduler (expects a string, not a list)."""
        return ",".join(str(h) for h in self.derive_cron_hour_list)

    @property
    def h2h_cron_hour_list(self) -> list[int]:
        out: list[int] = []
        for part in self.h2h_cron_hours_utc.split(","):
            part = part.strip()
            if part.isdigit():
                h = int(part)
                if 0 <= h <= 23:
                    out.append(h)
        return out or [3]

    @property
    def h2h_cron_hours_expr(self) -> str:
        return ",".join(str(h) for h in self.h2h_cron_hour_list)

    @property
    def admin_email_set(self) -> set[str]:
        """Lowercased, whitespace-trimmed set of admin emails from `admin_emails`.

        Returns an empty set when nothing is configured — `require_admin` then
        falls back to the DB `is_admin` flag alone. This way the gate is
        opt-in: leave `ADMIN_EMAILS` blank and behavior matches the previous
        permissive setup; set it to `you@example.com` to lock admin routes
        to only that account, even in single-user mode where every visitor
        otherwise resolves to the seeded `system@local` admin user.
        """
        return {
            part.strip().lower()
            for part in (self.admin_emails or "").split(",")
            if part.strip()
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
