"""A call on the wrong product tier raises a typed error before any request."""

from __future__ import annotations

import pytest
import respx

from xberg_io_sdk import AsyncXbergClient, TierError, XbergClient, XbergError


@pytest.mark.parametrize(
    ("target", "call", "method", "required"),
    [
        ("enterprise", lambda client: client.get_license_info(), "get_license_info", "pro"),
        ("pro", lambda client: client.versions("doc"), "versions", "enterprise"),
        ("pro", lambda client: client.get_user_profile(), "backend operation", "enterprise"),
        ("enterprise", lambda client: client.get_job("job", project_id="p"), "job project selection", "pro"),
        (
            "enterprise",
            lambda client: client.get_classification_capabilities(session_token="t"),
            "get_classification_capabilities",
            "pro",
        ),
    ],
)
@respx.mock
async def test_wrong_tier_names_the_call_and_both_tiers(
    base_url: str, target, call, method: str, required: str
) -> None:
    with XbergClient(base_url=base_url, target=target) as client, pytest.raises(TierError) as sync_error:
        call(client)
    async with AsyncXbergClient(base_url=base_url, target=target) as client:
        with pytest.raises(TierError) as async_error:
            await call(client)

    for error in (sync_error.value, async_error.value):
        assert isinstance(error, XbergError)
        assert (error.method, error.required, error.actual, error.status) == (method, required, target, None)
        assert str(error) == f"{method}() is not available on the '{target}' tier (requires the '{required}' tier)"
    assert respx.calls.call_count == 0


@respx.mock
def test_probed_tier_is_reported(base_url: str) -> None:
    respx.get(f"{base_url}/healthz").respond(200, json={"status": "ok", "tier": "enterprise"})
    with XbergClient(base_url=base_url) as client, pytest.raises(TierError) as raised:
        client.get_license_info()

    assert raised.value.actual == "enterprise"
