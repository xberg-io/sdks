/**
 * Friendly re-exports of the independently generated API, Pro and backend schema sets.
 *
 * Shared and Enterprise-only types key off `_generated/api.d.ts` (the Xberg
 * Enterprise managed API); Pro-only response types key off
 * `_generated/pro.d.ts`; Backend-prefixed types use `_generated/backend.d.ts`.
 * Schema sets are generated separately and never merged — mirrors ADR-0072.
 */

import type { components, operations } from "./_generated/api.js";
import type { components as proComponents } from "./_generated/pro.js";
import type { components as backendComponents } from "./_generated/backend.js";

// -- Shared surface (present in both schema sets; typed off the Enterprise API) --
export type ExtractionOptions = components["schemas"]["ExtractionOptions"];
export type ExtractionConfig = components["schemas"]["ExtractionConfig"];
/** A per-file extraction override, carried by `DocumentInput.config` and the `config-<filename>` multipart part. */
export type FileExtractionConfig = components["schemas"]["FileExtractionConfig"];
/**
 * Every status either product reports: `awaiting_upload` is Enterprise only,
 * `completed_with_errors` is Pro only.
 */
export type JobStatus = components["schemas"]["JobStatus"] | proComponents["schemas"]["JobStatus"];
/** An element of either product: Pro may omit `metadata.additional`, which Enterprise always sends. */
type ExtractedElement = Omit<components["schemas"]["Element"], "metadata"> & {
  metadata: proComponents["schemas"]["ElementMetadata"];
};
/** A document extracted from an archive, itself a document of either product. */
type ExtractedArchiveEntry = Omit<components["schemas"]["ArchiveEntry"], "result"> & { result: ExtractedDocument };
/** An extracted image, whose OCR result is itself a document of either product. */
type ExtractedDocumentImage = Omit<components["schemas"]["ExtractedImage"], "ocr_result"> & {
  ocr_result?: ExtractedDocument;
};
/** Document metadata of either product: Pro reads formats Enterprise does not, such as GeoJSON. */
type ExtractedMetadata = Omit<components["schemas"]["Metadata"], "format"> & {
  format?: components["schemas"]["FormatMetadata"] | proComponents["schemas"]["FormatMetadata"];
};
/**
 * An extracted document as either product answers it: a field is optional here
 * when one of them may omit it.
 */
export interface ExtractedDocument extends Omit<
  components["schemas"]["ExtractedDocument"],
  "children" | "elements" | "images" | "metadata" | "tables"
> {
  metadata: ExtractedMetadata;
  children?: ExtractedArchiveEntry[] | null;
  elements?: ExtractedElement[] | null;
  images?: ExtractedDocumentImage[] | null;
  /** Always sent by Enterprise; Pro may omit it. */
  tables?: components["schemas"]["Table"][];
}
export type ExtractionResult = ExtractedDocument;
// ~keep Upstream renamed this schema `JobResponse` -> `ExtractionJobResponse`; `Job` is public API and stays.
export type Job = Omit<components["schemas"]["ExtractionJobResponse"], "result" | "status"> & {
  result?: ExtractedDocument;
  status: JobStatus;
};
export type WebhookConfig = components["schemas"]["WebhookConfig"];
export type ExtractResponse = components["schemas"]["ExtractResponse"];
export type DocumentInput = components["schemas"]["DocumentInput"];
export type ListJobsResponse = Omit<components["schemas"]["ListJobsResponse"], "jobs"> & {
  jobs: (Omit<components["schemas"]["JobSummary"], "status"> & { status: JobStatus })[];
};
export type ListAuditEntriesResponse = components["schemas"]["ListAuditEntriesResponse"];
export type PresetSummary = components["schemas"]["PresetSummary"];
export type PresetDetail = components["schemas"]["PresetDetail"];

/**
 * The stored result document of a terminal job, returned by
 * `GET /v1/jobs/{id}/result` on both tiers. Distinct from {@link Job}, which is
 * the job's metadata record from `GET /v1/jobs/{id}`.
 */
export type JobResult = Omit<components["schemas"]["JobResult"], "results" | "status"> & {
  results?: (components["schemas"]["JobResultDocument"] &
    Pick<proComponents["schemas"]["JobResultDocument"], "structured_errors">)[];
  status: JobStatus;
};
/** A non-fatal per-document error attached to a {@link JobResult}. */
export type JobResultError = components["schemas"]["JobResultError"];

export type DocumentSubmission = proComponents["schemas"]["DocumentSubmission"];
export type ListRoomEligibleMembersResponse = components["schemas"]["ListRoomEligibleMembersResponse"];
export type PresetSuggestionDraftResponse = components["schemas"]["PresetSuggestionDraftResponse"];
export type PresetSuggestionRequest = components["schemas"]["PresetSuggestionRequest"];
export type RankedAvailability = components["schemas"]["RankedAvailability"];
export type RankedRequest = components["schemas"]["RankedRequest"];
export type RankedDocumentRequest = proComponents["schemas"]["RankedDocumentRequest"];
export type RankedDocumentResponse = proComponents["schemas"]["RankedDocumentResponse"];
export type RegisteredDocumentRequest = proComponents["schemas"]["RegisteredDocumentRequest"];
export type RegistrationAttemptResponse = proComponents["schemas"]["RegistrationAttemptResponse"];
export type RetrieveResponse = components["schemas"]["RetrieveResponse"];
export type SavedSuggestionBaselineResponse = components["schemas"]["SavedSuggestionBaselineResponse"];
export type SuggestionModelsResponse = components["schemas"]["SuggestionModelsResponse"];

// -- Shared saved presets (both specs declare these identically) --
export type ListSavedPresetsResponse = components["schemas"]["ListSavedPresetsResponse"];
export type SavedPresetSummary = components["schemas"]["SavedPresetSummary"];
export type SavedPresetDetail = components["schemas"]["SavedPresetDetail"];
export type CreateSavedPresetRequest = components["schemas"]["CreateSavedPresetRequest"];
export type CreateSavedPresetResponse = components["schemas"]["CreateSavedPresetResponse"];
export type UpdateSavedPresetRequest = components["schemas"]["UpdateSavedPresetRequest"];
export type UpdateSavedPresetResponse = components["schemas"]["UpdateSavedPresetResponse"];

// -- Shared auto-tune surface (both specs declare these identically) --
export type ListAutoTuneJobsResponse = components["schemas"]["ListAutoTuneJobsResponse"];
export type AutoTuneJobSummary = components["schemas"]["AutoTuneJobSummary"];
export type CreateAutoTuneJobRequest = components["schemas"]["CreateAutoTuneJobRequest"];
export type CreateAutoTuneJobResponse = components["schemas"]["CreateAutoTuneJobResponse"];
export type AutoTuneCapabilitiesResponse = components["schemas"]["AutoTuneCapabilitiesResponse"];
export type AutoTuneJobStatus = components["schemas"]["AutoTuneJobStatus"];
export type AutoTuneResult = components["schemas"]["AutoTuneResult"];
export type PromoteProfileRequest = components["schemas"]["PromoteProfileRequest"];

// -- Shared tuning profiles (both specs declare these identically) --
export type ListTuningProfilesResponse = components["schemas"]["ListTuningProfilesResponse"];
export type TuningProfileSummary = components["schemas"]["TuningProfileSummary"];
export type TuningProfileDetail = components["schemas"]["TuningProfileDetail"];

// -- Shared managed embedding presets (both specs declare these identically) --
export type ListManagedEmbeddingPresetsResponse = components["schemas"]["ListManagedEmbeddingPresetsResponse"];
export type ManagedEmbeddingPreset = components["schemas"]["ManagedEmbeddingPreset"];

// -- Shared uploads, usage and enrichment (both specs declare these) --
export type UsageResponse = components["schemas"]["UsageResponse"];
export type PresignUploadRequest = components["schemas"]["PresignUploadRequest"];
export type PresignUploadResponse = components["schemas"]["PresignUploadResponse"];
export type ConfirmUploadRequest = components["schemas"]["ConfirmUploadRequest"];
export type ConfirmUploadResponse = components["schemas"]["ConfirmUploadResponse"];
export type EnrichTextRequest = components["schemas"]["EnrichTextRequest"];
export type RedactTextRequest = components["schemas"]["RedactTextRequest"];
export type RedactTextResponse = components["schemas"]["RedactTextResponse"];
export type TextRedactionCapabilities = components["schemas"]["TextRedactionCapabilities"];
export type ClassificationCapabilities = proComponents["schemas"]["ClassificationCapabilities"];
export type EnrichRequestOptions = components["schemas"]["EnrichRequestOptions"];
export type EnrichJobSubmitted = components["schemas"]["EnrichJobSubmitted"];
export type EnrichJobStatus = components["schemas"]["EnrichJobStatus"];

// -- Enterprise-only surface (api schema) --
export type DiffResponse = components["schemas"]["DiffResponse"];
/** The async-pending envelope `diff`/`getDiffJob` return in place of {@link DiffResponse} while a diff is still computing. */
export type DiffAsyncAccepted = components["schemas"]["DiffAsyncAccepted"];

/**
 * Result of {@link XbergClient.diff} and {@link XbergClient.getDiffJob}.
 *
 * Both operations answer `200` with the computed {@link DiffResponse} or
 * `202` with the {@link DiffAsyncAccepted} polling envelope when the server
 * falls back to async computation — the same fallback `getDiffJob` exists to
 * poll. The two schemas share no field to discriminate on, so `status` here
 * is not part of either wire schema: it is the HTTP status code the response
 * actually carried, reattached so callers can narrow with a plain
 * `if (result.status === 200)` / `else` instead of a type assertion.
 */
export type DiffResult =
  | { readonly status: 200; readonly body: DiffResponse }
  | { readonly status: 202; readonly body: DiffAsyncAccepted };
export type DocumentVersionEntry = components["schemas"]["DocumentVersionEntry"];
export type ListExtractionEventsResponse = components["schemas"]["ListExtractionEventsResponse"];
export type ExtractionEventSummary = components["schemas"]["ExtractionEventSummary"];
/** Delivery attempts of a data-plane webhook subscription, without payload previews. */
export type ListWebhookDeliveriesResponse = components["schemas"]["ListWebhookDeliveriesResponse"];
/** One delivery attempt with its bounded request and response previews. */
export type WebhookDeliveryDetailResponse = components["schemas"]["WebhookDeliveryDetailResponse"];

// -- Enterprise-only documents and data rooms (api schema) --
// ~keep Spec names too generic to stand alone in the package namespace (`ListItemsResponse`,
// `AddMemberRequest`, `PublicationResponse`, ...) carry a `Room` prefix here; the right-hand
// side names the schema each one aliases.
/** One page of the project's logical documents, from `GET /v1/documents`. */
export type ListProjectDocumentsResponse = components["schemas"]["ListProjectDocumentsResponse"];
/** One logical document shown by its newest finished version; its `document_id` adds it to a room. */
export type ProjectDocumentEntry = components["schemas"]["ProjectDocumentEntry"];
/** One data room. `deletion_token` is Pro only, on a deleted room: `restoreObservedRoom` takes it. */
export type RoomResponse = proComponents["schemas"]["RoomResponse"];
export type RoomRightsResponse = components["schemas"]["RoomRightsResponse"];
/** One page of rooms. `next_cursor` is Pro only, when `listRooms` asked for cursor pagination. */
export type ListRoomsResponse = proComponents["schemas"]["ListRoomsResponse"];
export type RestoreObservedRoomRequest = proComponents["schemas"]["RestoreObservedRoomRequest"];
export type CreateRoomRequest = components["schemas"]["CreateRoomRequest"];
export type UpdateRoomRequest = components["schemas"]["UpdateRoomRequest"];
/** Which rooms `listRooms` asks for: the live ones, or the deleted ones that can still be restored. */
export type RoomListState = NonNullable<NonNullable<operations["list_rooms"]["parameters"]["query"]>["state"]>;
export type ListRoomItemsResponse = components["schemas"]["ListItemsResponse"];
export type RoomItemResponse = components["schemas"]["RoomItemResponse"];
export type AddRoomItemRequest = components["schemas"]["AddItemRequest"];
export type ReorderRoomItemsRequest = components["schemas"]["ReorderItemsRequest"];
export type ReorderRoomItemsResponse = components["schemas"]["ReorderItemsResponse"];
export type RoomItemContentResponse = components["schemas"]["ItemContentResponse"];
export type ListRoomMembersResponse = components["schemas"]["ListRoomMembersResponse"];
export type RoomMemberResponse = components["schemas"]["RoomMemberResponse"];
export type AddRoomMemberRequest = components["schemas"]["AddMemberRequest"];
export type RoomChangeRoleRequest = components["schemas"]["RoomChangeRoleRequest"];
export type RoomTransferOwnershipRequest = components["schemas"]["RoomTransferOwnershipRequest"];
/** The roles a room grant, invitation or role change can name. */
export type GrantableRole = components["schemas"]["GrantableRole"];
export type ListRoomInvitationsResponse = components["schemas"]["ListRoomInvitationsResponse"];
export type RoomInvitationResponse = components["schemas"]["RoomInvitationResponse"];
export type RoomInviteRequest = components["schemas"]["RoomInviteRequest"];
export type RoomAcceptInvitationRequest = components["schemas"]["RoomAcceptInvitationRequest"];
export type AcceptedRoomInvitationResponse = components["schemas"]["AcceptedInvitationResponse"];
export type RoomInvitationPreviewResponse = components["schemas"]["InvitationPreviewResponse"];
export type RoomPublicationResponse = components["schemas"]["PublicationResponse"];
export type SetRoomPublicationRequest = components["schemas"]["SetPublicationRequest"];
export type PublicationStateName = components["schemas"]["PublicationStateName"];
export type PublicationModeName = components["schemas"]["PublicationModeName"];
export type PublicRoomResponse = components["schemas"]["PublicRoomResponse"];
export type PublicRoomItemsResponse = components["schemas"]["PublicItemsResponse"];
export type PublicRoomItemResponse = components["schemas"]["PublicItemResponse"];
export type PublicRoomItemContentResponse = components["schemas"]["PublicItemContentResponse"];

/**
 * One event from {@link XbergClient.streamCrawlEvents}.
 *
 * A tagged union discriminated on `kind`, the same shape {@link DiffResult}
 * uses — except the discriminant here is a real wire field, not a reattached
 * HTTP status. Narrow before touching a variant-specific field:
 *
 * ```ts
 * for await (const event of client.streamCrawlEvents(crawlJobId)) {
 *   if (event.kind === "page") {
 *     // event.status_code, event.depth, event.url
 *   } else if (event.kind === "complete") {
 *     break;
 *   }
 * }
 * ```
 *
 * `crawl_job_id` and `ts` are carried by every variant, so they read without
 * narrowing.
 */
export type CrawlEvent = components["schemas"]["CrawlEventV1"];
/** The `kind` discriminator of a {@link CrawlEvent}. */
export type CrawlEventKind = CrawlEvent["kind"];
/** A page was successfully crawled and indexed. */
export type CrawlPageEvent = Extract<CrawlEvent, { kind: "page" }>;
/** A new URL was discovered during crawling. */
export type CrawlDiscoveredEvent = Extract<CrawlEvent, { kind: "discovered" }>;
/** The crawl job finished; the stream closes after this event. */
export type CrawlCompleteEvent = Extract<CrawlEvent, { kind: "complete" }>;
/** A single URL failed. The crawl continues; this is not a stream-level error. */
export type CrawlErrorEvent = Extract<CrawlEvent, { kind: "error" }>;

// -- Pro-only surface (pro schema) --
export type GetJobResponse = proComponents["schemas"]["GetJobResponse"];
export type AuthConfigResponse = proComponents["schemas"]["AuthConfigResponse"];
export type LoginRequest = proComponents["schemas"]["LoginRequest"];
export type LoginResponse = proComponents["schemas"]["LoginResponse"];
export type SetRagConfigRequest = proComponents["schemas"]["SetRagConfigRequest"];
export type RagConfigResponse = proComponents["schemas"]["RagConfigResponse"];
/** Licensee, plan, expiry and grace window of the running Pro instance. */
export type ProHealthResponse = proComponents["schemas"]["HealthResponse"];
export type LicenseInfoResponse = proComponents["schemas"]["LicenseInfoResponse"];

/** One feature flag reported by Enterprise `GET /healthz`. */
export interface EnterpriseHealthFeature {
  enabled: boolean;
}

/**
 * Enterprise `GET /healthz`, as `enterpriseHealthz` decodes it. Written by hand
 * rather than aliased from the spec because the decode is lenient: a feature
 * object an older server omits, such as `data_rooms` before data rooms shipped,
 * reads as `{ enabled: false }`, and fields the server adds later are kept.
 */
export interface EnterpriseHealthResponse {
  status: string;
  tier: string;
  rag: EnterpriseHealthFeature;
  auto_tune: EnterpriseHealthFeature;
  data_rooms: EnterpriseHealthFeature;
  [key: string]: unknown;
}

// -- Pro-only control plane (projects, API keys, integrations) --
export type ListProjectsResponse = proComponents["schemas"]["ListProjectsResponse"];
export type CreateProjectRequest = proComponents["schemas"]["CreateProjectRequest"];
export type ProjectResponse = proComponents["schemas"]["ProjectResponse"];
export type ApiKeyResponse = proComponents["schemas"]["ApiKeyResponse"];
export type ApiKeyScope = proComponents["schemas"]["ApiKeyScope"];
export type ListApiKeysResponse = proComponents["schemas"]["ListApiKeysResponse"];
export type CreateApiKeyRequest = proComponents["schemas"]["CreateApiKeyRequest"];
export type CreateApiKeyResponse = proComponents["schemas"]["CreateApiKeyResponse"];
export type ProIntegrationListResponse = proComponents["schemas"]["ProIntegrationListResponse"];
export type ListIntegrationsResponse = ProIntegrationListResponse;
export type CreateIntegrationRequest = proComponents["schemas"]["CreateIntegrationRequest"];
export type IntegrationSyncResponse = proComponents["schemas"]["IntegrationSyncResponse"];
export type SetIntegrationSyncRequest = proComponents["schemas"]["SetIntegrationSyncRequest"];
export type IntegrationResponse = proComponents["schemas"]["IntegrationResponse"];
export type BeginOAuthResponse = proComponents["schemas"]["BeginOAuthResponse"];
export type ListDocumentsResponse = proComponents["schemas"]["ListDocumentsResponse"];
export type DocumentResponse = proComponents["schemas"]["DocumentResponse"];

/**
 * Terminal job statuses — once observed, polling stops and the job result is
 * returned (or thrown, for `failed`/`cancelled`).
 */
export const TERMINAL_JOB_STATUSES: readonly JobStatus[] = [
  "completed",
  "partial_success",
  "completed_with_errors",
  "failed",
  "cancelled",
] as const;

/**
 * Job statuses that indicate a successful extraction. Used to distinguish a
 * "completed but check warnings" result from a hard failure.
 */
export const SUCCESS_JOB_STATUSES: readonly JobStatus[] = [
  "completed",
  "partial_success",
  "completed_with_errors",
] as const;

export type BackendAcceptInvitationRequest = backendComponents["schemas"]["AcceptInvitationRequest"];
export type BackendAnalyticsResponse = backendComponents["schemas"]["AnalyticsResponse"];
export type BackendAuthConfigResponse = backendComponents["schemas"]["AuthConfigResponse"];
export type BackendBeginConnectResponse = backendComponents["schemas"]["BeginConnectResponse"];
export type BackendBillingResponse = backendComponents["schemas"]["BillingResponse"];
export type BackendCheckoutResponse = backendComponents["schemas"]["CheckoutResponse"];
export type BackendCreateApiKeyRequest = backendComponents["schemas"]["CreateApiKeyRequest"];
export type BackendCreateApiKeyResponse = backendComponents["schemas"]["CreateApiKeyResponse"];
/** Backend integration configuration accepts arbitrary JSON object properties. */
export type BackendCreateIntegrationRequest = Omit<
  backendComponents["schemas"]["CreateIntegrationRequest"],
  "config" | "credentials"
> & { config?: Record<string, unknown>; credentials?: Record<string, unknown> };
export type BackendCreateInvitationRequest = backendComponents["schemas"]["CreateInvitationRequest"];
export type BackendCreateInvitationResponse = backendComponents["schemas"]["CreateInvitationResponse"];
export type BackendCreateProjectRequest = backendComponents["schemas"]["CreateProjectRequest"];
export type BackendCreateWebhookRequest = backendComponents["schemas"]["CreateWebhookRequest"];
export type BackendHealthResponse = backendComponents["schemas"]["HealthResponse"];
export type BackendIntegrationResponse = backendComponents["schemas"]["IntegrationResponse"];
export type BackendListApiKeysResponse = backendComponents["schemas"]["ListApiKeysResponse"];
export type BackendListAuditEntriesResponse = backendComponents["schemas"]["ListAuditEntriesResponse"];
export type BackendListDocumentsResponse = backendComponents["schemas"]["ListDocumentsResponse"];
export type BackendListIntegrationsResponse = backendComponents["schemas"]["ListIntegrationsResponse"];
export type BackendListInvitationsResponse = backendComponents["schemas"]["ListInvitationsResponse"];
export type BackendListMembersResponse = backendComponents["schemas"]["ListMembersResponse"];
export type BackendListProjectsResponse = backendComponents["schemas"]["ListProjectsResponse"];
export type BackendListWebhookDeliveriesResponse = backendComponents["schemas"]["ListWebhookDeliveriesResponse"];
export type BackendListWebhooksResponse = backendComponents["schemas"]["ListWebhooksResponse"];
export type BackendLoginRequest = backendComponents["schemas"]["LoginRequest"];
export type BackendRebindProjectRequest = backendComponents["schemas"]["RebindProjectRequest"];
export type BackendRebindProjectResponse = backendComponents["schemas"]["RebindProjectResponse"];
export type BackendLoginResponse = backendComponents["schemas"]["LoginResponse"];
export type BackendMemberResponse = backendComponents["schemas"]["MemberResponse"];
export type BackendPortalResponse = backendComponents["schemas"]["PortalResponse"];
export type BackendProjectResponse = backendComponents["schemas"]["ProjectResponse"];
export type BackendRagConfigResponse = backendComponents["schemas"]["RagConfigResponse"];
export type BackendReadinessResponse = backendComponents["schemas"]["ReadinessResponse"];
export type BackendRetryWebhookDeliveryResponse = backendComponents["schemas"]["RetryWebhookDeliveryResponse"];
export type BackendSandboxExtractResponse = backendComponents["schemas"]["SandboxExtractResponse"];
export type BackendSetRagConfigRequest = backendComponents["schemas"]["SetRagConfigRequest"];
export type BackendUpdateMemberRoleRequest = backendComponents["schemas"]["UpdateMemberRoleRequest"];
export type BackendUpdateProjectRequest = backendComponents["schemas"]["UpdateProjectRequest"];
export type BackendUpdateWebhookRequest = backendComponents["schemas"]["UpdateWebhookRequest"];
export type BackendUsageResponse = backendComponents["schemas"]["UsageResponse"];
export type BackendWebhookDeliveryDetailResponse = backendComponents["schemas"]["WebhookDeliveryDetailResponse"];
export type BackendWebhookResponse = backendComponents["schemas"]["WebhookResponse"];
export type BackendWebhookTestResponse = backendComponents["schemas"]["WebhookTestResponse"];

export type BackendUserProfileResponse = backendComponents["schemas"]["UserProfileResponse"];
export type BackendUpdateUserProfileRequest = backendComponents["schemas"]["UpdateUserProfileRequest"];
export type BackendAssignProjectRoleRequest = backendComponents["schemas"]["AssignProjectRoleRequest"];
export type BackendCreateProjectRoleRequest = backendComponents["schemas"]["CreateProjectRoleRequest"];
export type BackendCreateRoleBoundApiKeyRequest = backendComponents["schemas"]["CreateRoleBoundApiKeyRequest"];
export type BackendScimConnectionResponse = backendComponents["schemas"]["ScimConnectionResponse"];
export type BackendSamlAttributeMapping = backendComponents["schemas"]["SamlAttributeMapping"];
export type BackendSamlConnectionTestStarted = backendComponents["schemas"]["SamlConnectionTestStarted"];
export type BackendSamlConnectionTestStatus = backendComponents["schemas"]["SamlConnectionTestStatus"];
export type BackendCreateScimConnectionRequest = backendComponents["schemas"]["CreateScimConnectionRequest"];
export type BackendCreateScimConnectionResponse = backendComponents["schemas"]["CreateScimConnectionResponse"];
export type BackendIntegrationSyncResponse = backendComponents["schemas"]["IntegrationSyncResponse"];
export type BackendListProjectRolesResponse = backendComponents["schemas"]["ListProjectRolesResponse"];
export type BackendListScimAdminGroupsResponse = backendComponents["schemas"]["ListScimAdminGroupsResponse"];
export type BackendListScimConnectionsResponse = backendComponents["schemas"]["ListScimConnectionsResponse"];
export type BackendProjectRoleResponse = backendComponents["schemas"]["ProjectRoleResponse"];
export type BackendReplaceScimGroupRolesRequest = backendComponents["schemas"]["ReplaceScimGroupRolesRequest"];
export type BackendSamlDomainRequest = backendComponents["schemas"]["SamlDomainRequest"];
export type BackendSamlDomainResponse = backendComponents["schemas"]["SamlDomainResponse"];
export type BackendSamlProviderRequest = backendComponents["schemas"]["SamlProviderRequest"];
export type BackendSamlProviderResponse = backendComponents["schemas"]["SamlProviderResponse"];
export type BackendSetIntegrationSyncRequest = backendComponents["schemas"]["SetIntegrationSyncRequest"];
export type BackendUpdateProjectRoleRequest = backendComponents["schemas"]["UpdateProjectRoleRequest"];
export type ListRagDocumentsResponse = components["schemas"]["ListRagDocumentsResponse"];
export type LexicalDocumentSubmission = components["schemas"]["LexicalDocumentSubmission"];
export type CreateDocumentAsyncResponse = components["schemas"]["CreateDocumentAsyncResponse"];
export type RagJobStatusResponse = components["schemas"]["RagJobStatusResponse"];
export type RagDocumentSummary = components["schemas"]["RagDocumentSummary"];
export type SetRoomLinkAccessRequest = components["schemas"]["SetRoomLinkAccessRequest"];
export type RoomLinkAccessResponse = components["schemas"]["RoomLinkAccessResponse"];
export type JobPageInventory = proComponents["schemas"]["JobPageInventory"];
export type BindIntegrationRagTargetRequest = proComponents["schemas"]["BindIntegrationRagTargetRequest"];
export type CreateRoomLinkRequest = components["schemas"]["CreateRoomLinkRequest"];
export type ListRoomLinksResponse = components["schemas"]["ListRoomLinksResponse"];
export type RoomLinkResponse = components["schemas"]["RoomLinkResponse"];
export type ProjectExtractionConfigResponse = components["schemas"]["ProjectExtractionConfigResponse"];
export type ProUpdateProjectRequest = proComponents["schemas"]["UpdateProjectRequest"];

export type ProAcceptInvitationRequest = proComponents["schemas"]["AcceptInvitationRequest"];
export type ProCreateInvitationRequest = proComponents["schemas"]["CreateInvitationRequest"];
export type ProCreateInvitationResponse = proComponents["schemas"]["CreateInvitationResponse"];
export type ProMemberResponse = proComponents["schemas"]["MemberResponse"];
export type ProRoomPublicationResponse = proComponents["schemas"]["ProPublicationResponse"];
export type ProSetRoomPublicationRequest = proComponents["schemas"]["SetPublicationRequest"];
export type ProApproveRoomPublicationRequest = proComponents["schemas"]["ApprovePublicationRequest"];
export type ProRoomItemContentResponse = proComponents["schemas"]["ItemContentResponse"];
export type ProListMembersResponse = proComponents["schemas"]["ListMembersResponse"];
export type ProListInvitationsResponse = proComponents["schemas"]["ListInvitationsResponse"];
export type ProListProjectRolesResponse = proComponents["schemas"]["ListProjectRolesResponse"];
export type ProCreateProjectRoleRequest = proComponents["schemas"]["CreateProjectRoleRequest"];
export type ProProjectRoleResponse = proComponents["schemas"]["ProjectRoleResponse"];
export type ProCreateRoleBoundApiKeyRequest = proComponents["schemas"]["CreateRoleBoundApiKeyRequest"];
export type ProInvitationCapabilitiesResponse = proComponents["schemas"]["ProjectInvitationCapabilitiesResponse"];
export type RoomSignedOriginalPolicyRequest = proComponents["schemas"]["SignedOriginalPolicyRequest"];
export type RoomSignedOriginalPolicyResponse = proComponents["schemas"]["SignedOriginalPolicyResponse"];

/** Public metadata and the opaque identity of its approved revision. */
export interface ProPublicRoomMetadata<T> {
  publicationId: string;
  metadata: T;
}
