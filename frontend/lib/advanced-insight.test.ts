import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { buildAdvancedInsight } from "./advanced-insight.ts";

const metric = (value: number, percentile = 50) => ({ value, percentile });
const phi = { metrics: {
  off_plays_per_game: metric(57.3, 4.7), off_neutral_sec_per_play: metric(31.6),
  pass_rate_neutral: metric(0.359, 10.9), off_proe: metric(-2.3),
  adj_off_epa_per_play: metric(-0.06), adj_def_epa_per_play: metric(0.031),
  adj_off_pass_epa_per_play: metric(-0.071), adj_def_pass_epa_per_play: metric(0.065),
  adj_off_rush_epa_per_play: metric(-0.066), adj_def_rush_epa_per_play: metric(0.017),
} };
const hou = { metrics: {
  off_plays_per_game: metric(63.3, 70), off_neutral_sec_per_play: metric(31.5),
  pass_rate_neutral: metric(0.525, 95.3), off_proe: metric(4.6),
  adj_off_epa_per_play: metric(-0.002), adj_def_epa_per_play: metric(-0.018),
  adj_off_pass_epa_per_play: metric(0.076), adj_def_pass_epa_per_play: metric(0.025),
  adj_off_rush_epa_per_play: metric(-0.104), adj_def_rush_epa_per_play: metric(0.011),
} };

test("pace is the average of both offenses plays per game", () => {
  const i = buildAdvancedInsight({ teamA: "PHI", teamB: "HOU", profileA: phi, profileB: hou });
  assert.ok(Math.abs((i.pace.expected_plays_per_team ?? 0) - 60.3) < 1e-9);
});

test("each offense is paired with the opponent defense", () => {
  const i = buildAdvancedInsight({ teamA: "PHI", teamB: "HOU", profileA: phi, profileB: hou });
  assert.equal(i.teams[0].opp_adj_def_pass_epa, 0.025);
  assert.equal(i.teams[1].opp_adj_def_pass_epa, 0.065);
  assert.equal(i.teams[0].neutral_pass_rate, 0.359);
});

test("game script is signed from each team side of the headline margin", () => {
  const projection = { home_team: "PHI", away_team: "HOU", expected_margin: -6 };
  const i = buildAdvancedInsight({ teamA: "HOU", teamB: "PHI", profileA: hou, profileB: phi, projection });
  assert.equal(i.teams[0].expected_margin, 6);
  assert.equal(i.teams[1].expected_margin, -6);
  assert.match(i.teams[0].script ?? "", /leading/);
  assert.match(i.teams[1].script ?? "", /trailing/);
});

test("missing profile metrics stay null instead of invented", () => {
  const i = buildAdvancedInsight({ teamA: "A", teamB: "B", profileA: null, profileB: {} });
  assert.equal(i.pace.expected_plays_per_team, null);
  assert.equal(i.teams[0].script, null);
  assert.deepEqual(i.advantages, []);
});

test("advantages reuse matchup notes, capped at five", () => {
  const notes = ["1", "2", "3", "4", "5", "6"];
  const i = buildAdvancedInsight({ teamA: "PHI", teamB: "HOU", profileA: phi, profileB: hou, matchupNotes: notes });
  assert.deepEqual(i.advantages, ["1", "2", "3", "4", "5"]);
});

test("insight reads no betting-line fields", () => {
  const src = readFileSync(new URL("./advanced-insight.ts", import.meta.url), "utf8");
  assert.doesNotMatch(src, /market|spread_line|cover|odds/i);
});
