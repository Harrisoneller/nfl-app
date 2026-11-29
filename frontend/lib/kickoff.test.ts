import assert from "node:assert/strict";
import { test } from "node:test";

import { easternWallToUtc, formatCentralTimestamp, formatScheduleKickoff } from "./kickoff.ts";

test("1:00 PM ET in November is 12:00 PM Central", () => {
  const label = formatScheduleKickoff(
    { start_time: "2026-11-15T18:00:00Z", gameday: "2026-11-15", gametime: "13:00" },
    "America/Chicago",
  );
  assert.match(label ?? "", /12:00/);
  assert.match(label ?? "", /PM/);
  assert.doesNotMatch(label ?? "", /1:00/);
  assert.doesNotMatch(label ?? "", /6:00/);
});

test("1:00 PM ET in September (EDT) is also 12:00 PM Central", () => {
  const label = formatScheduleKickoff(
    { start_time: "2026-09-13T17:00:00Z" },
    "America/Chicago",
  );
  assert.match(label ?? "", /12:00/);
  assert.match(label ?? "", /PM/);
});

test("a supplied UTC instant is not reinterpreted as Eastern", () => {
  const label = formatScheduleKickoff(
    { start_time: "2026-11-15T13:00:00Z", gameday: "2026-11-15", gametime: "13:00" },
    "America/Chicago",
  );
  assert.match(label ?? "", /7:00/);
  assert.match(label ?? "", /AM/);
});

test("legacy Eastern digits convert once and are not treated as local or UTC", () => {
  const fromWall = formatScheduleKickoff(
    { gameday: "2026-11-15", gametime: "13:00" },
    "America/Chicago",
  );
  const fromInstant = formatScheduleKickoff(
    { start_time: "2026-11-15T18:00:00Z", gametime: "13:00" },
    "America/Chicago",
  );
  assert.equal(fromWall, fromInstant);
  assert.equal(easternWallToUtc("2026-11-15", "13:00"), "2026-11-15T18:00:00.000Z");
  assert.equal(easternWallToUtc("2026-09-13", "13:00"), "2026-09-13T17:00:00.000Z");
});

test("a UTC stamp renders in Central time", () => {
  const label = formatCentralTimestamp("2026-11-29T15:04:00+00:00");
  assert.ok(label);
  assert.match(label, /Nov/);
  assert.match(label, /29/);
  assert.match(label, /9:04/);
  assert.match(label, /AM/);
  assert.match(label, /CST|CDT/);
  assert.equal(formatCentralTimestamp(null), null);
  assert.equal(formatCentralTimestamp("not-a-time"), null);
});
