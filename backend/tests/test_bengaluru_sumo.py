from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.core.errors import LiveTrafficUnavailableError
from app.core.config import get_settings
from app.digital_twin.network import EdgeInfo, GreenPhase, JunctionInfo, NetworkModel, load_network
from app.interventions.candidates import signal_candidates
from app.interventions.models import SignalLimits
from app.services.bengaluru_sumo import match_live_speeds, rank_routes_with_sumo_forecast


def _network(*edges: EdgeInfo) -> NetworkModel:
    return NetworkModel(Path("bengaluru.net.xml"), list(edges), [], {}, {}, [], "net", "tls")


def _edge(edge_id: str, shape: tuple[tuple[float, float], ...]) -> EdgeInfo:
    return EdgeInfo(edge_id, "from", "to", 100, 13.89, 1, ((0, 0), (1, 0)), shape)


def test_tomtom_speed_match_uses_nearest_edge_and_clamps_stopped_speed():
    network = _network(_edge("near", ((12.9757, 77.6055), (12.9758, 77.6056))))
    snapshot = {
        "poll_interval_s": 300,
        "sensors": [{
            "id": "mg-road",
            "road_name": "Mahatma Gandhi Road",
            "latitude": 12.9757,
            "longitude": 77.6055,
            "latest": {
                "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "current_speed_kph": 0,
            },
        }],
    }

    caps, matches = match_live_speeds(network, snapshot)

    assert caps == {"near": 0.1}
    assert matches[0]["edge_id"] == "near"
    assert matches[0]["applied_speed_kph"] == 0.4


def test_tomtom_speed_match_ignores_stale_and_distant_readings():
    network = _network(_edge("road", ((12.9757, 77.6055), (12.9758, 77.6056))))
    snapshot = {
        "poll_interval_s": 300,
        "sensors": [
            {
                "id": "stale",
                "road_name": "Stale reading",
                "latitude": 12.9757,
                "longitude": 77.6055,
                "latest": {
                    "observed_at": (datetime.now(timezone.utc) - timedelta(seconds=601)).isoformat(),
                    "current_speed_kph": 10,
                },
            },
            {
                "id": "distant",
                "road_name": "Distant road",
                "latitude": 13.0,
                "longitude": 77.7,
                "latest": {
                    "observed_at": datetime.now(timezone.utc).isoformat(),
                    "current_speed_kph": 10,
                },
            },
        ],
    }

    with pytest.raises(LiveTrafficUnavailableError, match="No fresh TomTom reading"):
        match_live_speeds(network, snapshot)


def test_shared_edge_uses_lowest_of_multiple_tomtom_speed_caps():
    network = _network(_edge("shared-road", ((12.9757, 77.6055), (12.9758, 77.6056))))
    observed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sensors = [
        {
            "id": sensor_id,
            "road_name": sensor_id,
            "latitude": 12.9757,
            "longitude": 77.6055,
            "latest": {"observed_at": observed_at, "current_speed_kph": speed},
        }
        for sensor_id, speed in (("fast", 30), ("slow", 10))
    ]

    caps, matches = match_live_speeds(network, {"poll_interval_s": 300, "sensors": sensors})

    assert caps["shared-road"] == pytest.approx(10 / 3.6)
    assert len(matches) == 2
    assert {match["applied_speed_kph"] for match in matches} == {10.0}


def test_gnn_forecast_reorders_routes_using_matching_osm_road():
    network = _network(
        _edge("congested", ((12.9757, 77.6055), (12.9757, 77.6065))),
        _edge("clear", ((12.978, 77.6055), (12.978, 77.6065))),
    )
    routes = {
        "routes": [
            {"rank": 1, "travel_time_s": 600, "geometry": [[12.9757, 77.6055], [12.9757, 77.6065]]},
            {"rank": 2, "travel_time_s": 650, "geometry": [[12.978, 77.6055], [12.978, 77.6065]]},
        ],
    }

    result = rank_routes_with_sumo_forecast(
        routes,
        network,
        [
            {"id": "congested", "ci": 0.1, "pred_ci": 0.9},
            {"id": "clear", "ci": 0.1, "pred_ci": 0.1},
        ],
        simulation_run_id="run-123456789",
        horizon_s=270,
    )

    assert result["forecast_source"] == "bengaluru_sumo_gnn"
    assert result["simulation_run_id"] == "run-123456789"
    assert result["routes"][0]["travel_time_s"] == 650
    assert result["routes"][0]["recommended"] is True
    assert result["routes"][0]["simulation_forecast_edge_ids"] == ["clear"]
    assert result["routes"][0]["simulation_forecast_coverage_pct"] == 100
    assert result["routes"][1]["simulation_forecast_adjustment_s"] > 0


def test_route_score_adjusts_only_the_part_covered_by_simulation():
    network = _network(_edge("half-route", ((12.9757, 77.6055), (12.9757, 77.6060))))
    result = rank_routes_with_sumo_forecast(
        {"routes": [{
            "rank": 1,
            "travel_time_s": 600,
            "geometry": [[12.9757, 77.6055], [12.9757, 77.6065]],
        }]},
        network,
        [{"id": "half-route", "ci": 0.2, "pred_ci": 0.6}],
        simulation_run_id="run-123456789",
        horizon_s=270,
    )
    route = result["routes"][0]

    assert route["simulation_forecast_coverage_pct"] == 80
    assert route["simulation_forecast_adjustment_s"] == pytest.approx(480, abs=2)
    assert route["predicted_travel_time_s"] == pytest.approx(1080, abs=2)


def test_route_without_osm_match_keeps_tomtom_eta():
    network = _network(_edge("other-road", ((13.0, 77.7), (13.001, 77.7))))
    result = rank_routes_with_sumo_forecast(
        {"routes": [{
            "rank": 1,
            "travel_time_s": 600,
            "geometry": [[12.9757, 77.6055], [12.9757, 77.6065]],
        }]},
        network,
        [{"id": "other-road", "ci": 0.1, "pred_ci": 0.9}],
        simulation_run_id="run-123456789",
        horizon_s=270,
    )
    route = result["routes"][0]

    assert route["simulation_forecast_coverage_pct"] == 0
    assert route["simulation_forecast_adjustment_s"] == 0
    assert route["predicted_travel_time_s"] == 600
    assert route["recommended"] is True
    assert "fall back to TomTom current ETA" in result["notice"]


def test_single_group_green_phase_produces_safe_timing_candidates():
    edge = EdgeInfo("road", "from", "junction", 100, 13.89, 1, ((0, 0), (1, 0)))
    junction = JunctionInfo("junction", 0, 0, "traffic_light", True, ("road",), ())
    network = NetworkModel(
        Path("single-phase.net.xml"),
        [edge],
        [junction],
        {"junction": [
            {"index": 0, "duration": 81.0, "state": "GGG"},
            {"index": 1, "duration": 4.0, "state": "yyy"},
            {"index": 2, "duration": 5.0, "state": "rrr"},
        ]},
        {"junction": [GreenPhase(0, 81.0, "MIXED", ("road",))]},
        [],
        "network",
        "tls",
    )

    candidates = signal_candidates(network, "junction", SignalLimits())

    assert len(candidates) >= 2
    assert all(list(candidate.params) == [0] for candidate in candidates)


def test_bengaluru_osm_signalized_junctions_have_adjustable_candidates():
    network_file = get_settings().bengaluru_network_file
    if not network_file.exists():
        pytest.skip("Bengaluru OSM SUMO network has not been generated")
    network = load_network(network_file)
    eligible = [junction for junction in network.tls_ids if network.green_phases(junction)]

    assert eligible
    assert all(signal_candidates(network, junction, SignalLimits()) for junction in eligible)
