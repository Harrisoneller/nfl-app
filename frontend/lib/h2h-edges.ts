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
export const EPA_EDGE_MIN = 0.05;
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
  epa?: boolean;
  phase_label?: string;
  metric_label?: string;
};

type LaneSpec = {
  id: string;
  metric_label: string;
  missing?: string;
  options: Option[];
};

const PHASES: PhaseSpec[] = [
  {
    id: "pass",
    label: "Pass",
    coming_soon: "Coming soon. Pass defense is its own opponent-adjusted split (dropbacks, including sacks and scrambles), and that split is not in this aggregate yet.",
    lanes: [
      { id: "epa", metric_label: "EPA / play", options: [
        { ...opt("adj_off_pass_epa_per_play", "adj_def_pass_epa_per_play", false, "Opponent-adjusted EPA per dropback (sacks and scrambles included). Garbage time, win probability outside 10–90%, is excluded. Higher is a better unit.", ""), epa: true },
      ]},
      { id: "success", metric_label: "Success rate", options: [
        opt("adj_off_pass_success_rate", "adj_def_pass_success_rate", false, "Opponent-adjusted success rate on dropbacks. Higher is a better unit.", ""),
      ]},
    ],
  },
  {
    id: "rush",
    label: "Rush",
    coming_soon: "Coming soon. Rush defense is its own opponent-adjusted split (scrimmage plays that are not dropbacks), and that split is not in this aggregate yet.",
    lanes: [
      { id: "epa", metric_label: "EPA / play", options: [
        { ...opt("adj_off_rush_epa_per_play", "adj_def_rush_epa_per_play", false, "Opponent-adjusted EPA per rush. Scrambles are dropbacks, not rushes. Garbage time is excluded. Higher is a better unit.", ""), epa: true },
      ]},
      { id: "success", metric_label: "Success rate", options: [
        opt("adj_off_rush_success_rate", "adj_def_rush_success_rate", false, "Opponent-adjusted success rate on rushes. Higher is a better unit.", ""),
      ]},
    ],
  },
  {
    id: "early",
    label: "Early downs",
    lanes: [
      { id: "epa", metric_label: "EPA / play", options: [
        { ...opt("adj_off_early_epa_per_play", "adj_def_early_epa_per_play", false, "Opponent-adjusted EPA on 1st and 2nd down, win probability 10–90%. Higher is a better unit.", ""), epa: true },
        { ...opt("off_epa_per_play", "def_epa_per_play", false, "EPA per play for the whole offense and the whole defense. This is not a 1st-and-2nd-down split.", ""), epa: true, phase_label: "Overall offense" },
      ]},
      { id: "success", metric_label: "Success rate", options: [
        opt("adj_off_early_success_rate", "adj_def_early_success_rate", false, "Opponent-adjusted success rate on 1st and 2nd down.", ""),
        { ...opt("off_success_rate", "def_success_rate", false, "Success rate for the whole offense and the whole defense. This is not a 1st-and-2nd-down split.", ""), phase_label: "Overall offense" },
      ]},
    ],
  },
  {
    id: "late",
    label: "3rd down",
    lanes: [
      { id: "conv", metric_label: "3rd-down conv %", options: [
        opt("off_third_down_pct", "def_third_down_pct", false, "Share of 3rd-down plays that convert. 4th down is not included. Higher is a better unit.", ""),
      ]},
    ],
  },
  {
    id: "redzone",
    label: "Red zone",
    lanes: [
      { id: "td", metric_label: "TD rate per trip", options: [
        opt("off_red_zone_td_pct", "def_red_zone_td_pct", false, "Touchdowns per red-zone trip. A trip is one drive with a play inside the opponent 20, counted once.", ""),
      ]},
    ],
  },
  {
    id: "explosive",
    label: "Explosives",
    coming_soon: "Coming soon. The explosive rate counts rushes of 10 or more yards and dropbacks of 20 or more, and that rate is not in this aggregate yet.",
    lanes: [
      { id: "rate", metric_label: "Explosive rate", options: [
        opt("off_explosive_split_rate", "def_explosive_split_rate", false, "Rushes of 10 or more yards and dropbacks of 20 or more, as one rate. Offense and defense use the same thresholds.", ""),
      ]},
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

type StyleSlot = {
  id: string;
  label: string;
  missing: string;
  hide_if_missing?: boolean;
  options: StyleOption[];
};

type PhaseSpec = {
  id: string;
  label: string;
  coming_soon?: string;
  lanes: LaneSpec[];
};

const STYLE: StyleSlot[] = [
  {
    id: "neutral_pass",
    label: "Neutral pass rate",
    missing: "Neutral-situation pass rate is not in this aggregate.",
    options: [styleOpt("pass_rate_neutral", "pct", false,
      "Pass rate on 1st down in close games (win probability 20–80%, quarters 1–3). The percentile is versus the league, not a quality grade.", "")],
  },
  {
    id: "volume",
    label: "Volume",
    missing: "Offensive plays per game are not in this aggregate.",
    options: [styleOpt("off_plays_per_game", "num1", false,
      "Offensive plays per game. This is volume, not seconds between snaps.", "")],
  },
  {
    id: "fourth",
    label: "4th-down go rate",
    hide_if_missing: true,
    missing: "",
    options: [styleOpt("fourth_down_go_rate", "pct", false,
      "Share of 4th-and-1-to-4 snaps between the opponent 45 and the opponent 25, when not trailing by more than 16, that are a pass or a run.", "")],
  },
  {
    id: "explosive",
    label: "Explosive play rate",
    hide_if_missing: true,
    missing: "",
    options: [styleOpt("off_explosive_split_rate", "pct", false,
      "Rushes of 10 or more yards and dropbacks of 20 or more, as one rate.", "")],
  },
  {
    id: "sack",
    label: "Sack rate",
    hide_if_missing: true,
    missing: "",
    options: [styleOpt("sack_rate", "pct", false,
      "Sacks per dropback faced, including scrambles in the denominator.", "")],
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
  coming_soon: string | null;
};

export type UnitEdges = {
  team_a: string;
  team_b: string;
  profile_season: number | null;
  thresholds: { even_below: number; big_at: number; epa_min: number; early_games: number };
  phases: UnitPhase[];
};

function gamesPlayed(profile: Profile | null | undefined): number | null {
  const rec = profile?.record;
  if (!rec) return null;
  if (rec.wins == null && rec.losses == null && rec.ties == null) return null;
  return (rec.wins ?? 0) + (rec.losses ?? 0) + (rec.ties ?? 0);
}

export function finalizeLabel(
  gap: number | null,
  offValue: number | null,
  defValue: number | null,
  epa: boolean,
  gamesA: number | null,
  gamesB: number | null,
): { label: EdgeLabel; favored: FavoredSide } | null {
  const base = labelForGap(gap);
  if (base == null || gap == null) return null;
  let label = base;
  if (label !== "Even" && epa) {
    if (offValue == null || defValue == null || Math.abs(offValue - defValue) < EPA_EDGE_MIN) {
      label = "Even";
    }
  }
  const early = (typeof gamesA === "number" && gamesA < EARLY_SEASON_GAMES)
    || (typeof gamesB === "number" && gamesB < EARLY_SEASON_GAMES);
  if (label === "Big edge" && early) label = "Edge";
  const favored: FavoredSide = label === "Even" ? "even" : gap > 0 ? "offense" : "defense";
  return { label, favored };
}

function sideMatchup(
  offense: string,
  defense: string,
  offProfile: Profile | null | undefined,
  defProfile: Profile | null | undefined,
  option: Option,
  gamesA: number | null,
  gamesB: number | null,
): SideMatchup | null {
  const offPct = pctOf(offProfile, option.off);
  const defPct = pctOf(defProfile, option.def);
  if (offPct == null || defPct == null) return null;
  const offValue = valueOf(offProfile, option.off);
  const defValue = valueOf(defProfile, option.def);
  const gap = offPct - defPct;
  const decided = finalizeLabel(gap, offValue, defValue, Boolean(option.epa), gamesA, gamesB);
  if (!decided) return null;
  return {
    offense,
    defense,
    offense_metric: option.off,
    defense_metric: option.def,
    offense_percentile: round1(offPct),
    defense_percentile: round1(defPct),
    gap: round1(gap),
    label: decided.label,
    favored: decided.favored,
    favored_team: decided.favored === "offense" ? offense : decided.favored === "defense" ? defense : null,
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
  const gamesA = gamesPlayed(profileA);
  const gamesB = gamesPlayed(profileB);
  const sharedDefense = new Set(["def_epa_per_play", "def_success_rate"]);
  const phases: UnitPhase[] = PHASES.map((phase) => {
    const lanes: UnitLane[] = [];
    const missing: string[] = [];
    let usedPrimary = false;
    let usedFallback = false;
    for (const lane of phase.lanes) {
      let chosen: { option: Option; a: SideMatchup; b: SideMatchup } | null = null;
      for (const option of lane.options) {
        if ((phase.id === "pass" || phase.id === "rush") && sharedDefense.has(option.def)) continue;
        const a = sideMatchup(teamA, teamB, profileA, profileB, option, gamesA, gamesB);
        const b = sideMatchup(teamB, teamA, profileB, profileA, option, gamesA, gamesB);
        if (!a || !b) continue;
        chosen = { option, a, b };
        break;
      }
      if (!chosen) {
        if (lane.missing) missing.push(lane.missing);
        continue;
      }
      if (chosen.option.phase_label) usedFallback = true;
      else usedPrimary = true;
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
    const label = usedPrimary ? phase.label : usedFallback ? "Overall offense" : phase.label;
    return {
      id: phase.id,
      label,
      lanes,
      missing: lanes.length === 0 && phase.coming_soon ? [] : missing,
      coming_soon: lanes.length === 0 ? phase.coming_soon ?? null : null,
    };
  });
  return {
    team_a: teamA,
    team_b: teamB,
    profile_season: profileA?.season ?? profileB?.season ?? null,
    thresholds: {
      even_below: EDGE_EVEN_BELOW,
      big_at: EDGE_BIG_AT,
      epa_min: EPA_EDGE_MIN,
      early_games: EARLY_SEASON_GAMES,
    },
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
  const items: StyleItem[] = [];
  for (const slot of STYLE) {
    let chosen: StyleItem | null = null;
    for (const option of slot.options) {
      const percentile = pctOf(profile, option.key);
      const value = valueOf(profile, option.key);
      if (percentile == null && value == null) continue;
      chosen = {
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
      break;
    }
    if (!chosen) {
      if (slot.hide_if_missing) continue;
      chosen = {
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
    }
    items.push(chosen);
  }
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

export type ProfileBasis = "current" | "prior_season_fallback";

export function profileSeasonLabel(
  season: number | null | undefined,
  basis: string | null | undefined,
): string | null {
  if (typeof season !== "number" || !Number.isFinite(season)) return null;
  if (basis === "prior_season_fallback") return `${season} season (early-season fallback)`;
  return `${season} season`;
}

export function buildSample(payload: {
  profile_season?: number | null;
  profile?: { a?: Profile; b?: Profile };
  record?: { a?: { wins?: number; losses?: number; ties?: number }; b?: { wins?: number; losses?: number; ties?: number }; season?: number };
}): SampleInfo {
  const a = recordBlock(payload.profile?.a, payload.record?.a);
  const b = recordBlock(payload.profile?.b, payload.record?.b);
  const season = payload.profile_season ?? payload.profile?.a?.season ?? payload.profile?.b?.season ?? payload.record?.season ?? null;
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
  profile_season: number | null;
  profile_basis: ProfileBasis | null;
  profile_season_label: string | null;
};

export type ProjectionQb = {
  home_qb_name: string | null;
  away_qb_name: string | null;
};

function projectionQb(pred: {
  inputs?: {
    v5?: {
      qb?: {
        home_qb_name?: string | null;
        away_qb_name?: string | null;
      } | null;
    } | null;
  } | null;
} | null | undefined): ProjectionQb | null {
  const qb = pred?.inputs?.v5?.qb;
  if (!qb) return null;
  const home = qb.home_qb_name?.trim() || null;
  const away = qb.away_qb_name?.trim() || null;
  if (!home && !away) return null;
  return { home_qb_name: home, away_qb_name: away };
}

export function projectionSourceLabel(
  proj: {
    hypothetical?: boolean;
    projection_source?: string | null;
    model_version?: string | null;
  },
  asOf: string | null,
): string {
  if (proj.hypothetical || proj.projection_source === "hypothetical_v4") {
    return "Neutral-site estimate (v4)";
  }
  if (proj.projection_source === "legacy_fallback") {
    return "Fallback model";
  }
  const model = proj.model_version || "Model";
  return asOf ? `${model} · as of ${asOf}` : model;
}

export function projectionStarterLabel(proj: {
  home_team?: string | null;
  away_team?: string | null;
  qb?: { home_qb_name?: string | null; away_qb_name?: string | null } | null;
}): string | null {
  const qb = proj.qb;
  if (!qb) return null;
  const parts: string[] = [];
  if (qb.away_qb_name) parts.push([proj.away_team, qb.away_qb_name].filter(Boolean).join(" "));
  if (qb.home_qb_name) parts.push([proj.home_team, qb.home_qb_name].filter(Boolean).join(" "));
  return parts.length ? parts.join(" · ") : null;
}

export function buildProjection(predicted: {
  home_team?: string;
  away_team?: string;
  hypothetical?: boolean;
  neutral_site?: boolean;
  week?: number | null;
  game_id?: string | null;
  gameday?: string | null;
  gametime?: string | null;
  kickoff?: string | null;
  start_time?: string | null;
  played?: boolean;
  home_score?: number | null;
  away_score?: number | null;
  projection_source?: string | null;
  computed_at?: string | null;
  prediction?: {
    predicted_home_score?: number;
    predicted_away_score?: number;
    home_win_prob?: number;
    away_win_prob?: number;
    game_script?: string | null;
    model_version?: string | null;
    prediction_basis?: string | null;
    projection_source?: string | null;
    computed_at?: string | null;
    distribution?: {
      expected_margin?: number;
      margin_sd?: number;
      margin_interval_80?: number[];
      home_score_range_80?: number[];
      away_score_range_80?: number[];
    };
    inputs?: {
      v5?: {
        qb?: {
          home_qb_name?: string | null;
          away_qb_name?: string | null;
        } | null;
      } | null;
    } | null;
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
    game_id: predicted.game_id ?? null,
    gameday: predicted.gameday ?? null,
    gametime: predicted.gametime ?? null,
    kickoff: predicted.kickoff ?? predicted.start_time ?? null,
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
    model_version: pred.model_version ?? null,
    prediction_basis: pred.prediction_basis ?? null,
    projection_source: pred.projection_source ?? predicted.projection_source ?? null,
    computed_at: pred.computed_at ?? predicted.computed_at ?? null,
    qb: projectionQb(pred),
  };
}

type LooseProjection = {
  model_version?: string | null;
  prediction_basis?: string | null;
  projection_source?: string | null;
  computed_at?: string | null;
  qb?: { home_qb_name?: string | null; away_qb_name?: string | null } | null;
  home_score?: number | null;
  away_score?: number | null;
  home_win_prob?: number | null;
  away_win_prob?: number | null;
  expected_margin?: number | null;
  histogram?: { bins?: unknown[] };
};

type LooseH2H = {
  team_a?: string;
  team_b?: string;
  as_of?: string | null;
  profile_season?: number | null;
  profile_basis?: ProfileBasis | null;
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
  projection?: H2HView["projection"] | LooseProjection | null;
  sample?: SampleInfo;
};

function withProjection(payload: LooseH2H): H2HView["projection"] {
  const built = buildProjection(payload.predicted_matchup);
  const server = payload.projection;
  if (!server) return built;
  if (!built) return server as H2HView["projection"];
  return { ...built, ...server } as H2HView["projection"];
}

export function presentH2H(payload: LooseH2H): H2HView {
  const teamA = payload.team_a ?? "";
  const teamB = payload.team_b ?? "";
  const profileA = payload.profile?.a;
  const profileB = payload.profile?.b;
  const unit = payload.unit_edges ?? buildUnitEdges(profileA, profileB, teamA, teamB);
  const profileSeason = typeof payload.profile_season === "number"
    ? payload.profile_season
    : unit.profile_season;
  const profileBasis = payload.profile_basis === "current" || payload.profile_basis === "prior_season_fallback"
    ? payload.profile_basis
    : null;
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
    projection: withProjection(payload),
    sample: payload.sample ?? buildSample(payload),
    market_lines: lines,
    as_of: payload.as_of ?? lines.as_of ?? null,
    profile_season: profileSeason,
    profile_basis: profileBasis,
    profile_season_label: profileSeasonLabel(profileSeason, profileBasis),
  };
}
