"""Classify non-actor sidecar services for the ``rl.actor_memory`` sampler.

RL jobs co-locate services that own large host-memory pools but are neither
Ray actors nor driver children -- the Mooncake Store daemon holding the
disaggregated KV/state pool is the main example. The driver-side
``examples/rl/actor_mem_sampler.py`` scans for them with psutil so
``/memory/host`` shows the pool's RSS/USS/PSS next to the actors, written
with ``state='SERVICE'`` to tell services apart from ``ALIVE`` actors.
"""

from __future__ import annotations

import os
import re

DEFAULT_SIDECAR_PATTERNS = ("mooncake",)

_PATTERN_ENV = "PROBING_SIDECAR_MEMORY_PROCESSES"

_INVALID_CLASS_CHARS = re.compile(r"[^0-9A-Za-z_.-]+")


def sidecar_patterns() -> tuple[str, ...]:
    """Lower-case substrings matched against each process's cmdline and name.

    ``PROBING_SIDECAR_MEMORY_PROCESSES`` overrides the default (a comma-
    separated list); blank entries are dropped. Unset or whitespace-only
    values keep the default; a set value with no entries (e.g. ``,``)
    disables the scan.
    """

    raw = os.environ.get(_PATTERN_ENV, "")
    if not raw.strip():
        return DEFAULT_SIDECAR_PATTERNS
    parts = [part.strip().lower() for part in raw.split(",")]
    return tuple(part for part in parts if part)


def classify_sidecar(
    cmdline: list[str] | None,
    name: str,
    patterns: tuple[str, ...] | None = None,
) -> str:
    """Return a display class when the process matches a sidecar pattern.

    Any cmdline token (or the process name) containing a pattern qualifies;
    the class comes from that token's basename with ``.py``-style suffixes
    stripped: ``/opt/mooncake/bin/mooncake-store`` -> ``mooncake-store``,
    ``python -m mooncake.store.service`` -> ``mooncake.store.service``.
    Returns an empty string when nothing matches.
    """

    if patterns is None:
        patterns = sidecar_patterns()
    tokens = list(cmdline or [])
    if name:
        tokens.append(name)
    for token in tokens:
        lowered = (token or "").lower()
        if not any(pattern in lowered for pattern in patterns):
            continue
        label = token.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        for suffix in (".py", ".pyc", ".pyo"):
            if label.endswith(suffix):
                label = label[: -len(suffix)]
                break
        label = _INVALID_CLASS_CHARS.sub("-", label).strip("-.")
        if label:
            return label
    return ""
