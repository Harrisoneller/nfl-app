"""H2H opener/current uses one meeting's pre-game full-game lines."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models.game import Game
from app.models.odds_snapshot import OddsSnapshot
from app.services.h2h_matchup import capture_is_pregame
from app.services.h2h_service import _posted_line_history, _schedule_kickoff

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
    # Same August 31 clock time as the multi-pair pull, and a commence time
    # close enough to this kickoff to match the team pair. A different event
    # id must not become the opener.
    db.add(_snap(
        event_id="aug31-other-pair",
        captured_at=datetime(2026, 8, 31, 1, tzinfo=UTC),
        commence_time=KICK,
        book="DraftKings",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=-14.0,
        total=41.0,
    ))
    # Prior season, same event id. Not this season's opener.
    db.add(_snap(
        event_id="thanksgiving",
        captured_at=datetime(2025, 8, 31, 1, tzinfo=UTC),
        commence_time=KICK,
        book="DraftKings",
        home_team_id="DAL",
        away_team_id="PHI",
        home_spread=0.0,
        total=40.0,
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
        assert lines["as_of"].startswith("2026-11-26T18:00:00")
        assert "edge" not in lines
        blob = str(lines).lower()
        assert "cover" not in blob
        assert "over_prob" not in blob
    db.close()


def test_nyg_ind_pregame_spread_move_of_7_5_is_shown():
    """NYG @ IND opened -2.5 on the August pull and is 5.0 before kickoff.

    The 7.5-point move is the line for that event id. A second event id in
    the same August 31 pull does not replace the opener.
    """
    db = _session()
    kick = datetime(2026, 11, 29, 18, tzinfo=UTC)
    db.add(Game(
        id="2026_12_NYG_IND",
        season=2026,
        week=12,
        start_time=kick,
        home_team_id="IND",
        away_team_id="NYG",
        status="scheduled",
        raw={},
    ))
    db.add(_snap(
        event_id="nyg-ind",
        captured_at=datetime(2026, 8, 31, 1, tzinfo=UTC),
        commence_time=kick,
        book="DraftKings",
        home_team_id="IND",
        away_team_id="NYG",
        home_spread=-2.5,
        total=47.5,
    ))
    db.add(_snap(
        event_id="aug31-other-pair",
        captured_at=datetime(2026, 8, 31, 1, tzinfo=UTC),
        commence_time=kick,
        book="DraftKings",
        home_team_id="IND",
        away_team_id="NYG",
        home_spread=-9.0,
        total=55.0,
    ))
    db.add(_snap(
        event_id="nyg-ind",
        captured_at=datetime(2026, 11, 29, 13, tzinfo=UTC),
        commence_time=kick,
        book="DraftKings",
        home_team_id="IND",
        away_team_id="NYG",
        home_spread=5.0,
        total=42.0,
    ))
    db.add(_snap(
        event_id="nyg-ind",
        captured_at=datetime(2026, 11, 29, 13, tzinfo=UTC),
        commence_time=kick,
        book="FanDuel",
        home_team_id="IND",
        away_team_id="NYG",
        home_spread=5.0,
        total=42.0,
    ))
    db.commit()
    lines = _posted_line_history(
        db, None, "NYG", "IND", season=2026, team_a="NYG", team_b="IND", now=NOW,
    )
    assert lines["open_spread"] == -2.5
    assert lines["open_total"] == 47.5
    assert lines["current_spread"] == 5.0
    assert lines["current_total"] == 42.0
    assert lines["spread_movement"] == 7.5
    assert lines["total_movement"] == -5.5
    assert "edge" not in lines
    assert "cover" not in str(lines).lower()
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


def test_capture_just_after_kickoff_is_not_pregame():
    """GB @ LAR kicked off 7:00 PM CT on Nov 25 (01:00 UTC Nov 26).

    The current capture was 1.6s after that kickoff. The odds commence time
    is later, so ``captured_at <= commence_time`` still calls it pregame.
    The schedule kickoff, minus five minutes, does not. A capture six
    minutes before kickoff stays.
    """
    kick = datetime(2026, 11, 26, 1, 0, tzinfo=UTC)
    commence = kick + timedelta(minutes=10)
    late = kick + timedelta(milliseconds=1600)
    early = kick - timedelta(minutes=6)
    assert capture_is_pregame(_snap(
        event_id="gb-lar", captured_at=late, commence_time=commence,
        book="DraftKings", home_team_id="LAR", away_team_id="GB",
    ), kickoff=kick) is False
    assert capture_is_pregame(_snap(
        event_id="gb-lar", captured_at=early, commence_time=commence,
        book="DraftKings", home_team_id="LAR", away_team_id="GB",
    ), kickoff=kick) is True
    # No schedule kickoff: the same 1.6s-late row is still before commence.
    assert capture_is_pregame(_snap(
        event_id="gb-lar", captured_at=late, commence_time=commence,
        book="DraftKings", home_team_id="LAR", away_team_id="GB",
    )) is True

    db = _session()
    db.add(Game(
        id="2026_12_GB_LA",
        season=2026,
        week=12,
        start_time=commence,
        home_team_id="LAR",
        away_team_id="GB",
        status="final",
        raw={"kickoff_zone": "America/New_York"},
    ))
    db.add(_snap(
        event_id="gb-lar",
        captured_at=datetime(2026, 8, 31, 1, tzinfo=UTC),
        commence_time=commence,
        book="DraftKings",
        home_team_id="LAR",
        away_team_id="GB",
        home_spread=-2.5,
        total=49.0,
    ))
    db.add(_snap(
        event_id="gb-lar",
        captured_at=early,
        commence_time=commence,
        book="DraftKings",
        home_team_id="LAR",
        away_team_id="GB",
        home_spread=-3.0,
        total=47.0,
    ))
    db.add(_snap(
        event_id="gb-lar",
        captured_at=late,
        commence_time=commence,
        book="DraftKings",
        home_team_id="LAR",
        away_team_id="GB",
        home_spread=-6.5,
        total=55.0,
    ))
    db.commit()
    meeting = {
        "hypothetical": False,
        "kickoff": "2026-11-26T01:00:00+00:00",
        "home_team": "LAR",
        "away_team": "GB",
    }
    assert _schedule_kickoff(meeting) == "2026-11-26T01:00:00+00:00"
    assert _schedule_kickoff({"hypothetical": True, "kickoff": meeting["kickoff"]}) is None
    for home, away in (("GB", "LAR"), ("LAR", "GB")):
        lines = _posted_line_history(
            db, None, home, away, season=2026, team_a=home, team_b=away, now=NOW,
            kickoff=_schedule_kickoff(meeting),
        )
        assert lines["open_spread"] == -2.5
        assert lines["current_spread"] == -3.0
        assert lines["current_total"] == 47.0
        assert lines["current_spread"] != -6.5
        assert lines["current_total"] != 55.0
        assert lines["as_of"].startswith("2026-11-26T00:54:00")
        assert "edge" not in lines
        assert "cover" not in str(lines).lower()
        assert "over_prob" not in str(lines).lower()
    db.close()
