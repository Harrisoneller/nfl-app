"""Predictions API — Elo + ML, game-level + season-level."""
from __future__ import annotations

import copy

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from ..deps import get_db, require_admin
from ..services import (
    awards_service,
    backtest_service,
    elo_service,
    ml_predictions_service,
    model_lifecycle_service,
    player_predictions_service,
    predictions_service,
    request_budget_service,
)
from ..utils.seasons import current_or_upcoming_season, latest_completed_season

router = APIRouter()


@router.get("/games")
async def games(
    response: Response,
    season: int | None = None,
    week: int | None = None,
    include_ml: bool = False,
    db: Session = Depends(get_db),
):
    """Predicted spread + win prob for each game in a week.

    Defaults to the current regular-season week (still has a game to play).
    Elo is always returned. XGBoost ML predictions are off unless the caller
    passes include_ml=true.
    """
    season = season or current_or_upcoming_season()
    base, base_budget = await request_budget_service.run_with_budget(
        budget_name="predictions.games.base",
        # Cold compute is ~7s (PBP + market + calibration). Vercel → Railway
        # adds enough RTT that an 8s budget consistently cancelled the work
        # and the home page cached an empty "Week 1 coming soon" payload.
        timeout_ms=20000,
        execute=lambda: predictions_service.predict_week(db, season, week),
        summary_fallback=lambda: {
            "season": season,
            "week": week,
            "games": [],
            "partial": True,
        },
    )
    # The week cache returns this dict by reference. Mutating it would leak
    # ml_prediction into later include_ml=false responses for the L1 TTL.
    base = copy.deepcopy(base)
    if include_ml and base["week"] is not None:
        ml, ml_budget = await request_budget_service.run_with_budget(
            budget_name="predictions.games.ml",
            timeout_ms=1200,
            execute=lambda: ml_predictions_service.predict_week_ml(db, season, base["week"]),
            summary_fallback=lambda: {
                "available": False,
                "reason": "budget_limited",
                "games": [],
            },
        )
        if ml.get("available"):
            ml_by_id = {g["game_id"]: g for g in ml["games"]}
            for g in base["games"]:
                ml_g = ml_by_id.get(g["id"])
                if ml_g:
                    g["ml_prediction"] = {
                        "predicted_spread": ml_g["predicted_spread"],
                        "predicted_home_margin": ml_g["predicted_home_margin"],
                        "predicted_home_win_prob": ml_g.get("predicted_home_win_prob"),
                        "market_baseline": ml_g.get("market_baseline"),
                        "residual_diagnostics": ml_g.get("residual_diagnostics"),
                        "calibration": ml_g.get("calibration"),
                        "task_model_versions": ml_g.get("task_model_versions"),
                    }
    else:
        ml_budget = None
    base["_budget"] = {
        "base": base_budget,
        "ml": ml_budget,
    }
    response.headers["X-Budget-Tier"] = (
        "summary_fallback"
        if base_budget.get("tier") != "primary"
        else (ml_budget or {}).get("tier", "primary")
    )
    response.headers["X-Cache-Status"] = "miss"
    # Never let CDNs / Next ISR cache an empty timeout fallback as "no slate".
    if base_budget.get("tier") != "primary" or not base.get("games"):
        response.headers["Cache-Control"] = "no-store"
    return base


@router.get("/week-slate")
async def week_slate(
    response: Response,
    season: int | None = None,
    week: int | None = None,
    db: Session = Depends(get_db),
):
    """Full weekly slate: model projections vs market lines, every REG game.

    Defaults to the current regular-season week. That is the earliest week
    that still has a game to play, and it advances after that week's last game.
    """
    payload, budget = await request_budget_service.run_with_budget(
        budget_name="predictions.week_slate",
        timeout_ms=20000,
        execute=lambda: predictions_service.week_slate(db, season, week),
        summary_fallback=lambda: {
            "season": season or current_or_upcoming_season(),
            "week": week,
            "n_games": 0,
            "model_version": predictions_service.PREDICTION_MODEL_VERSION,
            "weeks": [],
            "partial": True,
            "games": [],
        },
    )
    if budget.get("tier") != "primary" or not payload.get("games"):
        response.headers["Cache-Control"] = "no-store"
    return payload


@router.get("/teams/{team_id}/season")
async def team_season(
    team_id: str,
    season: int | None = None,
    db: Session = Depends(get_db),
):
    """Predicted record, division/playoff/SB odds for one team."""
    tid = team_id.upper()
    outlook = await predictions_service.team_season_outlook(db, tid, season)
    cur = elo_service.current_ratings(db).get(tid, elo_service.INITIAL_RATING)
    return {
        **outlook,
        "current_elo": round(cur, 1),
        "grade": elo_service.rating_to_grade(cur),
    }


@router.get("/teams/{team_id}/remaining-schedule")
async def team_remaining_schedule(
    team_id: str,
    season: int | None = None,
    db: Session = Depends(get_db),
):
    """Every game in the team's season with predicted win prob + spread + cumulative wins."""
    return await predictions_service.team_remaining_schedule_predictions(
        db, team_id.upper(), season,
    )


@router.get("/players/{player_id}/games")
async def player_game_predictions(
    player_id: str,
    season: int | None = None,
    db: Session = Depends(get_db),
):
    """Stat-line predictions for the player's next ~8 games."""
    return await player_predictions_service.player_game_predictions(db, player_id, season)


@router.get("/players/{player_id}/season")
async def player_season_projection(
    player_id: str,
    season: int | None = None,
    db: Session = Depends(get_db),
):
    """YTD totals + projected remaining + final-season totals with confidence bands."""
    return await player_predictions_service.player_season_projection(db, player_id, season)


@router.get("/backtest/players")
async def backtest_players(
    season: int | None = None,
    start_week: int = 5,
    sample_per_pos: int = 25,
    db: Session = Depends(get_db),
):
    """Walk-forward backtest of the player projection engine on a completed
    season: MAE, CRPS, and 50%/80% interval coverage per stat. Coverage near
    nominal = the distributions are honest (the player-layer PIT check)."""
    return await player_predictions_service.backtest_player_projections(
        db, season=season, start_week=start_week, sample_per_pos=sample_per_pos
    )


@router.get("/teams/{team_id}/elo-history")
def elo_history(team_id: str, seasons: str | None = None, db: Session = Depends(get_db)):
    """Per-week Elo for one team across one or more seasons.

    `seasons` is a comma-separated list (e.g. "2022,2023,2024"). Default: all.
    """
    season_list = None
    if seasons:
        try:
            season_list = [int(s) for s in seasons.split(",") if s.strip()]
        except ValueError:
            raise HTTPException(400, "seasons must be a comma-separated list of integers")
    return {
        "team_id": team_id.upper(),
        "history": elo_service.rating_history(db, team_id.upper(), season_list),
    }


@router.get("/standings/projected")
async def projected_standings(season: int | None = None, db: Session = Depends(get_db)):
    return await predictions_service.projected_standings(db, season)


@router.get("/backtest")
async def backtest(db: Session = Depends(get_db)):
    """Elo + ML out-of-sample evaluation."""
    return await backtest_service.backtest_summary(db)


@router.get("/backtest/elo")
async def backtest_elo(seasons: str | None = None, db: Session = Depends(get_db)):
    season_list = None
    if seasons:
        try:
            season_list = [int(s) for s in seasons.split(",") if s.strip()]
        except ValueError:
            pass
    return await backtest_service.backtest_elo(db, season_list)


@router.get("/backtest/ml")
async def backtest_ml_endpoint(
    test_season: int | None = None,
    train_seasons: str | None = None,
    db: Session = Depends(get_db),
):
    ts = None
    if train_seasons:
        try:
            ts = [int(s) for s in train_seasons.split(",") if s.strip()]
        except ValueError:
            pass
    return await backtest_service.backtest_ml(db, test_season, ts)


@router.get("/awards")
async def awards(season: int | None = None):
    """MVP + OPOY leaderboards from composite percentile scores."""
    return await awards_service.award_leaderboards(season)


@router.get("/elo/current")
def current_ratings(season: int | None = None, db: Session = Depends(get_db)):
    """All 32 teams' current Elo, sorted high to low. Casual users love this view."""
    ratings = elo_service.current_ratings(db, season=season)
    rows = [
        {
            "team_id": t,
            "rating": round(r, 1),
            "grade": elo_service.rating_to_grade(r),
        }
        for t, r in ratings.items()
    ]
    rows.sort(key=lambda x: -x["rating"])
    return {"ratings": rows}


# Model rebuilds, training, and lifecycle writes. Router-level
# require_admin so a new route added here cannot ship without the gate.
# Anonymous callers get 401; a signed-in non-admin gets 403.
_admin = APIRouter(dependencies=[Depends(require_admin)])


@_admin.post("/elo/rebuild")
async def rebuild_elo(seasons: str | None = None, db: Session = Depends(get_db)):
    """Recompute Elo from scratch for the given seasons (comma-separated).

    Defaults to last 6 seasons. Run this once after first deploy, or whenever
    you want a clean rebuild.
    """
    if seasons:
        season_list = [int(s) for s in seasons.split(",") if s.strip()]
    else:
        from ..utils.seasons import current_or_upcoming_season

        latest = latest_completed_season()
        season_list = list(range(latest - 5, current_or_upcoming_season() + 1))
    rows = await elo_service.rebuild_history(db, season_list)
    return {"seasons": season_list, "rows_written": rows}


@_admin.post("/ml/train")
async def train_ml(seasons: str | None = None, db: Session = Depends(get_db)):
    """Train the XGBoost margin model. Defaults to last 4 seasons."""
    if seasons:
        season_list = [int(s) for s in seasons.split(",") if s.strip()]
    else:
        latest = latest_completed_season()
        season_list = list(range(latest - 3, latest + 1))
    return await ml_predictions_service.train(db, season_list)


@_admin.get("/lifecycle/latest")
def lifecycle_latest(db: Session = Depends(get_db)):
    """Latest lifecycle run summary + promotion decision."""
    latest = model_lifecycle_service.latest_run(db)
    champion = model_lifecycle_service.latest_promoted_run(db)
    return {"latest": latest, "champion": champion}


@_admin.post("/lifecycle/run")
async def lifecycle_run(
    season: int | None = None,
    force: bool = False,
    db: Session = Depends(get_db),
):
    """Run v1 lifecycle: train -> backtest -> calibrate -> compare -> decision."""
    return await model_lifecycle_service.run_weekly_lifecycle(
        db,
        season=season,
        force=force,
    )


router.include_router(_admin, prefix="/admin")
