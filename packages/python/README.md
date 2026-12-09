<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://cdn.jsdelivr.net/gh/xberg-io/assets@v1/banner/readme-banner-dark.svg">
    <img alt="Xberg" width="420" src="https://cdn.jsdelivr.net/gh/xberg-io/assets@v1/banner/readme-banner-light.svg">
  </picture>
</p>

# xberg-io-sdk

<div align="center">

<img width="3384" height="573" alt="Xberg Enterprise" src="https://github.com/user-attachments/assets/1b6c6ad7-3b6d-4171-b1c9-f2026cc9deb8">

</div>

<div align="center" style="display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin: 20px 0;">

<a href="https://pypi.org/project/xberg-io-sdk/"><img src="https://img.shields.io/pypi/v/xberg-io-sdk?label=PyPI&color=007ec6" alt="PyPI"></a>
<a href="https://www.npmjs.com/package/@xberg-io/sdk"><img src="https://img.shields.io/npm/v/%40xberg-io%2Fsdk?label=npm&color=007ec6" alt="npm"></a>
<a href="https://pkg.go.dev/github.com/xberg-io/sdks/packages/go"><img src="https://img.shields.io/badge/Go-pkg.go.dev-007ec6?logo=go&logoColor=white" alt="Go Reference"></a>
<a href="https://github.com/xberg-io/sdks/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-MIT-007ec6" alt="License"></a>
<a href="https://docs.sdks.xberg.io"><img src="https://img.shields.io/badge/docs-docs.sdks.xberg.io-007ec6" alt="Documentation"></a>
<a href="https://github.com/xberg-io/sdks/actions/workflows/validate.yml"><img src="https://github.com/xberg-io/sdks/actions/workflows/validate.yml/badge.svg" alt="CI"></a>

</div>

<div align="center" style="margin-top: 20px;">

<a href="https://discord.gg/xt9WY3GnKR"><img height="22" src="https://img.shields.io/badge/Discord-Join%20our%20community-7289da?logo=discord&logoColor=white" alt="Discord"></a>

</div>

Official Python client for the [Xberg Enterprise](https://pro.xberg.io)
and [Xberg Pro](https://pro.xberg.io) document-processing APIs — one client, two targets.

- httpx-based, sync (`XbergClient`) and async (`AsyncXbergClient`) surfaces
- One client speaks to both products: shared
  extraction/jobs/presets/auto-tune/RAG surface, plus capability-gated
  tier-specific methods (Pro auth and control plane; Enterprise
  uploads/usage/document diff/enrichment)
- Generated from two OpenAPI 3.1 specs (Enterprise + Pro), then wrapped in
  ergonomic helpers
- Configurable retry engine (honors `Retry-After`, exponential backoff)
- Type-annotated end to end, `py.typed` shipped

## Install

```sh
pip install xberg-io-sdk
# or
uv add xberg-io-sdk
```

Requires Python 3.11+.

## Quickstart

### Sync — single file with explicit API key

```python
from pathlib import Path
from xberg_io_sdk import XbergClient

# Enterprise and Pro are self-hosted; pass your deployment URL.
with XbergClient(api_key="kz_...", base_url="https://xberg.example.com") as client:
    job = client.extract_and_wait(file=Path("invoice.pdf"))
    if job.result is not None:
        print(job.result.content)
```

### Connecting to Xberg Pro

Both products have no default URL — pass `base_url` (and, to skip the
`/healthz` tier probe, `target="pro"`):

```python
from xberg_io_sdk import XbergClient

with XbergClient(api_key="kz_...", base_url="https://pro.internal", target="pro") as client:
    config = client.auth_config()          # Pro-only
    presets = client.list_saved_presets()  # both tiers; the path spelling follows the tier
```

Saved presets are served by both products at `/v1/saved_presets`, so the same
call works against either target.

### Async batch extraction and polling

```python
import asyncio
from pathlib import Path
from xberg_io_sdk import AsyncXbergClient

async def main() -> None:
    async with AsyncXbergClient(api_key="kz_...", base_url="https://xberg.example.com") as client:
        jobs = await client.extract_batch([Path("a.pdf"), Path("b.pdf"), Path("c.pdf")])
        results = await client.wait_for_jobs([str(j.id) for j in jobs])
        for job in results:
            print(job.filename, job.status)

asyncio.run(main())
```

Both Python clients poll up to 100 distinct outstanding IDs per status request. They fetch each
terminal job record once per unique ID and return records in the order you supplied, including
duplicates. On older servers that report the batch status route as unavailable, the clients space
out individual checks. The `timeout` covers the whole wait and defaults to 300 seconds.

## Public API

One `XbergClient` (sync) / `AsyncXbergClient` (async) serves both products.
Constructor: `(api_key=None, base_url=None, target=None, timeout=30,
headers=None, retries=0, retry_on=..., retry_backoff="exponential",
retry_non_idempotent=False)`. `base_url` must name the deployment. Omitting it raises `XbergError`.

Job waits and `cancel_job` retry 429 within their own deadlines, including when `retries=0`.
They honor the full `Retry-After` delay and add a small amount of jitter. Cancellation uses the
client request timeout, which defaults to 30 seconds.

General retries are opt-in. With `retries` set, 429 is retryable for every method by default.
The client treats batch status as a read and retries 502, 503 and 504 for eligible reads and
idempotent operations without `If-Match`. `retry_non_idempotent=True` extends those status retries
to other writes. An unkeyed extraction submission is never replayed after a transport failure.
Use `retry_non_idempotent` only for writes you can safely repeat.

Shared methods (both tiers):

| Method | Purpose |
|---|---|
| `extract(file=..., options=..., webhook=...)` | Submit one document, get back a `Job`. |
| `extract_batch(files, options=...)` | Submit many documents in ONE multipart request. |
| `get_job(job_id)` | Fetch a tagged extraction or crawl record. |
| `wait_for_job(job_id, timeout=300, ...)` | Poll until terminal (raises on `failed`/`cancelled`). |
| `wait_for_jobs(job_ids, ...)` | Poll job statuses in batches and return terminal records in input order. |
| `extract_and_wait(file=..., ...)` | Submit + wait in one call. |
| `get_job_result(job_id)` | Fetch a job's stored `JobResult` envelope. |
| `list_jobs(...)`, `audit(...)` | List jobs / read the audit log. |
| `cancel_job(job_id)` | Cancel a job (idempotent — also 204s if already terminal). |
| `list_rag_collections()`, `rag_retrieve(name, body)`, `get_rag_job(job_id)`, … | RAG collections/documents/retrieval. |
| `delete_rag_documents(name, body)` | Delete documents from a collection by ID list or metadata filter. |
| `presets()`, `get_preset(id)`, `get_preset_sample(id, name)` | Curated managed presets. |
| `usage(...)` | Per-project usage totals for a date window. |
| `presign_upload(body)`, `confirm_upload(body)` | Stage a large document in object storage, then submit it; return `PresignUploadResponse` / `ConfirmUploadResponse`. |
| `get_job_page(job_id, page_number)` | A rendered page image, as raw `image/png` bytes. |
| `submit_enrich(body)`, `get_enrich_status(job_id)` | Keyword, entity and label enrichment over extracted text. |
| `stream_crawl_events(crawl_job_id)` | A generator of Server-Sent Events for a running crawl. |
| `stop_auto_tune_job(id)` | Stop a running auto-tune job. |
| `list_managed_embedding_presets()` | The deployment's available embedding presets. |
| `list_saved_presets(...)`, `create_saved_preset(body)`, `get_saved_preset(id)`, `update_saved_preset(id, body)`, `delete_saved_preset(id)` | Project-owned saved presets. |
| `list_auto_tune_jobs(...)`, `submit_auto_tune(request, files)`, `get_auto_tune_status(id)`, `get_auto_tune_result(id)`, `delete_auto_tune_job(id)` | Auto-tune runs (`submit_auto_tune` is multipart). |
| `get_auto_tune_capabilities()`, `promote_auto_tune_profile(id, body)` | Discover tunable knobs; promote a run to a named profile. |
| `list_tuning_profiles(...)`, `get_tuning_profile(id)`, `delete_tuning_profile(id)` | Promoted tuning profiles. |

Tier-specific methods are capability-gated — calling one against the wrong tier
raises a clear error instead of a raw 404:

- **Pro only:** `login`, `auth_config`, `get_rag_config`/`set_rag_config`, `get_license_info`, `put_local_upload`
- **Pro only (control plane):** `list_projects`/`create_project`, `list_api_keys`/`create_api_key`/`revoke_api_key`, `list_integrations`/`create_integration`/`get_integration`/`delete_integration`, `connect_integration`/`disconnect_integration`, `list_integration_documents`/`fetch_integration_document`
- **Enterprise only:** `enterprise_healthz` (returns `EnterpriseHealth`: `tier`, `rag`, `auto_tune`, `data_rooms`, decoded leniently), `versions`, `get_document`, `diff`/`get_diff_job`, `list_extraction_events`, `list_subscription_deliveries`/`get_subscription_delivery`
- **Both tiers (data rooms):** `list_documents`, room management, room item ordering, and `list_room_members`.
- **Enterprise only (data rooms):** `get_room_item_content`/`download_room_item`/`get_room_item_page`; `list_room_eligible_members`/`add_room_member`/`change_room_member_role`/`remove_room_member`/`transfer_room_ownership`/`leave_room`; `list_room_invitations`/`create_room_invitation`/`revoke_room_invitation`/`preview_room_invitation`/`accept_room_invitation`; `get_room_publication`/`set_room_publication`; and the credential-free `get_public_room`/`list_public_room_items`/`get_public_room_item_content`/`download_public_room_item`. See the data rooms guide.

### Deliberately not exposed

Three documented routes have no client method, on purpose:

- `GET /readyz` — an infrastructure readiness probe for orchestrators, not
  caller-facing API surface. `GET /healthz` is the tier
  probe behind `target=None`, and `enterprise_healthz` returns it on Enterprise.
- `GET /v1/oauth/callback` (Pro) — a browser redirect leg of the OIDC flow. The
  provider calls it, not an API client.
- `DELETE /auth/account` (Pro) — a session-cookie account-deletion flow, not
  API-key surface. `POST /auth/login` is exposed because it mints the session
  JWT this client can then send as a bearer token.

Errors are raised as one of:
`XbergError` (base), `AuthError` (401 **and** 403), `ValidationError`,
`NotFoundError`, `DataRoomsDisabledError` (404 `data_room.disabled`, a `NotFoundError`),
`RequestTimeoutError` (408), `ResultExpiredError` (410),
`PreconditionFailedError` (412), `PreconditionRequiredError` (428),
`RateLimitError` (carries `retry_after`), `ServerError`, `GatewayTimeoutError`
(504, a `ServerError`), `TimeoutError`. Every HTTP error carries the server's
`message`, plus `status`, `code` and `details` when sent; the two timeout errors
also expose `limit` and `timeout_seconds`.

`verify_webhook_signature(secret, header, body)` checks a delivery's
`X-Webhook-Signature` header (see the webhooks guide).

## Documentation

- SDK docs: <https://docs.sdks.xberg.io>
- Product overview: <https://xberg.io>

## License

MIT — © Kreuzberg, Inc.
