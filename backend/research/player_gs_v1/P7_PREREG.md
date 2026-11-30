# P7 preregistration, player-gs-v1

Status: draft

This document is a draft. QA locks it by replacing `LOCKED_PREREG_SHA256` in `run_p7.py`. That constant is `PLACEHOLDER_QA_LOCK`. The runner refuses to score while the preregistration sha256 differs from that constant. This draft does not score 2019-2025. The 2018 gate table is run 3. Runs 1 and 2 are superseded (leaky) and were not overwritten.

The flag `PLAYER_GS_V1_ENABLED` stays false. No live route imports this package.

2019-2025 have already been scored by P6 and by PR 57 with related models. That is a disclosure. It is not an input.

## 1. Primary metric

One metric. For a scored stat-row,

```text
d_row = (CRPS(Q_new, y) - CRPS(Q_comp, y)) / scale[stat]
```

`scale[stat]` is the sample standard deviation, divisor n − 1, of the actual on role-gated 2015-17 regular-season player-games. The values are frozen in `outputs/fit_2015_17.json` under `crps_scales`. They are not recomputed on 2018 or on 2019-2025.

| stat | scale | n |
| --- | ---: | ---: |
| attempts | 10.550513924884438 | 1469 |
| completions | 7.2257669935680156 | 1469 |
| passing_yards | 87.210920044371 | 1469 |
| passing_tds | 1.1785432168319512 | 1469 |
| interceptions | 0.9143163297987266 | 1469 |
| carries | 7.1744209670475865 | 3126 |
| rushing_yards | 36.8193036355216 | 3126 |
| rushing_tds | 0.5556236085425111 | 3126 |
| targets | 3.310240079925877 | 10305 |
| receptions | 2.325989732728883 | 10305 |
| receiving_yards | 33.32785059858709 | 10305 |
| receiving_tds | 0.45601491047854104 | 10305 |

CRPS is the trapezoid pinball integral in `crps_from_quantiles`. The quantile grid is 0.05, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95. The function extends the grid to 0 and 1 by the slope of the end segments, the same tail rule as `mean_from_quantiles`, and integrates each segment with 8 midpoint pinball evaluations. The new model's quantile is the empirical quantile of its 10,000 draws. A negative d_row means the new model is closer to the actual.

Within a player-game, d is the unweighted mean of that player-game's d_row values. Each scored stat in the player-game has weight 1. Position does not get a second weight. The reported d is the unweighted mean of those player-game values. A quarterback and a receiver each count once.

### Comparator (a)

Live `player-opp-v1` with the market terms stripped. The coefficients are the shipped `TEAM_VOLUME` and `QUANTILE_COEFS` in `backend/app/services/player_opportunity_model.py`. They are not refit. The prop-anchor shift is off. Team points are the no-market `replay_week` margin and total from `v5_replay.py`, sha256 `bee8006b5b3096e7c1bc3ff53afc2cb211b417e2e1b7ca66e47ac442ff9892d3`. Home `spread_team` is that margin. Away `spread_team` is its negative. Home points are `(total + margin) / 2`. Away points are `(total - margin) / 2`.

Those shipped coefficients were fit in-sample on seasons that overlap 2019-2025. The asymmetric reading, as `primary_verdict` implements it: a FAILURE versus (a) blocks primary SUCCESS. A FAILURE versus (a) does not, by itself, make the primary call FAILURE.

(a) scores attempts, completions, passing yards, carries, rushing yards, targets, receptions, and receiving yards. Touchdowns and interceptions are not in (a).

### Comparator (b)

The player's trailing EWMA of the stat, half-life 4 games, minimum history 2 prior games. `stat_ewma` returns None when fewer than 2 games have a kickoff strictly before the cutoff. That stat is then left out of (b) for that player-game. It is not a drop. If every (b) stat is left out, the player-game is absent from d for (b). It is still not a drop.

Residual quantiles are walk-forward. For the week being scored, the pool is regular-season player-games with kickoff strictly before that week's cutoff and at least 2 prior games. The residual is actual minus that player-game's pre-game EWMA. The pre-game EWMA is the shifted EWMA, so the game's own actual is not inside it. Quantiles are the empirical quantiles of those residuals at the grid above, separately for each position and stat. A position-stat cell with fewer than 30 residuals has no naive quantile that week, and the stat is left out of (b) for that position. The forecast quantile is the pre-game EWMA plus the residual quantile.

(b) scores every stat in the scale table, including passing touchdowns, interceptions, rushing touchdowns, and receiving touchdowns. Touchdowns and interceptions are scored against (b) only.

### Holm

Two one-sided tests of mean d < 0, family-wise alpha 0.10. The one-sided p-value is `(1 + count of Webb draws with mean >= 0) / (999 + 1)`. Order the two p-values. The smaller is rejected when its mean is negative and its p-value is at most 0.05. The larger is rejected only if the smaller was rejected, its mean is negative, and its p-value is at most 0.10. This is `holm_success`.

Primary SUCCESS requires Holm rejection of (b), the unadjusted call of (b) equal to SUCCESS, and the unadjusted call of (a) not equal to FAILURE. Primary FAILURE is the unadjusted call of (b) equal to FAILURE. Every other pair is primary INCONCLUSIVE. This is `primary_verdict`.

## 2. Inference

Clusters are `(season, week)`. The interval is the Webb wild cluster bootstrap. Weights are −√1.5, −1, −√0.5, √0.5, 1, √1.5, each with probability 1/6, the last weight absorbing the remainder so the six sum to 1. B = 999. The generator is `numpy.random.default_rng(20261115)`. The 90% bounds are the 5th and 95th percentiles of the 999 bootstrap means. One generator for the pair of comparators, (a) drawn first. `call_from_interval` is:

- SUCCESS if the mean is negative and the 90% upper bound is negative.
- FAILURE if the 90% lower bound is positive.
- INCONCLUSIVE otherwise.

The spread is a proxy from PR 57 commit `eeb6545f4301f76649aadf0d24410267f1906ef6`, files `per_player_game_d.csv` and `per_stat_row_d.csv`. It is the spread of that study's refit-minus-incumbent contrast. It is not the spread of player-gs-v1. The player-game column `d` matches the mean of the stat-row column `d` in the same player-game. The maximum absolute gap is 1.1102230246251565e-16. Source player-games: 39841. Source stat-rows: 138282. Source sd(d), divisor n − 1: 0.12494492276396313. Clusters: 158. Design effect: 1.3080459843535017. Eligible n: 33322.

```text
SE = 0.12494492276396313 * sqrt(1.3080459843535017 / 33322)
   = 0.12494492276396313 * sqrt(1.3080459843535017) / sqrt(33322)
   = 0.0007828248236504368
```

`1.6448536269514722 * SE = 0.0012876322504490677` is the half-width of a normal 90% interval. It is not an MDE. The 80% power MDE is `(z_{1-alpha/2} + 0.842) * SE`. The power quantile 0.842 is the locked constant. Alpha 0.10 is two-sided, so `z = 1.6448536269514722`. The Holm first test uses alpha/2 = 0.05, two-sided, so `z = 1.959963984540054`.

```text
MDE(alpha 0.10) = (1.6448536269514722 + 0.842) * 0.0007828248236504368 = 0.0019467707519627354
MDE(alpha 0.05) = (1.959963984540054 + 0.842) * 0.0007828248236504368 = 0.002193446962072443
```

The planning MDE is the Holm figure, 0.002193446962072443. Both numbers are reported. Neither changes the call.

The design effect is `(SE_source / (sd / sqrt(n_source)))^2`, with `SE_source` the cluster-robust standard error `sqrt(G/(G-1) * sum of squared within-cluster sums of (d - mean) / n_source^2)`. Neither MDE changes SUCCESS, FAILURE, or INCONCLUSIVE.

A drop rate above 0.02 sets the single verdict string to VOID. A VOID run does not issue SUCCESS, FAILURE, or INCONCLUSIVE.

## 3. Reported, not deciding

By position and stat, the scorer records and does not use for the call:

- median absolute error of the draw median
- coverage of the central 50% (q25 to q75), 80% (q10 to q90), and 90% (q05 to q95)
- a 10-bin PIT histogram and the Pearson chi-square against Uniform(0, 1), degrees of freedom 9
- median bias, defined as the median of (q50 − actual)

The PIT of one actual is the mid-rank `(#{draw < y} + 0.5 * #{draw = y}) / 10000`, from `pit_midrank`. `pit_uniformity` bins those values on [0, 1] into 10 equal bins and computes the chi-square. Both functions are called from `score_walk.run_score`. They are not run for this draft.

The cells are the section 7.2 list. Quarterback: attempts, completions, passing yards, passing touchdowns, interceptions, carries, rushing yards, rushing touchdowns. Running back: carries, rushing yards, rushing touchdowns, targets, receptions, receiving yards, receiving touchdowns. Wide receiver and tight end: targets, receptions, receiving yards, receiving touchdowns. Fantasy PPR is computed on each draw with the weights passing yards/25, passing touchdown 4, interception −2, rushing yards/10, rushing touchdown 6, reception 1, receiving yards/10, receiving touchdown 6, then summarized. Fantasy PPR is reported and is not in d, not in G2, and not in G3.

A quarterback rushing cell uses the same gate as quarterback passing: at least 2 prior games and attempt share at least 0.40. Other cells use the role gate in section 6.

## 4. Splits

Dispersion parameters are fit on regular seasons 2015, 2016, and 2017 only. 2018 is dev only. The dev check below is not a ship gate and is not refit.

The scored window is the 2019-2025 regular season, walk-forward by week. The cutoff for `(season, week)` is the first regular-season kickoff that week on the full pinned schedule. Kickoff is `gameday` plus `gametime`, read as America/New_York. A missing clock is 13:00 Eastern. Stored kickoffs and the cutoff are both nanoseconds. `kickoff_ns` reads the source unit, scales microseconds by 1000, and checks the first value against `Timestamp.value`. `searchsorted(..., side="left")` then drops an equal kickoff. A later kickoff is out.

Runs 1 and 2, and `dev_2018_targeted_2games.json`, stored `datetime64[us].astype("int64")` microseconds and compared them with `Timestamp.value` nanoseconds. That comparison kept the scored game and later games in the share and in the comparator-(b) EWMA. Those files are superseded (leaky). Run 3 is the gate.

That mismatch is not on the P6 path. `run_p6.py` does not import this `History`. `priors.py` searchsorts one `astype("int64")` array against itself. `run_p5.py` searchsorts a datetime series against a Timestamp. `skill_roster.py` compares `Timestamp.value` with `Timestamp.value`. The pinned schedule's parsed kickoffs are `datetime64[us, UTC]`, and a same-unit searchsorted at that kickoff excludes the row.

The 2026 forward freeze is committed and hashed before kickoff, on the totals-freeze sidecar pattern in `freeze_week.py` and `TOTALS_PREREG.md`. Each week writes `inputs.json` with `freeze_timestamp_utc`, the projection file, and `manifest.sha256`. The commit time and `freeze_timestamp_utc` both have to be strictly before that week's first regular-season kickoff. The script aborts unless the current time is strictly before that kickoff, and it refuses any game whose own kickoff is already past. A missed week is `late_freeze`. It is not backfilled and it is not rerun.

Weeks 13, 14, 15, 16, 17, and 18 are the forward-freeze weeks if the lock commit is strictly before week 13's first regular-season kickoff. On the pinned schedule that kickoff is `2026_13_KC_LA` at 2026-12-03 20:15 America/New_York, which is 2026-12-03T20:15:00-05:00. A week whose first regular-season kickoff is at or before the lock commit is excluded. Week 12's first kickoff is 2026-11-26 01:00 UTC, so week 12 is already out.

## 5. Gates

- G1: primary SUCCESS, or INCONCLUSIVE with G2-G5 passing and Harrison's explicit OK.
- G2: 80% coverage in [0.75, 0.85] and 50% coverage in [0.45, 0.55] for every position × volume stat with n ≥ 500, including QB attempts and passing yards.
- G3: median MAE no worse than (a) by more than 2% on any position × stat.
- G4: 100% of reconciliation asserts pass on every scored game. A game dropped because an assert failed counts against G4. It is not removed from the denominator.
- G5: banned-path market spy tests pass for odds, props, ADP, market_ratings, mkt_d, and the over_prob anchor.

Volume stats for G2 are attempts, completions, passing yards, carries, rushing yards, targets, receptions, and receiving yards. Touchdowns, interceptions, and fantasy PPR are not volume stats. G3 applies to the eight stats comparator (a) produces. A position-stat cell with no (a) median is not in G3.

Decision D5: if the QB part of G2 misses and the skill-position part of G2 passes, skill positions may ship first behind the flag, with Harrison's explicit OK. Quarterback lines stay off.

Disclosure. On the leaky 2018 runs, quarterback passing-yards 80% coverage was 0.8691756272401434. On run 3 it is 0.8761726078799249. Both sit above the G2 band [0.75, 0.85]. The dev bar was only 80% coverage ≥ 0.74 for attempts and passing yards. Run 3 met that bar. The parameters were not changed after either figure. G2 is not loosened.

## 6. Eligibility and drops

A missing actual or a DNP is unscored. It is not a drop. The player-game stays in the eligible file.

A drop is only a missing model input or a non-finite quantile for a stat the gate kept. The drop rate is dropped eligible player-games divided by 33322. A rate above 0.02 makes the run VOID. `results.json` and `report.md` are written by `write_result` from one `verdict` string.

The eligible set is `backend/research/player_gs_v1/eligible/eligible_player_games.parquet`, sha256 `b3ea792eca69bafcd6b9c038672e8fb159fff084b8d75e7cc77bed0d8a4e0197`, n = 33322. `assert_pins` hashes that file and `outputs/fit_2015_17.json` (sha256 `97eeb94fb2b3a5b031e1cbee792c9a99aaf6b200d8d801bede5f397c883fd323`) before any load. Both are on the allow-list. It is the P6 file `outputs/p5/eligible_player_games.csv`, sha256 `9ba913512e13f41db49be7340520ff68d2683f5d6a6c98d3fdc76333c4f2d181`, restricted to regular-season 2019, 2020, 2021, 2022, 2023, 2024, and 2025. Counts: 2019 4420, 2020 4574, 2021 4846, 2022 4840, 2023 4875, 2024 4826, 2025 4941. Positions: QB 3974, RB 8664, WR 13909, TE 6775. The file has no actual from the game being pinned.

The role gate, already applied in that P6 file and reapplied at score time on pre-cutoff shares, is at least 2 prior games and one of: quarterback attempt share ≥ 0.40, running-back carry share ≥ 0.08, or running-back, wide-receiver, or tight-end target share ≥ 0.04. Failing the gate is not a drop.

### Attempt floor

`enforce_attempt_floor` runs after the seeded binomials in `team_box` and before allocation. It draws no new random number. It changes a draw only when that draw would otherwise fail reconciliation: passing touchdowns plus interceptions greater than 0 with zero attempts, a passing touchdown with zero targets, or a rushing touchdown with zero carries. Every other draw is returned unchanged, including the same array objects, and `fallback_fires` is 0.

On a draw that would raise, and only when attempts are zero and a passing touchdown or an interception is present, add one attempt from the first available source, in this order:

1. Subtract 1 scramble.
2. Else subtract 1 sack.
3. Else subtract 1 designed run.
4. Else subtract 1 kneel.
5. Else add one attempt without subtracting a play.

If that draw has a passing touchdown and zero targets, add 1 target and cap targets by attempts. If a rushing touchdown remains and carries are then zero, add one designed carry. Carries are then designed runs plus kneels plus scrambles.

The converted play's yards do not move with it. The new attempt is scored later with the player's shrunk yards per attempt, the same efficiency draw as the other attempts. No EPA is stored on the play, so EPA does not move either.

The per-game generator stays `numpy.random.default_rng(sim_seed(game_id))`. On a draw that does not fire, the floor consumes no random number, so the allocation stream is the same as a path that skips the floor. `test_fallback_fires_only_on_failing_draws_and_skips_rng` checks that. Run 3 is not a byte copy of run 2: the cutoff fix changes which games enter the share. The floor itself is not what moved those cells.

Run 2 executed an earlier form, rule v1: steps 1 and 2 only, and a raise when neither a scramble nor a sack was available. That form still dropped the two games. The final order above, including the target and the designed-carry repair, is rule v2. Each fired draw records its branch: scramble, sack, designed, kneel, or forced, then `target` and `carry` when those repairs apply.

### Counts

`eligible/n_waterfall.csv` is the count table.

P6 `outputs/p5/eligible_player_games.csv`, sha256 `9ba913512e13f41db49be7340520ff68d2683f5d6a6c98d3fdc76333c4f2d181`, has 44788 role-gated regular-season player-games. Seasons in that file are 2016, 2017, 2019, 2020, 2021, 2022, 2023, 2024, 2025, and 2026. 2018 is not in it. Positions in the whole file: QB 5333, RB 11684, WR 18599, TE 9172.

| step | what | n | removed | left |
| --- | --- | ---: | ---: | ---: |
| 0 | P6 eligible file | 44788 | 0 | 44788 |
| 1 | drop 2016 | 4358 | 4358 | 40430 |
| 2 | drop 2017 | 4465 | 4465 | 35965 |
| 3 | drop 2026 | 2643 | 2643 | 33322 |
| 4 | P7 parquet, 2019-2025 | 33322 | 0 | 33322 |

2016 is QB 512, RB 1156, WR 1820, TE 870. 2017 is QB 521, RB 1199, WR 1798, TE 947. 2026 is QB 326, RB 665, WR 1072, TE 580.

PR 57 is a different set. Its eligible keys, sha256 `ccfbb2bee685f3f4e6f3bfb416ed9dd71b195716a63f2c2cc2eb66927c688d23`, have n = 70094. That file is a depth-chart roster for 2016, 2017, and 2019-2025. It is not the P6 file, and it does not use the P6 role gate up front. The role gate then keeps 52979. Scored player-games with a finite actual are 39841. The other 13138 are missing actuals. `results.json` on that study counted them as drops. QA ruled them unscored. 39841 is not 33322, and 44788 is not 70094.

The P7 parquet is built only from the P6 csv above. That csv's own pins, from `P6_PREREG.md`, are the schedule `255e7c524e53d66ce8cf1cdfe0d5a2ec21d8241d2e4393e918b26012b8e8ba1b`, player stats `f04616ea1afbe7c0a5d5e2708386dacfbf999f62af15b45a4dc3e8e8e93abae4`, raw player stats `4f05a9c5c6df6cc91647365c569c04707ce8c54b547b2ffdb7fe60647e0751df`, 2025 weekly `2a461becaa9adb3c93a3074a3a31f1e960162a50163371a2d34e28393b5fff10`, 2026 weekly `3568803029fcb57997e6e75a4779113b15269dbbd48a021d4efa3da9fcdd60b2`, and the depth directory `abc6177dfc016689d59a6374dbe068f8347bde30634296cff46ae6e6a524835a`.

## 7. Pins and the frozen model

Allow-list enforcement is `pins.assert_allow`. A path under `.cache` is refused. A path that is not listed is refused. A listed file whose sha256 differs is refused. Pinned files are opened for read. Cards are allowed only when `outputs/p3/manifest.sha256` names them and the bytes match. There is no network read and no Odds API call.

| input | sha256 |
| --- | --- |
| `backend/research/nfl_drive_sim/v5_replay.py` | `bee8006b5b3096e7c1bc3ff53afc2cb211b417e2e1b7ca66e47ac442ff9892d3` |
| schedule `outputs/totals/freezes/2026_w12_20261125T2000_update_sidecar/games.parquet` | `255e7c524e53d66ce8cf1cdfe0d5a2ec21d8241d2e4393e918b26012b8e8ba1b` |
| `outputs/p5/player_stats.parquet` | `f04616ea1afbe7c0a5d5e2708386dacfbf999f62af15b45a4dc3e8e8e93abae4` |
| `outputs/p5/raw/player_stats.parquet` | `4f05a9c5c6df6cc91647365c569c04707ce8c54b547b2ffdb7fe60647e0751df` |
| `outputs/p5/raw/stats_player_week_2025.parquet` | `2a461becaa9adb3c93a3074a3a31f1e960162a50163371a2d34e28393b5fff10` |
| `outputs/p5/raw/stats_player_week_2026.parquet` | `3568803029fcb57997e6e75a4779113b15269dbbd48a021d4efa3da9fcdd60b2` |
| depth charts directory | `abc6177dfc016689d59a6374dbe068f8347bde30634296cff46ae6e6a524835a` |
| `outputs/p3/manifest.sha256` | `9ed5531229b3b416dc1981442630eafb2691461415bc2d216a580486122e5ca8` |
| `outputs/p3/derived/features_v5.parquet` | `d9399e8f581f621fd5360fdae393e24dadcac74996f017051351457501effad4` |
| `outputs/p3/derived/pbp_model/2015.parquet` | `5100b074c8579696d991013ccb5f27a52cf599f200aa8014ce731be6e52f6aa0` |
| `outputs/p3/derived/pbp_model/2016.parquet` | `2a570640d6936c99727dae2b0af89fb554e55645074885e9eb53108205960b8a` |
| `outputs/p3/derived/pbp_model/2017.parquet` | `47099e5ec760b56c5627a4d222faed4d5734f3ba05f463f70b1128ad868b41b5` |
| `outputs/p3/derived/pbp_model/2018.parquet` | `0210a4630cac1836cbe79741aac0949680f32ed672dc85cbb8c863f3ec35a06d` |
| `outputs/p3/derived/pbp_model/2019.parquet` | `bfab90326ab865384d2e55b8d66098523a89ce563ad9c0dcd550be5e3839c95e` |
| `outputs/p3/derived/pbp_model/2020.parquet` | `11b912aef11f878394a4d7b5ef87c5e7c3af1e169f460cf57ff81e9fcce9c592` |
| `outputs/p3/derived/pbp_model/2021.parquet` | `4ddfc31e08e0665e398f93e2e79863c3f6427a85519750322884d47cf0e3f62a` |
| `outputs/p3/derived/pbp_model/2022.parquet` | `fa66d348cde6a206325a8e2d7b83f633a8f93d315ccfc7ba6e02be0382f93a69` |
| `outputs/p3/derived/pbp_model/2023.parquet` | `62a851006a52cee1a1d77ecaa905d4ddab0eefd815d7ecff61da43a509e30eb3` |
| `outputs/p3/derived/pbp_model/2024.parquet` | `70e91521f21d8675b2b4700c4720f12574a6490e94a11273ee71f9b379517fe7` |
| `outputs/p3/derived/pbp_model/2025.parquet` | `6445fd63b3ff4a1a246a17afac413e85011bb5e81d45a5aa6c45aaf8aeef8fed` |
| `outputs/p3/derived/pbp_model/2026.parquet` | `c64d5cb9eae1a95e540709ae31cfc9dcb8426b2e4154803863233b83830f0352` |

The fit file is `outputs/fit_2015_17.json`, sha256 `97eeb94fb2b3a5b031e1cbee792c9a99aaf6b200d8d801bede5f397c883fd323`. Its `down_table` is the 14-by-4 play-index down distribution. That array stays in the file. It is part of this hash.

Locked scalars, not fit on 2015-17: `n_sims` 10000; shrink k 8 games; share half-lives targets 4, carries 2, attempts 3; team half-life 6; efficiency pseudo-counts ypt 50, cr 50, ypc 80, ypa 150, comp 100; injury reassignment 0.675; questionable snap multiplier 0.90; doubtful equals out; score clip ±10; last-4 window 240 seconds; two-minute window 120 seconds; late trailing pass floor 0.92; late leading pass cap 0.15; naive half-life 4; naive minimum games 2; role minimum games 2; attempt floor 0.40; carry floor 0.08; target floor 0.04.

Fit values, procedures named in the file:

| parameter | value | procedure |
| --- | ---: | --- |
| pass logit intercept | -0.057325786465777205 | `fit_pass_logit` |
| pass logit score | -0.057525279841764615 | `fit_pass_logit` |
| pass logit two_min | 0.5986249222477329 | `fit_pass_logit` |
| pass logit last4 | 0.11535858432631169 | `fit_pass_logit` |
| pass logit down2 | 0.432053060018222 | `fit_pass_logit` |
| pass logit down3 | 1.76378711884911 | `fit_pass_logit` |
| pass logit down4 | 0.7889398693284898 | `fit_pass_logit` |
| proe_logit_sd | 0.38174617519795845 | `fit_proe_sd` |
| qb_exit_prob | 0.15600522193211488 | `fit_qb_exit` |
| qb_sit_given_exit | 0.6359832635983264 | `fit_qb_exit` |
| qb_exit_beta_a | 1.6748138454859445 | `fit_qb_exit` |
| qb_exit_beta_b | 1.528762868366455 | `fit_qb_exit` |
| share_k_car | 1.0 | `fit_share_k` |
| share_k_tgt | 2.0 | `fit_share_k` |
| share_k_att | 3.0 | locked at the attempt half-life |
| kappa_car | 5.527478792356835 | `fit_share_concentration` |
| kappa_tgt | 21.792579357928183 | `fit_share_concentration` |
| kappa_att | 1.0 | locked; quarterback volume uses the exit mixture |
| sack_rate | 0.05701954397394137 | `fit_rates` |
| scramble_rate | 0.061547231270358306 | `fit_rates` |
| scramble_given_nosack | 0.06526883020432132 | `fit_rates` |
| throwaway_rate | 0.015273668639053217 | `fit_rates` |
| kneel_rate | 0.39601990049751246 | `fit_rates` |
| int_per_dropback | 0.020863192182410423 | `fit_int_and_td` |
| pass_td_share | 0.6660106831599663 | `fit_int_and_td` |
| team_log_sd | 0.2491919136931685 | `fit_efficiency` |
| player_ypa_sd | 0.16687705023448854 | `fit_efficiency` |
| player_ypt_sd | 0.7068604226723855 | `fit_efficiency` |
| ypa_sd | 0.2999075853409306 | `fit_efficiency` |
| ypt_sd | 0.7494986771106718 | `fit_efficiency` |
| ypc_sd | 0.5235976041181898 | `fit_efficiency` |
| comp_sd | 0.1005697485794721 | `fit_efficiency` |
| catch_sd | 0.2296562306776658 | `fit_efficiency` |
| script_ypa_beta | -0.24394754693809959 | `fit_efficiency` |
| script_trail_center | 0.40240098643528455 | `fit_efficiency` |
| ypa_rec_corr | 0.6903876123924934 | `fit_efficiency` |
| funnel_pass_gamma | 0.2996407864492287 | `fit_efficiency` |
| funnel_pass_center | 0.04135847994530086 | `fit_efficiency` |
| league_ypa | 6.905376295652112 | `fit_efficiency` |
| league_ypt | 5.81777776489164 | `fit_efficiency` |

Slot priors, `fit_slot_priors`, key `position.kind.depth_bin` with 0 the position mean:

| key | value |
| --- | ---: |
| QB.att.0 | 0.8678280563192359 |
| QB.att.1 | 0.9630452494298563 |
| QB.att.2 | 0.4894176930247718 |
| QB.att.3 | 0.42803332180778575 |
| RB.car.0 | 0.3379184527841264 |
| RB.car.1 | 0.44657214100313664 |
| RB.car.2 | 0.24570327650768337 |
| RB.car.3 | 0.20038451309663102 |
| RB.tgt.0 | 0.07597907671187382 |
| RB.tgt.1 | 0.08948996957634028 |
| RB.tgt.2 | 0.06911738265118345 |
| RB.tgt.3 | 0.04902844721467228 |
| WR.tgt.0 | 0.15260997508752552 |
| WR.tgt.1 | 0.18487613152987398 |
| WR.tgt.2 | 0.10706598773117744 |
| WR.tgt.3 | 0.07552527273343995 |
| TE.tgt.0 | 0.11232391737416088 |
| TE.tgt.1 | 0.14564336584625415 |
| TE.tgt.2 | 0.07749050966992574 |
| TE.tgt.3 | 0.06989370476739011 |

Pre-week PROE means and pre-week shares use games strictly before the cutoff. Their variances stay at the scalars above. They are not refit on 2018 or on the scored window.

Market data is not an input, a prior, a weight, or a fit or calibration target. The spy tests in `backend/tests/research/test_player_gs_v1.py` refuse those paths.

## 8. 2018 dev check

Four recorded steps. Same fit file, sha256 `97eeb94fb2b3a5b031e1cbee792c9a99aaf6b200d8d801bede5f397c883fd323`. Same per-game seed, `numpy.random.default_rng(sim_seed(game_id))`. The dev gate table is run 3. The bar is unchanged: quarterback attempts and passing-yards 80% coverage ≥ 0.74. Median bias is the median of (q50 − actual). Runs 1 and 2 and the first targeted file are superseded (leaky) because the cutoff comparison mixed microseconds with nanoseconds. The sidecar is `outputs/SUPERSEDED_leaky.txt`. Those files were not overwritten.

Run 1 is `outputs/dev_2018_coverage.json`, sha256 `36b6c7928304b580fe4696accdb55006e0d8c5b6d9aada876c1082d1615225e9`. Superseded (leaky). The earlier note is `outputs/SUPERSEDED_dev_2018_coverage_run1.txt`. 256 games, 254 ran, 2 dropped (`2018_04_NYJ_JAX`, `2018_12_NYG_PHI`), drop rate 0.0078125. Reconciliation max abs error on the games that ran: 4.547473508864641e-13. Attempts 80% coverage 0.8261648745519713. Passing yards 80% coverage 0.8691756272401434. `dev_check_passed` is true on that leaky file.

Run 1 table:

| stat | n | 50% | 80% | 90% | median bias |
| --- | ---: | ---: | ---: | ---: | ---: |
| attempts | 558 | 0.525089605734767 | 0.8261648745519713 | 0.9032258064516129 | -4.0 |
| completions | 558 | 0.5609318996415771 | 0.8422939068100358 | 0.9229390681003584 | -3.0 |
| passing_yards | 558 | 0.525089605734767 | 0.8691756272401434 | 0.9390681003584229 | -35.27156393094765 |
| carries | 1157 | 0.5116681071737251 | 0.797752808988764 | 0.9014693171996543 | -3.0 |
| rushing_yards | 1157 | 0.44684528954191877 | 0.7709593777009507 | 0.8954191875540191 | -9.15331297132431 |
| targets | 3894 | 0.6199280945043657 | 0.8538777606574217 | 0.9304057524396507 | -1.0 |
| receptions | 3894 | 0.6173600410888547 | 0.8531073446327684 | 0.9350282485875706 | -1.0 |
| receiving_yards | 3894 | 0.46147919876733434 | 0.7958397534668721 | 0.9072932717000514 | -8.136313909759 |

Passing touchdowns, n 558: 0.7383512544802867 / 0.8781362007168458 / 0.9247311827956989, median bias -1.0. Interceptions, n 558: 0.7777777777777778 / 0.8888888888888888 / 0.9193548387096774, median bias 0.0. Rushing touchdowns, n 1157: 0.8867761452031115 / 0.9343128781331028 / 0.9611063094209161, median bias 0.0. Receiving touchdowns, n 3894: 0.8664612223934258 / 0.9288649203903441 / 0.9535182331792501, median bias 0.0.

Run 2 is `outputs/dev_2018_coverage_run2.json`, sha256 `7ab85bbd78a16b2ba2a4a851857e32a3d06d9b89012e2ccc7aeafe6aa3285182`. Superseded (leaky). It loaded the fit file and did not refit. Rule v1. 256 games, 254 ran, the same 2 games dropped, drop rate 0.0078125. Reconciliation max abs error 4.547473508864641e-13. Attempts 80% coverage 0.8261648745519713. Passing yards 80% coverage 0.8691756272401434. `dev_check_passed` is true on that leaky file. The coverage object is cell for cell the same as run 1. CPU-seconds per game mean 3.6788660257578165. Peak RSS 1915448 KB. Because that coverage object equals run 1, there was no coverage move above 0.01 between those two leaky runs, and no such flag was set.

The first targeted check is `outputs/dev_2018_targeted_2games.json`, sha256 `df221b2b717c7589816d0752006fd3296638bca808fd877d2f445412d4f240ad`. Superseded (leaky). It resimulated only `2018_04_NYJ_JAX` and `2018_12_NYG_PHI` under rule v2. Fallback fires: 1 and 1. Reconciliation passed on every draw. The maximum absolute error is 3.410605131648481e-13. It is not the gate.

Run 3 is `outputs/dev_2018_coverage_run3.json`, sha256 `f026a80974d4162c649bfee2a38c58250696b07f01072c81cfd8be85bcbcd67b`. This is the gate. Same fit, no refit, same seeds, cutoff in nanoseconds on both sides. 256 games, 256 ran, 0 dropped, drop rate 0.0. Reconciliation max abs error 4.547473508864641e-13. Attempts 80% coverage 0.8480300187617261. Passing yards 80% coverage 0.8761726078799249. `dev_check_passed` is true. CPU-seconds per game mean 3.738263773933594. Peak RSS 1912252 KB. The bar was met. Nothing was tuned after this table.

Run 3 table:

| stat | n | 50% | 80% | 90% | median bias |
| --- | ---: | ---: | ---: | ---: | ---: |
| attempts | 533 | 0.5553470919324578 | 0.8480300187617261 | 0.9118198874296435 | -3.0 |
| completions | 533 | 0.5628517823639775 | 0.851782363977486 | 0.924953095684803 | -4.0 |
| passing_yards | 533 | 0.5328330206378987 | 0.8761726078799249 | 0.9455909943714822 | -35.0 |
| carries | 1118 | 0.5313059033989267 | 0.7906976744186046 | 0.9016100178890877 | -3.0 |
| rushing_yards | 1118 | 0.4552772808586762 | 0.761180679785331 | 0.8846153846153846 | -9.578233668572599 |
| targets | 3775 | 0.6018543046357616 | 0.8325827814569536 | 0.9165562913907285 | -1.0 |
| receptions | 3775 | 0.5909933774834437 | 0.832317880794702 | 0.919205298013245 | -1.0 |
| receiving_yards | 3775 | 0.4429139072847682 | 0.7698013245033113 | 0.8921854304635761 | -8.036097253725558 |

Passing touchdowns, n 533: 0.7448405253283302 / 0.8799249530956847 / 0.9287054409005628, median bias 0.0. Interceptions, n 533: 0.7842401500938087 / 0.8986866791744841 / 0.9287054409005628, median bias 0.0. Rushing touchdowns, n 1118: 0.8729874776386404 / 0.9338103756708408 / 0.9570661896243292, median bias 0.0. Receiving touchdowns, n 3775: 0.8635761589403973 / 0.9255629139072847 / 0.9533774834437087, median bias 0.0.

Against run 2, attempts 80% moved by 0.021865144209754828 and passing yards 80% moved by 0.0069969806397814915. The role-gate n fell because the scored game and later games no longer enter the share: attempts 558 to 533, completions 558 to 533, passing yards 558 to 533, carries 1157 to 1118, rushing yards 1157 to 1118, targets 3894 to 3775, receptions 3894 to 3775, receiving yards 3894 to 3775.

The targeted recheck under the same fixed code is `outputs/dev_2018_targeted_2games_run3.json`, sha256 `746978cc255604745c18c8c8d41d2049e2be9544953429c1d60e9eb324d63240`. It resimulated only `2018_04_NYJ_JAX` and `2018_12_NYG_PHI` with their original seeds. Reconciliation passed on every draw. The maximum absolute error is 4.547473508864641e-13. Fallback fires: 0 and 0. Each draw's branch is stored per team; every branch string is empty. It is not a coverage rerun and it does not replace the run 3 table.

Recorded hashes:

- Run 1, no floor, 2 drops, superseded (leaky): `outputs/dev_2018_coverage.json`, sha256 `36b6c7928304b580fe4696accdb55006e0d8c5b6d9aada876c1082d1615225e9`.
- Run 2, rule v1, 2 drops, coverage identical to run 1, superseded (leaky): `outputs/dev_2018_coverage_run2.json`, sha256 `7ab85bbd78a16b2ba2a4a851857e32a3d06d9b89012e2ccc7aeafe6aa3285182`.
- Targeted check, rule v2, superseded (leaky): `outputs/dev_2018_targeted_2games.json`, sha256 `df221b2b717c7589816d0752006fd3296638bca808fd877d2f445412d4f240ad`.
- Run 3, nanosecond cutoff, 0 drops, the gate: `outputs/dev_2018_coverage_run3.json`, sha256 `f026a80974d4162c649bfee2a38c58250696b07f01072c81cfd8be85bcbcd67b`.
- Targeted recheck, same fixed code: `outputs/dev_2018_targeted_2games_run3.json`, sha256 `746978cc255604745c18c8c8d41d2049e2be9544953429c1d60e9eb324d63240`.

## 9. Cost

The 2018 dev measurement is 3.770909572906247 CPU-seconds per game and 56.78546180376466 CPU-seconds per week, peak RSS 1911528 KB, 10,000 draws. The 2019-2025 regular season on the pinned schedule is 1871 games: 256, 256, 272, 271, 272, 272, 272.

```text
1871 * 3.770909572906247 = 7055.371810907588 CPU-seconds = 1.9598255030298856 CPU-hours
```

The hard stop for that one walk-forward run is 4 CPU-hours. The hard stop for one 2026 week freeze is 0.05 CPU-hours. One run of each. No rerun. Spend is $0. The Odds API is not called.
