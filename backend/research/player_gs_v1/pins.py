"""Pinned inputs for player-gs-v1.

Reads are allow-listed by path and sha256. ``.cache`` is refused, nothing
is downloaded, and a pinned file is never opened for write.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pandas as pd

from research.nfl_drive_sim.market import assert_no_market_columns

REPO = Path(__file__).resolve().parents[3]
DRIVE = REPO / "backend" / "research" / "nfl_drive_sim"
P3 = DRIVE / "outputs" / "p3"
DERIVED = P3 / "derived"

V5_REPLAY_SHA256 = "bee8006b5b3096e7c1bc3ff53afc2cb211b417e2e1b7ca66e47ac442ff9892d3"
V5_REPLAY_COMMIT = "0c49a45c9b90b6b4635ed248bc271effbe13abfd"
SCHEDULE_SHA256 = "255e7c524e53d66ce8cf1cdfe0d5a2ec21d8241d2e4393e918b26012b8e8ba1b"
PLAYER_STATS_SHA256 = "f04616ea1afbe7c0a5d5e2708386dacfbf999f62af15b45a4dc3e8e8e93abae4"
RAW_PLAYER_STATS_SHA256 = "4f05a9c5c6df6cc91647365c569c04707ce8c54b547b2ffdb7fe60647e0751df"
WEEKLY_2025_SHA256 = "2a461becaa9adb3c93a3074a3a31f1e960162a50163371a2d34e28393b5fff10"
WEEKLY_2026_SHA256 = "3568803029fcb57997e6e75a4779113b15269dbbd48a021d4efa3da9fcdd60b2"
DEPTH_DIR_SHA256 = "abc6177dfc016689d59a6374dbe068f8347bde30634296cff46ae6e6a524835a"
P6_ELIGIBLE_SHA256 = "9ba913512e13f41db49be7340520ff68d2683f5d6a6c98d3fdc76333c4f2d181"
MANIFEST_SHA256 = "9ed5531229b3b416dc1981442630eafb2691461415bc2d216a580486122e5ca8"
FEATURES_SHA256 = "d9399e8f581f621fd5360fdae393e24dadcac74996f017051351457501effad4"
FIT_SHA256 = "97eeb94fb2b3a5b031e1cbee792c9a99aaf6b200d8d801bede5f397c883fd323"
ELIGIBLE_PARQUET_SHA256 = "b3ea792eca69bafcd6b9c038672e8fb159fff084b8d75e7cc77bed0d8a4e0197"

PBP_SHA256 = {
    2015: "5100b074c8579696d991013ccb5f27a52cf599f200aa8014ce731be6e52f6aa0",
    2016: "2a570640d6936c99727dae2b0af89fb554e55645074885e9eb53108205960b8a",
    2017: "47099e5ec760b56c5627a4d222faed4d5734f3ba05f463f70b1128ad868b41b5",
    2018: "0210a4630cac1836cbe79741aac0949680f32ed672dc85cbb8c863f3ec35a06d",
    2019: "bfab90326ab865384d2e55b8d66098523a89ce563ad9c0dcd550be5e3839c95e",
    2020: "11b912aef11f878394a4d7b5ef87c5e7c3af1e169f460cf57ff81e9fcce9c592",
    2021: "4ddfc31e08e0665e398f93e2e79863c3f6427a85519750322884d47cf0e3f62a",
    2022: "fa66d348cde6a206325a8e2d7b83f633a8f93d315ccfc7ba6e02be0382f93a69",
    2023: "62a851006a52cee1a1d77ecaa905d4ddab0eefd815d7ecff61da43a509e30eb3",
    2024: "70e91521f21d8675b2b4700c4720f12574a6490e94a11273ee71f9b379517fe7",
    2025: "6445fd63b3ff4a1a246a17afac413e85011bb5e81d45a5aa6c45aaf8aeef8fed",
    2026: "c64d5cb9eae1a95e540709ae31cfc9dcb8426b2e4154803863233b83830f0352",
}

SCHEDULE_PATH = (
    DRIVE / "outputs" / "totals" / "freezes" / "2026_w12_20261125T2000_update_sidecar" / "games.parquet"
)
PLAYER_STATS_PATH = DRIVE / "outputs" / "p5" / "player_stats.parquet"
RAW_PLAYER_STATS_PATH = DRIVE / "outputs" / "p5" / "raw" / "player_stats.parquet"
WEEKLY_2025_PATH = DRIVE / "outputs" / "p5" / "raw" / "stats_player_week_2025.parquet"
WEEKLY_2026_PATH = DRIVE / "outputs" / "p5" / "raw" / "stats_player_week_2026.parquet"
DEPTH_DIR = DRIVE / "outputs" / "p6" / "inputs" / "depth_charts"
P6_ELIGIBLE_PATH = DRIVE / "outputs" / "p5" / "eligible_player_games.csv"
MANIFEST_PATH = P3 / "manifest.sha256"
FEATURES_PATH = DERIVED / "features_v5.parquet"
V5_REPLAY_PATH = DRIVE / "v5_replay.py"
CARDS_DIR = DERIVED / "cards"
FIT_PATH = REPO / "backend" / "research" / "player_gs_v1" / "outputs" / "fit_2015_17.json"
ELIGIBLE_PARQUET_PATH = (
    REPO / "backend" / "research" / "player_gs_v1" / "eligible" / "eligible_player_games.parquet"
)

# Relative to the repo root. Cards are allow-listed by the manifest, not one by one.
FILE_SHA256 = {
    "backend/research/nfl_drive_sim/v5_replay.py": V5_REPLAY_SHA256,
    "backend/research/nfl_drive_sim/outputs/totals/freezes/2026_w12_20261125T2000_update_sidecar/games.parquet": SCHEDULE_SHA256,
    "backend/research/nfl_drive_sim/outputs/p5/player_stats.parquet": PLAYER_STATS_SHA256,
    "backend/research/nfl_drive_sim/outputs/p5/raw/player_stats.parquet": RAW_PLAYER_STATS_SHA256,
    "backend/research/nfl_drive_sim/outputs/p5/raw/stats_player_week_2025.parquet": WEEKLY_2025_SHA256,
    "backend/research/nfl_drive_sim/outputs/p5/raw/stats_player_week_2026.parquet": WEEKLY_2026_SHA256,
    "backend/research/nfl_drive_sim/outputs/p5/eligible_player_games.csv": P6_ELIGIBLE_SHA256,
    "backend/research/nfl_drive_sim/outputs/p3/manifest.sha256": MANIFEST_SHA256,
    "backend/research/nfl_drive_sim/outputs/p3/derived/features_v5.parquet": FEATURES_SHA256,
    "backend/research/player_gs_v1/outputs/fit_2015_17.json": FIT_SHA256,
    "backend/research/player_gs_v1/eligible/eligible_player_games.parquet": ELIGIBLE_PARQUET_SHA256,
}

_PINS_CHECKED = False


def assert_pins() -> None:
    """Hash every allow-listed file, and the depth-chart listing, before a load."""
    global _PINS_CHECKED
    if _PINS_CHECKED:
        return
    for relative in FILE_SHA256:
        assert_allow(REPO / relative)
    listing = DEPTH_DIR / "SHA256SUMS"
    digest = sha256_file(listing)
    if digest != DEPTH_DIR_SHA256:
        raise PinError(f"depth listing hash {digest} != {DEPTH_DIR_SHA256}")
    _PINS_CHECKED = True


def read_pinned_text(path: Path) -> str:
    """Pinned text. ``assert_pins`` runs before the file is opened."""
    assert_pins()
    return assert_allow(path).read_text()
for _season, _digest in PBP_SHA256.items():
    FILE_SHA256[f"backend/research/nfl_drive_sim/outputs/p3/derived/pbp_model/{_season}.parquet"] = _digest


class PinError(RuntimeError):
    """A read is off the allow-list, hashed wrong, or would write a pin."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative(path: Path) -> str:
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(REPO).as_posix()
    except ValueError as exc:
        raise PinError(f"path is outside the repo: {resolved}") from exc


def assert_allow(path: Path) -> Path:
    """Refuse ``.cache``, network paths, and any file that is not pinned."""
    resolved = Path(path).resolve()
    if ".cache" in resolved.parts:
        raise PinError(f"refusing .cache read: {resolved}")
    relative = _relative(resolved)
    if relative in FILE_SHA256:
        digest = sha256_file(resolved)
        expected = FILE_SHA256[relative]
        if digest != expected:
            raise PinError(f"{relative} hash {digest} != {expected}")
        return resolved
    if resolved.parent == CARDS_DIR.resolve() and resolved.suffix == ".pkl":
        _assert_card(resolved)
        return resolved
    raise PinError(f"not on the player-gs-v1 allow-list: {relative}")


def _manifest_lines() -> dict[str, str]:
    text = assert_allow(MANIFEST_PATH).read_text()
    found = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        digest, name = line.split("  ", 1)
        found[name] = digest
    return found


def _assert_card(path: Path) -> None:
    listing = _manifest_lines()
    name = f"derived/cards/{path.name}"
    expected = listing.get(name)
    if expected is None:
        raise PinError(f"{name} is not in the P3 manifest")
    digest = sha256_file(path)
    if digest != expected:
        raise PinError(f"{name} hash {digest} != {expected}")


def assert_v5_replay() -> str:
    """The team-prior source is the pinned no-market replay, byte for byte."""
    digest = sha256_file(assert_allow(V5_REPLAY_PATH))
    if digest != V5_REPLAY_SHA256:
        raise PinError(f"v5_replay.py hash {digest} != {V5_REPLAY_SHA256}")
    return digest


def read_parquet(path: Path, columns: list[str] | None = None) -> pd.DataFrame:
    assert_pins()
    frame = pd.read_parquet(assert_allow(path), columns=columns)
    assert_no_market_columns(frame, Path(path).name)
    return frame


def read_bytes(path: Path) -> bytes:
    assert_pins()
    return assert_allow(path).read_bytes()
