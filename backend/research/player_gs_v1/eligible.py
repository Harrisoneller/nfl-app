"""Eligible player-games for the unscored 2019-2025 window.

The keys are the P6 eligible file restricted to regular-season 2019-2025.
The file has no actual from the game being pinned. A missing actual is not
removed here. It is unscored later, and it is not a drop.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

from .pins import P6_ELIGIBLE_PATH, P6_ELIGIBLE_SHA256, read_bytes

OUT = Path(__file__).resolve().parent / "eligible"
SEASONS = (2019, 2020, 2021, 2022, 2023, 2024, 2025)


def build() -> dict:
    payload = read_bytes(P6_ELIGIBLE_PATH)
    digest = hashlib.sha256(payload).hexdigest()
    if digest != P6_ELIGIBLE_SHA256:
        raise RuntimeError("P6 eligible file hash mismatch")
    frame = pd.read_csv(P6_ELIGIBLE_PATH)
    frame = frame[frame["season"].astype(int).isin(SEASONS)].copy()
    frame = frame.sort_values(["season", "week", "game_id", "team", "player_id"]).reset_index(drop=True)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "eligible_player_games.parquet"
    frame.to_parquet(path, index=False)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    summary = {
        "n": int(len(frame)),
        "seasons": list(SEASONS),
        "sha256": sha,
        "source_sha256": digest,
        "columns": list(frame.columns),
        "by_season": {str(int(season)): int(count) for season, count in frame.groupby(frame["season"].astype(int)).size().items()},
        "by_position": {str(pos): int(count) for pos, count in frame.groupby("position").size().items()},
    }
    (OUT / "eligible_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    return summary


if __name__ == "__main__":
    print(json.dumps(build(), indent=2, sort_keys=True))
