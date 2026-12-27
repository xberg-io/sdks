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
  control plane and document versions/diff)
- Generated from three OpenAPI 3.1 specs (Enterprise data plane, Enterprise
  control plane, Pro), then wrapped in ergonomic helpers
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
    result = client.get_job_result(str(job.id))
    if result.results:
        print(result.results[0].content)
```

`extract_and_wait` returns the job record (status and statistics). Read the
extracted text from `get_job_result`.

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

### Async — batch extract with parallel waits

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

## Public API

One `XbergClient` (sync) / `AsyncXbergClient` (async) serves both products.
Constructor: `(api_key=None, base_url=None, control_plane_base_url=None,
control_plane_token=None, target=None, timeout=30, headers=None, retries=0, retry_on=..., retry_backoff="exponential",
retry_non_idempotent=False)`. With `retries` set, 429 is retried for every
method and 502/503/504 only for `GET`/`HEAD`/`OPTIONS`/`PUT`/`DELETE` without
`If-Match`. A transport failure after the request was sent follows the same rule,
except that keyed extraction, batch job status and lexical submission are replayed.
A failure to connect is retried for every method except unkeyed extraction and
redaction submissions. `retry_non_idempotent=True` extends the method rule to
`POST`/`PATCH` and `If-Match` writes, whose replay fails with 412 once the first
attempt applied. A replayed `DELETE` whose first attempt applied raises `NotFoundError`.
`put_local_upload` spends a one-use token, so even with `retry_non_idempotent=True` it is
retried only after a failure to connect or a 429.
`base_url` must name the deployment; omitting it raises `XbergError`.

Shared methods (both tiers):

| Method                                                                                                                                             | Purpose                                                                                                             |
| -------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `extract(file=..., options=..., webhook=...)`                                                                                                      | Submit one document, get back a `Job`.                                                                              |
| `extract_batch(files, options=...)`                                                                                                                | Submit many documents in ONE multipart request.                                                                     |
| `get_job(job_id)`                                                                                                                                  | Fetch a tagged extraction or crawl record.                                                                          |
| `wait_for_job(job_id, timeout=300, ...)`                                                                                                           | Poll until terminal; raises on `failed`/`cancelled`, returns `completed_with_errors`.                               |
| `wait_for_jobs(job_ids, ...)`                                                                                                                      | Wait for multiple jobs.                                                                                             |
| `extract_and_wait(file=..., ...)`                                                                                                                  | Submit + wait in one call.                                                                                          |
| `get_job_result(job_id)`                                                                                                                           | Fetch a job's stored `JobResult` envelope.                                                                          |
| `list_jobs(...)`, `audit(...)`                                                                                                                     | List jobs / read the audit log.                                                                                     |
| `cancel_job(job_id)`                                                                                                                               | Cancel a job (idempotent — also 204s if already terminal).                                                          |
| `list_rag_collections()`, `rag_retrieve(name, body)`, `get_rag_job(job_id)`, …                                                                     | RAG collections/documents/retrieval; each method takes a Pro `project_id`.                                          |
| `delete_rag_documents(name, body)`                                                                                                                 | Delete documents from a collection by ID list or metadata filter.                                                   |
| `create_rag_lexical_document(collection_id, body)`, `get_rag_lexical_job(job_id)`                                                                  | Direct text intake; Pro 0.9.0 serves it when lexical intake is configured.                                          |
| `presets()`, `get_preset(id)`, `get_preset_sample(id, name)`                                                                                       | Curated managed presets.                                                                                            |
| `usage(...)`                                                                                                                                       | Per-project usage totals for a date window.                                                                         |
| `presign_upload(body)`, `confirm_upload(body)`                                                                                                     | Stage a large document in object storage, then submit it; return `PresignUploadResponse` / `ConfirmUploadResponse`. |
| `get_job_page(job_id, page_number)`                                                                                                                | A rendered page image, as raw `image/png` bytes.                                                                    |
| `submit_enrich(body)`, `get_enrich_status(job_id)`                                                                                                 | Keyword, entity and label enrichment over extracted text.                                                           |
| `stream_crawl_events(crawl_job_id)`                                                                                                                | A generator of Server-Sent Events for a running crawl.                                                              |
| `stop_auto_tune_job(id)`                                                                                                                           | Stop a running auto-tune job.                                                                                       |
| `list_managed_embedding_presets()`                                                                                                                 | The deployment's available embedding presets.                                                                       |
| `list_saved_presets(...)`, `create_saved_preset(body)`, `get_saved_preset(id)`, `update_saved_preset(id, body)`, `delete_saved_preset(id)`         | Project-owned saved presets.                                                                                        |
| `list_auto_tune_jobs(...)`, `submit_auto_tune(request, files)`, `get_auto_tune_status(id)`, `get_auto_tune_result(id)`, `delete_auto_tune_job(id)` | Auto-tune runs (`submit_auto_tune` is multipart).                                                                   |
| `get_auto_tune_capabilities()`, `promote_auto_tune_profile(id, body)`                                                                              | Discover tunable knobs; promote a run to a named profile.                                                           |
| `list_tuning_profiles(...)`, `get_tuning_profile(id)`, `delete_tuning_profile(id)`                                                                 | Promoted tuning profiles.                                                                                           |

Tier-specific methods are capability-gated — calling one against the wrong tier
raises `TierError` (with `method`, `required` and `actual`) instead of a raw 404:

- **Pro only:** `login`, `auth_config`, `get_rag_config`/`set_rag_config`, `get_license_info`, `put_local_upload`, `pro_healthz`, `extract_keyed`, `register_extraction_document` and its registration-attempt methods, `list_document_versions`, `get_classification_capabilities`, `get_captioning_capabilities`, `rag_ranked_full_text_documents_availability`/`rag_retrieve_ranked_full_text_documents`
- **Pro only (control plane):** `list_projects`/`create_project`, `list_api_keys`/`create_api_key`/`revoke_api_key`, `list_integrations`/`create_integration`/`get_integration`/`delete_integration`, `connect_integration`/`disconnect_integration`, `list_integration_documents`/`fetch_integration_document`, `get_integration_sync`/`set_integration_sync`, `bind_integration_rag_target`, `pro_get_project`/`pro_update_project`/`pro_delete_project`, and with a signed human session `pro_list_members`, `pro_remove_member` (not yet released: added after 0.16.0), `pro_list_invitations`, `pro_get_invitation_capabilities`, `pro_invite_user`, `pro_revoke_invitation`, `pro_accept_invitation`, `pro_list_project_roles`, `pro_create_project_role`, `pro_create_role_bound_api_key`
- **Enterprise only:** `enterprise_healthz` (returns `EnterpriseHealth`: `tier`, `rag`, `auto_tune`, `data_rooms`, decoded leniently), `versions`, `get_document`, `diff`/`get_diff_job`, `list_extraction_events`, `list_subscription_deliveries`/`get_subscription_delivery`, `get_project_extraction_config`/`set_project_extraction_config`/`clear_project_extraction_config`
- **Both tiers (data rooms)** — use `list_documents`, room management, item ordering,
  `download_room_item`, `list_room_members`, `list_room_eligible_members`, `add_room_member`,
  `change_room_member_role`, `remove_room_member`, `transfer_room_ownership`, `leave_room`, the share-link
  methods and the guest invitation methods. Pro takes `project_id` and `session_token` on these.
  On Pro, `list_rooms` also pages by cursor (`cursor_pagination=True`, then `cursor`), and
  `download_room_item` takes the room version as `if_match`.
- **Pro only (data rooms)** — use `get_pro_room_item_content` for the signed text preview,
  `get_room_signed_original_policy` and `set_room_signed_original_policy` for signed original downloads, and
  `get_pro_room_publication`, `set_pro_room_publication`, and `approve_pro_room_publication` for reviewed
  publication. Use `remove_room_item_at_revision` to remove an item only from the room version you read, and
  `restore_observed_room` to restore only the deletion you observed. Read public metadata and its publication ID with `get_pro_public_room` and
  `list_pro_public_room_items`.
- **Enterprise only (data rooms)** — use `get_room_item_content`, `get_room_item_page`,
  `get_room_publication` and `set_room_publication`, and the credential-free public room and item methods. [Data rooms guide](https://docs.sdks.xberg.io/guides/data-rooms/)

### Deliberately not exposed

- **Infrastructure** — `GET /readyz` is the orchestrator readiness probe and Pro's `GET /warmz` prefetches
  OCR models. `GET /healthz` supplies tier discovery and the Enterprise health response.
- **Browser authentication and identity providers** — the Pro OAuth callback, Enterprise backend SAML
  login and exchange, and SCIM provisioning routes are reserved for these flows.
- **Console account erasure** — Pro serves `DELETE /auth/account` through its console account flow.

See the [complete list of excluded routes and reasons](https://github.com/xberg-io/sdks/blob/main/scripts/spec-coverage.py#L40-L66).

Errors are raised as one of:
`XbergError` (base), `TierError` (wrong product tier, raised before the call is sent), `AuthError` (401 **and** 403), `ValidationError` (400 and 422),
`NotFoundError`, `DataRoomsDisabledError` (404 `data_room.disabled`, a `NotFoundError`),
`RequestTimeoutError` (408), `ConflictError` (409), `ResultExpiredError` (410),
`PreconditionFailedError` (412), `PayloadTooLargeError` (413), `PreconditionRequiredError` (428),
`RateLimitError` (carries `retry_after`), `ServerError`, `GatewayTimeoutError`
(504, a `ServerError`), `TimeoutError`. Every HTTP error carries the server's
`message`, plus `status`, `code` and `details` when sent; the two timeout errors
also expose `limit` and `timeout_seconds`.

`verify_webhook_signature(secret, header, body)` checks a delivery's
`X-Webhook-Signature` header (see the webhooks guide). It rejects an empty secret.

## Documentation

- SDK docs: <https://docs.sdks.xberg.io>
- Product overview: <https://xberg.io>

## License

MIT — © Kreuzberg, Inc.
