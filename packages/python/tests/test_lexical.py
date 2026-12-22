"""Lexical intake: submit text to a provisioned collection and poll its job."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
import respx

from xberg_io_sdk import AsyncXbergClient, ValidationError, XbergClient

if TYPE_CHECKING:
    from xberg_io_sdk.client import Target

PROJECT = "11111111-1111-4111-8111-111111111111"
COLLECTION = "33333333-3333-4333-8333-333333333333"
JOB = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
ACCEPTED = {"job_id": JOB, "document_id": PROJECT, "status": "pending", "poll": f"/v1/rag/lexical-jobs/{JOB}"}
STATUS = {"job_id": JOB, "kind": "ingest", "state": "completed", "created_at": "2026-12-22T00:00:00+00:00"}


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("target", ["enterprise", "pro"])
@respx.mock
async def test_lexical_submit_and_poll(base_url: str, target: Target, asynchronous: bool) -> None:
    submit = respx.post(f"{base_url}/v1/rag/lexical-collections/{COLLECTION}/documents").respond(202, json=ACCEPTED)
    poll = respx.get(f"{base_url}/v1/rag/lexical-jobs/{JOB}").respond(200, json=STATUS)
    project_id = PROJECT if target == "pro" else None
    body = {"job_id": JOB, "text": "hello"}
    if asynchronous:
        async with AsyncXbergClient(base_url=base_url, target=target) as client:
            accepted = await client.create_rag_lexical_document(COLLECTION, body, project_id=project_id)
            status = await client.get_rag_lexical_job(accepted.job_id, project_id=project_id)
    else:
        with XbergClient(base_url=base_url, target=target) as sync_client:
            accepted = sync_client.create_rag_lexical_document(COLLECTION, body, project_id=project_id)
            status = sync_client.get_rag_lexical_job(accepted.job_id, project_id=project_id)

    assert accepted.to_dict() == ACCEPTED
    assert status.to_dict() == STATUS
    assert json.loads(submit.calls.last.request.content) == body
    for route in (submit, poll):
        assert route.calls.last.request.headers.get("X-Project-ID") == project_id


@pytest.mark.parametrize("asynchronous", [False, True])
@respx.mock
async def test_lexical_submit_is_replayed_after_an_unconfirmed_registration(base_url: str, asynchronous: bool) -> None:
    route = respx.post(f"{base_url}/v1/rag/lexical-collections/{COLLECTION}/documents")
    route.side_effect = [respx.MockResponse(503, headers={"Retry-After": "0"}), respx.MockResponse(202, json=ACCEPTED)]
    body = {"job_id": JOB, "text": "hello"}
    if asynchronous:
        async with AsyncXbergClient(base_url=base_url, retries=1) as client:
            await client.create_rag_lexical_document(COLLECTION, body)
    else:
        with XbergClient(base_url=base_url, retries=1) as sync_client:
            sync_client.create_rag_lexical_document(COLLECTION, body)

    assert route.call_count == 2


@respx.mock
def test_unprocessable_job_id_raises_validation_error(base_url: str) -> None:
    error = {"error": {"code": "rag.request_invalid", "message": "Invalid job_id format"}}
    respx.get(f"{base_url}/v1/rag/lexical-jobs/nope").respond(422, json=error)
    with XbergClient(base_url=base_url) as client, pytest.raises(ValidationError) as raised:
        client.get_rag_lexical_job("nope")

    assert raised.value.status == 422
    assert raised.value.code == "rag.request_invalid"
