import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, BengaluruScenarioResult, ScenarioIn } from "../api/client";
import { useAsync, useRunner } from "../hooks/useAsync";
import { ScenarioFields } from "../components/PredictPanel";
import { Badge, Button, Card, Empty, ErrorBox, Loading, ProgressBar, SourceBadge, num, pct } from "../components/ui";

const METRICS: [string, string, number][] = [
  ["avg_wait_s", "Mean waiting time (s)", 1],
  ["avg_travel_time_s", "Mean travel time (s)", 1],
  ["queue_proxy_veh", "Network halted-vehicle proxy", 1],
  ["throughput_veh", "Vehicles arrived", 0],
];

export default function Scenario() {
  const net = useAsync(() => api.bengaluruSumoNetwork());
  const traffic = useAsync(() => api.bengaluruTraffic());
  const tls = net.data?.junctions.filter((junction) =>
    junction.has_tls && (junction.tls?.green_phases?.length ?? 0) >= 1
  ) ?? [];
  const [scenario, setScenario] = useState<ScenarioIn>({ pattern: "balanced", demand_scale: 1.0, seed: 50001 });
  const [junction, setJunction] = useState("");
  const [useMemory, setUseMemory] = useState(true);
  const sim = useRunner<BengaluruScenarioResult>();
  const result = sim.run?.status === "succeeded" ? sim.run.result : null;

  useEffect(() => {
    if (tls.length && !tls.some((item) => item.id === junction)) setJunction(tls[0].id);
  }, [tls, junction]);

  const runScenario = () => sim.start(() => api.runBengaluruScenario(scenario, junction, useMemory));

  return (
    <>
      <header>
        <h1 className="text-2xl font-semibold">Bengaluru scenario simulation</h1>
        <p className="text-sm text-slate-600">One connected demo flow: TomTom speeds → OSM SUMO scenarios → verified Experience Memory → Bengaluru Digital Twin → route ranking.</p>
      </header>
      <div role="note" className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-xs text-blue-900">
        TomTom supplies fresh speed caps only. SUMO generates traffic, tests simulated signal plans, and updates the Bengaluru Twin. Nothing changes real traffic signals; the five OSM areas are disconnected.
        {" "}<Link className="font-medium underline" to="/map?source=bengaluru">View the live map and rank a route</Link>
      </div>
      <Card title="Define the Bengaluru SUMO scenario">
        {net.loading ? <Loading /> : <ErrorBox error={net.error} />}
        <ErrorBox error={traffic.error} />
        {!traffic.loading && !traffic.data?.configured && (
          <div role="note" className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            Configure TomTom and collect fresh Bengaluru readings before running this scenario.
            {" "}<Link className="font-medium underline" to="/bengaluru">Open Bengaluru traffic history</Link>
          </div>
        )}
        {net.data && (
          <div className="space-y-3">
            <ScenarioFields value={scenario} onChange={setScenario} />
            <label className="block text-xs font-medium text-slate-600">OSM SUMO signalized junction
              <select className="mt-1 w-full rounded-md border border-slate-300 p-1.5 text-sm" value={junction} onChange={(event) => setJunction(event.target.value)}>
                {tls.map((item) => <option key={item.id} value={item.id}>
                  {item.id} · {item.lat?.toFixed(4)}, {item.lon?.toFixed(4)} · {item.tls.green_phases.length} green group(s)
                </option>)}
              </select>
            </label>
            <p className="text-xs text-slate-500">
              The bundled OSM signal programs use a shared green group at these junctions. NexFlow tests duration variants for that group while keeping SUMO clearance phases fixed; this is simulated timing only, not a live signal plan.
            </p>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={useMemory} onChange={(event) => setUseMemory(event.target.checked)} />
              Try a compatible Bengaluru memory first; verify it in SUMO before reusing
            </label>
            <Button onClick={runScenario} disabled={sim.busy || !junction || !traffic.data?.configured}>
              {sim.busy ? "Running SUMO scenarios…" : "Run TomTom-calibrated scenario"}
            </Button>
            {sim.busy && <ProgressBar value={sim.run?.progress ?? 0.03} label={sim.run?.message ?? "Starting SUMO…"} />}
            <ErrorBox error={sim.error} />
            {!tls.length && <p className="text-xs text-amber-700">No OSM SUMO junction with an adjustable green phase is available. Regenerate the Bengaluru SUMO network and restart the backend.</p>}
          </div>
        )}
      </Card>
      <Card title="Scenario result" right={result && <SourceBadge source="simulated" />}>
        {!result ? <Empty title="No Bengaluru scenario yet">Run a scenario to compare SUMO signal plans and update the Bengaluru Digital Twin.</Empty> : (
          <div className="space-y-3 text-sm">
            <div className="flex flex-wrap gap-2">
              <Badge tone={result.selected ? "green" : "amber"}>{result.selected ? "Simulated plan selected" : "Keep the current plan"}</Badge>
              <span>Junction <b>{result.junction_id}</b></span>
              {result.selected && <span>{result.selected.intervention.label} · improvement <b>{pct(result.selected.improvement)}</b></span>}
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead><tr className="text-left text-slate-500"><th className="py-1">SUMO metric</th><th>Baseline</th><th>Selected plan</th></tr></thead>
                <tbody>{METRICS.map(([key, label, digits]) => (
                  <tr key={key} className="border-t border-slate-100">
                    <td className="py-1">{label}</td>
                    <td>{num(result.baseline.metrics[key], digits)}</td>
                    <td>{result.selected ? num(result.selected.metrics[key], digits) : "—"}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            {result.candidates.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead><tr className="text-left text-slate-500"><th className="py-1">Evaluated plan</th><th>Origin</th><th>Improvement</th><th>Guardrails</th></tr></thead>
                  <tbody>{result.candidates.map((candidate: any, index: number) => (
                    <tr key={`${candidate.origin}-${index}`} className="border-t border-slate-100 align-top">
                      <td className="py-1">{candidate.intervention.label}</td>
                      <td>{candidate.origin}</td>
                      <td>{pct(candidate.improvement)}</td>
                      <td>{candidate.valid ? <Badge tone="green">passed</Badge> : <span className="text-red-700">{candidate.violations.join("; ") || "rejected"}</span>}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
            <div className="rounded border border-slate-200 p-3">
              <b>Experience Memory:</b> {result.memory.outcome}
              {result.experience_id && <span> · experience <code>{result.experience_id}</code></span>}
              <span> · {result.cost.sumo_runs} SUMO run(s)</span>
              {result.memory.matches.length > 0 && (
                <ul className="mt-2 space-y-1 text-xs text-slate-600">
                  {result.memory.matches.map((match: any) => (
                    <li key={match.experience_id}>{match.experience_id} · similarity {match.similarity} · {match.accepted ? "compatible" : `not reused: ${match.reasons.join("; ")}`}</li>
                  ))}
                </ul>
              )}
            </div>
            <p className="text-xs text-slate-600">{result.tomtom_speed_constraints_applied.length} fresh TomTom speed cap(s) matched to OSM roads.</p>
            <p className="text-xs text-slate-500">{result.notice}</p>
            <Link className="inline-block text-sm font-medium text-teal-800 underline" to={`/map?source=bengaluru&simulation_run_id=${sim.run?.id}`}>
              Rank TomTom route options using this selected Twin state
            </Link>
          </div>
        )}
      </Card>
      <Card title="Synthetic model evaluation">
        <p className="text-sm text-slate-600">
          The original GNN accuracy and benchmark results are measured on the separate synthetic grid; they are not Bengaluru forecasts.
          <Link className="ml-1 font-medium text-teal-800 underline" to="/models">See model evaluation and its limits</Link>.
        </p>
      </Card>
    </>
  );
}
