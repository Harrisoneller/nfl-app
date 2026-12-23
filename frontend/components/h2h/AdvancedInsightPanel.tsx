import type { AdvancedInsight } from "@/lib/advanced-insight";

const f1 = (v: number | null) => (v == null ? "—" : v.toFixed(1));
const f3 = (v: number | null) => (v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(3));
const fp = (v: number | null) => (v == null ? "—" : (v * 100).toFixed(1) + "%");
const pts = (v: number | null) => (v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(1) + " pts");
function ord(v: number | null): string {
  if (v == null) return "";
  const n = Math.round(v);
  const t = n % 100;
  const suffix = t >= 11 && t <= 13 ? "th" : n % 10 === 1 ? "st" : n % 10 === 2 ? "nd" : n % 10 === 3 ? "rd" : "th";
  return " (" + n + suffix + ")";
}

function Row({ label, a, b }: { label: string; a: string; b: string }) {
  return (
    <tr className="border-t border-white/5">
      <td className="py-1 pr-2 text-muted">{label}</td>
      <td className="py-1 px-2 text-right tabular-nums">{a}</td>
      <td className="py-1 pl-2 text-right tabular-nums">{b}</td>
    </tr>
  );
}

export function AdvancedInsightPanel({ insight, colorA, colorB }: { insight: AdvancedInsight; colorA: string; colorB: string }) {
  const [a, b] = insight.teams;
  return (
    <section className="panel p-4 md:p-5 space-y-3" aria-label="Why the model sees it this way">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="font-semibold">Why the model sees it this way</h2>
        <span className="text-[11px] text-muted">Advanced insight · descriptive, no betting lines</span>
      </div>
      <p className="text-sm">
        <span className="text-muted">Expected pace: </span>
        <span className="tabular-nums font-medium">{f1(insight.pace.expected_plays_per_team)}</span>
        <span className="text-muted"> plays per team</span>
        <span className="text-muted">
          {" · neutral seconds per play "}{a.team} {f1(insight.pace.a_sec_per_play)}, {b.team} {f1(insight.pace.b_sec_per_play)}
        </span>
      </p>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-xs">
              <th className="text-left font-normal text-muted"></th>
              <th className="text-right px-2" style={{ color: colorA }}>{a.team} offense</th>
              <th className="text-right pl-2" style={{ color: colorB }}>{b.team} offense</th>
            </tr>
          </thead>
          <tbody>
            <Row label="Plays per game" a={f1(a.plays_per_game) + ord(a.plays_percentile)} b={f1(b.plays_per_game) + ord(b.plays_percentile)} />
            <Row label="Neutral pass rate" a={fp(a.neutral_pass_rate) + ord(a.pass_rate_percentile)} b={fp(b.neutral_pass_rate) + ord(b.pass_rate_percentile)} />
            <Row label="Pass rate over expected" a={pts(a.proe)} b={pts(b.proe)} />
            <Row label="Game script" a={a.script ?? "—"} b={b.script ?? "—"} />
            <Row label="Adj. offense EPA/play vs opp. adj. defense" a={f3(a.adj_off_epa) + " vs " + f3(a.opp_adj_def_epa)} b={f3(b.adj_off_epa) + " vs " + f3(b.opp_adj_def_epa)} />
            <Row label="Pass: adj. offense vs opp. defense" a={f3(a.adj_off_pass_epa) + " vs " + f3(a.opp_adj_def_pass_epa)} b={f3(b.adj_off_pass_epa) + " vs " + f3(b.opp_adj_def_pass_epa)} />
            <Row label="Rush: adj. offense vs opp. defense" a={f3(a.adj_off_rush_epa) + " vs " + f3(a.opp_adj_def_rush_epa)} b={f3(b.adj_off_rush_epa) + " vs " + f3(b.opp_adj_def_rush_epa)} />
          </tbody>
        </table>
      </div>
      {insight.advantages.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold">Matchup advantages</h3>
          <ol className="mt-1 space-y-1 text-sm list-decimal pl-4">
            {insight.advantages.map((note) => <li key={note}>{note}</li>)}
          </ol>
        </div>
      )}
      <details className="text-[11px] text-muted">
        <summary className="cursor-pointer">How these are computed</summary>
        <ul className="mt-1 list-disc pl-4 space-y-0.5">
          {insight.notes.map((n) => <li key={n}>{n}</li>)}
        </ul>
      </details>
    </section>
  );
}
