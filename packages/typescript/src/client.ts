/**
 * High-level dual-target client for the Xberg Enterprise and Xberg Pro HTTP APIs.
 *
 * One {@link XbergClient} speaks to either product. The shared surface —
 * extraction, jobs (including job results), audit, curated presets, and the RAG
 * API — is written once and carries no tier gate. Tier-specific methods are
 * capability-gated: they probe the connected instance (`GET /healthz`'s `tier`,
 * or an explicit `target`) and throw a clear error instead of a raw 404 when
 * invoked against the wrong tier.
 *
 * Both products authenticate identically: `Authorization: Bearer {apiKey}`.
 * Both products are self-hosted and require the deployment's `baseUrl`.
 *
 * Enterprise splits into two binaries — the data plane `baseUrl` addresses and a
 * control plane (projects, API keys, integrations) on its own origin — while Pro
 * serves both from one. `controlPlaneBaseUrl` records the origin of the second
 * and defaults to `baseUrl`. The backend methods use that origin and an optional
 * separate `controlPlaneToken`; existing Pro methods retain their data-plane routing.
 */

import createOpenApiClient, { type Client } from "openapi-fetch";
import type { paths } from "./_generated/api.js";
import {
  EventStreamDecoder,
  encodePathSegment,
  buildQueryString,
  defaultSleep,
  describeFile,
  nextBackoffInterval,
  parseRetryAfterHeader,
  resolveBaseUrl,
  resolveControlPlaneBaseUrl,
  toBlob,
} from "./_internal.js";
import type { BackoffStrategy, FileLike, QueryParams, Target } from "./_internal.js";
import { NotFoundError, TierError, TimeoutError, ValidationError, XbergError, raiseForStatus } from "./errors.js";
import type {
  AuthConfigResponse,
  BackendAcceptInvitationRequest,
  BackendRebindProjectRequest,
  BackendRebindProjectResponse,
  BackendAnalyticsResponse,
  BackendAuthConfigResponse,
  BackendUserProfileResponse,
  BackendUpdateUserProfileRequest,
  BackendBeginConnectResponse,
  BackendCreateApiKeyRequest,
  BackendCreateApiKeyResponse,
  BackendCreateIntegrationRequest,
  BackendCreateInvitationRequest,
  BackendCreateInvitationResponse,
  BackendCreateProjectRequest,
  BackendCreateWebhookRequest,
  BackendHealthResponse,
  BackendIntegrationResponse,
  BackendListApiKeysResponse,
  BackendListAuditEntriesResponse,
  BackendListDocumentsResponse,
  BackendListIntegrationsResponse,
  BackendListInvitationsResponse,
  BackendListMembersResponse,
  BackendListProjectsResponse,
  BackendListWebhookDeliveriesResponse,
  BackendListWebhooksResponse,
  BackendLoginRequest,
  BackendLoginResponse,
  BackendMemberResponse,
  BackendProjectResponse,
  BackendRagConfigResponse,
  BackendReadinessResponse,
  BackendRetryWebhookDeliveryResponse,
  BackendSandboxExtractResponse,
  BackendSetRagConfigRequest,
  BackendUpdateMemberRoleRequest,
  BackendUpdateProjectRequest,
  BackendUpdateWebhookRequest,
  BackendUsageResponse,
  BackendWebhookDeliveryDetailResponse,
  BackendWebhookResponse,
  BackendWebhookTestResponse,
  BackendAssignProjectRoleRequest,
  BackendCreateProjectRoleRequest,
  BackendCreateRoleBoundApiKeyRequest,
  BackendScimConnectionResponse,
  BackendSamlAttributeMapping,
  BackendSamlConnectionTestStarted,
  BackendSamlConnectionTestStatus,
  BackendCreateScimConnectionRequest,
  BackendCreateScimConnectionResponse,
  BackendIntegrationSyncResponse,
  BackendListProjectRolesResponse,
  BackendListScimAdminGroupsResponse,
  BackendListScimConnectionsResponse,
  BackendProjectRoleResponse,
  BackendReplaceScimGroupRolesRequest,
  BackendSamlDomainRequest,
  BackendSamlDomainResponse,
  BackendSamlProviderRequest,
  BackendSamlProviderResponse,
  BackendSetIntegrationSyncRequest,
  BackendUpdateProjectRoleRequest,
  AutoTuneCapabilitiesResponse,
  AutoTuneJobStatus,
  AutoTuneResult,
  BeginOAuthResponse,
  ConfirmUploadRequest,
  ConfirmUploadResponse,
  CrawlEvent,
  CreateApiKeyRequest,
  CreateApiKeyResponse,
  CreateAutoTuneJobRequest,
  CreateAutoTuneJobResponse,
  CreateIntegrationRequest,
  CreateProjectRequest,
  CreateSavedPresetRequest,
  CreateSavedPresetResponse,
  DiffAsyncAccepted,
  DiffResponse,
  DiffResult,
  DocumentSubmission,
  ListRoomEligibleMembersResponse,
  PresetSuggestionDraftResponse,
  PresetSuggestionRequest,
  RankedAvailability,
  RankedRequest,
  RankedDocumentRequest,
  RankedDocumentResponse,
  RestoreObservedRoomRequest,
  RegisteredDocumentRequest,
  RegistrationAttemptResponse,
  RetrieveResponse,
  SavedSuggestionBaselineResponse,
  SuggestionModelsResponse,
  DocumentVersionEntry,
  EnrichJobStatus,
  EnrichJobSubmitted,
  EnterpriseHealthFeature,
  EnterpriseHealthResponse,
  EnrichTextRequest,
  RedactTextRequest,
  RedactTextResponse,
  TextRedactionCapabilities,
  ClassificationCapabilities,
  ExtractResponse,
  ExtractionOptions,
  FileExtractionConfig,
  IntegrationResponse,
  IntegrationSyncResponse,
  SetIntegrationSyncRequest,
  Job,
  GetJobResponse,
  JobResult,
  LicenseInfoResponse,
  ProHealthResponse,
  ListApiKeysResponse,
  ListAuditEntriesResponse,
  ListAutoTuneJobsResponse,
  ListDocumentsResponse,
  ListExtractionEventsResponse,
  ListIntegrationsResponse,
  ListJobsResponse,
  ListManagedEmbeddingPresetsResponse,
  ListProjectsResponse,
  ListSavedPresetsResponse,
  ListTuningProfilesResponse,
  ListWebhookDeliveriesResponse,
  LoginRequest,
  LoginResponse,
  PresetDetail,
  PresetSummary,
  PresignUploadRequest,
  PresignUploadResponse,
  ListRagDocumentsResponse,
  LexicalDocumentSubmission,
  CreateDocumentAsyncResponse,
  RagJobStatusResponse,
  SetRoomLinkAccessRequest,
  RoomLinkAccessResponse,
  JobPageInventory,
  BindIntegrationRagTargetRequest,
  CreateRoomLinkRequest,
  ListRoomLinksResponse,
  RoomLinkResponse,
  ProjectExtractionConfigResponse,
  ProUpdateProjectRequest,
  ExtractionConfig,
  ProjectResponse,
  PromoteProfileRequest,
  RagConfigResponse,
  SavedPresetDetail,
  SetRagConfigRequest,
  TuningProfileDetail,
  UpdateSavedPresetRequest,
  UpdateSavedPresetResponse,
  UsageResponse,
  WebhookConfig,
  WebhookDeliveryDetailResponse,
  AcceptedRoomInvitationResponse,
  AddRoomItemRequest,
  AddRoomMemberRequest,
  CreateRoomRequest,
  ListProjectDocumentsResponse,
  ListRoomInvitationsResponse,
  ListRoomItemsResponse,
  ListRoomMembersResponse,
  ListRoomsResponse,
  PublicRoomItemContentResponse,
  PublicRoomItemsResponse,
  PublicRoomResponse,
  ReorderRoomItemsRequest,
  ReorderRoomItemsResponse,
  RoomAcceptInvitationRequest,
  RoomChangeRoleRequest,
  RoomInvitationPreviewResponse,
  RoomInvitationResponse,
  RoomInviteRequest,
  RoomItemContentResponse,
  RoomItemResponse,
  RoomListState,
  RoomMemberResponse,
  RoomPublicationResponse,
  RoomResponse,
  RoomTransferOwnershipRequest,
  SetRoomPublicationRequest,
  UpdateRoomRequest,
  ProAcceptInvitationRequest,
  ProCreateInvitationRequest,
  ProCreateInvitationResponse,
  ProMemberResponse,
  ProRoomPublicationResponse,
  ProSetRoomPublicationRequest,
  ProApproveRoomPublicationRequest,
  ProRoomItemContentResponse,
  ProListMembersResponse,
  ProListInvitationsResponse,
  ProListProjectRolesResponse,
  ProCreateProjectRoleRequest,
  ProProjectRoleResponse,
  ProCreateRoleBoundApiKeyRequest,
  ProInvitationCapabilitiesResponse,
  RoomSignedOriginalPolicyRequest,
  RoomSignedOriginalPolicyResponse,
  ProPublicRoomMetadata,
} from "./types.js";
import { SUCCESS_JOB_STATUSES, TERMINAL_JOB_STATUSES } from "./types.js";
import { VERSION } from "./version.js";

/**
 * Public types that live in the internal helper module because the helpers
 * there operate on them; re-exported so `./client.js` stays their import site.
 */
export type { BackoffStrategy, FileLike, Target } from "./_internal.js";

const USER_AGENT = `xberg-io-sdk-typescript/${VERSION}`;
const DEFAULT_TIMEOUT_MS = 30_000;
const DEFAULT_POLL_INTERVAL_MS = 1_000;
const DEFAULT_WAIT_TIMEOUT_MS = 5 * 60_000;
const DEFAULT_RETRY_STATUSES: readonly number[] = [429, 502, 503, 504];
/**
 * ~keep Methods a retry cannot duplicate work through. A 502/503/504 on a POST may
 * arrive after the server accepted the submission, so retrying it can create a
 * second job; 429 is safe for every method because the request was refused.
 */
const IDEMPOTENT_METHODS: ReadonlySet<string> = new Set(["GET", "HEAD", "OPTIONS", "PUT", "DELETE"]);
const DEFAULT_RETRY_BACKOFF_BASE_MS = 200;

/**
 * ~keep `saved-presets` is an OpenAPI *tag* name, not a route: both specs serve
 * `/v1/saved_presets`, so there is no per-tier spelling to select between.
 */
const SAVED_PRESETS_PATH = "/v1/saved_presets";
const AUTO_TUNE_PATH = "/v1/auto-tune";
const TUNING_PROFILES_PATH = "/v1/tuning-profiles";
const ENRICH_PATH = "/v1/enrich";
const REGISTERED_EXTRACTION_PATH = "/v1/extract/registered";
const REGISTRATION_ATTEMPT_HEADER = "X-Xberg-Registration-Attempt";
const TEXT_REDACTION_PATH = "/v1/enrich/redact";
const CLASSIFICATION_CAPABILITIES_PATH = "/v1/enrich/classification-capabilities";
const CAPTIONING_CAPABILITIES_PATH = "/v1/enrich/captioning-capabilities";
const EXTRACTIONS_PATH = "/v1/extractions";
const DOCUMENTS_PATH = "/v1/documents";
const JOBS_PATH = "/v1/jobs";
const JOB_STATUS_PATH = `${JOBS_PATH}/status`;
const KEYED_EXTRACT_PATH = "/v1/extract/keyed";
const LEXICAL_COLLECTIONS_PATH = "/v1/rag/lexical-collections/";
const MAX_JOB_STATUS_IDS = 100;
const MAX_TERMINAL_READS = 8;
const MAX_TIMER_DELAY_MS = 2 ** 31 - 1;
const LEGACY_POLL_SPACING_MS = 200;
const MAX_JOB_RETRY_JITTER_MS = 100;
const TERMINAL_STATUSES: ReadonlySet<string> = new Set(TERMINAL_JOB_STATUSES);
const KNOWN_JOB_STATUSES: ReadonlySet<string> = new Set<Job["status"]>([
  "awaiting_upload",
  "pending",
  "processing",
  ...TERMINAL_JOB_STATUSES,
]);
const CRAWL_JOBS_PATH = "/v1/crawl-jobs";
const WEBHOOKS_PATH = "/v1/webhooks";
const ROOMS_PATH = "/v1/rooms";
const ROOM_INVITATIONS_PATH = "/v1/room-invitations";
const PUBLIC_ROOMS_PATH = "/public/rooms";

/** Headers that carry a credential, stripped from every request to an unauthenticated public route. */
const CREDENTIAL_HEADERS: readonly string[] = ["authorization", "proxy-authorization", "cookie", "x-api-key"];

/** Media type of a raw upload body, and the fallback when a submitted file declares none. */
const OCTET_STREAM_MEDIA_TYPE = "application/octet-stream";

/** Media type of the crawl-event stream, sent as `Accept` and served as `Content-Type`. */
const EVENT_STREAM_MEDIA_TYPE = "text/event-stream";

/** The `kind` values `CrawlEventV1` declares. A frame carrying anything else is rejected. */
const CRAWL_EVENT_KINDS: ReadonlySet<string> = new Set(["page", "discovered", "complete", "error"]);

export interface XbergClientOptions {
  apiKey?: string;
  baseUrl: string;
  /**
   * Origin of the Enterprise control plane, which runs as a second binary
   * alongside the data plane. Defaults to `baseUrl` — Pro serves both planes
   * from one binary, so every Pro call keeps working untouched.
   *
   */
  controlPlaneBaseUrl?: string;
  /** Bearer token for protected backend calls; defaults to `apiKey`. */
  controlPlaneToken?: string;
  /** Product for tier-specific data-plane methods; discovered lazily when omitted. */
  target?: Target;
  fetch?: typeof fetch;
  headers?: Record<string, string>;
  timeoutMs?: number;
  /** Retry attempts after the first request. Default 0 (retries off). */
  retries?: number;
  /**
   * Statuses to retry. Default `[429, 502, 503, 504]`. A 429 is retried for
   * every method, honouring `Retry-After`; any other listed status is retried
   * only for GET, HEAD, OPTIONS, PUT and DELETE without `If-Match` unless
   * `retryNonIdempotent` is set. A replayed DELETE whose first attempt applied
   * answers 404.
   */
  retryOn?: readonly number[];
  /**
   * Also retry POST, PATCH and `If-Match` writes on the non-429 `retryOn` statuses and
   * after a lost response. Default `false`: the server may have accepted the request,
   * so a retry may submit the same document twice, and a replayed `If-Match` write
   * fails with 412 because the version moved. Enable only when repeating is acceptable.
   * `putLocalUpload` is never replayed, whatever this says: its token works once.
   */
  retryNonIdempotent?: boolean;
  retryBackoff?: BackoffStrategy;
  /** Sleep helper, swappable in tests. Defaults to `setTimeout`. */
  sleep?: (ms: number) => Promise<void>;
}

export interface JobScopeParams {
  /** ~keep Pro only: select a visible project instead of the credential's default project. */
  projectId?: string;
}

/** Opt in to a reserved upload attempt using the same signed project session. */
export interface RegisteredExtractionOptions extends JobScopeParams {
  registrationAttemptId?: string;
  sessionToken?: string;
}

export interface ExtractParams extends JobScopeParams {
  /** Enterprise document lineage UUID; omitted for a new document. */
  documentId?: string;
  file: FileLike;
  options?: ExtractionOptions;
  webhook?: WebhookConfig;
  /**
   * Per-file extraction override for this document, sent as the
   * `config-<filename>` part. The server resolves it against
   * `options.extraction_config`, any preset and the project default.
   */
  config?: FileExtractionConfig;
}

export interface ExtractBatchParams extends JobScopeParams {
  /** Enterprise lineage UUIDs aligned with files; null entries omit lineage. */
  documentIds?: readonly (string | null)[];
  files: readonly FileLike[];
  options?: ExtractionOptions;
  webhook?: WebhookConfig;
  /**
   * One optional per-file override per entry of `files`, in the same order —
   * `null` for no override. Must be the same length as `files` when given.
   *
   * The override travels as a `config-<filename>` part, so two documents sharing
   * a filename cannot carry different overrides; that combination throws rather
   * than dropping one silently.
   */
  configs?: readonly (FileExtractionConfig | null)[];
}

export interface ExtractKeyedParams extends JobScopeParams {
  files: readonly FileLike[];
  /**
   * Required project-scoped `Idempotency-Key`. Resubmitting the same files and
   * configuration under the same key replays the accepted response instead of
   * creating new jobs; reusing it for different input answers 409.
   */
  idempotencyKey: string;
  options?: ExtractionOptions;
  /** Per-file overrides aligned with `files`, as in {@link ExtractBatchParams.configs}. */
  configs?: readonly (FileExtractionConfig | null)[];
}

export interface WaitOptions extends JobScopeParams {
  /** Total time to wait before throwing TimeoutError. Default 5 minutes. */
  timeoutMs?: number;
  /** Initial poll interval. Default 1000ms. */
  pollIntervalMs?: number;
  /** `exponential` doubles the interval each cycle (capped). Default exponential. */
  backoff?: BackoffStrategy;
  /** Cancels the wait and any request it is making. */
  signal?: AbortSignal;
}

export interface ExtractAndWaitParams extends ExtractParams, WaitOptions {}

export interface CancelJobOptions extends JobScopeParams {
  /**
   * How long a rate-limited cancel may wait for the server's `Retry-After` before throwing
   * TimeoutError. Default: the client's request timeout. The cancel never retries sooner.
   */
  timeoutMs?: number;
  /** Cancels the cancel request and any `Retry-After` wait it is in. */
  signal?: AbortSignal;
}

export interface ListJobsParams extends JobScopeParams {
  limit?: number;
  offset?: number;
}

export interface AuditParams {
  action?: string;
  limit?: number;
  offset?: number;
}

/** Offset pagination accepted by the paginated list endpoints. */
export interface PaginationParams {
  limit?: number;
  offset?: number;
}

export interface ListRagDocumentsParams {
  limit?: number;
  cursor?: string;
  /** Pro only: select a project with the X-Project-ID header. */
  projectId?: string;
}

/** Filters accepted by `listExtractionEvents`. */
export interface ListExtractionEventsParams extends PaginationParams {
  /** How many days to look back. Defaults to 30 server-side, clamped to 1..=365. */
  days?: number;
}

/** The two multipart parts `submitAutoTune` sends. */
export interface SubmitAutoTuneParams {
  /** JSON-encoded into the required `request` part. */
  request: CreateAutoTuneJobRequest;
  /** One binary `file` part per document referenced by `request.documents[].filename`. */
  files: readonly FileLike[];
}

/** Options accepted by `streamCrawlEvents`. */
export interface StreamCrawlEventsOptions extends JobScopeParams {
  /**
   * Aborts the stream from outside the loop. Breaking out of the `for await`
   * already closes the response body, so this is only needed to hang up from
   * somewhere else — a React effect teardown, a shutdown handler.
   */
  signal?: AbortSignal;
}

/** Filters accepted by `listRooms`. */
export interface ListRoomsParams extends PaginationParams, ProjectSessionOptions {
  /** `deleted` lists the deleted rooms that can still be restored; the server default is `live`. */
  state?: RoomListState;
  /** Pro only: the `next_cursor` of the page before this one. */
  cursor?: string;
  /**
   * Pro only: ask for cursor pagination on the first page, so the answer carries
   * `next_cursor`. Later pages need only `cursor`.
   */
  cursorPagination?: boolean;
}

/** Options accepted by `previewRoomInvitation` and `acceptRoomInvitation`. */
export interface RoomInvitationOptions {
  /**
   * Dashboard session token of the signed-in invitee, sent as the bearer for
   * this call only. The invitation routes admit a signed-in user, never an API
   * key (which answers 403), so pass it unless the client itself was built
   * with that user's session token as `apiKey`.
   */
  sessionToken?: string;
}

/** Optional project and signed human session for text redaction. */
export interface TextRedactionOptions {
  projectId?: string;
  sessionToken?: string;
}

/** An explicit project selector for routes that accept X-Project-ID. */
export interface ProjectSelection {
  projectId?: string;
}

/** Project and signed-in session overrides for supported operations. */
export interface ProjectSessionOptions extends RoomInvitationOptions, ProjectSelection {}

/** Options accepted by `downloadRoomItem`. */
export interface DownloadRoomItemOptions extends ProjectSessionOptions {
  /**
   * Pro only: the room's `version` as last read, sent as `If-Match`. When the room
   * has moved on, the download throws `PreconditionFailedError`.
   */
  version?: number;
}

/** Options accepted by `ragRetrieveRankedFullTextDocuments`. */
export interface RankedDocumentOptions extends ProjectSelection {
  /** Refuse a collection that was replaced under the same name, sent as `X-Collection-ID`. */
  collectionId?: string;
}

/** Options accepted by `ragRankedFullTextDocumentsAvailability`, which needs a project. */
export interface RankedDocumentAvailabilityOptions extends RankedDocumentOptions {
  projectId: string;
}

/** A verified human session for Pro project invitations. */
export interface ProInvitationOptions extends ProjectSessionOptions {
  sessionToken: string;
}

/** Filters accepted by `listIntegrationDocuments`. */
export interface ListIntegrationDocumentsParams {
  /** Comma-separated MIME types to restrict the listing to. */
  mimeTypes?: string;
  /** Source-specific folder to list instead of the connection root. */
  folderId?: string;
  /** Upper bound on the number of documents returned. */
  limit?: number;
  /** Number of documents to skip before returning results. */
  offset?: number;
}

export interface BackendDateRange {
  startDate: string;
  endDate: string;
}
export interface BackendOAuthCallbackParams {
  code: string;
  state: string;
}
export interface BackendAuditParams {
  action?: string;
  limit?: number;
  offset?: number;
}
export interface BackendSandboxExtractParams {
  file: FileLike;
}
export interface PublicSandboxExtractParams {
  file?: FileLike;
  mode?: string;
  preset?: string;
  url?: string;
  sandboxToken?: string;
}

/** Underlying `openapi-fetch` client, typed over the Enterprise API schema. */
export type XbergRawClient = Client<paths>;

/**
 * High-level dual-target client. Construct with `new XbergClient({ baseUrl, apiKey })`.
 */
export class XbergClient {
  private readonly baseUrl: string;
  /**
   * Origin used by the Enterprise backend methods. Defaults to `baseUrl`.
   */
  public readonly controlPlaneBaseUrl: string;
  private readonly controlPlaneToken: string | undefined;
  private readonly headers: Record<string, string>;
  private readonly fetchImpl: typeof fetch;
  private readonly timeoutMs: number;
  private readonly retries: number;
  private readonly retryOn: readonly number[];
  private readonly retryNonIdempotent: boolean;
  private readonly retryBackoff: BackoffStrategy;
  private readonly sleep: (ms: number) => Promise<void>;
  private readonly jobCooldownUntil = { poll: 0, cancel: 0 };
  private readonly target?: Target;
  private probedTier: Target | undefined;
  /** In-flight `/healthz` probe, memoised so concurrent callers share one request (single-flight). */
  private tierProbe: Promise<Target> | undefined;
  /** Underlying `openapi-fetch` client — exposed for advanced use. */
  public readonly raw: XbergRawClient;

  public constructor(options: XbergClientOptions) {
    if (options.target !== undefined) {
      this.target = options.target;
    }
    this.baseUrl = resolveBaseUrl(options.baseUrl, options.target);
    this.controlPlaneBaseUrl = resolveControlPlaneBaseUrl(options.controlPlaneBaseUrl, this.baseUrl);
    this.controlPlaneToken = options.controlPlaneToken ?? options.apiKey;
    this.fetchImpl = options.fetch ?? fetch;
    this.timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
    this.retries = options.retries ?? 0;
    this.retryOn = options.retryOn ?? DEFAULT_RETRY_STATUSES;
    this.retryNonIdempotent = options.retryNonIdempotent ?? false;
    this.retryBackoff = options.retryBackoff ?? "exponential";
    this.sleep = options.sleep ?? defaultSleep;

    this.headers = {
      "User-Agent": USER_AGENT,
      ...options.headers,
    };
    if (options.apiKey !== undefined) {
      this.headers["Authorization"] = `Bearer ${options.apiKey}`;
    }

    this.raw = createOpenApiClient<paths>({
      baseUrl: this.baseUrl,
      headers: this.headers,
      fetch: this.fetchImpl,
    });
  }

  /** Enterprise backend `DELETE /auth/account`. */
  public async deleteAccount(): Promise<void> {
    return await this.backendRequest<void>("DELETE", `/auth/account`);
  }
  /** Enterprise backend `GET /auth/config`. */
  public async getAuthConfig(): Promise<BackendAuthConfigResponse> {
    return await this.backendRequest<BackendAuthConfigResponse>("GET", `/auth/config`, { backendPublic: true });
  }
  /** Enterprise backend `GET /auth/profile`. */
  public async getUserProfile(): Promise<BackendUserProfileResponse> {
    return await this.backendRequest<BackendUserProfileResponse>("GET", "/auth/profile");
  }
  /** Enterprise backend `PATCH /auth/profile`. */
  public async updateUserProfile(body: BackendUpdateUserProfileRequest): Promise<BackendUserProfileResponse> {
    return await this.backendRequest<BackendUserProfileResponse>("PATCH", "/auth/profile", { json: body });
  }
  /** Enterprise backend `POST /auth/login`. */
  public async backendLogin(body: BackendLoginRequest): Promise<BackendLoginResponse> {
    return await this.backendRequest<BackendLoginResponse>("POST", `/auth/login`, { json: body, backendPublic: true });
  }
  /** Bind a human session to a project, returning a replacement with the same expiry. */
  public async rebindSessionProject(
    body: BackendRebindProjectRequest,
    sessionToken: string,
  ): Promise<BackendRebindProjectResponse> {
    return this.backendRequest("POST", "/auth/session/project", {
      json: body,
      bearerToken: requiredSessionToken(sessionToken),
      omitProjectHeader: true,
      retryUncertainWrite: false,
    });
  }

  /** Enterprise backend `GET /healthz`. */
  public async healthz(): Promise<BackendHealthResponse> {
    return await this.backendRequest<BackendHealthResponse>("GET", `/healthz`, { backendPublic: true });
  }
  /** Enterprise backend `GET /readyz`. */
  public async readyz(): Promise<BackendReadinessResponse> {
    return await this.backendRequest<BackendReadinessResponse>("GET", `/readyz`, { backendPublic: true });
  }
  /** Enterprise backend `POST /v1/invitations/accept`. */
  public async acceptInvitation(body: BackendAcceptInvitationRequest): Promise<BackendMemberResponse> {
    return await this.backendRequest<BackendMemberResponse>("POST", `/v1/invitations/accept`, { json: body });
  }
  /** Enterprise backend `GET /v1/oauth/callback`. */
  public async oauthCallback(params: BackendOAuthCallbackParams): Promise<string> {
    const response = await this.requestWithRetry("GET", "/v1/oauth/callback", {
      controlPlane: true,
      backendPublic: true,
      acceptRedirect: true,
      params: { code: params.code, state: params.state },
    });
    const location = response.headers.get("location");
    await response.body?.cancel();
    if (response.status !== 303 || location === null || location.length === 0) {
      throw new XbergError("OAuth callback did not return a 303 Location", { status: response.status, body: null });
    }
    return location;
  }
  /** Enterprise backend `GET /v1/projects`. */
  public async backendListProjects(params: PaginationParams = {}): Promise<BackendListProjectsResponse> {
    return await this.backendRequest<BackendListProjectsResponse>("GET", `/v1/projects`, {
      params: { limit: params.limit, offset: params.offset },
    });
  }
  /** Enterprise backend `POST /v1/projects`. */
  public async backendCreateProject(body: BackendCreateProjectRequest): Promise<BackendProjectResponse> {
    return await this.backendRequest<BackendProjectResponse>("POST", `/v1/projects`, { json: body });
  }
  /** Enterprise backend `GET /v1/projects/{id}`. */
  public async getProject(projectId: string): Promise<BackendProjectResponse> {
    return await this.backendRequest<BackendProjectResponse>("GET", `/v1/projects/${encodePathSegment(projectId)}`);
  }
  /** Enterprise backend `DELETE /v1/projects/{id}`. */
  public async deleteProject(projectId: string, params: { erase?: boolean } = {}): Promise<void> {
    return await this.backendRequest<void>("DELETE", `/v1/projects/${encodePathSegment(projectId)}`, {
      params: { erase: params.erase === undefined ? undefined : String(params.erase) },
    });
  }
  /** Enterprise backend `PATCH /v1/projects/{id}`. */
  public async updateProject(projectId: string, body: BackendUpdateProjectRequest): Promise<BackendProjectResponse> {
    return await this.backendRequest<BackendProjectResponse>("PATCH", `/v1/projects/${encodePathSegment(projectId)}`, {
      json: body,
    });
  }
  /** Enterprise backend `GET /v1/projects/{id}/analytics`. */
  public async getAnalytics(projectId: string, params: BackendDateRange): Promise<BackendAnalyticsResponse> {
    return await this.backendRequest<BackendAnalyticsResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/analytics`,
      { params: { start_date: params.startDate, end_date: params.endDate } },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/api-keys`. */
  public async backendListApiKeys(
    projectId: string,
    params: PaginationParams = {},
  ): Promise<BackendListApiKeysResponse> {
    return await this.backendRequest<BackendListApiKeysResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/api-keys`,
      { params: { limit: params.limit, offset: params.offset } },
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/api-keys`. */
  public async backendCreateApiKey(
    projectId: string,
    body: BackendCreateApiKeyRequest,
  ): Promise<BackendCreateApiKeyResponse> {
    return await this.backendRequest<BackendCreateApiKeyResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/api-keys`,
      { json: body },
    );
  }
  /** Enterprise backend: issue an API key restricted to a custom project role. */
  public async backendCreateRoleBoundApiKey(
    projectId: string,
    body: BackendCreateRoleBoundApiKeyRequest,
  ): Promise<BackendCreateApiKeyResponse> {
    return await this.backendRequest<BackendCreateApiKeyResponse>(
      "POST",
      `${this.projectPath(projectId)}/api-keys/role-bound`,
      {
        json: body,
      },
    );
  }
  /** Enterprise backend `DELETE /v1/projects/{id}/api-keys/{key_id}`. */
  public async backendRevokeApiKey(projectId: string, apiKeyId: string): Promise<void> {
    return await this.backendRequest<void>(
      "DELETE",
      `/v1/projects/${encodePathSegment(projectId)}/api-keys/${encodePathSegment(apiKeyId)}`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/api-keys/{key_id}/regenerate`. */
  public async regenerateApiKey(projectId: string, apiKeyId: string): Promise<BackendCreateApiKeyResponse> {
    return await this.backendRequest<BackendCreateApiKeyResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/api-keys/${encodePathSegment(apiKeyId)}/regenerate`,
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/audit`. */
  public async listProjectAudit(
    projectId: string,
    params: BackendAuditParams = {},
  ): Promise<BackendListAuditEntriesResponse> {
    return await this.backendRequest<BackendListAuditEntriesResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/audit`,
      { params: { action: params.action, limit: params.limit, offset: params.offset } },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/integrations`. */
  public async backendListIntegrations(
    projectId: string,
    params: PaginationParams = {},
  ): Promise<BackendListIntegrationsResponse> {
    return await this.backendRequest<BackendListIntegrationsResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/integrations`,
      { params: { limit: params.limit, offset: params.offset } },
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/integrations`. */
  public async backendCreateIntegration(
    projectId: string,
    body: BackendCreateIntegrationRequest,
  ): Promise<BackendIntegrationResponse> {
    return await this.backendRequest<BackendIntegrationResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/integrations`,
      { json: body },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/integrations/{iid}`. */
  public async backendGetIntegration(projectId: string, integrationId: string): Promise<BackendIntegrationResponse> {
    return await this.backendRequest<BackendIntegrationResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/integrations/${encodePathSegment(integrationId)}`,
    );
  }
  /** Enterprise backend `DELETE /v1/projects/{id}/integrations/{iid}`. */
  public async backendDeleteIntegration(projectId: string, integrationId: string): Promise<void> {
    return await this.backendRequest<void>(
      "DELETE",
      `/v1/projects/${encodePathSegment(projectId)}/integrations/${encodePathSegment(integrationId)}`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/integrations/{iid}/connect`. */
  public async oauthConnect(projectId: string, integrationId: string): Promise<BackendBeginConnectResponse> {
    return await this.backendRequest<BackendBeginConnectResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/integrations/${encodePathSegment(integrationId)}/connect`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/integrations/{iid}/disconnect`. */
  public async backendDisconnectIntegration(projectId: string, integrationId: string): Promise<void> {
    return await this.backendRequest<void>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/integrations/${encodePathSegment(integrationId)}/disconnect`,
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/integrations/{iid}/documents`. */
  public async backendListIntegrationDocuments(
    projectId: string,
    integrationId: string,
    params: ListIntegrationDocumentsParams = {},
  ): Promise<BackendListDocumentsResponse> {
    return await this.backendRequest<BackendListDocumentsResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/integrations/${encodePathSegment(integrationId)}/documents`,
      {
        params: {
          mime_types: params.mimeTypes,
          folder_id: params.folderId,
          limit: params.limit,
          offset: params.offset,
        },
      },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/integrations/{iid}/documents/{doc_id}`. */
  public async backendFetchIntegrationDocument(
    projectId: string,
    integrationId: string,
    documentId: string,
  ): Promise<Uint8Array> {
    return await this.requestBytes(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/integrations/${encodePathSegment(integrationId)}/documents/${encodePathSegment(documentId)}`,
      { controlPlane: true },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/integrations/{iid}/sync`. */
  public async backendGetIntegrationSync(
    projectId: string,
    integrationId: string,
  ): Promise<BackendIntegrationSyncResponse> {
    return await this.backendRequest<BackendIntegrationSyncResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/integrations/${encodePathSegment(integrationId)}/sync`,
    );
  }
  /** Enterprise backend `PUT /v1/projects/{id}/integrations/{iid}/sync`. */
  public async backendSetIntegrationSync(
    projectId: string,
    integrationId: string,
    body: BackendSetIntegrationSyncRequest,
  ): Promise<void> {
    return await this.backendRequest<void>(
      "PUT",
      `/v1/projects/${encodePathSegment(projectId)}/integrations/${encodePathSegment(integrationId)}/sync`,
      { json: body },
    );
  }
  /** Pro only: create a single-use project invitation for a verified email. */
  public async proInviteUser(
    projectId: string,
    body: ProCreateInvitationRequest,
    options: ProInvitationOptions,
  ): Promise<ProCreateInvitationResponse> {
    await this.requireTier("pro", "proInviteUser");
    return this.requestJson("POST", `${this.projectPath(projectId)}/invitations`, {
      json: body,
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
      retryUncertainWrite: false,
    });
  }

  /** Pro only: revoke a pending project invitation. */
  public async proRevokeInvitation(
    projectId: string,
    invitationId: string,
    options: ProInvitationOptions,
  ): Promise<void> {
    await this.requireTier("pro", "proRevokeInvitation");
    return this.requestJson("DELETE", `${this.projectPath(projectId)}/invitations/${encodePathSegment(invitationId)}`, {
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
      retryUncertainWrite: false,
    });
  }

  /** Pro only: list a project's members with a signed human session (paginated). */
  public async proListMembers(
    projectId: string,
    options: ProInvitationOptions & PaginationParams,
  ): Promise<ProListMembersResponse> {
    await this.requireTier("pro", "proListMembers");
    return this.requestJson("GET", `${this.projectPath(projectId)}/members`, {
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
      params: { limit: options.limit, offset: options.offset },
    });
  }

  /**
   * Pro only: remove an ordinary teammate by exact membership ID (not user ID) with a signed owner session.
   * A teammate who still owns a room rejects with a {@link ConflictError}; transfer the rooms first.
   */
  public async proRemoveMember(projectId: string, membershipId: string, options: ProInvitationOptions): Promise<void> {
    await this.requireTier("pro", "proRemoveMember");
    return this.requestJson("DELETE", `${this.projectPath(projectId)}/members/${encodePathSegment(membershipId)}`, {
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
      retryUncertainWrite: false,
    });
  }

  /** Pro only: list a project's custom roles with a signed owner session (paginated). */
  public async proListProjectRoles(
    projectId: string,
    options: ProInvitationOptions & PaginationParams,
  ): Promise<ProListProjectRolesResponse> {
    await this.requireTier("pro", "proListProjectRoles");
    return this.requestJson("GET", `${this.projectPath(projectId)}/roles`, {
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
      params: { limit: options.limit, offset: options.offset },
    });
  }

  /**
   * Pro only: create a custom role with a signed owner session. The only permission a
   * role can grant is `data_room.read`. A name in use throws {@link ConflictError}.
   */
  public async proCreateProjectRole(
    projectId: string,
    body: ProCreateProjectRoleRequest,
    options: ProInvitationOptions,
  ): Promise<ProProjectRoleResponse> {
    await this.requireTier("pro", "proCreateProjectRole");
    return this.requestJson("POST", `${this.projectPath(projectId)}/roles`, {
      json: body,
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
      retryUncertainWrite: false,
    });
  }

  /**
   * Pro only: issue a read-only API key bound to a custom role, with a signed owner
   * session. The plaintext `key` is in this answer only.
   */
  public async proCreateRoleBoundApiKey(
    projectId: string,
    body: ProCreateRoleBoundApiKeyRequest,
    options: ProInvitationOptions,
  ): Promise<CreateApiKeyResponse> {
    await this.requireTier("pro", "proCreateRoleBoundApiKey");
    return this.requestJson("POST", `${this.projectPath(projectId)}/api-keys/role-bound`, {
      json: body,
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
      retryUncertainWrite: false,
    });
  }

  /** Pro only: list a project's pending invitations, without their tokens. */
  public async proListInvitations(
    projectId: string,
    options: ProInvitationOptions & PaginationParams,
  ): Promise<ProListInvitationsResponse> {
    await this.requireTier("pro", "proListInvitations");
    return this.requestJson("GET", `${this.projectPath(projectId)}/invitations`, {
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
      params: { limit: options.limit, offset: options.offset },
    });
  }

  /** Pro only: check whether the signed-in account can invite project teammates. */
  public async proGetInvitationCapabilities(
    projectId: string,
    options: ProInvitationOptions,
  ): Promise<ProInvitationCapabilitiesResponse> {
    await this.requireTier("pro", "proGetInvitationCapabilities");
    return this.requestJson("GET", `${this.projectPath(projectId)}/invitations/capabilities`, {
      headers: this.projectSelection(options),
      omitProjectHeader: options.projectId === undefined,
      bearerToken: requiredSessionToken(options.sessionToken),
    });
  }

  /** Pro only: join the project selected by the single-use token and the verified email on the session. */
  public async proAcceptInvitation(
    body: ProAcceptInvitationRequest,
    options: ProInvitationOptions,
  ): Promise<ProMemberResponse> {
    await this.requireTier("pro", "proAcceptInvitation");
    return this.requestJson("POST", "/v1/invitations/accept", {
      json: body,
      headers: this.projectSelection(options),
      bearerToken: requiredSessionToken(options.sessionToken),
      retryUncertainWrite: false,
      omitProjectHeader: options.projectId === undefined,
    });
  }

  /** Enterprise backend `GET /v1/projects/{id}/invitations`. */
  public async listInvitations(
    projectId: string,
    params: PaginationParams = {},
  ): Promise<BackendListInvitationsResponse> {
    return await this.backendRequest<BackendListInvitationsResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/invitations`,
      { params: { limit: params.limit, offset: params.offset } },
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/invitations`. */
  public async inviteUser(
    projectId: string,
    body: BackendCreateInvitationRequest,
  ): Promise<BackendCreateInvitationResponse> {
    return await this.backendRequest<BackendCreateInvitationResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/invitations`,
      { json: body },
    );
  }
  /** Enterprise backend `DELETE /v1/projects/{id}/invitations/{inv_id}`. */
  public async revokeInvitation(projectId: string, invitationId: string): Promise<void> {
    return await this.backendRequest<void>(
      "DELETE",
      `/v1/projects/${encodePathSegment(projectId)}/invitations/${encodePathSegment(invitationId)}`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/leave`. */
  public async leaveProject(projectId: string): Promise<void> {
    return await this.backendRequest<void>("POST", `/v1/projects/${encodePathSegment(projectId)}/leave`);
  }
  /** Enterprise backend `GET /v1/projects/{id}/members`. */
  public async listMembers(projectId: string, params: PaginationParams = {}): Promise<BackendListMembersResponse> {
    return await this.backendRequest<BackendListMembersResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/members`,
      { params: { limit: params.limit, offset: params.offset } },
    );
  }
  /** Enterprise backend `DELETE /v1/projects/{id}/members/{user_id}`. */
  public async removeMember(projectId: string, userId: string): Promise<void> {
    return await this.backendRequest<void>(
      "DELETE",
      `/v1/projects/${encodePathSegment(projectId)}/members/${encodePathSegment(userId)}`,
    );
  }
  /** Enterprise backend `PATCH /v1/projects/{id}/members/{user_id}`. */
  public async updateMemberRole(
    projectId: string,
    userId: string,
    body: BackendUpdateMemberRoleRequest,
  ): Promise<BackendMemberResponse> {
    return await this.backendRequest<BackendMemberResponse>(
      "PATCH",
      `/v1/projects/${encodePathSegment(projectId)}/members/${encodePathSegment(userId)}`,
      { json: body },
    );
  }
  /** Enterprise backend `PATCH /v1/projects/{id}/members/{user_id}/custom-role`. */
  public async assignProjectRole(
    projectId: string,
    userId: string,
    body: BackendAssignProjectRoleRequest,
  ): Promise<void> {
    return await this.backendRequest<void>(
      "PATCH",
      `/v1/projects/${encodePathSegment(projectId)}/members/${encodePathSegment(userId)}/custom-role`,
      {
        json: body,
      },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/rag-config`. */
  public async backendGetRagConfig(projectId: string): Promise<BackendRagConfigResponse> {
    return await this.backendRequest<BackendRagConfigResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/rag-config`,
    );
  }
  /** Enterprise backend `PUT /v1/projects/{id}/rag-config`. */
  public async backendSetRagConfig(
    projectId: string,
    body: BackendSetRagConfigRequest,
  ): Promise<BackendRagConfigResponse> {
    return await this.backendRequest<BackendRagConfigResponse>(
      "PUT",
      `/v1/projects/${encodePathSegment(projectId)}/rag-config`,
      { json: body },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/roles`. */
  public async listProjectRoles(
    projectId: string,
    params: PaginationParams = {},
  ): Promise<BackendListProjectRolesResponse> {
    return await this.backendRequest<BackendListProjectRolesResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/roles`,
      {
        params: { limit: params.limit, offset: params.offset },
      },
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/roles`. */
  public async createProjectRole(
    projectId: string,
    body: BackendCreateProjectRoleRequest,
  ): Promise<BackendProjectRoleResponse> {
    return await this.backendRequest<BackendProjectRoleResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/roles`,
      { json: body },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/roles/{role_id}`. */
  public async getProjectRole(projectId: string, roleId: string): Promise<BackendProjectRoleResponse> {
    return await this.backendRequest<BackendProjectRoleResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/roles/${encodePathSegment(roleId)}`,
    );
  }
  /** Enterprise backend `PATCH /v1/projects/{id}/roles/{role_id}`. */
  public async updateProjectRole(
    projectId: string,
    roleId: string,
    body: BackendUpdateProjectRoleRequest,
  ): Promise<BackendProjectRoleResponse> {
    return await this.backendRequest<BackendProjectRoleResponse>(
      "PATCH",
      `/v1/projects/${encodePathSegment(projectId)}/roles/${encodePathSegment(roleId)}`,
      {
        json: body,
      },
    );
  }
  /** Enterprise backend `DELETE /v1/projects/{id}/roles/{role_id}`. */
  public async deleteProjectRole(projectId: string, roleId: string): Promise<void> {
    return await this.backendRequest<void>(
      "DELETE",
      `/v1/projects/${encodePathSegment(projectId)}/roles/${encodePathSegment(roleId)}`,
    );
  }
  /** Enterprise backend `GET /v1/projects/{project_id}/saml/domains`. */
  public async listSamlDomains(projectId: string): Promise<BackendSamlDomainResponse[]> {
    return await this.backendRequest<BackendSamlDomainResponse[]>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/saml/domains`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{project_id}/saml/domains`. */
  public async createSamlDomain(projectId: string, body: BackendSamlDomainRequest): Promise<BackendSamlDomainResponse> {
    return await this.backendRequest<BackendSamlDomainResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/saml/domains`,
      { json: body },
    );
  }
  /** Enterprise backend `POST /v1/projects/{project_id}/saml/domains/{domain}/verify`. */
  public async verifySamlDomain(projectId: string, domain: string): Promise<void> {
    return await this.backendRequest<void>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/saml/domains/${encodePathSegment(domain)}/verify`,
    );
  }
  /** Enterprise backend `GET /v1/projects/{project_id}/saml/providers`. */
  public async listSamlProviders(projectId: string): Promise<BackendSamlProviderResponse[]> {
    return await this.backendRequest<BackendSamlProviderResponse[]>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/saml/providers`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{project_id}/saml/providers`. */
  public async createSamlProvider(
    projectId: string,
    body: BackendSamlProviderRequest,
  ): Promise<BackendSamlProviderResponse> {
    return await this.backendRequest<BackendSamlProviderResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/saml/providers`,
      {
        json: body,
      },
    );
  }
  /** Enterprise backend `PUT /v1/projects/{project_id}/saml/providers/{provider_id}`. */
  public async updateSamlProvider(
    projectId: string,
    providerId: string,
    body: BackendSamlProviderRequest,
  ): Promise<BackendSamlProviderResponse> {
    return await this.backendRequest<BackendSamlProviderResponse>("PUT", this.samlProviderPath(projectId, providerId), {
      json: body,
    });
  }
  /** Enterprise backend: replace a SAML provider's attribute mapping. */
  public async updateSamlAttributeMapping(
    projectId: string,
    providerId: string,
    body: BackendSamlAttributeMapping,
  ): Promise<BackendSamlProviderResponse> {
    return await this.backendRequest<BackendSamlProviderResponse>(
      "PATCH",
      `${this.samlProviderPath(projectId, providerId)}/attribute-mapping`,
      { json: body },
    );
  }
  /** Enterprise backend: start a SAML test and return its browser redirect. */
  public async startSamlConnectionTest(
    projectId: string,
    providerId: string,
  ): Promise<BackendSamlConnectionTestStarted> {
    return await this.backendRequest<BackendSamlConnectionTestStarted>(
      "POST",
      `${this.samlProviderPath(projectId, providerId)}/test`,
    );
  }
  /** Enterprise backend: check the status of a SAML connection test. */
  public async getSamlConnectionTestStatus(
    projectId: string,
    providerId: string,
    testId: string,
  ): Promise<BackendSamlConnectionTestStatus> {
    return await this.backendRequest<BackendSamlConnectionTestStatus>(
      "GET",
      `${this.samlProviderPath(projectId, providerId)}/test/${encodePathSegment(testId)}`,
    );
  }
  /** Enterprise backend `DELETE /v1/projects/{project_id}/saml/providers/{provider_id}`. */
  public async deleteSamlProvider(projectId: string, providerId: string): Promise<void> {
    return await this.backendRequest<void>("DELETE", this.samlProviderPath(projectId, providerId));
  }
  /** Enterprise backend `POST /v1/projects/{id}/sandbox/extract`. */
  public async sandboxExtract(
    projectId: string,
    params: BackendSandboxExtractParams,
  ): Promise<BackendSandboxExtractResponse> {
    return await this.backendRequest<BackendSandboxExtractResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/sandbox/extract`,
      { body: sandboxForm(params) },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/scim/connections`. */
  public async listScimConnections(projectId: string): Promise<BackendListScimConnectionsResponse> {
    return await this.backendRequest<BackendListScimConnectionsResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/scim/connections`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/scim/connections`. */
  public async createScimConnection(
    projectId: string,
    body: BackendCreateScimConnectionRequest,
  ): Promise<BackendCreateScimConnectionResponse> {
    return await this.backendRequest<BackendCreateScimConnectionResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/scim/connections`,
      {
        json: body,
      },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/scim/connections/{connection_id}/groups`. */
  public async listScimAdminGroups(
    projectId: string,
    connectionId: string,
  ): Promise<BackendListScimAdminGroupsResponse> {
    return await this.backendRequest<BackendListScimAdminGroupsResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/scim/connections/${encodePathSegment(connectionId)}/groups`,
    );
  }
  /** Enterprise backend `PUT /v1/projects/{id}/scim/connections/{connection_id}/groups/{group_id}/roles`. */
  public async replaceScimGroupRoles(
    projectId: string,
    connectionId: string,
    groupId: string,
    body: BackendReplaceScimGroupRolesRequest,
  ): Promise<void> {
    return await this.backendRequest<void>(
      "PUT",
      `/v1/projects/${encodePathSegment(projectId)}/scim/connections/${encodePathSegment(connectionId)}/groups/${encodePathSegment(groupId)}/roles`,
      {
        json: body,
      },
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/scim/connections/{connection_id}/rotate`. */
  public async rotateScimConnectionSecret(
    projectId: string,
    connectionId: string,
  ): Promise<BackendCreateScimConnectionResponse> {
    return await this.backendRequest<BackendCreateScimConnectionResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/scim/connections/${encodePathSegment(connectionId)}/rotate`,
    );
  }
  /** Enterprise backend: revoke a SCIM connection. */
  public async revokeScimConnection(projectId: string, connectionId: string): Promise<BackendScimConnectionResponse> {
    return await this.backendRequest<BackendScimConnectionResponse>(
      "POST",
      `${this.projectPath(projectId)}/scim/connections/${encodePathSegment(connectionId)}/revoke`,
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/usage`. */
  public async getUsage(projectId: string, params: BackendDateRange): Promise<BackendUsageResponse> {
    return await this.backendRequest<BackendUsageResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/usage`,
      { params: { start_date: params.startDate, end_date: params.endDate } },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/webhooks`. */
  public async listWebhooks(projectId: string, params: PaginationParams = {}): Promise<BackendListWebhooksResponse> {
    return await this.backendRequest<BackendListWebhooksResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/webhooks`,
      { params: { limit: params.limit, offset: params.offset } },
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/webhooks`. */
  public async createWebhook(projectId: string, body: BackendCreateWebhookRequest): Promise<BackendWebhookResponse> {
    return await this.backendRequest<BackendWebhookResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/webhooks`,
      { json: body },
    );
  }
  /** Enterprise backend `DELETE /v1/projects/{id}/webhooks/{wh_id}`. */
  public async deleteWebhook(projectId: string, webhookId: string): Promise<void> {
    return await this.backendRequest<void>(
      "DELETE",
      `/v1/projects/${encodePathSegment(projectId)}/webhooks/${encodePathSegment(webhookId)}`,
    );
  }
  /** Enterprise backend `PATCH /v1/projects/{id}/webhooks/{wh_id}`. */
  public async updateWebhook(
    projectId: string,
    webhookId: string,
    body: BackendUpdateWebhookRequest,
  ): Promise<BackendWebhookResponse> {
    return await this.backendRequest<BackendWebhookResponse>(
      "PATCH",
      `/v1/projects/${encodePathSegment(projectId)}/webhooks/${encodePathSegment(webhookId)}`,
      { json: body },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/webhooks/{wh_id}/deliveries`. */
  public async listWebhookDeliveries(
    projectId: string,
    webhookId: string,
    params: PaginationParams = {},
  ): Promise<BackendListWebhookDeliveriesResponse> {
    return await this.backendRequest<BackendListWebhookDeliveriesResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/webhooks/${encodePathSegment(webhookId)}/deliveries`,
      { params: { limit: params.limit, offset: params.offset } },
    );
  }
  /** Enterprise backend `GET /v1/projects/{id}/webhooks/{wh_id}/deliveries/{delivery_id}`. */
  public async getWebhookDelivery(
    projectId: string,
    webhookId: string,
    deliveryId: string,
  ): Promise<BackendWebhookDeliveryDetailResponse> {
    return await this.backendRequest<BackendWebhookDeliveryDetailResponse>(
      "GET",
      `/v1/projects/${encodePathSegment(projectId)}/webhooks/${encodePathSegment(webhookId)}/deliveries/${encodePathSegment(deliveryId)}`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/webhooks/{wh_id}/deliveries/{delivery_id}/retry`. */
  public async retryWebhookDelivery(
    projectId: string,
    webhookId: string,
    deliveryId: string,
  ): Promise<BackendRetryWebhookDeliveryResponse> {
    return await this.backendRequest<BackendRetryWebhookDeliveryResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/webhooks/${encodePathSegment(webhookId)}/deliveries/${encodePathSegment(deliveryId)}/retry`,
    );
  }
  /** Enterprise backend `POST /v1/projects/{id}/webhooks/{wh_id}/test`. */
  public async testWebhook(projectId: string, webhookId: string): Promise<BackendWebhookTestResponse> {
    return await this.backendRequest<BackendWebhookTestResponse>(
      "POST",
      `/v1/projects/${encodePathSegment(projectId)}/webhooks/${encodePathSegment(webhookId)}/test`,
    );
  }
  /** Enterprise backend `POST /v1/sandbox/public/extract`. */
  public async publicSandboxExtract(params: PublicSandboxExtractParams): Promise<BackendSandboxExtractResponse> {
    return await this.backendRequest<BackendSandboxExtractResponse>("POST", `/v1/sandbox/public/extract`, {
      body: sandboxForm(params),
      ...(params.sandboxToken !== undefined ? { sandboxToken: params.sandboxToken } : {}),
      backendPublic: true,
    });
  }

  // -- Shared surface (Enterprise + Pro) ---------------------------------

  /**
   * Submit a single document for extraction. Returns the initial {@link Job}
   * record (still pending — call `waitForJob` to await completion).
   */
  public async extract(params: ExtractParams): Promise<Job> {
    const jobs = await this.extractBatch({
      files: [params.file],
      ...(params.projectId !== undefined ? { projectId: params.projectId } : {}),
      ...(params.documentId !== undefined ? { documentIds: [params.documentId] } : {}),
      ...(params.options !== undefined ? { options: params.options } : {}),
      ...(params.webhook !== undefined ? { webhook: params.webhook } : {}),
      ...(params.config !== undefined ? { configs: [params.config] } : {}),
    });
    const first = jobs[0];
    if (first === undefined) {
      throw new XbergError("Server did not return any job IDs", { status: 500, body: { jobs } });
    }
    return first;
  }

  /**
   * Submit multiple documents in a single multipart request. Returns one
   * {@link Job} per file, in the same order.
   */
  public async extractBatch(params: ExtractBatchParams): Promise<Job[]> {
    if (params.files.length === 0) {
      throw new XbergError("extractBatch called with no files", { status: 400, body: null });
    }

    const filenames = params.files.map(describeFile);
    const documentIds = prepareDocumentLineage(filenames, params.documentIds);
    if (documentIds.size > 0) await this.requireTier("enterprise", "extract document lineage");
    if (params.projectId !== undefined) await this.requireTier("pro", "projectId");
    const projectHeader = this.projectHeaderName();
    const form = new FormData();
    // ~keep The Enterprise parser captures lineage when reading each file part.
    for (const [filename, documentId] of documentIds) form.append(`document_id-${filename}`, documentId);
    const parts = params.files.map(toBlob);
    for (const { blob, filename } of parts) {
      form.append("file", blob, filename);
    }
    if (params.options !== undefined) {
      form.append("options", JSON.stringify(params.options));
    }
    if (params.webhook !== undefined) {
      form.append("webhook", JSON.stringify(params.webhook));
    }
    appendPerFileConfigs(form, filenames, params.configs);

    const body = await this.requestJson<ExtractResponse>("POST", "/v1/extract", {
      body: form,
      ...(params.projectId !== undefined ? { headers: { [projectHeader]: params.projectId } } : {}),
    });
    return pendingJobs(parts, body);
  }

  /**
   * Submit one retryable inline batch to Pro's `POST /v1/extract/keyed`.
   *
   * Sends every file in a single multipart request with `idempotencyKey` as the
   * `Idempotency-Key` header. Webhooks and document lineage are not accepted on
   * this route. Returns one {@link Job} per file, in the same order.
   */
  public async extractKeyed(params: ExtractKeyedParams): Promise<Job[]> {
    if (params.idempotencyKey.trim().length === 0) {
      throw new ValidationError("extractKeyed requires a non-blank idempotencyKey", { status: 0, body: null });
    }
    if (params.files.length === 0) {
      throw new XbergError("extractKeyed called with no files", { status: 400, body: null });
    }
    const filenames = params.files.map(describeFile);
    await this.requireTier("pro", "extractKeyed");
    const form = new FormData();
    const parts = params.files.map(toBlob);
    for (const { blob, filename } of parts) {
      form.append("file", blob, filename);
    }
    if (params.options !== undefined) {
      form.append("options", JSON.stringify(params.options));
    }
    appendPerFileConfigs(form, filenames, params.configs);

    const headers: Record<string, string> = { "Idempotency-Key": params.idempotencyKey };
    if (params.projectId !== undefined) headers[this.projectHeaderName()] = params.projectId;
    const body = await this.requestJson<ExtractResponse>("POST", KEYED_EXTRACT_PATH, { body: form, headers });
    return pendingJobs(parts, body);
  }

  /** Fetch a tagged extraction or crawl job record (`GET /v1/jobs/{id}`). */
  public async getJob(jobId: string, scope: JobScopeParams = {}): Promise<GetJobResponse> {
    return this.readJob(jobId, await this.jobScope(scope));
  }

  /**
   * Fetch a job's stored result document (`GET /v1/jobs/{id}/result`).
   *
   * Declared by both tiers with an identical `JobResult` envelope; the
   * extracted documents live in `results`. Distinct from {@link getJob}, which
   * returns the job's metadata record.
   */
  public async getJobResult(jobId: string, scope: JobScopeParams = {}): Promise<JobResult> {
    return await this.requestJson<JobResult>("GET", `${JOBS_PATH}/${encodePathSegment(jobId)}/result`, {
      params: await this.jobScope(scope),
    });
  }

  /** List jobs (paginated) via `GET /v1/jobs`. */
  public async listJobs(params: ListJobsParams = {}): Promise<ListJobsResponse> {
    return await this.requestJson<ListJobsResponse>("GET", JOBS_PATH, {
      params: { ...(await this.jobScope(params)), limit: params.limit, offset: params.offset },
    });
  }

  /**
   * Cancel a job (`DELETE /v1/jobs/{id}`). Idempotent: both a successful
   * cancellation and a job that already reached a terminal status answer
   * `204`. A rate-limited cancel retries only after the server's `Retry-After`, within
   * `options.timeoutMs` (default: the client's request timeout).
   */
  public async cancelJob(jobId: string, options: CancelJobOptions = {}): Promise<void> {
    const wait = this.jobWait(options.timeoutMs ?? this.timeoutMs, options.signal);
    await this.requestJson("DELETE", `${JOBS_PATH}/${encodePathSegment(jobId)}`, {
      params: await this.jobScope(options, wait),
      wait,
    });
  }

  /** Register a document. Pass the original signed session when submitting a reserved attempt. */
  public async registerExtractionDocument(
    body: RegisteredDocumentRequest,
    scope: RegisteredExtractionOptions = {},
  ): Promise<DocumentSubmission> {
    const { projectId, registrationAttemptId, sessionToken } = scope;
    if (registrationAttemptId === undefined && sessionToken === undefined) {
      await this.requireTier("pro", "registerExtractionDocument");
      return this.requestJson("POST", REGISTERED_EXTRACTION_PATH, {
        json: body,
        registrationAttemptId: null,
        ...(projectId === undefined ? {} : { headers: { [this.projectHeaderName()]: projectId } }),
      });
    }
    if (!registrationAttemptId?.trim() || !sessionToken?.trim()) {
      throw new ValidationError("registrationAttemptId and sessionToken are required for an attempt", {
        status: 0,
        body: null,
      });
    }
    this.checkTier(this.target ?? this.probedTier, "pro", "registerExtractionDocument");
    return this.requestJson("POST", REGISTERED_EXTRACTION_PATH, {
      json: body,
      headers: this.explicitProjectHeaders(projectId),
      registrationAttemptId: requiredAttemptId(registrationAttemptId),
      bearerToken: requiredSessionToken(sessionToken),
      omitProjectHeader: projectId === undefined,
      retryOnlyRateLimit: true,
    });
  }

  /** Reserve a Pro upload attempt with a signed human session. */
  public async reserveRegisteredExtractionAttempt(
    sessionToken: string,
    projectId?: string,
  ): Promise<RegistrationAttemptResponse> {
    this.checkTier(this.target ?? this.probedTier, "pro", "reserveRegisteredExtractionAttempt");
    const receipt = await this.requestJson<RegistrationAttemptResponse>(
      "POST",
      `${REGISTERED_EXTRACTION_PATH}/attempts`,
      {
        headers: this.explicitProjectHeaders(projectId),
        registrationAttemptId: null,
        bearerToken: requiredSessionToken(sessionToken),
        omitProjectHeader: projectId === undefined,
        retryOnlyRateLimit: true,
      },
    );
    return checkedRegistrationReceipt(receipt);
  }

  /** Read a Pro upload receipt. A pending receipt or a 404 leaves the upload outcome unconfirmed. */
  public async getRegisteredExtractionAttempt(
    attemptId: string,
    sessionToken: string,
    projectId?: string,
  ): Promise<RegistrationAttemptResponse> {
    this.checkTier(this.target ?? this.probedTier, "pro", "getRegisteredExtractionAttempt");
    const expectedId = requiredAttemptId(attemptId);
    const path = `${REGISTERED_EXTRACTION_PATH}/attempts/${expectedId}`;
    const receipt = await this.requestJson<RegistrationAttemptResponse>("GET", path, {
      headers: this.explicitProjectHeaders(projectId),
      registrationAttemptId: null,
      bearerToken: requiredSessionToken(sessionToken),
      omitProjectHeader: projectId === undefined,
    });
    return checkedRegistrationReceipt(receipt, expectedId);
  }

  /**
   * Poll {@link getJob} until the job reaches a terminal status. Throws
   * {@link TimeoutError} if the wait exceeds `timeoutMs`. Throws
   * {@link XbergError} if the terminal status is `failed` or `cancelled`.
   */
  public async waitForJob(jobId: string, options: WaitOptions = {}): Promise<Job> {
    const timeoutMs = options.timeoutMs ?? DEFAULT_WAIT_TIMEOUT_MS;
    const initialInterval = options.pollIntervalMs ?? DEFAULT_POLL_INTERVAL_MS;
    const backoff = options.backoff ?? "exponential";
    const wait = this.jobWait(timeoutMs, options.signal);
    const params = await this.jobScope(options, wait);
    let interval = initialInterval;

    for (;;) {
      const job = extractionJob(await this.readJob(jobId, params, wait));
      if (TERMINAL_JOB_STATUSES.includes(job.status)) return successfulJob(job);

      await this.sleepForJobWait(wait, interval);
      if (backoff === "exponential") interval = nextBackoffInterval(interval, backoff);
    }
  }

  /**
   * Wait for many jobs, checking at most 100 outstanding IDs per status request. Throws
   * {@link TimeoutError} if the wait exceeds `timeoutMs`. A job ending in `failed` or `cancelled`
   * causes the wait to reject with {@link XbergError}.
   */
  public async waitForJobs(jobIds: readonly string[], options: WaitOptions = {}): Promise<Job[]> {
    if (jobIds.length === 0) return [];
    const wait = this.jobWait(options.timeoutMs ?? DEFAULT_WAIT_TIMEOUT_MS, options.signal);
    const ids = jobIds.map((id) => canonicalJobId(id));
    const pending = new Set(ids);
    const results = new Map<string, Job>();
    const backoff = options.backoff ?? "exponential";
    let interval = options.pollIntervalMs ?? DEFAULT_POLL_INTERVAL_MS;
    const params = await this.jobScope(options, wait);
    let legacy = false;
    while (pending.size > 0) {
      if (!legacy) {
        try {
          await this.pollJobBatches(pending, results, params.project_id, params, wait);
        } catch (error) {
          if (!(error instanceof UnsupportedJobStatusRoute)) throw error;
          legacy = true;
        }
      }
      if (legacy) await this.pollLegacyJobs(pending, results, params, wait);
      if (pending.size > 0) {
        await this.sleepForJobWait(wait, legacy ? Math.max(interval, LEGACY_POLL_SPACING_MS) : interval);
        interval = nextBackoffInterval(interval, backoff);
      }
    }
    return ids.map((id) => {
      const job = results.get(id);
      if (job === undefined) throw new Error(`Missing wait result for job ${id}`);
      return job;
    });
  }

  /** Convenience: extract one file and await its result. */
  public async extractAndWait(params: ExtractAndWaitParams): Promise<Job> {
    const extractParams: ExtractParams = {
      file: params.file,
      ...(params.projectId !== undefined ? { projectId: params.projectId } : {}),
      ...(params.documentId !== undefined ? { documentId: params.documentId } : {}),
      ...(params.options !== undefined ? { options: params.options } : {}),
      ...(params.webhook !== undefined ? { webhook: params.webhook } : {}),
      ...(params.config !== undefined ? { config: params.config } : {}),
    };
    const { id } = await this.extract(extractParams);
    const waitOptions: WaitOptions = {
      ...(params.projectId !== undefined ? { projectId: params.projectId } : {}),
      ...(params.timeoutMs !== undefined ? { timeoutMs: params.timeoutMs } : {}),
      ...(params.pollIntervalMs !== undefined ? { pollIntervalMs: params.pollIntervalMs } : {}),
      ...(params.backoff !== undefined ? { backoff: params.backoff } : {}),
      ...(params.signal !== undefined ? { signal: params.signal } : {}),
    };
    return this.waitForJob(id, waitOptions);
  }

  /** Fetch audit-log entries via `GET /v1/audit`. */
  public async audit(params: AuditParams = {}): Promise<ListAuditEntriesResponse> {
    return await this.requestJson<ListAuditEntriesResponse>("GET", "/v1/audit", {
      params: { action: params.action, limit: params.limit, offset: params.offset },
    });
  }

  // -- Shared preset catalogue -------------------------------------------

  /** List models available for preset suggestions. */
  public async listPresetSuggestionModels(options: ProjectSessionOptions = {}): Promise<SuggestionModelsResponse> {
    return this.requestJson("GET", "/v1/preset-suggestions", {
      ...this.projectSession(options),
    });
  }

  /** Read a saved preset's revision and fingerprint for a suggestion. */
  public async getSavedPresetSuggestionBaseline(
    presetId: string,
    options: ProjectSessionOptions = {},
  ): Promise<SavedSuggestionBaselineResponse> {
    return this.requestJson("GET", `/v1/preset-suggestions/saved-presets/${encodePathSegment(presetId)}`, {
      ...this.projectSession(options),
    });
  }

  /** Generate a validated preset draft from completed job samples. */
  public async suggestPreset(
    body: PresetSuggestionRequest,
    options: ProjectSessionOptions = {},
  ): Promise<PresetSuggestionDraftResponse> {
    return this.requestJson("POST", "/v1/preset-suggestions", {
      json: body,
      ...this.projectSession(options),
    });
  }

  /** List the read-only curated presets (`GET /v1/presets`). */
  public async presets(): Promise<PresetSummary[]> {
    return await this.requestJson<PresetSummary[]>("GET", "/v1/presets");
  }

  /** Fetch one curated preset in full (`GET /v1/presets/{id}`). */
  public async getPreset(presetId: string): Promise<PresetDetail> {
    return await this.requestJson<PresetDetail>("GET", `/v1/presets/${encodePathSegment(presetId)}`);
  }

  /**
   * Download a preset's bundled sample file
   * (`GET /v1/presets/{id}/sample/{name}`). The response is raw bytes, not
   * JSON.
   */
  public async getPresetSample(presetId: string, name: string): Promise<Uint8Array> {
    const path = `/v1/presets/${encodePathSegment(presetId)}/sample/${encodePathSegment(name)}`;
    return await this.requestBytes("GET", path);
  }

  // -- Shared RAG surface ------------------------------------------------
  //
  // Every method here takes an optional `projectId`, Pro only, that selects a
  // project other than the credential's default for that one call.

  /** List RAG collections (`GET /v1/rag/collections`). */
  public async listRagCollections(options: ProjectSelection = {}): Promise<unknown> {
    return await this.ragRequest("GET", "/v1/rag/collections", options);
  }

  /** Create a RAG collection (`POST /v1/rag/collections`). */
  public async createRagCollection(body: Record<string, unknown>, options: ProjectSelection = {}): Promise<unknown> {
    return await this.ragRequest("POST", "/v1/rag/collections", options, body);
  }

  /** Fetch a RAG collection (`GET /v1/rag/collections/{name}`). */
  public async getRagCollection(name: string, options: ProjectSelection = {}): Promise<unknown> {
    return await this.ragRequest("GET", `/v1/rag/collections/${encodePathSegment(name)}`, options);
  }

  /** Delete a RAG collection (`DELETE /v1/rag/collections/{name}`). The spec documents a 204 with no content. */
  public async deleteRagCollection(name: string, options: ProjectSelection = {}): Promise<void> {
    await this.ragRequest("DELETE", `/v1/rag/collections/${encodePathSegment(name)}`, options);
  }

  /** List the documents in a RAG collection, using the returned cursor for the next page. */
  public async listRagDocuments(name: string, params: ListRagDocumentsParams = {}): Promise<ListRagDocumentsResponse> {
    const { limit, cursor, projectId } = params;
    if (projectId !== undefined) await this.requireTier("pro", "projectId");
    return await this.requestJson<ListRagDocumentsResponse>(
      "GET",
      `/v1/rag/collections/${encodePathSegment(name)}/documents`,
      {
        params: { limit, cursor },
        ...(projectId !== undefined ? { headers: { [this.projectHeaderName()]: projectId } } : {}),
      },
    );
  }

  /** Add documents to a RAG collection (`POST /v1/rag/collections/{name}/documents`). */
  public async addRagDocuments(
    name: string,
    body: Record<string, unknown>,
    options: ProjectSelection = {},
  ): Promise<unknown> {
    return await this.ragRequest("POST", `/v1/rag/collections/${encodePathSegment(name)}/documents`, options, body);
  }

  /**
   * Delete documents from a RAG collection, by ID list or metadata filter
   * (`DELETE /v1/rag/collections/{name}/documents`). Unlike
   * {@link deleteRagCollection}, this answers `200` with a body reporting how
   * many documents were removed.
   */
  public async deleteRagDocuments(
    name: string,
    body: Record<string, unknown>,
    options: ProjectSelection = {},
  ): Promise<unknown> {
    return await this.ragRequest("DELETE", `/v1/rag/collections/${encodePathSegment(name)}/documents`, options, body);
  }

  /** Reindex a RAG document (`POST /v1/rag/collections/{name}/documents/{id}/reindex`). */
  public async reindexRagDocument(
    name: string,
    documentId: string,
    body?: Record<string, unknown>,
    options: ProjectSelection = {},
  ): Promise<unknown> {
    const path = `/v1/rag/collections/${encodePathSegment(name)}/documents/${encodePathSegment(documentId)}/reindex`;
    return await this.ragRequest("POST", path, options, body);
  }

  /** Check whether ranked full-text retrieval is available for a collection. */
  public async ragRankedFullTextAvailability(
    name: string,
    options: ProjectSelection = {},
  ): Promise<RankedAvailability> {
    return await this.ragRequest(
      "GET",
      `/v1/rag/collections/${encodePathSegment(name)}/ranked-full-text-availability`,
      options,
    );
  }

  /** Search a collection using ranked full-text retrieval. */
  public async ragRetrieveRankedFullText(
    name: string,
    body: RankedRequest,
    options: ProjectSelection = {},
  ): Promise<RetrieveResponse> {
    return await this.ragRequest(
      "POST",
      `/v1/rag/collections/${encodePathSegment(name)}/retrieve-ranked-full-text`,
      options,
      body,
    );
  }

  /**
   * Pro only: check whether ranked whole-document search is available for a collection.
   * Needs a signed human session as the client's credential, and a project.
   */
  public async ragRankedFullTextDocumentsAvailability(
    name: string,
    options: RankedDocumentAvailabilityOptions,
  ): Promise<RankedAvailability> {
    await this.requireTier("pro", "ragRankedFullTextDocumentsAvailability");
    return this.requestJson(
      "GET",
      `/v1/rag/collections/${encodePathSegment(name)}/ranked-full-text-documents-availability`,
      { headers: { ...this.explicitProjectHeaders(options.projectId ?? ""), ...collectionSelection(options) } },
    );
  }

  /** Pro only: search a collection by ranked full text, ranking whole documents rather than chunks. */
  public async ragRetrieveRankedFullTextDocuments(
    name: string,
    body: RankedDocumentRequest,
    options: RankedDocumentOptions = {},
  ): Promise<RankedDocumentResponse> {
    await this.requireTier("pro", "ragRetrieveRankedFullTextDocuments");
    return this.requestJson(
      "POST",
      `/v1/rag/collections/${encodePathSegment(name)}/retrieve-ranked-full-text-documents`,
      { json: body, headers: { ...this.projectSelection(options), ...collectionSelection(options) } },
    );
  }

  /** Retrieve chunks from a RAG collection (`POST /v1/rag/collections/{name}/retrieve`). */
  public async ragRetrieve(
    name: string,
    body: Record<string, unknown>,
    options: ProjectSelection = {},
  ): Promise<unknown> {
    return await this.ragRequest("POST", `/v1/rag/collections/${encodePathSegment(name)}/retrieve`, options, body);
  }

  /** Kick off an embedding migration (`POST /v1/rag/collections/{name}/migrate-embeddings`). */
  public async migrateRagEmbeddings(
    name: string,
    body: Record<string, unknown>,
    options: ProjectSelection = {},
  ): Promise<unknown> {
    return await this.ragRequest(
      "POST",
      `/v1/rag/collections/${encodePathSegment(name)}/migrate-embeddings`,
      options,
      body,
    );
  }

  /** Poll an embedding-migration job (`GET .../migrate-embeddings/{jobId}`). */
  public async getRagMigrationJob(name: string, jobId: string, options: ProjectSelection = {}): Promise<unknown> {
    const path = `/v1/rag/collections/${encodePathSegment(name)}/migrate-embeddings/${encodePathSegment(jobId)}`;
    return await this.ragRequest("GET", path, options);
  }

  /**
   * Submit text to a lexical collection.
   *
   * (`POST /v1/rag/lexical-collections/{collectionId}/documents`) and return the job to poll.
   * `job_id` is a caller-chosen ULID, so resubmitting the same ID and text is safe.
   * Pro 0.9.0 serves this route when lexical intake is configured.
   */
  public async createRagLexicalDocument(
    collectionId: string,
    body: LexicalDocumentSubmission,
    options: ProjectSelection = {},
  ): Promise<CreateDocumentAsyncResponse> {
    const submission = { ...body };
    if (options.projectId !== undefined) await this.requireTier("pro", "projectId");
    return await this.requestJson<CreateDocumentAsyncResponse>(
      "POST",
      `${LEXICAL_COLLECTIONS_PATH}${encodePathSegment(collectionId)}/documents`,
      { json: submission, headers: this.projectSelection(options) },
    );
  }

  /**
   * Poll a lexical intake job, served by Pro 0.9.0 when lexical intake is configured.
   *
   * Only the credential that submitted it can poll it (`GET /v1/rag/lexical-jobs/{jobId}`).
   */
  public async getRagLexicalJob(jobId: string, options: ProjectSelection = {}): Promise<RagJobStatusResponse> {
    if (options.projectId !== undefined) await this.requireTier("pro", "projectId");
    return await this.requestJson<RagJobStatusResponse>("GET", `/v1/rag/lexical-jobs/${encodePathSegment(jobId)}`, {
      headers: this.projectSelection(options),
    });
  }

  /** Fetch a RAG job's status (`GET /v1/rag/jobs/{jobId}`). */
  public async getRagJob(jobId: string, options: ProjectSelection = {}): Promise<unknown> {
    return await this.ragRequest("GET", `/v1/rag/jobs/${encodePathSegment(jobId)}`, options);
  }

  /**
   * List the managed embedding presets this server build ships
   * (`GET /v1/rag/embedding-presets`), in the canonical backend order.
   */
  public async listManagedEmbeddingPresets(
    options: ProjectSelection = {},
  ): Promise<ListManagedEmbeddingPresetsResponse> {
    return await this.ragRequest<ListManagedEmbeddingPresetsResponse>("GET", "/v1/rag/embedding-presets", options);
  }

  // -- Shared saved presets ----------------------------------------------
  //
  // Both tiers serve the same routes under the same spelling and the same
  // schemas, so nothing here is tier-dependent.

  /** List the project's saved presets (`GET /v1/saved_presets`). */
  public async listSavedPresets(params: PaginationParams = {}): Promise<ListSavedPresetsResponse> {
    return await this.requestJson<ListSavedPresetsResponse>("GET", SAVED_PRESETS_PATH, {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /** Create a saved preset (`POST /v1/saved_presets`). */
  public async createSavedPreset(body: CreateSavedPresetRequest): Promise<CreateSavedPresetResponse> {
    return await this.requestJson<CreateSavedPresetResponse>("POST", SAVED_PRESETS_PATH, { json: body });
  }

  /** Fetch one saved preset (`GET /v1/saved_presets/{preset_id}`). */
  public async getSavedPreset(presetId: string): Promise<SavedPresetDetail> {
    return await this.requestJson<SavedPresetDetail>("GET", this.savedPresetPath(presetId));
  }

  /** Update a saved preset (`PATCH /v1/saved_presets/{preset_id}`). */
  public async updateSavedPreset(presetId: string, body: UpdateSavedPresetRequest): Promise<UpdateSavedPresetResponse> {
    return await this.requestJson<UpdateSavedPresetResponse>("PATCH", this.savedPresetPath(presetId), { json: body });
  }

  /** Delete a saved preset (`DELETE /v1/saved_presets/{preset_id}`). */
  public async deleteSavedPreset(presetId: string): Promise<void> {
    await this.requestJson("DELETE", this.savedPresetPath(presetId));
  }

  // -- Shared auto-tune surface ------------------------------------------

  /** List the project's auto-tune jobs (`GET /v1/auto-tune`). */
  public async listAutoTuneJobs(params: PaginationParams = {}): Promise<ListAutoTuneJobsResponse> {
    return await this.requestJson<ListAutoTuneJobsResponse>("GET", AUTO_TUNE_PATH, {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /**
   * Submit an auto-tune job (`POST /v1/auto-tune`). Sent as `multipart/form-data`:
   * a JSON `request` part plus one binary `file` part per document.
   */
  public async submitAutoTune(params: SubmitAutoTuneParams): Promise<CreateAutoTuneJobResponse> {
    if (params.files.length === 0) {
      throw new XbergError("submitAutoTune called with no files", { status: 400, body: null });
    }
    const form = new FormData();
    form.append("request", JSON.stringify(params.request));
    for (const file of params.files) {
      const { blob, filename } = toBlob(file);
      form.append("file", blob, filename);
    }
    return await this.requestJson<CreateAutoTuneJobResponse>("POST", AUTO_TUNE_PATH, { body: form });
  }

  /** Fetch the deployment's tunable knobs and OCR backends (`GET /v1/auto-tune/capabilities`). */
  public async getAutoTuneCapabilities(): Promise<AutoTuneCapabilitiesResponse> {
    return await this.requestJson<AutoTuneCapabilitiesResponse>("GET", `${AUTO_TUNE_PATH}/capabilities`);
  }

  /** Fetch an auto-tune job's status (`GET /v1/auto-tune/{id}`). */
  public async getAutoTuneStatus(autoTuneJobId: string): Promise<AutoTuneJobStatus> {
    return await this.requestJson<AutoTuneJobStatus>("GET", this.autoTunePath(autoTuneJobId));
  }

  /** Delete an auto-tune job (`DELETE /v1/auto-tune/{id}`). */
  public async deleteAutoTuneJob(autoTuneJobId: string): Promise<void> {
    await this.requestJson("DELETE", this.autoTunePath(autoTuneJobId));
  }

  /**
   * Stop a running auto-tune job (`POST /v1/auto-tune/{id}/stop`).
   *
   * The run finishes the trial in flight and then completes with the partial
   * leaderboard, so {@link getAutoTuneResult} still serves the best configuration
   * the search found. Idempotent: a job that already reached a terminal state
   * answers `204` and nothing changes.
   */
  public async stopAutoTuneJob(autoTuneJobId: string): Promise<void> {
    await this.requestJson("POST", `${this.autoTunePath(autoTuneJobId)}/stop`);
  }

  /** Promote an auto-tune result to a named tuning profile (`POST /v1/auto-tune/{id}/promote`). */
  public async promoteAutoTuneProfile(
    autoTuneJobId: string,
    body: PromoteProfileRequest,
  ): Promise<TuningProfileDetail> {
    return await this.requestJson<TuningProfileDetail>("POST", `${this.autoTunePath(autoTuneJobId)}/promote`, {
      json: body,
    });
  }

  /** Fetch a completed auto-tune job's result (`GET /v1/auto-tune/{id}/result`). */
  public async getAutoTuneResult(autoTuneJobId: string): Promise<AutoTuneResult> {
    return await this.requestJson<AutoTuneResult>("GET", `${this.autoTunePath(autoTuneJobId)}/result`);
  }

  // -- Shared tuning profiles --------------------------------------------

  /** List the project's tuning profiles (`GET /v1/tuning-profiles`). */
  public async listTuningProfiles(params: PaginationParams = {}): Promise<ListTuningProfilesResponse> {
    return await this.requestJson<ListTuningProfilesResponse>("GET", TUNING_PROFILES_PATH, {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /** Fetch one tuning profile (`GET /v1/tuning-profiles/{id}`). */
  public async getTuningProfile(profileId: string): Promise<TuningProfileDetail> {
    return await this.requestJson<TuningProfileDetail>("GET", this.tuningProfilePath(profileId));
  }

  /** Delete a tuning profile (`DELETE /v1/tuning-profiles/{id}`). */
  public async deleteTuningProfile(profileId: string): Promise<void> {
    await this.requestJson("DELETE", this.tuningProfilePath(profileId));
  }

  // -- Shared uploads, usage, pages, enrichment and crawl streams ---------
  //
  // ~keep Every route below is declared by both specs; the Enterprise gate these
  // once carried denied Pro callers endpoints Pro serves.

  /**
   * Request presigned upload URLs (`POST /v1/uploads/presign`).
   *
   * The request body is typed off the Enterprise schema, whose `config` is a full
   * `ExtractionConfig`; Pro declares that field as an open object and accepts the
   * same payload.
   */
  public async presignUpload(body: PresignUploadRequest): Promise<PresignUploadResponse> {
    return await this.requestJson<PresignUploadResponse>("POST", "/v1/uploads/presign", { json: body });
  }

  /** Confirm presigned uploads and start processing (`POST /v1/uploads/confirm`). */
  public async confirmUpload(body: ConfirmUploadRequest): Promise<ConfirmUploadResponse> {
    return await this.requestJson<ConfirmUploadResponse>("POST", "/v1/uploads/confirm", { json: body });
  }

  /** Fetch usage/metering data for a date window (`GET /v1/usage`). */
  public async usage(params?: QueryParams): Promise<UsageResponse> {
    const init: RequestParts = params !== undefined ? { params } : {};
    return await this.requestJson<UsageResponse>("GET", "/v1/usage", init);
  }

  /**
   * Download one rendered page of an extraction job
   * (`GET /v1/jobs/{job_id}/pages/{page_number}`). The response is a PNG image —
   * raw bytes, not JSON. `pageNumber` is 1-indexed.
   */
  public async getJobPage(jobId: string, pageNumber: number, scope: JobScopeParams = {}): Promise<Uint8Array> {
    const path = `${JOBS_PATH}/${encodePathSegment(jobId)}/pages/${encodePathSegment(String(pageNumber))}`;
    return await this.requestBytes("GET", path, { params: await this.jobScope(scope) });
  }

  /** List the available rendered page numbers for an extraction job. */
  public async getJobPageInventory(jobId: string, scope: JobScopeParams = {}): Promise<JobPageInventory> {
    return await this.requestJson<JobPageInventory>("GET", `${JOBS_PATH}/${encodePathSegment(jobId)}/pages`, {
      params: { project_id: scope.projectId },
      omitProjectHeader: scope.projectId !== undefined,
    });
  }

  /** List Pro classification providers for an authorized project using a signed human session. */
  public async getClassificationCapabilities(
    sessionToken: string,
    projectId?: string,
  ): Promise<ClassificationCapabilities> {
    this.checkTier(this.target ?? this.probedTier, "pro", "getClassificationCapabilities");
    return this.requestJson("GET", CLASSIFICATION_CAPABILITIES_PATH, {
      headers: this.explicitProjectHeaders(projectId),
      omitProjectHeader: projectId === undefined,
      bearerToken: requiredSessionToken(sessionToken),
    });
  }

  /** List Pro captioning providers for an authorized project using a signed human session. */
  public async getCaptioningCapabilities(
    sessionToken: string,
    projectId?: string,
  ): Promise<ClassificationCapabilities> {
    this.checkTier(this.target ?? this.probedTier, "pro", "getCaptioningCapabilities");
    return this.requestJson("GET", CAPTIONING_CAPABILITIES_PATH, {
      headers: this.explicitProjectHeaders(projectId),
      omitProjectHeader: projectId === undefined,
      bearerToken: requiredSessionToken(sessionToken),
    });
  }

  /** Check text redaction capability with an explicit signed human session. */
  public async getTextRedactionCapabilities(
    sessionToken: string,
    projectId?: string,
  ): Promise<TextRedactionCapabilities> {
    return this.requestJson("GET", TEXT_REDACTION_PATH, {
      headers: this.explicitProjectHeaders(projectId),
      bearerToken: requiredSessionToken(sessionToken),
    });
  }

  /** Redact text synchronously using a write API key or a signed human session. */
  public async redactText(body: RedactTextRequest, options: TextRedactionOptions = {}): Promise<RedactTextResponse> {
    const headers = this.explicitProjectHeaders(options.projectId);
    const token = options.sessionToken;
    if (token !== undefined) {
      const modeHeader = "X-Xberg-Redaction-Mode";
      const headerName = Object.keys(this.headers).find((name) => name.toLowerCase() === modeHeader.toLowerCase());
      headers[headerName ?? modeHeader] = "signed-session";
    }
    return this.requestJson("POST", TEXT_REDACTION_PATH, {
      json: body,
      headers,
      ...(token === undefined ? {} : { bearerToken: requiredSessionToken(token) }),
      isolateTransport: true,
      retryUncertainWrite: false,
    });
  }

  private explicitProjectHeaders(projectId?: string): Record<string, string> {
    if (projectId === undefined) return {};
    if (projectId.trim().length === 0) {
      throw new ValidationError("projectId must not be blank", { status: 0, body: null });
    }
    return { [this.projectHeaderName()]: projectId };
  }

  /** Submit text for enrichment (`POST /v1/enrich`). */
  public async submitEnrich(body: EnrichTextRequest, scope: JobScopeParams = {}): Promise<EnrichJobSubmitted> {
    return await this.requestJson<EnrichJobSubmitted>("POST", ENRICH_PATH, {
      json: body,
      params: await this.jobScope(scope),
    });
  }

  /** Fetch an enrichment job's status (`GET /v1/enrich/{job_id}`). */
  public async getEnrichStatus(jobId: string, scope: JobScopeParams = {}): Promise<EnrichJobStatus> {
    return await this.requestJson<EnrichJobStatus>("GET", `${ENRICH_PATH}/${encodePathSegment(jobId)}`, {
      params: await this.jobScope(scope),
    });
  }

  /**
   * Stream a crawl job's events (`GET /v1/crawl-jobs/{crawl_job_id}/events`,
   * Server-Sent Events).
   *
   * Returns an `AsyncIterable` of the `kind`-discriminated {@link CrawlEvent}
   * union; the server closes the stream after the `complete` event.
   *
   * ```ts
   * for await (const event of client.streamCrawlEvents(crawlJobId)) {
   *   if (event.kind === "page") {
   *     console.log(event.url, event.status_code);
   *   }
   * }
   * ```
   *
   * Nothing is requested until iteration begins, and the response body is
   * cancelled when iteration ends: on `complete`, on `break`/`return` out of the
   * loop, on a thrown error, or when `options.signal` aborts. A stream is idle
   * between events by design, so unlike every other method here it carries no
   * request timeout and is not routed through the retry engine — a retried
   * subscription would redeliver every event the caller had already handled.
   */
  public streamCrawlEvents(crawlJobId: string, options: StreamCrawlEventsOptions = {}): AsyncIterable<CrawlEvent> {
    const path = `${CRAWL_JOBS_PATH}/${encodePathSegment(crawlJobId)}/events`;
    const open = async (): Promise<Response> =>
      this.openEventStream(`${path}${buildQueryString(await this.jobScope(options))}`, options.signal);
    return { [Symbol.asyncIterator]: (): AsyncIterator<CrawlEvent> => iterateCrawlEvents(open) };
  }

  /**
   * Enterprise liveness and feature availability (`GET /healthz` on the data plane).
   * Decoded leniently: a missing feature object reads as `{ enabled: false }` and
   * unknown fields are kept, so an older or newer server does not break the call. ~keep
   */
  public async enterpriseHealthz(): Promise<EnterpriseHealthResponse> {
    await this.requireTier("enterprise", "enterpriseHealthz");
    const body = await this.requestJson<unknown>("GET", "/healthz");
    return decodeEnterpriseHealth(body);
  }

  // -- Pro-only surface --------------------------------------------------

  /**
   * Pro liveness and coarse license/capability state (`GET /healthz`).
   * Use readiness checks to assess dependencies. ~keep
   */
  public async proHealthz(): Promise<ProHealthResponse> {
    await this.requireTier("pro", "proHealthz");
    const health = await this.requestJson<ProHealthResponse>("GET", "/healthz");
    return {
      ...health,
      dashboard_classification_configured: health.dashboard_classification_configured ?? false,
      room_membership_lifecycle_available: health.room_membership_lifecycle_available ?? false,
      room_public_metadata_available: health.room_public_metadata_available ?? false,
      room_signed_text_preview_available: health.room_signed_text_preview_available ?? false,
      self_hosted_structured_extraction_providers: health.self_hosted_structured_extraction_providers ?? [],
      structured_extraction: health.structured_extraction ?? {
        model_configured: false,
        preset_pipeline_configured: false,
      },
    };
  }

  /** Pro only: fetch the instance's accepted auth methods (`GET /auth/config`). */
  public async authConfig(): Promise<AuthConfigResponse> {
    await this.requireTier("pro", "authConfig");
    return this.requestJson<AuthConfigResponse>("GET", "/auth/config");
  }

  /** Pro only: exchange a verified OIDC ID token for a Pro session JWT (`POST /auth/login`). */
  public async login(body: LoginRequest): Promise<LoginResponse> {
    await this.requireTier("pro", "login");
    return this.requestJson<LoginResponse>("POST", "/auth/login", { json: body });
  }

  /**
   * Pro only: read the running instance's license detail (`GET /v1/license`) —
   * licensee, plan, expiry, grace window and days remaining. Requires an admin
   * API key or an admin session.
   */
  public async getLicenseInfo(): Promise<LicenseInfoResponse> {
    await this.requireTier("pro", "getLicenseInfo");
    return this.requestJson<LicenseInfoResponse>("GET", "/v1/license");
  }

  /**
   * Pro only: upload a document's bytes against a presigned local capability
   * (`PUT /v1/uploads/local/{project_id}/{token}`).
   *
   * `projectId` and `token` come from the `upload_url` {@link presignUpload}
   * returns when the instance stages uploads locally. The capability is one-use,
   * expiring, and bounded by the size limit recorded when it was issued; the
   * body is sent as raw bytes. A gateway error or a lost response is never
   * retried, even with `retryNonIdempotent`: the token may already be spent, and
   * the replay's 404 would hide the first error.
   */
  public async putLocalUpload(projectId: string, token: string, file: FileLike): Promise<void> {
    await this.requireTier("pro", "putLocalUpload");
    const { blob } = toBlob(file);
    const path = `/v1/uploads/local/${encodePathSegment(projectId)}/${encodePathSegment(token)}`;
    await this.requestJson("PUT", path, {
      body: new Uint8Array(await blob.arrayBuffer()),
      headers: { "Content-Type": OCTET_STREAM_MEDIA_TYPE },
      oneUseToken: true,
    });
  }

  /** Pro only: fetch a project's RAG config (`GET /v1/projects/{projectId}/rag-config`). */
  public async getRagConfig(projectId: string): Promise<RagConfigResponse> {
    await this.requireTier("pro", "getRagConfig");
    return this.requestJson<RagConfigResponse>("GET", `/v1/projects/${encodePathSegment(projectId)}/rag-config`);
  }

  /** Pro only: update a project's RAG config (`PUT /v1/projects/{projectId}/rag-config`). */
  public async setRagConfig(projectId: string, body: SetRagConfigRequest): Promise<RagConfigResponse> {
    await this.requireTier("pro", "setRagConfig");
    return this.requestJson<RagConfigResponse>("PUT", `/v1/projects/${encodePathSegment(projectId)}/rag-config`, {
      json: body,
    });
  }

  // -- Pro-only control plane (projects, API keys, integrations) ---------

  /** Pro only: list the caller's projects (`GET /v1/projects`). */
  public async listProjects(params: PaginationParams = {}): Promise<ListProjectsResponse> {
    await this.requireTier("pro", "listProjects");
    return this.requestJson<ListProjectsResponse>("GET", "/v1/projects", {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /** Pro only: create a project owned by the caller (`POST /v1/projects`). */
  public async createProject(body: CreateProjectRequest): Promise<ProjectResponse> {
    await this.requireTier("pro", "createProject");
    return this.requestJson<ProjectResponse>("POST", "/v1/projects", { json: body });
  }

  /** Pro only: read a live project visible to the caller. */
  public async proGetProject(projectId: string): Promise<ProjectResponse> {
    await this.requireTier("pro", "proGetProject");
    return this.requestJson<ProjectResponse>("GET", this.projectPath(projectId));
  }

  /** Pro only: rename a project. */
  public async proUpdateProject(projectId: string, body: ProUpdateProjectRequest): Promise<ProjectResponse> {
    await this.requireTier("pro", "proUpdateProject");
    return this.requestJson<ProjectResponse>("PATCH", this.projectPath(projectId), { json: body });
  }

  /** Pro only: soft-delete a project and revoke its API keys. */
  public async proDeleteProject(projectId: string): Promise<void> {
    await this.requireTier("pro", "proDeleteProject");
    await this.requestJson("DELETE", this.projectPath(projectId));
  }

  /** Enterprise only: read the project's stored extraction defaults. */
  public async getProjectExtractionConfig(projectId: string): Promise<ProjectExtractionConfigResponse> {
    await this.requireTier("enterprise", "getProjectExtractionConfig");
    const projectHeader = this.projectHeaderName();
    return this.requestJson<ProjectExtractionConfigResponse>(
      "GET",
      `${this.projectPath(projectId)}/extraction-config`,
      {
        headers: { [projectHeader]: projectId },
      },
    );
  }

  /** Enterprise only: replace the project's stored extraction defaults. */
  public async setProjectExtractionConfig(
    projectId: string,
    body: ExtractionConfig,
  ): Promise<ProjectExtractionConfigResponse> {
    await this.requireTier("enterprise", "setProjectExtractionConfig");
    const projectHeader = this.projectHeaderName();
    return this.requestJson<ProjectExtractionConfigResponse>(
      "PUT",
      `${this.projectPath(projectId)}/extraction-config`,
      {
        headers: { [projectHeader]: projectId },
        json: body,
      },
    );
  }

  /** Enterprise only: clear the project's stored extraction defaults. */
  public async clearProjectExtractionConfig(projectId: string): Promise<void> {
    await this.requireTier("enterprise", "clearProjectExtractionConfig");
    const projectHeader = this.projectHeaderName();
    await this.requestJson("DELETE", `${this.projectPath(projectId)}/extraction-config`, {
      headers: { [projectHeader]: projectId },
    });
  }

  /** Pro only: list a project's API keys (`GET /v1/projects/{projectId}/api-keys`). */
  public async listApiKeys(projectId: string, params: PaginationParams = {}): Promise<ListApiKeysResponse> {
    await this.requireTier("pro", "listApiKeys");
    return this.requestJson<ListApiKeysResponse>("GET", `${this.projectPath(projectId)}/api-keys`, {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /** Pro only: mint an API key for a project (`POST /v1/projects/{projectId}/api-keys`). */
  public async createApiKey(projectId: string, body: CreateApiKeyRequest): Promise<CreateApiKeyResponse> {
    await this.requireTier("pro", "createApiKey");
    return this.requestJson<CreateApiKeyResponse>("POST", `${this.projectPath(projectId)}/api-keys`, { json: body });
  }

  /** Pro only: revoke an API key (`DELETE /v1/projects/{projectId}/api-keys/{keyId}`). */
  public async revokeApiKey(projectId: string, keyId: string): Promise<void> {
    await this.requireTier("pro", "revokeApiKey");
    await this.requestJson("DELETE", `${this.projectPath(projectId)}/api-keys/${encodePathSegment(keyId)}`);
  }

  /** Pro only: list a project's integrations (`GET /v1/projects/{projectId}/integrations`). */
  public async listIntegrations(projectId: string, params: PaginationParams = {}): Promise<ListIntegrationsResponse> {
    await this.requireTier("pro", "listIntegrations");
    return this.requestJson<ListIntegrationsResponse>("GET", `${this.projectPath(projectId)}/integrations`, {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /** Pro only: create an integration (`POST /v1/projects/{projectId}/integrations`). */
  public async createIntegration(projectId: string, body: CreateIntegrationRequest): Promise<IntegrationResponse> {
    await this.requireTier("pro", "createIntegration");
    return this.requestJson<IntegrationResponse>("POST", `${this.projectPath(projectId)}/integrations`, {
      json: body,
    });
  }

  /** Pro only: fetch one integration (`GET .../integrations/{integrationId}`). */
  public async getIntegration(projectId: string, integrationId: string): Promise<IntegrationResponse> {
    await this.requireTier("pro", "getIntegration");
    return this.requestJson<IntegrationResponse>("GET", this.integrationPath(projectId, integrationId));
  }

  /** Pro only: read durable synchronization state for an integration. */
  public async getIntegrationSync(projectId: string, integrationId: string): Promise<IntegrationSyncResponse> {
    await this.requireTier("pro", "getIntegrationSync");
    return this.requestJson<IntegrationSyncResponse>("GET", `${this.integrationPath(projectId, integrationId)}/sync`);
  }

  /** Pro only: enable or disable durable synchronization for an integration. */
  public async setIntegrationSync(
    projectId: string,
    integrationId: string,
    body: SetIntegrationSyncRequest,
  ): Promise<void> {
    await this.requireTier("pro", "setIntegrationSync");
    await this.requestJson("PUT", `${this.integrationPath(projectId, integrationId)}/sync`, {
      json: body,
    });
  }

  /** Pro only: permanently bind an integration to a RAG collection in the same project. */
  public async bindIntegrationRagTarget(
    projectId: string,
    integrationId: string,
    body: BindIntegrationRagTargetRequest,
  ): Promise<void> {
    await this.requireTier("pro", "bindIntegrationRagTarget");
    await this.requestJson("PUT", `${this.integrationPath(projectId, integrationId)}/sync/rag-target`, { json: body });
  }

  /** Pro only: delete an integration (`DELETE .../integrations/{integrationId}`). */
  public async deleteIntegration(projectId: string, integrationId: string): Promise<void> {
    await this.requireTier("pro", "deleteIntegration");
    await this.requestJson("DELETE", this.integrationPath(projectId, integrationId));
  }

  /**
   * Pro only: begin the OAuth flow for an integration
   * (`POST .../integrations/{integrationId}/connect`). Returns the provider
   * authorize URL to redirect the user to.
   */
  public async connectIntegration(projectId: string, integrationId: string): Promise<BeginOAuthResponse> {
    await this.requireTier("pro", "connectIntegration");
    return this.requestJson<BeginOAuthResponse>("POST", `${this.integrationPath(projectId, integrationId)}/connect`);
  }

  /** Pro only: revoke an integration's OAuth connection (`POST .../disconnect`). */
  public async disconnectIntegration(projectId: string, integrationId: string): Promise<void> {
    await this.requireTier("pro", "disconnectIntegration");
    await this.requestJson("POST", `${this.integrationPath(projectId, integrationId)}/disconnect`);
  }

  /** Pro only: list the documents an integration exposes (`GET .../documents`). */
  public async listIntegrationDocuments(
    projectId: string,
    integrationId: string,
    params: ListIntegrationDocumentsParams = {},
  ): Promise<ListDocumentsResponse> {
    await this.requireTier("pro", "listIntegrationDocuments");
    return this.requestJson<ListDocumentsResponse>(
      "GET",
      `${this.integrationPath(projectId, integrationId)}/documents`,
      {
        params: {
          mime_types: params.mimeTypes,
          folder_id: params.folderId,
          limit: params.limit,
          offset: params.offset,
        },
      },
    );
  }

  /**
   * Pro only: download one document from an integration
   * (`GET .../documents/{documentId}`). The response is raw bytes, not JSON.
   */
  public async fetchIntegrationDocument(
    projectId: string,
    integrationId: string,
    documentId: string,
  ): Promise<Uint8Array> {
    await this.requireTier("pro", "fetchIntegrationDocument");
    const path = `${this.integrationPath(projectId, integrationId)}/documents/${encodePathSegment(documentId)}`;
    return this.requestBytes("GET", path);
  }

  // -- Enterprise-only surface ------------------------------------------

  /**
   * Enterprise only: fetch a document's latest version with its extraction
   * result (`GET /v1/documents/{documentId}`). The spec declares an inline
   * schema, so the body is returned untyped.
   */
  public async getDocument(documentId: string): Promise<unknown> {
    await this.requireTier("enterprise", "getDocument");
    return this.requestJson("GET", this.documentPath(documentId));
  }

  /** Enterprise only: list a document's versions (`GET /v1/documents/{id}/versions`). */
  public async versions(documentId: string): Promise<DocumentVersionEntry[]> {
    await this.requireTier("enterprise", "versions");
    return this.requestJson<DocumentVersionEntry[]>("GET", `${this.documentPath(documentId)}/versions`);
  }

  /**
   * Enterprise only: diff document versions (`GET /v1/documents/{id}/diff`).
   *
   * Computed inline when the server can afford it (`200`, {@link DiffResponse}
   * in `result.body`), or queued for async computation when it can't (`202`,
   * a {@link DiffAsyncAccepted} job envelope in `result.body`) — the same
   * fallback {@link getDiffJob} polls. Narrow on `result.status`:
   *
   * ```ts
   * const result = await client.diff(documentId);
   * if (result.status === 200) {
   *   // result.body: DiffResponse
   * } else {
   *   // result.body: DiffAsyncAccepted — poll getDiffJob(documentId, result.body.diff_job_id)
   * }
   * ```
   */
  public async diff(documentId: string, params?: QueryParams): Promise<DiffResult> {
    await this.requireTier("enterprise", "diff");
    const init: RequestParts = params !== undefined ? { params } : {};
    const { status, body } = await this.requestJsonWithStatus<DiffResponse | DiffAsyncAccepted>(
      "GET",
      `${this.documentPath(documentId)}/diff`,
      init,
    );
    return toDiffResult(status, body);
  }

  /**
   * Enterprise only: poll a diff job (`GET /v1/documents/{id}/diff/{diffJobId}`).
   *
   * Returns the same {@link DiffResult} union as {@link diff}: `200` once the
   * job has finished (`result.body`: {@link DiffResponse}), `202` while it is
   * still pending (`result.body`: {@link DiffAsyncAccepted}). Narrow on
   * `result.status` as shown in {@link diff}'s TSDoc.
   */
  public async getDiffJob(documentId: string, diffJobId: string): Promise<DiffResult> {
    await this.requireTier("enterprise", "getDiffJob");
    const path = `${this.documentPath(documentId)}/diff/${encodePathSegment(diffJobId)}`;
    const { status, body } = await this.requestJsonWithStatus<DiffResponse | DiffAsyncAccepted>("GET", path);
    return toDiffResult(status, body);
  }

  /** Enterprise only: list the project's extraction events (`GET /v1/extractions`). */
  public async listExtractionEvents(params: ListExtractionEventsParams = {}): Promise<ListExtractionEventsResponse> {
    await this.requireTier("enterprise", "listExtractionEvents");
    return this.requestJson<ListExtractionEventsResponse>("GET", EXTRACTIONS_PATH, {
      params: { days: params.days, limit: params.limit, offset: params.offset },
    });
  }

  /**
   * Enterprise only: list a webhook subscription's delivery attempts
   * (`GET /v1/webhooks/{webhook_id}/deliveries`). Metadata only — call
   * {@link getSubscriptionDelivery} for an attempt's payload previews.
   *
   * ~keep Distinct from {@link listWebhookDeliveries}, which reads the same
   * history through the control plane's project-scoped route.
   */
  public async listSubscriptionDeliveries(
    webhookId: string,
    params: PaginationParams = {},
  ): Promise<ListWebhookDeliveriesResponse> {
    await this.requireTier("enterprise", "listSubscriptionDeliveries");
    return this.requestJson<ListWebhookDeliveriesResponse>("GET", this.webhookDeliveriesPath(webhookId), {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /**
   * Enterprise only: fetch one delivery attempt with its bounded request and
   * response previews (`GET /v1/webhooks/{webhook_id}/deliveries/{delivery_id}`).
   * The previews can carry project document content.
   */
  public async getSubscriptionDelivery(webhookId: string, deliveryId: string): Promise<WebhookDeliveryDetailResponse> {
    await this.requireTier("enterprise", "getSubscriptionDelivery");
    const path = `${this.webhookDeliveriesPath(webhookId)}/${encodePathSegment(deliveryId)}`;
    return this.requestJson<WebhookDeliveryDetailResponse>("GET", path);
  }

  // -- Project documents and data rooms --------------------------
  //
  // ~keep Every room route answers 404 `data_room.disabled` on a plan without data
  // rooms; that surfaces as DataRoomsDisabledError, and `enterpriseHealthz()`
  // reports it ahead of time as `data_rooms.enabled === false`.

  /**
   * list the project's logical documents (`GET /v1/documents`),
   * each shown by its newest finished version, most recently updated first. An
   * entry's `document_id` is the id {@link addRoomItem} takes.
   */
  public async listDocuments(params: PaginationParams = {}): Promise<ListProjectDocumentsResponse> {
    return await this.requestJson<ListProjectDocumentsResponse>("GET", DOCUMENTS_PATH, {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /**
   * Pro only: list a document's versions, newest first
   * (`GET /v1/documents/{document_id}/versions`). A document that is unknown or not
   * visible answers an empty list. Enterprise serves {@link versions} instead.
   */
  public async listDocumentVersions(
    documentId: string,
    params: PaginationParams & ProjectSelection = {},
  ): Promise<DocumentVersionEntry[]> {
    await this.requireTier("pro", "listDocumentVersions");
    return this.requestJson<DocumentVersionEntry[]>("GET", `${this.documentPath(documentId)}/versions`, {
      headers: this.projectSelection(params),
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /**
   * list the data rooms the caller can see (`GET /v1/rooms`),
   * with the rights it holds on each. `state: "deleted"` lists the deleted rooms
   * that can still be restored. On Pro, `cursorPagination: true` pages by
   * `next_cursor` instead of `offset`, and `projectId` and `sessionToken` select a
   * project and a human session for this call.
   */
  public async listRooms(params: ListRoomsParams = {}): Promise<ListRoomsResponse> {
    const { limit, offset, state, cursor, cursorPagination } = params;
    // ~keep Enterprise would ignore the cursor and answer the first page forever.
    if (cursor !== undefined) await this.requireTier("pro", "cursor");
    if (cursorPagination) await this.requireTier("pro", "cursorPagination");
    return await this.requestJson<ListRoomsResponse>("GET", ROOMS_PATH, {
      ...sessionBearer(params),
      headers: {
        ...this.projectSelection(params),
        ...(cursorPagination ? { "X-Rooms-Pagination": "cursor" } : {}),
      },
      params: { limit, offset, state, cursor },
    });
  }

  /**
   * create a data room owned by the caller (`POST /v1/rooms`).
   * A project at its room limit answers 409 `quota_exceeded`.
   */
  public async createRoom(body: CreateRoomRequest): Promise<RoomResponse> {
    return await this.requestJson<RoomResponse>("POST", ROOMS_PATH, { json: body });
  }

  /** fetch one live data room with the caller's rights on it (`GET /v1/rooms/{id}`). */
  public async getRoom(roomId: string): Promise<RoomResponse> {
    return await this.requestJson<RoomResponse>("GET", this.roomPath(roomId));
  }

  /**
   * rename a data room or change its description
   * (`PATCH /v1/rooms/{id}`).
   *
   * `version` is the room's `version` as last read, sent as `If-Match`. A stale
   * one throws {@link PreconditionFailedError}; read the room again and retry.
   * The returned room carries the new `version`. A `null` description clears it.
   */
  public async updateRoom(roomId: string, body: UpdateRoomRequest, version: number): Promise<RoomResponse> {
    return await this.requestJson<RoomResponse>("PATCH", this.roomPath(roomId), {
      json: body,
      headers: ifMatch(version),
    });
  }

  /**
   * delete a live data room (`DELETE /v1/rooms/{id}`). It stays
   * restorable until its `restorable_until`; see {@link restoreRoom}.
   */
  public async deleteRoom(roomId: string): Promise<void> {
    await this.requestJson("DELETE", this.roomPath(roomId));
  }

  /**
   * restore a deleted data room inside its restore window
   * (`POST /v1/rooms/{id}/restore`). A project at its room limit answers 409.
   */
  public async restoreRoom(roomId: string): Promise<RoomResponse> {
    return await this.requestJson<RoomResponse>("POST", `${this.roomPath(roomId)}/restore`);
  }

  /**
   * Pro only: restore a deleted data room, only if it is still the deletion the caller
   * read (`POST /v1/rooms/{room_id}/restore-observed`). `body.deletion_token` comes from
   * the room in `listRooms({ state: "deleted" })`. A newer deletion throws
   * {@link ConflictError} with code `stale_room_deletion`, and a project at its room
   * limit one with code `quota_exceeded`.
   */
  public async restoreObservedRoom(
    roomId: string,
    body: RestoreObservedRoomRequest,
    options: ProjectSessionOptions = {},
  ): Promise<RoomResponse> {
    await this.requireTier("pro", "restoreObservedRoom");
    return this.requestJson<RoomResponse>("POST", `${this.roomPath(roomId)}/restore-observed`, {
      ...this.projectSession(options),
      json: body,
    });
  }

  /**
   * list a room's documents in room order
   * (`GET /v1/rooms/{id}/items`). The answer's `version` is the one
   * {@link reorderRoomItems} sends.
   */
  public async listRoomItems(roomId: string, params: PaginationParams = {}): Promise<ListRoomItemsResponse> {
    return await this.requestJson<ListRoomItemsResponse>("GET", `${this.roomPath(roomId)}/items`, {
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /**
   * add a project document to the end of a room
   * (`POST /v1/rooms/{id}/items`). The document needs a finished version; take
   * its id from {@link listDocuments}. It moves the room version without
   * returning it: read it again before the next versioned write.
   */
  public async addRoomItem(roomId: string, body: AddRoomItemRequest): Promise<RoomItemResponse> {
    return await this.requestJson<RoomItemResponse>("POST", `${this.roomPath(roomId)}/items`, {
      json: body,
    });
  }

  /**
   * set the order of every item in a room
   * (`PUT /v1/rooms/{id}/items/order`). `body.document_ids` names each item once.
   *
   * `version` is the room version from {@link listRoomItems} or
   * {@link getRoom}, sent as `If-Match`; a stale one throws
   * {@link PreconditionFailedError}. The answer carries the new `version`.
   */
  public async reorderRoomItems(
    roomId: string,
    body: ReorderRoomItemsRequest,
    version: number,
  ): Promise<ReorderRoomItemsResponse> {
    return await this.requestJson<ReorderRoomItemsResponse>("PUT", `${this.roomPath(roomId)}/items/order`, {
      json: body,
      headers: ifMatch(version),
    });
  }

  /**
   * remove a document from a room
   * (`DELETE /v1/rooms/{id}/items/{document_id}`). The document stays in the project.
   * It moves the room version without returning it. A retried call whose first
   * attempt applied throws {@link NotFoundError}.
   */
  public async removeRoomItem(roomId: string, documentId: string): Promise<void> {
    await this.requestJson("DELETE", this.roomItemPath(roomId, documentId));
  }

  /**
   * Pro only: remove a document from a room that has not changed since it was read
   * (`DELETE /v1/rooms/{room_id}/items/{document_id}/revision-bound`). The document
   * stays in the project.
   *
   * `version` is the room's `version` as last read, sent as `If-Match`; a stale one
   * throws {@link PreconditionFailedError}.
   */
  public async removeRoomItemAtRevision(
    roomId: string,
    documentId: string,
    version: number,
    options: ProjectSessionOptions = {},
  ): Promise<void> {
    await this.requireTier("pro", "removeRoomItemAtRevision");
    await this.requestJson("DELETE", `${this.roomItemPath(roomId, documentId)}/revision-bound`, {
      ...sessionBearer(options),
      headers: { ...this.projectSelection(options), ...ifMatch(version) },
    });
  }

  /**
   * Enterprise only: fetch the extraction result of a room item's newest
   * finished version (`GET /v1/rooms/{id}/items/{document_id}/content`).
   * `result` is `null` while extraction has not finished. Pro answers with a
   * different shape: use {@link getProRoomItemContent} there.
   */
  public async getRoomItemContent(roomId: string, documentId: string): Promise<RoomItemContentResponse> {
    await this.requireTier("enterprise", "getRoomItemContent");
    return this.requestJson<RoomItemContentResponse>("GET", `${this.roomItemPath(roomId, documentId)}/content`);
  }

  /**
   * Pro only: preview the verified text of a pinned room item
   * (`GET /v1/rooms/{id}/items/{document_id}/content`). Needs a signed room
   * reader; an all-zero `projectId` selects only an explicit room grant.
   */
  public async getProRoomItemContent(
    roomId: string,
    documentId: string,
    options: ProjectSessionOptions = {},
  ): Promise<ProRoomItemContentResponse> {
    await this.requireTier("pro", "getProRoomItemContent");
    return this.requestJson<ProRoomItemContentResponse>("GET", `${this.roomItemPath(roomId, documentId)}/content`, {
      ...this.projectSession(options),
    });
  }

  /**
   * download a room item's original file
   * (`GET /v1/rooms/{id}/items/{document_id}/download`). The response is raw
   * bytes, not JSON. A room that does not allow downloads answers 403. On Pro
   * the room's signed-original policy must be enabled, and `options.version`
   * makes the read conditional on the room not having changed.
   */
  public async downloadRoomItem(
    roomId: string,
    documentId: string,
    options: DownloadRoomItemOptions = {},
  ): Promise<Uint8Array> {
    const { version } = options;
    // ~keep Enterprise would ignore the version and answer an unconditional read.
    if (version !== undefined) await this.requireTier("pro", "version");
    return await this.requestBytes("GET", `${this.roomItemPath(roomId, documentId)}/download`, {
      ...sessionBearer(options),
      headers: { ...this.projectSelection(options), ...(version === undefined ? {} : ifMatch(version)) },
    });
  }

  /**
   * Enterprise only: download one rendered page of a room item as a PNG
   * (`GET /v1/rooms/{id}/items/{document_id}/pages/{page_number}`). Raw bytes,
   * not JSON. `pageNumber` is 1-indexed. Every reader of the room can open it,
   * whatever its download setting.
   */
  public async getRoomItemPage(roomId: string, documentId: string, pageNumber: number): Promise<Uint8Array> {
    await this.requireTier("enterprise", "getRoomItemPage");
    const path = `${this.roomItemPath(roomId, documentId)}/pages/${encodePathSegment(String(pageNumber))}`;
    return this.requestBytes("GET", path);
  }

  /** list the users holding a grant on a room (`GET /v1/rooms/{id}/members`). */
  public async listRoomMembers(
    roomId: string,
    params: PaginationParams & ProjectSessionOptions = {},
  ): Promise<ListRoomMembersResponse> {
    return await this.requestJson<ListRoomMembersResponse>("GET", `${this.roomPath(roomId)}/members`, {
      ...this.projectSession(params),
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /** List project members who can receive a room grant. */
  public async listRoomEligibleMembers(
    roomId: string,
    params: PaginationParams & ProjectSessionOptions = {},
  ): Promise<ListRoomEligibleMembersResponse> {
    return this.requestJson("GET", `${this.roomPath(roomId)}/eligible-members`, {
      ...this.projectSession(params),
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /** Give a project member a grant on a room. */
  public async addRoomMember(
    roomId: string,
    body: AddRoomMemberRequest,
    options: ProjectSessionOptions = {},
  ): Promise<RoomMemberResponse> {
    return this.requestJson("POST", `${this.roomPath(roomId)}/members`, {
      ...this.projectSession(options),
      retryUncertainWrite: false,
      json: body,
    });
  }

  /** Remove a member's grant. Transfer ownership before removing the owner. */
  public async removeRoomMember(roomId: string, userId: string, options: ProjectSessionOptions = {}): Promise<void> {
    await this.requestJson("DELETE", this.roomMemberPath(roomId, userId), {
      ...this.projectSession(options),
      retryUncertainWrite: false,
    });
  }

  /** Change a room member's grant to editor or viewer. */
  public async changeRoomMemberRole(
    roomId: string,
    userId: string,
    body: RoomChangeRoleRequest,
    options: ProjectSessionOptions = {},
  ): Promise<RoomMemberResponse> {
    return this.requestJson("PATCH", this.roomMemberPath(roomId, userId), {
      ...this.projectSession(options),
      retryUncertainWrite: false,
      json: body,
    });
  }

  /** Remove the caller's own grant on a room. The owner must first transfer ownership. */
  public async leaveRoom(roomId: string, options: ProjectSessionOptions = {}): Promise<void> {
    await this.requestJson("POST", `${this.roomPath(roomId)}/leave`, {
      ...this.projectSession(options),
      retryUncertainWrite: false,
    });
  }

  /** Make a project member who already holds a room grant the owner. */
  public async transferRoomOwnership(
    roomId: string,
    body: RoomTransferOwnershipRequest,
    options: ProjectSessionOptions = {},
  ): Promise<void> {
    await this.requestJson("POST", `${this.roomPath(roomId)}/ownership`, {
      ...this.projectSession(options),
      retryUncertainWrite: false,
      json: body,
    });
  }

  /** List a data room's link settings and share links. */
  public async listRoomLinks(
    roomId: string,
    params: PaginationParams & ProjectSessionOptions = {},
  ): Promise<ListRoomLinksResponse> {
    return await this.requestJson<ListRoomLinksResponse>("GET", `${this.roomPath(roomId)}/links`, {
      ...this.projectSession(params),
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /** Enable or disable share-link access using the room's last observed version. */
  public async setRoomLinkAccess(
    roomId: string,
    body: SetRoomLinkAccessRequest,
    version: number,
    options: ProjectSessionOptions = {},
  ): Promise<RoomLinkAccessResponse> {
    return await this.requestJson<RoomLinkAccessResponse>("PUT", `${this.roomPath(roomId)}/links`, {
      ...sessionBearer(options),
      json: body,
      headers: { ...this.projectSelection(options), ...ifMatch(version) },
    });
  }

  /** Create a share link for a data room. The token is returned only once. */
  public async createRoomLink(
    roomId: string,
    body: CreateRoomLinkRequest,
    options: ProjectSessionOptions = {},
  ): Promise<RoomLinkResponse> {
    return await this.requestJson<RoomLinkResponse>("POST", `${this.roomPath(roomId)}/links`, {
      ...this.projectSession(options),
      json: body,
    });
  }

  /** Revoke a data room share link and the grants derived from it. */
  public async revokeRoomLink(roomId: string, linkId: string, options: ProjectSessionOptions = {}): Promise<void> {
    await this.requestJson("DELETE", `${this.roomPath(roomId)}/links/${encodePathSegment(linkId)}`, {
      ...this.projectSession(options),
    });
  }

  /** Accept a share link with a signed-in user's session. It grants the room, not project membership. */
  public async acceptRoomLink(
    body: RoomAcceptInvitationRequest,
    options: RoomInvitationOptions = {},
  ): Promise<AcceptedRoomInvitationResponse> {
    return await this.requestJson<AcceptedRoomInvitationResponse>("POST", "/v1/room-links/accept", {
      json: body,
      ...sessionBearer(options),
    });
  }

  /**
   * list a room's invitations (`GET /v1/rooms/{id}/invitations`). The answer
   * never carries an invitation token. Pro requires `projectId`.
   */
  public async listRoomInvitations(
    roomId: string,
    params: PaginationParams & ProjectSessionOptions = {},
  ): Promise<ListRoomInvitationsResponse> {
    return await this.requestJson<ListRoomInvitationsResponse>("GET", `${this.roomPath(roomId)}/invitations`, {
      ...this.projectSession(params),
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /**
   * invite an email address to a room (`POST /v1/rooms/{id}/invitations`).
   * `token` is in the answer only when the configured delivery channel
   * returns it. Pro requires `projectId` and a room manager with a verified email.
   */
  public async createRoomInvitation(
    roomId: string,
    body: RoomInviteRequest,
    options: ProjectSessionOptions = {},
  ): Promise<RoomInvitationResponse> {
    return await this.requestJson<RoomInvitationResponse>("POST", `${this.roomPath(roomId)}/invitations`, {
      ...this.projectSession(options),
      json: body,
    });
  }

  /**
   * revoke a pending room invitation
   * (`DELETE /v1/rooms/{id}/invitations/{invitation_id}`). Pro requires `projectId`.
   */
  public async revokeRoomInvitation(
    roomId: string,
    invitationId: string,
    options: ProjectSessionOptions = {},
  ): Promise<void> {
    await this.requestJson("DELETE", `${this.roomPath(roomId)}/invitations/${encodePathSegment(invitationId)}`, {
      ...this.projectSession(options),
    });
  }

  /**
   * show a signed-in invitee the room an invitation token opens
   * (`POST /v1/room-invitations/preview`).
   *
   * Requires a dashboard user session, not an API key: pass
   * `options.sessionToken` or build the client with the session token as
   * `apiKey`. A token that cannot be accepted answers 404, whatever the reason.
   */
  public async previewRoomInvitation(
    body: RoomAcceptInvitationRequest,
    options: RoomInvitationOptions = {},
  ): Promise<RoomInvitationPreviewResponse> {
    return await this.requestJson<RoomInvitationPreviewResponse>("POST", `${ROOM_INVITATIONS_PATH}/preview`, {
      json: body,
      ...sessionBearer(options),
    });
  }

  /**
   * accept an invitation token for the signed-in user
   * (`POST /v1/room-invitations/accept`), granting them the room.
   *
   * Requires a dashboard user session, not an API key: pass
   * `options.sessionToken` or build the client with the session token as
   * `apiKey`. A token that cannot be accepted answers 404, whatever the reason.
   */
  public async acceptRoomInvitation(
    body: RoomAcceptInvitationRequest,
    options: RoomInvitationOptions = {},
  ): Promise<AcceptedRoomInvitationResponse> {
    return await this.requestJson<AcceptedRoomInvitationResponse>("POST", `${ROOM_INVITATIONS_PATH}/accept`, {
      json: body,
      ...sessionBearer(options),
    });
  }

  /**
   * Pro only: read whether signed room readers may download originals
   * (`GET /v1/rooms/{id}/signed-original-policy`). `room_version` is the
   * value {@link setRoomSignedOriginalPolicy} sends.
   */
  public async getRoomSignedOriginalPolicy(
    roomId: string,
    options: ProjectSessionOptions = {},
  ): Promise<RoomSignedOriginalPolicyResponse> {
    await this.requireTier("pro", "getRoomSignedOriginalPolicy");
    return this.requestJson<RoomSignedOriginalPolicyResponse>(
      "GET",
      `${this.roomPath(roomId)}/signed-original-policy`,
      {
        ...this.projectSession(options),
      },
    );
  }

  /**
   * Pro only: enable or disable signed original downloads
   * (`PUT /v1/rooms/{id}/signed-original-policy`) at the room version read.
   * A stale version throws {@link PreconditionFailedError}.
   */
  public async setRoomSignedOriginalPolicy(
    roomId: string,
    body: RoomSignedOriginalPolicyRequest,
    version: number,
    options: ProjectSessionOptions = {},
  ): Promise<RoomSignedOriginalPolicyResponse> {
    await this.requireTier("pro", "setRoomSignedOriginalPolicy");
    return this.requestJson<RoomSignedOriginalPolicyResponse>(
      "PUT",
      `${this.roomPath(roomId)}/signed-original-policy`,
      {
        ...sessionBearer(options),
        json: body,
        headers: { ...this.projectSelection(options), ...ifMatch(version) },
      },
    );
  }

  /**
   * Enterprise only: read a room's publication settings
   * (`GET /v1/rooms/{id}/publication`). `room_version` is the value
   * {@link setRoomPublication} sends.
   */
  public async getRoomPublication(roomId: string): Promise<RoomPublicationResponse> {
    await this.requireTier("enterprise", "getRoomPublication");
    return this.requestJson<RoomPublicationResponse>("GET", `${this.roomPath(roomId)}/publication`);
  }

  /**
   * Enterprise only: publish or unpublish a room, optionally changing its mode
   * and download setting (`PUT /v1/rooms/{id}/publication`).
   *
   * `version` is the room version (`room_version` from
   * {@link getRoomPublication}, or the room's `version`), sent as `If-Match`; a
   * stale one throws {@link PreconditionFailedError}. The answer carries the
   * new `room_version` and, once published, the public `slug`.
   */
  public async setRoomPublication(
    roomId: string,
    body: SetRoomPublicationRequest,
    version: number,
  ): Promise<RoomPublicationResponse> {
    await this.requireTier("enterprise", "setRoomPublication");
    return this.requestJson<RoomPublicationResponse>("PUT", `${this.roomPath(roomId)}/publication`, {
      json: body,
      headers: ifMatch(version),
    });
  }

  /** Pro only: read reviewed public metadata settings and the current approval expiry. */
  public async getProRoomPublication(
    roomId: string,
    options: ProjectSessionOptions = {},
  ): Promise<ProRoomPublicationResponse> {
    await this.requireTier("pro", "getProRoomPublication");
    return this.requestJson("GET", `${this.roomPath(roomId)}/publication`, {
      ...this.projectSession(options),
      isolateTransport: true,
    });
  }

  /** Pro only: stage a reviewed metadata revision for approval, or withdraw publication. */
  public async setProRoomPublication(
    roomId: string,
    body: ProSetRoomPublicationRequest,
    version: number,
    options: ProjectSessionOptions = {},
  ): Promise<ProRoomPublicationResponse> {
    await this.requireTier("pro", "setProRoomPublication");
    return this.requestJson("PUT", `${this.roomPath(roomId)}/publication`, {
      ...sessionBearer(options),
      isolateTransport: true,
      retryUncertainWrite: false,
      headers: { ...this.projectSelection(options), ...ifMatch(version) },
      json: body,
    });
  }

  /** Pro only: approve exactly the staged generation and revision for 24 hours. */
  public async approveProRoomPublication(
    roomId: string,
    body: ProApproveRoomPublicationRequest,
    version: number,
    options: ProjectSessionOptions = {},
  ): Promise<ProRoomPublicationResponse> {
    await this.requireTier("pro", "approveProRoomPublication");
    return this.requestJson("POST", `${this.roomPath(roomId)}/publication/approval`, {
      ...sessionBearer(options),
      isolateTransport: true,
      retryUncertainWrite: false,
      headers: { ...this.projectSelection(options), ...ifMatch(version) },
      json: body,
    });
  }

  /** Pro only: read anonymous metadata and its approved publication identity. */
  public async getProPublicRoom(slug: string): Promise<ProPublicRoomMetadata<PublicRoomResponse>> {
    this.checkTier(this.target ?? this.probedTier, "pro", "getProPublicRoom");
    return this.proPublicMetadata(this.publicRoomPath(slug));
  }

  /** Pro only: list anonymous item metadata and its approved publication identity. */
  public async listProPublicRoomItems(
    slug: string,
    params: PaginationParams = {},
  ): Promise<ProPublicRoomMetadata<PublicRoomItemsResponse>> {
    this.checkTier(this.target ?? this.probedTier, "pro", "listProPublicRoomItems");
    return this.proPublicMetadata(`${this.publicRoomPath(slug)}/items`, {
      limit: params.limit,
      offset: params.offset,
    });
  }

  /**
   * Enterprise only: read a published room by its slug (`GET /public/rooms/{slug}`).
   *
   * Unauthenticated: sends no credential and no cookie, even when the client
   * has an API key. A room that is not published answers 404.
   */
  public async getPublicRoom(slug: string): Promise<PublicRoomResponse> {
    await this.requireTier("enterprise", "getPublicRoom");
    return this.requestJson<PublicRoomResponse>("GET", this.publicRoomPath(slug), { anonymous: true });
  }

  /**
   * Enterprise only: list a published room's items in room order
   * (`GET /public/rooms/{slug}/items`). Unauthenticated; each item's `item_ref`
   * is what the public content and download methods take.
   */
  public async listPublicRoomItems(slug: string, params: PaginationParams = {}): Promise<PublicRoomItemsResponse> {
    await this.requireTier("enterprise", "listPublicRoomItems");
    return this.requestJson<PublicRoomItemsResponse>("GET", `${this.publicRoomPath(slug)}/items`, {
      anonymous: true,
      params: { limit: params.limit, offset: params.offset },
    });
  }

  /**
   * Enterprise only: fetch the extraction result of a published room's item
   * (`GET /public/rooms/{slug}/items/{item_ref}/content`). Unauthenticated;
   * `result` is `null` until extraction finishes.
   */
  public async getPublicRoomItemContent(slug: string, itemRef: string): Promise<PublicRoomItemContentResponse> {
    await this.requireTier("enterprise", "getPublicRoomItemContent");
    return this.requestJson<PublicRoomItemContentResponse>("GET", `${this.publicRoomItemPath(slug, itemRef)}/content`, {
      anonymous: true,
    });
  }

  /**
   * Enterprise only: download a published room item's original file
   * (`GET /public/rooms/{slug}/items/{item_ref}/download`). Unauthenticated; raw
   * bytes, not JSON. A room that does not allow downloads answers 404.
   */
  public async downloadPublicRoomItem(slug: string, itemRef: string): Promise<Uint8Array> {
    await this.requireTier("enterprise", "downloadPublicRoomItem");
    return this.requestBytes("GET", `${this.publicRoomItemPath(slug, itemRef)}/download`, { anonymous: true });
  }

  // -- Internals ---------------------------------------------------------

  private jobWait(timeoutMs: number, signal?: AbortSignal): JobWait {
    return { deadline: Date.now() + timeoutMs, ...(signal === undefined ? {} : { signal }) };
  }

  private async sleepForJobWait(wait: JobWait, delay: number): Promise<void> {
    const remaining = remainingJobWait(wait);
    await sleepWithSignal(this.sleep, Math.min(delay, remaining), wait.signal);
    remainingJobWait(wait);
  }

  private async readJob(jobId: string, params: QueryParams, wait?: JobWait): Promise<GetJobResponse> {
    return parseJobResponse(
      await this.requestJson<unknown>("GET", `${JOBS_PATH}/${encodePathSegment(jobId)}`, {
        params,
        ...(wait === undefined ? {} : { wait }),
      }),
    );
  }

  private async pollJobBatches(
    pending: Set<string>,
    results: Map<string, Job>,
    projectId: string | undefined,
    params: QueryParams,
    wait: JobWait,
  ): Promise<void> {
    const ids = [...pending];
    for (let offset = 0; offset < ids.length; offset += MAX_JOB_STATUS_IDS) {
      const batch = ids.slice(offset, offset + MAX_JOB_STATUS_IDS);
      let body: unknown;
      try {
        body = await this.requestJson("POST", JOB_STATUS_PATH, {
          json: { job_ids: batch, ...(projectId === undefined ? {} : { project_id: projectId }) },
          wait,
        });
      } catch (error) {
        if (isUnsupportedJobStatusRoute(error)) throw new UnsupportedJobStatusRoute();
        throw error;
      }
      const terminal = terminalJobIds(batch, body);
      for (let first = 0; first < terminal.length; first += MAX_TERMINAL_READS) {
        const outcomes = await Promise.allSettled(
          terminal
            .slice(first, first + MAX_TERMINAL_READS)
            .map((id) => this.recordTerminalJob(id, pending, results, params, wait)),
        );
        const failure = outcomes.find((outcome) => outcome.status === "rejected");
        if (failure?.status === "rejected") throw failure.reason;
      }
    }
  }

  private async pollLegacyJobs(
    pending: Set<string>,
    results: Map<string, Job>,
    params: QueryParams,
    wait: JobWait,
  ): Promise<void> {
    let first = true;
    for (const id of pending) {
      if (!first) await this.sleepForJobWait(wait, LEGACY_POLL_SPACING_MS);
      first = false;
      await this.recordTerminalJob(id, pending, results, params, wait);
    }
  }

  private async recordTerminalJob(
    id: string,
    pending: Set<string>,
    results: Map<string, Job>,
    params: QueryParams,
    wait: JobWait,
  ): Promise<void> {
    const job = extractionJob(await this.readJob(id, params, wait));
    if (TERMINAL_JOB_STATUSES.includes(job.status)) {
      results.set(id, successfulJob(job));
      pending.delete(id);
    }
  }

  private async jobScope(scope: JobScopeParams, wait?: JobWait): Promise<{ project_id: string | undefined }> {
    const { projectId } = scope;
    if (projectId !== undefined) await this.requireTier("pro", "projectId", wait);
    return { project_id: projectId };
  }

  private projectHeaderName(): string {
    return Object.keys(this.headers).find((name) => name.toLowerCase() === "x-project-id") ?? "X-Project-ID";
  }

  private projectSelection(options: ProjectSelection): Record<string, string> {
    return options.projectId === undefined ? {} : { [this.projectHeaderName()]: options.projectId };
  }

  /** Send a RAG request for the credential's project, or on Pro for the one `options` selects. */
  private async ragRequest<T = unknown>(
    method: string,
    path: string,
    options: ProjectSelection,
    body?: object,
  ): Promise<T> {
    const init: RequestParts = {
      headers: this.projectSelection(options),
      // ~keep Copied before the tier check yields, so the request carries the body as it was at the call.
      ...(body === undefined ? {} : { json: { ...body } }),
    };
    if (options.projectId !== undefined) await this.requireTier("pro", "projectId");
    return this.requestJson<T>(method, path, init);
  }

  private projectSession(options: ProjectSessionOptions): Pick<RequestParts, "headers" | "bearerToken"> {
    return { headers: this.projectSelection(options), ...sessionBearer(options) };
  }

  private async proPublicMetadata<T>(path: string, params: QueryParams = {}): Promise<ProPublicRoomMetadata<T>> {
    const { body, headers, status } = await this.requestJsonWithStatus<T>("GET", path, {
      anonymous: true,
      isolateTransport: true,
      omitProjectHeader: true,
      params,
    });
    const publicationId = headers.get("x-xberg-room-publication");
    if (publicationId === null || !/^[0-9a-f]{64}$/.test(publicationId)) {
      throw new ValidationError("invalid or missing X-Xberg-Room-Publication response header", {
        status,
        body,
      });
    }
    return { metadata: body, publicationId };
  }

  /** Build `/v1/projects/{projectId}` with the id percent-encoded. */
  private projectPath(projectId: string): string {
    return `/v1/projects/${encodePathSegment(projectId)}`;
  }

  /** Build `/v1/projects/{projectId}/integrations/{integrationId}`. */
  private integrationPath(projectId: string, integrationId: string): string {
    return `${this.projectPath(projectId)}/integrations/${encodePathSegment(integrationId)}`;
  }

  private samlProviderPath(projectId: string, providerId: string): string {
    return `${this.projectPath(projectId)}/saml/providers/${encodePathSegment(providerId)}`;
  }

  /** Build `/v1/documents/{documentId}` with the id percent-encoded. */
  private documentPath(documentId: string): string {
    return `${DOCUMENTS_PATH}/${encodePathSegment(documentId)}`;
  }

  /** Build `/v1/rooms/{id}` with the id percent-encoded. */
  private roomPath(roomId: string): string {
    return `${ROOMS_PATH}/${encodePathSegment(roomId)}`;
  }

  /** Build `/v1/rooms/{id}/items/{document_id}`. */
  private roomItemPath(roomId: string, documentId: string): string {
    return `${this.roomPath(roomId)}/items/${encodePathSegment(documentId)}`;
  }

  /** Build `/v1/rooms/{id}/members/{user_id}`. */
  private roomMemberPath(roomId: string, userId: string): string {
    return `${this.roomPath(roomId)}/members/${encodePathSegment(userId)}`;
  }

  /** Build `/public/rooms/{slug}` with the slug percent-encoded. */
  private publicRoomPath(slug: string): string {
    return `${PUBLIC_ROOMS_PATH}/${encodePathSegment(slug)}`;
  }

  /** Build `/public/rooms/{slug}/items/{item_ref}`. */
  private publicRoomItemPath(slug: string, itemRef: string): string {
    return `${this.publicRoomPath(slug)}/items/${encodePathSegment(itemRef)}`;
  }

  /** Build `/v1/saved_presets/{preset_id}` with the id percent-encoded. */
  private savedPresetPath(presetId: string): string {
    return `${SAVED_PRESETS_PATH}/${encodePathSegment(presetId)}`;
  }

  /** Build `/v1/auto-tune/{id}` with the id percent-encoded. */
  private autoTunePath(autoTuneJobId: string): string {
    return `${AUTO_TUNE_PATH}/${encodePathSegment(autoTuneJobId)}`;
  }

  /** Build `/v1/tuning-profiles/{id}` with the id percent-encoded. */
  private tuningProfilePath(profileId: string): string {
    return `${TUNING_PROFILES_PATH}/${encodePathSegment(profileId)}`;
  }

  /** Build `/v1/webhooks/{webhook_id}/deliveries` with the id percent-encoded. */
  private webhookDeliveriesPath(webhookId: string): string {
    return `${WEBHOOKS_PATH}/${encodePathSegment(webhookId)}/deliveries`;
  }

  /**
   * Return the effective tier — an explicit `target` if set, else probed from
   * `/healthz` and cached after the first *successful* probe. A probe that
   * fails (missing, `null`, or unrecognised `tier`) is not cached, so the
   * next call retries instead of being stuck with a poisoned result for the
   * client's lifetime. Concurrent callers share a single in-flight probe.
   */
  private async resolveTier(wait?: JobWait): Promise<Target> {
    remainingJobWait(wait);
    if (this.target !== undefined) return this.target;
    if (this.probedTier !== undefined) return this.probedTier;
    const probe = (this.tierProbe ??= this.probeTier()
      .then((tier) => {
        this.probedTier = tier;
        return tier;
      })
      .finally(() => {
        this.tierProbe = undefined;
      }));
    return beforeJobDeadline(probe, wait);
  }

  /**
   * Issue the `/healthz` capability probe. Only `"enterprise"` and `"pro"` —
   * the tier values the specs actually declare — are accepted; anything else
   * (missing `tier`, `null`, or an unrecognised string) throws instead of
   * being treated as a usable result.
   */
  private async probeTier(): Promise<Target> {
    const body = await this.requestJson<{ tier?: unknown }>("GET", "/healthz");
    const tier = body?.tier;
    if (tier === "enterprise" || tier === "pro") {
      return tier;
    }
    throw new XbergError(
      `/healthz returned an unrecognised tier (${JSON.stringify(tier ?? null)}); expected "enterprise" or "pro"`,
      { status: 0, body },
    );
  }

  /** Throw a clear error when the connected tier does not match the required one. */
  private async requireTier(required: Target, methodName: string, wait?: JobWait): Promise<void> {
    this.checkTier(await this.resolveTier(wait), required, methodName);
  }

  private checkTier(tier: Target | undefined, required: Target, methodName: string): void {
    if (tier !== undefined && tier !== required) {
      throw new TierError(`${methodName}() is not available on the '${tier}' tier (requires the '${required}' tier)`, {
        status: 0,
        body: null,
        method: methodName,
        required,
        actual: tier,
      });
    }
  }

  private backendRequest<T>(method: string, path: string, init: RequestParts = {}): Promise<T> {
    return this.requestJson<T>(method, path, { ...init, controlPlane: true });
  }

  private backendHeaders(init: RequestParts): Record<string, string> {
    const headers = new Headers({ ...this.headers, ...init.headers });
    for (const name of CREDENTIAL_HEADERS) headers.delete(name);
    if (init.omitProjectHeader) headers.delete("X-Project-ID");
    const token = init.backendPublic ? init.sandboxToken : (init.bearerToken ?? this.controlPlaneToken);
    if (token !== undefined && token.length > 0) headers.set("Authorization", `Bearer ${token}`);
    if (init.body instanceof FormData || init.json !== undefined) headers.delete("content-type");
    return Object.fromEntries(headers);
  }

  /**
   * Data-plane headers: the client's own merged with the call's, then stripped
   * of every credential for an anonymous call, or given a per-call bearer.
   */
  private dataPlaneHeaders(init: RequestParts): Record<string, string> {
    const merged = { ...this.headers, ...init.headers };
    if (
      !init.anonymous &&
      !init.isolateTransport &&
      !init.omitProjectHeader &&
      init.bearerToken === undefined &&
      init.registrationAttemptId === undefined
    ) {
      return merged;
    }
    const headers = new Headers(merged);
    if (init.isolateTransport) headers.delete("Cookie");
    if (init.json !== undefined) headers.delete("Content-Type");
    if (init.registrationAttemptId === null) headers.delete(REGISTRATION_ATTEMPT_HEADER);
    if (typeof init.registrationAttemptId === "string") {
      headers.set(REGISTRATION_ATTEMPT_HEADER, init.registrationAttemptId);
    }
    if (init.anonymous || init.bearerToken !== undefined) {
      for (const name of CREDENTIAL_HEADERS) headers.delete(name);
    }
    if (init.omitProjectHeader) headers.delete("X-Project-ID");
    if (!init.anonymous && init.bearerToken !== undefined) {
      headers.set("Authorization", `Bearer ${init.bearerToken}`);
    }
    return Object.fromEntries(headers);
  }

  /** Issue a request, raise on non-2xx, and decode the JSON body (undefined for empty bodies). */
  private async requestJson<T = unknown>(method: string, path: string, init: RequestParts = {}): Promise<T> {
    const { body } = await this.requestJsonWithStatus<T>(method, path, init);
    return body;
  }

  /**
   * Like {@link requestJson}, but also returns the response's status and headers.
   * Used by endpoints whose 2xx responses carry different schemas per status
   * (currently only `diff`/`getDiffJob`'s `200`/`202` split).
   */
  private async requestJsonWithStatus<T = unknown>(
    method: string,
    path: string,
    init: RequestParts = {},
  ): Promise<{ status: number; body: T; headers: Headers }> {
    const response = await this.requestWithRetry(method, path, init);
    if (response.status === 204) {
      return { status: response.status, body: undefined as T, headers: response.headers };
    }
    const text = await beforeJobDeadline<string>(response.text(), init.wait);
    const body = (text.length > 0 ? JSON.parse(text) : undefined) as T;
    return { status: response.status, body, headers: response.headers };
  }

  /**
   * Open a `text/event-stream` response, deliberately bypassing
   * {@link requestWithRetry}.
   *
   * Two of that method's behaviours are wrong for a subscription. Its retry
   * loop would re-open a partly-consumed stream and redeliver every event the
   * caller already handled — indistinguishable, from the caller's side, from
   * the server sending them twice. And its `AbortSignal.timeout(timeoutMs)`
   * bounds a request/response round trip, while this response stays open for
   * the length of a crawl and is idle between events by design; the caller's
   * own `signal` is the only deadline.
   */
  private async openEventStream(path: string, signal?: AbortSignal): Promise<Response> {
    const url = `${this.baseUrl}${path}`;
    const requestInit: RequestInit = {
      method: "GET",
      headers: { ...this.headers, Accept: EVENT_STREAM_MEDIA_TYPE },
    };
    if (signal !== undefined) {
      requestInit.signal = signal;
    }

    let response: Response;
    try {
      response = await this.fetchImpl(url, requestInit);
    } catch (cause) {
      throw new XbergError(`Network error contacting ${url}`, { status: 0, body: null, cause });
    }
    if (!response.ok) {
      await raiseForStatus(response);
      throw new XbergError("Unreachable", { status: response.status, body: null });
    }
    return response;
  }

  /** Issue a request, raise on non-2xx, and return the response body as raw bytes. */
  private async requestBytes(method: string, path: string, init: RequestParts = {}): Promise<Uint8Array> {
    const response = await this.requestWithRetry(method, path, init);
    return new Uint8Array(await response.arrayBuffer());
  }

  /**
   * Issue a raw HTTP request with auth, timeout, query params, and retry
   * handling. Returns the raw (2xx) {@link Response}; non-2xx responses are
   * mapped to a thrown {@link XbergError} subclass.
   */
  private prepareRequest(method: string, init: RequestParts): RequestInit {
    const headers = init.controlPlane ? this.backendHeaders(init) : this.dataPlaneHeaders(init);
    let body: FormData | string | Uint8Array | undefined = init.body;
    if (init.json !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(init.json);
    }
    const timeoutMs = init.wait === undefined ? this.timeoutMs : Math.min(this.timeoutMs, remainingJobWait(init.wait));
    const timeoutSignal = AbortSignal.timeout(Math.ceil(timeoutMs));
    const signal = init.wait?.signal === undefined ? timeoutSignal : AbortSignal.any([timeoutSignal, init.wait.signal]);
    const requestInit: RequestInit = {
      method,
      headers,
      signal,
      ...(init.controlPlane || init.isolateTransport || init.bearerToken !== undefined
        ? ({ credentials: "omit", redirect: "manual" } as const)
        : {}),
      ...(init.anonymous ? ({ credentials: "omit" } as const) : {}),
    };
    if (body !== undefined) {
      requestInit.body = body;
    }
    return requestInit;
  }

  /**
   * Whether a response status is retryable for this request under the configured policy. A request
   * with an uncertain write outcome requires explicit opt-in for gateway-status retries.
   * Rate-limit responses stay eligible because they reject the request before admission.
   */
  private shouldRetryStatus(method: string, status: number, uncertainWrite: boolean): boolean {
    if (!this.retryOn.includes(status)) {
      return false;
    }
    return status === 429 || this.mayRepeat(method, uncertainWrite);
  }

  /** Whether a request the server may already have applied can be sent again. */
  private mayRepeat(method: string, uncertainWrite: boolean): boolean {
    return this.retryNonIdempotent || (!uncertainWrite && IDEMPOTENT_METHODS.has(method.toUpperCase()));
  }

  private async sleepBeforeRetry(interval: number, wait: JobWait | undefined, response?: Response): Promise<void> {
    const retryAfter = response === undefined ? undefined : parseRetryAfterHeader(response.headers.get("retry-after"));
    const delay = retryAfter === undefined ? interval : retryAfter * 1000;
    if (wait === undefined) await this.sleep(delay);
    else await this.sleepForJobWait(wait, delay + Math.random() * MAX_JOB_RETRY_JITTER_MS);
  }

  private recordJobCooldown(bucket: "poll" | "cancel", response: Response, interval: number): void {
    const retryAfter = parseRetryAfterHeader(response.headers.get("retry-after"));
    const delay = retryAfter === undefined ? interval : retryAfter * 1000;
    this.jobCooldownUntil[bucket] = Math.max(this.jobCooldownUntil[bucket], Date.now() + Math.max(1, delay));
  }

  private async observeJobResponse(
    dispatched: Promise<Response>,
    wait: JobWait,
    bucket: "poll" | "cancel",
    rateLimitInterval: number,
  ): Promise<Response> {
    const response = await dispatched;
    if (response.status === 429) this.recordJobCooldown(bucket, response, rateLimitInterval);
    if (wait.signal?.aborted || Date.now() >= wait.deadline) {
      void response.body?.cancel().catch(() => undefined);
    }
    return response;
  }

  private async requestWithRetry(method: string, path: string, init: RequestParts = {}): Promise<Response> {
    if (init.controlPlane && (this.target ?? this.probedTier) === "pro") {
      throw new TierError("Enterprise backend methods are not available on the 'pro' tier", {
        status: 0,
        body: null,
        method: `${method} ${path}`,
        required: "enterprise",
        actual: "pro",
      });
    }
    const origin = init.controlPlane ? this.controlPlaneBaseUrl : this.baseUrl;
    const url = `${origin}${path}${buildQueryString(init.params)}`;
    const uncertainWrite =
      init.retryUncertainWrite === false ||
      (method !== "GET" && Object.keys(init.headers ?? {}).some((name) => name.toLowerCase() === "if-match"));
    let attempt = 0;
    let interval = DEFAULT_RETRY_BACKOFF_BASE_MS;
    let rateLimitInterval = DEFAULT_RETRY_BACKOFF_BASE_MS;
    // ~keep Both POSTs are safe to replay: one only reads, the other is keyed by the caller's job ID.
    const replaySafe = path === JOB_STATUS_PATH || path.startsWith(LEXICAL_COLLECTIONS_PATH);
    const retryMethod = replaySafe ? "GET" : method;
    const jobBucket = method === "DELETE" ? "cancel" : "poll";
    let cooldownJitter: number | undefined;
    for (;;) {
      const cooldown = this.jobCooldownUntil[jobBucket] - Date.now();
      if (init.wait !== undefined && (cooldown > 0 || cooldownJitter !== undefined)) {
        cooldownJitter ??= Math.random() * MAX_JOB_RETRY_JITTER_MS;
        const delay = cooldown + cooldownJitter;
        if (delay > 0) {
          await this.sleepForJobWait(init.wait, Math.min(Math.ceil(delay), MAX_TIMER_DELAY_MS));
          continue;
        }
        cooldownJitter = undefined;
      }
      const requestInit = this.prepareRequest(method, init);

      let response: Response;
      try {
        const dispatched = this.fetchImpl(url, requestInit);
        const wait = init.wait;
        const observed =
          wait === undefined ? dispatched : this.observeJobResponse(dispatched, wait, jobBucket, rateLimitInterval);
        response = await beforeJobDeadline(observed, wait);
      } catch (cause) {
        remainingJobWait(init.wait);
        const mayResend = init.oneUseToken
          ? neverSent(cause)
          : init.retryUncertainWrite !== false &&
            !init.retryOnlyRateLimit &&
            !isUncertainSubmission(method, path) &&
            (neverSent(cause) || replaySafe || path === KEYED_EXTRACT_PATH || this.mayRepeat(method, uncertainWrite));
        if (attempt < this.retries && mayResend) {
          attempt += 1;
          await this.sleepBeforeRetry(interval, init.wait);
          interval = nextBackoffInterval(interval, this.retryBackoff);
          continue;
        }
        if (init.controlPlane) {
          throw new XbergError(`Network error contacting Enterprise control plane (${method} ${path})`, {
            status: 0,
            body: null,
          });
        }
        throw new XbergError(`Network error contacting ${url}`, { status: 0, body: null, cause });
      }

      remainingJobWait(init.wait);
      if (response.ok || (init.acceptRedirect && response.status === 303)) {
        return response;
      }

      if (init.wait !== undefined && response.status === 429) {
        if (response.body !== null) {
          // A truncated body does not invalidate the response status or Retry-After header.
          await beforeJobDeadline(
            response.body.cancel().catch(() => undefined),
            init.wait,
          );
        }
        rateLimitInterval = nextBackoffInterval(rateLimitInterval, this.retryBackoff);
        continue;
      }

      if (
        attempt < this.retries &&
        (!(init.retryOnlyRateLimit || init.oneUseToken) || response.status === 429) &&
        this.shouldRetryStatus(retryMethod, response.status, uncertainWrite)
      ) {
        attempt += 1;
        if (response.body !== null) await beforeJobDeadline(response.body.cancel(), init.wait);
        await this.sleepBeforeRetry(interval, init.wait, response);
        interval = nextBackoffInterval(interval, this.retryBackoff);
        continue;
      }

      throw await beforeJobDeadline(raiseForStatus(response), init.wait);
    }
  }
}

/** Parts accepted by the internal request engine. */
interface RequestParts {
  controlPlane?: boolean;
  /** Send no credential header and no cookie: the unauthenticated `/public/...` routes. */
  anonymous?: boolean;
  /** Replace stored credentials with this per-call bearer. */
  bearerToken?: string;
  /** Let the request body or query select the project. */
  omitProjectHeader?: boolean;
  /** Omit cookies and keep the request on its configured origin. */
  isolateTransport?: boolean;
  /** A gateway or transport failure can leave this write's outcome uncertain. */
  retryUncertainWrite?: false;
  /** Explicit attempt header, or null to strip a configured header from this request. */
  registrationAttemptId?: string | null;
  /** Retry only a response that explicitly rejected the request for rate limiting. */
  retryOnlyRateLimit?: boolean;
  /** The path carries a one-use token: resend only when nothing was sent or the server answered 429. */
  oneUseToken?: true;
  backendPublic?: boolean;
  sandboxToken?: string;
  acceptRedirect?: boolean;
  body?: FormData | string | Uint8Array;
  json?: unknown;
  headers?: Record<string, string>;
  params?: QueryParams;
  wait?: JobWait;
}

interface JobWait {
  deadline: number;
  signal?: AbortSignal;
}

class UnsupportedJobStatusRoute extends Error {}

function isUnsupportedJobStatusRoute(error: unknown): boolean {
  return (
    error instanceof XbergError &&
    ((error.status === 405 && error.code === "method_not_allowed") ||
      (error.status === 404 && error.code === "not_found" && error.message === "Not Found"))
  );
}

function remainingJobWait(wait: JobWait): number;
function remainingJobWait(wait: JobWait | undefined): number | undefined;
function remainingJobWait(wait: JobWait | undefined): number | undefined {
  if (wait === undefined) return undefined;
  wait.signal?.throwIfAborted();
  const remaining = wait.deadline - Date.now();
  if (remaining <= 0) throw jobWaitTimeoutError();
  return remaining;
}

function jobWaitTimeoutError(): TimeoutError {
  return new TimeoutError("Timed out waiting for job to reach terminal status", {
    status: 408,
    body: null,
  });
}

async function beforeJobDeadline<T>(operation: Promise<T>, wait: JobWait | undefined): Promise<T> {
  if (wait === undefined) return operation;
  const { deadline, signal } = wait;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let onAbort: (() => void) | undefined;
  try {
    const result = await Promise.race([
      operation,
      new Promise<never>((_, reject) => {
        const checkDeadline = () => {
          const remaining = deadline - Date.now();
          if (remaining <= 0) {
            reject(jobWaitTimeoutError());
          } else {
            timer = setTimeout(checkDeadline, Math.min(remaining, MAX_TIMER_DELAY_MS));
          }
        };
        checkDeadline();
        if (signal !== undefined) {
          onAbort = () => reject(signal.reason);
          if (signal.aborted) onAbort();
          else signal.addEventListener("abort", onAbort, { once: true });
        }
      }),
    ]);
    remainingJobWait(wait);
    return result;
  } catch (error) {
    remainingJobWait(wait);
    throw error;
  } finally {
    clearTimeout(timer);
    if (onAbort !== undefined) signal?.removeEventListener("abort", onAbort);
  }
}

async function sleepWithSignal(
  sleep: (ms: number) => Promise<void>,
  delay: number,
  signal?: AbortSignal,
): Promise<void> {
  if (signal === undefined) return sleep(delay);
  signal.throwIfAborted();
  let onAbort: (() => void) | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    await Promise.race([
      new Promise<never>((_, reject) => {
        onAbort = () => reject(signal.reason);
        signal.addEventListener("abort", onAbort, { once: true });
      }),
      sleep === defaultSleep
        ? new Promise<void>((resolve) => {
            timer = setTimeout(resolve, delay);
          })
        : sleep(delay),
    ]);
  } finally {
    clearTimeout(timer);
    if (onAbort !== undefined) signal.removeEventListener("abort", onAbort);
  }
}

function terminalJobIds(ids: readonly string[], body: unknown): string[] {
  const jobs = (body as { jobs?: unknown } | null)?.jobs;
  if (!Array.isArray(jobs) || jobs.length !== ids.length) {
    throw new ValidationError("Unexpected batch job status response", { status: 200, body });
  }
  return ids.filter((id, index) => {
    const row: unknown = jobs[index];
    if (
      typeof row !== "object" ||
      row === null ||
      !("id" in row) ||
      row.id !== id ||
      !("status" in row) ||
      (typeof row.status !== "string" && row.status !== null)
    ) {
      throw new ValidationError("Unexpected batch job status entry", { status: 200, body });
    }
    if (row.status === null)
      throw new NotFoundError(`Job not found: ${id}`, { status: 404, code: "job_not_found", body: null });
    if (!KNOWN_JOB_STATUSES.has(row.status))
      throw new ValidationError("Unexpected batch job status", { status: 200, body });
    return TERMINAL_STATUSES.has(row.status);
  });
}

function canonicalJobId(id: string): string {
  if (id.length === 32 && /^[a-f0-9]{32}$/i.test(id)) {
    return id.toLowerCase().replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, "$1-$2-$3-$4-$5");
  }
  const urnPrefix = "urn:uuid:";
  let hyphenated = id.toLowerCase();
  if (hyphenated.startsWith(urnPrefix)) hyphenated = hyphenated.slice(urnPrefix.length);
  else if (hyphenated.startsWith("{") && hyphenated.endsWith("}")) hyphenated = hyphenated.slice(1, -1);
  return hyphenated.length === 36 && /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(hyphenated) ? hyphenated : id;
}

function extractionJob(job: GetJobResponse): Job {
  if (job.job_type !== "extraction") {
    throw new ValidationError("expected extraction job, received crawl job", {
      status: 200,
      body: job,
    });
  }
  return job;
}

function successfulJob(job: Job): Job {
  const { error, id, status } = job;
  if (SUCCESS_JOB_STATUSES.includes(status)) return job;
  const reason = error ? `: ${error}` : "";
  throw new XbergError(`Job ${id} ended with status ${status}${reason}`, { status: 200, body: job });
}

// Codes Node reports when the connection was never established, so no request bytes left the client.
const NEVER_SENT_CODES = new Set(["ECONNREFUSED", "ENOTFOUND", "EAI_AGAIN", "UND_ERR_CONNECT_TIMEOUT"]);

function neverSent(cause: unknown): boolean {
  const code = (cause as { cause?: { code?: unknown } } | null | undefined)?.cause?.code;
  return typeof code === "string" && NEVER_SENT_CODES.has(code);
}

function isUncertainSubmission(method: string, path: string): boolean {
  return method === "POST" && (path === "/v1/extract" || path === "/v1/extract/registered");
}

/**
 * Build the pending {@link Job} records for an extraction submission.
 *
 * Both extraction routes answer with job IDs alone, so the rest of each record is
 * synthesized from what was submitted; `mime_type` is the type the file was uploaded under.
 */
function pendingJobs(parts: readonly { blob: Blob; filename: string }[], body: ExtractResponse): Job[] {
  const jobIds = body.job_ids ?? [];
  const now = new Date().toISOString();
  return parts.map(({ blob, filename }, index) => {
    const id = jobIds[index];
    if (id === undefined) {
      throw new XbergError(`Server returned ${jobIds.length} job IDs for ${parts.length} files`, {
        status: 500,
        body,
      });
    }
    return {
      id,
      filename,
      mime_type: blob.type.length > 0 ? blob.type : OCTET_STREAM_MEDIA_TYPE,
      status: "pending",
      created_at: now,
    };
  });
}

/** The `If-Match` header a room write sends: the room version, quoted as an entity tag. */
function ifMatch(version: number): Record<string, string> {
  if (!Number.isSafeInteger(version) || version < 0) {
    throw new ValidationError(`Room version must be a non-negative integer, got ${String(version)}`, {
      status: 0,
      body: null,
    });
  }
  return { "If-Match": `"${version}"` };
}

/** The `X-Collection-ID` header a ranked document search sends, when the caller pinned a collection. */
function collectionSelection(options: RankedDocumentOptions): Record<string, string> {
  return options.collectionId === undefined ? {} : { "X-Collection-ID": options.collectionId };
}

/** The per-call bearer an invitation route sends, when the caller supplied a session token. */
function sessionBearer(options: RoomInvitationOptions): Pick<RequestParts, "bearerToken"> {
  if (options.sessionToken === undefined) {
    return {};
  }
  return { bearerToken: requiredSessionToken(options.sessionToken) };
}

function isNonNilUuid(value: unknown): value is string {
  return (
    typeof value === "string" &&
    /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value) &&
    value !== "00000000-0000-0000-0000-000000000000"
  );
}

function requiredAttemptId(value: string): string {
  if (!isNonNilUuid(value)) {
    throw new ValidationError("registration attempt ID must be a non-nil UUID", { status: 0, body: null });
  }
  return value.toLowerCase();
}

function checkedRegistrationReceipt(
  receipt: RegistrationAttemptResponse,
  expectedId?: string,
): RegistrationAttemptResponse {
  if (
    !isNonNilUuid(receipt?.attempt_id) ||
    !isNonNilUuid(receipt.job_id) ||
    typeof receipt.expires_at !== "string" ||
    !Number.isFinite(Date.parse(receipt.expires_at)) ||
    !["pending", "accepted", "accepted_unavailable"].includes(receipt.status) ||
    (expectedId !== undefined && receipt.attempt_id.toLowerCase() !== expectedId)
  ) {
    throw new ValidationError("invalid or mismatched registration receipt", { status: 200, body: receipt });
  }
  return receipt;
}

function requiredSessionToken(token: string): string {
  if (typeof token !== "string" || token.trim().length === 0) {
    throw new ValidationError("sessionToken must not be blank", { status: 0, body: null });
  }
  return token;
}

function decodeEnterpriseHealth(payload: unknown): EnterpriseHealthResponse {
  if (typeof payload !== "object" || payload === null || Array.isArray(payload)) {
    throw new ValidationError("unexpected /healthz response shape", { status: 200, body: payload });
  }
  const record = payload as Record<string, unknown>;
  return {
    ...record,
    status: typeof record["status"] === "string" ? record["status"] : "",
    tier: typeof record["tier"] === "string" ? record["tier"] : "",
    rag: decodeHealthFeature(record["rag"]),
    auto_tune: decodeHealthFeature(record["auto_tune"]),
    data_rooms: decodeHealthFeature(record["data_rooms"]),
  };
}

function decodeHealthFeature(value: unknown): EnterpriseHealthFeature {
  if (typeof value !== "object" || value === null) {
    return { enabled: false };
  }
  return { ...value, enabled: (value as Record<string, unknown>)["enabled"] === true };
}

function parseJobResponse(payload: unknown): GetJobResponse {
  if (typeof payload !== "object" || payload === null || Array.isArray(payload)) {
    throw new ValidationError("unexpected job response shape", { status: 200, body: payload });
  }
  const record = payload as Record<string, unknown>;
  if (!("job_type" in record) && typeof record["filename"] === "string") {
    return { ...record, job_type: "extraction" } as GetJobResponse;
  }
  if (record["job_type"] === "extraction" || record["job_type"] === "crawl") {
    return record as GetJobResponse;
  }
  throw new ValidationError("unexpected job_type", { status: 200, body: payload });
}

/**
 * Pair a diff response's status code with its body to build the
 * {@link DiffResult} union `diff`/`getDiffJob` return. `202` is the only
 * status carrying {@link DiffAsyncAccepted}; everything else (in practice
 * only `200`) carries the computed {@link DiffResponse}.
 */
function toDiffResult(status: number, body: DiffResponse | DiffAsyncAccepted): DiffResult {
  if (status === 202) {
    return { status: 202, body: body as DiffAsyncAccepted };
  }
  return { status: 200, body: body as DiffResponse };
}

/**
 * Serialize a value with object keys sorted, so two configs that differ only in
 * key order compare equal when {@link appendPerFileConfigs} looks for a conflict.
 * Only ever used for that comparison — the value actually appended to the form is
 * a plain `JSON.stringify`, matching the `options` and `webhook` parts.
 */
function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) {
    return `[${value.map((entry) => canonicalJson(entry)).join(",")}]`;
  }
  if (typeof value === "object" && value !== null) {
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, entry]) => entry !== undefined)
      .sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0));
    return `{${entries.map(([key, entry]) => `${JSON.stringify(key)}:${canonicalJson(entry)}`).join(",")}}`;
  }
  return JSON.stringify(value) ?? "null";
}

/**
 * Append one `config-<filename>` part per document carrying a per-file override.
 *
 * Appended after the `file`, `options` and `webhook` parts, and skipped entirely
 * when `configs` is undefined, so a request without overrides is byte-identical
 * to one built before this existed.
 *
 * The part is keyed on the filename, mirroring the `document_id-<filename>`
 * convention. Two documents submitted under the same filename therefore have one
 * slot for two overrides: rather than let the later `append` win and lose the
 * other with no signal, that case throws and names the file.
 */
function appendPerFileConfigs(
  form: FormData,
  filenames: readonly string[],
  configs: readonly (FileExtractionConfig | null)[] | undefined,
): void {
  if (configs === undefined) {
    return;
  }
  if (configs.length !== filenames.length) {
    throw new XbergError(
      `configs has ${configs.length} entries but ${filenames.length} files were supplied; ` +
        "pass exactly one entry per file (null for no override)",
      { status: 400, body: null },
    );
  }
  const seen = new Map<string, string>();
  filenames.forEach((filename, index) => {
    const config = configs[index] ?? null;
    const canonical = canonicalJson(config);
    const prior = seen.get(filename);
    if (prior !== undefined && prior !== canonical) {
      throw new XbergError(
        `per-file config conflict for "${filename}": the same filename appears more than once in ` +
          "this batch with different configs, but a multipart request carries at most one config " +
          "part per filename. Give the copies distinct filenames.",
        { status: 400, body: null },
      );
    }
    if (prior === undefined && config !== null) {
      form.append(`config-${filename}`, JSON.stringify(config));
    }
    seen.set(filename, canonical);
  });
}

/** Parse one SSE frame payload into the `kind`-discriminated {@link CrawlEvent} it names. */
function parseCrawlEvent(payload: string): CrawlEvent {
  let body: unknown;
  try {
    body = JSON.parse(payload);
  } catch (cause) {
    throw new XbergError(`Crawl event stream sent a non-JSON frame: ${payload}`, {
      status: 0,
      body: payload,
      cause,
    });
  }
  const kind = (body as { kind?: unknown } | null)?.kind;
  if (typeof kind !== "string" || !CRAWL_EVENT_KINDS.has(kind)) {
    throw new XbergError(`Crawl event stream sent an unrecognised kind (${JSON.stringify(kind ?? null)})`, {
      status: 0,
      body,
    });
  }
  return body as CrawlEvent;
}

/**
 * Drive one crawl-event subscription: open it, decode its frames, and cancel
 * the response body on every exit path.
 *
 * `open` is a thunk rather than an already-opened `Response` so that a caller
 * who never iterates opens nothing — the tier gate and the request both live
 * inside the generator. The `finally` runs when the consumer `break`s or
 * `return`s out of its `for await` as much as when the stream ends, which is
 * what makes the subscription cancellable without a separate handle.
 */
async function* iterateCrawlEvents(open: () => Promise<Response>): AsyncGenerator<CrawlEvent> {
  const response = await open();
  if (response.body === null) {
    throw new XbergError("Crawl event stream response carried no body", {
      status: response.status,
      body: null,
    });
  }
  const reader = response.body.getReader();
  const text = new TextDecoder();
  const frames = new EventStreamDecoder();
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) {
        return;
      }
      for (const payload of frames.push(text.decode(value, { stream: true }))) {
        yield parseCrawlEvent(payload);
      }
    }
  } finally {
    // Never let a teardown failure mask the error that caused the teardown.
    await reader.cancel().catch(() => undefined);
  }
}

/** Backwards-compatible factory returning the low-level `openapi-fetch` client. */
export interface CreateClientOptions {
  baseUrl: string;
  apiKey?: string;
  headers?: Record<string, string>;
  fetch?: typeof fetch;
}

export function createClient(options: CreateClientOptions): XbergRawClient {
  const headers: Record<string, string> = {
    "User-Agent": USER_AGENT,
    ...options.headers,
  };
  if (options.apiKey !== undefined) {
    headers["Authorization"] = `Bearer ${options.apiKey}`;
  }
  return createOpenApiClient<paths>({
    baseUrl: resolveBaseUrl(options.baseUrl, undefined),
    headers,
    ...(options.fetch !== undefined ? { fetch: options.fetch } : {}),
  });
}

function sandboxForm(params: PublicSandboxExtractParams): FormData {
  if (params.file === undefined && !(params.mode === "web" && params.url !== undefined && params.url.length > 0)) {
    throw new XbergError("Sandbox extraction requires a file or web mode with a URL", { status: 400, body: null });
  }
  const form = new FormData();
  if (params.file !== undefined) {
    const { blob, filename } = toBlob(params.file);
    form.append("file", blob, filename);
  }
  for (const name of ["mode", "preset", "url"] as const) {
    const value = params[name];
    if (value !== undefined) form.append(name, value);
  }
  return form;
}

function prepareDocumentLineage(
  filenames: readonly string[],
  ids: readonly (string | null)[] | undefined,
): Map<string, string> {
  const fields = new Map<string, string>();
  if (ids === undefined) return fields;
  if (ids.length !== filenames.length)
    throw new XbergError("documentIds must contain one entry per file", { status: 400, body: null });
  const seen = new Map<string, string | null>();
  for (const [index, filename] of filenames.entries()) {
    const id = ids[index];
    if (
      id !== null &&
      (typeof id !== "string" || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id))
    ) {
      throw new XbergError("documentIds must contain UUID strings or null", { status: 400, body: null });
    }
    const canonical = id === null ? null : id.toLowerCase();
    if (seen.has(filename) && seen.get(filename) !== canonical)
      throw new XbergError("Conflicting document IDs for the same filename", { status: 400, body: null });
    seen.set(filename, canonical);
    if (canonical !== null) fields.set(filename, canonical);
  }
  return fields;
}
