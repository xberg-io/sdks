"""Wire contract of the operations and options Pro 0.9.0 added."""

from __future__ import annotations

import json
from typing import Any, NamedTuple
from uuid import UUID

import httpx
import pytest
import respx

from xberg_io_sdk import AsyncXbergClient, ConflictError, PreconditionFailedError, TierError, XbergClient, XbergError

PROJECT = "11111111-1111-4111-8111-111111111111"
ROOM = "22222222-2222-4222-8222-222222222222"
DOCUMENT = "33333333-3333-4333-8333-333333333333"
COLLECTION = "44444444-4444-4444-8444-444444444444"
DELETION = "55555555-5555-4555-8555-555555555555"
NOW = "2026-12-27T00:00:00+00:00"
API_KEY = "kz_fixture"
SESSION = "fixture-human-session"
ROOM_BODY = {
    "id": ROOM,
    "project_id": PROJECT,
    "name": "Board pack",
    "version": 7,
    "created_by": "owner",
    "created_at": NOW,
    "updated_at": NOW,
    "rights": {"permissions": ["data_room.read"]},
}
VERSION = {
    "job_id": DOCUMENT,
    "version_sequence": 2,
    "content_hash": None,
    "status": "completed_with_errors",
    "filename": "a.pdf",
    "mime_type": "application/pdf",
    "file_size_bytes": 3,
    "pages_extracted": 1,
    "billable_pages": 1,
    "created_at": NOW,
}
ROLE_REQUEST = {"name": "reader", "permissions": ["data_room.read"]}
ROLE = {**ROLE_REQUEST, "id": DOCUMENT}
KEY_REQUEST = {"name": "ci", "role_id": DOCUMENT, "scope": "read"}
KEY = {
    "id": COLLECTION,
    "key": "kz_once",
    "key_prefix": "kz_once",
    "name": "ci",
    "project_id": PROJECT,
    "scope": "read",
    "created_at": NOW,
}


class Operation(NamedTuple):
    name: str
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    verb: str
    raw_path: str
    response: Any
    status: int = 200
    headers: dict[str, str] = {}
    body: dict[str, Any] | None = None
    needs_session: bool = False
    one_time: bool = False


OPERATIONS = [
    Operation(
        "list_document_versions",
        ("a/b",),
        {"limit": 5, "offset": 2, "project_id": PROJECT},
        "GET",
        "/v1/documents/a%2Fb/versions?limit=5&offset=2",
        [VERSION],
        headers={"X-Project-ID": PROJECT},
    ),
    Operation(
        "get_captioning_capabilities",
        (),
        {"session_token": SESSION, "project_id": PROJECT},
        "GET",
        f"/v1/enrich/captioning-capabilities?project_id={PROJECT}",
        {"providers": ["ollama"]},
        needs_session=True,
    ),
    Operation(
        "pro_list_project_roles",
        ("a/b",),
        {"session_token": SESSION, "limit": 5, "offset": 2},
        "GET",
        "/v1/projects/a%2Fb/roles?limit=5&offset=2",
        {"roles": [ROLE], "total": 1, "limit": 5, "offset": 2},
        needs_session=True,
    ),
    Operation(
        "pro_create_project_role",
        ("a/b", ROLE_REQUEST),
        {"session_token": SESSION},
        "POST",
        "/v1/projects/a%2Fb/roles",
        ROLE,
        201,
        body=ROLE_REQUEST,
        needs_session=True,
        one_time=True,
    ),
    Operation(
        "pro_create_role_bound_api_key",
        ("a/b", KEY_REQUEST),
        {"session_token": SESSION},
        "POST",
        "/v1/projects/a%2Fb/api-keys/role-bound",
        KEY,
        201,
        body=KEY_REQUEST,
        needs_session=True,
        one_time=True,
    ),
    Operation(
        "rag_ranked_full_text_documents_availability",
        ("a/b",),
        {"project_id": PROJECT, "collection_id": UUID(COLLECTION)},
        "GET",
        "/v1/rag/collections/a%2Fb/ranked-full-text-documents-availability",
        {"available": True},
        headers={"X-Project-ID": PROJECT, "X-Collection-ID": COLLECTION},
    ),
    Operation(
        "rag_retrieve_ranked_full_text_documents",
        ("a/b", {"query": "q", "top_k": 3}),
        {"project_id": PROJECT, "collection_id": COLLECTION},
        "POST",
        "/v1/rag/collections/a%2Fb/retrieve-ranked-full-text-documents",
        {"mode": "full_text", "documents": []},
        headers={"X-Project-ID": PROJECT, "X-Collection-ID": COLLECTION},
        body={"query": "q", "top_k": 3},
    ),
    Operation(
        "remove_room_item_at_revision",
        ("a/b", "c?d"),
        {"if_match": 7, "project_id": PROJECT, "session_token": SESSION},
        "DELETE",
        "/v1/rooms/a%2Fb/items/c%3Fd/revision-bound",
        None,
        204,
        headers={"X-Project-ID": PROJECT, "If-Match": '"7"'},
        one_time=True,
    ),
    Operation(
        "restore_observed_room",
        ("a/b", {"deletion_token": DELETION}),
        {"project_id": PROJECT, "session_token": SESSION},
        "POST",
        "/v1/rooms/a%2Fb/restore-observed",
        ROOM_BODY,
        headers={"X-Project-ID": PROJECT},
        body={"deletion_token": DELETION},
        one_time=True,
    ),
]
BY_NAME = [pytest.param(operation, id=operation.name) for operation in OPERATIONS]
BOTH_CLIENTS = pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
SELECTORS = ("X-Project-ID", "X-Collection-ID", "If-Match")


async def call(client: XbergClient | AsyncXbergClient, name: str, *args: Any, **kwargs: Any) -> Any:
    result = getattr(client, name)(*args, **kwargs)
    return await result if isinstance(client, AsyncXbergClient) else result


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def skip(_seconds: float) -> None:
        return None

    monkeypatch.setattr("xberg_io_sdk.client.time.sleep", lambda _: None)
    monkeypatch.setattr("xberg_io_sdk.client.asyncio.sleep", skip)


@BOTH_CLIENTS
@pytest.mark.parametrize("operation", BY_NAME)
@respx.mock
async def test_wire_contract(base_url: str, client_type, operation: Operation) -> None:
    answer = httpx.Response(operation.status, json=operation.response) if operation.response else httpx.Response(204)
    route = respx.route().mock(return_value=answer)

    result = await call(
        client_type(base_url=base_url, api_key=API_KEY, target="pro"),
        operation.name,
        *operation.args,
        **operation.kwargs,
    )

    request = route.calls.last.request
    assert request.method == operation.verb
    assert request.url.raw_path.decode() == operation.raw_path
    assert {name: request.headers[name] for name in SELECTORS if name in request.headers} == operation.headers
    assert request.headers["Authorization"] == f"Bearer {operation.kwargs.get('session_token', API_KEY)}"
    assert (json.loads(request.content) if request.content else None) == operation.body
    if isinstance(result, list):
        assert [item.to_dict() for item in result] == operation.response
    else:
        assert (result and result.to_dict()) == operation.response


@BOTH_CLIENTS
@pytest.mark.parametrize("operation", BY_NAME)
@respx.mock
async def test_enterprise_is_refused_before_the_wire(base_url: str, client_type, operation: Operation) -> None:
    with pytest.raises(TierError) as raised:
        await call(
            client_type(base_url=base_url, target="enterprise"), operation.name, *operation.args, **operation.kwargs
        )

    assert (raised.value.method, raised.value.required) == (operation.name, "pro")
    assert respx.calls.call_count == 0


@BOTH_CLIENTS
@pytest.mark.parametrize("token", [None, "", " "])
@pytest.mark.parametrize("operation", [pytest.param(o, id=o.name) for o in OPERATIONS if o.needs_session])
@respx.mock
async def test_session_token_is_required(base_url: str, client_type, operation: Operation, token: str | None) -> None:
    kwargs = {**operation.kwargs, "session_token": token}
    with pytest.raises(ValueError, match="session_token"):
        await call(client_type(base_url=base_url, target="pro"), operation.name, *operation.args, **kwargs)

    assert respx.calls.call_count == 0


@BOTH_CLIENTS
@pytest.mark.parametrize("failure", [httpx.Response(503, json={}), httpx.ReadError("response lost")])
@pytest.mark.parametrize("operation", [pytest.param(o, id=o.name) for o in OPERATIONS if o.one_time])
@respx.mock
async def test_writes_are_not_replayed(
    base_url: str, client_type, operation: Operation, failure: httpx.Response | httpx.TransportError
) -> None:
    route = respx.route().mock(side_effect=[failure, httpx.Response(404, json={})])
    with pytest.raises(XbergError) as raised:
        await call(
            client_type(base_url=base_url, target="pro", retries=2), operation.name, *operation.args, **operation.kwargs
        )

    assert raised.value.status != 404
    assert route.call_count == 1


@BOTH_CLIENTS
@pytest.mark.parametrize("project_id", ["", " "])
@respx.mock
async def test_blank_selectors_are_refused(base_url: str, client_type, project_id: str) -> None:
    client = client_type(base_url=base_url, target="pro")
    with pytest.raises(ValueError, match="project ID must not be blank"):
        await call(client, "rag_ranked_full_text_documents_availability", "docs", project_id=project_id)
    with pytest.raises(ValueError, match="collection ID must not be blank"):
        await call(client, "rag_retrieve_ranked_full_text_documents", "docs", {"query": "q"}, collection_id=" ")

    assert respx.calls.call_count == 0


@BOTH_CLIENTS
@respx.mock
async def test_optional_selectors_are_omitted_by_default(base_url: str, client_type) -> None:
    route = respx.route().respond(200, json={"mode": "full_text", "documents": []})
    await call(
        client_type(base_url=base_url, target="pro"), "rag_retrieve_ranked_full_text_documents", "docs", {"query": "q"}
    )

    assert not {"x-project-id", "x-collection-id"} & set(route.calls.last.request.headers)


@BOTH_CLIENTS
@respx.mock
async def test_stale_observations_raise_typed_errors(base_url: str, client_type) -> None:
    stale = {"error": {"code": "stale_room_deletion", "message": "deleted again"}}
    respx.post(f"{base_url}/v1/rooms/{ROOM}/restore-observed").respond(409, json=stale)
    respx.delete(f"{base_url}/v1/rooms/{ROOM}/items/{DOCUMENT}/revision-bound").respond(412, json={})
    client = client_type(base_url=base_url, target="pro")

    with pytest.raises(ConflictError) as raised:
        await call(client, "restore_observed_room", ROOM, {"deletion_token": DELETION})
    assert raised.value.code == "stale_room_deletion"
    with pytest.raises(PreconditionFailedError):
        await call(client, "remove_room_item_at_revision", ROOM, DOCUMENT, if_match=6)


@BOTH_CLIENTS
@respx.mock
async def test_room_list_follows_cursor_pages(base_url: str, client_type) -> None:
    deleted = {**ROOM_BODY, "deleted_at": NOW, "deletion_token": DELETION}
    page = {"rooms": [deleted], "total": 2, "limit": 1, "offset": 0, "next_cursor": "next+page"}
    route = respx.get(f"{base_url}/v1/rooms").respond(200, json=page)
    client = client_type(base_url=base_url, target="pro")

    first = await call(client, "list_rooms", state="deleted", limit=1, cursor_pagination=True)
    await call(client, "list_rooms", state="deleted", limit=1, cursor=first.additional_properties["next_cursor"])
    await call(client, "list_rooms")
    await call(client, "list_rooms", project_id=PROJECT, session_token="session")

    assert route.calls.last.request.headers["X-Project-ID"] == PROJECT
    assert route.calls.last.request.headers["Authorization"] == "Bearer session"
    assert first.rooms[0].additional_properties["deletion_token"] == DELETION
    requests = [item.request for item in route.calls]
    assert [request.headers.get("X-Rooms-Pagination") for request in requests] == ["cursor", None, None, None]
    assert [dict(request.url.params) for request in requests] == [
        {"state": "deleted", "limit": "1"},
        {"state": "deleted", "limit": "1", "cursor": "next+page"},
        {},
        {},
    ]


@BOTH_CLIENTS
@respx.mock
async def test_download_sends_the_version_and_is_still_retried_as_a_read(base_url: str, client_type) -> None:
    route = respx.get(f"{base_url}/v1/rooms/{ROOM}/items/{DOCUMENT}/download")
    route.side_effect = [httpx.Response(503, json={}), httpx.Response(200, content=b"%PDF")]
    client = client_type(base_url=base_url, target="pro", retries=1)

    assert await call(client, "download_room_item", ROOM, DOCUMENT, if_match=7, project_id=PROJECT) == b"%PDF"

    assert route.call_count == 2
    assert route.calls.last.request.headers["If-Match"] == '"7"'
    assert route.calls.last.request.headers["X-Project-ID"] == PROJECT


@BOTH_CLIENTS
@respx.mock
async def test_new_room_options_are_refused_on_enterprise(base_url: str, client_type) -> None:
    client = client_type(base_url=base_url, target="enterprise")
    for name, args, kwargs in (
        ("list_rooms", (), {"cursor": "next"}),
        ("list_rooms", (), {"cursor_pagination": True}),
        ("download_room_item", (ROOM, DOCUMENT), {"if_match": 7}),
    ):
        with pytest.raises(TierError):
            await call(client, name, *args, **kwargs)

    assert respx.calls.call_count == 0
