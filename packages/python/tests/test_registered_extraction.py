"""Wire coverage for Pro's signed registered-extraction receipts."""

from __future__ import annotations

import inspect
import json
from typing import TYPE_CHECKING, Any
from uuid import UUID

import httpx
import pytest
import respx

from xberg_io_sdk import (
    AsyncXbergClient,
    DocumentSubmission,
    NotFoundError,
    RegistrationAttemptResponse,
    XbergClient,
    XbergError,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

_PROJECT = "11111111-1111-4111-8111-111111111111"
_ATTEMPT = "22222222-2222-4222-8222-222222222222"
_JOB = "33333333-3333-4333-8333-333333333333"
_AMBIENT_ATTEMPT = "44444444-4444-4444-8444-444444444444"
_SESSION = "fixture-original-session"
_REGISTER = "/v1/extract/registered"
_ATTEMPTS = f"{_REGISTER}/attempts"
_BODY = {"data": "eA==", "filename": "sample.pdf", "mime_type": "application/pdf"}
_PENDING = {"attempt_id": _ATTEMPT, "job_id": _JOB, "status": "pending", "expires_at": "2026-12-09T15:00:00Z"}
_SUBMISSION = {"job_id": _JOB, "document_id": _JOB, "version_sequence": 1}


async def _call(client: XbergClient | AsyncXbergClient, method: str, *args: Any, **kwargs: Any) -> Any:
    result = getattr(client, method)(*args, **kwargs)
    return await result if inspect.isawaitable(result) else result


@pytest.fixture(params=[XbergClient, AsyncXbergClient])
async def sdk(request: pytest.FixtureRequest, base_url: str) -> AsyncIterator[XbergClient | AsyncXbergClient]:
    client = request.param(
        api_key="fixture-api-key",
        base_url=base_url,
        target="pro",
        headers={
            "Cookie": "fixture=1",
            "X-Api-Key": "fixture-header-key",
            "X-Project-ID": "ambient",
            "X-Xberg-Registration-Attempt": _AMBIENT_ATTEMPT,
        },
        retries=1,
        retry_on=[429, 503, 504],
        retry_non_idempotent=True,
    )
    if isinstance(client, AsyncXbergClient):
        async with client:
            yield client
    else:
        with client:
            yield client


@respx.mock
async def test_attempt_registration_preserves_receipt_states_and_request_identity(
    sdk: XbergClient | AsyncXbergClient, base_url: str
) -> None:
    reserve = respx.post(base_url + _ATTEMPTS).respond(201, json=_PENDING)
    read = respx.get(f"{base_url}{_ATTEMPTS}/{_ATTEMPT}").mock(
        side_effect=[
            httpx.Response(200, json=_PENDING),
            httpx.Response(200, json={**_PENDING, "status": "accepted", "document_id": _JOB}),
            httpx.Response(200, json={**_PENDING, "status": "accepted_unavailable", "document_id": _JOB}),
            httpx.Response(404, json={"error": "Document registration attempt not found"}),
        ]
    )
    submit = respx.post(base_url + _REGISTER).respond(202, json=_SUBMISSION)

    response = await _call(sdk, "reserve_registered_extraction_attempt", session_token=_SESSION, project_id=_PROJECT)
    pending = await _call(sdk, "get_registered_extraction_attempt", response.attempt_id, session_token=_SESSION)
    document = await _call(
        sdk,
        "register_extraction_document",
        _BODY,
        registration_attempt_id=response.attempt_id,
        session_token=_SESSION,
        project_id=_PROJECT,
    )
    accepted = await _call(
        sdk, "get_registered_extraction_attempt", _ATTEMPT, session_token=_SESSION, project_id=_PROJECT
    )
    unavailable = await _call(sdk, "get_registered_extraction_attempt", _ATTEMPT, session_token=_SESSION)
    with pytest.raises(NotFoundError):
        await _call(sdk, "get_registered_extraction_attempt", _ATTEMPT, session_token=_SESSION)
    legacy = await _call(sdk, "register_extraction_document", _BODY)

    assert isinstance(response, RegistrationAttemptResponse)
    assert response.attempt_id == UUID(_ATTEMPT)
    assert response.status == pending.status == "pending"
    assert "document_id" not in pending.to_dict()
    assert accepted.status == "accepted"
    assert unavailable.status == "accepted_unavailable"
    assert accepted.document_id == unavailable.document_id == UUID(_JOB)
    assert isinstance(document, DocumentSubmission)
    assert document.to_dict() == legacy.to_dict() == _SUBMISSION
    assert (reserve.call_count, read.call_count, submit.call_count) == (1, 4, 2)
    assert reserve.calls[0].request.content == b""
    assert submit.calls[0].request.headers["X-Xberg-Registration-Attempt"] == _ATTEMPT
    for route_call in [*reserve.calls, *read.calls]:
        assert "X-Xberg-Registration-Attempt" not in route_call.request.headers
    for route_call in [*reserve.calls, *read.calls, submit.calls[0]]:
        wire = route_call.request
        assert wire.headers["Authorization"] == f"Bearer {_SESSION}"
        assert "Cookie" not in wire.headers
        assert "X-Api-Key" not in wire.headers
        assert not wire.url.query
    assert reserve.calls[0].request.headers["X-Project-ID"] == _PROJECT
    assert submit.calls[0].request.headers["X-Project-ID"] == _PROJECT
    assert [route_call.request.headers.get("X-Project-ID") for route_call in read.calls] == [None, _PROJECT, None, None]
    assert [json.loads(route_call.request.content) for route_call in submit.calls] == [_BODY, _BODY]
    legacy_headers = submit.calls[1].request.headers
    assert legacy_headers["Authorization"] == "Bearer fixture-api-key"
    assert legacy_headers["X-Project-ID"] == "ambient"
    assert "X-Xberg-Registration-Attempt" not in legacy_headers


@respx.mock
async def test_validation_requires_original_session_before_attempt_requests(
    sdk: XbergClient | AsyncXbergClient,
) -> None:
    with pytest.raises(ValueError, match="session_token"):
        await _call(sdk, "register_extraction_document", _BODY, registration_attempt_id=_ATTEMPT)
    with pytest.raises(ValueError, match="session_token"):
        await _call(sdk, "reserve_registered_extraction_attempt", session_token=" ")
    with pytest.raises(ValueError, match="registration_attempt_id"):
        await _call(
            sdk, "register_extraction_document", _BODY, registration_attempt_id=UUID(int=0), session_token=_SESSION
        )
    with pytest.raises(ValueError, match="project ID"):
        await _call(sdk, "get_registered_extraction_attempt", _ATTEMPT, session_token=_SESSION, project_id=" ")
    with pytest.raises(ValueError, match="attempt_id"):
        await _call(sdk, "get_registered_extraction_attempt", "not-a-uuid", session_token=_SESSION)
    assert len(respx.calls) == 0


@pytest.mark.parametrize("operation", ["reserve", "submit"])
@pytest.mark.parametrize("failure", ["transport", 503, 504, "rate_limit"])
@respx.mock
async def test_attempt_write_replays_explicit_rate_limit_only(
    sdk: XbergClient | AsyncXbergClient,
    base_url: str,
    operation: str,
    failure: str | int,
) -> None:
    if operation == "reserve":
        route = respx.post(base_url + _ATTEMPTS)
        method = "reserve_registered_extraction_attempt"
        args = ()
        kwargs = {}
        success = httpx.Response(201, json=_PENDING)
    else:
        route = respx.post(base_url + _REGISTER)
        method = "register_extraction_document"
        args = (_BODY,)
        kwargs = {"registration_attempt_id": _ATTEMPT}
        success = httpx.Response(202, json=_SUBMISSION)
    if failure == "rate_limit":
        route.mock(side_effect=[httpx.Response(429, headers={"Retry-After": "0"}), success])
        await _call(sdk, method, *args, session_token=_SESSION, **kwargs)
        assert route.call_count == 2
    else:
        ambiguous = httpx.Response(failure) if isinstance(failure, int) else httpx.ReadError("response lost")
        route.mock(side_effect=[ambiguous, success])
        with pytest.raises(XbergError) as error:
            await _call(sdk, method, *args, session_token=_SESSION, **kwargs)
        assert error.value.status_code == (failure if isinstance(failure, int) else None)
        assert route.call_count == 1


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("attempt_id", _AMBIENT_ATTEMPT, "does not match"),
        ("status", "unrecognized", "invalid registration attempt response"),
    ],
)
@respx.mock
async def test_lookup_rejects_receipts_with_unexpected_identity_or_status(
    sdk: XbergClient | AsyncXbergClient, base_url: str, field: str, value: str, message: str
) -> None:
    route = respx.get(f"{base_url}{_ATTEMPTS}/{_ATTEMPT}").respond(200, json={**_PENDING, field: value})
    with pytest.raises(XbergError, match=message):
        await _call(sdk, "get_registered_extraction_attempt", _ATTEMPT, session_token=_SESSION)
    assert route.call_count == 1
