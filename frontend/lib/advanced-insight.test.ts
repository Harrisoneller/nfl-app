import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { buildAdvancedInsight, insightAdvantages } from "./advanced-insight.ts";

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

const phiHouEdges = {"phases": [{"id": "pass", "label": "Pass", "lanes": [{"id": "epa", "metric_label": "EPA / play", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 23.4, "defense_percentile": 51.6, "gap": -28.2, "label": "Big edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 57.8, "defense_percentile": 35.9, "gap": 21.9, "label": "Even", "favored": "even"}}, {"id": "success", "metric_label": "Success rate", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 1.6, "defense_percentile": 92.2, "gap": -90.6, "label": "Big edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 54.7, "defense_percentile": 51.6, "gap": 3.1, "label": "Even", "favored": "even"}}]}, {"id": "rush", "label": "Rush", "lanes": [{"id": "epa", "metric_label": "EPA / play", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 20.3, "defense_percentile": 39.1, "gap": -18.8, "label": "Edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 1.6, "defense_percentile": 35.9, "gap": -34.3, "label": "Big edge", "favored": "defense"}}, {"id": "success", "metric_label": "Success rate", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 7.8, "defense_percentile": 42.2, "gap": -34.4, "label": "Big edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 4.7, "defense_percentile": 48.4, "gap": -43.7, "label": "Big edge", "favored": "defense"}}]}, {"id": "early", "label": "Early downs", "lanes": [{"id": "epa", "metric_label": "EPA / play", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 7.8, "defense_percentile": 45.3, "gap": -37.5, "label": "Big edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 57.8, "defense_percentile": 70.3, "gap": -12.5, "label": "Even", "favored": "even"}}, {"id": "success", "metric_label": "Success rate", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 4.7, "defense_percentile": 85.9, "gap": -81.2, "label": "Big edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 29.7, "defense_percentile": 60.9, "gap": -31.2, "label": "Big edge", "favored": "defense"}}]}, {"id": "late", "label": "3rd down", "lanes": [{"id": "conv", "metric_label": "3rd-down conv %", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 10.9, "defense_percentile": 54.7, "gap": -43.8, "label": "Big edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 57.8, "defense_percentile": 42.2, "gap": 15.6, "label": "Edge", "favored": "offense"}}]}, {"id": "redzone", "label": "Red zone", "lanes": [{"id": "td", "metric_label": "TD rate per trip", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 60.9, "defense_percentile": 75.0, "gap": -14.1, "label": "Edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 23.4, "defense_percentile": 57.8, "gap": -34.4, "label": "Big edge", "favored": "defense"}}]}, {"id": "explosive", "label": "Explosives", "lanes": [{"id": "rate", "metric_label": "Explosive rate", "a": {"offense": "PHI", "defense": "HOU", "offense_percentile": 4.7, "defense_percentile": 54.7, "gap": -50.0, "label": "Big edge", "favored": "defense"}, "b": {"offense": "HOU", "defense": "PHI", "offense_percentile": 48.4, "defense_percentile": 39.1, "gap": 9.3, "label": "Even", "favored": "even"}}]}]};

test("PHI/HOU advantages read as plain football sentences", () => {
  const i = buildAdvancedInsight({ teamA: "PHI", teamB: "HOU", profileA: phi, profileB: hou, unitEdges: phiHouEdges });
  assert.deepEqual(i.advantages, [
    "HOU's defense has a big advantage in passing success rate against PHI's offense: HOU's defense is in the 92nd percentile and PHI's offense is in the 2nd percentile.",
    "HOU's defense has a big advantage in early-down success rate against PHI's offense: HOU's defense is in the 86th percentile and PHI's offense is in the 5th percentile.",
    "HOU's defense has a big advantage in explosive-play rate against PHI's offense: HOU's defense is in the 55th percentile and PHI's offense is in the 5th percentile.",
    "HOU's defense has a big advantage in third-down conversion rate against PHI's offense: HOU's defense is in the 55th percentile and PHI's offense is in the 11th percentile.",
    "PHI's defense has a big advantage in rushing success rate against HOU's offense: PHI's defense is in the 48th percentile and HOU's offense is in the 5th percentile.",
  ]);
});

test("cleaned advantages avoid edge wording and duplicated labels", () => {
  const text = insightAdvantages(phiHouEdges, 50).join(" ");
  assert.doesNotMatch(text, /edge/i);
  assert.doesNotMatch(text, /Pass Success|Early downs|Explosives Explosive|3rd-down conv|Rush Success/);
  assert.match(text, /third-down conversion rate/);
});

test("an offense advantage names the offense, and a smaller gap says advantage", () => {
  const edges = { phases: [{ id: "late", label: "3rd down", lanes: [{ id: "conv", metric_label: "3rd-down conv %",
    a: { offense: "HOU", defense: "PHI", offense_percentile: 57.8, defense_percentile: 42.2, gap: 15.6, label: "Edge", favored: "offense" },
    b: { offense: "PHI", defense: "HOU", offense_percentile: 50, defense_percentile: 50, gap: 0, label: "Even", favored: "even" } }] }] };
  assert.deepEqual(insightAdvantages(edges), [
    "HOU's offense has an advantage in third-down conversion rate against PHI's defense: HOU's offense is in the 58th percentile and PHI's defense is in the 42nd percentile.",
    "Neither side has a clear advantage in third-down conversion rate when PHI has the ball: HOU's defense is in the 50th percentile and PHI's offense is in the 50th percentile.",
  ]);
});

test("no unit edges means no advantages", () => {
  const i = buildAdvancedInsight({ teamA: "PHI", teamB: "HOU", profileA: phi, profileB: hou });
  assert.deepEqual(i.advantages, []);
});

test("insight reads no betting-line fields", () => {
  const src = readFileSync(new URL("./advanced-insight.ts", import.meta.url), "utf8");
  assert.doesNotMatch(src, /market|spread_line|cover|odds/i);
});
