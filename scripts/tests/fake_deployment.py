"""A minimal in-memory stand-in for a shared Pro or Enterprise deployment.

It serves only the routes the deployment profile of the live SDK runners calls, so the Python,
TypeScript and Go runners can be exercised end to end without a key for a real deployment.
Run it directly to point the TypeScript or Go runner at it:

    uv run python scripts/tests/fake_deployment.py --tier pro --api-key local-fake-key
"""

from __future__ import annotations

import argparse
import email.parser
import email.policy
import json
import re
import threading
import time
import uuid
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parents[2]
JOB_PATH = re.compile(r"^/v1/jobs/([^/]+)(/result)?$")
PRESET_PATH = re.compile(r"^/v1/saved_presets/([^/]+)$")
PROCESSING_SECONDS = 0.2
FAULTS = ("none", "cancel-changes-status", "drop-marker", "keep-preset")


def now() -> str:
    return datetime.now(UTC).isoformat()


class FakeDeployment:
    """Shared state for one fake deployment: jobs, saved presets and the request log."""

    def __init__(self, tier: str, api_key: str, fault: str = "none") -> None:
        self.tier = tier
        self.api_key = api_key
        self.fault = fault
        self.jobs: dict[str, dict[str, Any]] = {}
        self.presets: dict[str, dict[str, Any]] = {}
        self.requests: list[tuple[str, str]] = []
        self.lock = threading.Lock()

    def job_view(self, job_id: str) -> dict[str, Any]:
        job = self.jobs[job_id]
        if job["status"] == "processing" and time.monotonic() >= job["ready_at"]:
            job["status"] = "completed"
        return {
            "id": job_id,
            "job_type": "extraction",
            "filename": job["filename"],
            "mime_type": "text/plain",
            "status": job["status"],
            "created_at": job["created_at"],
        }

    def operations(self) -> dict[str, Any]:
        with (ROOT / "spec" / "api" / "openapi.yaml").open() as handle:
            vendored = YAML(typ="safe").load(handle)
        return {"openapi": vendored["openapi"], "paths": vendored["paths"]}


class Handler(BaseHTTPRequestHandler):
    """Route one request against the FakeDeployment bound to the server."""

    server: FakeServer

    def log_message(self, *_: object) -> None:
        return

    @property
    def state(self) -> FakeDeployment:
        return self.server.state

    def send_json(self, status: int, body: Any) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def send_empty(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def send_error_envelope(self, status: int, code: str, message: str) -> None:
        self.send_json(status, {"error": {"code": code, "message": message}})

    def body(self) -> bytes:
        return self.payload

    def authorized(self) -> bool:
        if self.headers.get("Authorization") == f"Bearer {self.state.api_key}":
            return True
        self.send_error_envelope(HTTPStatus.UNAUTHORIZED, "unauthorized", "missing or invalid API key")
        return False

    def dispatch(self, method: str) -> None:
        path = self.path.split("?", 1)[0]
        # ~keep Read the whole body before any response, so an early 401 does not reset the connection.
        self.payload = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        with self.state.lock:
            self.state.requests.append((method, path))
            if (method, path) == ("GET", "/healthz"):
                self.send_json(HTTPStatus.OK, {"status": "ok", "tier": self.state.tier})
            elif (method, path) == ("GET", "/api-doc/openapi.json"):
                self.serve_openapi()
            elif not path.startswith("/v1/"):
                self.send_error_envelope(HTTPStatus.NOT_FOUND, "not_found", "no route")
            elif self.authorized():
                self.route(method, path)

    def serve_openapi(self) -> None:
        if self.state.tier == "pro":
            self.send_response(HTTPStatus.FOUND)
            self.send_header("Location", "https://accounts.example.test/identity-aware-proxy")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_json(HTTPStatus.OK, self.state.operations())

    def route(self, method: str, path: str) -> None:
        job = JOB_PATH.match(path)
        preset = PRESET_PATH.match(path)
        if (method, path) == ("POST", "/v1/extract"):
            self.extract()
        elif (method, path) == ("POST", "/v1/jobs/status"):
            ids = json.loads(self.body())["job_ids"]
            rows = [
                {"id": i, "status": self.state.job_view(i)["status"] if i in self.state.jobs else None} for i in ids
            ]
            self.send_json(HTTPStatus.OK, {"jobs": rows})
        elif job and job[1] not in self.state.jobs:
            self.send_error_envelope(HTTPStatus.NOT_FOUND, "job_not_found", "Job not found")
        elif job and method == "GET":
            self.send_json(HTTPStatus.OK, self.result(job[1]) if job[2] else self.state.job_view(job[1]))
        elif job and method == "DELETE" and not job[2]:
            self.cancel(job[1])
        elif (method, path) == ("POST", "/v1/saved_presets"):
            self.create_preset()
        elif preset and preset[1] not in self.state.presets:
            self.send_error_envelope(HTTPStatus.NOT_FOUND, "preset_not_found", "Preset not found")
        elif preset and method == "GET":
            self.send_json(HTTPStatus.OK, self.state.presets[preset[1]])
        elif preset and method == "DELETE":
            if self.state.fault != "keep-preset":
                del self.state.presets[preset[1]]
            self.send_empty(HTTPStatus.NO_CONTENT)
        else:
            self.send_error_envelope(HTTPStatus.NOT_FOUND, "not_found", "no route")

    def extract(self) -> None:
        header = f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode()
        message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(header + self.body())
        job_ids = []
        for part in message.iter_parts():
            if part.get_param("name", header="content-disposition") != "file":
                continue
            job_id = str(uuid.uuid4())
            content = part.get_payload(decode=True).decode()
            if self.state.fault == "drop-marker":
                content = "Xberg SDK deployment fixture\n"
            self.state.jobs[job_id] = {
                "filename": part.get_filename(),
                "content": content,
                "status": "processing",
                "created_at": now(),
                "ready_at": time.monotonic() + PROCESSING_SECONDS,
            }
            job_ids.append(job_id)
        self.send_json(HTTPStatus.ACCEPTED, {"status": "queued", "job_ids": job_ids})

    def result(self, job_id: str) -> dict[str, Any]:
        view = self.state.job_view(job_id)
        document = {
            "content": self.state.jobs[job_id]["content"],
            "mime_type": "text/plain",
            "metadata": {},
            "counts": {"pages": 0, "tables": 0, "images": 0},
            "tables": [],
        }
        return {"job_id": job_id, "status": view["status"], "cached": False, "results": [document]}

    def cancel(self, job_id: str) -> None:
        job = self.state.jobs[job_id]
        if self.state.fault == "cancel-changes-status" or self.state.job_view(job_id)["status"] == "processing":
            job["status"] = "cancelled"
        self.send_empty(HTTPStatus.NO_CONTENT)

    def create_preset(self) -> None:
        body = json.loads(self.body())
        preset_id = str(uuid.uuid4())
        self.state.presets[preset_id] = {
            "id": preset_id,
            "name": body["name"],
            "schema": body["schema"],
            "preferred_call_mode": body["preferred_call_mode"],
            "emit_citations": body.get("emit_citations", True),
            "created_at": now(),
            "updated_at": now(),
        }
        created = {"success": True, "id": preset_id, "name": body["name"], "message": "created"}
        self.send_json(HTTPStatus.CREATED, created)

    def do_GET(self) -> None:
        self.dispatch("GET")

    def do_POST(self) -> None:
        self.dispatch("POST")

    def do_DELETE(self) -> None:
        self.dispatch("DELETE")


class FakeServer(ThreadingHTTPServer):
    """A loopback HTTP server bound to one FakeDeployment."""

    daemon_threads = True

    def __init__(self, state: FakeDeployment) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.state = state

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tier", choices=["pro", "enterprise"], required=True)
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--fault", choices=FAULTS, default="none")
    args = parser.parse_args()
    server = FakeServer(FakeDeployment(args.tier, args.api_key, args.fault))
    print(server.base_url, flush=True)  # noqa: T201
    server.serve_forever()


if __name__ == "__main__":
    main()
