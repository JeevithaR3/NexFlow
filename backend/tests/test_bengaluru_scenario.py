import numpy as np

from app.core.config import Settings
from app.digital_twin.twin import DigitalTwin
from app.experience_memory.memory import ExperienceMemory
from app.models.db import Database
from app.services.bengaluru_scenario import run_bengaluru_scenario
from app.sumo.collector import F_HALT, F_SPEED, FEATURES
from app.sumo.runner import RunResult
from app.sumo.scenario import ScenarioConfig


class StubRunner:
    def __init__(self, net, interval_s):
        self.net = net
        self.interval_s = interval_s
        self.calls = 0

    def run(self, scenario, intervention=None, **kwargs):
        self.calls += 1
        count = scenario.duration_s // self.interval_s
        observations = np.zeros((count, self.net.n_edges, len(FEATURES)), dtype=np.float32)
        ratio = 0.7 if intervention is None else 0.8
        observations[:, :, F_SPEED] = np.array([edge.speed for edge in self.net.edges]) * ratio
        observations[:, :, F_HALT] = 2 if intervention is None else 1
        target = self.net.tls_ids[0]
        metrics = {
            "avg_wait_s": 100 if intervention is None else 80,
            "avg_travel_time_s": 200,
            "queue_proxy_veh": 20,
            "throughput_veh": 100,
            "total_departed": 100,
        }
        queues = {junction: (10 if intervention is None else 8) for junction in self.net.tls_ids}
        return RunResult(
            run_id=f"stub-{self.calls}",
            scenario=scenario.to_dict(),
            intervention=intervention.to_dict() if intervention else None,
            metrics=metrics,
            junction_queues=queues,
            obs_times=[(index + 1) * self.interval_s for index in range(count)],
            observations=observations,
            tls_states={},
            tls_programs={},
            runtime_s=0.1,
            sim_steps=scenario.duration_s,
        )


def test_bengaluru_scenario_stores_and_reuses_only_verified_network_experience(net, tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        database_url=f"sqlite:///{(tmp_path / 'db.sqlite').as_posix()}",
        scenario_duration_s=1260,
        decision_time_s=540,
    )
    db = Database(settings.db_url)
    memory = ExperienceMemory(
        db, tmp_path / "bengaluru-memory", net, feature_schema="bengaluru-current-v1"
    )
    twin = DigitalTwin(net, settings.window, tmp_path / "twin.json")
    runner = StubRunner(net, settings.interval_s)
    scenario = ScenarioConfig("balanced", 1.0, 7, settings.scenario_duration_s)

    first = run_bengaluru_scenario(
        net, runner, twin, memory, settings, scenario, net.tls_ids[0], {}, [],
        use_memory=True, store_experience=True,
    )
    calls_after_search = runner.calls
    second = run_bengaluru_scenario(
        net, runner, twin, memory, settings, scenario, net.tls_ids[0], {}, [],
        use_memory=True, store_experience=True,
    )

    assert first["experience_stored"] is True
    assert first["digital_twin_updated"] is True
    assert first["selected"] is not None
    assert second["memory"]["outcome"] == "reused"
    assert second["selected_origin"] == "memory_verified"
    assert runner.calls - calls_after_search == 2  # baseline plus re-verification of the remembered plan
    assert memory.stats()["verified_reuses"] == 1
    assert memory.feature_schema == "bengaluru-current-v1"
    assert twin.snapshot()["scenario"]["selected_plan_origin"] == "memory_verified"
    db.dispose()
