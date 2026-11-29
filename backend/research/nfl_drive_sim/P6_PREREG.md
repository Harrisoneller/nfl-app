# P6 preregistration

Status: draft

This document is a draft. It does not score a player-game outside the 2018 dev season, and the 2018 numbers below are the spread used for the minimum detectable effect. They are not the P6 result.

## Primary metric

One metric. For each gated player-game-stat, d is the absolute error of the sim mean minus the absolute error of the player-opp-v1 mean. The sim mean is the mean of the frozen draws. The player-opp-v1 mean is `mean_from_quantiles` on that model's quantile grid. Stats are then divided by the 2018 scale in the table below, averaged within the player-game, and the reported number is the mean of those player-game scores.

d uses only these stat lines: attempts, completions, and passing yards for QB; carries and rushing yards for RB; targets, receptions, and receiving yards for RB, WR, and TE. Touchdowns are allocated and reported on the 2018 dev run. They are not in this metric.

A stat line is gated when the player has at least two prior games and the pre-week share clears the player-opp-v1 role floor: attempts share 0.40 for a quarterback, carry share 0.08 for a running back, target share 0.04 for a running back, wide receiver, or tight end.

SUCCESS if the mean d is negative and the 90% upper bound is negative. FAILURE if the 90% lower bound is positive. Otherwise INCONCLUSIVE.

A negative d is not market-blind superiority. The shipped player-opp-v1 coefficients embed a spread and implied-points relationship. This comparison replaces those inputs with the sim's own means and refits the coefficients on earlier seasons. It does not show that the sim is better than a market-blind version of that model.

## Interval

The 90% interval is the Webb wild cluster bootstrap in `webb_mean_interval`. Clusters are `(season, week)`. Weights are −√1.5, −1, −√0.5, √0.5, 1, √1.5, each with probability 1/6. 999 replicates. The generator is `numpy.random.default_rng(20261115)`. The 90% bounds are the 5th and 95th percentiles.

## Minimum detectable effect

SUPERSEDED. The figures in this section are not used for any decision.

They were computed from the pre-fix 2018 no-noise run. The inputs are the stat scales in the table below, the player-game score sample standard deviation 0.9012058371602234, the design effect 1.7147017571482344, and the 6293 player-games. The note is `outputs/p5/SUPERSEDED_no_noise_and_mde.txt`.

Each 2018 absolute sim error was divided by that stat's scale, and the player-game score is the mean of those scaled errors. Assume player-opp-v1 has the same spread and correlation 0 with the sim error. Then sd(d) = 1.274497517401787.

Using the current eligible n = 44788 with those superseded inputs gives SE = 0.007885921607618371 and a normal 90% minimum detectable |mean d| of 0.012971186758146062 scale-units. That number is superseded with the inputs. It is not a second rule.

| stat | 2018 n | scale |
| --- | ---: | ---: |
| attempts | 844 | 7.919426873056551 |
| completions | 844 | 5.333967488229941 |
| passing_yards | 844 | 66.09428612717566 |
| carries | 1368 | 3.8045639106802724 |
| rushing_yards | 1368 | 21.940320338089172 |
| targets | 4944 | 1.9521408590205456 |
| receptions | 4944 | 1.4665992517917101 |
| receiving_yards | 4944 | 21.03790194146438 |

## Eligible player-games

Regular-season player-games whose game is in the frozen primary set, which excludes 2018 and stops at the latest completed game in that set. Position is QB, RB, WR, or TE. The role gate above is already applied. n = 44788. The file is `outputs/p5/eligible_player_games.csv`, sha256 `9ba913512e13f41db49be7340520ff68d2683f5d6a6c98d3fdc76333c4f2d181`. It has no actual stat from the game being pinned.

The earlier n of 44736 came from a lookup that compared microsecond kickoff integers with nanosecond timestamps, so the cutoff did not bind and the last stored row was used. `_lookup` now compares timestamps with a strict `<`. An equal kickoff is out. The eligible file was recomputed after that fix. This is why n and the sha changed.

## Drops and voids

A drop is the whole game when either side lacks a quarterback or a running back, or when the allocation does not sum to the team total. The prior-start fallback is the prior charted quarterback, not the in-game passer. A model failure drops the game. The drop rate is dropped games divided by the games that contain pinned player-games. A rate above 2% voids the run. No SUCCESS, FAILURE, or INCONCLUSIVE call is issued on a void. Failing the role gate is not a drop.

## Walk-forward

For each week, the cutoff is the first regular-season kickoff that week, America/New_York. Shares, efficiencies, team pass rate, and sack rate use only player-games whose kickoff is strictly before that cutoff. An equal kickoff is out. The sim card is the frozen yards-per-play-off card for that week. `N_SIMS` is 10000. The per-game seed is the frozen `sim_seed`. 2018 is not in this set.

Skill-player rosters use the same pre-kickoff rule as quarterbacks. A weekly chart is that week's chart, read as of kickoff minus one hour. A 2025+ snapshot chart uses the latest `dt` strictly before kickoff. An equal timestamp is out.

### Comparator fit windows

`backend/research/nfl_drive_sim/opp_replay.py` refits `TEAM_VOLUME` and `QUANTILE_COEFS` on seasons strictly before the test season. The 2018 window is 2015, 2016, and 2017 only. A later test season uses every season strictly before that season. Within the test season the coefficients stay at that pre-season fit. Profiles update each week.

The frames passed to `prepare_weekly`, `player_profiles`, and `team_volume_ewm` keep only weeks strictly before the test week. The call order is `prepare_weekly`, `player_profiles`, `team_volume_ewm`, `project`, `mean_from_quantiles`.

The refit regresses team volume on the pre-week actual margin and the pre-week actual points. It does not use a closing line, an opener, or a market mean. At prediction, home `spread_team` is `sim_margin_mean` and away `spread_team` is the negative of that. Home implied points are `(sim_total_mean + sim_margin_mean) / 2`. Away implied points are `(sim_total_mean - sim_margin_mean) / 2`.

The shipped coefficients in `backend/app/services/player_opportunity_model.py` stay where they are. Research code swaps in the refit only for the duration of `project`.

### Copied constants

Share half-lives (targets 4 games, carries 2, attempts 3) and the team-volume half-life (6 games) are copied from player-opp-v1. The league defaults in `player_layer_config.py` are copied from that model as well. They were not estimated on 2015-17. The file sha256 is `d535c987fe5f9cb1b3e2a2d5fbf2563bf490c4b310724896a11ff4c35acb21e6`.

The noise scales in that file are the 2015-17 residual sample standard deviations. Attempt, completion, and yards-per-attempt noise is fit on quarterbacks. Carry and yards-per-carry noise is fit on running backs. Target, catch-rate, and yards-per-target noise is fit on running backs, wide receivers, and tight ends, with at least two prior games. Efficiency residuals require at least five counted plays. Yard residuals are log residuals. Share, completion-rate, and catch-rate residuals are additive.

| scale | value |
| --- | ---: |
| att_sh | 0.20940756641369596 |
| car_sh | 0.166751175201867 |
| tgt_sh | 0.06683077185672165 |
| ypa | 0.2976377028963086 |
| ypc | 0.5373153769095761 |
| ypt | 0.6185950651502512 |
| comp | 0.10040647946741432 |
| cr | 0.1962787273922952 |

## Known limitations

No calibrated-distribution claim is made for quarterback passing lines. In the kept 2018 noise run, attempts (n = 866) have 80% coverage 0.16397228637413394 and 90% coverage 0.22055427251732102. Passing yards have 80% coverage 0.25635103926096997 and 90% coverage 0.3117782909930716. Coverage and CRPS are reported only. They are not used for decisions.

## Reported metrics

Coverage and CRPS are reported only. They are not the primary metric, they are not a second call, and they are not used for decisions. CRPS is not computed until P6 is scored.

SUPERSEDED. The no-noise table below is not used for any decision. `outputs/p5/dev_2018_player.csv` has no 0.25 or 0.75 quantile. Its central 50% is the linear interpolation of the saved quantile grid. Its 80% and 90% intervals are the stored q10-q90 and q05-q95. The file was built before the `_lookup` timestamp fix. It was not regenerated. The same superseded label covers `outputs/p5/dev_2018_metrics.json` and `outputs/p5/dev_2018_report.md`. See `outputs/p5/SUPERSEDED_no_noise_and_mde.txt`.

| stat | n | 50% | 80% | 90% |
| --- | ---: | ---: | ---: | ---: |
| attempts | 844 | 0.0533175355450237 | 0.09834123222748815 | 0.12677725118483413 |
| carries | 1368 | 0.0935672514619883 | 0.20614035087719298 | 0.260233918128655 |
| targets | 4944 | 0.17900485436893204 | 0.2750809061488673 | 0.3230177993527508 |
| passing_yards | 844 | 0.03909952606635071 | 0.07345971563981042 | 0.09834123222748815 |
| rushing_yards | 1368 | 0.07383040935672515 | 0.13230994152046785 | 0.17616959064327486 |
| receiving_yards | 4944 | 0.06067961165048544 | 0.12014563106796117 | 0.1595873786407767 |

`outputs/p5/dev_2018_noise_coverage.json` is the one 2018 rerun with the frozen noise scales, the fixed lookup, and 10,000 draws. 256 games, 0 dropped. Reconciliation max absolute error 4.547473508864641e-13. The 50% interval is the draw quantile from 0.25 to 0.75.

| stat | n | 50% | 80% | 90% | MAE |
| --- | ---: | ---: | ---: | ---: | ---: |
| attempts | 866 | 0.09699769053117784 | 0.16397228637413394 | 0.22055427251732102 | 13.610352540415704 |
| carries | 1392 | 0.4698275862068966 | 0.7435344827586207 | 0.8304597701149425 | 4.476449209770115 |
| targets | 4849 | 0.5112394308104764 | 0.7401526087853165 | 0.8197566508558466 | 2.1118615590843475 |
| passing_yards | 866 | 0.14087759815242495 | 0.25635103926096997 | 0.3117782909930716 | 97.86045404067032 |
| rushing_yards | 1392 | 0.4209770114942529 | 0.7449712643678161 | 0.8347701149425287 | 26.62572125504072 |
| receiving_yards | 4849 | 0.4402969684471025 | 0.7541761187873789 | 0.8583213033615178 | 20.022916915636305 |

The first 2018 noise run dropped 63 games because a noisy share vector could clip to zero and leave plays unallocated. That output is superseded and is not used for any decision. The original bytes were not still on disk, so the file was regenerated with the pre-fix allocator, the same seeds, and the same scales. It is `outputs/p5/dev_2018_noise_coverage_SUPERSEDED_run1.json`, labeled REGENERATED. Its sha256 is in `outputs/p5/dev_2018_noise_coverage_SUPERSEDED_run1_NOTE.txt`. The allocator now restores the pre-noise weights on those draws. The scales were not changed. The table above is the rerun after that fix.

## Roster coverage

On the depth charts below, every regular-season team-game in an eligible season had a non-empty pre-kickoff skill roster. Weekly charts are kickoff minus one hour. Snapshot charts are the latest `dt` strictly before kickoff.

| season | team-games | covered |
| --- | ---: | ---: |
| 2016 | 512 | 512 |
| 2017 | 512 | 512 |
| 2019 | 512 | 512 |
| 2020 | 512 | 512 |
| 2021 | 544 | 544 |
| 2022 | 542 | 542 |
| 2023 | 544 | 544 |
| 2024 | 544 | 544 |
| 2025 | 544 | 544 |
| 2026 | 302 | 302 |

The 2026 count is 302 team-games through week 11.

| chart | sha256 |
| --- | --- |
| 2015 | `7a3e6d83c47bc77459725d4f1e6f5b80dd98f30087a8d69fba904870e8494fcb` |
| 2016 | `05b6f8b4efb39575d92ba1022a96ac3523e913bde88fc62bfd12e78299497d56` |
| 2017 | `50a72dddc0e2c96fa5693d7a842a416fe1008f5713ff3d1f381b3957ba5531a9` |
| 2018 | `77c1c25e608bfdd3042c6b10fb1e4ab5a071ef5cf787541b10bd8aced3eb3749` |
| 2019 | `f305983a7af6fa403645eb5d958ecf937268e4ea84738252547f52d7dbc3f52a` |
| 2020 | `8112ce05630de2232d3ee4156dae65d885e99b77b651c849287e6f2b089ee6a1` |
| 2021 | `b276164384bc9ae08d8116594d1520a0c38b3e7461f9410b2a1134c813e77c32` |
| 2022 | `60c34a9aee7b1cacd8f4f0cc84ef79d431390fe2be7f57fd1e7d27379389cd07` |
| 2023 | `b488ea94039a38bbc2caae010722a0a975bbf411e6a3cafd8e55dcb82e43a568` |
| 2024 | `e40f4a8618e765959c4c662db5e6821c01ba074f0382a647ed1a1f5f07a08266` |
| 2025 | `58dcc005d14abb027f650d73e13fdfb995eee7a3339e26adc6b8a1e0e6309f39` |
| 2026 | `ff2ea211a809746d0fc71c102c1f379ff9622ed32fa13799fb319b6c3564c08a` |

The chart bytes are `outputs/p6/inputs/depth_charts/`. `SHA256SUMS` lists each parquet. The directory hash is the SHA-256 of those `SHA256SUMS` bytes: `abc6177dfc016689d59a6374dbe068f8347bde30634296cff46ae6e6a524835a`. `DIRECTORY_SHA256` records that result and is not part of the hashed listing.

Charts for 2015 through 2025 match the P3 manifest. The 2026 file does not. The P3 manifest line is `f338cbdc10f11db907b592116f6aab5f28525fd8716111b8ebf094408980ddae`. The week-12 freeze sidecar is `6812a129ab717ea1e9e02381e81eaf3f07c0e4ddc22a846d1a5f398e70bd04ae`. The coverage file is `ff2ea211a809746d0fc71c102c1f379ff9622ed32fa13799fb319b6c3564c08a`.

Those are three pulls of the same public nflverse depth-chart file, not a local rewrite. The week-12 sidecar and the coverage file have the same columns. The week-12 file has 838832 rows, 10144 team snapshots, and a latest `dt` of 2026-11-25T07:01:54Z. The coverage file has 860213 rows, 10432 team snapshots, and a latest `dt` of 2026-11-29T07:01:16Z. The P3 bytes are not on this machine; only that recorded hash is. The coverage count uses `ff2ea211`.

P6 rosters read that file through `skill_roster`. A snapshot row is used only when its `dt` is strictly before kickoff. A row at or after kickoff is out. `test_p6_roster_keeps_only_prekickoff_rows_of_the_pinned_2026_chart` checks that on these bytes.

## Pinned inputs

Mutable inputs are pinned by the bytes in the repo or by a sidecar. The noise scales are not changed.

| input | where | sha256 |
| --- | --- | --- |
| noise config | `player_layer_config.py` | `d535c987fe5f9cb1b3e2a2d5fbf2563bf490c4b310724896a11ff4c35acb21e6` |
| eligible set | `outputs/p5/eligible_player_games.csv` | `9ba913512e13f41db49be7340520ff68d2683f5d6a6c98d3fdc76333c4f2d181` |
| kept noise coverage | `outputs/p5/dev_2018_noise_coverage.json` | `0b0ea330f9cf8cb3f6eaa4f921052c89c7d8d2606d1cae5993bba4edaf99e7ba` |
| player stats | `outputs/p5/player_stats.parquet` | `f04616ea1afbe7c0a5d5e2708386dacfbf999f62af15b45a4dc3e8e8e93abae4` |
| raw player stats | `outputs/p5/raw/player_stats.parquet` | `4f05a9c5c6df6cc91647365c569c04707ce8c54b547b2ffdb7fe60647e0751df` |
| 2025 weekly stats | `outputs/p5/raw/stats_player_week_2025.parquet` | `2a461becaa9adb3c93a3074a3a31f1e960162a50163371a2d34e28393b5fff10` |
| 2026 weekly stats | `outputs/p5/raw/stats_player_week_2026.parquet` | `3568803029fcb57997e6e75a4779113b15269dbbd48a021d4efa3da9fcdd60b2` |
| schedule used for the coverage run | `outputs/totals/freezes/2026_w12_20261125T2000_update_sidecar/games.parquet` | `255e7c524e53d66ce8cf1cdfe0d5a2ec21d8241d2e4393e918b26012b8e8ba1b` |
| depth charts 2015-2026 | `outputs/p6/inputs/depth_charts/` | directory `abc6177dfc016689d59a6374dbe068f8347bde30634296cff46ae6e6a524835a` |

Derived play and card files stay at the hashes already in `outputs/p3/manifest.sha256`. `sim_config.py` stays at `f60cd566e06e87f66d000f8ec8f3afc4bd4e3b8ed91711374c005fe0e3be7ecb`.

## Outputs

P6, when it is scored, writes `outputs/p6/per_player.csv` and `outputs/p6/report.md`. `run_p6.publish` copies the locked P3 manifest lines into `outputs/p6/manifest.sha256` and appends the new files. It does not open the P3 manifest for writing. If `P6_PREREG.md` has the line `Status: locked`, `publish` raises and writes nothing. The runner does not rewrite this preregistration.

## Market-blind

No line, odds, prop, or prediction-market price is an input, a prior, a weight, or a target. Market data is allowed only for grading and evaluation after the projection exists. These paths are not imported and not called:

- `build_week_model`
- `market_ratings`
- `backtest_v5.py`
- shipped margin and total coefficients
- `player_predictions_service` anchor shift
- `player_props`
- `over_prob`
- any Odds API call
