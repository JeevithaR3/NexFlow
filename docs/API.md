# API (`/api/v1`, interactive docs at `/docs`)
Errors always look like `{"error": {"code", "message", "hint", "details?"}}` (never a stack trace). Long operations return `202 {"run_id","status","poll"}`; poll `GET /runs/{id}` (`status`: queued, running, succeeded, failed, cancelled; `progress` 0-1; `result` or `error`).

| Route | Purpose |
|---|---|
| `GET /health` | SUMO status + setup help, network, model, memory stats, twin availability |
| `GET /network` | roads (lat/lon polylines), junctions, signal limits, congestion thresholds; flagged synthetic |
| `GET /traffic/current` · `GET /traffic/predictions` | synthetic SUMO digital-twin state |
| `GET /traffic/bengaluru` | TomTom provider status and latest reading for each configured Bengaluru road point; key is never returned |
| `GET /traffic/bengaluru/predictions` | 15-minute bounded speed-trend forecasts from recent TomTom readings for monitored segments |
| `GET /traffic/bengaluru/history?sensor_id&limit` | locally stored historical TomTom readings (max `limit` 5000) |
| `POST /traffic/bengaluru/poll` | manually poll the configured TomTom points immediately |
| `GET /traffic/bengaluru/routes?origin_id&destination_id[&simulation_run_id]` | TomTom route candidates; optionally re-rank them with the completed Bengaluru SUMO run |
| `POST /traffic/bengaluru/sumo/run` | run SUMO with fresh TomTom speed caps and synchronize observations into the Bengaluru Digital Twin; a network-specific GNN forecast is optional |
| `POST /traffic/bengaluru/sumo/scenario` `{scenario, junction_id, use_memory}` | TomTom-conditioned baseline and Bengaluru OSM signal-plan evaluation; memory plans are re-verified in SUMO and the selected run updates the Bengaluru Twin |
| `GET /traffic/bengaluru/sumo/twin` | latest persisted Bengaluru Twin state summary, including source, run, current congestion distribution and optional forecast |
| `GET /traffic/bengaluru/sumo/memory` · `GET /traffic/bengaluru/sumo/memory/search?k&threshold` | list/search network-scoped Bengaluru experiences against the current Twin state |
| `POST /predictions/run` `{scenario, mode: sumo\|dataset_replay}` | forecast job. `dataset_replay` is a labelled recorded-data demo |
| `POST /simulations/run` `{scenario, intervention?}` | baseline vs intervention SUMO runs + objective evaluation |
| `GET /simulations/{id}` · `GET /runs` · `GET /runs/{id}` · `POST /runs/{id}/cancel` | run tracking |
| `POST /interventions/evaluate` `{scenario, junction_id?, use_memory, include_rerouting, store_experience}` | full decision (forecast, memory, SUMO) |
| `GET /interventions/candidates?junction_id=` | limits, default plan, candidate plans |
| `GET /routes/alternative?from_edge&to_edge` | estimated alternative route (not a SUMO result) |
| `GET /experiences` · `GET /experiences/{id}` · `GET /experiences/search?source=current\|experience&experience_id&junction_id&k&threshold` | memory contents and retrieval with accept/reject reasons |
| `GET /benchmarks` · `GET /benchmarks/{id}` · `POST /benchmarks/run` | A-vs-B benchmark |
| `GET /models/evaluation` | MAE/RMSE vs baselines and training history |

Scenario: `{pattern: balanced\|ew_heavy\|ns_heavy, demand_scale 0.2-3, seed >= 0}`.
Intervention: `{type: signal_timing, junction_id, green_s: {"0": 25, "2": 55}}` (phase index -> seconds, within 10-60 s) or `{type: reroute, reroute_share, reroute_period_s}`.
`source` in results: `simulated`, `memory_verified`, `sumo_simulation`, `dataset_replay`, `no_change`.

The optional TomTom collector reads `NEXFLOW_TOMTOM_API_KEY` from the backend environment, polls every `NEXFLOW_TRAFFIC_POLL_INTERVAL_S` seconds (default 300), and keeps 30 days of observations by default. `/traffic/bengaluru/predictions` reports a bounded linear trend over up to six recent speed/free-flow ratios, only when at least three readings span two polling intervals and the newest reading is no older than two polling intervals. Both Bengaluru SUMO endpoints apply fresh matched TomTom speeds as edge speed caps and update a separate persistent Digital Twin. `/traffic/bengaluru/sumo/scenario` can use only the OSM network's current-state memory schema; retrieved signal plans must be re-run in SUMO. The `/traffic/bengaluru/sumo/memory` endpoints never include synthetic-grid entries. The Twin contains simulated traffic, not observed real-world counts or a citywide network. `/traffic/bengaluru/routes` uses TomTom's current-traffic Routing API for route candidates. With a completed SUMO run ID (including a scenario run), it re-ranks those options using the run's current SUMO congestion on matching OSM roads; unmatched portions keep the provider ETA. The five local OSM areas do not form a complete trip network. Without a run ID, the separate TomTom history trend may adjust route ETAs when enough readings are available. Neither path is live traffic control.
