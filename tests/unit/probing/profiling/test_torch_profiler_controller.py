"""Unit tests for ProfilerController finalize and status."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from unittest.mock import MagicMock

import pytest

from probing.profiling.torch_profiler.controller import ProfilerController
from probing.profiling.torch_profiler.session_store import get_session_store


@dataclass
class _FakeEvent:
    key: str
    self_cuda_time_total: int = 0
    self_cpu_time_total: int = 0
    cuda_time_total: int = 0
    cpu_time_total: int = 0
    count: int = 1


def _mock_profiler(events: list[_FakeEvent]) -> MagicMock:
    profiler = MagicMock()
    profiler.key_averages.return_value = events
    profiler.__exit__ = MagicMock(return_value=None)
    return profiler


def test_finalize_materializes_sql_rows(monkeypatch):
    monkeypatch.setattr(
        "probing.profiling.torch_profiler.adaptor.row_fields",
        lambda _snap=None: {
            "local_step": 3,
            "global_step": 3,
            "rank": 0,
            "world_size": 1,
        },
    )
    monkeypatch.setattr(
        "probing.profiling.torch_profiler.adaptor.current_role",
        lambda: "",
    )
    ctrl = ProfilerController()
    ctrl._profiler = _mock_profiler([_FakeEvent("aten::mm", self_cpu_time_total=42)])
    ctrl._running = True
    ctrl._started_at_us = 0
    ctrl._trigger = "unit"
    ctrl._step_count = 1

    capture_id = ctrl._finalize_capture(status="completed")
    assert capture_id is not None
    store = get_session_store()
    assert len(store.captures()) == 1
    assert store.captures()[0].capture_id == capture_id
    assert len(store.hotspots()) == 1
    assert store.captures()[0].status == "completed"
    assert ctrl.is_running is False


def test_finalize_is_idempotent(monkeypatch):
    monkeypatch.setattr(
        "probing.profiling.torch_profiler.adaptor.row_fields",
        lambda _snap=None: {
            "local_step": 1,
            "global_step": 1,
            "rank": 0,
            "world_size": 1,
        },
    )
    monkeypatch.setattr(
        "probing.profiling.torch_profiler.adaptor.current_role",
        lambda: "",
    )
    ctrl = ProfilerController()
    ctrl._profiler = _mock_profiler([_FakeEvent("aten::mm", self_cpu_time_total=10)])
    ctrl._running = True
    ctrl._started_at_us = 0
    ctrl._trigger = "unit"
    ctrl._step_count = 1

    first = ctrl._finalize_capture(status="completed")
    second = ctrl._finalize_capture(status="completed")
    assert second == first
    assert len(get_session_store().captures()) == 1


def test_stop_when_idle_returns_latest_capture(monkeypatch):
    monkeypatch.setattr(
        "probing.profiling.torch_profiler.adaptor.row_fields",
        lambda _snap=None: {
            "local_step": 1,
            "global_step": 1,
            "rank": 0,
            "world_size": 1,
        },
    )
    monkeypatch.setattr(
        "probing.profiling.torch_profiler.adaptor.current_role",
        lambda: "",
    )
    ctrl = ProfilerController()
    ctrl._profiler = _mock_profiler([_FakeEvent("aten::mm", self_cpu_time_total=5)])
    ctrl._running = True
    ctrl._started_at_us = 0
    ctrl._trigger = "unit"
    ctrl._step_count = 1
    expected = ctrl._finalize_capture(status="completed")

    assert ctrl.stop() == expected
    assert ctrl.stop() == expected


def test_status_reflects_controller(monkeypatch):
    import torch.optim.optimizer as torch_optim

    mock_profile = MagicMock()
    monkeypatch.setattr(
        "probing.profiling.torch_profiler.controller.HAS_TORCH",
        True,
    )
    mock_torch = MagicMock()
    mock_torch.cuda.is_available.return_value = False
    mock_torch.profiler.profile.return_value = mock_profile
    monkeypatch.setattr("probing.profiling.torch_profiler.controller.torch", mock_torch)
    monkeypatch.setattr(
        torch_optim,
        "register_optimizer_step_post_hook",
        MagicMock(return_value=1),
    )

    ctrl = ProfilerController()
    ctrl.start(steps=2, trigger="test")
    status = ctrl.status()
    assert status["running"] is True
    assert status["steps_target"] == 2
    assert status["trigger"] == "test"


def test_double_start_raises(monkeypatch):
    import torch.optim.optimizer as torch_optim

    mock_profile = MagicMock()
    monkeypatch.setattr(
        "probing.profiling.torch_profiler.controller.HAS_TORCH",
        True,
    )
    mock_torch = MagicMock()
    mock_torch.cuda.is_available.return_value = False
    mock_torch.profiler.profile.return_value = mock_profile
    monkeypatch.setattr("probing.profiling.torch_profiler.controller.torch", mock_torch)
    monkeypatch.setattr(
        torch_optim,
        "register_optimizer_step_post_hook",
        MagicMock(return_value=1),
    )

    ctrl = ProfilerController()
    ctrl.start(steps=1, trigger="a")
    with pytest.raises(RuntimeError, match="already running"):
        ctrl.start(steps=1, trigger="b")


def test_inference_starts_without_optimizer_and_exports(monkeypatch, tmp_path):
    torch = pytest.importorskip("torch")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    ctrl = ProfilerController()
    timeline = tmp_path / "inference.json"
    matrix = torch.ones(4, 4)

    ctrl.start_inference(trigger="inference/unit")
    try:
        with pytest.raises(RuntimeError, match="already running"):
            ctrl.start(steps=1)
        with ThreadPoolExecutor(max_workers=1) as executor:
            with pytest.raises(RuntimeError, match="thread that started"):
                executor.submit(ctrl.stop_inference).result()
        assert ctrl.is_running
        with torch.inference_mode():
            torch.mm(matrix, matrix)
    finally:
        capture_id = ctrl.stop_inference(timeline_path=str(timeline))

    capture, = get_session_store().captures()
    assert capture.capture_id == capture_id
    assert capture.trigger == "inference/unit"
    assert capture.steps_profiled == 0
    assert capture.status == "completed"
    assert any(row.bucket_name == "aten::mm" for row in get_session_store().hotspots())
    assert not get_session_store().scope_hotspots()
    assert '"traceEvents"' in timeline.read_text(encoding="utf-8")
    assert not ctrl.is_running
    with pytest.raises(RuntimeError, match="no inference capture"):
        ctrl.stop_inference()


def test_failed_inference_allows_another_capture(monkeypatch):
    torch = pytest.importorskip("torch")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    ctrl = ProfilerController()
    ctrl.start_inference()
    capture_id = ctrl.stop_inference(error="inference failed")
    capture, = get_session_store().captures()
    assert capture.capture_id == capture_id
    assert capture.status == "failed"
    assert capture.error == "inference failed"

    ctrl.start_inference()
    assert ctrl.stop_inference() != capture_id


def test_scope_capture_reuses_export_and_does_not_affect_next_window(monkeypatch, tmp_path):
    torch = pytest.importorskip("torch")
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    ctrl = ProfilerController()
    path = tmp_path / "scopes.json"
    inputs = torch.ones(2, 2)

    ctrl.start_inference(scope_prefix="layers/")
    try:
        with torch.profiler.record_function("layers/example"):
            torch.mm(inputs, inputs)
    finally:
        capture_id = ctrl.stop_inference(timeline_path=str(path))

    assert json.loads(path.read_text(encoding="utf-8"))["traceEvents"]
    store = get_session_store()
    assert any(
        row.capture_id == capture_id and row.bucket_name == "aten::mm"
        for row in store.scope_hotspots()
    )
    n_scoped_rows = len(store.scope_hotspots())

    ctrl.start_inference()
    try:
        with torch.profiler.record_function("layers/example"):
            torch.mm(inputs, inputs)
    finally:
        ctrl.stop_inference()
    assert len(store.scope_hotspots()) == n_scoped_rows
