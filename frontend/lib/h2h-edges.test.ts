import assert from "node:assert/strict";
import { test } from "node:test";

import { formatCentralTimestamp, formatScheduleKickoff } from "./kickoff.ts";
import {
  EDGE_BIG_AT,
  EDGE_EVEN_BELOW,
  EARLY_SEASON_GAMES,
  NOTE_MAX,
  assembleMarketLines,
  buildProjection,
  buildSample,
  buildStyle,
  buildUnitEdges,
  favoredSide,
  labelForGap,
  marginHistogram,
  matchupNotes,
  presentH2H,
  profileSeasonLabel,
  projectionSourceLabel,
  projectionStarterLabel,
  renderNote,
} from "./h2h-edges.ts";

function card(percentile: number, value = 0) {
  return { percentile, value, higher_is_better: true };
}

test("gap thresholds match the documented constants", () => {
  assert.equal(EDGE_EVEN_BELOW, 12);
  assert.equal(EDGE_BIG_AT, 25);
  assert.equal(EARLY_SEASON_GAMES, 4);
  assert.equal(labelForGap(null), null);
  assert.equal(labelForGap(0), "Even");
  assert.equal(labelForGap(11.99), "Even");
  assert.equal(labelForGap(-11.99), "Even");
  assert.equal(labelForGap(12), "Edge");
  assert.equal(labelForGap(-12), "Edge");
  assert.equal(labelForGap(24.99), "Edge");
  assert.equal(labelForGap(25), "Big edge");
  assert.equal(labelForGap(-40), "Big edge");
  assert.equal(favoredSide(11), "even");
  assert.equal(favoredSide(12), "offense");
  assert.equal(favoredSide(-18), "defense");
});

test("notes use the biggest gaps and name the substitute", () => {
  const edges = buildUnitEdges(
    { season: 2025, record: { wins: 10, losses: 6 }, metrics: { adj_off_pass_epa_per_play: card(90, 0.2), adj_def_pass_epa_per_play: card(80, -0.05) } },
    { season: 2025, record: { wins: 11, losses: 6 }, metrics: { adj_off_pass_epa_per_play: card(40, 0.02), adj_def_pass_epa_per_play: card(20, 0.12) } },
    "DAL",
    "PHI",
  );
  const lane = edges.phases[0].lanes[0];
  assert.equal(lane.substitute, false);
  assert.equal(lane.a.gap, 70);
  assert.equal(lane.a.label, "Big edge");
  assert.equal(lane.b.favored_team, "DAL");
  const notes = matchupNotes(edges);
  assert.ok(notes.length >= 1 && notes.length <= NOTE_MAX);
  assert.deepEqual(notes, [
    renderNote({
      offense: "DAL", defense: "PHI", phase_label: "Pass", metric_label: "EPA / play",
      label: "Big edge", favored: "offense", offense_percentile: 90, defense_percentile: 20,
      substitute_note: lane.substitute_note,
    }),
    renderNote({
      offense: "PHI", defense: "DAL", phase_label: "Pass", metric_label: "EPA / play",
      label: "Big edge", favored: "defense", offense_percentile: 40, defense_percentile: 80,
      substitute_note: lane.substitute_note,
    }),
  ]);
  assert.match(notes[0], /^DAL has a big edge in Pass EPA \/ play against PHI's defense:/);
  assert.match(notes[0], /90th offense versus 20th defense/);
  assert.equal(notes[0].includes("overall EPA allowed"), false);
  const blob = notes.join(" ").toLowerCase();
  for (const banned of ["sasser", "cover", "over/under", "market edge", "vs market"]) {
    assert.equal(blob.includes(banned), false, banned);
  }
});

test("note generator caps at five", () => {
  const a: Record<string, ReturnType<typeof card>> = {};
  const b: Record<string, ReturnType<typeof card>> = {};
  const pairs: [string, string, number, number, number, number][] = [
    ["off_pass_epa_per_play", "def_epa_per_play", 90, 10, 40, 80],
    ["off_rush_epa_per_play", "def_epa_per_play", 70, 10, 55, 80],
    ["off_epa_per_play", "def_epa_per_play", 60, 10, 50, 80],
    ["off_success_rate", "def_success_rate", 88, 20, 44, 70],
    ["off_third_down_pct", "def_third_down_pct", 95, 5, 30, 60],
    ["off_red_zone_td_pct", "def_red_zone_td_pct", 77, 15, 48, 62],
    ["off_explosive_play_rate", "def_explosive_play_rate", 66, 22, 41, 58],
  ];
  for (const [off, def, aOff, bDef, bOff, aDef] of pairs) {
    a[off] = card(aOff);
    a[def] = card(aDef);
    b[off] = card(bOff);
    b[def] = card(bDef);
  }
  const notes = matchupNotes(buildUnitEdges({ season: 2025, metrics: a }, { season: 2025, metrics: b }, "DAL", "PHI"));
  assert.equal(notes.length, NOTE_MAX);
  assert.match(notes[0], /^DAL has a big edge in 3rd down 3rd-down conv %/);
  assert.match(notes[0], /95th/);
});

test("an even matchup is not called an edge", () => {
  const text = renderNote({
    offense: "DAL", defense: "PHI", phase_label: "Rush", metric_label: "EPA / play",
    label: "Even", favored: "even", offense_percentile: 51.2, defense_percentile: 49.4,
  });
  assert.equal(text, "DAL and PHI are even in Rush EPA / play: 51st offense versus 49th defense.");
  assert.equal(text.toLowerCase().includes("edge"), false);
});

test("histogram uses the existing interval and has no market probabilities", () => {
  const hist = marginHistogram({
    expected_margin: 2,
    margin_sd: 10,
    margin_interval_80: [-10.8, 14.8],
    home_score_range_80: [14, 30],
    away_score_range_80: [12, 28],
  });
  assert.equal(hist.bins.length, 16);
  const peak = hist.bins.reduce((best, bin) => (bin.density > best.density ? bin : best));
  const width = hist.bins[0].hi - hist.bins[0].lo;
  assert.ok(Math.abs(peak.mid - 2) <= width + 0.05);
  assert.ok(hist.bins.some((bin) => bin.in_interval_80));
  const blob = JSON.stringify(hist).toLowerCase();
  assert.equal(blob.includes("cover"), false);
  assert.equal(blob.includes("over_prob"), false);
});

test("market lines are opener versus current", () => {
  const lines = assembleMarketLines({
    current_spread: -3.5, current_total: 47, open_spread: -2.5, open_total: 45.5,
    open_at: "2026-11-01T12:00:00+00:00", current_at: "2026-11-20T12:00:00+00:00",
  });
  assert.equal(lines.spread_movement, -1);
  assert.equal(lines.total_movement, 1.5);
  assert.equal("edge" in lines, false);
});

test("early sample badge uses games played", () => {
  const early = buildSample({
    record: { a: { wins: 0, losses: 0, ties: 0 }, b: { wins: 0, losses: 0 }, season: 2025 },
    profile: {
      a: { season: 2025, record: { wins: 1, losses: 1, ties: 0 } },
      b: { season: 2025, record: { wins: 2, losses: 0, ties: 0 } },
    },
  });
  assert.equal(early.a.games, 2);
  assert.equal(early.early, true);
  const full = buildSample({
    profile: {
      a: { season: 2025, record: { wins: 3, losses: 1, ties: 0 } },
      b: { season: 2025, record: { wins: 4, losses: 0, ties: 0 } },
    },
  });
  assert.equal(full.early, false);
});

test("style fingerprint is volume and hides missing chips", () => {
  const style = buildStyle(
    { metrics: {
      pass_rate_neutral: card(73.4, 0.483),
      off_plays_per_game: card(95.3, 64.8824),
      sack_rate: card(80, 0.07),
    } },
    { metrics: {} },
    "DAL",
    "PHI",
  );
  const byId = Object.fromEntries(style.a.items.map((item) => [item.id, item]));
  assert.equal(byId.neutral_pass.display, "48.3%");
  assert.equal(byId.volume.label, "Volume");
  assert.equal(byId.volume.display, "64.9");
  assert.equal(byId.fourth, undefined);
  assert.equal(byId.sack.label, "Sack rate");
  assert.equal(byId.sack.display, "7.0%");
  assert.equal(style.b.items.some((item) => item.id === "fourth" || item.id === "sack"), false);
});

test("pass and rush stay coming soon instead of sharing one defense", () => {
  const profile = {
    season: 2025,
    record: { wins: 8, losses: 8 },
    metrics: {
      off_pass_epa_per_play: card(90, 0.2),
      off_rush_epa_per_play: card(40, 0),
      def_epa_per_play: card(10, 0.1),
      off_epa_per_play: card(70, 0.08),
      off_success_rate: card(60, 0.44),
      def_success_rate: card(40, 0.45),
    },
  };
  const edges = buildUnitEdges(profile, profile, "DAL", "PHI");
  const byId = Object.fromEntries(edges.phases.map((phase) => [phase.id, phase]));
  assert.equal(byId.pass.lanes.length, 0);
  assert.match(byId.pass.coming_soon ?? "", /^Coming soon/);
  assert.equal(byId.rush.lanes.length, 0);
  assert.equal(byId.early.label, "Overall offense");
});

test("a scheduled meeting keeps the game id and kickoff", () => {
  const proj = buildProjection({
    home_team: "DAL",
    away_team: "PHI",
    hypothetical: false,
    week: 12,
    game_id: "2026_12_PHI_DAL",
    gameday: "2026-11-26",
    gametime: "16:30",
    kickoff: "2026-11-26T21:30:00+00:00",
    prediction: {
      predicted_home_score: 24.1,
      predicted_away_score: 21.4,
      home_win_prob: 0.57,
      away_win_prob: 0.43,
    },
  });
  assert.ok(proj);
  assert.equal(proj.hypothetical, false);
  assert.equal(proj.week, 12);
  assert.equal(proj.home_team, "DAL");
  assert.equal(proj.away_team, "PHI");
  assert.equal(proj.game_id, "2026_12_PHI_DAL");
  assert.equal(proj.kickoff, "2026-11-26T21:30:00+00:00");
  assert.equal(
    formatScheduleKickoff({ start_time: proj.kickoff }, "America/New_York"),
    "Thu, Nov 26, 4:30 PM",
  );
  const blob = JSON.stringify(proj).toLowerCase();
  assert.equal(blob.includes("cover"), false);
  assert.equal(blob.includes("over_prob"), false);
  assert.equal(blob.includes("\"edge\""), false);
});

test("profile season label names the current season or the early fallback", () => {
  assert.equal(profileSeasonLabel(2026, "current"), "2026 season");
  assert.equal(
    profileSeasonLabel(2025, "prior_season_fallback"),
    "2025 season (early-season fallback)",
  );
  assert.equal(profileSeasonLabel(null, "current"), null);

  const current = presentH2H({
    team_a: "SEA",
    team_b: "SF",
    profile_season: 2026,
    profile_basis: "current",
    profile: {
      a: { season: 2026, record: { wins: 8, losses: 3 } },
      b: { season: 2026, record: { wins: 6, losses: 5 } },
    },
    record: {
      a: { wins: 8, losses: 3 },
      b: { wins: 6, losses: 5 },
      season: 2026,
    },
  });
  assert.equal(current.profile_season, 2026);
  assert.equal(current.profile_basis, "current");
  assert.equal(current.profile_season_label, "2026 season");
  assert.equal(current.sample.season, 2026);
  assert.equal(current.sample.a.wins, 8);

  const fallback = presentH2H({
    team_a: "SEA",
    team_b: "SF",
    profile_season: 2025,
    profile_basis: "prior_season_fallback",
    profile: {
      a: { season: 2025, record: { wins: 17, losses: 3 } },
      b: { season: 2025, record: { wins: 13, losses: 6 } },
    },
  });
  assert.equal(fallback.profile_season_label, "2025 season (early-season fallback)");
  assert.equal(fallback.sample.season, 2025);
  assert.equal(fallback.unit_edges.profile_season, 2025);
  const blob = `${current.profile_season_label} ${fallback.profile_season_label}`.toLowerCase();
  assert.equal(blob.includes("cover"), false);
  assert.equal(blob.includes("over_prob"), false);
});

test("buildProjection passes through the headline label and starting QB", () => {
  const proj = buildProjection({
    home_team: "SF",
    away_team: "SEA",
    hypothetical: false,
    week: 12,
    game_id: "2026_12_SEA_SF",
    prediction: {
      predicted_home_score: 19.4,
      predicted_away_score: 23.5,
      home_win_prob: 0.392,
      away_win_prob: 0.608,
      model_version: "qb-ridge-v5",
      prediction_basis: "model_only",
      projection_source: "week_predictions",
      computed_at: "2026-11-29T15:04:00+00:00",
      distribution: { expected_margin: -4.2 },
      inputs: {
        v5: { qb: { home_qb_name: "Mac Jones", away_qb_name: "Sam Darnold" } },
      },
    },
  });
  assert.ok(proj);
  assert.equal(proj.model_version, "qb-ridge-v5");
  assert.equal(proj.prediction_basis, "model_only");
  assert.equal(proj.projection_source, "week_predictions");
  assert.equal(proj.computed_at, "2026-11-29T15:04:00+00:00");
  assert.equal(proj.qb?.home_qb_name, "Mac Jones");
  assert.equal(proj.qb?.away_qb_name, "Sam Darnold");
  assert.equal(proj.expected_margin, -4.2);
  assert.equal(
    projectionSourceLabel(proj, formatCentralTimestamp(proj.computed_at)),
    projectionSourceLabel(
      { model_version: "qb-ridge-v5", projection_source: "week_predictions" },
      formatCentralTimestamp("2026-11-29T15:04:00+00:00"),
    ),
  );
  assert.match(projectionSourceLabel(proj, formatCentralTimestamp(proj.computed_at)), /^qb-ridge-v5 · as of /);
  assert.match(projectionSourceLabel(proj, formatCentralTimestamp(proj.computed_at)), /CST|CDT/);
  assert.equal(projectionStarterLabel(proj), "SEA Sam Darnold · SF Mac Jones");
  assert.equal(
    projectionSourceLabel({ hypothetical: true, projection_source: "hypothetical_v4" }, null),
    "Neutral-site estimate (v4)",
  );
  assert.equal(
    projectionSourceLabel({ projection_source: "legacy_fallback", model_version: "epa-elo-ctx-v4" }, "Nov 29"),
    "Fallback model",
  );
});

test("a slate row and an H2H projection share the week headline", () => {
  const prediction = {
    predicted_home_score: 19.4,
    predicted_away_score: 23.5,
    home_win_prob: 0.392,
    away_win_prob: 0.608,
    predicted_total: 42.9,
    model_version: "qb-ridge-v5",
    prediction_basis: "model_only",
    projection_source: "week_predictions",
    computed_at: "2026-11-29T15:04:00+00:00",
    distribution: { expected_margin: -4.2 },
    inputs: { v5: { qb: { home_qb_name: "Mac Jones", away_qb_name: "Sam Darnold" } } },
  };
  const slateRow = {
    id: "2026_12_SEA_SF",
    home_team_id: "SF",
    away_team_id: "SEA",
    home_win_prob: prediction.home_win_prob,
    predicted_total: prediction.predicted_total,
    predicted_home_score: prediction.predicted_home_score,
    predicted_away_score: prediction.predicted_away_score,
    model_version: prediction.model_version,
    prediction_basis: prediction.prediction_basis,
    distribution: prediction.distribution,
  };
  const proj = buildProjection({
    home_team: slateRow.home_team_id,
    away_team: slateRow.away_team_id,
    game_id: slateRow.id,
    week: 12,
    prediction,
  });
  assert.ok(proj);
  assert.equal(proj.expected_margin, slateRow.distribution.expected_margin);
  assert.equal(proj.expected_margin, -4.2);
  assert.equal(proj.home_win_prob, slateRow.home_win_prob);
  assert.equal(proj.home_win_prob, 0.392);
  assert.equal(proj.model_version, slateRow.model_version);
  assert.equal(proj.model_version, "qb-ridge-v5");
  assert.equal(proj.home_score, slateRow.predicted_home_score);
  assert.equal(proj.away_score, slateRow.predicted_away_score);
  assert.equal(slateRow.predicted_total, 42.9);
  assert.equal(Math.round(((proj.home_score ?? 0) + (proj.away_score ?? 0)) * 10) / 10, slateRow.predicted_total);
  assert.equal(proj.qb?.home_qb_name, "Mac Jones");
  const blob = JSON.stringify(proj).toLowerCase();
  assert.equal(blob.includes("cover"), false);
  assert.equal(blob.includes("\"edge\""), false);
});
