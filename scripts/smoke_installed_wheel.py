#!/usr/bin/env python3
"""Smoke-test an installed probing wheel through its public CLI and site hook."""

from __future__ import annotations

import importlib.metadata
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

_CLI_VERSION = re.compile(r"probing-cli\s+(\S+)")


def parse_cli_version(output: str) -> str:
    """Read the version from the first non-empty CLI output line."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    match = _CLI_VERSION.fullmatch(lines[0]) if lines else None
    if match is None:
        raise ValueError(f"unexpected probing --version output: {output!r}")
    return match.group(1)


def versions_compatible(distribution: str, module: str, cli: str) -> bool:
    """CLI carries the full distribution version; the Python module carries its base."""
    return cli == distribution and module == distribution.split("+", 1)[0]


def find_startup_errors(output: str) -> list[str]:
    """Return known startup incompatibilities instead of hiding them in logs."""
    return [
        line for line in output.splitlines() if "Unsupported option: original" in line
    ]


def _cli_path() -> str:
    # Preserve the virtualenv symlink path: resolving it would move the search
    # to the base interpreter and miss the CLI installed in the virtualenv.
    executable = Path(sys.executable).parent / (
        "probing.exe" if os.name == "nt" else "probing"
    )
    if executable.is_file():
        return str(executable)
    discovered = shutil.which("probing")
    if discovered is None:
        raise RuntimeError("probing CLI was not installed next to the active Python")
    return discovered


def main() -> int:
    distribution = importlib.metadata.version("probing")
    import probing

    try:
        cli_path = _cli_path()
        cli_result = subprocess.run(
            [cli_path, "--version"], text=True, capture_output=True, check=False
        )
        if cli_result.returncode != 0:
            print(cli_result.stdout, file=sys.stderr)
            print(cli_result.stderr, file=sys.stderr)
            return cli_result.returncode
        cli_version = parse_cli_version(cli_result.stdout)
        if not versions_compatible(distribution, probing.VERSION, cli_version):
            print(
                "error: version mismatch: "
                f"distribution={distribution}, module={probing.VERSION}, cli={cli_version}",
                file=sys.stderr,
            )
            return 1

        startup = subprocess.run(
            [sys.executable, "-c", "import probing"],
            text=True,
            capture_output=True,
            check=False,
            env={**os.environ, "PROBING": "1"},
        )
        errors = find_startup_errors(startup.stdout + "\n" + startup.stderr)
        if startup.returncode != 0 or errors:
            print(startup.stdout, file=sys.stderr)
            print(startup.stderr, file=sys.stderr)
            for error in errors:
                print(f"error: startup incompatibility: {error}", file=sys.stderr)
            return startup.returncode or 1
    except (RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(
        f"ok: probing distribution={distribution}, "
        f"module={probing.VERSION}, cli={cli_version}; startup smoke passed"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
