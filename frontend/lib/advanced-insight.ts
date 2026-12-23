// Advanced insight for the H2H matchup page: why the model sees the game this way.
// Pure functions over data the H2H payload already carries (team profiles, unit
// edges, matchup notes, the headline projection). No betting line is read, and
// Display only: no probabilities against a betting line.

type Metric = { value?: number | null; percentile?: number | null } | undefined;
type Profile = { metrics?: Record<string, Metric> } | null | undefined;

export interface InsightTeam {
  team: string;
  opponent: string;
  plays_per_game: number | null;
  plays_percentile: number | null;
  sec_per_play: number | null;
  neutral_pass_rate: number | null;
  pass_rate_percentile: number | null;
  proe: number | null;
  adj_off_epa: number | null;
  opp_adj_def_epa: number | null;
  adj_off_pass_epa: number | null;
  opp_adj_def_pass_epa: number | null;
  adj_off_rush_epa: number | null;
  opp_adj_def_rush_epa: number | null;
  expected_margin: number | null;
  script: string | null;
}

export interface AdvancedInsight {
  pace: {
    expected_plays_per_team: number | null;
    label: string;
    a_sec_per_play: number | null;
    b_sec_per_play: number | null;
  };
  teams: [InsightTeam, InsightTeam];
  advantages: string[];
  notes: string[];
}

function num(profile: Profile, key: string): number | null {
  const v = profile?.metrics?.[key]?.value;
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function pct(profile: Profile, key: string): number | null {
  const v = profile?.metrics?.[key]?.percentile;
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function mean(values: Array<number | null>): number | null {
  const xs = values.filter((v): v is number => v != null);
  return xs.length ? xs.reduce((s, v) => s + v, 0) / xs.length : null;
}

function scriptLabel(margin: number | null): string | null {
  if (margin == null) return null;
  if (margin <= -3) return "Projected trailing: leans pass";
  if (margin >= 3) return "Projected leading: leans run";
  return "Close game projected: near neutral split";
}

function teamInsight(
  team: string, opponent: string, own: Profile, opp: Profile, margin: number | null,
): InsightTeam {
  return {
    team,
    opponent,
    plays_per_game: num(own, "off_plays_per_game"),
    plays_percentile: pct(own, "off_plays_per_game"),
    sec_per_play: num(own, "off_neutral_sec_per_play"),
    neutral_pass_rate: num(own, "pass_rate_neutral"),
    pass_rate_percentile: pct(own, "pass_rate_neutral"),
    proe: num(own, "off_proe"),
    adj_off_epa: num(own, "adj_off_epa_per_play"),
    opp_adj_def_epa: num(opp, "adj_def_epa_per_play"),
    adj_off_pass_epa: num(own, "adj_off_pass_epa_per_play"),
    opp_adj_def_pass_epa: num(opp, "adj_def_pass_epa_per_play"),
    adj_off_rush_epa: num(own, "adj_off_rush_epa_per_play"),
    opp_adj_def_rush_epa: num(opp, "adj_def_rush_epa_per_play"),
    expected_margin: margin,
    script: scriptLabel(margin),
  };
}

export function buildAdvancedInsight(input: {
  teamA: string;
  teamB: string;
  profileA: Profile;
  profileB: Profile;
  projection?: {
    home_team?: string | null;
    away_team?: string | null;
    expected_margin?: number | null;
  } | null;
  matchupNotes?: string[] | null;
}): AdvancedInsight {
  const proj = input.projection ?? null;
  const homeMargin = typeof proj?.expected_margin === "number" ? proj.expected_margin : null;
  const marginFor = (team: string): number | null => {
    if (homeMargin == null || !proj) return null;
    if (proj.home_team === team) return homeMargin;
    if (proj.away_team === team) return -homeMargin;
    return null;
  };
  const a = teamInsight(input.teamA, input.teamB, input.profileA, input.profileB, marginFor(input.teamA));
  const b = teamInsight(input.teamB, input.teamA, input.profileB, input.profileA, marginFor(input.teamB));

  // Expected pace: each offense runs its own plays, so the game's plays per
  // team is the average of the two offenses' plays per game.
  const expected = mean([a.plays_per_game, b.plays_per_game]);
  const label = expected == null ? "Pace unavailable" : "Expected plays per team";
  return {
    pace: {
      expected_plays_per_team: expected,
      label,
      a_sec_per_play: a.sec_per_play,
      b_sec_per_play: b.sec_per_play,
    },
    teams: [a, b],
    advantages: (input.matchupNotes ?? []).slice(0, 5),
    notes: [
      "Expected plays per team is the average of the two offenses' plays per game this season.",
      "Pass split is each offense's neutral pass rate (1st down, win probability 20-80%, quarters 1-3).",
      "Efficiency is opponent-adjusted EPA per play. Defense EPA allowed is shown so lower is better for the defense.",
      "Game script uses the headline model's projected margin for each team. Descriptive only.",
    ],
  };
}
