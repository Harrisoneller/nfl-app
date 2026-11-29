"use client";
import { useMemo } from "react";
import useSWR from "swr";
import { useRouter } from "next/navigation";
import { api, Team } from "@/lib/api";
import { Card } from "@/components/Card";
import { TeamLogo } from "@/components/TeamLogo";
import { MatchupView } from "@/components/h2h/MatchupView";

export default function H2HPage({ params }: { params: { a: string; b: string } }) {
  const router = useRouter();
  const a = params.a.toUpperCase();
  const b = params.b.toUpperCase();

  const { data: allTeams } = useSWR(["teams-list"], () => api.listTeams());
  const { data: teamA } = useSWR(["team", a], () => api.getTeam(a));
  const { data: teamB } = useSWR(["team", b], () => api.getTeam(b));
  const { data, isLoading, error } = useSWR(
    ["h2h", a, b],
    () => api.h2h(a, b),
    { revalidateOnFocus: false, dedupingInterval: 30_000 },
  );
  useSWR(
    a !== b ? ["h2h-prefetch-swap", b, a] : null,
    () => api.h2h(b, a),
    { revalidateOnFocus: false, dedupingInterval: 60_000 },
  );

  const swap = () => router.push(`/h2h/${b}/${a}`);
  const setA = (id: string) => id !== b && router.push(`/h2h/${id}/${b}`);
  const setB = (id: string) => id !== a && router.push(`/h2h/${a}/${id}`);

  return (
    <div className="space-y-4">
      <TeamSwitchBar teams={allTeams ?? []} a={a} b={b} setA={setA} setB={setB} onSwap={swap} />
      {(isLoading || !data) ? (
        <Card><p className="text-sm text-muted">Composing matchup view…</p></Card>
      ) : (error || data.error) ? (
        <Card><p className="text-sm text-red-400">{String(error || data.error)}</p></Card>
      ) : (
        <MatchupView data={data} teamA={teamA} teamB={teamB} />
      )}
    </div>
  );
}

function TeamSwitchBar({
  teams, a, b, setA, setB, onSwap,
}: {
  teams: Team[];
  a: string;
  b: string;
  setA: (id: string) => void;
  setB: (id: string) => void;
  onSwap: () => void;
}) {
  return (
    <div className="panel p-3 flex flex-wrap items-center gap-3">
      <span className="text-[11px] uppercase tracking-wider text-muted">Matchup</span>
      <TeamSelect teams={teams} value={a} exclude={b} onChange={setA} />
      <button
        onClick={onSwap}
        className="text-xs text-muted hover:text-text border divider rounded px-2 py-1"
        title="Swap teams"
      >
        ⇄
      </button>
      <TeamSelect teams={teams} value={b} exclude={a} onChange={setB} />
    </div>
  );
}

function TeamSelect({
  teams, value, exclude, onChange,
}: { teams: Team[]; value: string; exclude: string; onChange: (id: string) => void }) {
  const grouped = useMemo(() => {
    const out: Record<string, Team[]> = {};
    for (const team of teams) {
      const key = `${team.conference} ${team.division}`;
      out[key] ??= [];
      out[key].push(team);
    }
    for (const key of Object.keys(out)) out[key].sort((x, y) => x.full_name.localeCompare(y.full_name));
    return out;
  }, [teams]);
  return (
    <div className="flex items-center gap-2">
      <TeamLogo teamId={value} size={28} />
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="bg-bg border divider rounded px-2 py-1.5 text-sm min-w-[180px]"
      >
        {Object.entries(grouped).sort().map(([div, group]) => (
          <optgroup key={div} label={div}>
            {group.map((team) => (
              <option key={team.id} value={team.id} disabled={team.id === exclude}>
                {team.full_name} ({team.id})
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </div>
  );
}
