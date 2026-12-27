"""Pro ends a job ``completed_with_errors`` when it stores a partial structured result: a terminal success."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
import respx

from tests.conftest import make_extract_response, make_job_payload, make_job_result_payload
from xberg_io_sdk import AsyncXbergClient, XbergClient

STATUS = "completed_with_errors"
JOB_ID = "44444444-4444-4444-4444-444444444444"
OTHER_ID = "55555555-5555-4555-8555-555555555555"
NO_BATCH_ROUTE = {"error": {"code": "not_found", "message": "Not Found"}}


def mock_jobs(base_url: str, *, batch_route: bool = True) -> None:
    for job_id in (JOB_ID, OTHER_ID):
        payload = {**make_job_payload(job_id=job_id, status=STATUS), "job_type": "extraction"}
        respx.get(f"{base_url}/v1/jobs/{job_id}").respond(200, json=payload)
    rows = {"jobs": [{"id": job_id, "status": STATUS} for job_id in (JOB_ID, OTHER_ID)]}
    respx.post(f"{base_url}/v1/jobs/status").mock(
        return_value=httpx.Response(200, json=rows) if batch_route else httpx.Response(404, json=NO_BATCH_ROUTE)
    )
    respx.post(f"{base_url}/v1/extract").respond(202, json=make_extract_response(job_ids=[JOB_ID]))


@pytest.mark.parametrize("batch_route", [True, False], ids=["batch-status", "per-job-status"])
@respx.mock
def test_sync_waits_return_the_job(base_url: str, monkeypatch: pytest.MonkeyPatch, *, batch_route: bool) -> None:
    monkeypatch.setattr("xberg_io_sdk.client.time.sleep", lambda _: None)
    mock_jobs(base_url, batch_route=batch_route)
    with XbergClient(base_url=base_url, target="pro") as client:
        assert client.get_job(JOB_ID).status == STATUS
        assert client.wait_for_job(JOB_ID, timeout=1).status == STATUS
        assert [job.status for job in client.wait_for_jobs([JOB_ID, OTHER_ID], timeout=1)] == [STATUS, STATUS]
        assert client.extract_and_wait(file=b"x", timeout=1).status == STATUS


@pytest.mark.parametrize("batch_route", [True, False], ids=["batch-status", "per-job-status"])
@respx.mock
async def test_async_waits_return_the_job(base_url: str, *, batch_route: bool) -> None:
    mock_jobs(base_url, batch_route=batch_route)
    async with AsyncXbergClient(base_url=base_url, target="pro") as client:
        assert (await client.wait_for_job(JOB_ID, timeout=1)).status == STATUS
        assert [job.status for job in await client.wait_for_jobs([JOB_ID, OTHER_ID], timeout=2)] == [STATUS, STATUS]
        assert (await client.extract_and_wait(file=b"x", timeout=1)).status == STATUS


@respx.mock
def test_job_result_decodes(base_url: str) -> None:
    payload: dict[str, Any] = {**make_job_result_payload(job_id=JOB_ID), "status": STATUS}
    respx.get(f"{base_url}/v1/jobs/{JOB_ID}/result").respond(200, json=payload)
    with XbergClient(base_url=base_url, target="pro") as client:
        assert client.get_job_result(JOB_ID).status == STATUS
