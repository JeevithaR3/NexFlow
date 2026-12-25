import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import Memory from "./Memory";

afterEach(() => vi.restoreAllMocks());

describe("Bengaluru Experience Memory", () => {
  it("searches only the current Bengaluru Twin memory and displays compatibility", async () => {
    vi.spyOn(api, "bengaluruMemory").mockResolvedValue({
      stats: { experiences: 1, improved: 1, indexed_vectors: 1, index_in_sync: true, verified_reuses: 0, failed_verifications: 0 },
      experiences: [{ experience_id: "beng-exp-1", junction_id: "osm-TLS-1", demand_pattern: "balanced", demand_scale: 1, intervention: { label: "signal plan" }, improvement: 0.1, improved: true, verified_count: 0, failed_verification_count: 0 }],
      config: { similarity_threshold: 0.9, demand_tolerance: 0.25, top_k: 5, feature_schema: "bengaluru-current-v1" },
    });
    vi.spyOn(api, "benchmarks").mockResolvedValue({ benchmarks: [] });
    const search = vi.spyOn(api, "searchBengaluruMemory").mockResolvedValue({
      matches: [{ experience_id: "beng-exp-1", accepted: false, similarity: 0.99, scenario_id: "balanced", intervention: { label: "signal plan" }, stored_improvement: 0.1, reasons: ["different demand pattern"] }],
    });
    render(<MemoryRouter><Memory /></MemoryRouter>);

    fireEvent.click(await screen.findByRole("button", { name: "Search compatible experiences" }));

    expect(await screen.findByText("different demand pattern")).toBeTruthy();
    expect(search).toHaveBeenCalledWith({ threshold: 0.9, k: 5 });
  });
});
