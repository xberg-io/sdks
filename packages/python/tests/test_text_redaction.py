"""Wire coverage for Enterprise text redaction and session rebinding."""

from __future__ import annotations

import json
from uuid import UUID

import httpx
import pytest
import respx

from xberg_io_sdk import AsyncXbergClient, BackendRebindProjectRequest, RedactTextRequest, XbergClient, XbergError

_CONTROL = "https://control.example.test"
_PROJECT = "11111111-1111-4111-8111-111111111111"
_SESSION = "fixture-original-session"
_BODY = {"text": "synthetic input", "categories": ["email"], "strategy": "mask"}
_COUNTS = {"total": 0, "by_category": {}}


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_enterprise_redaction_and_rebind_use_request_scoped_credentials(
    base_url: str, asynchronous: bool
) -> None:
    with respx.mock() as router:
        capability = router.get(f"{base_url}/v1/enrich/redact").mock(
            return_value=httpx.Response(200, json={"available": True})
        )
        redaction = router.post(f"{base_url}/v1/enrich/redact").mock(
            return_value=httpx.Response(200, json={"text": "synthetic output", "counts": _COUNTS})
        )
        rebind = router.post(f"{_CONTROL}/auth/session/project").mock(
            return_value=httpx.Response(200, json={"token": "fixture-rebound-session", "expires_at": 1234})
        )
        options = {
            "api_key": "fixture-api-key",
            "control_plane_token": "fixture-control-token",
            "control_plane_base_url": _CONTROL,
            "base_url": base_url,
            "headers": {
                "Cookie": "fixture=1",
                "X-Api-Key": "fixture-header-key",
                "X-Project-ID": "33333333-3333-4333-8333-333333333333",
            },
        }
        if asynchronous:
            async with AsyncXbergClient(**options, target="enterprise") as client:
                caps = await client.get_text_redaction_capabilities(session_token=_SESSION, project_id=_PROJECT)
                switched = await client.rebind_session_project(
                    BackendRebindProjectRequest(project_id=UUID(_PROJECT)), session_token=_SESSION
                )
                signed = await client.redact_text(
                    RedactTextRequest(text="synthetic input", categories=["email"], strategy="mask"),
                    session_token=switched.token,
                    project_id=_PROJECT,
                )
                ordinary = await client.redact_text(_BODY)
        else:
            with XbergClient(**options, target="enterprise") as client:
                caps = client.get_text_redaction_capabilities(session_token=_SESSION, project_id=_PROJECT)
                switched = client.rebind_session_project({"project_id": _PROJECT}, session_token=_SESSION)
                signed = client.redact_text(_BODY, session_token=switched.token, project_id=_PROJECT)
                ordinary = client.redact_text(_BODY)

    assert caps.available is True
    assert switched.expires_at == 1234
    assert signed.text == ordinary.text == "synthetic output"
    assert signed.counts.total == 0
    identities = [capability.calls.last.request, rebind.calls.last.request, redaction.calls[0].request]
    for request, bearer in zip(identities, (_SESSION, _SESSION, switched.token), strict=True):
        assert request.headers["Authorization"] == f"Bearer {bearer}"
        assert "Cookie" not in request.headers
        assert "X-Api-Key" not in request.headers
    assert identities[0].headers["X-Project-ID"] == _PROJECT
    assert "X-Project-ID" not in identities[1].headers
    assert identities[2].headers["X-Project-ID"] == _PROJECT
    assert identities[2].headers["X-Xberg-Redaction-Mode"] == "signed-session"
    assert all(not request.url.query for request in identities)
    assert json.loads(identities[1].content) == {"project_id": _PROJECT}
    assert [json.loads(call.request.content) for call in redaction.calls] == [_BODY, _BODY]
    ordinary_headers = redaction.calls[1].request.headers
    assert ordinary_headers["Authorization"] == "Bearer fixture-api-key"
    assert "X-Xberg-Redaction-Mode" not in ordinary_headers
    assert ordinary_headers["X-Project-ID"] == "33333333-3333-4333-8333-333333333333"


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_enterprise_redaction_refuses_pro_and_blank_sessions_before_http(
    base_url: str, asynchronous: bool
) -> None:
    with respx.mock() as router:
        if asynchronous:
            async with AsyncXbergClient(base_url=base_url, target="pro") as client:
                with pytest.raises(XbergError, match="requires the 'enterprise' tier"):
                    await client.redact_text(_BODY)
                with pytest.raises(ValueError, match="session_token"):
                    await client.get_text_redaction_capabilities(session_token=" ")
                with pytest.raises(XbergError, match="requires the 'enterprise' tier"):
                    await client.rebind_session_project({"project_id": _PROJECT}, session_token=_SESSION)
        else:
            with XbergClient(base_url=base_url, target="pro") as client:
                with pytest.raises(XbergError, match="requires the 'enterprise' tier"):
                    client.redact_text(_BODY)
                with pytest.raises(ValueError, match="session_token"):
                    client.get_text_redaction_capabilities(session_token=" ")
                with pytest.raises(XbergError, match="requires the 'enterprise' tier"):
                    client.rebind_session_project({"project_id": _PROJECT}, session_token=_SESSION)
    assert len(router.calls) == 0


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("rebind_session", [False, True])
async def test_enterprise_post_preserves_unknown_outcome_after_read_error(
    base_url: str, asynchronous: bool, rebind_session: bool
) -> None:
    url = f"{_CONTROL}/auth/session/project" if rebind_session else f"{base_url}/v1/enrich/redact"
    with respx.mock() as router:
        route = router.post(url).mock(side_effect=httpx.ReadError("response lost"))
        config = {"base_url": base_url, "control_plane_base_url": _CONTROL, "retries": 1}
        if asynchronous:
            async with AsyncXbergClient(**config, target="enterprise") as client:
                if rebind_session:
                    with pytest.raises(XbergError, match="network error"):
                        await client.rebind_session_project({"project_id": _PROJECT}, session_token=_SESSION)
                else:
                    with pytest.raises(XbergError, match="network error"):
                        await client.redact_text(_BODY)
        else:
            with XbergClient(**config, target="enterprise") as client:
                if rebind_session:
                    with pytest.raises(XbergError, match="network error"):
                        client.rebind_session_project({"project_id": _PROJECT}, session_token=_SESSION)
                else:
                    with pytest.raises(XbergError, match="network error"):
                        client.redact_text(_BODY)
    assert route.call_count == 1
