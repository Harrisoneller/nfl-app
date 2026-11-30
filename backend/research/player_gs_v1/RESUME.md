# player-gs-v1 checkpoint

The draft preregistration is `P7_PREREG.md`. `LOCKED_PREREG_SHA256` is still `PLACEHOLDER_QA_LOCK`. No 2019-2025 scoring has been run. Run 2 of the 2018 check is `outputs/dev_2018_coverage_run2.json`. `test_sentry_event_scrub` fails on this branch and passes on main `bb7e11a7` because main's test passes `LoggingIntegration(event_level=logging.ERROR)` and this branch's copy does not.

Branch: `research/player-gs-v1`. Flag: `PLAYER_GS_V1_ENABLED = False`. Live `app/` does not import this package.

## Build list

| Item | State |
| --- | --- |
| Team prior from pinned `v5_replay.py` (`bee8006b5b3096e7c1bc3ff53afc2cb211b417e2e1b7ca66e47ac442ff9892d3`) | Done. `assert_v5_replay` checks the file bytes. `replay_week` supplies margin and total. The drive cards stay the frozen P3 cards. |
| Play-level pass calls on score, clock, and down, plus a game-level PROE draw | Done. `script.simulate_script`. Logit and PROE sd are the 2015-17 fit. |
| Pace from both teams | Done, by reusing each team's situation pace on the frozen card. |
| Team volume, including sacks and scrambles | Done. `script.team_box`. |
| Shrunk shares, depth-chart slot prior, MVP injury cascade | Code done and used for shares and slots. Pinned charts have no injury-status column, so the 2018 run treated every charted player as active. The cascade itself is unit-tested. |
| Defense-adjusted efficiency, shrunk, shared team draw | Done. Funnel slope and the team/player log split are in `outputs/fit_2015_17.json`. |
| Touchdowns from simulated drives | Done. Pass/rush split follows the draw's pass rate. Receiving TDs sum to passing TDs. |
| QB-exit mixture | Done. Exit probability 0.15600522193211488, sit-given-exit 0.6359832635983264, beta (1.6748138454859445, 1.528762868366455). |
| 10k joint draws, median, p10, p90 | Done. `N_SIMS = 10000`. Summaries also store q05, q25, q75, q95 for the dev check. |
| Reconciliation asserts | Done on the games that ran. Max abs error 4.547473508864641e-13. |
| Feature flag only, no live wiring | Done. |
| CPU and peak memory | Done. See below. |
| Dispersion either fit on 2015-17 or locked as a scalar | Done. Procedures and locked scalars are in `outputs/fit_2015_17.json`. |

## 2018 dev check

Fit seasons were 2015-17 only. 2018 was dev only. 256 regular-season games, 254 ran, 2 dropped (`2018_04_NYJ_JAX`, `2018_12_NYG_PHI`), drop rate 0.0078125. The dev bar was QB attempts and passing-yards 80% coverage ≥ 0.74. Both cleared: attempts 0.8261648745519713, passing yards 0.8691756272401434. `dev_check_passed` is true. This was not iterated after the result.

Median bias is the median of (q50 − actual). Negative means the median sits below the actual.

| Stat | n | 50% | 80% | 90% | median bias |
| --- | ---: | ---: | ---: | ---: | ---: |
| attempts | 558 | 0.525089605734767 | 0.8261648745519713 | 0.9032258064516129 | -4.0 |
| completions | 558 | 0.5609318996415771 | 0.8422939068100358 | 0.9229390681003584 | -3.0 |
| passing_yards | 558 | 0.525089605734767 | 0.8691756272401434 | 0.9390681003584229 | -35.27156393094765 |
| carries | 1157 | 0.5116681071737251 | 0.797752808988764 | 0.9014693171996543 | -3.0 |
| rushing_yards | 1157 | 0.44684528954191877 | 0.7709593777009507 | 0.8954191875540191 | -9.15331297132431 |
| targets | 3894 | 0.6199280945043657 | 0.8538777606574217 | 0.9304057524396507 | -1.0 |
| receptions | 3894 | 0.6173600410888547 | 0.8531073446327684 | 0.9350282485875706 | -1.0 |
| receiving_yards | 3894 | 0.46147919876733434 | 0.7958397534668721 | 0.9072932717000514 | -8.136313909759 |

Also stored, not part of the 0.74 bar: passing TDs 50/80/90 = 0.7383512544802867 / 0.8781362007168458 / 0.9247311827956989, bias -1; interceptions 0.7777777777777778 / 0.8888888888888888 / 0.9193548387096774, bias 0; rushing TDs 0.8867761452031115 / 0.9343128781331028 / 0.9611063094209161, bias 0; receiving TDs 0.8664612223934258 / 0.9288649203903441 / 0.9535182331792501, bias 0.

Compute, process time, 10k draws: mean 3.770909572906247 CPU-seconds per game, sum 965.3528506639992 CPU-seconds, mean 56.78546180376466 CPU-seconds per week, peak RSS 1911528 KB. Source: `outputs/dev_2018_coverage.json`.

## Prereg items

`P7_PREREG.md` does not exist. Nothing below is locked.

1. Primary metric. Partial. The two calls, the pinball CRPS, Holm at family-wise 0.10, and the primary verdict rule are in `run_p7.py`. Comparator (a) is shipped opp-v1 coefficients with team points from `replay_week` and no prop anchor. Comparator (b) is a trailing EWMA with half-life 4 games and minimum history 2, plus walk-forward residual quantiles by position. TD and INT are on (b) only. The asymmetric reading of (a) is implemented as: a FAILURE versus (a) blocks primary SUCCESS and does not by itself make the primary call FAILURE. The prose prereg was not written.

2. Inference and MDE. Partial. Webb wild cluster by (season, week), seed 20261115, B=999, is implemented and not run. MDE was computed and written to `outputs/mde.json` by `mde.py` from commit `eeb6545f4301f76649aadf0d24410267f1906ef6`. Player-game `d` matches the mean of stat-row `d` (max abs 1.1102230246251565e-16). Source sd(d) = 0.12494492276396313, design effect = 1.3080459843535017, eligible n = 33322, SE = 0.0007828248236504368, MDE = 1.6448536269514722 × SE = 0.0012876322504490677. SUCCESS / FAILURE / INCONCLUSIVE is `call_from_interval`. A drop rate above 0.02 sets the single verdict string to VOID.

3. Reported, not deciding. Not started as a prereg section. The 2018 dev JSON has median MAE, 50/80/90 coverage, and median bias by stat. No PIT histogram or uniformity statistic was computed.

4. Splits. Partial. Fit 2015-17 and dev 2018 are done. Walk-forward 2019-25 code is in `score_walk.py` and was not executed. 2026 forward-freeze weeks were checked on the pinned schedule against 2026-11-29 17:38 UTC: weeks 13, 14, 15, 16, 17, and 18 have a first regular-season kickoff still in the future. Week 12 had already started (first kickoff 2026-11-26). No freeze file was written.

5. Gates. Partial. G5 spy tests are in `backend/tests/research/test_player_gs_v1.py` (banned names, no network import, allow-list, flag off). G1-G4 are not written into a prereg. D5 is not written down. Reconciliation was asserted on the 2018 games that ran, not on a scored window.

6. Eligibility and drops. Partial. Eligible parquet is `eligible/eligible_player_games.parquet`, sha256 `b3ea792eca69bafcd6b9c038672e8fb159fff084b8d75e7cc77bed0d8a4e0197`, n = 33322, seasons 2019-2025, from P6 keys `9ba913512e13f41db49be7340520ff68d2683f5d6a6c98d3fdc76333c4f2d181`. It has no actuals. The scorer treats a missing actual as unscored and a missing input or non-finite quantile as a drop. `write_result` uses one verdict string in `results.json` and `report.md`. That path was not executed.

7. Pins and allow-list. Done in `pins.py`, not copied into a prereg. Schedule `255e7c524e53d66ce8cf1cdfe0d5a2ec21d8241d2e4393e918b26012b8e8ba1b`. Player stats `f04616ea1afbe7c0a5d5e2708386dacfbf999f62af15b45a4dc3e8e8e93abae4`. Derived pbp 2015-2026 hashes are `PBP_SHA256`. Depth directory `abc6177dfc016689d59a6374dbe068f8347bde30634296cff46ae6e6a524835a`. `v5_replay.py` `bee8006b5b3096e7c1bc3ff53afc2cb211b417e2e1b7ca66e47ac442ff9892d3`. Reads of `.cache`, unknown paths, and writes of pinned files are refused.

8. 2018 dev check. Done. Result is in `outputs/dev_2018_coverage.json` and the table above. The 0.74 bar was met. It was not loosened.

9. Cost cap. Not started as a written cap. The measurement above is the input. No Odds API call was made. Spend on this checkpoint is $0.

## Open issues

- `P7_PREREG.md` is absent, so QA cannot lock a hash.
- 2018 passing-yards 80% coverage is 0.8691756272401434, above the G2 band [0.75, 0.85]. The dev bar was only ≥ 0.74. Do not loosen G2. Do not refit on 2018 to chase the band.
- Volume medians sit below the 2018 actuals (attempts -4, passing yards about -35).
- Two 2018 games dropped. The cause was not diagnosed after the run finished.
- Touchdown and interception intervals on 2018 are wide of 50%.
- Pinned depth charts cannot drive the injury cascade until a status column exists.
- `score_walk.py` is untested on a real week. It must not be run until the prereg hash is locked.

## Next steps

1. Write `research/player_gs_v1/P7_PREREG.md` with `Status: draft`, using the hashes, n, MDE, 2018 table, and compute numbers already in this folder. Do not refit. Do not rescore 2018. Do not score 2019-2025.
2. Leave `LOCKED_PREREG_SHA256` as `PLACEHOLDER_QA_LOCK`.
3. State the cost cap from the measured 3.770909572906247 CPU-seconds per game. Do not start another timing run.
4. Name 2026 weeks 13 through 18 as the forward freeze. Do not write the freeze.
5. Stop for QA. Do not call `python -m research.player_gs_v1.run_p7`.
