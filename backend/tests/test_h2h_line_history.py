"""H2H opener/current uses one meeting's pre-game full-game lines."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.game import Game
from app.models.odds_snapshot import OddsSnapshot
from app.services.h2h_service import _posted_line_history

KICK = datetime(2026, 11, 26, 21, 30, tzinfo=UTC)
NOW = datetime(2026, 11, 29, 15, tzinfo=UTC)


def _session():
    engine = create_engine("sqlite://", future=True)
    Game.__table__.create(bind=engine)
    OddsSnapshot.__table__.create(bind=engine)
    return sessionmaker(bind=engine, future=True)()


def _snap(**kwargs) -> OddsSnapshot:
    raw = kwargs.pop("raw", {})
    return OddsSnapshot(
        event_id=kwargs.pop("event_id"),
        captured_at=kwargs.pop("captured_at"),
        book=kwargs.pop("book"),
        raw=raw,
        **kwargs,
    )


def test_live_total_and_other_meetings_are_not_the_current_line():
    """PHI @ DAL finished 39-38. The 01:00 UTC capture is the in-play 74.5.

    The opener is the August capture of this same kickoff, not a preseason
    event that shares the team ids. Week 7 (PHI home) is the other meeting
    and is closer to neither URL order: both orders use the Thanksgiving game.
    """
    db = _session()
    db.add(Game(
        id="2026_07_DAL_PHI",
        season=2026,
        week=7,
        start_time=datetime(2026, 10, 27, 0, 15, tzinfo=UTC),
        home_team_id="PHI",
        away_team_id="DAL",
        status="final",
        raw={},
    ))
    # Unstamped nflverse id. Stored kickoff is already real UTC. Matching
    # still has to reject the capture from after the odds commence time.
    db.add(Game(
        id="2026_12_PHI_DAL",
        season=2026,
        week=12,
        start_time=KICK,
        home_team_id="DAL",
        away_team_id="PHI",
        status="final",
        raw={},
    ))
    db.add(_snap(
        event_id="preseason",
        captured_at=datetime(2026, 8, 31, 1, tzinfo=UTC),
        commence_time=datetime(2026, 8, 30, 1, tzinfo=UTC),
        book="DraftKings",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-1.25,
        total=49.5,
    ))
    db.add(_snap(
        event_id="thanksgiving",
        captured_at=datetime(2026, 8, 31, 1, tzinfo=UTC),
        commence_time=KICK,
        book="DraftKings",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-1.25,
        total=49.5,
    ))
    db.add(_snap(
        event_id="thanksgiving",
        captured_at=datetime(2026, 11, 26, 18, tzinfo=UTC),
        commence_time=KICK,
        book="DraftKings",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-3.0,
        total=47.0,
    ))
    db.add(_snap(
        event_id="thanksgiving",
        captured_at=datetime(2026, 11, 26, 18, tzinfo=UTC),
        commence_time=KICK,
        book="FanDuel",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-4.0,
        total=48.0,
    ))
    db.add(_snap(
        event_id="thanksgiving",
        captured_at=datetime(2026, 11, 26, 18, tzinfo=UTC),
        commence_time=KICK,
        book="AltBook",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-3.5,
        total=74.5,
        raw={"market": "alternate_totals"},
    ))
    db.add(_snap(
        event_id="thanksgiving",
        captured_at=datetime(2026, 11, 26, 18, tzinfo=UTC),
        commence_time=KICK,
        book="HalfBook",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-1.0,
        total=24.5,
        raw={"market": "totals_h1"},
    ))
    db.add(_snap(
        event_id="thanksgiving",
        captured_at=datetime(2026, 11, 27, 1, tzinfo=UTC),
        commence_time=KICK,
        snapshot_label="T4",
        book="DraftKings",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-7.5,
        total=74.5,
    ))
    db.add(_snap(
        event_id="week7",
        captured_at=datetime(2026, 10, 27, 1, tzinfo=UTC),
        commence_time=datetime(2026, 10, 27, 0, 15, tzinfo=UTC),
        book="DraftKings",
        home_team_id="PHI",
        away_team_id="DAL",
        home_spread=1.5,
        total=57.5,
    ))
    db.commit()

    wrong_side_market = {"market": {"market_spread_home": -20.0, "market_total": 80.0}}
    for home, away in (("DAL", "PHI"), ("PHI", "DAL")):
        lines = _posted_line_history(
            db,
            wrong_side_market,
            home,
            away,
            season=2026,
            team_a=home,
            team_b=away,
            now=NOW,
        )
        assert lines["open_spread"] == -1.25
        assert lines["open_total"] == 49.5
        assert lines["current_spread"] == -3.5
        assert lines["current_total"] == 47.5
        assert lines["spread_movement"] == -2.25
        assert lines["total_movement"] == -2.0
        assert lines["current_total"] != 74.5
        assert "edge" not in lines
        blob = str(lines).lower()
        assert "cover" not in blob
    db.close()


def test_no_game_does_not_fall_back_to_an_unmatched_snapshot():
    db = _session()
    db.add(_snap(
        event_id="orphan",
        captured_at=datetime(2026, 11, 27, 1, tzinfo=UTC),
        commence_time=KICK,
        book="DraftKings",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-7.5,
        total=74.5,
    ))
    db.commit()
    lines = _posted_line_history(
        db, None, "DAL", "PHI", season=2026, team_a="DAL", team_b="PHI", now=NOW,
    )
    assert lines["current_total"] is None
    assert lines["current_spread"] is None
    assert lines["open_total"] is None
    assert lines["total_movement"] is None
    db.close()
