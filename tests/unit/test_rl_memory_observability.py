"""Unit tests for the RL memory-observability additions."""

from __future__ import annotations

from types import SimpleNamespace

from probing.ext.engines import lmdeploy as lmdeploy_mod
from probing.ext.engines import scraper as scraper_mod


class _FakeMetric:
    rows: list[dict] = []

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def save(self) -> None:
        self.__class__.rows.append(self.kwargs)


class _FakeTailer:
    def poll(self, _rank: int):
        return [
            {
                "ts": "2026-11-17 06:16:38",
                "dp": 0,
                "in_thr": 7.4,
                "out_thr": 7.5,
                "succeeded": 0,
                "failed": 0,
                "routed": 1,
                "server_waiting": 0,
                "running": 1,
                "engine_waiting": 0,
                "kv_pct": 12.5,
            }
        ]


def test_lmdeploy_metric_names_are_not_double_prefixed(monkeypatch):
    _FakeMetric.rows = []
    monkeypatch.setattr(lmdeploy_mod, "_tailer_for", lambda _path: _FakeTailer())
    monkeypatch.setattr(scraper_mod, "InferenceEngineMetric", _FakeMetric)

    registration = SimpleNamespace(
        engine_id="lmdeploy-dp0",
        router_addr="log:///tmp/fake.log",
        labels={"dp": "0"},
    )
    lmdeploy_mod.scrape_lmdeploy_engine(registration)

    names = [row["metric_name"] for row in _FakeMetric.rows]
    assert "normalized.queue_depth" in names
    assert "normalized.kv_cache_usage_ratio" in names
    assert not any(name.startswith("normalized.normalized.") for name in names)


def test_worker_runtime_env_strips_driver_port(monkeypatch):
    monkeypatch.setenv("PROBING", "1")
    monkeypatch.setenv("PROBING_PORT", "18081")
    monkeypatch.setenv("PROBING_SERVER_ADDR", "0.0.0.0:18081")
    monkeypatch.setenv("PROBING_ORIGINAL", "1")

    from probing.ext.ray import worker_runtime_env

    env = worker_runtime_env()
    assert env["PROBING"] == "1"
    assert "PROBING_PORT" not in env
    assert "PROBING_SERVER_ADDR" not in env
    assert "PROBING_ORIGINAL" not in env
    assert env["PROBING_GPU_SAMPLE_MS"] == "0"


def test_worker_runtime_env_explicit_extra_env_wins(monkeypatch):
    monkeypatch.setenv("PROBING", "1")

    from probing.ext.ray import worker_runtime_env

    env = worker_runtime_env({"PROBING_GPU_SAMPLE_MS": "60000"})
    assert env["PROBING_GPU_SAMPLE_MS"] == "60000"


def test_ray_store_row_maps_driver_stats():
    from probing.ext.ray import RAY_STORE_FIELDS, _store_row

    stats = SimpleNamespace(
        object_store_bytes_used=1,
        object_store_bytes_avail=2,
        spilled_bytes_total=3,
        spilled_objects_total=4,
        restored_bytes_total=5,
        num_local_objects=6,
        num_object_store_primary_copies=7,
        object_pulls_queued=8,
        cumulative_created_bytes=9,
    )
    row = _store_row(100, "host", "node", stats)
    assert len(row) == len(RAY_STORE_FIELDS)
    assert row == [100, "host", "node", 1, 2, 3, 4, 5, 6, 7, 8, 9]


def test_actor_class_from_process_title():
    from probing.ext.ray import (
        RAY_ACTOR_INFRA_CLASSES,
        actor_class_from_process_title,
    )

    assert (
        actor_class_from_process_title("ray::TrainingWorker.__init__")
        == "TrainingWorker"
    )
    assert (
        actor_class_from_process_title("ray::RolloutController") == "RolloutController"
    )
    assert actor_class_from_process_title("python train.py") == ""
    assert "IDLE" in RAY_ACTOR_INFRA_CLASSES


def test_sidecar_patterns_default_and_env(monkeypatch):
    from probing.ext.sidecar import DEFAULT_SIDECAR_PATTERNS, sidecar_patterns

    assert sidecar_patterns() == DEFAULT_SIDECAR_PATTERNS == ("mooncake",)

    monkeypatch.setenv("PROBING_SIDECAR_MEMORY_PROCESSES", "Mooncake-Store, , etcd")
    assert sidecar_patterns() == ("mooncake-store", "etcd")

    monkeypatch.setenv("PROBING_SIDECAR_MEMORY_PROCESSES", "   ")
    assert sidecar_patterns() == ("mooncake",)

    # An explicit empty list disables the sidecar scan.
    monkeypatch.setenv("PROBING_SIDECAR_MEMORY_PROCESSES", ",")
    assert sidecar_patterns() == ()


def test_classify_sidecar_matches_cmdline_and_name():
    from probing.ext.sidecar import classify_sidecar

    assert (
        classify_sidecar(
            ["/opt/mooncake/bin/mooncake-store", "--master", "127.0.0.1:50051"],
            "mooncake-store",
        )
        == "mooncake-store"
    )
    assert (
        classify_sidecar(["python", "-m", "mooncake.store.service"], "python")
        == "mooncake.store.service"
    )
    assert (
        classify_sidecar(
            ["python", "/srv/rl/mooncake_master.py", "--port", "9000"], "python"
        )
        == "mooncake_master"
    )
    # No pattern hit -> not a sidecar; Ray workers stay actor rows.
    assert classify_sidecar(["python", "train.py"], "python") == ""
    assert (
        classify_sidecar(["ray::TrainingWorker.__init__"], "ray::TrainingWorker") == ""
    )
