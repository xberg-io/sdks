"""Checked by pyrefly through ``test_typing_contracts.py``; never executed."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Generator
from contextlib import aclosing, closing
from typing import TYPE_CHECKING, assert_type

from xberg_io_sdk.client import CrawlEvent

if TYPE_CHECKING:
    from uuid import UUID

    from xberg_io_sdk import AsyncXbergClient, JobStatus, XbergClient


def crawl_events_can_be_closed(client: XbergClient) -> None:
    """The stream is a generator, so ``closing`` accepts it."""
    assert_type(client.stream_crawl_events("job"), Generator[CrawlEvent, None, None])
    with closing(client.stream_crawl_events("job")) as events:
        for event in events:
            assert_type(event, CrawlEvent)


async def async_crawl_events_can_be_closed(client: AsyncXbergClient) -> None:
    """The stream is an async generator, so ``aclosing`` accepts it."""
    assert_type(client.stream_crawl_events("job"), AsyncGenerator[CrawlEvent, None])
    async with aclosing(client.stream_crawl_events("job")) as events:
        async for event in events:
            assert_type(event, CrawlEvent)


async def saved_presets_accept_a_uuid(client: XbergClient, async_client: AsyncXbergClient, preset_id: UUID) -> None:
    """Saved preset IDs decode as ``UUID``, so the methods take one back."""
    client.get_saved_preset(preset_id)
    client.update_saved_preset(preset_id, {})
    client.delete_saved_preset(preset_id)
    client.get_saved_preset_suggestion_baseline(preset_id)
    await async_client.get_saved_preset(preset_id)
    await async_client.update_saved_preset(preset_id, {})
    await async_client.delete_saved_preset(preset_id)
    await async_client.get_saved_preset_suggestion_baseline(preset_id)


def job_status_covers_both_tiers() -> tuple[JobStatus, JobStatus]:
    """Each tier has a status the other lacks."""
    return "completed_with_errors", "awaiting_upload"
