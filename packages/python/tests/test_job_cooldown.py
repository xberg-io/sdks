"""Shared rate-limit state across concurrent waits and cancellations."""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
import respx

from tests.conftest import make_job_payload
from xberg_io_sdk import AsyncXbergClient, XbergClient
from xberg_io_sdk import TimeoutError as ClientTimeoutError
from xberg_io_sdk import client as client_module

FIRST = str(UUID(int=1))
SECOND = str(UUID(int=2))


def completed(job_id: str) -> httpx.Response:
    return httpx.Response(200, json=make_job_payload(job_id=job_id, status="completed"))


def rate_limited() -> httpx.Response:
    return httpx.Response(429, headers={"Retry-After": "1"})


def test_sync_waiters_share_cooldown_without_delaying_get_or_cancel(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeping = threading.Event()
    release = threading.Event()
    clock = 0.0

    def sleep(delay: float) -> None:
        nonlocal clock
        if threading.current_thread().name.startswith("first-wait"):
            sleeping.set()
            assert release.wait(5)
        clock += delay

    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: clock, sleep=sleep))
    monkeypatch.setattr(client_module.secrets, "randbelow", lambda _: 0)
    with (
        respx.mock() as router,
        XbergClient(api_key=api_key, base_url=base_url) as client,
        ThreadPoolExecutor(max_workers=1, thread_name_prefix="first-wait") as executor,
    ):
        batch = router.post(f"{base_url}/v1/jobs/status").mock(
            side_effect=[rate_limited(), httpx.Response(200, json={"jobs": [{"id": FIRST, "status": "completed"}]})],
        )
        router.get(f"{base_url}/v1/jobs/{FIRST}").mock(return_value=completed(FIRST))
        sibling = router.get(f"{base_url}/v1/jobs/{SECOND}").mock(return_value=completed(SECOND))
        cancel = router.delete(f"{base_url}/v1/jobs/{SECOND}").mock(return_value=httpx.Response(204))
        waiting = executor.submit(client.wait_for_jobs, [FIRST], timeout=5.0)
        try:
            assert sleeping.wait(5)
            with pytest.raises(ClientTimeoutError):
                client.wait_for_job(SECOND, timeout=0.1)
            assert sibling.call_count == 0
            assert str(client.get_job(SECOND).id) == SECOND
            client.cancel_job(SECOND)
            assert cancel.call_count == 1
        finally:
            release.set()
        assert str(waiting.result(timeout=5)[0].id) == FIRST
        assert batch.call_count == 2


async def test_async_waiter_shares_cooldown_and_can_cancel_its_own_wait(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeping = asyncio.Event()
    release = asyncio.Event()
    real_sleep = asyncio.sleep

    async def sleep(delay: float) -> None:
        task = asyncio.current_task()
        if task is not None and task.get_name() == "first-wait":
            sleeping.set()
            await release.wait()
        await real_sleep(delay)

    monkeypatch.setattr(client_module.asyncio, "sleep", sleep)
    monkeypatch.setattr(client_module.secrets, "randbelow", lambda _: 0)
    with respx.mock(assert_all_called=False) as router:
        first = router.get(f"{base_url}/v1/jobs/{FIRST}").mock(side_effect=[rate_limited(), completed(FIRST)])
        batch = router.post(f"{base_url}/v1/jobs/status").mock(
            return_value=httpx.Response(200, json={"jobs": [{"id": SECOND, "status": "completed"}]}),
        )
        ordinary = router.get(f"{base_url}/v1/jobs/{SECOND}").mock(return_value=completed(SECOND))
        cancel = router.delete(f"{base_url}/v1/jobs/{SECOND}").mock(return_value=httpx.Response(204))
        async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
            owner = asyncio.create_task(client.wait_for_job(FIRST, timeout=5), name="first-wait")
            try:
                await asyncio.wait_for(sleeping.wait(), timeout=3)
                with pytest.raises(ClientTimeoutError):
                    await client.wait_for_jobs([SECOND], timeout=0.05)
                follower = asyncio.create_task(client.wait_for_jobs([SECOND], timeout=5))
                await real_sleep(0)
                follower.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await follower
                assert batch.call_count == 0
                assert str((await client.get_job(SECOND)).id) == SECOND
                assert ordinary.call_count == 1
                await client.cancel_job(SECOND)
                assert cancel.call_count == 1
            finally:
                release.set()
                await owner
        assert first.call_count == 2


async def test_async_pollers_use_independent_jitter_after_the_shared_floor(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    first_sleep = asyncio.Event()
    both_sleeping = asyncio.Event()
    release = asyncio.Event()
    delays: list[float] = []
    clock = 0.0

    async def sleep(delay: float) -> None:
        delays.append(delay)
        first_sleep.set()
        if len(delays) == 2:
            both_sleeping.set()
        await release.wait()

    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: clock))
    monkeypatch.setattr(client_module.asyncio, "sleep", sleep)
    jitter = iter([10, 25])
    monkeypatch.setattr(client_module.secrets, "randbelow", lambda _: next(jitter))
    with respx.mock() as router:
        first = router.get(f"{base_url}/v1/jobs/{FIRST}").mock(side_effect=[rate_limited(), completed(FIRST)])
        second = router.get(f"{base_url}/v1/jobs/{SECOND}").mock(return_value=completed(SECOND))
        async with AsyncXbergClient(api_key=api_key, base_url=base_url) as client:
            owner = asyncio.create_task(client.wait_for_job(FIRST, timeout=5))
            await asyncio.wait_for(first_sleep.wait(), timeout=3)
            sibling = asyncio.create_task(client.wait_for_job(SECOND, timeout=5))
            try:
                await asyncio.wait_for(both_sleeping.wait(), timeout=3)
                assert first.call_count == 1
                assert second.call_count == 0
                assert delays == pytest.approx([1.010, 1.025])
            finally:
                clock = 1.1
                release.set()
                results = await asyncio.gather(owner, sibling)
            assert [str(result.id) for result in results] == [FIRST, SECOND]


async def test_async_cancels_share_only_the_cancellation_cooldown(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleeping = asyncio.Event()
    release = asyncio.Event()
    real_sleep = asyncio.sleep

    async def sleep(delay: float) -> None:
        task = asyncio.current_task()
        if task is not None and task.get_name() == "first-cancel":
            sleeping.set()
            await release.wait()
        await real_sleep(delay)

    monkeypatch.setattr(client_module.asyncio, "sleep", sleep)
    with respx.mock(assert_all_called=False) as router:
        first = router.delete(f"{base_url}/v1/jobs/{FIRST}").mock(return_value=rate_limited())
        second = router.delete(f"{base_url}/v1/jobs/{SECOND}").mock(return_value=httpx.Response(204))
        status = router.get(f"{base_url}/v1/jobs/{SECOND}").mock(return_value=completed(SECOND))
        async with AsyncXbergClient(api_key=api_key, base_url=base_url, timeout=0.2) as client:
            owner = asyncio.create_task(client.cancel_job(FIRST), name="first-cancel")
            try:
                await asyncio.wait_for(sleeping.wait(), timeout=3)
                with pytest.raises(ClientTimeoutError):
                    await client.cancel_job(SECOND)
                assert second.call_count == 0
                assert str((await client.wait_for_job(SECOND, timeout=0.2)).id) == SECOND
                assert status.call_count == 1
            finally:
                release.set()
                with pytest.raises(ClientTimeoutError):
                    await owner
        assert first.call_count == 1


def test_later_shorter_retry_after_cannot_reduce_the_cooldown(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = 0.0
    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: clock))
    cooldown = client_module._JobCooldown()
    cooldown.defer(10)
    clock = 1.0
    cooldown.defer(2)
    assert cooldown.remaining() == 9.0
    cooldown.defer(11)
    assert cooldown.remaining() == 11.0
    clock = 12.0
    assert cooldown.remaining() == 0.0


def test_cooldown_outlasts_the_wait_that_received_the_server_refusal(
    base_url: str, api_key: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays: list[float] = []
    monkeypatch.setattr(client_module, "time", SimpleNamespace(monotonic=lambda: sum(delays), sleep=delays.append))
    monkeypatch.setattr(client_module.secrets, "randbelow", lambda _: 10)
    with respx.mock() as router, XbergClient(api_key=api_key, base_url=base_url) as client:
        first = router.get(f"{base_url}/v1/jobs/{FIRST}").mock(return_value=rate_limited())
        second = router.get(f"{base_url}/v1/jobs/{SECOND}").mock(return_value=completed(SECOND))
        with pytest.raises(ClientTimeoutError):
            client.wait_for_job(FIRST, timeout=0.1)
        with pytest.raises(ClientTimeoutError):
            client.wait_for_job(SECOND, timeout=0.2)
        assert first.call_count == 1
        assert second.call_count == 0
        assert str(client.wait_for_job(SECOND, timeout=2).id) == SECOND
    assert second.call_count == 1
    assert sum(delays) == pytest.approx(1.01)
