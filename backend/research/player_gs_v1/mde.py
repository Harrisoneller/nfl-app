"""Minimum detectable effect from the PR57 player-game d values.

The inputs are ``per_player_game_d.csv`` and ``per_stat_row_d.csv`` at
commit eeb6545f on research/player-market-blind-refit. This script does not
rescore any season. It only reads those committed columns.

The player-game score is the mean of the stat-row scores in that file.
The cluster-robust standard error of the mean uses the same (season, week)
sum-of-deviations formula as ``run_p5._cluster_se``. The design effect is
held fixed and the standard error is rescaled to the P7 eligible n.

The standard deviation is a proxy: it is the spread of PR57's
refit-minus-incumbent player-game d, not the spread of player-gs-v1.

``1.6448536269514722 * SE`` is the half-width of a normal 90% interval.
It is not the minimum detectable effect. The MDE at 80% power is
``(z_{1-alpha/2} + 0.842) * SE``. Alpha 0.10 (two-sided) uses
z = 1.6448536269514722. The Holm first test uses alpha 0.05 (two-sided),
z = 1.959963984540054.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

COMMIT = "eeb6545f4301f76649aadf0d24410267f1906ef6"
PLAYER_PATH = "backend/research/player_refit/outputs/per_player_game_d.csv"
ROW_PATH = "backend/research/player_refit/outputs/per_stat_row_d.csv"
Z90 = 1.6448536269514722
Z95 = 1.959963984540054
POWER_Z = 0.842
OUT = Path(__file__).resolve().parent / "outputs" / "mde.json"


def _show(path: str) -> str:
    proc = subprocess.run(
        ["git", "show", f"{COMMIT}:{path}"],
        check=True,
        capture_output=True,
        cwd=Path(__file__).resolve().parents[3],
    )
    return proc.stdout.decode()


def cluster_se(values: np.ndarray, clusters: np.ndarray) -> tuple[float, float, float]:
    sample = np.asarray(values, dtype=float)
    sd = float(sample.std(ddof=1))
    mean = float(sample.mean())
    sums = pd.Series(sample - mean).groupby(np.asarray(clusters)).sum().to_numpy()
    groups = len(sums)
    n = len(sample)
    se = float(np.sqrt(groups / (groups - 1) * float((sums ** 2).sum()) / n ** 2))
    iid = sd / np.sqrt(n)
    return sd, se, (se / iid) ** 2


def compute(eligible_n: int) -> dict:
    if eligible_n < 2:
        raise RuntimeError("eligible n is required")
    player = pd.read_csv(pd.io.common.StringIO(_show(PLAYER_PATH)))
    rows = pd.read_csv(pd.io.common.StringIO(_show(ROW_PATH)))
    check = rows.groupby(["season", "week", "game_id", "player_id"], sort=False)["d"].mean()
    merged = player.merge(
        check.rename("row_mean"),
        on=["season", "week", "game_id", "player_id"],
        how="left",
    )
    gap = float((merged["d"] - merged["row_mean"]).abs().max())
    values = player["d"].to_numpy(dtype=float)
    clusters = (player["season"].astype(str) + "-" + player["week"].astype(str)).to_numpy()
    sd, se_old, deff = cluster_se(values, clusters)
    se_new = float(sd * np.sqrt(deff / eligible_n))
    return {
        "source_commit": COMMIT,
        "proxy": "sd is PR57 refit-minus-incumbent player-game d, not player-gs-v1 d",
        "source_player_game_rows": int(len(player)),
        "source_stat_rows": int(len(rows)),
        "player_game_matches_row_mean_max_abs": gap,
        "source_mean_d": float(values.mean()),
        "source_sd_d": sd,
        "source_se": se_old,
        "design_effect": deff,
        "n_clusters": int(pd.Series(clusters).nunique()),
        "eligible_n": int(eligible_n),
        "se": se_new,
        "z_alpha_10": Z90,
        "z_holm_alpha_05": Z95,
        "power_z_80": POWER_Z,
        "ci90_half_width": float(Z90 * se_new),
        "mde_alpha_10": float((Z90 + POWER_Z) * se_new),
        "mde_holm_alpha_05": float((Z95 + POWER_Z) * se_new),
        "formula": (
            "SE = sd(d) * sqrt(design_effect / n_eligible); "
            "MDE_80 = (z_{1-alpha/2} + 0.842) * SE"
        ),
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--eligible-n", type=int, required=True)
    args = parser.parse_args()
    payload = compute(args.eligible_n)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps(payload, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
