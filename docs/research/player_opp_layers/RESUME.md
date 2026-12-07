# Resume: player-opp layers

Paused 2026-11-30. Harrison asked to stop for a few days. This file is a handoff, not a preregistration. No model was fit, no sim or walk-forward was run.

Status after the 2026-12-07 resume: the snapshot roster reader, three unit tests, and `PLAN.md` are on this branch. On the 4,941 eligible 2025 player-games, `no_roster` is 4,941 before the snapshot fallback and 0 after it. The 1,326 breakdown below is unchanged. No walk-forward was run.

Branch `research/player-opp-layers` starts at `410180f335a7926ab35943395822ee0752ee3b4a` (locked P7, `research/player-gs-v1`). Do not commit onto `research/player-gs-v1`. Do not edit `backend/research/player_gs_v1/P7_PREREG.md` or anything under `backend/research/player_gs_v1/outputs/p7`.

## What's done

Read-only checks against the pinned files, from this commit. The P7 drop ledger was reproduced without rescoring.

- P7 (`outputs/p7/results.json`): verdict VOID, drop rate 18.9% (6,306 / 33,322). `no_roster` 4,980. `player_missing` 1,326. CPU 7,348.75 seconds (2.04 hours).
- Eligible player-games: 33,322. By season: 2019 4,420, 2020 4,574, 2021 4,846, 2022 4,840, 2023 4,875, 2024 4,826, 2025 4,941.
- Excluding 2025, the drop rate is still 4.81%: (1,326 + 39) / (33,322 − 4,941) = 1,365 / 28,381.
- The 4,980 `no_roster` rows are 4,941 in 2025 plus 39 in two earlier games (17 in 2020, 22 in 2023). `player_missing` is entirely 2019–2024.
- Cause of the 2025 wipeout: `backend/research/nfl_drive_sim/outputs/p6/inputs/depth_charts/2025.parquet` has 554,215 rows and no `week` column. Columns are `dt`, `team`, `player_name`, `espn_id`, `gsis_id`, `pos_grp`, `pos_abb`, `pos_slot`, `pos_rank`. `dt` is an ISO string with `Z` (221 distinct instants, 2025-08-03 10:09:07Z through 2026-03-14 07:32:09Z). `pandas` reads it as `datetime64[us, UTC]`. Skill labels `QB`/`RB`/`WR`/`TE` are present (about 20 skill players per team-snapshot). `_index_roster` in `backend/research/player_gs_v1/dev2018.py` keeps only rows with `week` not null, so every 2025 player-game misses the roster. `score_walk.py` then drops the whole game as `no_roster` when either side has no QB.
- The same weekly-chart rule, applied to the pinned charts and the eligible file, reproduced `no_roster` 4,980 and `player_missing` 1,326. A game drops as `no_roster` when either side's chart has no `QB` row. `player_missing` is an eligible id that is not on a chart which does have a QB.

## What's partial

- The roster reader is not changed. No tests were added. The 2025 "how many of 4,941 would resolve" count was not run.
- `PLAN.md` was not written.
- Unique-player counts inside the 1,326 were not finished. The last aggregation was interrupted. Counts below are player-games.
- Two name collisions were checked after the first pass and moved by hand (see the breakdown). That correction was not re-swept through every row.

## Findings so far

### 1,326 `player_missing` player-games

Season: 2019 98, 2020 191, 2021 331, 2022 232, 2023 216, 2024 258.

Position: QB 67, RB 416, TE 208, WR 635.

| season | QB | RB | TE | WR |
| --- | ---: | ---: | ---: | ---: |
| 2019 | 5 | 27 | 21 | 45 |
| 2020 | 7 | 75 | 34 | 75 |
| 2021 | 23 | 92 | 51 | 165 |
| 2022 | 10 | 92 | 31 | 99 |
| 2023 | 12 | 65 | 34 | 105 |
| 2024 | 10 | 65 | 37 | 146 |

Buckets are player-games. The pinned depth charts have names and `gsis_id`. They have no practice-squad status, so callups cannot be separated from one-week omissions. There is no true same-person id join in this set. Two same-name rows are different people and were taken out of the join buckets.

| bucket | n | what it is | examples | proposed fix (not built) |
| --- | ---: | --- | --- | --- |
| chart hole | 572 | On this team's chart in other weeks of the same season, missing this week. 571 from the sweep, plus Michael Carter, RB `00-0036924`, 2021 week 15 NYJ. That week the chart has CB Michael Carter `00-0036501`, a different player. The RB is charted in 16 other 2021 NYJ weeks. | Todd Gurley, 2019 week 7 LA. Damien Williams, 2019 week 5 KC. | Do not read a later week. For a player with prior games on that team, keep the last pre-kickoff chart depth when this week's chart exists but omits him. A real practice-squad source would still be required to tell an elevation from a cut. |
| mid-season chart add | 548 | First chart row for this team is a later week. Not on the chart yet. | Duke Johnson, 2019 week 1 HOU. Johnny Holton, 2019 week 1 PIT. | Do not fill from a future chart. Needs a dated transaction or roster file whose stamp is before kickoff. Until that file is pinned, these stay dropped. |
| absent from that season's chart | 100 | Id exists on some other season's chart, not on any team in the drop season. 99 from the sweep, plus Rodney Smith, RB `00-0035957`, 2021 week 4 CAR. He is charted only in 2020 (6 CAR weeks). WR Rodney Smith `00-0029934` is a different person. | Reggie Bonnafon. Deontay Burnett. Keith Kirkwood. | Same as a callup: the depth chart never lists them that year. Pin a pre-kickoff roster with status, or leave them dropped. |
| charted earlier only | 64 | On this team's chart in earlier weeks, gone afterward, and they still played. | Paul Perkins, 2019 weeks 8–10 DET. DeSean Jackson, 2020 week 16 PHI. | Prior-week chart can restore them only if a pre-kickoff roster still has them active. Copying every vanished player back would invent cuts who returned. |
| other team this week | 23 | Same `gsis_id` is on a different team's chart in the drop week. Trade or signing the weekly file has not moved. | Demaryius Thomas, 2019 week 2 NYJ, charted NE. Emmanuel Sanders, 2019 week 8 SF, charted DEN. Mohamed Sanu, 2019 week 8 NE, charted ATL. Nick Vannett, 2019 week 4 PIT, charted SEA. | The other team's row is not this team's roster. Do not use a later week. A dated transaction feed is the fix. |
| other team, other week | 17 | Charted for a different team in other weeks of the season, not this team and not this week. | Zach Zenner, 2019 week 7 NO. Lamar Miller, 2020 week 10 CHI. Phillip Dorsett, 2021 weeks 3 JAX and 6 SEA. | Same transaction lag. No leaky backfill. |
| absent from the roster source | 2 | `gsis_id` and display name are both missing from every 2015–2024 pinned chart. Other Newsomes and Brookses in the charts are different people. | Dazz Newsome, 2021 week 18 CHI, `00-0036907`. Jonathon Brooks, 2024 week 14 CAR, `00-0039344`. | Confirm the id against a pinned player crosswalk before the next lock. If the chart truly never had them, they stay a source hole. |
| same-person id / name join | 0 | The only name hits were the Carter and Rodney Smith pairs above. | | None. |

### 39 `no_roster` player-games

Both games have a full weekly chart on the side that failed. The QB position is missing for that one week. The other side has a QB. `score_walk` drops every eligible player in the game.

- `2020_13_DEN_KC` (2020-12-06): 17 eligible, 9 DEN and 8 KC. DEN week 13 has 52 chart rows and zero `QB` rows. Drew Lock `00-0035704` is QB1 in weeks 12 and 14 and threw 28 passes in this game. Kendall Hinton is on the week-13 chart as WR, not QB. KC lists Patrick Mahomes. This is not the week-12 Kendall Hinton start.
- `2023_11_NYG_WAS` (2023-11-19): 22 eligible, 9 NYG and 13 WAS. NYG week 11 has 53 rows and zero `QB` rows. Tommy DeVito `00-0038476` threw 26 passes and is not on that chart. He is QB2 in week 7 and QB1 from week 12. Daniel Jones is charted weeks 1–10 only. WAS lists Sam Howell.

Proposed fix, not built: if the week chart has skill players and no QB, copy QB rows from the latest earlier week that has one. That is week 12 for Denver (Lock) and week 10 for the Giants (Jones). Do not copy a later week. That still leaves DeVito off the Giants chart. His week-10 attempts are pre-kickoff for week 11, so a prior-start fill can add him without reading week 11 or week 12. The target game's passer stays unused.

### Snapshot comparison, when the reader is built

Both instants have to go through `kickoff_ns` in `backend/research/player_gs_v1/data.py`. This pandas build stores aware times as microseconds. `Timestamp.value` is nanoseconds. `datetime64[us].astype("int64")` compared with `Timestamp.value` treats a later snapshot as earlier, which is the leak `P7_PREREG.md` already records for kickoffs. Equal `dt` is out. Weekly rows still win when `week` is present. The lookup instant is that game's kickoff, not the week's first kickoff. Shares stay on the week cutoff.

## Exact next steps

1. In `dev2018.py`, extend `_index_roster` and `_roster` for snapshot rows (`dt`, `team`, `gsis_id`, `pos_abb`, `pos_rank`). Keep the weekly path as it is. Pass `game.kickoff_et` from `score_walk.py` and from the 2018 calls. Do not change `fit.py`.
2. Tests in `backend/tests/research/`, named so a player-gs roster run is obvious: synthetic snapshot rows; a snapshot after kickoff is ignored (and the stored integer equals `Timestamp.value`, not the microsecond `astype`); 2025 eligible player-games resolve. Record the resolve count. No fit, sim, or walk-forward.
3. Write `docs/research/player_opp_layers/PLAN.md`, about one to two pages, not a prereg. Base is stripped opp-v1. Layers, QB first, then RB/WR/TE: game script from the market-blind v5 `replay_week` (no 10,000-draw drive sim), pace from both teams' pre-kickoff plays per game, opponent defense as a residual that the earlier opp-v1 test found null out of sample. Each layer mixes back toward opp-v1 with a capped weight so a bad residual cannot move coverage. Eval: same eligible set; primary standardized CRPS versus stripped opp-v1; per-layer ablation; 50% coverage in [0.45, 0.55] and 80% in [0.75, 0.85], and the gap to those targets must not get worse than opp-v1, per position × stat; median-bias and MAE guards (gs-v1's median sat low, and its MAE was more than 2% worse than opp-v1 on every volume cell); Holm; a VOID preflight that dry-runs eligibility and roster resolution on every season before any locked run, including the 2025 snapshot rule and the two QB holes above. Market-blind: no lines, odds, props, ADP, or prediction-market data as inputs, priors, weights, or fit targets. The shipped opp-v1 volume coefficients stay frozen; the margin and points fed to them are the no-market replay, the same substitution P7 used.
4. The plan must say a successor study needs a new prereg approved by Harrison. Seasons 2019–25 are already seen, so they are exploratory only. Confirmatory window: 2027 regular season, or a forward freeze of 2026 weeks whose kickoff is after that prereg plus 2027. As of this pause the pinned schedule freeze is 2026 week 12 (2026-11-25), so a lock today leaves only weeks 13–18 of 2026 unseen. That stub alone is small. The read cannot close before the 2027 regular season ends (January 2028). Power, using P7's sd(d) 0.12494492276396313 and design effect 1.3080459843535017, not a new measurement: one season at n = 4,941 has SE 0.002033 and an 80% two-sided MDE of 0.00506 at the 90% normal quantile. Two seasons, n = 9,882, MDE 0.00357. Weeks 13–18 plus 2027, n = 6,588, MDE 0.00438. QB eligible is about 530–590 a season, so a QB-only screen is roughly three times wider. These MDEs are planning figures for the unwritten plan.
5. Compute note for that plan, from P7's 2.04 CPU-hours and the 2018 gate of about 3.7 CPU-seconds per game inside the 10,000-draw sim. The layers should not rerun that sim. Treat anything past the sim as well under one CPU-hour per 2019–25 exploratory pass, and the roster preflight as minutes. Do not time it by running the model.
6. After the tests and `PLAN.md`, open a draft PR only. Do not merge, deploy, or touch Railway or production.
