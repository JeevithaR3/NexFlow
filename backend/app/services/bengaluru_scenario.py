"""TomTom-conditioned Bengaluru signal-plan search and compatible memory reuse."""
from __future__ import annotations

import numpy as np

from app.core.config import Settings
from app.core.errors import DataValidationError
from app.digital_twin.congestion import congestion_index
from app.digital_twin.network import NetworkModel
from app.digital_twin.twin import DigitalTwin
from app.experience_memory.compat import QueryContext
from app.experience_memory.features import build_state_vector
from app.experience_memory.memory import ExperienceMemory
from app.interventions.candidates import signal_candidates
from app.interventions.models import Intervention
from app.interventions.objective import OBJECTIVE_VERSION, ObjectiveConfig, evaluate_candidate
from app.sumo.collector import F_HALT, F_SPEED
from app.sumo.runner import RunResult, SumoRunner
from app.sumo.scenario import ScenarioConfig


MODEL_VERSION = "bengaluru-sumo-current-v1"


def run_bengaluru_scenario(
    net: NetworkModel,
    runner: SumoRunner,
    twin: DigitalTwin,
    memory: ExperienceMemory,
    settings: Settings,
    scenario: ScenarioConfig,
    junction_id: str,
    speed_limits: dict[str, float],
    tomtom_matches: list[dict],
    *,
    use_memory: bool,
    store_experience: bool,
    stop_event=None,
    progress=None,
) -> dict:
    if junction_id not in net.tls_ids:
        raise DataValidationError(f"'{junction_id}' is not a signalised junction of the Bengaluru OSM network")
    candidates = signal_candidates(net, junction_id, memory.limits)
    if not candidates:
        raise DataValidationError(f"No safe signal-timing candidates are available for junction '{junction_id}'")
    interval_s = settings.interval_s
    decision_time_s = settings.decision_time_s
    decision_index = decision_time_s // interval_s - 1
    if decision_time_s % interval_s or decision_index < 0 or decision_time_s >= scenario.duration_s:
        raise DataValidationError("Scenario duration must extend beyond the configured SUMO decision time.")

    def tick(fraction: float, message: str) -> None:
        if progress:
            progress(fraction, message)

    base = runner.run(
        scenario,
        metrics_from_s=decision_time_s,
        collect_observations=True,
        interval_s=interval_s,
        edge_speed_limits=speed_limits,
        stop_event=stop_event,
        progress=lambda fraction: tick(fraction * 0.25, "TomTom-conditioned Bengaluru baseline"),
    )
    if base.observations.shape[0] <= decision_index:
        raise DataValidationError("SUMO returned too few observations to evaluate the Bengaluru scenario.")

    free_flow = np.array([edge.speed for edge in net.edges], dtype=np.float32)
    current_observation = base.observations[decision_index]
    current_ci = congestion_index(current_observation[:, F_SPEED], free_flow)
    vector = build_state_vector(net, current_ci, current_ci, current_observation[:, F_HALT])
    objective = ObjectiveConfig(min_improvement=settings.memory_min_improvement)
    context = QueryContext(
        network_id=net.net_hash,
        tls_hash=net.tls_hash,
        feature_schema=memory.feature_schema,
        objective_version=OBJECTIVE_VERSION,
        model_version=MODEL_VERSION,
        horizon_s=0,
        interval_s=interval_s,
        step_length_s=scenario.step_length_s,
        sim_duration_s=scenario.duration_s,
        decision_time_s=decision_time_s,
        demand_scale=scenario.demand_scale,
        junction_id=junction_id,
        demand_pattern=scenario.pattern,
    )
    matches = memory.search(
        vector,
        context,
        k=settings.memory_top_k,
        threshold=settings.memory_similarity_threshold,
        demand_tolerance=settings.memory_demand_tolerance,
    ) if use_memory else []

    evaluated: dict[tuple, dict] = {}
    runs = [base]

    def evaluate(intervention: Intervention, origin: str, index: int, total: int) -> dict:
        result = runner.run(
            scenario,
            intervention,
            activate_at_s=decision_time_s,
            metrics_from_s=decision_time_s,
            collect_observations=True,
            interval_s=interval_s,
            edge_speed_limits=speed_limits,
            stop_event=stop_event,
            progress=lambda fraction: tick(0.25 + 0.7 * ((index + fraction) / total), f"Testing {origin} signal plan"),
        )
        runs.append(result)
        evaluation = evaluate_candidate(
            objective,
            base.metrics,
            base.junction_queues,
            result.metrics,
            result.junction_queues,
            junction_id,
            [neighbor for neighbor in net.neighbors(junction_id) if neighbor in net.tls_ids],
        )
        record = {
            "intervention": intervention.to_dict(),
            "origin": origin,
            "metrics": result.metrics,
            "junction_queues": result.junction_queues,
            "runtime_s": round(result.runtime_s, 3),
            **evaluation,
        }
        evaluated[intervention.key()] = {"record": record, "run": result}
        return record

    selected = None
    selected_origin = "search"
    memory_info = {
        "enabled": use_memory,
        "outcome": "disabled" if not use_memory else ("empty" if memory.count() == 0 else "miss"),
        "matches": [match.to_dict() for match in matches],
    }
    accepted = [match for match in matches if match.accepted]
    if accepted:
        match = accepted[0]
        intervention = Intervention.from_dict(match.experience["intervention"])
        verified = evaluate(intervention, "memory", 0, max(1, len(candidates)))
        passed = verified["valid"] and verified["improvement"] >= objective.min_improvement
        memory.mark_reuse(match.experience["experience_id"], verified=passed)
        if passed:
            selected = evaluated[intervention.key()]
            selected_origin = "memory_verified"
            memory_info["outcome"] = "reused"
            memory_info["experience_id"] = match.experience["experience_id"]
        else:
            memory_info["outcome"] = "failed_verification"
            memory_info["verification_failure"] = verified["violations"] or [
                f"Improvement {verified['improvement'] * 100:.1f}% did not meet the "
                f"{objective.min_improvement * 100:.1f}% minimum."
            ]

    stored_id = None
    if selected is None:
        total = len(candidates)
        for index, intervention in enumerate(candidates):
            if intervention.key() in evaluated:
                continue
            evaluate(intervention, "search", index, total)
        valid = [item for item in evaluated.values() if item["record"]["valid"]]
        pool = valid if valid else list(evaluated.values())
        best = max(pool, key=lambda item: item["record"]["improvement"]) if pool else None
        if best and best["record"]["valid"] and best["record"]["improvement"] >= objective.min_improvement:
            selected = best
        if store_experience and best:
            best_record = best["record"]
            stored_id = memory.add({
                "network_id": net.net_hash,
                "tls_hash": net.tls_hash,
                "scenario_id": scenario.scenario_id,
                "feature_schema": memory.feature_schema,
                "objective_version": OBJECTIVE_VERSION,
                "model_version": MODEL_VERSION,
                "horizon_s": 0,
                "interval_s": interval_s,
                "step_length_s": scenario.step_length_s,
                "sim_duration_s": scenario.duration_s,
                "decision_time_s": decision_time_s,
                "demand_pattern": scenario.pattern,
                "demand_scale": scenario.demand_scale,
                "junction_id": junction_id,
                "vector": vector.tolist(),
                "intervention": best_record["intervention"],
                "baseline_metrics": base.metrics,
                "result_metrics": best_record["metrics"],
                "improvement": float(best_record["improvement"]),
                "improved": bool(best_record["valid"] and best_record["improvement"] >= objective.min_improvement),
                "search_runtime_s": float(sum(run.runtime_s for run in runs)),
                "runs_used": len(runs),
                "provenance": "bengaluru_tomtom_conditioned_sumo",
                "config": {"objective": objective.to_dict(), "tomtom_speed_constraints_applied": tomtom_matches},
            })

    selected_run = selected["run"] if selected else base
    chosen_plan = selected["record"] if selected else None
    run_id = selected_run.run_id
    twin.sync_observations(
        selected_run.obs_times,
        selected_run.observations,
        source="tomtom_conditioned_sumo",
        scenario={
            **scenario.to_dict(),
            "junction_id": junction_id,
            "tomtom_speed_constraints_applied": tomtom_matches,
            "selected_plan_origin": selected_origin if chosen_plan else "no_change",
            "experience_id": memory_info.get("experience_id") or stored_id,
        },
        tls_states=selected_run.tls_states,
        tls_programs=selected_run.tls_programs,
        run_id=run_id,
    )
    twin.set_intervention(
        chosen_plan["intervention"] if chosen_plan else None,
        "recommended_simulated" if chosen_plan else "no_beneficial_change_found",
        {"source": selected_origin, "improvement": chosen_plan["improvement"] if chosen_plan else None,
         "experience_id": memory_info.get("experience_id") or stored_id},
    )
    snapshot = twin.snapshot()
    tick(1.0, "Bengaluru Digital Twin synchronized")
    return {
        "source": "bengaluru_tomtom_sumo_scenario",
        "network_id": net.net_hash,
        "run_id": run_id,
        "junction_id": junction_id,
        "scenario": scenario.to_dict(),
        "tomtom_speed_constraints_applied": tomtom_matches,
        "baseline": base.summary(),
        "selected": chosen_plan,
        "selected_origin": selected_origin if chosen_plan else "no_change",
        "candidates": [item["record"] for item in evaluated.values()],
        "memory": memory_info,
        "experience_id": memory_info.get("experience_id") or stored_id,
        "experience_stored": stored_id is not None,
        "cost": {"sumo_runs": len(runs), "sumo_seconds": round(sum(run.runtime_s for run in runs), 3)},
        "digital_twin_updated": True,
        "edges": [
            {"id": edge["id"], "ci": edge["ci"], "level": edge["level"],
             "pred_ci": edge["pred_ci"], "pred_level": edge["pred_level"],
             "shape": net.edge_latlon_shape(edge["id"], 0, 0)}
            for edge in snapshot["edges"]
        ],
        "notice": (
            "Fresh TomTom speeds constrained matching OSM SUMO roads. SUMO generated vehicles; "
            "the selected signal plan was evaluated in simulation only and the selected SUMO state "
            "updated the Bengaluru Digital Twin. Compatible Bengaluru memories are re-verified in SUMO. "
            "The route-ranking step uses this Twin state on matched roads only; it is not live signal control."
        ),
    }
