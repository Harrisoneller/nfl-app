// Advanced insight for the H2H matchup page: why the model sees the game this way.
// Pure functions over data the H2H payload already carries (team profiles, unit
// edges, matchup notes, the headline projection). No betting line is read, and
// Display only: no probabilities against a betting line.

// Same rounding and suffix as ordinal() in h2h-edges, copied so this module
// loads both in the Next build and in the node test runner.
function ordinal(percentile: number): string {
  const clamped = Math.max(0, Math.min(100, percentile));
  const floor = Math.floor(clamped);
  const frac = clamped - floor;
  let n = floor;
  if (frac > 0.5 || (frac === 0.5 && floor % 2 === 1)) n = floor + 1;
  const m = n % 100;
  const suffix = m >= 10 && m <= 20 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return String(n) + suffix;
}


type UnitSide = {
  offense?: string | null;
  defense?: string | null;
  offense_percentile?: number | null;
  defense_percentile?: number | null;
  gap?: number | null;
  label?: string | null;
  favored?: string | null;
} | null | undefined;
export type UnitEdgesLike = {
  phases?: Array<{
    id?: string | null;
    label?: string | null;
    lanes?: Array<{ id?: string | null; metric_label?: string | null; a?: UnitSide; b?: UnitSide }> | null;
  }> | null;
} | null | undefined;

const METRIC_NAMES: Record<string, string> = {
  "pass:epa": "passing EPA per play",
  "pass:success": "passing success rate",
  "rush:epa": "rushing EPA per play",
  "rush:success": "rushing success rate",
  "early:epa": "early-down EPA per play",
  "early:success": "early-down success rate",
  "late:conv": "third-down conversion rate",
  "redzone:td": "red-zone touchdown rate",
  "explosive:rate": "explosive-play rate",
};

function metricName(phaseId: string, laneId: string, phaseLabel: string, metricLabel: string): string {
  const known = METRIC_NAMES[phaseId + ":" + laneId];
  if (known) return known;
  // Unknown pair: join the labels, dropping a phase word the metric already repeats.
  const metric = metricLabel.trim();
  const phase = phaseLabel.trim();
  const text = phase && !metric.toLowerCase().includes(phase.toLowerCase().replace(/s$/, "")) ? phase + " " + metric : metric;
  return text.toLowerCase();
}

/** Plain-football advantage sentences for the insight panel only.
 * Same comparisons, gaps, and ordering as the matchup notes: largest absolute
 * percentile gap first, at most five, one sentence per comparison. */
export function insightAdvantages(unitEdges: UnitEdgesLike, max = 5): string[] {
  const rows: Array<{ gap: number; order: number; text: string }> = [];
  let order = 0;
  for (const phase of unitEdges?.phases ?? []) {
    for (const lane of phase.lanes ?? []) {
      for (const side of [lane.a, lane.b]) {
        order += 1;
        if (!side || typeof side.gap !== "number" || !side.label) continue;
        const offense = side.offense ?? "";
        const defense = side.defense ?? "";
        if (!offense || !defense) continue;
        if (typeof side.offense_percentile !== "number" || typeof side.defense_percentile !== "number") continue;
        const metric = metricName(phase.id ?? "", lane.id ?? "", phase.label ?? "", lane.metric_label ?? "");
        const offRank = ordinal(side.offense_percentile);
        const defRank = ordinal(side.defense_percentile);
        const pcts = defense + "'s defense is in the " + defRank + " percentile and " + offense + "'s offense is in the " + offRank + " percentile.";
        let text: string;
        if (side.label === "Even" || side.favored === "even") {
          text = "Neither side has a clear advantage in " + metric + " when " + offense + " has the ball: " + pcts;
        } else if (side.favored === "offense") {
          const degree = side.label === "Big edge" ? "a big advantage" : "an advantage";
          text = offense + "'s offense has " + degree + " in " + metric + " against " + defense + "'s defense: "
            + offense + "'s offense is in the " + offRank + " percentile and " + defense + "'s defense is in the " + defRank + " percentile.";
        } else {
          const degree = side.label === "Big edge" ? "a big advantage" : "an advantage";
          text = defense + "'s defense has " + degree + " in " + metric + " against " + offense + "'s offense: " + pcts;
        }
        rows.push({ gap: Math.abs(side.gap), order, text });
      }
    }
  }
  rows.sort((x, y) => (y.gap - x.gap) || (x.order - y.order));
  const out: string[] = [];
  for (const row of rows) {
    if (!out.includes(row.text)) out.push(row.text);
    if (out.length >= max) break;
  }
  return out;
}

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
  unitEdges?: UnitEdgesLike;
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
    advantages: insightAdvantages(input.unitEdges),
    notes: [
      "Expected plays per team is the average of the two offenses' plays per game this season.",
      "Pass split is each offense's neutral pass rate (1st down, win probability 20-80%, quarters 1-3).",
      "Efficiency is opponent-adjusted EPA per play. Defense EPA allowed is shown so lower is better for the defense.",
      "Game script uses the headline model's projected margin for each team. Descriptive only.",
    ],
  };
}
