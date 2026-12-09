"""Exercise the normal sync and async entry points on their declared tiers."""

from __future__ import annotations

import json
from contextlib import nullcontext
from typing import Any, Literal, NamedTuple

import httpx
import pytest
import respx

from xberg_io_sdk import AsyncXbergClient, XbergClient, XbergError

PROJECT = "11111111-1111-4111-8111-111111111111"
ROOM = "22222222-2222-4222-8222-222222222222"
INVITE = "33333333-3333-4333-8333-333333333333"
NOW = "2026-11-01T09:00:00+00:00"
TOKEN = "fixture-human-session"
CONTROL_URL = "https://control.example.test"
ROOM_PATH = f"/v1/rooms/{ROOM}"
INVITE_PATH = f"/v1/projects/{PROJECT}/invitations"
ROOM_MEMBER = {
    "user_id": "alice",
    "kind": "project_member",
    "role": "VIEWER",
    "role_name": "data_room.viewer",
    "is_owner": False,
    "added_by": "owner",
    "created_at": NOW,
}
PUBLICATION = {
    "room_version": 3,
    "state": "published",
    "mode": "reviewed",
    "download_allowed": False,
    "generation": 2,
    "published_revision": 1,
    "approval_expires_at": NOW,
}
INVITATION_BODY = {"email": "fixture@example.test", "role": "member"}
INVITATION_RESPONSE = {**INVITATION_BODY, "id": INVITE, "token": "invitation-token", "expires_at": NOW}
MEMBER_RESPONSE = {
    "id": INVITE,
    "user_id": "alice",
    "role": "member",
    "provisioning_source": "invitation",
    "created_at": NOW,
}


class Operation(NamedTuple):
    name: str
    verb: str
    path: str
    args: tuple[Any, ...]
    response: dict[str, Any] | None
    kwargs: dict[str, Any] | None = None
    body: dict[str, Any] | None = None
    status: int = 200
    enterprise: bool = False
    control: bool = False


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@pytest.mark.parametrize(
    "operation",
    [
        Operation(
            "get_job_page_inventory",
            "GET",
            f"/v1/jobs/{ROOM}/pages?project_id={PROJECT}",
            (ROOM,),
            {"pages": [1, 4]},
            {"project_id": PROJECT},
            enterprise=True,
        ),
        Operation(
            "list_preset_suggestion_models",
            "GET",
            "/v1/preset-suggestions",
            (),
            {"models": ["test"]},
            {"project_id": PROJECT, "session_token": TOKEN},
        ),
        Operation(
            "get_saved_preset_suggestion_baseline",
            "GET",
            f"/v1/preset-suggestions/saved-presets/{ROOM}",
            (ROOM,),
            {"kind": "saved", "fingerprint": "fixture", "preset_id": ROOM, "updated_at": NOW},
        ),
        Operation(
            "suggest_preset",
            "POST",
            "/v1/preset-suggestions",
            ({"model": "test"},),
            {"baseline": {}, "schema": {}, "changes": []},
            body={"model": "test"},
        ),
        Operation(
            "list_room_members",
            "GET",
            f"{ROOM_PATH}/members?limit=2&offset=1",
            (ROOM,),
            {"members": [], "limit": 2, "offset": 1, "total": 0},
            {"limit": 2, "offset": 1, "project_id": PROJECT, "session_token": TOKEN},
        ),
        Operation(
            "list_room_eligible_members",
            "GET",
            f"{ROOM_PATH}/eligible-members?limit=2",
            (ROOM,),
            {"members": [], "limit": 2, "offset": 0, "total": 0},
            {"limit": 2},
        ),
        Operation(
            "add_room_member",
            "POST",
            f"{ROOM_PATH}/members",
            (ROOM, {"user_id": "alice", "role": "VIEWER"}),
            ROOM_MEMBER,
            {"project_id": PROJECT, "session_token": TOKEN},
            {"user_id": "alice", "role": "VIEWER"},
            201,
        ),
        Operation(
            "change_room_member_role",
            "PATCH",
            f"{ROOM_PATH}/members/alice",
            (ROOM, "alice", {"role": "VIEWER"}),
            ROOM_MEMBER,
            body={"role": "VIEWER"},
        ),
        Operation("remove_room_member", "DELETE", f"{ROOM_PATH}/members/alice", (ROOM, "alice"), None, status=204),
        Operation(
            "transfer_room_ownership",
            "POST",
            f"{ROOM_PATH}/ownership",
            (ROOM, {"user_id": "alice"}),
            None,
            body={"user_id": "alice"},
            status=204,
        ),
        Operation("leave_room", "POST", f"{ROOM_PATH}/leave", (ROOM,), None, status=204),
        Operation(
            "pro_invite_user",
            "POST",
            INVITE_PATH,
            (PROJECT, INVITATION_BODY),
            INVITATION_RESPONSE,
            {"session_token": TOKEN},
            INVITATION_BODY,
            201,
        ),
        Operation(
            "pro_revoke_invitation",
            "DELETE",
            f"{INVITE_PATH}/{INVITE}",
            (PROJECT, INVITE),
            None,
            {"session_token": TOKEN},
            status=204,
        ),
        Operation(
            "pro_accept_invitation",
            "POST",
            "/v1/invitations/accept",
            ({"token": "invitation-token"},),
            MEMBER_RESPONSE,
            {"session_token": TOKEN},
            {"token": "invitation-token"},
        ),
        Operation(
            "get_pro_room_publication",
            "GET",
            f"{ROOM_PATH}/publication",
            (ROOM,),
            PUBLICATION,
            {"project_id": PROJECT, "session_token": TOKEN},
        ),
        Operation(
            "set_pro_room_publication",
            "PUT",
            f"{ROOM_PATH}/publication",
            (ROOM, {"state": "published"}),
            PUBLICATION,
            {"if_match": 3},
            {"state": "published"},
        ),
        Operation(
            "approve_pro_room_publication",
            "POST",
            f"{ROOM_PATH}/publication/approval",
            (ROOM, {"generation": 2, "published_revision": 1}),
            PUBLICATION,
            {"if_match": 3},
            {"generation": 2, "published_revision": 1},
        ),
        Operation(
            "rebind_session_project",
            "POST",
            "/auth/session/project",
            ({"project_id": PROJECT},),
            {"token": "fixture-replacement-session", "expires_at": 1796200000},
            {"session_token": TOKEN},
            {"project_id": PROJECT},
            enterprise=True,
            control=True,
        ),
    ],
    ids=lambda operation: operation.name,
)
@respx.mock
async def test_feature_operation_routing(
    base_url: str, api_key: str, client_type: type[XbergClient | AsyncXbergClient], operation: Operation
) -> None:
    origin = CONTROL_URL if operation.control else base_url
    route = respx.request(operation.verb, origin + operation.path).respond(operation.status, json=operation.response)
    client = client_type(
        api_key=api_key,
        base_url=base_url,
        target="enterprise" if operation.enterprise else "pro",
        control_plane_base_url=CONTROL_URL,
    )
    kwargs = operation.kwargs or {}
    if isinstance(client, AsyncXbergClient):
        async with client:
            result = await getattr(client, operation.name)(*operation.args, **kwargs)
    else:
        with client:
            result = getattr(client, operation.name)(*operation.args, **kwargs)
    assert route.call_count == 1
    request = route.calls.last.request
    assert request.headers.get("authorization") == f"Bearer {kwargs.get('session_token', api_key)}"
    project_header = None if operation.name == "get_job_page_inventory" else kwargs.get("project_id")
    assert request.headers.get("x-project-id") == project_header
    assert request.headers.get("if-match") == ('"3"' if "if_match" in kwargs else None)
    assert (json.loads(request.content) if request.content else None) == operation.body
    if operation.response is None:
        assert result is None
    else:
        assert result.to_dict() == operation.response


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@pytest.mark.parametrize(
    ("name", "path", "payload"),
    [
        ("get_pro_public_room", "/public/rooms/published", {"name": "Room"}),
        (
            "list_pro_public_room_items",
            "/public/rooms/published/items",
            {"items": [], "total": 0, "limit": 10, "offset": 0},
        ),
    ],
)
@respx.mock
async def test_pro_public_room_exposes_publication_identity(
    base_url: str,
    api_key: str,
    client_type: type[XbergClient | AsyncXbergClient],
    *,
    name: str,
    path: str,
    payload: dict[str, Any],
) -> None:
    publication_id = "a" * 64
    route = respx.get(base_url + path).respond(200, json=payload, headers={"X-Xberg-Room-Publication": publication_id})
    client = client_type(api_key=api_key, base_url=base_url, headers={"Cookie": "fixture=secret", "X-Project-ID": ROOM})
    if isinstance(client, AsyncXbergClient):
        async with client:
            result = await getattr(client, name)("published")
    else:
        with client:
            result = getattr(client, name)("published")
    assert route.call_count == 1
    assert "authorization" not in route.calls.last.request.headers
    assert "cookie" not in route.calls.last.request.headers
    assert "X-Project-ID" not in route.calls.last.request.headers
    assert result.publication_id == publication_id
    assert result.metadata.to_dict() == payload


@pytest.mark.parametrize("publication_id", [None, "not-an-identity"])
@respx.mock
def test_pro_public_room_rejects_missing_or_malformed_identity(
    base_url: str,
    api_key: str,
    publication_id: str | None,
) -> None:
    headers = {} if publication_id is None else {"X-Xberg-Room-Publication": publication_id}
    respx.get(f"{base_url}/public/rooms/published").respond(200, json={"name": "Room"}, headers=headers)
    with (
        XbergClient(api_key=api_key, base_url=base_url, target="pro") as client,
        pytest.raises(XbergError, match="invalid publication identity"),
    ):
        client.get_pro_public_room("published")


@respx.mock
def test_rebind_returns_new_session_without_changing_client_credential(base_url: str, api_key: str) -> None:
    rebind = respx.post(f"{CONTROL_URL}/auth/session/project").respond(
        200, json={"token": "new-human-session", "expires_at": 1796200000}
    )
    profile = respx.get(f"{CONTROL_URL}/auth/profile").respond(200, json={"user_id": "alice", "display_name": "Test"})
    with XbergClient(
        api_key=api_key,
        base_url=base_url,
        target="enterprise",
        control_plane_base_url=CONTROL_URL,
        control_plane_token="stored-backend-credential",
    ) as client:
        result = client.rebind_session_project({"project_id": PROJECT}, session_token=TOKEN)
        client.get_user_profile()
    assert result.token == "new-human-session"
    assert rebind.calls.last.request.headers["authorization"] == f"Bearer {TOKEN}"
    assert profile.calls.last.request.headers["authorization"] == "Bearer stored-backend-credential"


@pytest.mark.parametrize("token", [None, " "])
@respx.mock
def test_pro_invitation_rejects_missing_or_blank_human_session(base_url: str, api_key: str, token: Any) -> None:
    with (
        XbergClient(api_key=api_key, base_url=base_url, target="pro") as client,
        pytest.raises(ValueError, match="session_token"),
    ):
        client.pro_accept_invitation({"token": "invitation-token"}, session_token=token)
    assert len(respx.calls) == 0


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@pytest.mark.parametrize(
    ("name", "verb", "path", "args", "kwargs"),
    [
        ("pro_invite_user", "POST", INVITE_PATH, (PROJECT, INVITATION_BODY), {"session_token": TOKEN}),
        ("pro_revoke_invitation", "DELETE", f"{INVITE_PATH}/{INVITE}", (PROJECT, INVITE), {"session_token": TOKEN}),
        ("pro_accept_invitation", "POST", "/v1/invitations/accept", ({"token": INVITE},), {"session_token": TOKEN}),
        (
            "set_pro_room_publication",
            "PUT",
            f"{ROOM_PATH}/publication",
            (ROOM, {"state": "published"}),
            {"if_match": 3},
        ),
        (
            "approve_pro_room_publication",
            "POST",
            f"{ROOM_PATH}/publication/approval",
            (ROOM, {"generation": 2, "published_revision": 1}),
            {"if_match": 3},
        ),
    ],
)
@respx.mock
async def test_sensitive_write_does_not_replay_ambiguous_transport_failure(
    base_url: str,
    api_key: str,
    client_type: type[XbergClient | AsyncXbergClient],
    *,
    name: str,
    verb: str,
    path: str,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> None:
    route = respx.request(verb, base_url + path).mock(side_effect=httpx.ReadError("response lost after send"))
    client = client_type(api_key=api_key, base_url=base_url, target="pro", retries=1)
    if isinstance(client, AsyncXbergClient):
        async with client:
            with pytest.raises(XbergError, match="network error"):
                await getattr(client, name)(*args, **kwargs)
    else:
        with client, pytest.raises(XbergError, match="network error"):
            getattr(client, name)(*args, **kwargs)
    assert route.call_count == 1


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@respx.mock
async def test_pro_invite_and_revoke_use_the_path_project_without_an_inherited_selector(
    base_url: str, api_key: str, client_type: type[XbergClient | AsyncXbergClient]
) -> None:
    invite = respx.post(base_url + INVITE_PATH).respond(201, json=INVITATION_RESPONSE)
    revoke = respx.delete(f"{base_url}{INVITE_PATH}/{INVITE}").respond(204)
    client = client_type(api_key=api_key, base_url=base_url, target="pro", headers={"X-Project-ID": ROOM})
    if isinstance(client, AsyncXbergClient):
        async with client:
            response = await client.pro_invite_user(PROJECT, INVITATION_BODY, session_token=TOKEN)
            await client.pro_revoke_invitation(PROJECT, str(response.id), session_token=TOKEN)
    else:
        with client:
            response = client.pro_invite_user(PROJECT, INVITATION_BODY, session_token=TOKEN)
            client.pro_revoke_invitation(PROJECT, str(response.id), session_token=TOKEN)
    assert invite.call_count == revoke.call_count == 1
    for route in (invite, revoke):
        wire = route.calls.last.request
        assert "X-Project-ID" not in wire.headers
        assert wire.headers["Authorization"] == f"Bearer {TOKEN}"
        assert not wire.url.query


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@pytest.mark.parametrize("project_id", [None, PROJECT])
@respx.mock
async def test_pro_accept_invitation_does_not_inherit_project_or_cookies_and_never_redirects(
    base_url: str,
    api_key: str,
    client_type: type[XbergClient | AsyncXbergClient],
    project_id: str | None,
) -> None:
    route = respx.post(base_url + "/v1/invitations/accept").respond(
        307,
        headers={"Location": base_url + "/unexpected"},
    )
    redirected = respx.post(base_url + "/unexpected").respond(200, json=MEMBER_RESPONSE)
    client = client_type(
        api_key=api_key,
        base_url=base_url,
        target="pro",
        headers={"X-Project-ID": ROOM, "Cookie": "ambient=fixture", "X-Api-Key": api_key},
    )
    client._http.follow_redirects = True
    if isinstance(client, AsyncXbergClient):
        async with client:
            with pytest.raises(XbergError) as raised:
                await client.pro_accept_invitation({"token": INVITE}, session_token=TOKEN, project_id=project_id)
    else:
        with client, pytest.raises(XbergError) as raised:
            client.pro_accept_invitation({"token": INVITE}, session_token=TOKEN, project_id=project_id)
    assert raised.value.status_code == 307
    assert route.call_count == 1
    assert not redirected.called
    headers = route.calls.last.request.headers
    assert headers["authorization"] == f"Bearer {TOKEN}"
    assert headers.get("x-project-id") == project_id
    assert "cookie" not in headers
    assert "x-api-key" not in headers


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@pytest.mark.parametrize(
    ("error", "opt_in"),
    [(httpx.ConnectError("connection never established"), False), (httpx.ReadTimeout("response lost"), True)],
)
@respx.mock
async def test_sensitive_write_can_retry_before_send_or_with_explicit_opt_in(
    base_url: str,
    api_key: str,
    client_type: type[XbergClient | AsyncXbergClient],
    error: httpx.TransportError,
    opt_in: bool,
) -> None:
    route = respx.delete(base_url + f"{INVITE_PATH}/{INVITE}").mock(
        side_effect=[error, httpx.Response(204)],
    )
    client = client_type(api_key=api_key, base_url=base_url, target="pro", retries=1, retry_non_idempotent=opt_in)
    if isinstance(client, AsyncXbergClient):
        async with client:
            await client.pro_revoke_invitation(PROJECT, INVITE, session_token=TOKEN)
    else:
        with client:
            client.pro_revoke_invitation(PROJECT, INVITE, session_token=TOKEN)
    assert route.call_count == 2


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@respx.mock
async def test_pro_revoke_invitation_does_not_handle_uncertain_gateway_status_as_idempotent(
    base_url: str,
    api_key: str,
    client_type: type[XbergClient | AsyncXbergClient],
) -> None:
    route = respx.delete(base_url + f"{INVITE_PATH}/{INVITE}").respond(503)
    client = client_type(api_key=api_key, base_url=base_url, target="pro", retries=1)
    if isinstance(client, AsyncXbergClient):
        async with client:
            with pytest.raises(XbergError) as raised:
                await client.pro_revoke_invitation(PROJECT, INVITE, session_token=TOKEN)
    else:
        with client, pytest.raises(XbergError) as raised:
            client.pro_revoke_invitation(PROJECT, INVITE, session_token=TOKEN)
    assert raised.value.status_code == 503
    assert route.call_count == 1


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@pytest.mark.parametrize("tier", ["pro", "enterprise"])
@pytest.mark.parametrize(
    ("name", "verb", "path", "args", "successful_response"),
    [
        (
            "add_room_member",
            "POST",
            f"{ROOM_PATH}/members",
            (ROOM, {"user_id": "alice", "role": "VIEWER"}),
            ROOM_MEMBER,
        ),
        (
            "change_room_member_role",
            "PATCH",
            f"{ROOM_PATH}/members/alice",
            (ROOM, "alice", {"role": "VIEWER"}),
            ROOM_MEMBER,
        ),
        ("remove_room_member", "DELETE", f"{ROOM_PATH}/members/alice", (ROOM, "alice"), None),
        ("transfer_room_ownership", "POST", f"{ROOM_PATH}/ownership", (ROOM, {"user_id": "alice"}), None),
        ("leave_room", "POST", f"{ROOM_PATH}/leave", (ROOM,), None),
    ],
)
@pytest.mark.parametrize("failure", ["response_lost", "gateway_unavailable", "connection_failed", "rate_limited"])
@respx.mock
async def test_room_grant_writes_retry_only_when_request_was_not_applied(
    base_url: str,
    api_key: str,
    client_type: type[XbergClient | AsyncXbergClient],
    *,
    tier: Literal["pro", "enterprise"],
    name: str,
    verb: str,
    path: str,
    args: tuple[Any, ...],
    successful_response: dict[str, Any] | None,
    failure: str,
) -> None:
    failures = {
        "response_lost": httpx.ReadError("response lost after send"),
        "gateway_unavailable": httpx.Response(503),
        "connection_failed": httpx.ConnectError("connection never established"),
        "rate_limited": httpx.Response(429, headers={"Retry-After": "0"}),
    }
    error = failures[failure]
    status = 201 if name == "add_room_member" else (200 if successful_response is not None else 204)
    route = respx.request(verb, base_url + path).mock(
        side_effect=[error, httpx.Response(status, json=successful_response)],
    )
    client = client_type(api_key=api_key, base_url=base_url, target=tier, retries=1)
    should_retry = failure in {"connection_failed", "rate_limited"}
    outcome = nullcontext() if should_retry else pytest.raises(XbergError)
    with outcome as raised:
        if isinstance(client, AsyncXbergClient):
            async with client:
                await getattr(client, name)(*args)
        else:
            with client:
                getattr(client, name)(*args)
    if raised is not None:
        assert raised.value.status_code == (503 if failure == "gateway_unavailable" else None)
    assert route.call_count == (2 if should_retry else 1)
