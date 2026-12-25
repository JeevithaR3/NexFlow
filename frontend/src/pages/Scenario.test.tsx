import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import Scenario from "./Scenario";

afterEach(() => vi.restoreAllMocks());

describe("Bengaluru scenario integration", () => {
  it("runs a TomTom-conditioned OSM scenario and links the selected Twin state to route ranking", async () => {
    vi.spyOn(api, "bengaluruSumoNetwork").mockResolvedValue({
      network_id: "osm-network",
      synthetic: false,
      notice: "OSM road network",
      origin: { lat: 12.97, lon: 77.59 },
      congestion: { low_max: 0.3, high_min: 0.6, colors: { low: "#0f0", moderate: "#ff0", high: "#f00", unknown: "#999" } },
      edges: [],
      junctions: [{ id: "osm-TLS-1", lat: 12.97, lon: 77.59, type: "traffic_light", has_tls: true, neighbors: [], tls: { green_phases: [{ index: 0 }, { index: 2 }] } }],
      signal_limits: { min_green_s: 10, max_green_s: 60, max_cycle_s: 120 },
    });
    vi.spyOn(api, "bengaluruTraffic").mockResolvedValue({
      provider: "TomTom Traffic Flow",
      configured: true,
      polling_enabled: true,
      poll_interval_s: 300,
      status: "ok",
      last_poll_at: null,
      last_error: null,
      observation_count: 1,
      first_observation_at: null,
      sensors: [],
    });
    vi.spyOn(api, "runBengaluruScenario").mockResolvedValue({ run_id: "scenario-run-1" });
    vi.spyOn(api, "run").mockResolvedValue({
      id: "scenario-run-1",
      kind: "bengaluru_sumo_scenario",
      status: "succeeded",
      progress: 1,
      message: "done",
      result: {
        source: "bengaluru_tomtom_sumo_scenario",
        network_id: "osm-network",
        run_id: "sumo-selected",
        junction_id: "osm-TLS-1",
        scenario: { pattern: "balanced", demand_scale: 1, seed: 1 },
        tomtom_speed_constraints_applied: [{ sensor_id: "mg-road" }],
        baseline: { metrics: { avg_wait_s: 100, avg_travel_time_s: 200, queue_proxy_veh: 10, throughput_veh: 20 } },
        selected: { intervention: { label: "signal timing" }, improvement: 0.1, valid: true, violations: [], metrics: { avg_wait_s: 90, avg_travel_time_s: 190, queue_proxy_veh: 8, throughput_veh: 20 } },
        selected_origin: "memory_verified",
        candidates: [],
        memory: { enabled: true, outcome: "reused", matches: [] },
        experience_id: "beng-exp-1",
        experience_stored: false,
        cost: { sumo_runs: 2, sumo_seconds: 1 },
        digital_twin_updated: true,
        edges: [],
        notice: "Twin updated.",
      },
      error: null,
    });
    render(
      <MemoryRouter initialEntries={["/scenario"]}>
        <Routes><Route path="/scenario" element={<Scenario />} /></Routes>
      </MemoryRouter>,
    );

    const runButton = await screen.findByRole("button", { name: "Run TomTom-calibrated scenario" });
    await waitFor(() => expect((runButton as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(runButton);

    expect(await screen.findByText("reused")).toBeTruthy();
    expect(api.runBengaluruScenario).toHaveBeenCalledWith(
      { pattern: "balanced", demand_scale: 1, seed: 50001 }, "osm-TLS-1", true,
    );
    const mapLink = await screen.findByRole("link", { name: /Rank TomTom route options/ });
    expect(mapLink.getAttribute("href")).toBe("/map?source=bengaluru&simulation_run_id=scenario-run-1");
  });
});
