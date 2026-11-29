import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const api = readFileSync(new URL("./api.ts", import.meta.url), "utf8");
const weekPage = readFileSync(new URL("../app/week/page.tsx", import.meta.url), "utf8");
const weekView = readFileSync(new URL("../components/WeekSlateView.tsx", import.meta.url), "utf8");

test("team and player stats routes are not called", () => {
  // /teams/{id}/stats and /players/{id}/stats 404 in production. Team and
  // player pages read /profile (and the player gamelog) instead.
  assert.equal(/\/teams\/\$\{[^}]+\}\/stats/.test(api), false);
  assert.equal(/\/players\/\$\{[^}]+\}\/stats/.test(api), false);
  assert.equal(api.includes("getTeamStats"), false);
  assert.equal(api.includes("getPlayerStats"), false);
  assert.match(api, /\/teams\/\$\{id\}\/profile/);
  assert.match(api, /\/players\/\$\{id\}\/profile/);
  assert.match(api, /\/players\/\$\{id\}\/gamelog/);
});

test("the week page does not hardcode a week", () => {
  assert.match(weekPage, /weekSlate\(undefined, undefined/);
  assert.match(weekView, /weekKey \?\? "next"/);
  assert.equal(/[?&]week=13/.test(weekPage + weekView), false);
});
