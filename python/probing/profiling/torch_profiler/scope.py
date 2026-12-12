"""Attribute Kineto CPU ops and CUDA kernels to opt-in record_function scopes."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from operator import itemgetter
from typing import Any, Optional

from .session_store import ScopeHotspotRecord


@dataclass(frozen=True)
class _Scope:
    id: int
    name: str
    start: float
    duration: float


def _associate(
    scopes: dict[int, Optional[_Scope]],
    event_id: Optional[int],
    scope: Optional[_Scope],
) -> None:
    if event_id not in (None, 0, -1) and scopes.setdefault(event_id, scope) != scope:
        scopes[event_id] = None


def attribute_scopes(
    events: list[dict[str, Any]], prefix: str, capture_id: str, *, max_rows: int
) -> tuple[list[ScopeHotspotRecord], bool]:
    """Group by invocation; nested events belong to the innermost matching scope."""
    annotations = sorted(
        (
            event
            for event in events
            if event.get("ph") == "X"
            and event.get("cat") == "user_annotation"
            and event["name"].startswith(prefix)
        ),
        key=lambda event: (event["ts"], -event["dur"]),
    )
    if not annotations:
        return [], False

    scopes_by_thread = defaultdict(list)
    for scope_id, event in enumerate(annotations, 1):
        scopes_by_thread[event["pid"], event["tid"]].append(
            _Scope(scope_id, event["name"], event["ts"], event["dur"])
        )

    cpu_events = defaultdict(list)
    for event in events:
        if event.get("ph") == "X" and event.get("cat") in {
            "cpu_op",
            "cuda_runtime",
            "cuda_driver",
        }:
            cpu_events[event["pid"], event["tid"]].append(event)

    rows: dict[tuple[int, str, str], ScopeHotspotRecord] = {}
    truncated = False

    def count(scope: _Scope, event: dict[str, Any]) -> None:
        nonlocal truncated
        kind, name = event["cat"], event["name"]
        key = (scope.id, kind, name)
        row = rows.get(key)
        if row is None:
            if len(rows) >= max_rows:
                truncated = True
                return
            row = ScopeHotspotRecord(
                capture_id,
                scope.id,
                scope.name,
                scope.start,
                scope.duration,
                kind,
                name,
            )
            rows[key] = row
        row.calls += 1
        row.total_us += event["dur"]

    launches: dict[int, Optional[_Scope]] = {}
    external: dict[int, Optional[_Scope]] = {}
    for thread, thread_events in cpu_events.items():
        scopes = iter(scopes_by_thread.get(thread, ()))
        upcoming = next(scopes, None)
        active: list[_Scope] = []
        for event in sorted(thread_events, key=itemgetter("ts")):
            ts = event["ts"]
            while upcoming is not None and upcoming.start <= ts:
                active.append(upcoming)
                upcoming = next(scopes, None)
            while active and ts >= active[-1].start + active[-1].duration:
                active.pop()
            scope = active[-1] if active else None
            args = event.get("args", {})
            if event["cat"] == "cpu_op":
                _associate(external, args.get("External id"), scope)
                if scope is not None:
                    count(scope, event)
            else:
                _associate(launches, args.get("correlation"), scope)

    for event in events:
        if event.get("ph") == "X" and event.get("cat") == "kernel":
            args = event.get("args", {})
            # A known launch outside the selected scopes takes precedence over
            # an external ID; execution can be asynchronous on another track.
            scope = launches.get(
                args.get("correlation"), external.get(args.get("External id"))
            )
            if scope is not None:
                count(scope, event)

    return list(rows.values()), truncated
