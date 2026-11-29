/**
 * Unit edges for the head-to-head page.
 *
 * Gap = offense percentile − defense percentile. Both percentiles are already
 * "higher = better for that unit."
 *
 *   |gap| <  12  →  Even     (EDGE_EVEN_BELOW)
 *   |gap| <  25  →  Edge
 *   |gap| >= 25  →  Big edge  (EDGE_BIG_AT)
 *
 * Keep these constants aligned with backend/app/services/h2h_matchup.py.
 * Posted lines, when present, are opener versus current. The model score
 * is not compared with them.
 */

export const EDGE_EVEN_BELOW = 12;
export const EDGE_BIG_AT = 25;
export const EARLY_SEASON_GAMES = 4;
export const NOTE_MAX = 5;
export const HISTOGRAM_BINS = 16;

const HISTOGRAM_SD = 2.2;

export type EdgeLabel = "Even" | "Edge" | "Big edge";
export type FavoredSide = "offense" | "defense" | "even";

type MetricCard = { percentile?: number | null; value?: number | null };
type Profile = {
  season?: number;
  metrics?: Record<string, MetricCard | undefined>;
  record?: { wins?: number; losses?: number; ties?: number };
};

type Option = {
  off: string;
  def: string;
  substitute: boolean;
  tooltip: string;
  note: string;
  metric_label?: string;
};

type LaneSpec = {
  id: string;
  metric_label: string;
  missing?: string;
  options: Option[];
};

const PHASES: { id: string; label: string; lanes: LaneSpec[] }[] = [
  {
    id: "pass",
    label: "Pass",
    lanes: [
      {
        id: "epa",
        metric_label: "EPA / play",
        options: [
          opt("adj_off_pass_epa_per_play", "adj_def_pass_epa_per_play", false,
            "Opponent-adjusted EPA per pass play, as a percentile versus the league this season. Higher is a better unit.", ""),
          opt("off_pass_epa_per_play", "def_pass_epa_per_play", true,
            "Raw pass EPA per play for the offense and the defense. Not opponent-adjusted.",
            "These are raw pass EPA rates, not opponent-adjusted."),
          opt("off_pass_epa_per_play", "def_epa_per_play", true,
            "Offense is raw pass EPA. Defense is overall EPA allowed, because pass defense is not split in this aggregate. Neither rate is opponent-adjusted.",
            "Pass defense is not split in this aggregate, so the defense percentile is overall EPA allowed. Neither rate is opponent-adjusted."),
        ],
      },
      {
        id: "success",
        metric_label: "Success rate",
        missing: "Pass success rate is not in this aggregate.",
        options: [
          opt("adj_off_pass_success_rate", "adj_def_pass_success_rate", false,
            "Opponent-adjusted success rate on pass plays. Higher is a better unit.", ""),
          opt("off_pass_success_rate", "def_pass_success_rate", true,
            "Raw pass success rate. Not opponent-adjusted.",
            "These are raw pass success rates, not opponent-adjusted."),
        ],
      },
    ],
  },
  {
    id: "rush",
    label: "Rush",
    lanes: [
      {
        id: "epa",
        metric_label: "EPA / play",
        options: [
          opt("adj_off_rush_epa_per_play", "adj_def_rush_epa_per_play", false,
            "Opponent-adjusted EPA per rush. Higher is a better unit.", ""),
          opt("off_rush_epa_per_play", "def_rush_epa_per_play", true,
            "Raw rush EPA per play. Not opponent-adjusted.",
            "These are raw rush EPA rates, not opponent-adjusted."),
          opt("off_rush_epa_per_play", "def_epa_per_play", true,
            "Offense is raw rush EPA. Defense is overall EPA allowed, because rush defense is not split in this aggregate. Neither rate is opponent-adjusted.",
            "Rush defense is not split in this aggregate, so the defense percentile is overall EPA allowed. Neither rate is opponent-adjusted."),
        ],
      },
      {
        id: "success",
        metric_label: "Success rate",
        missing: "Rush success rate is not in this aggregate.",
        options: [
          opt("adj_off_rush_success_rate", "adj_def_rush_success_rate", false,
            "Opponent-adjusted success rate on rushes. Higher is a better unit.", ""),
          opt("off_rush_success_rate", "def_rush_success_rate", true,
            "Raw rush success rate. Not opponent-adjusted.",
            "These are raw rush success rates, not opponent-adjusted."),
        ],
      },
    ],
  },
  {
    id: "early",
    label: "Early downs",
    lanes: [
      {
        id: "epa",
        metric_label: "EPA / play",
        options: [
          opt("adj_off_early_epa_per_play", "adj_def_early_epa_per_play", false,
            "Opponent-adjusted EPA on 1st and 2nd down. Higher is a better unit.", ""),
          opt("off_early_epa_per_play", "def_early_epa_per_play", true,
            "Raw EPA on 1st and 2nd down. Not opponent-adjusted.",
            "These are raw early-down EPA rates, not opponent-adjusted."),
          opt("off_epa_per_play", "def_epa_per_play", true,
            "Overall EPA per play. Early-down splits are not in this aggregate, and the rates are not opponent-adjusted.",
            "Early-down splits are not in this aggregate, so this is overall EPA. It is not opponent-adjusted."),
        ],
      },
      {
        id: "success",
        metric_label: "Success rate",
        missing: "Early-down success rate is not in this aggregate.",
        options: [
          opt("adj_off_early_success_rate", "adj_def_early_success_rate", false,
            "Opponent-adjusted success rate on 1st and 2nd down.", ""),
          opt("off_early_success_rate", "def_early_success_rate", true,
            "Raw success rate on 1st and 2nd down. Not opponent-adjusted.",
            "These are raw early-down success rates, not opponent-adjusted."),
          opt("off_success_rate", "def_success_rate", true,
            "Overall success rate. Early-down splits are not in this aggregate, and the rates are not opponent-adjusted.",
            "Early-down splits are not in this aggregate, so this is overall success rate. It is not opponent-adjusted."),
        ],
      },
    ],
  },
  {
    id: "late",
    label: "3rd/4th down",
    lanes: [
      {
        id: "epa",
        metric_label: "EPA / play",
        options: [
          opt("adj_off_late_epa_per_play", "adj_def_late_epa_per_play", false,
            "Opponent-adjusted EPA on 3rd and 4th down. Higher is a better unit.", ""),
          opt("off_late_epa_per_play", "def_late_epa_per_play", true,
            "Raw EPA on 3rd and 4th down. Not opponent-adjusted.",
            "These are raw 3rd-and-4th-down EPA rates, not opponent-adjusted."),
          {
            ...opt("off_third_down_pct", "def_third_down_pct", true,
              "3rd-down conversion rate. 4th down is not separated, and this is not EPA.",
              "This is 3rd-down conversion rate. 4th down is not separated, and it is not EPA."),
            metric_label: "Conversion rate",
          },
        ],
      },
      {
        id: "success",
        metric_label: "Success rate",
        missing: "3rd-and-4th-down success rate is not in this aggregate.",
        options: [
          opt("adj_off_late_success_rate", "adj_def_late_success_rate", false,
            "Opponent-adjusted success rate on 3rd and 4th down.", ""),
          opt("off_late_success_rate", "def_late_success_rate", true,
            "Raw success rate on 3rd and 4th down. Not opponent-adjusted.",
            "These are raw 3rd-and-4th-down success rates, not opponent-adjusted."),
        ],
      },
    ],
  },
  {
    id: "redzone",
    label: "Red zone",
    lanes: [
      {
        id: "epa",
        metric_label: "EPA / play",
        options: [
          opt("adj_off_rz_epa_per_play", "adj_def_rz_epa_per_play", false,
            "Opponent-adjusted EPA inside the opponent 20. Higher is a better unit.", ""),
          opt("off_rz_epa_per_play", "def_rz_epa_per_play", true,
            "Raw EPA inside the opponent 20. Not opponent-adjusted.",
            "These are raw red-zone EPA rates, not opponent-adjusted."),
          {
            ...opt("off_red_zone_td_pct", "def_red_zone_td_pct", true,
              "Red-zone touchdown rate. This is not EPA.",
              "This is red-zone touchdown rate, not EPA."),
            metric_label: "TD rate",
          },
        ],
      },
      {
        id: "success",
        metric_label: "Success rate",
        missing: "Red-zone success rate is not in this aggregate.",
        options: [
          opt("adj_off_rz_success_rate", "adj_def_rz_success_rate", false,
            "Opponent-adjusted success rate inside the opponent 20.", ""),
          opt("off_rz_success_rate", "def_rz_success_rate", true,
            "Raw success rate inside the opponent 20. Not opponent-adjusted.",
            "These are raw red-zone success rates, not opponent-adjusted."),
        ],
      },
    ],
  },
  {
    id: "explosive",
    label: "Explosives",
    lanes: [
      {
        id: "rate",
        metric_label: "20+ yard rate",
        missing: "Explosive play rate is not in this aggregate.",
        options: [
          opt("off_explosive_play_rate", "def_explosive_play_rate", true,
            "Share of plays that gain 20 or more yards. Not opponent-adjusted EPA.",
            "This is explosive play rate on gains of 20 or more yards, not opponent-adjusted EPA."),
        ],
      },
    ],
  },
];

type StyleOption = {
  key: string;
  fmt: "pct" | "seconds" | "num1" | "num2";
  substitute: boolean;
  tooltip: string;
  note: string;
};

const STYLE: { id: string; label: string; missing: string; options: StyleOption[] }[] = [
  {
    id: "neutral_pass",
    label: "Neutral pass rate",
    missing: "Neutral-situation pass rate is not in this aggregate.",
    options: [styleOpt("pass_rate_neutral", "pct", false,
      "Pass rate on 1st down in close games (win probability 20–80%, quarters 1–3). The percentile is versus the league, not a quality grade.", "")],
  },
  {
    id: "pace",
    label: "Pace",
    missing: "Pace is not in this aggregate.",
    options: [
      styleOpt("off_neutral_sec_per_play", "seconds", false,
        "Seconds between snaps in neutral situations. The percentile treats a faster pace as higher.", ""),
      styleOpt("off_plays_per_game", "num1", true,
        "Plays per game. Seconds per snap is not in this aggregate.",
        "Seconds per snap is not in this aggregate, so pace is plays per game."),
    ],
  },
  {
    id: "fourth",
    label: "4th-down go rate",
    missing: "4th-down go rate is not in the stored aggregate.",
    options: [styleOpt("fourth_down_go_rate", "pct", false,
      "Share of 4th downs they play (pass or run) instead of punting or kicking. The percentile is how often they go, not whether it works.", "")],
  },
  {
    id: "explosive",
    label: "Explosive play rate",
    missing: "Explosive play rate is not in this aggregate.",
    options: [styleOpt("off_explosive_play_rate", "pct", false,
      "Share of offensive plays that gain 20 or more yards.", "")],
  },
  {
    id: "pressure",
    label: "Pressure",
    missing: "Pressure rate is not in this aggregate.",
    options: [
      styleOpt("pressure_rate", "pct", true,
        "Quarterback-hit rate on pass plays faced, including sacks. Havoc rate (tackles for loss, forced fumbles, interceptions) is not a separate metric in this feed.",
        "Havoc rate is not in this feed, so pressure is the quarterback-hit rate on pass plays faced."),
      styleOpt("sacks_per_game", "num2", true,
        "Sacks per game. Pressure rate and havoc rate are not in this aggregate.",
        "Pressure rate and havoc rate are not in this aggregate, so this is sacks per game."),
    ],
  },
];

function opt(off: string, def: string, substitute: boolean, tooltip: string, note: string): Option {
  return { off, def, substitute, tooltip, note };
}

function styleOpt(
  key: string, fmt: StyleOption["fmt"], substitute: boolean, tooltip: string, note: string,
): StyleOption {
  return { key, fmt, substitute, tooltip, note };
}

export function labelForGap(gap: number | null | undefined): EdgeLabel | null {
  if (gap == null || Number.isNaN(gap)) return null;
  const magnitude = Math.abs(gap);
  if (magnitude < EDGE_EVEN_BELOW) return "Even";
  if (magnitude < EDGE_BIG_AT) return "Edge";
  return "Big edge";
}

export function favoredSide(gap: number | null | undefined): FavoredSide | null {
  const label = labelForGap(gap);
  if (label == null || gap == null) return null;
  if (label === "Even") return "even";
  return gap > 0 ? "offense" : "defense";
}

export function ordinal(percentile: number): string {
  const n = Math.max(0, Math.min(100, roundHalfEven(percentile)));
  const suffix = (10 <= n % 100 && n % 100 <= 20)
    ? "th"
    : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return `${n}${suffix}`;
}

function roundHalfEven(n: number): number {
  const floor = Math.floor(n);
  const frac = n - floor;
  if (Math.abs(frac - 0.5) < 1e-9) return floor % 2 === 0 ? floor : floor + 1;
  return Math.round(n);
}

function pctOf(profile: Profile | null | undefined, key: string): number | null {
  const raw = profile?.metrics?.[key]?.percentile;
  if (typeof raw !== "number" || Number.isNaN(raw)) return null;
  return raw;
}

function valueOf(profile: Profile | null | undefined, key: string): number | null {
  const raw = profile?.metrics?.[key]?.value;
  if (typeof raw !== "number" || Number.isNaN(raw)) return null;
  return raw;
}

export type SideMatchup = {
  offense: string;
  defense: string;
  offense_metric: string;
  defense_metric: string;
  offense_percentile: number;
  defense_percentile: number;
  gap: number;
  label: EdgeLabel;
  favored: FavoredSide;
  favored_team: string | null;
};

export type UnitLane = {
  id: string;
  metric_label: string;
  tooltip: string;
  substitute: boolean;
  substitute_note: string;
  a: SideMatchup;
  b: SideMatchup;
};

export type UnitPhase = {
  id: string;
  label: string;
  lanes: UnitLane[];
  missing: string[];
};

export type UnitEdges = {
  team_a: string;
  team_b: string;
  profile_season: number | null;
  thresholds: { even_below: number; big_at: number };
  phases: UnitPhase[];
};

function sideMatchup(
  offense: string,
  defense: string,
  offProfile: Profile | null | undefined,
  defProfile: Profile | null | undefined,
  option: Option,
): SideMatchup | null {
  const offPct = pctOf(offProfile, option.off);
  const defPct = pctOf(defProfile, option.def);
  if (offPct == null || defPct == null) return null;
  const gap = offPct - defPct;
  const label = labelForGap(gap);
  const favored = favoredSide(gap);
  if (!label || !favored) return null;
  return {
    offense,
    defense,
    offense_metric: option.off,
    defense_metric: option.def,
    offense_percentile: round1(offPct),
    defense_percentile: round1(defPct),
    gap: round1(gap),
    label,
    favored,
    favored_team: favored === "offense" ? offense : favored === "defense" ? defense : null,
  };
}

function round1(n: number): number {
  return Math.round(n * 10) / 10;
}

export function buildUnitEdges(
  profileA: Profile | null | undefined,
  profileB: Profile | null | undefined,
  teamA: string,
  teamB: string,
): UnitEdges {
  const phases: UnitPhase[] = PHASES.map((phase) => {
    const lanes: UnitLane[] = [];
    const missing: string[] = [];
    for (const lane of phase.lanes) {
      let chosen: { option: Option; a: SideMatchup; b: SideMatchup } | null = null;
      for (const option of lane.options) {
        const a = sideMatchup(teamA, teamB, profileA, profileB, option);
        const b = sideMatchup(teamB, teamA, profileB, profileA, option);
        if (!a || !b) continue;
        chosen = { option, a, b };
        break;
      }
      if (!chosen) {
        if (lane.missing) missing.push(lane.missing);
        continue;
      }
      lanes.push({
        id: lane.id,
        metric_label: chosen.option.metric_label ?? lane.metric_label,
        tooltip: chosen.option.tooltip,
        substitute: chosen.option.substitute,
        substitute_note: chosen.option.note,
        a: chosen.a,
        b: chosen.b,
      });
    }
    return { id: phase.id, label: phase.label, lanes, missing };
  });
  return {
    team_a: teamA,
    team_b: teamB,
    profile_season: profileA?.season ?? profileB?.season ?? null,
    thresholds: { even_below: EDGE_EVEN_BELOW, big_at: EDGE_BIG_AT },
    phases,
  };
}

function article(label: string): string {
  if (label === "Big edge") return "a big edge";
  if (label === "Edge") return "an edge";
  return "even footing";
}

export function renderNote(row: {
  offense: string;
  defense: string;
  phase_label: string;
  metric_label: string;
  label: string;
  favored: string;
  offense_percentile: number;
  defense_percentile: number;
  substitute_note?: string;
}): string {
  const offRank = ordinal(row.offense_percentile);
  const defRank = ordinal(row.defense_percentile);
  const subject = `${row.phase_label} ${row.metric_label}`;
  let sentence: string;
  if (row.label === "Even" || row.favored === "even") {
    sentence = `${row.offense} and ${row.defense} are even in ${subject}: ${offRank} offense versus ${defRank} defense.`;
  } else if (row.favored === "offense") {
    sentence = `${row.offense} has ${article(row.label)} in ${subject} against ${row.defense}'s defense: ${offRank} offense versus ${defRank} defense.`;
  } else {
    sentence = `${row.defense}'s defense has ${article(row.label)} in ${subject} against ${row.offense}: ${defRank} defense versus ${offRank} offense.`;
  }
  const note = (row.substitute_note ?? "").trim();
  return note ? `${sentence} ${note}` : sentence;
}

export function matchupNotes(unitEdges: UnitEdges): string[] {
  const rows: { gap: number; phase: number; lane: number; text: string }[] = [];
  unitEdges.phases.forEach((phase, phaseI) => {
    phase.lanes.forEach((lane, laneI) => {
      (["a", "b"] as const).forEach((sideKey) => {
        const side = lane[sideKey];
        if (side.gap == null || !side.label) return;
        rows.push({
          gap: Math.abs(side.gap),
          phase: phaseI,
          lane: sideKey === "a" ? laneI : laneI + 1,
          text: renderNote({
            offense: side.offense,
            defense: side.defense,
            phase_label: phase.label,
            metric_label: lane.metric_label,
            label: side.label,
            favored: side.favored,
            offense_percentile: side.offense_percentile,
            defense_percentile: side.defense_percentile,
            substitute_note: lane.substitute_note,
          }),
        });
      });
    });
  });
  rows.sort((x, y) => y.gap - x.gap || x.phase - y.phase || x.lane - y.lane);
  const notes: string[] = [];
  const seen = new Set<string>();
  for (const row of rows) {
    if (seen.has(row.text)) continue;
    seen.add(row.text);
    notes.push(row.text);
    if (notes.length >= NOTE_MAX) break;
  }
  return notes;
}

function fmtStyle(value: number | null, kind: StyleOption["fmt"]): string {
  if (value == null) return "—";
  if (kind === "pct") {
    const n = Math.abs(value) <= 1 ? value * 100 : value;
    return `${n.toFixed(1)}%`;
  }
  if (kind === "seconds") return `${value.toFixed(1)}s`;
  if (kind === "num1") return value.toFixed(1);
  return value.toFixed(2);
}

export type StyleItem = {
  id: string;
  label: string;
  metric: string | null;
  value: number | null;
  display: string;
  percentile: number | null;
  substitute: boolean;
  tooltip: string;
  note: string;
};

export type StyleFingerprint = { team: string; items: StyleItem[] };

function styleTeam(profile: Profile | null | undefined, team: string): StyleFingerprint {
  const items: StyleItem[] = STYLE.map((slot) => {
    for (const option of slot.options) {
      const percentile = pctOf(profile, option.key);
      const value = valueOf(profile, option.key);
      if (percentile == null && value == null) continue;
      return {
        id: slot.id,
        label: slot.label,
        metric: option.key,
        value: value == null ? null : Math.round(value * 10000) / 10000,
        display: fmtStyle(value, option.fmt),
        percentile: percentile == null ? null : round1(percentile),
        substitute: option.substitute,
        tooltip: option.tooltip,
        note: option.note,
      };
    }
    return {
      id: slot.id,
      label: slot.label,
      metric: null,
      value: null,
      display: "—",
      percentile: null,
      substitute: true,
      tooltip: slot.missing,
      note: slot.missing,
    };
  });
  return { team, items };
}

export function buildStyle(
  profileA: Profile | null | undefined,
  profileB: Profile | null | undefined,
  teamA: string,
  teamB: string,
): { a: StyleFingerprint; b: StyleFingerprint } {
  return { a: styleTeam(profileA, teamA), b: styleTeam(profileB, teamB) };
}

export type HistBin = {
  lo: number;
  hi: number;
  mid: number;
  density: number;
  in_interval_80: boolean;
};

export function marginHistogram(distribution: {
  expected_margin?: number | null;
  margin_sd?: number | null;
  margin_interval_80?: [number, number] | number[] | null;
  home_score_range_80?: number[] | null;
  away_score_range_80?: number[] | null;
} | null | undefined, bins = HISTOGRAM_BINS): {
  bins: HistBin[];
  expected_margin: number | null;
  margin_sd: number | null;
  interval_80: number[] | null;
  home_score_range_80: number[] | null;
  away_score_range_80: number[] | null;
} {
  const mu = distribution?.expected_margin;
  const sd = distribution?.margin_sd;
  const interval = distribution?.margin_interval_80 ?? null;
  const empty = {
    bins: [] as HistBin[],
    expected_margin: typeof mu === "number" ? mu : null,
    margin_sd: typeof sd === "number" ? sd : null,
    interval_80: Array.isArray(interval) ? interval : null,
    home_score_range_80: distribution?.home_score_range_80 ?? null,
    away_score_range_80: distribution?.away_score_range_80 ?? null,
  };
  if (typeof mu !== "number" || typeof sd !== "number" || sd <= 0) return empty;
  const lo = mu - HISTOGRAM_SD * sd;
  const hi = mu + HISTOGRAM_SD * sd;
  const width = (hi - lo) / bins;
  const iLo = Array.isArray(interval) ? interval[0] : null;
  const iHi = Array.isArray(interval) ? interval[1] : null;
  const out: HistBin[] = [];
  for (let i = 0; i < bins; i++) {
    const a = lo + i * width;
    const b = a + width;
    const mid = (a + b) / 2;
    const z = (mid - mu) / sd;
    const density = Math.exp(-0.5 * z * z);
    out.push({
      lo: round2(a),
      hi: round2(b),
      mid: round2(mid),
      density: round4(density),
      in_interval_80: typeof iLo === "number" && typeof iHi === "number" && iLo <= mid && mid <= iHi,
    });
  }
  return {
    ...empty,
    bins: out,
    expected_margin: round2(mu),
    margin_sd: round2(sd),
  };
}

function round2(n: number): number { return Math.round(n * 100) / 100; }
function round4(n: number): number { return Math.round(n * 10000) / 10000; }

export type MarketLines = {
  current_spread: number | null;
  current_total: number | null;
  open_spread: number | null;
  open_total: number | null;
  spread_movement: number | null;
  total_movement: number | null;
  open_at: string | null;
  as_of: string | null;
};

function num(v: unknown): number | null {
  if (typeof v !== "number" || Number.isNaN(v)) return null;
  return Math.round(v * 100) / 100;
}

export function assembleMarketLines(input: {
  current_spread?: number | null;
  current_total?: number | null;
  open_spread?: number | null;
  open_total?: number | null;
  open_at?: string | null;
  current_at?: string | null;
}): MarketLines {
  const curS = num(input.current_spread);
  const openS = num(input.open_spread);
  const curT = num(input.current_total);
  const openT = num(input.open_total);
  return {
    current_spread: curS,
    current_total: curT,
    open_spread: openS,
    open_total: openT,
    spread_movement: curS == null || openS == null ? null : round2(curS - openS),
    total_movement: curT == null || openT == null ? null : round2(curT - openT),
    open_at: input.open_at ?? null,
    as_of: input.current_at ?? null,
  };
}

function gamesOf(record: { wins?: number; losses?: number; ties?: number } | null | undefined): number | null {
  if (!record) return null;
  if (!("wins" in record) && !("losses" in record) && !("ties" in record)) return null;
  return (record.wins ?? 0) + (record.losses ?? 0) + (record.ties ?? 0);
}

export type SampleInfo = {
  season: number | null;
  a: { wins: number | null; losses: number | null; ties: number | null; games: number | null };
  b: { wins: number | null; losses: number | null; ties: number | null; games: number | null };
  early: boolean;
  early_below: number;
};

function recordBlock(
  profile: Profile | null | undefined,
  fallback: { wins?: number; losses?: number; ties?: number } | null | undefined,
) {
  let rec = profile?.record;
  let games = gamesOf(rec);
  if (!games) {
    const fb = gamesOf(fallback);
    if (fb) {
      rec = fallback ?? undefined;
      games = fb;
    }
  }
  return {
    wins: rec?.wins ?? null,
    losses: rec?.losses ?? null,
    ties: rec?.ties ?? null,
    games: games ?? null,
  };
}

export function buildSample(payload: {
  profile?: { a?: Profile; b?: Profile };
  record?: { a?: { wins?: number; losses?: number; ties?: number }; b?: { wins?: number; losses?: number; ties?: number }; season?: number };
}): SampleInfo {
  const a = recordBlock(payload.profile?.a, payload.record?.a);
  const b = recordBlock(payload.profile?.b, payload.record?.b);
  const season = payload.profile?.a?.season ?? payload.profile?.b?.season ?? payload.record?.season ?? null;
  const early = (games: number | null) => typeof games === "number" && games < EARLY_SEASON_GAMES;
  return { season, a, b, early: early(a.games) || early(b.games), early_below: EARLY_SEASON_GAMES };
}

export type H2HView = {
  unit_edges: UnitEdges;
  matchup_notes: string[];
  style: { a: StyleFingerprint; b: StyleFingerprint };
  projection: ReturnType<typeof buildProjection>;
  sample: SampleInfo;
  market_lines: MarketLines;
  as_of: string | null;
};

export function buildProjection(predicted: {
  home_team?: string;
  away_team?: string;
  hypothetical?: boolean;
  neutral_site?: boolean;
  week?: number | null;
  gameday?: string | null;
  played?: boolean;
  home_score?: number | null;
  away_score?: number | null;
  prediction?: {
    predicted_home_score?: number;
    predicted_away_score?: number;
    home_win_prob?: number;
    away_win_prob?: number;
    game_script?: string | null;
    distribution?: {
      expected_margin?: number;
      margin_sd?: number;
      margin_interval_80?: number[];
      home_score_range_80?: number[];
      away_score_range_80?: number[];
    };
  };
} | null | undefined) {
  if (!predicted) return null;
  const pred = predicted.prediction ?? {};
  const dist = pred.distribution ?? {};
  return {
    home_team: predicted.home_team ?? null,
    away_team: predicted.away_team ?? null,
    hypothetical: Boolean(predicted.hypothetical),
    neutral_site: Boolean(predicted.neutral_site),
    week: predicted.week ?? null,
    gameday: predicted.gameday ?? null,
    played: Boolean(predicted.played),
    final_home_score: predicted.home_score ?? null,
    final_away_score: predicted.away_score ?? null,
    home_score: pred.predicted_home_score ?? null,
    away_score: pred.predicted_away_score ?? null,
    home_win_prob: pred.home_win_prob ?? null,
    away_win_prob: pred.away_win_prob ?? null,
    game_script: pred.game_script ?? null,
    expected_margin: dist.expected_margin ?? null,
    histogram: marginHistogram(dist),
  };
}

type LooseH2H = {
  team_a?: string;
  team_b?: string;
  as_of?: string | null;
  profile?: { a?: Profile; b?: Profile };
  record?: SampleInfo extends never ? never : {
    a?: { wins?: number; losses?: number; ties?: number };
    b?: { wins?: number; losses?: number; ties?: number };
    season?: number;
  };
  predicted_matchup?: Parameters<typeof buildProjection>[0];
  market_context?: { market?: { market_spread_home?: number | null; market_total?: number | null } } | null;
  market_lines?: MarketLines;
  unit_edges?: UnitEdges;
  matchup_notes?: string[];
  style?: { a: StyleFingerprint; b: StyleFingerprint };
  projection?: H2HView["projection"];
  sample?: SampleInfo;
};

export function presentH2H(payload: LooseH2H): H2HView {
  const teamA = payload.team_a ?? "";
  const teamB = payload.team_b ?? "";
  const profileA = payload.profile?.a;
  const profileB = payload.profile?.b;
  const unit = payload.unit_edges ?? buildUnitEdges(profileA, profileB, teamA, teamB);
  const posted = payload.market_context?.market;
  const predMarket = (payload.predicted_matchup as { prediction?: { market?: { spread_home?: number | null; total?: number | null } } } | null)
    ?.prediction?.market;
  const lines = payload.market_lines ?? assembleMarketLines({
    current_spread: posted?.market_spread_home ?? predMarket?.spread_home ?? null,
    current_total: posted?.market_total ?? predMarket?.total ?? null,
  });
  return {
    unit_edges: unit,
    matchup_notes: payload.matchup_notes ?? matchupNotes(unit),
    style: payload.style ?? buildStyle(profileA, profileB, teamA, teamB),
    projection: payload.projection ?? buildProjection(payload.predicted_matchup),
    sample: payload.sample ?? buildSample(payload),
    market_lines: lines,
    as_of: payload.as_of ?? lines.as_of ?? null,
  };
}
