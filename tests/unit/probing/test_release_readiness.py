"""Release metadata and installed-wheel smoke-test contracts."""

from __future__ import annotations

import importlib.util
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10: tomllib is only in 3.11+
    import toml as tomllib

import pytest

ROOT = Path(__file__).resolve().parents[3]


def test_project_urls_point_to_deeplink_org() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["urls"] == {
        "Homepage": "https://github.com/DeepLink-org/probing",
        "Repository": "https://github.com/DeepLink-org/probing",
        "Documentation": "https://github.com/DeepLink-org/probing",
        "Issues": "https://github.com/DeepLink-org/probing/issues",
    }

    cargo = (ROOT / "Cargo.toml").read_text(encoding="utf-8")
    assert 'repository = "https://github.com/DeepLink-org/probing"' in cargo
    assert 'homepage = "https://github.com/DeepLink-org/probing"' in cargo
    assert "github.com/reiase/probing" not in cargo


def test_workspace_declares_verified_rust_floor() -> None:
    cargo = tomllib.loads((ROOT / "Cargo.toml").read_text(encoding="utf-8"))
    assert cargo["workspace"]["package"]["rust-version"] == "1.95"


def _load_installed_wheel_smoke():
    path = ROOT / "scripts" / "smoke_installed_wheel.py"
    spec = importlib.util.spec_from_file_location("smoke_installed_wheel_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_version_parser_accepts_stable_and_nightly_output() -> None:
    smoke = _load_installed_wheel_smoke()
    assert smoke.parse_cli_version("probing-cli 0.2.5\n") == "0.2.5"
    assert (
        smoke.parse_cli_version(
            "probing-cli 0.2.5+g141.643e634\nBuild Timestamp: now\n"
        )
        == "0.2.5+g141.643e634"
    )


def test_cli_version_parser_rejects_unexpected_output() -> None:
    smoke = _load_installed_wheel_smoke()
    with pytest.raises(ValueError, match="unexpected probing --version output"):
        smoke.parse_cli_version("probing 0.2.4\n")


def test_distribution_and_module_versions_accept_stable_and_nightly() -> None:
    smoke = _load_installed_wheel_smoke()
    assert smoke.versions_compatible("0.2.5", "0.2.5", "0.2.5")
    assert smoke.versions_compatible(
        "0.2.5+g141.643e634", "0.2.5", "0.2.5+g141.643e634"
    )
    assert not smoke.versions_compatible("0.2.4", "0.2.4", "0.2.1")
    assert not smoke.versions_compatible("0.2.5+g1", "0.2.4", "0.2.5+g1")


def test_known_original_setting_error_is_not_accepted() -> None:
    smoke = _load_installed_wheel_smoke()
    output = "log ERROR Unsupported option: original"
    assert smoke.find_startup_errors(output) == [output]
    assert smoke.find_startup_errors("Activating probing") == []


def test_unix_only_imports_are_platform_gated() -> None:
    base = ROOT / "probing" / "extensions" / "python" / "src" / "features"
    for relative in ("stacktrace/capture.rs", "stacktrace/tracers/pprof.rs"):
        content = (base / relative).read_text(encoding="utf-8")
        assert "#[cfg(unix)]\nuse nix::libc;" in content
        assert "#[cfg_attr(not(unix), allow(unused_imports))]\nuse core::ffi" in content

    snapshot = (base / "crash" / "memory_snapshot.rs").read_text(encoding="utf-8")
    assert (
        '#[cfg(any(target_os = "linux", target_os = "macos"))]\nuse nix::libc;'
        in snapshot
    )


def test_vendored_version_scanner_uses_qualified_logger() -> None:
    path = (
        ROOT
        / "probing/extensions/python/src/features/stacktrace/spy/python_bindings/version.rs"
    )
    content = path.read_text(encoding="utf-8")
    assert 'log::error!("32-bit python is not yet supported on windows!' in content


def test_cli_path_preserves_virtualenv_python_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    smoke = _load_installed_wheel_smoke()
    tools = tmp_path / "tools"
    venv_bin = tmp_path / "venv" / "bin"
    tools.mkdir()
    venv_bin.mkdir(parents=True)
    base_python = tools / "python"
    base_python.write_text("", encoding="utf-8")
    python_link = venv_bin / "python"
    try:
        python_link.symlink_to(base_python)
    except OSError as error:
        pytest.skip(f"symlinks unavailable: {error}")
    cli = venv_bin / "probing.exe" if smoke.os.name == "nt" else venv_bin / "probing"
    cli.write_text("", encoding="utf-8")
    monkeypatch.setattr(smoke.sys, "executable", str(python_link))
    monkeypatch.setattr(smoke.shutil, "which", lambda _name: None)

    assert smoke._cli_path() == str(cli)
