"""P7 scoring entrypoint.

The run refuses unless the preregistration sha256 equals ``LOCKED_PREREG_SHA256``.
QA locked that digest. This module does not score when it is imported.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

LOCKED_PREREG_SHA256 = "3c15e5b7b6b90d9d951f608eeb0e64171dd0d1c55b9e90f19a658c0353bab83f"
PREREG = Path(__file__).resolve().parent / "P7_PREREG.md"
OUT = Path(__file__).resolve().parent / "outputs" / "p7"
QUANTILE_GRID = (0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95)
OPP_STATS = (
    "attempts", "completions", "passing_yards", "carries", "rushing_yards",
    "targets", "receptions", "receiving_yards",
)
NAIVE_STATS = OPP_STATS + ("passing_tds", "interceptions", "rushing_tds", "receiving_tds")


def prereg_sha256() -> str:
    if not PREREG.is_file():
        return ""
    return hashlib.sha256(PREREG.read_bytes()).hexdigest()


def assert_locked() -> str:
    digest = prereg_sha256()
    if digest != LOCKED_PREREG_SHA256:
        raise SystemExit(
            f"refusing to score: prereg sha {digest or 'missing'} != LOCKED_PREREG_SHA256"
        )
    return digest


def crps_from_quantiles(quantiles: dict[float, float], actual: float) -> float:
    """Trapezoid pinball CRPS on the shipped grid, tails extended linearly."""
    levels = [0.0, *QUANTILE_GRID, 1.0]
    values = [quantiles[QUANTILE_GRID[0]]]
    values.extend(quantiles[level] for level in QUANTILE_GRID)
    values.append(quantiles[QUANTILE_GRID[-1]])
    lo_slope = (values[2] - values[1]) / (levels[2] - levels[1])
    hi_slope = (values[-2] - values[-3]) / (levels[-2] - levels[-3])
    values[0] = max(0.0, values[1] - lo_slope * levels[1])
    values[-1] = values[-2] + hi_slope * (1.0 - levels[-2])
    total = 0.0
    for left, right, lo, hi in zip(levels[:-1], levels[1:], values[:-1], values[1:], strict=True):
        total += _segment_pinball(left, right, lo, hi, actual)
    return float(total)


def _segment_pinball(left: float, right: float, lo: float, hi: float, actual: float) -> float:
    steps = 8
    acc = 0.0
    width = (right - left) / steps
    for step in range(steps):
        tau = left + (step + 0.5) * width
        pred = lo + (hi - lo) * ((tau - left) / (right - left))
        gap = actual - pred
        acc += gap * (tau - (1.0 if gap < 0 else 0.0))
    return 2.0 * acc * width


PIT_BINS = 10


def pit_midrank(draws: np.ndarray, actual: float) -> float:
    """Mid-rank PIT. Ties count as one half, so a discrete line is not piled on one side."""
    sample = np.asarray(draws, dtype=float)
    if sample.size == 0 or not np.isfinite(sample).all() or not np.isfinite(actual):
        raise ValueError("pit needs finite draws and a finite actual")
    below = float(np.sum(sample < actual))
    ties = float(np.sum(sample == actual))
    return (below + 0.5 * ties) / float(sample.size)


def pit_uniformity(pits: np.ndarray, bins: int = PIT_BINS) -> dict:
    """Pearson chi-square of a 10-bin PIT histogram against Uniform(0, 1).

    The statistic is sum (count - n/bins)^2 / (n/bins), with bins - 1 degrees
    of freedom. It is reported. It does not decide the call.
    """
    values = np.asarray(pits, dtype=float)
    values = values[np.isfinite(values)]
    counts, edges = np.histogram(values, bins=bins, range=(0.0, 1.0))
    expected = len(values) / bins if bins else 0.0
    chi_square = None if expected <= 0 else float(np.sum((counts - expected) ** 2 / expected))
    return {
        "n": int(len(values)),
        "bins": int(bins),
        "counts": [int(count) for count in counts],
        "edges": [float(edge) for edge in edges],
        "chi_square": chi_square,
        "df": int(bins - 1),
    }


def ensemble_quantiles(draws: np.ndarray) -> dict[float, float]:
    sample = np.asarray(draws, dtype=float)
    values = np.quantile(sample, QUANTILE_GRID)
    return {level: float(value) for level, value in zip(QUANTILE_GRID, values, strict=True)}


def holm_success(p_a: float, mean_a: float, p_b: float, mean_b: float) -> dict[str, bool]:
    """Family-wise alpha 0.10 on the two one-sided tests of mean d < 0."""
    order = sorted((("a", p_a, mean_a), ("b", p_b, mean_b)), key=lambda item: item[1])
    rejected = {"a": False, "b": False}
    thresholds = (0.05, 0.10)
    for (name, p_value, mean), threshold in zip(order, thresholds, strict=True):
        if mean < 0 and p_value <= threshold and (name == order[0][0] or rejected[order[0][0]]):
            rejected[name] = True
        else:
            break
    return rejected


def call_from_interval(mean: float, low: float, high: float) -> str:
    if mean < 0 and high < 0:
        return "SUCCESS"
    if low > 0:
        return "FAILURE"
    return "INCONCLUSIVE"


def primary_verdict(call_a: str, call_b: str, holm_b: bool) -> str:
    """G1 primary call. A loss to the in-sample arm is not, by itself, primary FAILURE."""
    if holm_b and call_b == "SUCCESS" and call_a != "FAILURE":
        return "SUCCESS"
    if call_b == "FAILURE":
        return "FAILURE"
    return "INCONCLUSIVE"


def score() -> dict:
    """Walk-forward 2019-2025. Reached only after the prereg hash matches."""
    assert_locked()
    from .score_walk import run_score

    return run_score()


def coverage_block(rows: list[dict]) -> dict[str, dict]:
    """MAE of the median, 50/80/90 coverage, and median bias. Not a call."""
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(str(row["stat"]), []).append(row)
    out: dict[str, dict] = {}
    for stat, items in sorted(grouped.items()):
        actual = np.asarray([float(item["actual"]) for item in items], dtype=float)
        q50 = np.asarray([float(item["q50"]) for item in items], dtype=float)
        q25 = np.asarray([float(item["q25"]) for item in items], dtype=float)
        q75 = np.asarray([float(item["q75"]) for item in items], dtype=float)
        q10 = np.asarray([float(item["q10"]) for item in items], dtype=float)
        q90 = np.asarray([float(item["q90"]) for item in items], dtype=float)
        q05 = np.asarray([float(item["q05"]) for item in items], dtype=float)
        q95 = np.asarray([float(item["q95"]) for item in items], dtype=float)
        n = int(len(items))
        out[stat] = {
            "n": n,
            "median_mae": float(np.mean(np.abs(q50 - actual))),
            "coverage_50": float(np.mean((q25 <= actual) & (actual <= q75))),
            "coverage_80": float(np.mean((q10 <= actual) & (actual <= q90))),
            "coverage_90": float(np.mean((q05 <= actual) & (actual <= q95))),
            "median_bias": float(np.median(q50 - actual)),
        }
    return out


def write_result(payload: dict) -> None:
    """``results.json`` and ``report.md`` share one verdict string.

    Alongside CRPS and PIT, the files carry MAE of the median, 50/80/90
    coverage, median bias, and the G4 drop reasons.
    """
    OUT.mkdir(parents=True, exist_ok=True)
    verdict = str(payload["verdict"])
    payload = dict(payload)
    payload["verdict"] = verdict
    (OUT / "results.json").write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    lines = [
        "# P7 report",
        "",
        f"Verdict: {verdict}",
        "",
        f"Call versus stripped opp-v1: {payload.get('call_a')}",
        f"Call versus naive EWMA: {payload.get('call_b')}",
        "",
        "## Reported",
        "",
    ]
    reported = payload.get("reported") or {}
    if not reported:
        lines.append("No reported cells.")
    for stat, cell in sorted(reported.items()):
        lines.append(
            f"{stat}: n {cell['n']}, median MAE {cell['median_mae']}, "
            f"50% {cell['coverage_50']}, 80% {cell['coverage_80']}, "
            f"90% {cell['coverage_90']}, median bias {cell['median_bias']}"
        )
    lines.extend(["", "## G4 drop reasons", ""])
    reasons = payload.get("g4_drop_reasons") or {}
    if not reasons:
        lines.append("No G4 drop reasons.")
    for name, count in sorted(reasons.items()):
        lines.append(f"{name}: {count}")
    lines.append("")
    (OUT / "report.md").write_text("\n".join(lines))


def main() -> None:
    assert_locked()
    score()


if __name__ == "__main__":
    main()
