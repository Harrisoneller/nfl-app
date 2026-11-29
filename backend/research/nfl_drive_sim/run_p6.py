"""P6 runner.

It replays one player-stat through the opportunity model. It does not
score, it does not compute d, and it does not write P6_PREREG.md.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from .opp_replay import replay_one as _replay_one
from .run_p5 import p6_roster
from .skill_roster import load_pinned_depth_charts

ROOT = Path(__file__).resolve().parent
PREREG = ROOT / "P6_PREREG.md"
P3_MANIFEST = ROOT / "outputs" / "p3" / "manifest.sha256"
PER_PLAYER_NAME = "per_player.csv"
REPORT_NAME = "report.md"


def depth_charts() -> pd.DataFrame:
    """Pinned P6 depth charts. This does not read ``.cache`` or the network."""
    return load_pinned_depth_charts()


def roster(state, season, week, team, game_type, cutoff, fallback_qb=None, kickoff=None) -> pd.DataFrame:
    """P6 skill roster from the pinned charts only."""
    return p6_roster(state, season, week, team, game_type, cutoff, fallback_qb, kickoff)


def replay_one(
    history: pd.DataFrame,
    scores: pd.DataFrame,
    *,
    season: int,
    week: int,
    player_id: str,
    stat: str,
    sim_margin_mean: float,
    sim_total_mean: float,
    home: bool,
    coefficients: tuple[dict, dict] | None = None,
) -> float | None:
    """The real replay arm. Arguments are sim means, not a line."""
    return _replay_one(
        history, scores,
        season=season, week=week, player_id=player_id, stat=stat,
        sim_margin_mean=sim_margin_mean, sim_total_mean=sim_total_mean, home=home,
        coefficients=coefficients,
    )


def prereg_is_locked(path: Path | None = None) -> bool:
    text = (path or PREREG).read_text()
    return any(line.strip() == "Status: locked" for line in text.splitlines())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def publish(
    directory: Path,
    per_player: pd.DataFrame,
    report: str,
    p3_manifest: Path,
    prereg: Path,
) -> Path:
    """Write the named P6 outputs. A locked preregistration aborts before any write.

    The manifest starts with the locked P3 lines. Those lines are copied.
    The P3 manifest file is not opened for writing, and neither is the preregistration.
    """
    prereg_bytes = prereg.read_bytes()
    p3_bytes = p3_manifest.read_bytes()
    if prereg_is_locked(prereg):
        raise RuntimeError("P6_PREREG.md is locked")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=False)
    player_path = directory / PER_PLAYER_NAME
    report_path = directory / REPORT_NAME
    per_player.to_csv(player_path, index=False)
    report_path.write_text(report)
    locked = p3_bytes.decode()
    if not locked.endswith("\n"):
        locked += "\n"
    lines = [
        locked,
        f"{_sha(player_path)}  outputs/p6/{PER_PLAYER_NAME}\n",
        f"{_sha(report_path)}  outputs/p6/{REPORT_NAME}\n",
    ]
    manifest = directory / "manifest.sha256"
    manifest.write_text("".join(lines))
    if prereg.read_bytes() != prereg_bytes:
        raise RuntimeError("P6_PREREG.md was overwritten")
    if p3_manifest.read_bytes() != p3_bytes:
        raise RuntimeError("the P3 manifest was overwritten")
    return directory
