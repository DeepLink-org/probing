"""Tests for scope attribution before profiler event aggregation."""

import pytest

from probing.profiling.torch_profiler.scope import attribute_scopes


def _event(cat, name, ts, dur=1, *, pid=2, tid=3, **args):
    return dict(ph="X", cat=cat, name=name, ts=ts, dur=dur, pid=pid, tid=tid, args=args)


def test_attributes_nested_and_repeated_scopes_and_async_kernels():
    events = [
        _event(
            "kernel", "async", 300, 2.5, pid=0, correlation=20, **{"External id": 9}
        ),
        _event("kernel", "fallback", 350, 1.5, pid=0, **{"External id": 8}),
        _event("kernel", "unlinked", 26, pid=0),
        _event("kernel", "outside", 29, pid=0, correlation=21, **{"External id": 8}),
        _event("user_annotation", "layer/0", 10, 30),
        _event("user_annotation", "layer/1", 20, 10),
        _event("user_annotation", "layer/1", 50, 10),
        _event("user_annotation", "other", 25, 1),
        _event("cpu_op", "aten::mm", 21, 2, **{"External id": 8}),
        _event("cuda_runtime", "cudaLaunchKernel", 22, correlation=20),
        _event("cuda_runtime", "cudaLaunchKernel", 22, tid=4, correlation=21),
        _event("cpu_op", "aten::add", 30, **{"External id": 9}),
        _event("cpu_op", "aten::mm", 51, 2),
        _event("cpu_op", "aten::mm", 53, 3),
    ]
    rows, truncated = attribute_scopes(events, "layer/", "capture", max_rows=100)

    assert not truncated
    assert {
        (r.scope_id, r.scope_name, r.bucket_kind, r.bucket_name, r.calls, r.total_us)
        for r in rows
    } == {
        (1, "layer/0", "cpu_op", "aten::add", 1, 1),
        (2, "layer/1", "cpu_op", "aten::mm", 1, 2),
        (2, "layer/1", "kernel", "async", 1, 2.5),
        (2, "layer/1", "kernel", "fallback", 1, 1.5),
        (3, "layer/1", "cpu_op", "aten::mm", 2, 5),
    }
    assert all(r.capture_id == "capture" for r in rows)


def test_limits_rows_but_counts_retained_buckets():
    rows, truncated = attribute_scopes(
        [
            _event("user_annotation", "layer/0", 1, 20),
            _event("cpu_op", "aten::mm", 2),
            _event("cpu_op", "aten::add", 3),
            _event("cpu_op", "aten::mm", 4),
        ],
        "layer/",
        "capture",
        max_rows=1,
    )
    assert truncated
    (row,) = rows
    assert row.bucket_name == "aten::mm"
    assert row.calls == 2


@pytest.mark.parametrize("prefix", ["block/", "decoder/custom/"])
def test_unmarked_traces_return_no_rows(prefix):
    assert attribute_scopes(
        [_event("cpu_op", "aten::mm", 2)], prefix, "id", max_rows=1
    ) == ([], False)
