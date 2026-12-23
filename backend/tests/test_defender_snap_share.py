"""Defender snap share: defenders must be weighted by their defensive snaps."""
from __future__ import annotations

import pandas as pd

from app.services.context import player_value as pv


def _snaps() -> pd.DataFrame:
    rows = []
    for wk in (11, 12, 13, 14, 15):
        rows.append({"week": wk, "player": "Starting Corner", "position": "CB",
                     "offense_pct": 0.0, "defense_pct": 0.90})
        rows.append({"week": wk, "player": "Starting Receiver", "position": "WR",
                     "offense_pct": 0.80, "defense_pct": 0.0})
    return pd.DataFrame(rows)


def test_defender_snap_share_uses_defensive_snaps():
    shares = pv._snap_shares(_snaps())
    assert abs(shares[pv.player_key("Starting Corner")] - 0.90) < 1e-9


def test_offensive_snap_share_is_unchanged():
    shares = pv._snap_shares(_snaps())
    assert abs(shares[pv.player_key("Starting Receiver")] - 0.80) < 1e-9


def test_defender_with_snaps_is_priced_above_zero():
    shares = pv._snap_shares(_snaps())
    roster = pd.DataFrame([{"player_name": "Starting Corner", "position": "CB", "team": "PHI"}])
    val = pv._prior_values(roster, shares, set())[pv.player_key("Starting Corner")]
    assert val["value_pts"] > 0.1
    assert val["detail"]["snap_share_assumed"] is False


def test_percent_scale_is_still_normalized():
    df = _snaps()
    df["defense_pct"] = df["defense_pct"] * 100
    df["offense_pct"] = df["offense_pct"] * 100
    shares = pv._snap_shares(df)
    assert abs(shares[pv.player_key("Starting Corner")] - 0.90) < 1e-9
