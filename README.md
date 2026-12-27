# NexFlow: traffic prediction and digital twin (academic prototype)

GNN forecasting of congestion → Digital Twin state → Experience Memory (FAISS) → SUMO/TraCI verification and search of signal-timing plans → React dashboard.
The dashboard distinguishes the original synthetic-grid GNN/SUMO demo from TomTom observations at five Bengaluru road points. A separate Bengaluru workflow applies fresh TomTom speeds as caps on nearby OpenStreetMap SUMO roads and synchronizes the resulting simulated state to its own Digital Twin. An optional GNN checkpoint trained for that OSM network forecasts the simulated state; the GNN is trained on SUMO-generated data, not TomTom history. These are five disconnected local road areas, not a citywide connected simulation. Recommendations are simulated only and never touch real signals.
The Experience-Memory idea is our *proposed efficiency improvement*; it is not claimed to be novel, and its benefit is only what `scripts/run_benchmark.py` measures.

## Status (what is implemented and verified)
| Part | State |
|---|---|
| SUMO network, demand generator, TraCI runner (signals, rerouting, metrics, cleanup) | implemented, run against SUMO 1.28 |
| Digital Twin (validated IDs, observed vs predicted, persisted state) | implemented |
| GNN (GCN + GRU), training, baselines, checkpoint, inference | implemented, trained |
| Experience Memory (SQLite + FAISS, compatibility checks, SUMO re-verification) | implemented |
| Decision engine + A-vs-B benchmark | implemented; benchmark run once (results below) |
| FastAPI (`/api/v1`) | implemented, tested over HTTP with real SUMO |
| TomTom Bengaluru corridor collector | optional; polls five road points and retains 30 days locally when an API key is configured |
| Bengaluru TomTom + SUMO + Digital Twin | implemented; matched live speeds constrain SUMO and its observations update a separate persistent Bengaluru Twin. The optional Bengaluru GNN checkpoint is not bundled |
| Bengaluru Scenario + Experience Memory | integrated with OSM junctions; stored Bengaluru-only signal plans are SUMO-verified, the selected simulated state updates the Bengaluru Twin, and its run can feed route ranking |
| React frontend (6 pages) | Scenario and Memory pages use Bengaluru OSM/SUMO data; model evaluation and its benchmark remain clearly synthetic-grid-only |
| Tests | Backend and frontend tests plus TypeScript build cover memory network isolation, Bengaluru scenario/memory reuse, and route ranking from its selected SUMO state |
| Limits | one benchmark run on one machine; no CI; no browser-compat testing beyond headless Chromium; OSM tiles need internet |

### Measured results (synthetic data, one machine; indicative only)
* **GNN** (test split, 270 s horizon): MAE 0.144 vs persistence 0.206 (about 30 % lower), but **no better than a per-road training median (0.144)**. The per-interval congestion target is noisy.
* **Benchmark** (8 warm-up + 12 evaluation scenarios, `data/benchmarks/benchmark_bc3e6bee4a.json`): memory-first used 101 SUMO runs vs 108 (6.5 % fewer) and 360 s vs 384 s (6.2 % less); the memory was reused in only 1 of 12 decisions (8 %), 2 retrieved plans failed SUMO verification, 9 had no acceptable match; it was slower in 5 scenarios and less effective in 1; mean improvement A 6.3 % vs B 6.0 %. Filling the memory cost 72 runs, which would take about 123 decisions to recover at this saving rate. **So the efficiency benefit is real but small here; the idea is not shown to be a large win.** Other apps were running during the benchmark, so timings are noisy.

## Prerequisites
Python 3.11, Node 18+. SUMO is installed by `pip` (`eclipse-sumo`); a system install also works (set `SUMO_HOME` or `NEXFLOW_SUMO_BINARY`).

## Setup
Windows (PowerShell):
```
python -m venv .venv ; .venv\Scripts\activate
pip install -r backend\requirements.txt
cd frontend ; npm install ; cd ..
```
Linux/macOS: `python3.11 -m venv .venv && source .venv/bin/activate && pip install -r backend/requirements.txt && (cd frontend && npm install)`

## Optional Bengaluru live traffic and routes
The live dataset uses TomTom's [Flow Segment Data API](https://docs.tomtom.com/traffic-api/documentation/tomtom-maps/v1/traffic-flow/flow-segment-data) to sample the nearest road segment at MG Road, Indiranagar, Whitefield, Koramangala and Silk Board. It polls every five minutes by default, persists observations in the local SQLite database, and removes readings older than 30 days. The API key stays in the backend; it is never sent to the browser or written into the database.

Create a root `.env` file (already gitignored) and add your TomTom key:
```
NEXFLOW_TOMTOM_API_KEY=your_tomtom_api_key
NEXFLOW_TRAFFIC_POLL_INTERVAL_S=300
```
Restart the backend. Collection starts automatically; **Traffic history → Poll now** also requests an immediate sample. Each poll makes one TomTom request per road point. Without a key, the page remains available and explains how to configure the feed.

On **Traffic map → Bengaluru live**, choose an origin and destination (the demo defaults to MG Road → Silk Board) and select **Find live routes**. The backend calls TomTom's [Routing API](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/v1/calculate-route) with traffic-aware routing enabled, then draws the fastest route and any alternatives TomTom returns on the actual Bengaluru basemap. Route distance, ETA and reported traffic delay come from the provider. Availability depends on your TomTom account's Routing API access and quota.

The shared traffic context is visible throughout the dashboard. **Traffic map** defaults to live Bengaluru points and can switch to **SUMO simulation**; **Overview** shows the same latest city readings, and **Traffic history** shows their stored time series. This is still a live feed for five configured sample points, not a citywide traffic feed. Road labels and coordinates are fixed in `backend/app/services/tomtom_traffic.py`.

On the Bengaluru map, **NexFlow forecast** plots a 15-minute speed estimate on each monitored road segment with sufficient readings. This MVP fits a bounded linear trend to up to six recent TomTom speed/free-flow ratios; it requires at least three readings spanning two poll intervals, with the newest no older than two poll intervals. Route alternatives are ranked by TomTom's current ETA adjusted for the forecasted travel-time change on monitored segment geometries that overlap each route. Parts of the route without a monitored match retain TomTom's current ETA. The UI reports the matching segment coverage.

This is a small real-road forecasting baseline, not the GNN/SUMO simulation or a signal-control action. The original GNN training/evaluation and A-vs-B benchmark still use the synthetic grid. Bengaluru Scenario Simulation uses the separate OSM network and its network-scoped Experience Memory; neither the synthetic GNN nor its memories can enter that flow. Five fixed TomTom sample points do not provide citywide coverage or establish model accuracy.

### Integrated Bengaluru TomTom + SUMO + Twin + Memory
This workflow uses real OSM geometry around each of the five TomTom sensor coordinates (road data © OpenStreetMap contributors, ODbL). The five areas are separate and do not connect. TomTom provides fresh speeds only; each is matched to its nearest OSM road (within 150 m) and applied to that SUMO edge as a speed cap. SUMO generates simulated vehicles and traffic; it does not receive TomTom vehicle counts, queues, or signal phases.

On **Scenario simulation**, choose a Bengaluru OSM signalized junction and demand scenario. NexFlow runs the same deterministic traffic demand for the baseline and signal-plan tests. If an accepted Bengaluru Experience Memory entry matches the current-state vector, network, signal setup, objective, demand pattern/scale, scenario duration, and junction, its plan is re-run in SUMO before reuse. Otherwise candidate signal plans are evaluated against the baseline. A selected plan is simulation-only; that run's observations synchronize to the Bengaluru Digital Twin. **Experience memory** lists and searches only the separate Bengaluru OSM memory. The scenario result links to the map, where TomTom supplies route options and NexFlow ranks them using the selected Twin state's SUMO congestion on matched OSM roads. Unmatched route sections retain TomTom's ETA; this is not a full-trip simulation or live control.

The current OSM SUMO programs expose one combined green group per included signal; the scenario search compares duration variants for that group while keeping the program's yellow/red clearance phases fixed. This is not a multi-axis signal optimization.

The optional Bengaluru GNN checkpoint must still be trained on SUMO-generated observations for this OSM graph; when available, it forecasts the simulated state (270 seconds ahead by default) in the separate TomTom-calibrated simulation flow. It does not learn from TomTom, and Bengaluru Scenario's current-state memory does not claim a GNN forecast.

Generate and train the separate network-specific model (requires internet access for OSM downloads and a working SUMO installation):
```
python scripts/setup_bengaluru_sumo.py
python scripts/generate_bengaluru_dataset.py --runs 60
python scripts/train_bengaluru_gnn.py --epochs 200
```
Restart the backend after setup/training. In **Traffic map → Bengaluru live**, click **Run TomTom-calibrated simulation**. The page reports that the Bengaluru Digital Twin synchronized and overlays its current simulated state on the local OSM SUMO roads. Then request MG Road → Silk Board routes: with no Bengaluru checkpoint, click **Show best route from SUMO** to rank TomTom options using current SUMO congestion; with the checkpoint present, switch to the GNN forecast and click **Show best route from GNN forecast**. The recommended option is highlighted, along with its estimated time and matched-road coverage. Unmatched route portions keep TomTom's ETA. This is a decision-support estimate, not a fully simulated trip, a citywide prediction, or live control. The run requires a configured TomTom key, fresh readings that match OSM edges, and the generated network. The original synthetic-grid model and scenarios remain unchanged.

## Run
```
python scripts/generate_network.py              # SUMO network + routes + config (already included)
python scripts/generate_dataset.py --runs 120   # ~4 min, synthetic data (already included)
python scripts/train_gnn.py                     # trains and prints MAE/RMSE vs baselines (checkpoint included)
cd backend ; uvicorn app.main:app --port 8000   # API docs at http://localhost:8000/docs
cd frontend ; npm run dev                       # dashboard at http://localhost:5173
```
Demo flow: open **Traffic map → Bengaluru live** and explain that the monitored road trend is a separate TomTom-history estimate. Then open **Scenario simulation**, choose a real OSM SUMO junction, and click **Run TomTom-calibrated scenario**. Explain the baseline/candidate comparison, show whether Experience Memory missed or found a compatible plan, and emphasize that any remembered plan is re-verified in SUMO. Click the result link to open the map with this exact scenario run; request MG Road → Silk Board and show TomTom alternatives ranked using the selected Twin state on matched OSM roads. Open **Experience memory** to show Bengaluru-scoped stored plans and verification counters. The five areas are disconnected, unmatched route sections keep TomTom's ETA, and no real signal is controlled. **Model evaluation** remains the separate synthetic-grid experiment.
Populate/measure memory: `python scripts/run_benchmark.py --warmup 8 --eval 12` (≈15–20 min), or use the Benchmark panel.

## Tests
```
cd backend ; python -m pytest        # tests marked `sumo` are skipped (environment limitation) if SUMO is missing
cd frontend ; npm test ; npm run build
```

## Features needing SUMO
GNN/SUMO prediction, scenario simulation, decisions, benchmark, dataset generation. The separate limited TomTom-history trend forecast does not need SUMO. Without SUMO the API reports a clear `sumo_unavailable` status for simulation features.

## Key definitions
* Congestion index CI = clip(1 − v/v_free, 0, 1) per road segment per 90 s interval; low < 0.30, moderate < 0.60, high ≥ 0.60 (`app/digital_twin/congestion.py`).
* Objective: weighted ratio of wait, travel time, queues and throughput vs baseline, plus guard-rails on neighbouring junction queues (`app/interventions/objective.py`).
* Memory retrieval: synthetic-grid memory uses its 33-D `fv1` vector; Bengaluru current-only memory uses a separately indexed `bengaluru-current-v1` vector (6 + 3 values per signalized junction). Both use FAISS similarity plus compatibility checks, and any retrieved plan is verified in SUMO (`app/experience_memory/`).

## Troubleshooting
* `sumo_unavailable`: `pip install eclipse-sumo traci sumolib` or set `NEXFLOW_SUMO_BINARY`.
* `model_not_trained`: run `python scripts/train_gnn.py` (retrain after regenerating the network).
* Frontend "Cannot reach the NexFlow API": start the backend on port 8000.
* Basemap blank offline: untick "OSM basemap"; the synthetic grid is not aligned with real OSM streets.

Before the demo (10 minutes)
Start the backend and the frontend, and open http://localhost:5173. The backend takes about 30 s the first time because PyTorch loads slowly. The shared header shows whether TomTom is configured and how many corridor readings are available.
Do a trial run of the full flow so nothing is cold. Check that the TomTom feed has a fresh matched reading, then run one TomTom-calibrated scenario from the Scenario page to warm SUMO and optionally store a Bengaluru experience.
The OSM basemap requires internet. If it is unavailable, the SUMO simulation grid still renders; live TomTom road lines appear only where the provider returned road geometry.
Keep the benchmark result visible on the Memory page. It is already loaded.
Fallback if SUMO misbehaves live: use “Use demo replay”, which is labelled as recorded synthetic data. Say openly that it is a replay.
Demo script (about 10 minutes)

1. The problem and the architecture (1 min). Open the Overview and say: “We forecast congestion with a graph neural network. SUMO runs update a Digital Twin, and a memory of past fixes tries to avoid re-simulating.” Keep the pipeline in docs/ARCHITECTURE.md open as a reference.

2. Forecast (2 min, Overview).

Click “Run live SUMO prediction”. It takes about 5 s.
Show the chart of current against predicted congestion and the “SUMO 1.28 / model loaded” tiles.
Say: “SUMO simulates 9 minutes of traffic, the GNN predicts every road’s congestion 270 seconds ahead.”

3. Live and simulated maps (2 min, Traffic map).

Choose “Bengaluru live,” request the MG Road → Silk Board trip and show the actual route geometry and TomTom's traffic-aware ETA/alternatives. Explain this is a five-location sample. Run the TomTom-calibrated simulation and show that SUMO's simulated observations update the separate Bengaluru Digital Twin. Switch to “SUMO simulation” to show the original generated grid and its current/predicted congestion.
Say explicitly: “TomTom supplies current speeds which constrain SUMO on five separate real OSM areas. SUMO generates vehicles and updates the Bengaluru Digital Twin; it does not replay TomTom vehicle counts. The optional Bengaluru GNN predicts that simulated state only when its network-specific checkpoint is trained.”

4. Scenario and memory (2–4 min). Choose a Bengaluru OSM junction and scenario, then run the TomTom-calibrated scenario. Show baseline vs selected metrics, SUMO runs, and the memory outcome. For a first run, candidate plans are simulated and a result may be stored; repeat the same compatible scenario to demonstrate a memory hit and its SUMO re-verification. Open **Experience memory** to show network-specific entries and search reasons.

5. Route ranking (2 min). Follow the result link to the map; request MG Road → Silk Board. Show that TomTom supplies candidates and NexFlow adjusts estimates from the selected Twin state only on matching OSM roads. Note the coverage and that unmatched sections keep TomTom's ETA.

6. Results honesty (1 min). Open **Model evaluation** and state that GNN scores are synthetic-grid-only. The Bengaluru current-state experience search is a prototype workflow, not evidence of citywide traffic accuracy or an efficiency win.

What to say about the results
Original synthetic-grid GNN: it beats persistence (MAE 0.144 vs 0.206) but is level with a simple per-road median baseline. That result does not establish accuracy on real Bengaluru traffic or the separate OSM model.
Synthetic-grid memory benchmark: memory is our proposed efficiency idea, not a novel invention. The existing synthetic benchmark gives a modest benefit, and its initial fill cost was about 72 runs; do not present those figures as Bengaluru results.
Safety: all recommendations are simulated. Nothing controls a real signal.
Likely questions
“Why not just trust the retrieved plan?” Similarity doesn’t prove a plan works. Every retrieved plan passes compatibility checks and is then verified in SUMO.
“Is this a digital twin?” The synthetic demo and TomTom-conditioned Bengaluru workflow synchronize simulated state into separate Twins. The Bengaluru Twin is for its five disconnected OSM areas, not a citywide live replica.
“Does the Bengaluru GNN learn from TomTom?” No. Fresh TomTom speeds constrain matching OSM SUMO edges at run time, but the optional network-specific GNN is trained on simulated SUMO observations. It predicts simulated traffic, not measured traffic.
“Why is the GNN no better than the median?” The per-interval congestion target is noisy. Name this as the main limitation.
## Responsible Use

NexFlow is intended for academic research and traffic simulation.
Its recommendations are for decision support and do not directly
control real-world traffic signals.
# NexFlow
