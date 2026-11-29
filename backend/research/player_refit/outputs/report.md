# Player refit confirmatory result

One run of the locked prereg at `ffb424d5f571820eb1c22f0344d6ca755c2528b8`.

The incumbent was fit on 2016–2025 team volume and 2016–2024 quantiles, so it is partly in-sample. A SUCCESS would be evidence for the refit. A FAILURE or an INCONCLUSIVE result would not be evidence that the refit is worse.

Call: **VOID**

Drop rate is above 2%, so the run is VOID. No SUCCESS, FAILURE, or INCONCLUSIVE call is issued.

Mean d, refit minus incumbent, standardized CRPS, over scored stat-rows: 0.034895

90% Webb wild-cluster interval by week, seed 20261115, B=999: [0.033720, 0.036028]

MDE = 2.49 × SD of those bootstrap means, reported only, not used in the call: 0.001738

Secondary standardized MAE d, same rows, not used in the call: 0.020037

ATS hit rate: n/a. The prereg does not define it.

CLV: n/a. The prereg does not define it.

Calibration versus the close: n/a. The prereg does not define it.

Gated player-games (drop denominator): 52979

Dropped player-games: 13138

Drop rate: 0.247985

Scored player-games: 39841

Scored stat-rows: 138282

Per-season mean d:

- 2016: 0.035534
- 2017: 0.035461
- 2019: 0.036869
- 2020: 0.035721
- 2021: 0.035099
- 2022: 0.037736
- 2023: 0.032364
- 2024: 0.032694
- 2025: 0.033008

Scales, frozen before the bootstrap. The four unpublished stats use the incumbent median MAE on these scored rows:

- attempts: 8.070432
- completions: 5.556472
- passing_yards: 65.410000
- carries: 3.383548
- rushing_yards: 25.840000
- targets: 1.909314
- receptions: 1.680000
- receiving_yards: 23.030000

CPU seconds: 83.0

Wall seconds: 83.1

The refit team points come from the pinned no-market v5 replay. The incumbent uses the shipped coefficients and past closing spreads only. The prop anchor is off. No Odds API call.
