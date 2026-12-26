import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import BenchmarkPanel from "../components/BenchmarkPanel";
import { Badge, Button, Card, Empty, ErrorBox, Loading, Stat, pct } from "../components/ui";

export default function Memory() {
  const exp = useAsync(() => api.bengaluruMemory());
  const [threshold, setThreshold] = useState(0.9);
  const [matches, setMatches] = useState<any[] | null>(null);
  const [searchError, setSearchError] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const rows = exp.data?.experiences ?? [];
  const stats = exp.data?.stats;

  const search = async () => {
    setBusy(true);
    setSearchError(null);
    try {
      const result = await api.searchBengaluruMemory({ threshold, k: 5 });
      setMatches(result.matches);
    } catch (error) {
      setSearchError(error);
      setMatches(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <header>
        <h1 className="text-2xl font-semibold">Bengaluru Experience Memory</h1>
        <p className="text-sm text-slate-600">Stores OSM-network signal plans tested under TomTom-conditioned SUMO scenarios. A remembered plan is always re-run in SUMO before it can be selected.</p>
      </header>
      <div role="note" className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900">
        This memory is isolated to the Bengaluru OSM network and current-state feature schema. Synthetic-grid experiences are never considered here.
        {" "}<Link className="font-medium underline" to="/scenario">Run an integrated Bengaluru scenario</Link>
      </div>
      {stats && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <Stat label="Bengaluru experiences" value={stats.experiences} />
          <Stat label="Improving plans" value={stats.improved} />
          <Stat label="Indexed vectors" value={stats.indexed_vectors} hint={stats.index_in_sync ? "index in sync" : "OUT OF SYNC"} />
          <Stat label="Verified reuses" value={stats.verified_reuses} />
          <Stat label="Failed verifications" value={stats.failed_verifications} />
        </div>
      )}
      <Card title="Search from current Bengaluru Twin state">
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-slate-600">Similarity threshold ({threshold.toFixed(2)})
            <input type="range" className="mt-2 block" min={0.5} max={1} step={0.01} value={threshold} onChange={(event) => setThreshold(Number(event.target.value))} />
          </label>
          <Button onClick={search} disabled={busy || !stats?.experiences}>
            {busy ? "Searching…" : "Search compatible experiences"}
          </Button>
        </div>
        <div className="mt-3"><ErrorBox error={searchError} /></div>
        {matches && (
          <div className="mt-3 space-y-2">
            {matches.length === 0 ? <Empty title="No compatible memories found">Run a Bengaluru scenario to create a network-specific experience.</Empty> : matches.map((match) => (
              <div key={match.experience_id} className="rounded-lg border border-slate-200 p-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <code className="text-xs">{match.experience_id}</code>
                  <Badge tone={match.accepted ? "green" : "red"}>{match.accepted ? "compatible" : "rejected"}</Badge>
                  <span>similarity <b>{match.similarity}</b></span>
                  <span className="text-xs text-slate-500">{match.scenario_id}</span>
                </div>
                <div className="mt-1 text-xs">Plan: {match.intervention.label} · stored improvement {pct(match.stored_improvement)}</div>
                {match.reasons.length > 0 && <ul className="mt-1 list-disc pl-5 text-xs text-red-700">{match.reasons.map((reason: string, index: number) => <li key={index}>{reason}</li>)}</ul>}
                {match.accepted && <p className="mt-1 text-xs text-teal-800">Compatibility passed. The plan is still simulated and verified before reuse.</p>}
              </div>
            ))}
          </div>
        )}
      </Card>
      <Card title="Bengaluru stored experiences">
        {exp.loading && !exp.data ? <Loading /> : <ErrorBox error={exp.error} />}
        {exp.data && rows.length === 0 ? <Empty title="No Bengaluru experiences yet">Run an integrated scenario and keep Experience Memory enabled to store a tested plan.</Empty> : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead><tr className="text-left text-slate-500"><th>ID</th><th>Junction</th><th>Scenario</th><th>Plan</th><th>Improvement</th><th>Reuse verified/failed</th></tr></thead>
              <tbody>{rows.map((row: any) => (
                <tr key={row.experience_id} className="border-t border-slate-100">
                  <td className="py-1 font-mono">{row.experience_id}</td>
                  <td>{row.junction_id}</td>
                  <td>{row.demand_pattern} · {row.demand_scale}×</td>
                  <td>{row.intervention.label}</td>
                  <td>{pct(row.improvement)} {row.improved ? <Badge tone="green">improved</Badge> : <Badge>no gain</Badge>}</td>
                  <td>{row.verified_count}/{row.failed_verification_count}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
        {exp.data?.config && <p className="mt-2 text-xs text-slate-500">Similarity threshold {Number(exp.data.config.similarity_threshold).toFixed(2)} · feature schema {exp.data.config.feature_schema}</p>}
      </Card>
      <Card title="Synthetic-grid benchmark (separate evaluation)">
        <p className="mb-3 text-xs text-slate-600">The benchmark below measures the original synthetic-grid memory workflow only; it is not evidence about Bengaluru traffic or the OSM scenarios.</p>
        <BenchmarkPanel />
      </Card>
    </>
  );
}
