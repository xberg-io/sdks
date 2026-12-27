#!/usr/bin/env python3
"""Exercise the installed Python SDK against an actual Pro or Enterprise server."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
from ruamel.yaml import YAML

from xberg_io_sdk import NotFoundError, XbergClient, XbergError

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

POLL_TIMEOUT_SECONDS = 300
POLL_INTERVAL_SECONDS = 0.5
CREDENTIAL_VARIABLES = ("XBERG_API_KEY", "XBERG_ADMIN_KEY", "XBERG_CONTROL_PLANE_TOKEN")
SURFACE_CHECK = "served OpenAPI includes vendored operations"
# ~keep Enterprise drops these from its served document unless the deployment configures a
# suggestion model or lexical intake respectively (services/api/src/rest/openapi.rs, deployed_openapi_spec); /healthz does not say which.
DEPLOYMENT_CONFIGURED_PATHS = frozenset(
    {
        "/v1/preset-suggestions",
        "/v1/preset-suggestions/saved-presets/{preset_id}",
        "/v1/rag/lexical-collections/{collection_id}/documents",
        "/v1/rag/lexical-jobs/{job_id}",
    }
)
OPERATION_METHODS = frozenset({"get", "post", "put", "patch", "delete"})
# ~keep Pro's /api-doc/openapi.json sits behind the demo's identity-aware proxy, so the
# deployment profile cannot read it; the census records the skip rather than omitting the row.
DEPLOYMENT_PLAN: dict[str, tuple[tuple[str, str | None], ...]] = {
    tier: (
        ("live server tier", None),
        (SURFACE_CHECK, "IAP" if tier == "pro" else None),
        ("single extraction round trip", None),
        ("two concurrent extractions through the bulk wait", None),
        ("terminal-cancel of a completed job", None),
        ("missing job typed 404", None),
        ("saved preset create/get/delete", None),
    )
    for tier in ("pro", "enterprise")
}


def require(condition: bool, message: str) -> None:
    """Fail explicitly even when Python assertions are disabled."""
    if not condition:
        raise ValueError(message)


def required_environment(name: str) -> str:
    """Read a required credential without sourcing files or inspecting containers."""
    value = os.environ.get(name, "")
    if not value:
        raise ValueError(f"{name} is required")
    return value


def redact(text: str) -> str:
    """Replace every configured credential value in text before it can reach a log."""
    for key in CREDENTIAL_VARIABLES:
        if os.environ.get(key):
            text = text.replace(os.environ[key], "[credential]")
    return text


def mint_pro_key(base_url: str) -> tuple[str, str, str]:
    """Create a uniquely named Pro project and project key through the SDK."""
    admin_key = required_environment("XBERG_ADMIN_KEY")
    with XbergClient(base_url=base_url, api_key=admin_key, target="pro") as admin:
        project = admin.create_project({"name": "SDK live contract", "slug": f"sdk-{uuid.uuid4().hex}"})
        key = admin.create_api_key(str(project.id), {"name": "SDK live contract", "scope": "write"})
        require(bool(key.key), "Pro did not return a project API key")
        return key.key, str(project.id), str(key.id)


class Checks:
    """Count real checks and retain failures without stopping at the first mismatch."""

    def __init__(self) -> None:
        self.results: list[dict[str, str]] = []

    def run(self, name: str, operation: Callable[[], None]) -> None:
        """Execute one check and report a credential-redacted failure."""
        try:
            operation()
        except (XbergError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as exc:
            detail = redact(f"{type(exc).__name__}: {exc}")
            self.results.append({"name": name, "status": "failed", "detail": detail})
            print(f"FAIL {name}: {detail}", flush=True)  # noqa: T201
        else:
            self.results.append({"name": name, "status": "passed"})
            print(f"PASS {name}", flush=True)  # noqa: T201

    def skip(self, name: str, reason: str) -> None:
        """Record a check that deliberately did not run, so the census can hold it to its plan."""
        self.results.append({"name": name, "status": "skipped", "detail": reason})
        print(f"SKIP {name}: skipped: {reason}", flush=True)  # noqa: T201

    def finish_census(self, plan: Sequence[tuple[str, str | None]]) -> int:
        """Require exactly the planned rows, each passed or skipped for its planned reason."""
        names = [name for name, _ in plan]
        executed = [row["name"] for row in self.results]
        if executed != names:
            print(f"census mismatch: planned {names}, recorded {executed}")  # noqa: T201
            return 1
        mismatched = [
            row["name"]
            for row, (_, reason) in zip(self.results, plan, strict=True)
            if (row["status"], row.get("detail")) != (("skipped", reason) if reason else ("passed", None))
        ]
        passed = sum(row["status"] == "passed" for row in self.results)
        skipped = sum(row["status"] == "skipped" for row in self.results)
        print(f"Live SDK deployment census: {passed} passed, {skipped} skipped, {len(plan)} planned")  # noqa: T201
        if mismatched:
            print(f"census failed: {mismatched}")  # noqa: T201
            return 1
        return 0

    def finish(self, expected: int) -> int:
        """Require the complete check count and return failure for any mismatch."""
        require(len(self.results) == expected, f"expected {expected} checks, executed {len(self.results)}")
        passed = sum(row["status"] == "passed" for row in self.results)
        print(f"Live SDK contracts: {passed}/{expected} passed")  # noqa: T201
        return 0 if passed == expected else 1


def verify_result(client: XbergClient, job_id: str, text: str) -> None:
    """Require the real job and result envelopes to preserve submitted text."""
    job = client.wait_for_job(
        job_id, poll_interval=POLL_INTERVAL_SECONDS, timeout=POLL_TIMEOUT_SECONDS, backoff="constant"
    )
    require(str(job.id) == job_id, "job metadata ID differs from the submitted job")
    detail = client.get_job(job_id)
    require(detail.job_type == "extraction" and str(detail.id) == job_id, "job detail did not select extraction")
    result = client.get_job_result(job_id)
    require(str(result.job_id) == job_id, "JobResult envelope ID differs from the submitted job")
    require(result.status in {"completed", "partial_success", "completed_with_errors"}, "JobResult is not successful")
    documents = result.to_dict().get("results", [])
    require(len(documents) == 1, "one text upload must return exactly one extracted document")
    require(text in documents[0].get("content", ""), "extracted content lost the submitted marker")


def verify_single(client: XbergClient, directory: Path) -> None:
    """Submit multipart through the SDK and check its job list and final content."""
    marker = f"Xberg SDK snippet fixture single extraction {uuid.uuid4().hex}"
    file = directory / "single.txt"
    file.write_text(marker)
    job = client.extract(file=file)
    verify_result(client, str(job.id), marker)
    listed = client.list_jobs(limit=100)
    require(str(job.id) in {str(item["id"]) for item in listed["jobs"]}, "submitted job missing from jobs list")


def verify_job_page(client: XbergClient, directory: Path) -> None:
    """Require the page route's typed absence response for a real completed text job."""
    marker = f"SDK page retrieval fixture {uuid.uuid4().hex}"
    file = directory / "page-source.txt"
    file.write_text(marker)
    job = client.extract(file=file)
    verify_result(client, str(job.id), marker)
    # ~keep Page PNGs require structured vision and a configured LLM; plain text has no raster.
    expect_status(lambda: client.get_job_page(str(job.id), 1), 404, expected_code="page.not_found")


def verify_batch(client: XbergClient, directory: Path) -> None:
    """Require both independently submitted documents to complete with their own markers."""
    markers = [f"SDK batch document {index} {uuid.uuid4().hex}" for index in range(2)]
    files = [directory / f"batch-{index}.txt" for index in range(2)]
    for path, marker in zip(files, markers, strict=True):
        path.write_text(marker)
    jobs = client.extract_batch(files)
    require(len(jobs) == 2 and len({job.id for job in jobs}) == 2, "batch must submit exactly two distinct jobs")
    for job, marker in zip(jobs, markers, strict=True):
        verify_result(client, str(job.id), marker)


def verify_saved_presets(client: XbergClient) -> None:
    """Exercise the tier-specific preset collection and clean up the created preset."""
    body = {"name": f"sdk-{uuid.uuid4().hex}", "preferred_call_mode": "text_only", "schema": {"type": "object"}}
    created = client.create_saved_preset(body)
    preset_id = str(created.id)
    try:
        require(created.success is True, "saved preset creation did not report success")
        require(client.get_saved_preset(preset_id).name == body["name"], "saved preset name did not round-trip")
        require(
            preset_id in {str(item.id) for item in client.list_saved_presets(limit=100).presets}, "preset not listed"
        )
        changed = {**body, "name": f"sdk-updated-{uuid.uuid4().hex}", "emit_citations": False}
        client.update_saved_preset(preset_id, changed)
        require(client.get_saved_preset(preset_id).name == changed["name"], "saved preset update did not persist")
    finally:
        client.delete_saved_preset(preset_id)
    expect_status(lambda: client.get_saved_preset(preset_id), 404)


def verify_user_profile(client: XbergClient) -> None:
    """Read and persist the private fixture user's profile through the Enterprise control plane."""
    original = client.get_user_profile()
    name = "SDK live contract profile"
    updated = client.update_user_profile({"display_name": name})
    require(updated.user_id == original.user_id, "profile update changed the fixture identity")
    require(updated.display_name == name, "profile update returned the wrong display name")
    fetched = client.get_user_profile()
    require(fetched.user_id == original.user_id and fetched.display_name == name, "profile update was not durable")


def verify_crawl_detail(client: XbergClient) -> None:
    """Read the real terminal crawl fixture through the unified job detail route."""
    job_id = required_environment("XBERG_CRAWL_JOB_ID")
    job = client.get_job(job_id)
    require(job.job_type == "crawl" and str(job.id) == job_id, "job detail did not select crawl")
    require(job.status == "completed" and job.seed_urls == [], "terminal crawl fixture metadata was lost")
    require(job.progress.pages_crawled == 0, "empty crawl fixture acquired unexpected progress")


def expect_status(operation: Callable[[], Any], expected: int, *, expected_code: str | None = None) -> None:
    """Require a typed SDK error with the expected server status."""
    try:
        operation()
    except XbergError as exc:
        require(exc.status_code == expected, f"expected HTTP {expected}, got {exc.status_code}")
        if expected_code is not None:
            error = exc.payload.get("error", {}) if isinstance(exc.payload, dict) else {}
            code = error.get("code") if isinstance(error, dict) else None
            require(code == expected_code, f"expected error code {expected_code}, got {code}")
    else:
        raise ValueError(f"expected HTTP {expected}, request succeeded")


def verify_enrichment(client: XbergClient) -> None:
    """Submit and poll the actual Enterprise enrichment pipeline."""
    submitted = client.submit_enrich({"text": "The SDK verifies a real enrichment request."})
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        result = client.get_enrich_status(str(submitted.job_id))
        if result.status == "completed":
            require(isinstance(result.to_dict()["result"], dict), "enrichment result is not an object")
            return
        require(result.status != "failed", "enrichment job failed")
        time.sleep(POLL_INTERVAL_SECONDS)
    raise ValueError("enrichment did not complete before its deadline")


def upload_presigned(url: str, content: bytes) -> None:
    """PUT the unmodified signed URL from its network, outside the SDK's presign/confirm calls."""
    network = os.environ.get("XBERG_UPLOAD_NETWORK")
    if not network:
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False) as uploader:
            uploaded = uploader.put(url, content=content, headers={"Content-Type": "text/plain"})
            uploaded.raise_for_status()
        return
    image = required_environment("XBERG_UPLOAD_RUNTIME_IMAGE")
    configuration = (
        f"url = {json.dumps(url, ensure_ascii=False)}\n"
        f"data-binary = {json.dumps(content.decode('utf-8'), ensure_ascii=False)}\n"
        'header = "Content-Type: text/plain"\nrequest = "PUT"\nfail\nsilent\nshow-error\nmax-time = 30\nwrite-out = "%{http_code}"\n'
    )
    command = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network",
        network,
        "--read-only",
        "--user",
        "65532:65532",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--entrypoint",
        "/usr/bin/curl",
        image,
        "--noproxy",
        "*",
        "--config",
        "-",
    ]
    result = subprocess.run(
        command,
        input=configuration,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    require(
        result.returncode == 0,
        f"container upload transport failed (exit {result.returncode}, status {result.stdout[-3:]}); SDK presign succeeded",
    )


def verify_presigned_upload(client: XbergClient) -> None:
    """Exercise the SDK presign and confirm calls around an actual object upload."""
    marker = f"SDK presigned upload {uuid.uuid4().hex}"
    response = client.presign_upload({"documents": [{"filename": "presigned.txt", "mime_type": "text/plain"}]})
    require(len(response.uploads) == 1, "presign must return one upload")
    upload = response.uploads[0]
    require(upload.method == "PUT", "presigned upload method must be PUT")
    upload_presigned(upload.upload_url, marker.encode())
    confirmed = client.confirm_upload({"batch_id": str(response.batch_id)})
    require(confirmed.job_ids == [str(upload.job_id)], "confirm must retain the presigned job ID")
    verify_result(client, str(upload.job_id), marker)


def verify_document_lineage(client: XbergClient, directory: Path) -> None:
    """Create two actual versions and compare their latest metadata and computed diff."""
    document_id = str(uuid.uuid4())
    file = directory / "lineage.txt"
    job_ids = []
    marker = ""
    for version in (1, 2):
        marker = f"Xberg SDK snippet fixture {document_id} version {version}"
        file.write_text(marker)
        job = client.extract(file=file, document_id=document_id)
        job_ids.append(str(job.id))
        verify_result(client, str(job.id), marker)
    versions = client.versions(document_id)
    require([item["job_id"] for item in versions] == list(reversed(job_ids)), "document versions lost ordering")
    require([item["version_sequence"] for item in versions] == [2, 1], "document version sequence is incorrect")
    latest = client.get_document(document_id)
    require(latest["document_id"] == document_id and latest["id"] == job_ids[-1], "latest document identity differs")
    require(marker in latest["result"]["content"], "latest document content differs")
    result = client.diff(document_id, params={"from": job_ids[0], "to": job_ids[1]})
    deadline = time.monotonic() + POLL_TIMEOUT_SECONDS
    while "diff_job_id" in result:
        require(time.monotonic() < deadline, "document diff deadline exceeded")
        require(result["status"] != "failed", "document diff job failed")
        time.sleep(POLL_INTERVAL_SECONDS)
        result = client.get_diff_job(document_id, result["diff_job_id"])
    require(result["document_id"] == document_id, "diff document ID differs")
    require(result["from_job_id"] == job_ids[0] and result["to_job_id"] == job_ids[1], "diff version IDs differ")
    require(isinstance(result["diff"], dict) and len(result["diff"]) > 0, "diff result is empty")


def verify_tier(base_url: str, tier: str) -> None:
    """Check the live server identifies the requested deployment tier."""
    with httpx.Client(timeout=10, trust_env=False) as client:
        response = client.get(base_url + "/healthz")
        response.raise_for_status()
        require(response.json()["tier"] == tier, "live server tier differs from the requested SDK target")


def verify_surface(base_url: str, tier: str) -> None:
    """Require every vendored operation to exist in the actual served OpenAPI document."""
    spec = Path(__file__).resolve().parents[1] / "spec" / ("pro" if tier == "pro" else "api") / "openapi.yaml"
    with spec.open() as handle:
        vendored = YAML(typ="safe").load(handle)
    with httpx.Client(timeout=10, trust_env=False) as client:
        response = client.get(base_url + "/api-doc/openapi.json")
        response.raise_for_status()
        live = response.json()
    require(any(operations(vendored["paths"])), "vendored OpenAPI declares no operations")
    missing = missing_operations(vendored["paths"], live["paths"])
    if missing and os.environ.get("XBERG_LIVE_SURFACE_GATE") == "warn":
        print(f"::warning::vendored operations missing from live server: {missing}", flush=True)  # noqa: T201
        return
    require(not missing, f"vendored operations missing from live server: {missing}")


def operations(paths: dict[str, dict[str, object]]) -> set[tuple[str, str]]:
    """Every (method, path) operation an OpenAPI paths object declares."""
    return {(method, path) for path, item in paths.items() for method in item if method in OPERATION_METHODS}


def missing_operations(
    vendored: dict[str, dict[str, object]], served: dict[str, dict[str, object]]
) -> list[tuple[str, str]]:
    """Vendored operations the server does not serve, except the deployment-configured ones."""
    required = {(method, path) for method, path in operations(vendored) if path not in DEPLOYMENT_CONFIGURED_PATHS}
    return sorted(required - operations(served))


def deployment_marker(run_id: str, name: str) -> str:
    """A per-run, per-check token that only this run's fixtures carry."""
    return f"sdk-ci-{run_id}-python-{name}-{uuid.uuid4().hex[:12]}"


def submit_marker(client: XbergClient, directory: Path, marker: str) -> str:
    """Submit one plain-text fixture that contains only its marker."""
    file = directory / f"{marker}.txt"
    file.write_text(f"Xberg SDK deployment fixture {marker}\n")
    return str(client.extract(file=file).id)


def require_marker(client: XbergClient, job_id: str, marker: str) -> None:
    """Require the stored result of a completed job to carry its own marker."""
    result = client.get_job_result(job_id)
    require(str(result.job_id) == job_id, "result belongs to another job")
    require(result.status == "completed", f"job {job_id} ended {result.status}")
    documents = result.to_dict().get("results", [])
    require(len(documents) == 1, "one text upload must return exactly one extracted document")
    require(marker in documents[0].get("content", ""), "extracted content lost the run marker")


def deployment_single(client: XbergClient, directory: Path, run_id: str) -> str:
    """Submit, wait and read one extraction; return its completed job for the cancel check."""
    marker = deployment_marker(run_id, "single")
    job_id = submit_marker(client, directory, marker)
    job = client.wait_for_job(
        job_id, poll_interval=POLL_INTERVAL_SECONDS, timeout=POLL_TIMEOUT_SECONDS, backoff="constant"
    )
    require(str(job.id) == job_id and job.status == "completed", "single job did not complete")
    require_marker(client, job_id, marker)
    return job_id


def deployment_bulk_wait(client: XbergClient, directory: Path, run_id: str) -> None:
    """Submit two jobs separately and wait for both through the bulk wait, in request order."""
    markers = [deployment_marker(run_id, f"bulk-{index}") for index in range(2)]
    job_ids = [submit_marker(client, directory, marker) for marker in markers]
    require(len(set(job_ids)) == 2, "two submissions returned the same job")
    jobs = client.wait_for_jobs(
        job_ids, poll_interval=POLL_INTERVAL_SECONDS, timeout=POLL_TIMEOUT_SECONDS, backoff="constant"
    )
    require([str(job.id) for job in jobs] == job_ids, "bulk wait lost the request order")
    for job_id, marker in zip(job_ids, markers, strict=True):
        require_marker(client, job_id, marker)


def deployment_terminal_cancel(client: XbergClient, completed: list[str]) -> None:
    """Cancel an already-completed job: the spec answers 204 and leaves the job completed."""
    require(len(completed) == 1, "no completed job to cancel; the single extraction check failed")
    client.cancel_job(completed[0])
    require(client.get_job(completed[0]).status == "completed", "cancelling a completed job changed its status")


def deployment_missing_job(client: XbergClient) -> None:
    """Require the typed not-found error for a job ID no project owns."""
    try:
        client.get_job(str(uuid.uuid4()))
    except NotFoundError as exc:
        require(exc.status_code == 404, f"expected HTTP 404, got {exc.status_code}")
    else:
        raise ValueError("expected NotFoundError, request succeeded")


def deployment_saved_preset(client: XbergClient, run_id: str) -> None:
    """Create, read and delete one saved preset, deleting it even when a read fails."""
    name = deployment_marker(run_id, "preset")
    created = client.create_saved_preset(
        {"name": name, "preferred_call_mode": "text_only", "schema": {"type": "object"}}
    )
    preset_id = str(created.id)
    try:
        require(created.success is True, "saved preset creation did not report success")
        require(client.get_saved_preset(preset_id).name == name, "saved preset name did not round-trip")
    finally:
        client.delete_saved_preset(preset_id)
    expect_status(lambda: client.get_saved_preset(preset_id), 404)


def verify_deployment(args: argparse.Namespace) -> int:
    """Run the fixed deployment census against a shared deployment with a project API key only."""
    plan = DEPLOYMENT_PLAN[args.tier]
    print(f"deployment census ({args.tier}, {len(plan)} rows): {[name for name, _ in plan]}", flush=True)  # noqa: T201
    key = os.environ.get("XBERG_API_KEY", "")
    missing = [name for name, value in (("XBERG_API_KEY", key), ("--base-url", args.base_url)) if not value]
    if missing:
        message = f"{', '.join(missing)} required for the deployment profile; it never mints a key and nothing ran"
        print(message, file=sys.stderr)  # noqa: T201
        return 1
    run_id = os.environ.get("XBERG_LIVE_RUN_ID") or uuid.uuid4().hex[:12]
    checks = Checks()
    checks.run(plan[0][0], lambda: verify_tier(args.base_url, args.tier))
    if plan[1][1]:
        checks.skip(SURFACE_CHECK, plan[1][1])
    else:
        checks.run(SURFACE_CHECK, lambda: verify_surface(args.base_url, args.tier))
    completed: list[str] = []
    with (
        XbergClient(base_url=args.base_url, api_key=key, target=args.tier) as client,
        tempfile.TemporaryDirectory(prefix="xberg-sdk-deployment-") as directory,
    ):
        checks.run(plan[2][0], lambda: completed.append(deployment_single(client, Path(directory), run_id)))
        checks.run(plan[3][0], lambda: deployment_bulk_wait(client, Path(directory), run_id))
        checks.run(plan[4][0], lambda: deployment_terminal_cancel(client, completed))
        checks.run(plan[5][0], lambda: deployment_missing_job(client))
        checks.run(plan[6][0], lambda: deployment_saved_preset(client, run_id))
    return checks.finish_census(plan)


def verify(args: argparse.Namespace) -> int:
    """Run the requested live contract set and revoke a transient Pro key."""
    if args.profile == "deployment":
        return verify_deployment(args)
    key = os.environ.get("XBERG_API_KEY", "")
    minted: tuple[str, str, str] | None = None
    if not key and args.tier == "pro":
        minted = mint_pro_key(args.base_url)
        key = minted[0]
    require(bool(key), "XBERG_API_KEY is required")
    checks = Checks()
    checks.run("live server tier", lambda: verify_tier(args.base_url, args.tier))
    checks.run("served OpenAPI includes vendored operations", lambda: verify_surface(args.base_url, args.tier))
    try:
        with (
            XbergClient(
                base_url=args.base_url,
                api_key=key,
                target=args.tier,
                control_plane_base_url=os.environ.get("XBERG_CONTROL_PLANE_URL"),
                control_plane_token=os.environ.get("XBERG_CONTROL_PLANE_TOKEN"),
            ) as client,
            tempfile.TemporaryDirectory(prefix="xberg-sdk-live-") as directory,
        ):
            checks.run("single multipart extraction and jobs", lambda: verify_single(client, Path(directory)))
            checks.run("two-file SDK batch and results", lambda: verify_batch(client, Path(directory)))
            checks.run("saved presets create/list/get/update/delete", lambda: verify_saved_presets(client))
            checks.run("managed preset catalog", lambda: require(len(client.presets()) > 0, "empty preset catalog"))
            checks.run("missing job typed error", lambda: expect_status(lambda: client.get_job(str(uuid.uuid4())), 404))
            if args.tier == "enterprise":
                checks.run("Enterprise user profile read/update/read", lambda: verify_user_profile(client))
                checks.run("Enterprise unified crawl job detail", lambda: verify_crawl_detail(client))
                checks.run(
                    "Enterprise page retrieval typed absence (text has no raster)",
                    lambda: verify_job_page(client, Path(directory)),
                )
                checks.run(
                    "Enterprise usage", lambda: require(isinstance(client.usage(), dict), "usage is not an object")
                )
                checks.run(
                    "Enterprise extraction events",
                    lambda: require(client.list_extraction_events(limit=1).limit == 1, "events pagination ignored"),
                )
                checks.run(
                    "Enterprise document lineage/latest/versions/diff",
                    lambda: verify_document_lineage(client, Path(directory)),
                )
                checks.run("Enterprise enrichment submit/poll", lambda: verify_enrichment(client))
                checks.run(
                    "Enterprise SDK presign/confirm and real upload transport", lambda: verify_presigned_upload(client)
                )
        return checks.finish(15 if args.tier == "enterprise" else 7)
    finally:
        if minted is not None:
            with XbergClient(
                base_url=args.base_url, api_key=required_environment("XBERG_ADMIN_KEY"), target="pro"
            ) as admin:
                admin.revoke_api_key(minted[1], minted[2])


def main() -> int:
    """Dispatch the explicit key-minting or live verification command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["verify", "pro-key"])
    parser.add_argument("--tier", choices=["pro", "enterprise"], default="pro")
    parser.add_argument("--base-url", required=True)
    parser.add_argument(
        "--profile",
        choices=["local", "deployment"],
        default="local",
        help="local: a disposable test stack; deployment: a shared deployment, project API key only",
    )
    args = parser.parse_args()
    if args.command == "pro-key" and args.profile == "deployment":
        parser.error("the deployment profile never mints keys")
    try:
        if args.command == "pro-key":
            print(mint_pro_key(args.base_url)[0])  # noqa: T201
            return 0
        return verify(args)
    except (ValueError, XbergError, httpx.HTTPError) as exc:
        print(f"live SDK contract startup failed: {type(exc).__name__}", file=sys.stderr)  # noqa: T201
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
