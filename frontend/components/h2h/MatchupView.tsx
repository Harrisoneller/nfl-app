"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";
import { H2HMatchup, Team } from "@/lib/api";
import { TeamLogo } from "@/components/TeamLogo";
import { AdvancedInsightPanel } from "@/components/h2h/AdvancedInsightPanel";
import { buildAdvancedInsight } from "@/lib/advanced-insight";
import { EloBadge } from "@/components/predictions/EloBadge";
import { WinProbBar } from "@/components/predictions/WinProbBar";
import { TrendSeries } from "@/components/charts/MultiTrendLine";
import { teamMetricFmt, teamMetricLabel } from "@/lib/metrics";
import { formatHomeSpread } from "@/lib/headline";
import { formatCentralTimestamp, formatScheduleKickoff } from "@/lib/kickoff";
import { pairColors } from "@/lib/team-colors";
import {
  SideMatchup,
  StyleItem,
  presentH2H,
  ordinal,
  projectionSourceLabel,
  projectionStarterLabel,
} from "@/lib/h2h-edges";

const MultiTrendLine = dynamic(
  () => import("@/components/charts/MultiTrendLine").then((m) => m.MultiTrendLine),
  { loading: () => <p className="text-xs text-muted">Loading trend chart…</p> },
);

export function MatchupView({
  data,
  teamA,
  teamB,
}: {
  data: H2HMatchup;
  teamA?: Team | null;
  teamB?: Team | null;
}) {
  const view = useMemo(() => presentH2H(data), [data]);
  const colors = pairColors(data.team_a, data.team_b);
  const colorA = onDark(colors.away);
  const colorB = onDark(colors.home);
  const [extrasOpen, setExtrasOpen] = useState(false);
  const [loadedAt, setLoadedAt] = useState<string | null>(null);

  useEffect(() => {
    setLoadedAt(new Date().toISOString().slice(0, 16) + "Z");
    const mq = window.matchMedia("(min-width: 768px)");
    setExtrasOpen(mq.matches);
  }, [data.team_a, data.team_b]);

  const asOf = formatStamp(view.as_of ?? loadedAt);

  return (
    <div className="space-y-4">
      <header
        className="panel p-4 md:p-5"
        style={{
          background: `linear-gradient(105deg, ${colorA}33, transparent 46%, transparent 54%, ${colorB}33)`,
        }}
      >
        <div className="flex flex-wrap items-center gap-2 text-[11px] uppercase tracking-wider text-muted mb-3">
          <span>Head-to-head · {data.season}</span>
          {view.profile_season_label && (
            <span>{view.profile_season_label}</span>
          )}
          {view.sample.early && (
            <span className="rounded-full border border-amber-400/50 px-2 py-0.5 text-amber-300 normal-case tracking-normal">
              Early sample · under {view.sample.early_below} games
            </span>
          )}
        </div>
        <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3">
          <TeamCorner team={teamA} id={data.team_a} record={view.sample.a} elo={data.elo.a} grade={data.grade.a} color={colorA} />
          <div className="text-center text-sm font-semibold text-muted">vs</div>
          <TeamCorner team={teamB} id={data.team_b} record={view.sample.b} elo={data.elo.b} grade={data.grade.b} color={colorB} align="right" />
        </div>
        {asOf && (
          <p className="mt-3 text-[11px] text-muted">As of {asOf}</p>
        )}
      </header>

      <section className="panel p-4 md:p-5 space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-baseline gap-2">
              <h2 className="font-semibold">Unit edges</h2>
              {view.profile_season_label && (
                <span className="text-[11px] text-muted">{view.profile_season_label}</span>
              )}
            </div>
            <p className="text-[11px] text-muted mt-1 max-w-xl">
              Each bar is that team&apos;s offense against the other team&apos;s defense.
              Bar length is the offense percentile. The tick is the defense percentile.
              Both are versus the league.               Big edge is a gap of {view.unit_edges.thresholds.big_at} or more,
              Edge is {view.unit_edges.thresholds.even_below} to {view.unit_edges.thresholds.big_at},
              and Even is under {view.unit_edges.thresholds.even_below}.
              An EPA edge also needs at least {view.unit_edges.thresholds.epa_min} EPA/play between the units.
              Until both teams have {view.unit_edges.thresholds.early_games} games, the strongest label is Edge.
            </p>
          </div>
        </div>
        {view.unit_edges.phases.map((phase) => (
          <div key={phase.id} className="space-y-2">
            <h3 className="text-sm font-semibold">{phase.label}</h3>
            {phase.coming_soon && (
              <p className="text-sm text-muted">{phase.coming_soon}</p>
            )}
            {phase.lanes.length === 0 && phase.missing.length > 0 && (
              <p className="text-[11px] text-muted">{phase.missing.join(" ")}</p>
            )}
            {phase.lanes.map((lane) => (
              <div key={lane.id} className="space-y-2">
                <div className="grid grid-cols-1 md:grid-cols-[1fr_8.5rem_1fr] gap-3 items-start">
                  <UnitBar side={lane.a} align="left" fill={colorA} tick={colorB} />
                  <div className="md:text-center">
                    <div className="text-[11px] font-medium inline-flex items-center gap-1">
                      {lane.metric_label}
                      <Tip text={lane.tooltip} />
                    </div>
                    {lane.substitute && (
                      <div className="text-[10px] uppercase tracking-wide text-amber-300/90">Substitute</div>
                    )}
                  </div>
                  <UnitBar side={lane.b} align="right" fill={colorB} tick={colorA} />
                </div>
                {lane.substitute && lane.substitute_note && (
                  <p className="text-[11px] text-muted">{lane.substitute_note}</p>
                )}
              </div>
            ))}
            {phase.lanes.length > 0 && phase.missing.length > 0 && (
              <p className="text-[11px] text-muted">{phase.missing.join(" ")}</p>
            )}
          </div>
        ))}
      </section>

      <section className="panel p-4 md:p-5">
        <h2 className="font-semibold mb-2">Matchup notes</h2>
        {view.matchup_notes.length === 0 ? (
          <p className="text-sm text-muted">No percentile gaps are available for this pair yet.</p>
        ) : (
          <ol className="space-y-2 text-sm list-decimal pl-4">
            {view.matchup_notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ol>
        )}
      </section>

      <ProjectionStrip view={view} colorA={colorA} colorB={colorB} />

      <AdvancedInsightPanel
        insight={buildAdvancedInsight({
          teamA: data.team_a,
          teamB: data.team_b,
          profileA: data.profile?.a,
          profileB: data.profile?.b,
          projection: view.projection,
          matchupNotes: view.matchup_notes,
        })}
        colorA={colorA}
        colorB={colorB}
      />

      <details
        className="panel p-4 md:p-5"
        open={extrasOpen}
        onToggle={(event) => setExtrasOpen(event.currentTarget.open)}
      >
        <summary className="cursor-pointer text-sm font-semibold">
          Line, style, history
          <span className="ml-2 text-[11px] font-normal text-muted">Posted lines and the rest of the profile</span>
        </summary>
        <div className="mt-4 space-y-5">
          <MarketLinesBlock
            lines={view.market_lines}
            home={view.projection?.home_team ?? data.team_a}
            away={view.projection?.away_team ?? data.team_b}
          />
          <StyleBlock style={view.style} colorA={colorA} colorB={colorB} />
          <HistoryBlock data={data} />
          <SameSideTable data={data} />
          <ModelFactors data={data} />
          <EloBlock data={data} colorA={colorA} colorB={colorB} />
        </div>
      </details>
    </div>
  );
}

function TeamCorner({
  team, id, record, elo, grade, color, align = "left",
}: {
  team?: Team | null;
  id: string;
  record: { wins: number | null; losses: number | null; ties: number | null; games: number | null };
  elo: number;
  grade: string;
  color: string;
  align?: "left" | "right";
}) {
  const name = team?.full_name ?? id;
  const recordText = record.wins == null
    ? null
    : `${record.wins}-${record.losses ?? 0}${record.ties ? `-${record.ties}` : ""}`;
  return (
    <div className={`flex items-center gap-3 min-w-0 ${align === "right" ? "flex-row-reverse text-right" : ""}`}>
      <TeamLogo teamId={id} size={56} />
      <div className="min-w-0">
        <Link href={`/teams/${id}`} className="font-bold hover:underline block truncate" style={{ color }}>
          {name}
        </Link>
        <div className="text-xs text-muted">{team ? `${team.conference} ${team.division}` : id}</div>
        {recordText && (
          <div className="text-sm tabular-nums">
            {recordText}
            {record.games != null && <span className="text-[11px] text-muted"> · {record.games} games</span>}
          </div>
        )}
        <div className={`mt-1 inline-flex ${align === "right" ? "justify-end" : ""}`}>
          <EloBadge rating={elo} grade={grade} size="sm" />
        </div>
      </div>
    </div>
  );
}

function UnitBar({
  side, align, fill, tick,
}: {
  side: SideMatchup;
  align: "left" | "right";
  fill: string;
  tick: string;
}) {
  const origin = align === "left" ? "left" : "right";
  const labelColor = side.favored === "even" ? undefined : side.favored === "offense" ? fill : tick;
  return (
    <div
      aria-label={`${side.offense} offense ${ordinal(side.offense_percentile)} versus ${side.defense} defense ${ordinal(side.defense_percentile)}, ${side.label}`}
    >
      <div className={`flex justify-between gap-2 text-[10px] text-muted mb-1 ${align === "right" ? "flex-row-reverse" : ""}`}>
        <span style={{ color: fill }}>{side.offense} offense · {ordinal(side.offense_percentile)}</span>
        <span style={{ color: tick }}>{side.defense} defense · {ordinal(side.defense_percentile)}</span>
      </div>
      <div className="relative h-2.5 rounded-full bg-bg border divider">
        <div
          className="absolute inset-y-0 rounded-full"
          style={{ [origin]: 0, width: `${clamp(side.offense_percentile)}%`, background: fill }}
        />
        <div
          className="absolute w-0.5"
          style={{ [origin]: `${clamp(side.defense_percentile)}%`, top: -3, bottom: -3, background: tick }}
          title={`${side.defense} defense ${ordinal(side.defense_percentile)}`}
        />
      </div>
      <div className={`mt-1 text-[11px] font-semibold ${align === "right" ? "text-right" : ""}`} style={{ color: labelColor }}>
        {side.label}{side.favored_team ? ` · ${side.favored_team}` : ""}
      </div>
    </div>
  );
}

function ProjectionStrip({
  view, colorA, colorB,
}: {
  view: ReturnType<typeof presentH2H>;
  colorA: string;
  colorB: string;
}) {
  const proj = view.projection;
  if (!proj || proj.home_score == null || proj.away_score == null || proj.home_win_prob == null || proj.away_win_prob == null) {
    return (
      <section className="panel p-4">
        <h2 className="font-semibold">Projection</h2>
        <p className="text-sm text-muted mt-2">No model score is available for this pair.</p>
      </section>
    );
  }
  const hist = proj.histogram;
  const maxDensity = Math.max(...hist.bins.map((bin) => bin.density), 0.0001);
  const home = proj.home_team ?? "";
  const away = proj.away_team ?? "";
  const homeColor = home === view.unit_edges.team_a ? colorA : colorB;
  const awayColor = away === view.unit_edges.team_a ? colorA : colorB;
  const range = (pair: number[] | null | undefined) =>
    pair && pair.length === 2 ? `${pair[0].toFixed(0)}–${pair[1].toFixed(0)}` : "—";
  const kickoff = proj.hypothetical
    ? null
    : formatScheduleKickoff({
        start_time: proj.kickoff,
        gameday: proj.gameday,
        gametime: proj.gametime,
      });
  const sourceLabel = projectionSourceLabel(proj, formatCentralTimestamp(proj.computed_at));
  const starters = projectionStarterLabel(proj);
  const contextBits = [
    proj.hypothetical ? null : proj.week ? `Week ${proj.week}` : null,
    kickoff,
    proj.game_script,
  ].filter((bit): bit is string => Boolean(bit));
  return (
    <section className="panel p-4 md:p-5 space-y-4">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-semibold">Projection</h2>
        <span className="text-right text-[11px] text-muted leading-snug">
          {contextBits.length > 0 && <span className="block">{contextBits.join(" · ")}</span>}
          <span className="block">{sourceLabel}</span>
          {starters && <span className="block">{starters}</span>}
        </span>
      </div>
      <div className="flex items-end justify-between gap-4">
        <ScoreBlock team={away} score={proj.away_score} color={awayColor} />
        <div className="text-center text-xs text-muted pb-2">
          {proj.expected_margin != null && (
            <div>{home} margin {proj.expected_margin > 0 ? "+" : ""}{Number(proj.expected_margin).toFixed(1)}</div>
          )}
        </div>
        <ScoreBlock team={home} score={proj.home_score} color={homeColor} align="right" />
      </div>
      <WinProbBar
        awayTeam={away}
        awayProb={proj.away_win_prob}
        homeTeam={home}
        homeProb={proj.home_win_prob}
        awayColor={awayColor}
        homeColor={homeColor}
      />
      {hist.bins.length > 0 && (
        <div>
          <div className="text-[11px] text-muted mb-1">
            Margin distribution. Shaded bars sit inside the 80% interval.
          </div>
          <div className="flex items-end gap-px h-16" aria-hidden>
            {hist.bins.map((bin) => (
              <div
                key={bin.mid}
                className="flex-1 rounded-sm"
                title={`${bin.lo.toFixed(1)} to ${bin.hi.toFixed(1)}`}
                style={{
                  height: `${Math.max(8, (bin.density / maxDensity) * 100)}%`,
                  background: bin.in_interval_80 ? homeColor : "rgba(148,163,184,0.35)",
                }}
              />
            ))}
          </div>
          <div className="flex justify-between text-[10px] text-muted mt-1">
            <span>{hist.bins[0].lo.toFixed(0)}</span>
            <span>home margin</span>
            <span>{hist.bins[hist.bins.length - 1].hi.toFixed(0)}</span>
          </div>
        </div>
      )}
      <p className="text-[11px] text-muted">
        80% score range: {away} {range(hist.away_score_range_80)}, {home} {range(hist.home_score_range_80)}.
      </p>
      {proj.hypothetical && (
        <p className="text-[11px] text-muted">
          These teams are not scheduled this season. The score is a neutral-site model run.
        </p>
      )}
      {proj.played && proj.final_home_score != null && (
        <p className="text-xs text-muted">
          Final: {away} {proj.final_away_score} – {home} {proj.final_home_score}
        </p>
      )}
    </section>
  );
}

function ScoreBlock({ team, score, color, align = "left" }: { team: string; score: number; color: string; align?: "left" | "right" }) {
  return (
    <div className={align === "right" ? "text-right" : ""}>
      <div className="text-xs text-muted">{team}</div>
      <div className="text-3xl font-bold tabular-nums" style={{ color }}>{score.toFixed(1)}</div>
    </div>
  );
}

function MarketLinesBlock({
  lines, home, away,
}: {
  lines: ReturnType<typeof presentH2H>["market_lines"];
  home: string;
  away: string;
}) {
  const hasCurrent = lines.current_spread != null || lines.current_total != null;
  return (
    <div>
      <h3 className="text-sm font-semibold">Posted line</h3>
      <p className="text-[11px] text-muted mb-2">Opener and current number. Context only.</p>
      {!hasCurrent ? (
        <p className="text-sm text-muted">No posted spread or total for this meeting.</p>
      ) : (
        <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
          <div>
            <dt className="text-[10px] uppercase tracking-wide text-muted">Spread</dt>
            <dd className="tabular-nums">
              {lines.open_spread == null ? "Opener not stored" : formatHomeSpread(lines.open_spread, home, away)}
              <span className="text-muted"> → </span>
              {formatHomeSpread(lines.current_spread, home, away)}
            </dd>
          </div>
          <div>
            <dt className="text-[10px] uppercase tracking-wide text-muted">Total</dt>
            <dd className="tabular-nums">
              {lines.open_total == null ? "Opener not stored" : lines.open_total.toFixed(1)}
              <span className="text-muted"> → </span>
              {lines.current_total == null ? "—" : lines.current_total.toFixed(1)}
            </dd>
          </div>
        </dl>
      )}
      {lines.as_of && <p className="text-[11px] text-muted mt-2">Line as of {lines.as_of}</p>}
    </div>
  );
}

function StyleBlock({
  style, colorA, colorB,
}: {
  style: ReturnType<typeof presentH2H>["style"];
  colorA: string;
  colorB: string;
}) {
  return (
    <div>
      <h3 className="text-sm font-semibold mb-2">Style fingerprint</h3>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <StyleColumn team={style.a} color={colorA} />
        <StyleColumn team={style.b} color={colorB} />
      </div>
    </div>
  );
}

function StyleColumn({ team, color }: { team: { team: string; items: StyleItem[] }; color: string }) {
  return (
    <div>
      <div className="text-xs font-semibold mb-2" style={{ color }}>{team.team}</div>
      <ul className="space-y-2">
        {team.items.map((item) => (
          <li key={item.id} className="text-sm">
            <div className="flex items-baseline justify-between gap-2">
              <span className="text-muted inline-flex items-center gap-1">
                {item.label}
                <Tip text={item.note ? `${item.tooltip} ${item.note}` : item.tooltip} />
              </span>
              <span className="tabular-nums font-medium">
                {item.display}
                {item.percentile != null && (
                  <span className="text-[10px] text-muted ml-1">{ordinal(item.percentile)}</span>
                )}
              </span>
            </div>
            {item.substitute && item.note && (
              <p className="text-[10px] text-muted">{item.note}</p>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function HistoryBlock({ data }: { data: H2HMatchup }) {
  if (!data.history?.games?.length) {
    return (
      <div>
        <h3 className="text-sm font-semibold">Recent meetings</h3>
        <p className="text-sm text-muted mt-1">No completed games between these teams in the last 8 seasons.</p>
      </div>
    );
  }
  return (
    <div>
      <h3 className="text-sm font-semibold">
        Recent meetings
        <span className="ml-2 text-xs font-normal text-muted tabular-nums">
          {data.team_a} {data.history.a_wins}-{data.history.b_wins} {data.team_b}
        </span>
      </h3>
      <ul className="mt-2 text-sm divide-y divider">
        {data.history.games.map((game, i) => (
          <li key={`${game.season}-${game.week}-${i}`} className="py-1.5 flex items-center justify-between gap-3">
            <span className="text-muted text-xs w-16">{game.season} Wk {game.week ?? "?"}</span>
            <span className="flex-1 tabular-nums">
              {game.away_team} {game.away_score}
              <span className="text-muted mx-1">@</span>
              {game.home_team} {game.home_score}
            </span>
            <span className="text-xs text-muted tabular-nums">
              {game.spread_line != null ? `Close ${game.spread_line > 0 ? "+" : ""}${game.spread_line.toFixed(1)}` : ""}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function SameSideTable({ data }: { data: H2HMatchup }) {
  const rows = [...(data.profile?.deltas ?? [])]
    .filter((row) => row.a_value != null && row.b_value != null)
    .sort((x, y) => y.delta - x.delta)
    .slice(0, 12);
  if (rows.length === 0) return null;
  return (
    <div>
      <h3 className="text-sm font-semibold mb-2">Same-side rates</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-muted">
            <tr>
              <th className="py-1 pr-3">Metric</th>
              <th className="pr-3 text-right">{data.team_a}</th>
              <th className="pr-3 text-center w-10">Ahead</th>
              <th className="text-right">{data.team_b}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.metric} className="border-t divider">
                <td className="py-1.5 pr-3">{teamMetricLabel(row.metric)}</td>
                <td className="pr-3 text-right tabular-nums">
                  {teamMetricFmt(row.metric, row.a_value)}
                  {row.a_percentile != null && <span className="text-[10px] text-muted ml-1">({row.a_percentile.toFixed(0)})</span>}
                </td>
                <td className="pr-3 text-center text-xs text-muted">{row.winner === "a" ? "←" : row.winner === "b" ? "→" : "="}</td>
                <td className="text-right tabular-nums">
                  {teamMetricFmt(row.metric, row.b_value)}
                  {row.b_percentile != null && <span className="text-[10px] text-muted ml-1">({row.b_percentile.toFixed(0)})</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function ModelFactors({ data }: { data: H2HMatchup }) {
  const explain = data.predicted_matchup?.prediction?.explainability;
  const rows = (explain?.top_contributors ?? []).filter(
    (row) => row.direction === "home" || row.direction === "away",
  );
  if (!explain?.summary && rows.length === 0) return null;
  const home = data.predicted_matchup?.home_team;
  const away = data.predicted_matchup?.away_team;
  return (
    <div>
      <h3 className="text-sm font-semibold">Model factors</h3>
      {explain?.summary && <p className="text-[11px] text-muted mt-1">{explain.summary}</p>}
      <ul className="mt-2 space-y-1 text-sm">
        {rows.slice(0, 4).map((row) => (
          <li key={row.feature} className="flex justify-between gap-3">
            <span className="text-muted">{row.label}</span>
            <span className="tabular-nums">
              {row.direction === "home" ? home : away}
              {row.points != null ? ` ${row.points > 0 ? "+" : ""}${row.points.toFixed(1)}` : ""}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function EloBlock({ data, colorA, colorB }: { data: H2HMatchup; colorA: string; colorB: string }) {
  const series: TrendSeries[] = [
    { name: data.team_a, color: colorA, points: (data.elo_history?.a ?? []).map((p) => ({ season: p.season * 100 + p.week, value: p.rating })) },
    { name: data.team_b, color: colorB, points: (data.elo_history?.b ?? []).map((p) => ({ season: p.season * 100 + p.week, value: p.rating })) },
  ];
  if (series.every((s) => s.points.length === 0)) return null;
  return (
    <div>
      <h3 className="text-sm font-semibold mb-2">Elo trajectories</h3>
      <MultiTrendLine series={series} yLabel="Elo rating" />
    </div>
  );
}

function Tip({ text }: { text: string }) {
  return (
    <button
      type="button"
      className="inline-flex h-4 w-4 items-center justify-center rounded-full border divider text-[10px] text-muted"
      title={text}
      aria-label={text}
    >
      ?
    </button>
  );
}

function formatStamp(value: string | null): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  });
}

function clamp(n: number): number {
  return Math.max(0, Math.min(100, n));
}

function onDark(hex: string): string {
  const raw = hex.replace("#", "");
  if (raw.length !== 6) return hex;
  const n = parseInt(raw, 16);
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  const lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  if (lum > 0.22) return hex;
  const mix = (c: number) => Math.round(c + (255 - c) * 0.55);
  return `rgb(${mix(r)}, ${mix(g)}, ${mix(b)})`;
}
