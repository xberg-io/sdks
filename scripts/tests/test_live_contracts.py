"""Safety checks for live harness entrypoints; these do not claim server verification."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import threading
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("persisted", [True, False])
def test_profile_check_requires_durable_round_trip(persisted: bool) -> None:
    spec = importlib.util.spec_from_file_location("live_profile_check", ROOT / "scripts/live-sdk-contracts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    reads = []
    writes = []

    def read():
        reads.append(True)
        name = writes[0]["display_name"] if persisted and writes else None
        return SimpleNamespace(user_id="fixture-user", display_name=name)

    def update(body):
        writes.append(body)
        return SimpleNamespace(user_id="fixture-user", display_name=body["display_name"])

    client = SimpleNamespace(get_user_profile=read, update_user_profile=update)
    if persisted:
        module.verify_user_profile(client)
    else:
        with pytest.raises(ValueError, match="profile update was not durable"):
            module.verify_user_profile(client)
    assert len(reads) == 2
    assert writes == [{"display_name": "SDK live contract profile"}]


def test_pro_key_requires_explicit_admin_credential_before_external_commands(tmp_path: Path) -> None:
    environment = dict(os.environ)
    environment.pop("XBERG_ADMIN_KEY", None)
    marker = tmp_path / "docker-was-called"
    docker = tmp_path / "docker"
    docker.write_text(f'#!/bin/sh\ntouch "{marker}"\nexit 1\n')
    docker.chmod(0o700)
    environment["PATH"] = f"{tmp_path}:{environment['PATH']}"
    result = subprocess.run(
        [str(ROOT / "scripts/pro-project-key.sh"), "http://127.0.0.1:1"],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert not marker.exists(), "missing admin credentials must not inspect a shared Docker container"
    assert "XBERG_ADMIN_KEY is required" in result.stderr


def test_pro_verify_dispatches_the_sdk_contract_runner(tmp_path: Path) -> None:
    marker = tmp_path / "arguments"
    uv = tmp_path / "uv"
    uv.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{marker}"\nexit 23\n')
    uv.chmod(0o700)
    environment = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    result = subprocess.run(
        [str(ROOT / "scripts/pro-contract-check.sh"), "http://127.0.0.1:1"],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 23
    arguments = marker.read_text().splitlines()
    assert str(ROOT / "scripts/live-sdk-contracts.py") in arguments
    assert arguments[-5:] == ["verify", "--tier", "pro", "--base-url", "http://127.0.0.1:1"]


def test_live_checks_reject_missing_work_and_preserve_failed_status() -> None:
    spec = importlib.util.spec_from_file_location("live_contract_checks", ROOT / "scripts/live-sdk-contracts.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    checks = module.Checks()
    with pytest.raises(ValueError, match="expected 1 checks, executed 0"):
        checks.finish(1)
    checks.run("deliberate negative control", lambda: module.require(False, "planted failure"))
    assert checks.finish(1) == 1
    assert checks.results == [
        {"name": "deliberate negative control", "status": "failed", "detail": "ValueError: planted failure"}
    ]


def test_upload_container_keeps_signed_url_out_of_process_arguments(tmp_path: Path, monkeypatch) -> None:
    spec = importlib.util.spec_from_file_location("live_contract_upload", ROOT / "scripts/live-sdk-contracts.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    marker = tmp_path / "arguments"
    payload = tmp_path / "payload"
    docker = tmp_path / "docker"
    docker.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{marker}"\ncat > "{payload}"\n')
    docker.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("XBERG_UPLOAD_NETWORK", "owned-test-network")
    monkeypatch.setenv("XBERG_UPLOAD_RUNTIME_IMAGE", "local-runtime:test")
    url = "http://storage.test/object?signature=private-signature"
    module.upload_presigned(url, b"fixture")
    arguments = marker.read_text()
    assert url not in arguments
    assert "owned-test-network" in arguments
    assert "--rm" in arguments
    assert "--read-only" in arguments
    assert url in payload.read_text()


@pytest.mark.parametrize("payload", [{"code": "wrong.code"}, {"error": {"code": "wrong.code"}}, {}])
def test_page_error_check_rejects_wrong_server_code(payload: dict) -> None:
    spec = importlib.util.spec_from_file_location("live_page_check", ROOT / "scripts/live-sdk-contracts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def fail() -> None:
        raise module.XbergError("page missing", status_code=404, payload=payload)

    with pytest.raises(ValueError, match=r"expected error code page\.not_found"):
        module.expect_status(fail, 404, expected_code="page.not_found")


def live_module(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts/live-sdk-contracts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def fake_deployment():
    servers = []

    def start(tier: str, fault: str = "none"):
        from scripts.tests.fake_deployment import FakeDeployment, FakeServer

        server = FakeServer(FakeDeployment(tier, "fake-deployment-key", fault))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def run_deployment(module, monkeypatch, tier: str, base_url: str) -> int:
    monkeypatch.setattr(
        "sys.argv",
        ["live-sdk-contracts.py", "verify", "--profile", "deployment", "--tier", tier, "--base-url", base_url],
    )
    return module.main()


def test_deployment_census_rejects_missing_extra_and_unplanned_rows() -> None:
    module = live_module("live_census")
    plan = (("tier", None), ("surface", "IAP"), ("extract", None))

    def recorded(*rows: tuple[str, str]) -> int:
        checks = module.Checks()
        for name, status in rows:
            if status == "passed":
                checks.run(name, lambda: None)
            elif status == "failed":
                checks.run(name, lambda: module.require(False, "planted failure"))
            else:
                checks.skip(name, status)
        return checks.finish_census(plan)

    assert recorded(("tier", "passed"), ("surface", "IAP"), ("extract", "passed")) == 0
    assert recorded(("tier", "passed"), ("surface", "IAP")) == 1, "a check that never ran passed the census"
    assert recorded(("tier", "passed"), ("surface", "IAP"), ("extract", "IAP")) == 1, "an unplanned skip passed"
    assert recorded(("tier", "passed"), ("surface", "other"), ("extract", "passed")) == 1, "wrong skip reason"
    assert recorded(("tier", "passed"), ("surface", "passed"), ("extract", "passed")) == 1, "planned skip ran"
    assert recorded(("tier", "passed"), ("surface", "IAP"), ("extract", "failed")) == 1
    extra = (("tier", "passed"), ("surface", "IAP"), ("extract", "passed"), ("extract", "passed"))
    assert recorded(*extra) == 1, "a duplicated row passed the census"
    assert module.Checks().finish_census(plan) == 1, "an empty run passed the census"


def test_deployment_plan_skips_only_the_pro_surface_check() -> None:
    module = live_module("live_plan")
    for tier, skipped in (("pro", [module.SURFACE_CHECK]), ("enterprise", [])):
        plan = module.DEPLOYMENT_PLAN[tier]
        assert len(plan) == 7
        assert [name for name, reason in plan if reason] == skipped
    assert dict(module.DEPLOYMENT_PLAN["pro"])[module.SURFACE_CHECK] == "IAP"


@pytest.mark.parametrize(("gate", "fails"), [("warn", False), ("fail", True)])
def test_surface_gate_warns_on_a_lagging_server_only_when_asked(gate: str, fails: bool, monkeypatch, capsys) -> None:
    module = live_module(f"live_surface_gate_{gate}")
    response = module.httpx.Response(200, json={"paths": {}}, request=module.httpx.Request("GET", "http://demo"))
    monkeypatch.setattr(module.httpx.Client, "get", lambda *_args, **_kwargs: response)
    monkeypatch.setenv("XBERG_LIVE_SURFACE_GATE", gate)
    with pytest.raises(ValueError, match="missing from live server") if fails else nullcontext():
        module.verify_surface("http://demo", "enterprise")
    assert ("::warning::" in capsys.readouterr().out) is not fails


def test_surface_check_allows_only_the_deployment_configured_paths() -> None:
    module = live_module("live_surface")
    get = {"get": {}}
    vendored = {"/v1/extract": {"post": {}}, "/v1/preset-suggestions": {"get": {}, "post": {}}}
    vendored["/v1/preset-suggestions/saved-presets/{preset_id}"] = get
    vendored["/v1/rag/lexical-jobs/{job_id}"] = get
    vendored["/v1/rag/lexical-collections/{collection_id}/documents"] = {"post": {}}
    assert module.missing_operations(vendored, {"/v1/extract": {"post": {}}}) == []
    assert module.missing_operations(vendored, {"/v1/preset-suggestions": {"get": {}}}) == [("post", "/v1/extract")]
    assert module.missing_operations({"/v1/jobs": get}, {"/v1/jobs/{id}": get}) == [("get", "/v1/jobs")]


def test_check_failure_detail_redacts_every_credential(monkeypatch, capsys) -> None:
    module = live_module("live_redaction")
    monkeypatch.setenv("XBERG_API_KEY", "sk-project-secret")
    monkeypatch.setenv("XBERG_ADMIN_KEY", "sk-admin-secret")
    checks = module.Checks()

    def leak() -> None:
        raise ValueError("rejected sk-project-secret and sk-admin-secret")

    checks.run("leaky check", leak)
    output = capsys.readouterr().out
    assert checks.results[0]["detail"] == "ValueError: rejected [credential] and [credential]"
    assert "secret" not in output
    assert module.redact("sk-project-secret") == "[credential]"


def test_deployment_profile_requires_a_project_key_and_never_mints(monkeypatch, capsys, fake_deployment) -> None:
    module = live_module("live_missing_key")
    server = fake_deployment("pro")
    monkeypatch.delenv("XBERG_API_KEY", raising=False)
    monkeypatch.setenv("XBERG_ADMIN_KEY", "fake-deployment-key")
    assert run_deployment(module, monkeypatch, "pro", server.base_url) == 1
    captured = capsys.readouterr()
    assert "XBERG_API_KEY required for the deployment profile" in captured.err
    assert "deployment census (pro, 7 rows)" in captured.out
    assert server.state.requests == [], "a missing project key must fail before any request"


def test_deployment_profile_refuses_to_mint_a_key(monkeypatch) -> None:
    module = live_module("live_no_mint")
    monkeypatch.setattr(
        "sys.argv", ["live-sdk-contracts.py", "pro-key", "--profile", "deployment", "--base-url", "http://127.0.0.1:1"]
    )
    with pytest.raises(SystemExit) as exit_info:
        module.main()
    assert exit_info.value.code == 2


@pytest.mark.parametrize("tier", ("pro", "enterprise"))
def test_deployment_profile_passes_its_census_end_to_end(tier: str, monkeypatch, capsys, fake_deployment) -> None:
    module = live_module(f"live_deployment_{tier}")
    server = fake_deployment(tier)
    monkeypatch.setenv("XBERG_API_KEY", "fake-deployment-key")
    monkeypatch.setenv("XBERG_LIVE_RUN_ID", "test-run")
    assert run_deployment(module, monkeypatch, tier, server.base_url) == 0
    output = capsys.readouterr().out
    skipped = 1 if tier == "pro" else 0
    assert f"Live SDK deployment census: {7 - skipped} passed, {skipped} skipped, 7 planned" in output
    assert output.count("PASS ") == 7 - skipped
    assert server.state.presets == {}, "the run left its saved preset behind"
    assert len(server.state.jobs) == 3
    assert all(job["status"] == "completed" for job in server.state.jobs.values())
    assert all("sdk-ci-test-run-python-" in job["content"] for job in server.state.jobs.values())
    assert (("GET", "/api-doc/openapi.json") in server.state.requests) is (tier == "enterprise")
    assert ("POST", "/v1/jobs/status") in server.state.requests, "the bulk wait never used the batch status route"


@pytest.mark.parametrize(
    ("fault", "failed_check"),
    (
        ("cancel-changes-status", "terminal-cancel of a completed job"),
        ("drop-marker", "single extraction round trip"),
        ("keep-preset", "saved preset create/get/delete"),
    ),
)
def test_deployment_profile_fails_when_the_deployment_breaks_a_contract(
    fault: str, failed_check: str, monkeypatch, capsys, fake_deployment
) -> None:
    module = live_module(f"live_fault_{fault}")
    server = fake_deployment("enterprise", fault)
    monkeypatch.setenv("XBERG_API_KEY", "fake-deployment-key")
    assert run_deployment(module, monkeypatch, "enterprise", server.base_url) == 1
    output = capsys.readouterr().out
    assert f"FAIL {failed_check}:" in output
    assert "census failed:" in output


def test_deployment_profile_fails_on_a_tier_mismatch(monkeypatch, capsys, fake_deployment) -> None:
    module = live_module("live_wrong_tier")
    server = fake_deployment("enterprise")
    monkeypatch.setenv("XBERG_API_KEY", "fake-deployment-key")
    assert run_deployment(module, monkeypatch, "pro", server.base_url) == 1
    assert "FAIL live server tier:" in capsys.readouterr().out
