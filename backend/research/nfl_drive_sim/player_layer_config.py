"""Frozen player-layer constants.

Share half-lives, the team-volume half-life, and the league defaults are
copied from player-opp-v1. They were not estimated on 2015-17.

NOISE_SCALES are sample standard deviations of pre-week residuals on
regular-season player-games in 2015, 2016, and 2017 with at least two
prior games. Attempt and completion and yards-per-attempt noise is fit
on quarterbacks. Carry and yards-per-carry noise is fit on running backs.
Target, catch-rate, and yards-per-target noise is fit on running backs,
wide receivers, and tight ends. Efficiency residuals require at least
five counted plays. Yard residuals are log residuals.
Share, completion-rate, and catch-rate residuals are additive.
"""

from __future__ import annotations

SHARE_HALF_LIFE = {"targets": 4.0, "carries": 2.0, "attempts": 3.0}
TEAM_VOLUME_HALF_LIFE = 6.0
LEAGUE_DEFAULTS = {
    "QB": {
        "att_sh": 1.0, "car_sh": 0.0, "tgt_sh": 0.0, "ypa": 7.1, "comp": 0.64, "ptd": 0.045,
        "ypc": 4.3, "ypt": 7.6, "cr": 0.65, "rutd": 0.03, "retd": 0.04,
    },
    "RB": {
        "att_sh": 0.0, "car_sh": 0.05, "tgt_sh": 0.04, "ypa": 7.1, "comp": 0.64, "ptd": 0.045,
        "ypc": 4.3, "ypt": 6.5, "cr": 0.72, "rutd": 0.03, "retd": 0.03,
    },
    "WR": {
        "att_sh": 0.0, "car_sh": 0.0, "tgt_sh": 0.04, "ypa": 7.1, "comp": 0.64, "ptd": 0.045,
        "ypc": 4.3, "ypt": 8.0, "cr": 0.63, "rutd": 0.03, "retd": 0.04,
    },
    "TE": {
        "att_sh": 0.0, "car_sh": 0.0, "tgt_sh": 0.04, "ypa": 7.1, "comp": 0.64, "ptd": 0.045,
        "ypc": 4.3, "ypt": 7.4, "cr": 0.68, "rutd": 0.03, "retd": 0.04,
    },
}
NOISE_FIT_SEASONS = (2015, 2016, 2017)
NOISE_MIN_PRIOR_GAMES = 2
NOISE_MIN_EFFICIENCY_PLAYS = 5
NOISE_SCALES = {
    "att_sh": 0.20940756641369596,
    "car_sh": 0.166751175201867,
    "tgt_sh": 0.06683077185672165,
    "ypa": 0.2976377028963086,
    "ypc": 0.5373153769095761,
    "ypt": 0.6185950651502512,
    "comp": 0.10040647946741432,
    "cr": 0.1962787273922952,
}
