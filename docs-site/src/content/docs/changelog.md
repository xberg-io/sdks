---
title: Changelog
description: Changes to the Python, TypeScript and Go SDKs.
---

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.17.0] - 2026-12-27

### Added

- Submit text to a lexical collection and poll the returned job (`create_rag_lexical_document` and
  `get_rag_lexical_job`, `createRagLexicalDocument` and `getRagLexicalJob`, `CreateRagLexicalDocument` and
  `GetRagLexicalJob`). Pro 0.9.0 serves these routes when lexical intake is configured. With retries
  enabled, a submission is replayed like a read because its caller-chosen job ID makes it idempotent.
- Cover the operations Pro 0.9.0 added. Names are Python's; TypeScript and Go use their own casing:
  - `list_document_versions` lists a document's versions.
  - `get_captioning_capabilities` lists the local captioning providers for a signed session.
  - `pro_list_project_roles`, `pro_create_project_role` and `pro_create_role_bound_api_key` manage custom roles
    and read-only keys bound to them, with a signed owner session.
  - `rag_retrieve_ranked_full_text_documents` ranks whole documents, and
    `rag_ranked_full_text_documents_availability` tells whether a collection supports it.
  - `remove_room_item_at_revision` and `restore_observed_room` act only if the room is still as the caller read it.
- On Pro, list rooms by cursor, or for one project or session per call, and make a room item download conditional on the room version. Go does this with
  `ListProRooms` and `IfRoomVersion`.
- `ConflictError` for HTTP 409 and `PayloadTooLargeError` for HTTP 413 in every SDK, and `TierError` in Python and
  TypeScript for a call the connected product does not offer. Handlers for the previous error classes still match.
- Select a Pro project per call on every RAG method in Python (`project_id`) and TypeScript (`projectId`). Go's
  `WithProProject` now also covers `ListManagedEmbeddingPresets`.
- Enterprise presigned uploads accept a per-document `document_id` to upload a new version of a document.
- Remove an ordinary Pro project teammate by membership ID with a signed owner session.
- Give a job cancel its own deadline (`timeout` in Python, `timeoutMs` or `signal` in TypeScript, a later context
  deadline in Go) to wait out a `Retry-After` longer than the client's request timeout.

### Changed

- Align Go, Python and TypeScript with the Pro 0.9.0 API and the current Enterprise specifications, which are
  newer than the latest Enterprise release.
- **Breaking, Pro 0.9.0 results.** Pro no longer returns `djot_content`, `metadata.error`, `metadata.json_schema` or
  `images[].data_base64`, so the generated Pro types drop them.
- **Breaking, Go Pro types.** `ProExtractionJobResponse.Result`, `ProGetJobResponse0.Result`,
  `ProGetJobResponse1.Jobs`, `ProJobResult.Results` and the `Ocr`, `Keywords` and `Images` fields of
  `ProFileExtractionConfig` use `Pro` types, because Pro and Enterprise now differ there.
- **Breaking, TypeScript types.** `ExtractedDocument.tables` and `elements[].metadata.additional` are optional,
  because Pro may omit them, and `JobStatus` includes `completed_with_errors`.
- Python types `stream_crawl_events` as a generator, so `contextlib.closing` and `aclosing` accept it, and
  saved-preset methods accept a `UUID`.
- Go types the `X-Xberg-Redaction-Mode` field of `RedactTextParams` as `*RedactTextParamsXXbergRedactionMode`
  instead of `*string`.
- Python raises `ValidationError` for HTTP 422, as Go and TypeScript already do. It was a bare `XbergError`,
  which `ValidationError` subclasses.
- Go returns a `*XbergError` carrying the job when a waited-on job fails or is cancelled. It was a plain error.
- CI: a nightly `live-deployments` workflow runs the Python, TypeScript and Go SDKs against the live Pro and
  Enterprise demo deployments, and publishing waits for it to pass.

### Fixed

- Waiting on a job ends when it reaches `completed_with_errors`, a status Pro 0.9.0 added for a result whose
  structured fields partly failed. The wait previously ran until its timeout or rejected the status as invalid.
- Python reads Pro jobs whose document omits `tables` or an element's `additional` metadata, or has GeoJSON, DXF, IFC,
  STEP, IGES, Shapefile, GPX or GML metadata. Waits and `get_job` raised a bare `KeyError` or `AttributeError`.
- Python's `pro_healthz` reads the health of Pro servers older than 0.9.0, which send fewer fields.
- A local upload is no longer sent again after a 502, 503, 504 or lost response. Its token works once, so the
  repeat failed with a 404 that hid the first error.
- With retries enabled, a POST, PATCH or `If-Match` write whose response was lost is no longer sent again, so an
  enrichment or auto-tune submission cannot be duplicated. Failures to connect, keyed extraction, batch status
  reads and lexical submissions are retried as before. Set `retry_non_idempotent`, `retryNonIdempotent` or `WithRetryNonIdempotent(true)` to
  repeat other writes. This also covers read-only POSTs such as search.
- A failed job's error message includes the server's reason in Go and TypeScript, as in Python.
- Webhook signature verification refuses an empty secret: Python raises `ValueError`, TypeScript throws
  `TypeError` and Go returns an error that matches `ErrWebhookMissingSecret` with `errors.Is`. Python and Go previously verified against the empty key.
- Go keeps the `PresignDocumentInput` type name after the Enterprise API renamed that schema.
- The live deployment census no longer requires the lexical routes, which unconfigured deployments omit.
- The 0.15.0 entry for batched job status names only Pro; Enterprise 0.8.9 and later also answer
  `POST /v1/jobs/status`, and the SDK waits with it on both editions.

## [0.16.0] - 2026-12-11

### Added

- Support Pro room share links, room invitations, item downloads, signed original download policy and verified text previews.
- List Pro project members, pending project invitations and invitation capabilities with a signed human session.

### Changed

- Align Go, Python and TypeScript with the Pro 0.8.16 API, including its `room_signed_text_preview_available` health flag.
- Align Go, Python and TypeScript with the Enterprise 0.8.14 API.

## [0.15.0] - 2026-12-09

### Added

- Support signed Pro project invitations, reviewed room publishing and anonymous room metadata.
- Look up Pro classification providers and use text redaction on supported deployments of both editions.
- Reserve and check durable Pro registration receipts around an inline upload.
- Use batched job status on Pro servers that support it, with paced polling on older Pro releases.

### Changed

- Align Go, Python and TypeScript with the Pro and Enterprise 0.8.10 APIs.
- Support shared room grants and preset suggestions on deployments of both editions that enable them.

## [0.14.0] - 2026-12-09

### Added

- Register a document using Pro's default extraction plan.
- Check collection availability for ranked full-text retrieval and run ranked searches on either edition.
- Generate preset suggestions and list eligible room members on Enterprise.
- Wait for jobs with batched status checks on Enterprise and paced polling on Pro.
- Read stored page inventories, redact plain text and rebind signed sessions on Enterprise.

### Changed

- Align Go, Python and TypeScript with the Pro 0.8.7 and Enterprise 0.8.10 APIs.
- Enable the shared data room and project document methods on Pro.
- Go omits the empty `LlmConfig.ApiKey` string from JSON for Enterprise self-hosted providers.

### Fixed

- A clean Python install now includes the HTTP transport used by the generated clients, so the SDK imports without
  installing the code generator.

## [0.13.0] - 2026-11-26

### Added

- Submit a retryable Pro extraction batch with an `Idempotency-Key` through `POST /v1/extract/keyed`
  (`extract_keyed`, `extractKeyed`, `ExtractKeyed`).

### Changed

- Sync the Python, TypeScript, and Go clients with the Xberg Pro 0.8.1 and
  matching Enterprise OpenAPI schemas.
- Refresh SDK, tooling and docs dependencies, including `oapi-codegen/runtime` 1.9.1 for the Go module.

### Removed

- **Breaking:** the retired Enterprise billing methods (`get_billing`, `create_checkout`, `create_portal` and their
  TypeScript and Go equivalents). The spec sync now drops the billing routes from the vendored
  control-plane spec; the TypeScript and Go billing response types stay exported.

## [0.12.0] - 2026-11-16

### Added

- List RAG collection documents on Enterprise and Pro.
- Update Enterprise room link access and read Pro job page inventories.
- Bind a Pro integration sync to a RAG target.
- Create role-bound API keys, revoke SCIM connections, and configure or test SAML
  providers through the Enterprise backend SDK.

### Changed

- Sync the Python, TypeScript, and Go clients with the Xberg Pro 0.6.1 and
  matching Enterprise OpenAPI schemas.

## [0.11.0] - 2026-11-14

### Added

- All three SDKs expose Pro project reads, renames and soft deletion.
- All three SDKs expose Enterprise project extraction defaults and data-room
  share-link creation, listing, revocation and acceptance.

### Changed

- Regenerate client types from the Xberg Pro 0.5.0 and matching Enterprise OpenAPI specs.
- Minimum supported versions raised: Go 1.27.
- Python 3.11 is now the minimum supported version; Python 3.10 reached end of life.
- Cover SDK shell wrappers, TypeScript schema generation, and committed Go package validation with offline Bats contracts;
  check the shared helper library against its pinned upstream source in CI.
- Repository tasks run on mise: `mise run <task>` replaces `task <task>` with the same task names,
  the Taskfiles are gone, CI calls `mise run`, and `go-task` is no longer part of the toolchain. The
  TypeScript integration controls are now `typescript:integration:test`, `typescript:integration:test:scope`
  and `typescript:integration:live`.

## [0.10.0] - 2026-10-28

### Added

- Python errors decode the nested `{"error": {"code", "message", "details"}}` envelope as well as the
  older flat shape: `XbergError` gains `status`, `code`, `details` and `message`, and the message is
  now the server's own instead of a bare `HTTP <status>`.
- Python `RequestTimeoutError` (408) and `GatewayTimeoutError` (504, a `ServerError` subclass), both
  exposing `limit` and `timeout_seconds`; `ResultExpiredError` (410); `PreconditionFailedError`
  (412) and `PreconditionRequiredError` (428).
- Python `verify_webhook_signature(secret, header, body, tolerance=300, now=None)` and
  `verify_webhook_signature_or_raise` for the `X-Webhook-Signature` header, with
  `WebhookSignatureError`, `WEBHOOK_SIGNATURE_HEADER` and `DEFAULT_WEBHOOK_TOLERANCE_SECONDS`.
- Python `enterprise_healthz()` (sync and async), returning `EnterpriseHealth` with `tier`, `rag`,
  `auto_tune` and `data_rooms`; a field an older server omits decodes as `None`.
- Python client option `retry_non_idempotent` to retry `POST`/`PATCH` on 502, 503 and 504.
- Python Enterprise data rooms (sync and async): one method per room, item, member, invitation,
  publication and public-room operation, plus `list_documents` (`GET /v1/documents`). `update_room`,
  `reorder_room_items` and `set_room_publication` take the room version as `if_match`; the
  `/public/rooms` methods send no credential; `preview_room_invitation` and `accept_room_invitation`
  take an optional `session_token` and raise `ValueError` for a blank one before any request. A plan without data rooms raises `DataRoomsDisabledError`, a
  `NotFoundError` subclass.
- TypeScript: `RequestTimeoutError` (408), `GatewayTimeoutError` (504), `ResultExpiredError` (410),
  `PreconditionFailedError` (412) and `PreconditionRequiredError` (428). The timeout classes carry
  `limit` and `timeoutSeconds` from the error `details`. Each extends the class its status mapped to
  before (`ValidationError`, or `ServerError` for 504), so existing `instanceof` checks still match.
- TypeScript: every `XbergError` exposes `code` and `details` from the response envelope.
- TypeScript: `verifyWebhookSignature(secret, header, body, { toleranceSeconds, now })` checks an
  `X-Webhook-Signature` header in constant time with WebCrypto and rejects stale timestamps.
- TypeScript: `enterpriseHealthz()` returns the Enterprise data-plane `/healthz` as
  `EnterpriseHealthResponse` (`tier`, `rag`, `auto_tune`, `data_rooms`); a missing feature reads as
  disabled.
- TypeScript: Enterprise data rooms and `listDocuments()`, one method per operation: rooms, items,
  members, invitations, publication and the anonymous `/public/rooms` reads. Versioned writes take the
  room version and send it as `If-Match`. A 404 `data_room.disabled` throws the new
  `DataRoomsDisabledError`, a `NotFoundError` subclass. Invitation preview and accept take an optional
  per-call `sessionToken` and throw `ValidationError` for an empty or whitespace one.
- TypeScript: `retryNonIdempotent` client option to retry POST and PATCH on 502/503/504.
- Go: parse the nested error envelope `{"error":{"code","message","details"}}` as well as the older flat
  `{"error":"..."}` and `{"message":"..."}` bodies. `XbergError` gains `Code` and `Details`
  (`json.RawMessage`); before this, a nested body left the raw JSON as the message.
- Go: typed errors `RequestTimeoutError` (408) and `GatewayTimeoutError` (504), both with `Limit`
  (the generated `TimeoutLimit`: `BodyIdle` or `Handler`) and `TimeoutSeconds` (`int64`) decoded
  from the spec's `TimeoutErrorDetails`, plus `ResultExpiredError` (410),
  `PreconditionFailedError` (412) and `PreconditionRequiredError` (428). `GatewayTimeoutError` embeds
  `ServerError`, so existing `errors.As(err, &serverErr)` and `IsRetryable` checks still match a 504.
- Go: `VerifyWebhookSignature` checks an `X-Webhook-Signature` header (`t=<unix>,v1=<hex>`,
  HMAC-SHA256 over `"<t>.<body>"`) in constant time, rejects timestamps outside a 300-second window,
  and accepts any matching `v1` during secret rotation. `WithWebhookTolerance` and `WithWebhookClock`
  configure it; failures are `*WebhookSignatureError` matching an `ErrWebhook*` sentinel.
- Go: `EnterpriseHealthz` returns the Enterprise data plane's `/healthz` as `EnterpriseHealth`
  (tier, status, and `Rag`, `AutoTune`, `DataRooms` decoded leniently: a feature the server omits is nil).
- Go: `PresignUploadTyped` and `ConfirmUploadTyped` decode into the generated `PresignUploadResponse`
  and `ConfirmUploadResponse`. `PresignUpload` and `ConfirmUpload` keep returning `json.RawMessage`.
- Go: Enterprise data rooms, one method per operation: rooms (`ListRooms`, `CreateRoom`, `GetRoom`,
  `UpdateRoom`, `DeleteRoom`, `RestoreRoom`), items (`ListRoomItems`, `AddRoomItem`, `ReorderRoomItems`,
  `RemoveRoomItem`, `GetRoomItemContent`, `DownloadRoomItem`, `GetRoomItemPage`), members
  (`ListRoomMembers`, `AddRoomMember`, `ChangeRoomMemberRole`, `RemoveRoomMember`, `LeaveRoom`,
  `TransferRoomOwnership`), invitations (`ListRoomInvitations`, `CreateRoomInvitation`,
  `RevokeRoomInvitation`, `PreviewRoomInvitation`, `AcceptRoomInvitation`), publication
  (`GetRoomPublication`, `SetRoomPublication`), the anonymous published-room routes (`GetPublicRoom`,
  `ListPublicRoomItems`, `GetPublicRoomItemContent`, `DownloadPublicRoomItem`), and `ListDocuments`.
  The versioned writes take the room version and send it as `If-Match`; the public routes send no
  credential header and bypass the `http.Client`'s cookie jar; a custom `Transport` that adds
  credentials in `RoundTrip` is not affected.
  `UpdateRoom` takes `ClearRoomDescription()` to send the explicit `null` that clears a room's
  description.
- Go: `DataRoomsDisabledError`, a `NotFoundError` returned for a 404 with code `data_room.disabled`
  (`ErrCodeDataRoomDisabled`).

### Changed

- **Behaviour, Python retries.** With `retries` set, 502, 503 and 504 are retried only for `GET`,
  `HEAD`, `OPTIONS`, `PUT` and `DELETE`; a `POST` or `PATCH` is no longer replayed on them, because
  the server may already have accepted the work and a replay can create duplicate jobs. 429 is still
  retried for every method, honouring `Retry-After`. 408 is not retried by default.
- **Breaking, Python response types.** `presign_upload` and `confirm_upload` return the generated
  `PresignUploadResponse` and `ConfirmUploadResponse` models instead of a decoded `dict`, and accept
  the generated request models as well as a mapping.
- Python 410, 412 and 428 responses raise their new error classes instead of the base `XbergError`,
  and 408 raises `RequestTimeoutError` instead of the base `XbergError`.
- TypeScript: 502, 503 and 504 are no longer retried for POST or PATCH by default, because the
  server may already have accepted the request; 429 is still retried for every method. Set
  `retryNonIdempotent: true` to restore the previous behaviour.
- **Behavior, Go retries.** With `WithRetries`, a 502, 503 or 504 is now retried only for GET, HEAD,
  OPTIONS, PUT and DELETE. POST and PATCH are retried on those statuses only with the new
  `WithRetryNonIdempotent(true)`, because a gateway timeout on a submission can leave the job running
  and a resend creates a duplicate. 429 (honoring `Retry-After`) and transport failures are still
  retried for every method; 408 is not retried.
- **Behaviour, all three clients.** A request carrying `If-Match` (`update_room`,
  `reorder_room_items`, `set_room_publication` and their TypeScript and Go counterparts) is not
  retried on 502, 503 or 504 unless the non-idempotent opt-in (`retry_non_idempotent`,
  `retryNonIdempotent`, `WithRetryNonIdempotent`) is set: an attempt that applied moved the room
  version, so its replay could only fail with 412. `DELETE` stays retryable; a replay whose first
  attempt applied answers 404.
- Specifications re-synced with xberg-enterprise `a55e7ffd1`. The Enterprise data plane gains the
  data-room and project-document operations, whose schemas carry their own names
  (`ListProjectDocumentsResponse`, `ProjectDocumentEntry`, `Room*`), so `ListDocumentsResponse`,
  `InvitationResponse`, `ListInvitationsResponse`, `ListMembersResponse` and `MemberResponse` keep
  their v0.9.0 meaning. `extraction_timeout_secs` no longer declares a maximum of 600: the
  deployment's ceiling clamps it. Every Enterprise data-plane and Pro operation documents 504, and
  every one that takes a body documents 408, both as `TimeoutErrorResponse`.
- **Breaking, generated `ExtractedImage`.** The server may now omit an image's inline `data`, so the
  field is optional in all three clients; in Go, `ExtractedImage.Data` and
  `BackendExtractedImage.Data` change from `[]int` to `*[]int`.
- Toolchain: oapi-codegen v2.8.1 with runtime v1.8.0 and Go 1.27, openapi-python-client 0.29.1,
  ruff 0.17.3, tsdown 0.23.2 and pnpm 12.15.0; CI runs Python 3.10 and 3.14 and Node 24 and 26.

### Fixed

- TypeScript: read the message of the nested `{"error":{"code","message","details"}}` envelope,
  which was previously ignored in favour of the generic `Request failed with status N`.

## [0.9.0] - 2026-10-22

### Added

- Enterprise custom project roles: Python `list_project_roles` / `create_project_role` /
  `get_project_role` / `update_project_role` / `delete_project_role` / `assign_project_role`
  (sync and async), TypeScript `listProjectRoles` / `createProjectRole` / `getProjectRole` /
  `updateProjectRole` / `deleteProjectRole` / `assignProjectRole`, and the matching Go methods.
- Enterprise SAML administration: `list_saml_providers` / `create_saml_provider` /
  `update_saml_provider` / `delete_saml_provider` and `list_saml_domains` / `create_saml_domain` /
  `verify_saml_domain` in Python, with camelCase TypeScript and PascalCase Go equivalents.
- Enterprise SCIM connection administration: `list_scim_connections` / `create_scim_connection` /
  `rotate_scim_connection_secret` / `list_scim_admin_groups` / `replace_scim_group_roles` in Python,
  with camelCase TypeScript and PascalCase Go equivalents.
- Enterprise integration synchronization: Python `backend_get_integration_sync` /
  `backend_set_integration_sync`, TypeScript `backendGetIntegrationSync` / `backendSetIntegrationSync`,
  and Go `BackendGetIntegrationSync` / `BackendSetIntegrationSync`, distinct from the Pro methods.
  The SAML and SCIM protocol endpoints called by identity providers stay deliberately unexposed.

### Changed

- Align the Enterprise control-plane schema with the current xberg-enterprise contract (SAML, SCIM,
  custom roles, integration sync) and regenerate all three SDKs. `MemberResponse` now always carries
  `provisioning_source`.

## [0.8.1] - 2026-10-22

### Fixed

- Respect TypeScript `retryOn` exclusions for HTTP 429 responses with `Retry-After`,
  preserving the typed rate-limit error without extra requests. See [#47](https://github.com/xberg-io/sdks/issues/47).
- Preserve the Pro integration list's `oauth_configured` capability in TypeScript and
  Python public response types and Go decoding, for both enabled and disabled OAuth.
  TypeScript and Python retain `ListIntegrationsResponse` as an alias of the generated
  `ProIntegrationListResponse`; Enterprise backend integration responses are unchanged.

### Changed

- **Breaking, Go response type.** `ListIntegrations` now returns `*ProIntegrationListResponse`. Callers explicitly
  assigning its result to `*ListIntegrationsResponse` must use the Pro response type;
  the existing generated `ListIntegrationsResponse` and `BackendListIntegrations`
  remain available for the Enterprise control plane. See [#38](https://github.com/xberg-io/sdks/pull/38).
- **Breaking, TypeScript runtime.** `@xberg-io/sdk` now requires Node.js 24 or later (previously 22); the bundle
  targets `node24` and the published types build against `@types/node` 24. CI and publishing run on Node 24.22.1.
- Refresh npm, Python and documentation-site dependencies and CI action pins. `pnpm audit` reports no known
  vulnerabilities in the SDK workspace.

## [0.8.0] - 2026-10-12

### Added

- Enterprise user profile reads and updates: Python `get_user_profile` / `update_user_profile`
  (sync and async), TypeScript `getUserProfile` / `updateUserProfile`, and Go
  `GetUserProfile` / `UpdateUserProfile`, using the separate control-plane URL and bearer.

### Changed

- Align the Enterprise data-plane, Pro and Enterprise control-plane schemas with the current
  local service contracts, and regenerate all three SDKs.
- **Breaking, job details.** Python `get_job`, TypeScript `getJob` and Go `GetJob` now return
  the tagged extraction-or-crawl response, preserving crawl progress, pages and child jobs.
  Branch on `job_type` in Python and TypeScript; use `AsGetJobResponse0` (extraction) or
  `AsGetJobResponse1` (crawl) in Go and check the variant's `JobType`.
  Extraction wait and batch helpers keep their extraction return types and reject crawl jobs.
- **Breaking, generated types.** Handle absent or null document version hashes before using
  them; Go represents these fields as `*string`. Go audit filters use their declared enum,
  `TesseractConfig.ThresholdingMethod` takes numeric values, and Pro upload inputs and
  Enterprise sandbox results use their own schema types rather than shared substitutes.
- **Breaking, Go enum constants.** Generated Enterprise constants now include their type
  prefix: `Mixed` / `Native` / `Ocr` become `ExtractionMethodMixed` /
  `ExtractionMethodNative` / `ExtractionMethodOcr`, `Auto` / `Ltr` / `Rtl` become
  `TextDirectionAuto` / `TextDirectionLtr` / `TextDirectionRtl`, and `Chunks` becomes
  `CreateDocumentSourceChunksKindChunks`. Job tags `Extraction` and `Crawl` become
  `GetJobResponse0JobTypeExtraction` and `GetJobResponse1JobTypeCrawl`.
- **Breaking, Python format metadata.** `result.metadata.format_` now deserializes into
  typed models such as `OcrMetadata`, rather than dictionaries. Check for `UNSET` before
  reading model attributes such as `format_.format_type`; use `format_.to_dict()` when
  a dictionary is needed instead of indexing the model with `format_["format_type"]`.
- **Breaking, TypeScript raw clients.** Pro integration path parameters use `iid` and `doc_id`.
  Supply the newly required response fields when constructing typed fixtures, and omit an
  unset LLM API key instead of passing `null`.
- Update Python, TypeScript, Go and documentation dependencies and lockfiles, refresh CI tools,
  and use Go 1.27.2 for CI and release workflows. Keep TypeScript 6 and the compatible YAML
  iterator pinned while their dependent generators and JSONPath tooling require those APIs.

### Fixed

- Generate Python composed job-response models and keep generated clients compatible with
  Python 3.10, including `Self` imports and RFC 3339 timestamps ending in `Z`.
- Match TypeScript inputs to the service's optional LLM keys, defaulted image preprocessing,
  and support for both legacy boolean and numeric thresholding methods.
- Regenerate committed Go clients during automatic specification syncs, and trigger
  TypeScript CI for dependency-lock and workflow changes.
- Isolate Go test HTTP connection pools and verify exponential polling backoff without
  timing-dependent assertions.
- Make local Enterprise verification work from a cold database with the shipping Timescale
  image, correct extension-bootstrap ordering and isolated NATS provisioning.
- Keep separate terminal crawl and unqueued pending fixtures so documentation cancellation
  examples exercise a real open stream without the active-work reaper expiring an idle fixture;
  validate reused fixtures, profile persistence and both job-detail variants.

## [0.7.0] - 2026-09-18

### Changed

- **Breaking.** Every client now requires an explicit `base_url`. The Enterprise clients defaulted
  to `https://api.xberg.io`, a hosted endpoint that has been decommissioned; both products are
  self-hosted, so constructing a client without the deployment's URL raises with a message naming
  the product instead of sending requests to a host that no longer answers. The vendored Enterprise
  specification drops its `servers` block and hosted `externalDocs` to match, and the spec
  re-sync task no longer fetches from those hosts.

## [0.6.0] - 2026-09-15

### Added

- Client methods for seven operations the specifications describe and no client reached: the
  auto-tune stop verb and managed embedding presets on both tiers, Pro's license read and its
  local-upload leg, webhook delivery history on the Enterprise data plane, and a single delivery
  read on the Enterprise control plane.
- The generated API reference is now gated in CI. It is produced from the client sources and also
  fails when the three languages' method surfaces diverge, but nothing ran it, so either could land
  unnoticed.

### Changed

- **Breaking.** Listing integration documents takes `limit` and `offset` in place of `max_results`,
  following the upstream route. Every client had continued to send `max_results`, which the service
  no longer accepts; the Python and TypeScript suites stayed green because they assert against mocks
  that echo whatever the client sends.
- **Breaking (Go).** Enum constants generated from the Pro and control-plane schema sets are now
  prefixed with their type — `ApiKeyScopeRead` rather than `Read`. Two schema sets had begun
  emitting the same constant names into one package. The Enterprise set, which owns 141 of the 147
  constants, is deliberately left unprefixed.
- The `JobResponse` schema is now `ExtractionJobResponse`. Each language keeps the previous public
  name as an alias, so no caller has to change.
- All three specifications re-synced with upstream: 53 Enterprise data-plane, 67 Pro, and 49
  Enterprise control-plane operations.

### Fixed

- Saved presets on Pro were routed at `/v1/saved-presets`, which Pro no longer serves. Both tiers
  now use `/v1/saved_presets`, and the five methods no longer need a tier probe to choose a spelling.
- `usage`, `presign_upload`, `confirm_upload`, `get_job_page`, `submit_enrich`, `get_enrich_status`
  and `stream_crawl_events` were gated to Enterprise in all three clients. Every one is served by
  Pro, and was before this release, so Pro callers had been refused seven working endpoints. The
  package READMEs and tier documentation that described the refusal as intended are corrected with
  them.
- Two gates were passing without examining anything. The control-plane coverage assertion hard-coded
  48 of 48 operations, so a specification gaining a 49th turned a coverage _gain_ into a failure; it
  now derives the count and refuses a specification with no operations. Six Go tier-probe tests used
  `Usage()` purely as the vehicle for exercising the gate, so ungating it would have left them green
  while testing nothing; they now probe an operation Pro genuinely lacks.

## [0.5.0] - 2026-09-07

### Added

- Add the SDK documentation site with per-language references, all three OpenAPI schemas, tier and authentication guides,
  and runnable extraction, project lifecycle and idle-stream cancellation examples.
- Support Enterprise document lineage IDs for single and batch extraction in all three SDKs, validating UUIDs and
  duplicate filenames before reading uploads and preserving IDs through extract-and-wait helpers.
- Add isolated Pro and Enterprise stacks and SDK-driven live contract checks for extraction, jobs and saved presets.
- Expose all 48 Enterprise control-plane operations in Python (sync and async), TypeScript, and Go, with independently
  typed backend schemas, a separate control-plane origin and bearer, public sandbox support, and OAuth redirect handling.
  Existing Pro method names and signatures remain unchanged; colliding backend names carry a backend prefix.

### Fixed

- Generate all three Python schema sets before packaging from a clean checkout and publish from the actual distribution directory.
- Refresh generated contracts for nullable enrichment entities, latest-document results, document-diff conflicts, and
  the current processing status vocabulary.
- Accept nonempty opaque JSON objects in generated TypeScript schemas, including preset configuration and integration
  credentials, while retaining validation for explicitly typed fields.
- Preserve path identifiers without allowing dot-segment navigation to retarget destructive requests. TypeScript rejects
  exact dot identifiers because WHATWG URLs normalize even escaped dots; Python and Go encode them.
- Isolate backend cookies and bearer credentials, omit explicit empty credentials, reject known Pro targets, and avoid
  requiring an unrelated data-plane health request before a backend call.
- Ship the generated Go sources in tagged modules and preserve them during cleanup; verify a consumer of the committed
  module before publishing any packages. Build the requested release tag, require both language coverage suites, and
  stop publication when registry probes fail.
- Bound Python SSE lines and frames by UTF-8 bytes, reject oversized unterminated lines early, and preserve split Unicode
  and CR/LF framing without treating Unicode paragraph separators as line endings.

### Performance

- Remove redundant TypeScript multipart byte copies while preserving typed-array slices and immutable Blob snapshots;
  construction now allocates about one additional payload instead of two in the 100 MiB regression workload.

- Reduce Go crawl-stream allocations by transferring ownership of validated frame bytes while retaining prior events.

### Tooling

- Execute all documentation examples against locally built packages and both live tiers during validation; require
  live deployment contracts before release, with strict fixture, execution-count and idle-cancellation checks.
  Mint a temporary Pro key for each run and revoke it after success or failure without altering reusable fixture credentials.

- Validate every version target before changing manifests, preventing malformed later targets from leaving a partial bump.
  Keep the local release version check read-only and clarify the lint alias and local-only release tag task.

## [0.4.0] - 2026-09-06

### Changed

- **Breaking, saved presets.** `list_saved_presets` takes `limit`/`offset`; Go's
  `ListSavedPresets` gains those parameters and `DeleteSavedPreset` returns a bare `error`
  (TypeScript's `deleteSavedPreset` likewise resolves to `void`), matching the 204 the spec
  declares and the other delete methods.
- **Rebrand kreuzberg → xberg.** Package identity is now PyPI `xberg-io-sdk` (import
  `xberg_io_sdk`), npm `@xberg-io/sdk`, Go `github.com/xberg-io/sdks/packages/go`. Main clients
  are `XbergClient` / `AsyncXbergClient`; error base is `XbergError` (the `Auth/Validation/NotFound/
  RateLimit/Server/Timeout` subclasses keep their suffixes). The legal entity `Kreuzberg, Inc.`
  is unchanged.
- **Dual-target (Enterprise + Pro).** One package, one configurable client per language, generated
  from two side-by-side specs (`spec/api` + `spec/pro`; never merged — mirrors xberg-enterprise
  ADR-0072). Shared methods are written once; tier-specific methods are capability-gated via the
  `/healthz` tier probe. Enterprise defaults `baseUrl` to `https://api.xberg.io`; Pro requires an
  explicit `baseUrl`.
- **Contract unified** across languages: throw on a failed/cancelled terminal job in
  `wait_for_job`/`extract_and_wait`; single multipart request for `extract_batch`; configurable
  retry engine in Python for parity; `401` **and** `403` map to the auth error.
- **Go codegen unblocked.** `oapi-codegen` v2.8.0 handles the OpenAPI 3.1 specs, so the Go client
  is generated (typed `JobResult`) rather than hand-written; the stale root `/go` tree was removed.
- CI: `spec-sync.yml` is now release-triggered (`repository_dispatch` from xberg-enterprise, with
  the weekly cron as a fallback), syncs **both** specs, and authenticates via the publisher GitHub
  App scoped to `sdks` + `xberg-enterprise`. PRs it opens trigger downstream per-language CI, which
  regenerates clients and runs the full suite as the consistency gate.

### Fixed

- **`get_job_result` returned the wrong type and was gated to the wrong tier.** It was typed
  against `GetJobResponse`, the `GET /v1/jobs/{id}` _metadata_ schema, which shares no field with
  `JobResult` beyond `status` and `completed_at` — reading `results` did not compile, and reading
  `id` compiled and was always empty. Both specs now declare the operation, so the Pro-only gate is
  gone too. Verified against a live Pro instance, which returns
  `{completed_at, job_id, results, status}`.
- **`/v1/presets`, `/v1/presets/{id}` and the preset sample were gated to Enterprise** although both
  specs declare them, so they raised on Pro. Now ungated, and the previously missing sample
  endpoint is exposed.
- **Pro was given the Enterprise shape for schemas the two specs define differently.** The Go
  generator excluded every shared schema _name_; `ReadinessChecks` reports `nats` on Enterprise and
  `storage` on Pro, so a Pro caller got a field the service never sends and none for the one it
  does. Only structurally identical schemas are excluded now; a divergent one — or one reaching a
  divergent one through a `$ref` — is emitted under a `Pro`-prefixed name.
- **Spec sync pulled from `main`**, a deploy-only branch hundreds of commits behind, which is why
  the bot reported zero drift while the vendored specs went stale. It now defaults to
  `development`.
- **Saved presets used the Pro spelling on both tiers and were gated to Pro.** Enterprise serves
  `/v1/saved_presets` (underscore, `{preset_id}`) and Pro serves `/v1/saved-presets` (hyphen,
  `{id}`); neither serves the other's spelling, so all five operations were unreachable on
  Enterprise. The path is now rendered from the resolved tier and the gate is gone. The premise is
  asserted against a live Pro instance by `task pro:verify`, which confirms Pro 404s the underscore
  form.
- **Go never retried a transport failure.** `httpClient.Do` returning an error — DNS failure,
  refused connection, TLS handshake, dial timeout — was wrapped in a bare error the retry engine
  could not classify, so `WithRetries` was inert for every failure that never reached a response,
  while Python retries `httpx.TransportError` and TypeScript retries a thrown `fetch`. The new
  `ConnectionError` embeds `XbergError` for the base catch and unwraps to the transport cause for
  `errors.Is`.
- **An event-stream frame could grow without bound in all three clients.** The per-line cap does
  not bound an endless _succession_ of ordinary `data:` lines that never reach the blank line
  closing the frame; the cap now applies to the running frame total as well as the pending line.
- **A malformed crawl frame raised a different type in each language** — `XbergError` in
  TypeScript, a bare `ValueError` in Python, a bare error in Go — so `except XbergError` and
  `errors.As(err, &XbergError{})` both missed a stream that went wrong mid-flight, contradicting
  the base-error contract Go's own `XbergError` documents. Python's other response-shape checks
  raised `ValueError` for the same reason and are converted with them.
- **Go treated an explicitly empty `Configs` slice as "no overrides"**, where Python and TypeScript
  treat `[]` against a non-empty file list as the length mismatch it is; only `nil` skips now.
- **Go double-escaped a quote in the multipart filename**, replacing `"` with `\"` before
  rendering with `%q`, which escapes it again.

### Added

- **Crawl-event streaming.** `stream_crawl_events` / `streamCrawlEvents` / `StreamCrawlEvents`
  (returning an `iter.Seq2[CrawlEvent, error]`) subscribe to
  `GET /v1/crawl-jobs/{id}/events`, the one Enterprise operation answering `text/event-stream`.
  Each client decodes real WHATWG framing — a frame is closed by a blank line, not a newline, so a
  payload may span several `data:` fields, and heartbeat comments and `event:`/`id:`/`retry:` are
  tolerated — rather than parsing one JSON object per line, which passes a friendly server and
  fails a real one. Nothing is requested until iteration begins, and the response body is released
  on exhaustion, `break` and exception alike.
- **Per-file extraction configs on the extract convenience methods.** `extract`/`extract_and_wait`
  take a `config` (Go: `ExtractOptions.Configs`) and `extract_batch` takes a list parallel to the
  files, sent as the `config-<filename>` multipart part; precedence against
  `options.extraction_config` stays the server's. Because that part is keyed on the filename, a
  batch repeating one filename with differing configs is rejected client-side instead of dropping
  one silently.
- **The Enterprise control-plane spec** (`spec/backend/openapi.yaml`, 48 operations) is vendored as
  a third schema set and generates types in all three languages; `tools/oapi-pro-config` became
  `tools/oapi-schemaset-config`, which now derives the exclusion, inclusion and rename lists for any
  secondary Go schema set rather than only Pro's. Each client gains a
  `control_plane_base_url` / `controlPlaneBaseUrl` / `WithControlPlaneBaseURL` option, defaulting to
  the data-plane base URL so Pro — which serves both planes from one binary — is unaffected. No
  method routes to it yet: it records the origin the control-plane operations will use when they
  land, and reads back so a two-origin client can be inspected.
- **The Pro control plane** — projects, api-keys and integrations (13 operations) — in all three
  languages. Without these a Pro user could not create a project or mint an API key, so the client
  could not reach an instance it had not been handed a key for out of band.
- **The operations no client could reach**, in all three languages: auto-tune (7) and
  tuning-profiles (3) on both tiers, and enrich (2), `GET /v1/documents/{id}`, `GET /v1/extractions`
  and `GET /v1/jobs/{id}/pages/{n}` on Enterprise, plus the missing `get_saved_preset` and
  `update_saved_preset`, `cancel_job` and `delete_rag_documents`. Enterprise coverage goes from 27
  of 49 operations to 48, Pro from 42 of 56 to 53 — both tiers are now complete, the remaining
  operations on each being deliberate exclusions. These counts are measured by `task spec:coverage`
  rather than asserted, and its list of tracked gaps is empty; the previous
  edition of this entry claimed numbers nothing checked, and two of them were wrong. auto-tune is
  the notable addition: a licensed Pro instance advertises `auto_tune` as enabled, so the SDK named
  a feature it could not call.
- Each package README now lists what is **deliberately** not exposed — `GET /readyz` (an
  infrastructure probe; `/healthz` is the tier probe and is used) and Pro's redirect/cookie login
  flows — so an absence reads as a decision rather than an oversight.
- `task pro:up|down|reset|key|verify`, which check a real Pro container against the vendored spec.
  The existing fixtures encoded a shape neither spec declares, so they agreed with the client and
  with nothing else. Note these assertions currently drive `curl`, not the clients — driving the
  SDKs themselves is tracked separately, and until it lands the client's own conformance is still
  inferred rather than executed.
- `task spec:coverage`, which loads both vendored specs, computes the set of operations the client
  actually reaches, and fails on any that is neither covered nor recorded as a deliberate exclusion
  or a tracked gap. Nothing asserted this before, which is how `cancel_job` and `delete_documents`
  sat in both specs, in no client, and outside every exclusion list — so they read as covered in
  four hand-maintained places that agreed with each other and with nothing else.
- A cross-language parity gate in the reference generator. It previously skipped any method it could
  not find in a language, so a surface present in two clients and missing from the third produced
  three clean pages and no error.

### Removed

- **`list_rag_documents` / `listRagDocuments` / `ListRagDocuments`.** They issued `GET` on
  `/v1/rag/collections/{name}/documents`, where both specs declare only `post` and `delete`. The
  real document listing is scoped to a project and integration and is part of the control plane
  added above.
- **The conflicting `JobResult` aliases.** The name meant three different things — the spec schema,
  `Job` in TypeScript, and `ExtractionResult` in Python. It now means the spec schema everywhere.
- **Sandbox-key helper** (`create_sandbox_key` / `fromSandbox` / `FromSandbox`) in all languages.
  It POSTed to `/v1/sandbox/key`, which exists in neither service — sandbox keys are minted (and
  revoked) server-side inside `/v1/sandbox/public/extract`, so the helper always 404'd.
- **The Dart SDK** (`packages/dart`, `kreuzberg_cloud_sdk` on pub.dev), along with its task file,
  its pub.dev publishing workflow, and its leg of the release version-consistency gate. It never
  gained Pro support, so it was the one client that could not honour the dual-target contract the
  rest of this release is built around. Unlike every other language its generated tree had to be
  committed — pub.dev archives only ship git-tracked files — which meant regeneration drift was
  invisible to CI, and it had neither a CI workflow nor coverage tooling to catch that drift. With
  no known consumers, deleting it is cheaper than bringing it up to parity. Python, TypeScript and
  Go are unaffected.

## [0.3.1] - 2026-06-01

### Fixed

- **TypeScript strict-mode regression on `extractBatch`.** The `body.job_ids` parameter is now guarded with `?? []` before indexing to resolve `error TS18048: 'body.job_ids' is possibly 'undefined'` under TypeScript strict mode in `packages/typescript/src/client.ts`.
- **Go gofmt drift on `DiffResponse`.** Struct-field padding in `packages/go/v1/documents.go` has been re-aligned to match `gofmt` standards.

### Changed

- **Dart codegen hand-roll preservation.** The six hand-rolled freezed sealed-union files that `swagger_parser` cannot synthesize (`annotation_kind`, `diff_line`, `node_content`, `ocr_bounding_geometry`, `revision_anchor`, `job_lookup_response`) now live in `packages/dart/handrolled/models/` and are restored automatically by `task dart:generate` after `swagger_parser` and `build_runner` run.

## [0.3.0] - 2026-06-01

### Added

- **Document lineage + diff surface.** Tracks the cloud's `1.1.0` API additions backing design-partner Asks #47/#48/#49/#51.
  - `GET /v1/documents/{document_id}/versions` — paginated list of versions for a logical document, newest first.
  - `GET /v1/documents/{document_id}` — latest version envelope with the stored `ExtractionResult` inline.
  - `GET /v1/documents/{document_id}/diff?from=&to=` — pairwise structural diff. Sync default with a 2-second in-handler budget; on overflow returns `202 Accepted` + a `diff_job_id` for async fallback.
  - `GET /v1/documents/{document_id}/diff/{diff_job_id}` — polling endpoint for the async diff result.
- **Submission-side `document_id`.** `DocumentInput` carries an optional `document_id` (UUID) on the JSON body and per-file multipart fields. When provided the response envelope adds `documents[].document_id` + `documents[].version_sequence` (1-based, server-assigned via `MAX+1`). Re-upload of the same bytes under the same `document_id` is idempotent: the existing job is returned, no new row inserted. Backwards-compatible additive field; clients ignoring it see the same wire shape as v0.2.0.
- **Go bindings.** Hand-written `Client.ListDocumentVersions`, `Client.GetLatestDocument`, `Client.GetDocumentDiff` (returns a union of `DiffResponse` / `DiffAsyncAccepted`), `Client.PollDocumentDiff`. New `doRaw` / `doWithStatus` helpers in `http.go` distinguish `200` and `202` on the diff endpoint.
- **Python / TypeScript / Dart bindings.** Regenerated from the cloud's `v1.1` spec; the four new routes + envelopes (`DiffResponse`, `DiffAsyncAccepted`, `DiffJobStatus`, `DocumentVersionEntry`) appear on every client.

### Changed

- **Dependency churn.** Cloud bump to `kreuzberg e1bfcf9371` flows through every binding (no behavior change beyond what's listed above).

## [0.2.0] - 2026-06-01

### Changed (breaking)

- **Response wire shape.** Aligned with the xberg-enterprise `1.0.0` API which now re-exports kreuzberg core's authoritative response types instead of a hand-maintained shadow.
  - `Table.cells`: `Vec<{values: Vec<String>}>` → `Vec<Vec<String>>` (nested string arrays).
  - `Metadata.authors` / `Metadata.keywords` / `Metadata.tags`: always-present `Vec<String>` → optional `Option<Vec<String>>`.
  - `ExtractionResult.metadata`: now required (was optional).
  - `ExtractionResult.detected_languages` / `chunks` / `pages`: now optional.
  - New top-level response fields surface: `extracted_keywords` (YAKE/RAKE scored keywords), `children` (recursively-extracted embedded docs), `revisions` (tracked changes from DOCX/ODT/PDF/PPTX/XLSX), `uris` (hyperlinks/citations/email addresses discovered during extraction), `format` (discriminated `FormatMetadata` union with `format_type` discriminator: `pdf`/`office`/`excel`/`email`/`image`/`xml`/`text`/`archive`/`csv`/`epub`/`html`/`markdown`/`ocr`), `image_preprocessing`, `json_schema`, `ocr_used`, `error`, `quality_score`.

### Added

- **Dart sealed-union dispatch.** `FormatMetadata`, `NodeContent`, `RevisionAnchor`, `OcrBoundingGeometry`, `DiffLine`, `AnnotationKind` are hand-rolled freezed sealed unions with `unionKey` discriminator dispatch. New `JobLookupResponse` sealed union supports the discriminated job lookup endpoint.
- **Fixture-driven response tests.** Five canonical JSON fixtures in `spec/fixtures/` (minimal, pdf, xlsx with children, docx with revisions, with uris) exercised by Python (32 new tests), TypeScript (37 new tests), Go (25 new tests), and Dart (44 new tests). Locks the cloud wire-shape contract across all four languages.

### Fixed

- **Python codegen.** Earlier upstream kreuzberg fixes (cloud bumped to `e1bfcf9371`) eliminated `prefixItems + items: false` tuple emissions and flattened `oneOf-of-allOf` discriminator wrappers, so `openapi-python-client 0.28.4` regenerates cleanly without preprocessing.
- **Dart codegen.** Same upstream fixes unblocked `swagger_parser 1.43.1`. The 6 freezed sealed unions complete the discriminator dispatch that `json_serializable` cannot synthesize automatically.

## [0.1.1] - 2026-05-23

### Fixed

- Added a split pub.dev publishing workflow so Dart releases publish from a tag-push OIDC token accepted by pub.dev.
- Updated npm release publishing to use npm trusted publishing instead of the repository `NPM_TOKEN` secret.
- Included Dart package version validation in the release workflow.

## [0.1.0] - 2026-05-23

### Added

- Dart client `kreuzberg_cloud_sdk` on pub.dev with async extraction, webhook delivery fields, presigned uploads, job polling, retry policy, and typed exceptions.

### Changed

- Default SDK API endpoint is now `https://api.xberg.io` across Python, TypeScript, Go, and Dart.
- Dependency update tooling now exposes `task upgrade`, refreshes Dart dependencies, updates pre-commit hooks, and runs GitHub Actions pin maintenance through `uvx`.

### Fixed

- Multipart extraction requests now send file, options, and webhook fields in the wire format expected by the API.
- Python package metadata now publishes as `kreuzberg-cloud-sdk`.

## [0.0.1] - 2026-05-10

### Added

- Python client `kreuzberg-cloud-sdk` on PyPI: ergonomic `KreuzbergCloud` and `AsyncKreuzbergCloud` clients with `extract`, `extract_batch`, `get_job`, `wait_for_job`, `extract_and_wait`, plus typed error hierarchy (`AuthError`, `RateLimitError`, `ValidationError`, `NotFoundError`, `ServerError`, `TimeoutError`).
- TypeScript client `@kreuzberg/cloud` on npm: ESM-only client with the same method surface as Python (`extract`, `extractBatch`, `getJob`, `waitForJob`, `extractAndWait`), error hierarchy, retry/backoff config, and full type declarations.
- Go client `github.com/xberg-io/sdks/go/v1`: hand-written interim client with `Extract`, `ExtractBatch`, `GetJob`, `WaitForJob`, `WaitForJobs`, `ExtractAndWait`, `FromSandbox`; idiomatic error hierarchy via `errors.As`.
- Zero-friction sandbox onboarding: `client.create_sandbox_key()` (Py), `KreuzbergCloud.fromSandbox()` (TS), `client.FromSandbox(ctx)` (Go) — fetch an anonymous sandbox key (50 pages, 24h) and start extracting without signup.
- All three packages generated from `services/api`'s public extraction OpenAPI spec.
- Comprehensive test coverage: 53 tests (Python), 57 tests (TypeScript), ~44 tests (Go).

[Unreleased]: https://github.com/xberg-io/sdks/compare/v0.17.0...HEAD
[0.17.0]: https://github.com/xberg-io/sdks/compare/v0.16.0...v0.17.0
[0.16.0]: https://github.com/xberg-io/sdks/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/xberg-io/sdks/compare/v0.14.0...v0.15.0
[0.14.0]: https://github.com/xberg-io/sdks/compare/v0.13.0...v0.14.0
[0.11.0]: https://github.com/xberg-io/sdks/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/xberg-io/sdks/compare/v0.9.0...v0.10.0
[0.8.0]: https://github.com/xberg-io/sdks/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/xberg-io/sdks/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/xberg-io/sdks/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/xberg-io/sdks/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/xberg-io/sdks/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/xberg-io/sdks/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/xberg-io/sdks/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/xberg-io/sdks/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/xberg-io/sdks/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/xberg-io/sdks/compare/v0.0.1...v0.1.0
[0.0.1]: https://github.com/xberg-io/sdks/releases/tag/v0.0.1
