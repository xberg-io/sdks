"""Tests for ``get_job`` / ``wait_for_job`` / ``wait_for_jobs`` / ``cancel_job`` (polling, timeouts, cancel)."""

from __future__ import annotations

import asyncio
import gc
import json
import time
from contextlib import nullcontext
from typing import TYPE_CHECKING
from uuid import UUID

import httpx
import pytest
import respx

from tests.conftest import make_extraction_result, make_job_payload
from xberg_io_sdk import AsyncXbergClient, ValidationError, XbergClient, XbergError
from xberg_io_sdk import TimeoutError as ClientTimeoutError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator


@respx.mock
def test_get_job_sync_returns_typed_job(base_url: str, api_key: str) -> None:
    job_id = "11111111-1111-1111-1111-111111111111"
    respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="processing")),
    )

    with XbergClient(api_key=api_key, base_url=base_url) as client:
        job = client.get_job(job_id)

    assert str(job.id) == job_id
    assert job.status == "processing"
    assert job.filename == "invoice.pdf"


@respx.mock
def test_wait_for_job_sync_returns_immediately_when_completed(base_url: str, api_key: str) -> None:
    job_id = "22222222-2222-2222-2222-222222222222"
    route = respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        return_value=httpx.Response(
            200,
            json=make_job_payload(job_id=job_id, status="completed", result=make_extraction_result()),
        ),
    )

    start = time.monotonic()
    with XbergClient(api_key=api_key, base_url=base_url) as client:
        job = client.wait_for_job(job_id, poll_interval=0.01, timeout=5.0)
    elapsed = time.monotonic() - start

    assert job.status == "completed"
    assert route.call_count == 1
    assert elapsed < 1.0


@respx.mock
def test_wait_for_job_sync_polls_until_terminal(base_url: str, api_key: str) -> None:
    job_id = "33333333-3333-3333-3333-333333333333"
    route = respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        side_effect=[
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="pending")),
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="processing")),
            httpx.Response(
                200,
                json=make_job_payload(job_id=job_id, status="completed", result=make_extraction_result()),
            ),
        ],
    )

    with XbergClient(api_key=api_key, base_url=base_url) as client:
        job = client.wait_for_job(job_id, poll_interval=0.01, timeout=5.0, backoff="constant")

    assert job.status == "completed"
    assert route.call_count == 3


@respx.mock
def test_wait_for_job_sync_raises_on_failed_terminal_status(base_url: str, api_key: str) -> None:
    job_id = "44444444-4444-4444-4444-444444444444"
    respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        return_value=httpx.Response(
            200,
            json=make_job_payload(job_id=job_id, status="failed"),
        ),
    )

    with (
        XbergClient(api_key=api_key, base_url=base_url) as client,
        pytest.raises(XbergError, match="failed"),
    ):
        client.wait_for_job(job_id, poll_interval=0.01, timeout=1.0)


@respx.mock
def test_wait_for_job_sync_times_out_when_never_terminal(base_url: str, api_key: str) -> None:
    job_id = "55555555-5555-5555-5555-555555555555"
    respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="processing")),
    )

    with (
        XbergClient(api_key=api_key, base_url=base_url) as client,
        pytest.raises(ClientTimeoutError, match="terminal status"),
    ):
        client.wait_for_job(job_id, poll_interval=0.05, timeout=0.15)


@pytest.mark.asyncio
@respx.mock
async def test_wait_for_job_async_polls_until_terminal(base_url: str, api_key: str) -> None:
    job_id = "66666666-6666-6666-6666-666666666666"
    route = respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        side_effect=[
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="pending")),
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed")),
        ],
    )

    async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
        job = await client.wait_for_job(job_id, poll_interval=0.01, timeout=2.0)

    assert job.status == "completed"
    assert route.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_wait_for_job_async_times_out(base_url: str, api_key: str) -> None:
    job_id = "77777777-7777-7777-7777-777777777777"
    respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="processing")),
    )

    async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
        with pytest.raises(ClientTimeoutError):
            await client.wait_for_job(job_id, poll_interval=0.02, timeout=0.1)


@respx.mock
def test_wait_for_job_exponential_backoff_increases_interval(
    monkeypatch: pytest.MonkeyPatch, base_url: str, api_key: str
) -> None:
    """Verify the exponential backoff actually scales the sleep delay each iteration."""
    job_id = "88888888-8888-8888-8888-888888888888"
    respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        side_effect=[
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="pending")),
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="processing")),
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed")),
        ],
    )

    sleeps: list[float] = []

    def _record_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    from xberg_io_sdk import client as client_module

    monkeypatch.setattr(client_module.time, "sleep", _record_sleep)

    with XbergClient(api_key=api_key, base_url=base_url) as client:
        client.wait_for_job(job_id, poll_interval=0.5, timeout=10.0, backoff="exponential")

    assert len(sleeps) == 2
    assert sleeps[0] == pytest.approx(0.5)
    assert sleeps[1] == pytest.approx(1.0)


@respx.mock
def test_wait_for_job_constant_backoff_keeps_interval_steady(
    monkeypatch: pytest.MonkeyPatch, base_url: str, api_key: str
) -> None:
    job_id = "99999999-9999-9999-9999-999999999999"
    respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        side_effect=[
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="pending")),
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="pending")),
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed")),
        ],
    )

    sleeps: list[float] = []
    from xberg_io_sdk import client as client_module

    monkeypatch.setattr(client_module.time, "sleep", sleeps.append)

    with XbergClient(api_key=api_key, base_url=base_url) as client:
        client.wait_for_job(job_id, poll_interval=0.25, timeout=10.0, backoff="constant")

    assert sleeps == [pytest.approx(0.25), pytest.approx(0.25)]


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_bulk_wait_deduplicates_polling_and_fetches_terminal_metadata(
    base_url: str, api_key: str, asynchronous: bool
) -> None:
    first = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    second = "bbbbbbbb-2222-2222-2222-bbbbbbbbbbbb"
    with respx.mock() as router:
        status = router.post(f"{base_url}/v1/jobs/status").mock(
            side_effect=[
                httpx.Response(
                    200, json={"jobs": [{"id": first, "status": "completed"}, {"id": second, "status": "processing"}]}
                ),
                httpx.Response(200, json={"jobs": [{"id": second, "status": "completed"}]}),
            ]
        )
        details = [
            router.get(f"{base_url}/v1/jobs/{job_id}").mock(
                return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
            )
            for job_id in (first, second)
        ]

        if asynchronous:
            async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
                jobs = await client.wait_for_jobs([first, UUID(second), UUID(first)], poll_interval=0.01)
        else:
            with XbergClient(api_key=api_key, base_url=base_url) as client:
                jobs = client.wait_for_jobs([first, UUID(second), UUID(first)], poll_interval=0.01)

    assert [str(job.id) for job in jobs] == [first, second, first]
    assert [json.loads(call.request.content)["job_ids"] for call in status.calls] == [[first, second], [second]]
    assert [route.call_count for route in details] == [1, 1]


def _fake_job_clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Drive the client's monotonic clock from its own sync and async sleeps; returns the recorded delays."""
    from types import SimpleNamespace

    from xberg_io_sdk import client as client_module

    sleeps: list[float] = []

    async def advance_async(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: sum(sleeps), sleep=sleeps.append))
    monkeypatch.setattr(client_module.asyncio, "sleep", advance_async)
    monkeypatch.setattr(client_module.secrets, "randbelow", lambda _: 10)
    return sleeps


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("timeout", [40.0, 100.0])
async def test_bulk_wait_obeys_long_retry_after_and_deadline(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch, timeout: float, asynchronous: bool
) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    sleeps = _fake_job_clock(monkeypatch)
    with respx.mock(assert_all_called=False) as router:
        status = router.post(f"{base_url}/v1/jobs/status").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": "65"}),
                httpx.Response(200, json={"jobs": [{"id": job_id, "status": "completed"}]}),
            ]
        )
        detail = router.get(f"{base_url}/v1/jobs/{job_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        if asynchronous:
            async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
                if timeout < 65:
                    with pytest.raises(ClientTimeoutError):
                        await client.wait_for_jobs([job_id], timeout=timeout)
                else:
                    assert str((await client.wait_for_jobs([job_id], timeout=timeout))[0].id) == job_id
        else:
            with XbergClient(api_key=api_key, base_url=base_url) as client:
                if timeout < 65:
                    with pytest.raises(ClientTimeoutError):
                        client.wait_for_jobs([job_id], timeout=timeout)
                else:
                    assert str(client.wait_for_jobs([job_id], timeout=timeout)[0].id) == job_id

    can_retry = timeout > 65
    assert sleeps == [pytest.approx(min(timeout, 65.01))]
    assert status.call_count == (2 if can_retry else 1)
    assert detail.call_count == int(can_retry)


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_bulk_wait_rejects_an_unknown_batch_status(base_url: str, api_key: str, asynchronous: bool) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    with respx.mock(assert_all_called=False) as router:
        batch = router.post(f"{base_url}/v1/jobs/status").mock(
            side_effect=[
                httpx.Response(200, json={"jobs": [{"id": job_id, "status": "unexpected"}]}),
                httpx.Response(200, json={"jobs": [{"id": job_id, "status": "completed"}]}),
            ]
        )
        detail = router.get(f"{base_url}/v1/jobs/{job_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        if asynchronous:
            async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
                with pytest.raises(ValidationError, match="unexpected batch job status entry"):
                    await client.wait_for_jobs([job_id], poll_interval=0.01)
        else:
            with (
                XbergClient(api_key=api_key, base_url=base_url) as client,
                pytest.raises(ValidationError, match="unexpected batch job status entry"),
            ):
                client.wait_for_jobs([job_id], poll_interval=0.01)

    assert batch.call_count == 1
    assert detail.call_count == 0


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("retry_after", ["0", "NaN", "Infinity"])
async def test_wait_rate_limits_leave_normal_retries_available(
    base_url: str, api_key: str, asynchronous: bool, retry_after: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from xberg_io_sdk import client as client_module

    monkeypatch.setattr(client_module, "_RETRY_BACKOFF_BASE", 0.001)
    monkeypatch.setattr(client_module.secrets, "randbelow", lambda _: 0)
    sleeps: list[float] = []
    if not asynchronous:
        monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: sum(sleeps), sleep=sleeps.append))
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    with respx.mock() as router:
        detail = router.get(f"{base_url}/v1/jobs/{job_id}").mock(
            side_effect=[
                httpx.Response(429, headers={"Retry-After": retry_after}),
                httpx.Response(429, headers={"Retry-After": retry_after}),
                httpx.Response(503),
                httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed")),
            ]
        )
        options = {"api_key": api_key, "base_url": base_url, "retries": 1, "retry_on": [503]}
        if asynchronous:
            async with AsyncXbergClient(**options) as client:
                job = await client.wait_for_job(job_id, timeout=1.0)
        else:
            with XbergClient(**options) as client:
                job = client.wait_for_job(job_id, timeout=1.0)

    assert str(job.id) == job_id
    assert detail.call_count == 4
    if not asynchronous:
        assert sleeps[-1] == pytest.approx(0.001)


async def test_async_bulk_detail_reads_overlap_with_a_bounded_window(base_url: str, api_key: str) -> None:
    ids = [str(UUID(int=index)) for index in range(1, 13)]
    active = high_water_mark = 0

    async def detail(request: httpx.Request) -> httpx.Response:
        nonlocal active, high_water_mark
        active += 1
        high_water_mark = max(high_water_mark, active)
        job_id = request.url.path.rsplit("/", 1)[1]
        try:
            await asyncio.sleep(0.01 if job_id == ids[0] else 0.001)
            return httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        finally:
            active -= 1

    with respx.mock() as router:
        router.post(f"{base_url}/v1/jobs/status").mock(
            return_value=httpx.Response(200, json={"jobs": [{"id": job_id, "status": "completed"} for job_id in ids]})
        )
        reads = router.get(path__regex=r"/v1/jobs/[^/]+$").mock(side_effect=detail)
        async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
            jobs = await client.wait_for_jobs(ids, timeout=1.0)

    assert [str(job.id) for job in jobs] == ids
    assert 1 < high_water_mark <= 8
    assert active == 0
    assert reads.call_count == len(ids)


async def test_async_bulk_detail_failure_drains_sibling_reads(base_url: str, api_key: str) -> None:
    first, second = [str(UUID(int=index)) for index in (1, 2)]
    sibling_started = asyncio.Event()
    sibling_closed = asyncio.Event()

    async def failing_detail(_request: httpx.Request) -> httpx.Response:
        await sibling_started.wait()
        return httpx.Response(200, json=make_job_payload(job_id=first, status="failed"))

    async def stalled_detail(_request: httpx.Request) -> httpx.Response:
        sibling_started.set()
        try:
            await asyncio.sleep(10)
        finally:
            sibling_closed.set()
        return httpx.Response(200, json=make_job_payload(job_id=second, status="completed"))

    with respx.mock(assert_all_called=False) as router:
        router.post(f"{base_url}/v1/jobs/status").mock(
            return_value=httpx.Response(
                200,
                json={
                    "jobs": [
                        {"id": first, "status": "failed"},
                        {"id": second, "status": "completed"},
                    ]
                },
            )
        )
        router.get(f"{base_url}/v1/jobs/{first}").mock(side_effect=failing_detail)
        router.get(f"{base_url}/v1/jobs/{second}").mock(side_effect=stalled_detail)
        async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
            with pytest.raises(XbergError, match="failed"):
                await client.wait_for_jobs([first, second], timeout=1.0)

    assert sibling_closed.is_set()


def test_sync_wait_closes_a_body_stream_when_the_wait_expires(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from xberg_io_sdk import client as client_module

    clock = 0.0
    reads = 0
    closed = False
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    job_path = f"{base_url}/v1/jobs/{job_id}"
    payload = json.dumps(make_job_payload(job_id=job_id, status="completed")).encode()

    class DrippingBody(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            nonlocal clock, reads
            for byte in payload:
                clock += 0.5
                reads += 1
                yield bytes((byte,))

        def close(self) -> None:
            nonlocal closed
            closed = True

    def headers(request: httpx.Request) -> httpx.Response:
        nonlocal clock
        assert request.extensions["timeout"]["read"] == 1.0
        clock += 0.25
        return httpx.Response(200, stream=DrippingBody())

    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: clock))
    with respx.mock() as router:
        route = router.get(job_path).mock(side_effect=headers)
        with XbergClient(api_key=api_key, base_url=base_url) as client, pytest.raises(ClientTimeoutError):
            client.wait_for_job(job_id, timeout=1.0)

    assert route.call_count == 1
    assert route.calls.last.request.extensions["timeout"]["read"] == 0.75
    assert reads == 2
    assert closed


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_pro_legacy_bulk_wait_falls_back_on_the_archived_router_404(
    base_url: str, api_key: str, asynchronous: bool
) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    with respx.mock() as router:
        batch = router.post(f"{base_url}/v1/jobs/status").mock(
            return_value=httpx.Response(404, json={"error": {"code": "not_found", "message": "Not Found"}})
        )
        detail = router.get(f"{base_url}/v1/jobs/{job_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        if asynchronous:
            async with AsyncXbergClient(base_url=base_url, api_key=api_key, target="pro") as client:
                jobs = await client.wait_for_jobs([job_id])
        else:
            with XbergClient(base_url=base_url, api_key=api_key, target="pro") as client:
                jobs = client.wait_for_jobs([job_id])
    assert [str(job.id) for job in jobs] == [job_id]
    assert batch.call_count == detail.call_count == 1


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize(
    ("http_status", "code"), [(401, "unauthorized"), (404, "job_not_found"), (405, "job_route_disabled")]
)
async def test_bulk_wait_does_not_fallback_on_application_errors(
    base_url: str, api_key: str, http_status: int, code: str, asynchronous: bool
) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    with respx.mock() as router:
        status = router.post(f"{base_url}/v1/jobs/status").mock(
            return_value=httpx.Response(http_status, json={"error": {"code": code}})
        )
        if asynchronous:
            async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
                with pytest.raises(XbergError) as failure:
                    await client.wait_for_jobs([job_id])
        else:
            with XbergClient(api_key=api_key, base_url=base_url) as client, pytest.raises(XbergError) as failure:
                client.wait_for_jobs([job_id])
    assert failure.value.status == http_status
    assert failure.value.code == code
    assert status.call_count == 1


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_bulk_wait_falls_back_on_a_method_not_allowed_route(
    base_url: str, api_key: str, asynchronous: bool
) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    with respx.mock() as router:
        batch = router.post(f"{base_url}/v1/jobs/status").mock(
            return_value=httpx.Response(405, json={"error": {"code": "method_not_allowed", "message": "nope"}})
        )
        detail = router.get(f"{base_url}/v1/jobs/{job_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        if asynchronous:
            async with AsyncXbergClient(base_url=base_url, api_key=api_key) as client:
                jobs = await client.wait_for_jobs([job_id])
        else:
            with XbergClient(base_url=base_url, api_key=api_key) as client:
                jobs = client.wait_for_jobs([job_id])
    assert [str(job.id) for job in jobs] == [job_id]
    assert batch.call_count == detail.call_count == 1


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("failure", [httpx.Response(503), httpx.ReadError("response lost")], ids=["503", "transport"])
async def test_bulk_wait_retries_the_batch_status_read_when_retries_are_enabled(
    base_url: str,
    api_key: str,
    monkeypatch: pytest.MonkeyPatch,
    asynchronous: bool,
    failure: httpx.Response | httpx.TransportError,
) -> None:
    _fake_job_clock(monkeypatch)
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    with respx.mock() as router:
        batch = router.post(f"{base_url}/v1/jobs/status").mock(
            side_effect=[failure, httpx.Response(200, json={"jobs": [{"id": job_id, "status": "completed"}]})]
        )
        detail = router.get(f"{base_url}/v1/jobs/{job_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        if asynchronous:
            async with AsyncXbergClient(base_url=base_url, api_key=api_key, retries=1) as client:
                jobs = await client.wait_for_jobs([job_id], timeout=10.0)
        else:
            with XbergClient(base_url=base_url, api_key=api_key, retries=1) as client:
                jobs = client.wait_for_jobs([job_id], timeout=10.0)
    assert [str(job.id) for job in jobs] == [job_id]
    assert batch.call_count == 2
    assert detail.call_count == 1


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("target", ["enterprise", None])
async def test_enterprise_bulk_wait_and_cancel_use_the_batch_route(
    base_url: str, api_key: str, asynchronous: bool, target: str | None
) -> None:
    first, second = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa", "bbbbbbbb-2222-2222-2222-bbbbbbbbbbbb"
    with respx.mock() as router:
        batch = router.post(f"{base_url}/v1/jobs/status").mock(
            return_value=httpx.Response(
                200, json={"jobs": [{"id": first, "status": "completed"}, {"id": second, "status": "completed"}]}
            )
        )
        details = [
            router.get(f"{base_url}/v1/jobs/{job_id}").mock(
                return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
            )
            for job_id in (first, second)
        ]
        cancel = router.delete(f"{base_url}/v1/jobs/{second}").mock(return_value=httpx.Response(204))
        options = {"api_key": api_key, "base_url": base_url, **({"target": target} if target else {})}
        if asynchronous:
            async with AsyncXbergClient(**options) as client:
                jobs = await client.wait_for_jobs([first, second], timeout=5.0)
                await client.cancel_job(second)
        else:
            with XbergClient(**options) as client:
                jobs = client.wait_for_jobs([first, second], timeout=5.0)
                client.cancel_job(second)
    assert [str(job.id) for job in jobs] == [first, second]
    assert [json.loads(call.request.content) for call in batch.calls] == [{"job_ids": [first, second]}]
    assert [route.call_count for route in details] == [1, 1]
    assert cancel.call_count == 1


@respx.mock
def test_cancel_retries_a_rate_limit_after_the_server_delay(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from xberg_io_sdk import client as client_module

    delays: list[float] = []
    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: sum(delays), sleep=delays.append))
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    cancel = respx.delete(f"{base_url}/v1/jobs/{job_id}").mock(
        side_effect=[httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(204)]
    )
    with XbergClient(api_key=api_key, base_url=base_url) as client:
        client.cancel_job(job_id)
    assert cancel.call_count == 2
    assert len(delays) == 1
    assert delays[0] >= 1


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("timeout", [None, 60.0])
async def test_cancel_honors_a_long_retry_after_only_within_the_caller_deadline(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch, asynchronous: bool, timeout: float | None
) -> None:
    sleeps = _fake_job_clock(monkeypatch)
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    with respx.mock(assert_all_called=False) as router:
        cancel = router.delete(f"{base_url}/v1/jobs/{job_id}").mock(
            side_effect=[httpx.Response(429, headers={"Retry-After": "45"}), httpx.Response(204)]
        )
        expectation = pytest.raises(ClientTimeoutError) if timeout is None else nullcontext()
        if asynchronous:
            async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
                with expectation:
                    await client.cancel_job(job_id, timeout=timeout)
        else:
            with XbergClient(api_key=api_key, base_url=base_url) as client, expectation:
                client.cancel_job(job_id, timeout=timeout)
    if timeout is None:
        assert cancel.call_count == 1
        assert sum(sleeps) == pytest.approx(30.0)
    else:
        assert cancel.call_count == 2
        assert sleeps == [pytest.approx(45.01)]


@respx.mock
def test_uncertain_direct_submission_is_not_replayed(base_url: str, api_key: str) -> None:
    submit = respx.post(f"{base_url}/v1/extract").mock(side_effect=httpx.ReadError("response lost after send"))
    with (
        XbergClient(api_key=api_key, base_url=base_url, retries=2) as client,
        pytest.raises(XbergError, match="network error"),
    ):
        client.extract(file=b"document")
    assert submit.call_count == 1


@respx.mock
def test_extract_and_wait_sync_returns_completed_job(base_url: str, api_key: str) -> None:
    from tests.conftest import make_extract_response

    job_id = "cccccccc-3333-3333-3333-cccccccccccc"
    respx.post(f"{base_url}/v1/extract").mock(
        return_value=httpx.Response(202, json=make_extract_response(job_ids=[job_id])),
    )
    respx.get(f"{base_url}/v1/jobs/{job_id}").mock(
        side_effect=[
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="pending")),
            httpx.Response(200, json=make_job_payload(job_id=job_id, status="pending")),
            httpx.Response(
                200,
                json=make_job_payload(job_id=job_id, status="completed", result=make_extraction_result(content="hi")),
            ),
        ],
    )

    with XbergClient(api_key=api_key, base_url=base_url) as client:
        job = client.extract_and_wait(file=b"x", poll_interval=0.01, timeout=5.0, backoff="constant")

    assert job.status == "completed"
    assert job.result is not None
    assert job.result.content == "hi"  # type: ignore[union-attr]


# -- cancel_job ------------------------------------------------------------------


@respx.mock
def test_cancel_job_sync_hits_delete_and_returns_none(base_url: str, api_key: str) -> None:
    job_id = "dddddddd-4444-4444-4444-dddddddddddd"
    route = respx.delete(f"{base_url}/v1/jobs/{job_id}").mock(return_value=httpx.Response(204))

    with XbergClient(api_key=api_key, base_url=base_url) as client:
        assert client.cancel_job(job_id) is None

    assert route.calls.last.request.method == "DELETE"
    assert route.calls.last.request.url.path == f"/v1/jobs/{job_id}"


@respx.mock
def test_cancel_job_sync_raises_not_found_for_unknown_job(base_url: str, api_key: str) -> None:
    from xberg_io_sdk import NotFoundError

    job_id = "eeeeeeee-5555-5555-5555-eeeeeeeeeeee"
    respx.delete(f"{base_url}/v1/jobs/{job_id}").mock(
        return_value=httpx.Response(404, json={"error": {"code": "job_not_found", "message": "Job not found"}}),
    )

    with XbergClient(api_key=api_key, base_url=base_url) as client, pytest.raises(NotFoundError):
        client.cancel_job(job_id)


@pytest.mark.asyncio
@respx.mock
async def test_cancel_job_async_hits_delete_and_returns_none(base_url: str, api_key: str) -> None:
    job_id = "ffffffff-6666-6666-6666-ffffffffffff"
    route = respx.delete(f"{base_url}/v1/jobs/{job_id}").mock(return_value=httpx.Response(204))

    async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
        assert await client.cancel_job(job_id) is None

    assert route.calls.last.request.method == "DELETE"
    assert route.calls.last.request.url.path == f"/v1/jobs/{job_id}"


@pytest.mark.parametrize("caller_cancels", [False, True])
async def test_async_tier_probe_survives_first_waiter_ending(base_url: str, api_key: str, caller_cancels: bool) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    project_id = "cccccccc-3333-3333-3333-cccccccccccc"
    probe_started = asyncio.Event()
    release_probe = asyncio.Event()
    probe_entries = 0

    async def probe(_request: httpx.Request) -> httpx.Response:
        nonlocal probe_entries
        probe_entries += 1
        probe_started.set()
        await release_probe.wait()
        return httpx.Response(200, json={"tier": "pro"})

    with respx.mock() as router:
        router.get(f"{base_url}/healthz").mock(side_effect=probe)
        router.get(f"{base_url}/v1/jobs/{job_id}?project_id={project_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
            first = asyncio.create_task(
                client.wait_for_job(job_id, project_id=project_id, timeout=1 if caller_cancels else 0.1)
            )
            await asyncio.wait_for(probe_started.wait(), timeout=1)
            second = asyncio.create_task(client.wait_for_job(job_id, project_id=project_id, timeout=2))
            if caller_cancels:
                first.cancel()
            try:
                with pytest.raises(asyncio.CancelledError if caller_cancels else ClientTimeoutError):
                    await first
            finally:
                release_probe.set()
                job = await asyncio.wait_for(second, timeout=2)

    assert str(job.id) == job_id
    assert probe_entries == 1


async def test_async_close_drains_tier_probe_after_waiter_cancels(base_url: str, api_key: str) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    project_id = "cccccccc-3333-3333-3333-cccccccccccc"
    probe_started = asyncio.Event()
    probe_finished = asyncio.Event()

    async def probe(_request: httpx.Request) -> httpx.Response:
        probe_started.set()
        try:
            await asyncio.Event().wait()
        finally:
            probe_finished.set()
        return httpx.Response(200, json={"tier": "pro"})

    with respx.mock(assert_all_called=False) as router:
        router.get(f"{base_url}/healthz").mock(side_effect=probe)
        async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
            waiter = asyncio.create_task(client.wait_for_job(job_id, project_id=project_id, timeout=2))
            await asyncio.wait_for(probe_started.wait(), timeout=1)
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiter
            finished_before_close = probe_finished.is_set()

    assert not finished_before_close
    assert probe_finished.is_set()


async def test_async_tier_probe_timeout_is_bounded_and_allows_rediscovery(base_url: str, api_key: str) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    project_id = "cccccccc-3333-3333-3333-cccccccccccc"
    calls = 0

    async def probe(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            await asyncio.Event().wait()
        return httpx.Response(200, json={"tier": "pro"})

    with respx.mock() as router:
        router.get(f"{base_url}/healthz").mock(side_effect=probe)
        router.get(f"{base_url}/v1/jobs/{job_id}?project_id={project_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        async with AsyncXbergClient(api_key=api_key, base_url=base_url, timeout=0.05) as client:
            with pytest.raises(ClientTimeoutError, match="tier discovery exceeded"):
                await asyncio.wait_for(client.wait_for_job(job_id, project_id=project_id, timeout=2), timeout=0.5)
            job = await client.wait_for_job(job_id, project_id=project_id, timeout=2)

    assert calls == 2
    assert str(job.id) == job_id


async def test_async_failed_probe_with_no_waiters_is_observed_and_not_cached(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    project_id = "cccccccc-3333-3333-3333-cccccccccccc"
    release_probe = asyncio.Event()
    probe_started = asyncio.Event()
    original_probe: asyncio.Task[object] | None = None
    calls = 0
    unhandled: list[object] = []
    monkeypatch.setattr(asyncio.get_running_loop(), "call_exception_handler", unhandled.append)

    async def probe(_request: httpx.Request) -> httpx.Response:
        nonlocal original_probe, calls
        calls += 1
        if calls == 1:
            original_probe = asyncio.current_task()
            probe_started.set()
            await release_probe.wait()
            return httpx.Response(200, json={"tier": None})
        return httpx.Response(200, json={"tier": "pro"})

    with respx.mock() as router:
        router.get(f"{base_url}/healthz").mock(side_effect=probe)
        router.get(f"{base_url}/v1/jobs/{job_id}?project_id={project_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
            waiter = asyncio.create_task(client.wait_for_job(job_id, project_id=project_id, timeout=2))
            await asyncio.wait_for(probe_started.wait(), timeout=1)
            waiter.cancel()
            with pytest.raises(asyncio.CancelledError):
                await waiter
            assert original_probe is not None
            release_probe.set()
            await asyncio.wait((original_probe,), timeout=1)
            assert original_probe.done()
            original_probe = None
            job = await client.wait_for_job(job_id, project_id=project_id, timeout=2)

    gc.collect()
    assert not unhandled
    assert calls == 2
    assert str(job.id) == job_id


class _TruncatedRateLimitStream(httpx.SyncByteStream, httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.closed = False

    def __iter__(self) -> Iterator[bytes]:
        yield b'{"error":'
        raise httpx.RemoteProtocolError("truncated rate limit response")

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b'{"error":'
        raise httpx.RemoteProtocolError("truncated rate limit response")

    def close(self) -> None:
        self.closed = True

    async def aclose(self) -> None:
        self.close()


@pytest.mark.parametrize("asynchronous", [False, True])
async def test_batch_wait_honors_rate_limit_header_without_its_body(
    base_url: str, api_key: str, asynchronous: bool
) -> None:
    job_id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"
    stream = _TruncatedRateLimitStream()
    calls: list[float] = []

    def poll(_request: httpx.Request) -> httpx.Response:
        calls.append(time.monotonic())
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "1"}, stream=stream)
        return httpx.Response(200, json={"jobs": [{"id": job_id, "status": "completed"}]})

    with respx.mock(assert_all_called=False) as router:
        router.post(f"{base_url}/v1/jobs/status").mock(side_effect=poll)
        router.get(f"{base_url}/v1/jobs/{job_id}").mock(
            return_value=httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))
        )
        if asynchronous:
            async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
                jobs = await client.wait_for_jobs([job_id], timeout=5)
        else:
            with XbergClient(api_key=api_key, base_url=base_url) as client:
                jobs = client.wait_for_jobs([job_id], timeout=5)

    assert stream.closed
    assert len(calls) == 2
    assert calls[1] - calls[0] >= 1
    assert [str(job.id) for job in jobs] == [job_id]
