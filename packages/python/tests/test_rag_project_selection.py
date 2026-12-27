"""Every RAG method takes a per-call Pro project and sends it as ``X-Project-ID``."""

from __future__ import annotations

from typing import Any

import pytest
import respx

from xberg_io_sdk import AsyncXbergClient, TierError, XbergClient

PROJECT = "11111111-1111-4111-8111-111111111111"
DOCS = "/v1/rag/collections/docs"
BODY = {"key": "value"}

METHODS: list[tuple[str, tuple[Any, ...], str, str, dict[str, Any]]] = [
    ("list_rag_collections", (), "GET", "/v1/rag/collections", {}),
    ("create_rag_collection", (BODY,), "POST", "/v1/rag/collections", {}),
    ("get_rag_collection", ("docs",), "GET", DOCS, {}),
    ("delete_rag_collection", ("docs",), "DELETE", DOCS, {}),
    ("list_rag_documents", ("docs",), "GET", f"{DOCS}/documents", {"documents": [], "limit": 50}),
    ("add_rag_documents", ("docs", BODY), "POST", f"{DOCS}/documents", {}),
    ("delete_rag_documents", ("docs", BODY), "DELETE", f"{DOCS}/documents", {}),
    ("reindex_rag_document", ("docs", "d1", BODY), "POST", f"{DOCS}/documents/d1/reindex", {}),
    ("rag_retrieve", ("docs", BODY), "POST", f"{DOCS}/retrieve", {}),
    (
        "rag_ranked_full_text_availability",
        ("docs",),
        "GET",
        f"{DOCS}/ranked-full-text-availability",
        {"available": True},
    ),
    (
        "rag_retrieve_ranked_full_text",
        ("docs", {"query": "q"}),
        "POST",
        f"{DOCS}/retrieve-ranked-full-text",
        {
            "mode": "full_text",
            "chunks": [],
            "latency_breakdown": {"retrieve_ms": 1, "total_ms": 2},
            "rerank": {"status": "not_requested"},
        },
    ),
    ("migrate_rag_embeddings", ("docs", BODY), "POST", f"{DOCS}/migrate-embeddings", {}),
    ("get_rag_migration_job", ("docs", "j1"), "GET", f"{DOCS}/migrate-embeddings/j1", {}),
    ("get_rag_job", ("j1",), "GET", "/v1/rag/jobs/j1", {}),
    ("list_managed_embedding_presets", (), "GET", "/v1/rag/embedding-presets", {"presets": []}),
]
IDS = [method[0] for method in METHODS]


async def call(client: XbergClient | AsyncXbergClient, name: str, args: tuple[Any, ...], **kwargs: Any) -> Any:
    result = getattr(client, name)(*args, **kwargs)
    return await result if isinstance(client, AsyncXbergClient) else result


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@pytest.mark.parametrize(("name", "args", "verb", "path", "response"), METHODS, ids=IDS)
@respx.mock
async def test_project_is_sent_only_when_given(
    *, base_url: str, client_type, name: str, args: tuple[Any, ...], verb: str, path: str, response: dict[str, Any]
) -> None:
    route = respx.route(method=verb, url=f"{base_url}{path}").respond(200, json=response)
    client = client_type(base_url=base_url, target="pro")

    await call(client, name, args)
    await call(client, name, args, project_id=PROJECT)

    assert [item.request.headers.get("X-Project-ID") for item in route.calls] == [None, PROJECT]
    assert route.calls[0].request.content == route.calls[1].request.content


@pytest.mark.parametrize("client_type", [XbergClient, AsyncXbergClient])
@pytest.mark.parametrize(("name", "args"), [method[:2] for method in METHODS], ids=IDS)
@respx.mock
async def test_project_is_refused_before_the_wire(base_url: str, client_type, name: str, args: tuple[Any, ...]) -> None:
    with pytest.raises(TierError, match=r"RAG project selection\(\) is not available on the 'enterprise' tier"):
        await call(client_type(base_url=base_url, target="enterprise"), name, args, project_id=PROJECT)
    with pytest.raises(ValueError, match="Pro project ID must not be blank"):
        await call(client_type(base_url=base_url, target="pro"), name, args, project_id=" ")

    assert respx.calls.call_count == 0
