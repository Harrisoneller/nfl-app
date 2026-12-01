# Player refit confirmatory result

One run of the locked prereg at `ffb424d5f571820eb1c22f0344d6ca755c2528b8`. This commit corrects the verdict wording, and `manifest.json` still records the original report.md hash `b0378e598198cb4271b171463f1e969bba4a4aae2b6f75a3bde2e9efb73fb38d`.

Verdict: **FAILURE** (descriptive). The 90% interval lies entirely above zero, so the locked call on these same files is FAILURE. The CI is descriptive only. This prereg is terminal. There is no rescore.

Under ruling (a), the incumbent is in-sample (team volume 2016–2025, quantiles 2016–2024), so this loss is not evidence that the refit is worse.

Drop rate under the locked rule: 0%. A drop is only a missing model input or a non-finite quantile, and neither occurred.

13,138 gated player-games had no weekly actual and were excluded as misses that hit both arms the same. They are not drops.

Reconciliation: eligible 70,094, then gated 52,979 (17,115 role-gate rejects, which are not drops), then scored 39,841.

Mean d, refit minus incumbent, standardized CRPS, over scored stat-rows: 0.034895

90% Webb wild-cluster interval by week, seed 20261115, B=999: [0.033720, 0.036028]. Descriptive only. It does not decide.

MDE = 2.49 × SD of those bootstrap means, reported only, not used in the call: 0.001738

Secondary standardized MAE d, same rows, not used in the call: 0.020037

ATS hit rate: n/a. The prereg does not define it.

CLV: n/a. The prereg does not define it.

Calibration versus the close: n/a. The prereg does not define it.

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
