"""Exercise Python packaging from tracked sources without pre-generated schemas."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from .mise_tasks import toml_tasks

ROOT = Path(__file__).resolve().parents[2]


def tracked_checkout(directory: Path) -> None:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    paths = [Path(name) for name in result.stdout.split("\0") if name]
    assert Path("mise-tasks/python/generate.sh") in paths
    for path in paths:
        destination = directory / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / path, destination)
    assert not list((directory / "packages/python/src/xberg_io_sdk").glob("_generated_*"))


def build_distributions(checkout: Path) -> Path:
    tracked_checkout(checkout)
    environment = {key: value for key, value in os.environ.items() if key not in {"PYTHONPATH", "VIRTUAL_ENV"}}
    environment["UV_PROJECT_ENVIRONMENT"] = str(checkout / ".venv")
    environment["UV_PYTHON"] = sys.executable
    # The copy lives outside every trusted path, so mise would refuse its config. ~keep
    environment["MISE_TRUSTED_CONFIG_PATHS"] = str(checkout)
    build = subprocess.run(
        ["mise", "run", "python:build"],
        cwd=checkout,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return checkout / "dist"


def run_in_sandbox(args: list[str], directory: Path) -> str:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"}
    }
    result = subprocess.run(
        args,
        cwd=directory,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def assert_clean_install(artifact: Path, scratch: Path) -> None:
    virtualenv = scratch / f"{artifact.suffix[1:]}-environment"
    run_in_sandbox(["uv", "venv", "--no-project", "--python", sys.executable, str(virtualenv)], scratch)
    executable = virtualenv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    run_in_sandbox(
        [str(executable), "-I", "-c", "import importlib.metadata; assert not list(importlib.metadata.distributions())"],
        scratch,
    )
    run_in_sandbox(["uv", "pip", "install", "--no-config", "--python", str(executable), str(artifact)], scratch)
    code = """
import importlib
import importlib.metadata
import importlib.util
import json
from pathlib import Path
import sys

import xberg_io_sdk

prefix = Path(sys.prefix).resolve()
modules = [importlib.import_module('xberg_io_sdk._generated_' + name) for name in ('api', 'pro', 'backend')]
assert Path(xberg_io_sdk.__file__).resolve().is_relative_to(prefix)
assert all(Path(module.__file__).resolve().is_relative_to(prefix) for module in modules)
assert importlib.util.find_spec("openapi_python_client") is None
for module in modules:
    with module.Client(base_url="https://package.example") as client:
        assert client.get_httpx_client().__class__.__module__.split(".")[0] == "httpx2"
print(json.dumps({
    'version': xberg_io_sdk.__version__,
    'metadata_version': importlib.metadata.version("xberg-io-sdk"),
    'schema_sets': len(modules),
}))
"""
    imported = run_in_sandbox([str(executable), "-I", "-c", code], scratch)
    expected_version = (ROOT / "VERSION").read_text().strip()
    assert json.loads(imported) == {
        "version": expected_version,
        "metadata_version": expected_version,
        "schema_sets": 3,
    }


@pytest.fixture(scope="module")
def python_dist(tmp_path_factory: pytest.TempPathFactory) -> Path:
    configured_dist = os.environ.get("SDK_PYTHON_DIST_DIR")
    if configured_dist:
        return (ROOT / configured_dist).resolve(strict=True)
    return build_distributions(tmp_path_factory.mktemp("python-package") / "checkout")


@pytest.mark.parametrize("extension", ("whl", "tar.gz"))
def test_python_build_ships_importable_schema_sets_from_a_fresh_checkout(
    python_dist: Path,
    tmp_path: Path,
    extension: str,
) -> None:
    [artifact] = list(python_dist.glob(f"*.{extension}"))
    assert_clean_install(artifact, tmp_path)
    if extension == "whl" and not os.environ.get("SDK_PYTHON_DIST_DIR"):
        assert_publish_finds_built_distributions(python_dist.parent)


def assert_publish_finds_built_distributions(checkout: Path) -> None:
    publish = toml_tasks()["python:publish"]
    command = publish["run"][-1].replace("{{config_root}}", str(checkout))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        result = subprocess.run(
            [
                *shlex.split(command),
                "--dry-run",
                "--trusted-publishing",
                "never",
                "--keyring-provider",
                "disabled",
                "--no-config",
                "--publish-url",
                f"http://127.0.0.1:{listener.getsockname()[1]}/",
            ],
            cwd=checkout / "packages/python",
            env={"PATH": os.environ["PATH"], "HOME": str(checkout), "UV_HTTP_TIMEOUT": "1"},
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        listener.setblocking(False)
        with pytest.raises(BlockingIOError):
            listener.accept()
    assert result.returncode == 0, result.stdout + result.stderr
    output = result.stdout + result.stderr
    assert "Checking 2 files against " in output
    artifacts = [*list((checkout / "dist").glob("*.whl")), *list((checkout / "dist").glob("*.tar.gz"))]
    assert len(artifacts) == 2
    for artifact in artifacts:
        assert f"Checking {artifact.name} " in output


def test_python_publish_reuses_the_verified_build_task() -> None:
    tasks = toml_tasks()
    assert tasks["python:build"]["dir"] == tasks["python:publish"]["dir"] == "{{config_root}}/packages/python"
    assert tasks["python:publish"]["run"][0] == {"task": "python:build"}


def test_python_ci_runs_packaging_regressions_with_their_task_inputs() -> None:
    workflow = YAML(typ="safe").load(ROOT / ".github/workflows/ci-python.yml")
    steps = workflow["jobs"]["test"]["steps"]
    commands = [step.get("run") for step in steps]
    assert commands.count("mise run scripts:test") == 1
    assert commands.index("uv sync") < commands.index("mise run scripts:test")
    assert commands.index("mise run python:generate") < commands.index("mise run scripts:test")
    assert commands.index("mise run scripts:test") < commands.index("mise run python:test:cov")
    for event in ("pull_request", "push"):
        paths = workflow["on"][event]["paths"]
        assert "scripts/**" in paths
        assert "mise.toml" in paths
        assert "mise-tasks/**" in paths
        assert "uv.lock" in paths
        assert ".github/workflows/ci-python.yml" in paths
        assert ".github/workflows/publish.yaml" in paths


def test_release_validates_clean_installs_of_the_same_artifacts_it_uploads() -> None:
    workflow = YAML(typ="safe").load(ROOT / ".github/workflows/publish.yaml")
    steps = workflow["jobs"]["build-python"]["steps"]
    build = next(index for index, step in enumerate(steps) if step.get("run") == "mise run python:build")
    smoke = next(index for index, step in enumerate(steps) if step.get("env", {}).get("SDK_PYTHON_DIST_DIR") == "dist")
    upload = next(index for index, step in enumerate(steps) if step.get("with", {}).get("name") == "python-dist")
    assert build < smoke < upload
    assert "test_python_build_ships_importable_schema_sets_from_a_fresh_checkout" in steps[smoke]["run"]
    assert steps[upload]["with"]["path"] == "dist/"
