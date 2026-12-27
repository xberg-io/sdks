---
title: Tier capabilities
description: Which client methods use Pro, the Enterprise data plane, or the Enterprise control plane.
---

Pro serves its API from one origin. Enterprise serves its data plane at `base_url` and its
control plane at `control_plane_base_url`. Configure both Enterprise origins explicitly when they differ.
The control-plane origin defaults to the data-plane origin.

## Client surfaces

| Surface | Pro | Enterprise | Client behavior |
| --- | --- | --- | --- |
| Extraction, batches, job polling/results/cancellation | Yes | Yes | Shared methods use `base_url`. |
| Curated and saved presets | Yes | Yes | Both tiers serve saved presets at `/v1/saved_presets`. |
| RAG, auto-tune, tuning profiles | Yes | Yes | Shared methods. On Pro these are operator switches (`PRO_RAG_ENABLED`, `PRO_AUTO_TUNE_ENABLED`), both on by default — not licence entitlements. |
| Inline extraction webhooks | Yes | Yes | Supplied on the extraction request. |
| Projects, API keys, integrations, project RAG configuration | Yes | Yes | Existing Pro methods use `base_url`; Enterprise uses dedicated backend methods. |
| Project invitations | Yes | Yes | Pro uses the data origin and a human session. Enterprise uses its backend. |
| Managed webhook subscriptions and analytics | No | Yes | Dedicated Enterprise backend methods use `control_plane_base_url`. |
| Enrichment, upload staging, page images and page inventory | Yes | Yes | Data-plane methods use `base_url`. |
| Standalone text redaction | Yes | Yes | Requires an admitted Standard deployment. See [Extraction](/guides/extraction/). |
| Signed classification and captioning capabilities | Yes | No | Pro uses an explicit human session. |
| Session project rebinding | No | Yes | Use the original human session with the control-plane origin. |
| Register a document with default extraction settings | Yes | No | Pro data-plane method uses `base_url`. |
| Document detail, diff and extraction telemetry | No | Yes | Enterprise data-plane methods use `base_url`. |
| Document version list | Yes | Yes | Pro: `list_document_versions`. Enterprise: `versions`. |
| Preset suggestions | Yes | Yes | Requires a deployment with suggestions enabled. |
| Ranked full-text retrieval | Yes | Yes | Check the collection's availability before retrieving. |
| Ranked whole-document retrieval | Yes | No | Check the collection's availability with a human session. |
| Data rooms: room management, item ordering, member grants, share links, guest invitations, downloads and project document list | Yes | Yes | The data-plane methods use `base_url`. See [Data rooms](/guides/data-rooms/). |
| Data rooms: Pro text preview, signed original policy, reviewed publication and public metadata | Yes | No | Pro metadata endpoints expose the approved public revision. |
| Data rooms: extraction content, page images, publication and public content | No | Yes | Enterprise data-plane methods use `base_url`. |
| Project members, pending invitations and invitation capabilities | Yes | Yes | Pro takes a signed human session; Enterprise uses the control plane. |
| Crawl event stream | Yes | Yes | Data-plane stream; supply caller cancellation. |

## OpenAPI baselines

| API plane | Product release | Operations | Reached by the Python sync client | Deliberate exclusions |
| --- | --- | ---: | ---: | ---: |
| Pro | 0.9.0 | 144 | 140 | 4 |
| Enterprise data plane | after 0.8.14 | 105 | 104 | 1 |
| Enterprise control plane | after 0.8.14 | 94 | 74 | 20 |

These are the totals for SDK 0.17.0, counted over normalized vendor specs. They omit three retired Enterprise control-plane billing
operations while retaining their response types. The coverage command reports totals by API plane.
The deliberate exclusions cover infrastructure probes, browser authentication, console account erasure,
and identity-provider routes. [Coverage exclusion list and reasons](https://github.com/xberg-io/sdks/blob/main/scripts/spec-coverage.py#L40-L66)

See the [method references](/reference/api-python/) and [OpenAPI reference](/reference/openapi/)
for request and response schemas.

## Method names and compatibility

A backend operation keeps its operation-derived name unless that name already belongs to a Pro method.
Collisions use `backend_` in Python, `backend` in TypeScript, and `Backend` in Go.
For example, Pro uses `list_projects` / `listProjects` / `ListProjects`;
Enterprise uses `backend_list_projects` / `backendListProjects` / `BackendListProjects`.
Existing Pro signatures remain unchanged. Backend schemas can differ even when the route is identical.

## Tier checks

Existing tier-specific methods use an explicit target or lazily discover the tier through `/healthz`.
Dedicated backend methods reject an explicit or already detected Pro target. They do not contact the
data plane merely to discover the tier: they call the configured backend directly.

The Pro readiness and model warmup probes, browser OAuth callback, and account-erasure route remain outside the
high-level Pro client. Backend methods with those routes do not provide Pro aliases.

## Credentials

`api_key` / `apiKey` / `WithAPIKey` authenticates data-plane calls.
Use `control_plane_token` / `controlPlaneToken` / `WithControlPlaneToken` for a separate backend bearer.
Omitting it falls back to the API key; setting it to an empty string sends no bearer.
Backend requests omit inherited cookies and do not follow redirects.

Public backend health, authentication configuration, login, and OAuth callback calls omit the client's
bearer credentials. Public sandbox extraction accepts its own explicit sandbox token.
See [the control-plane guide](/guides/control-plane/) for the token exchange.
