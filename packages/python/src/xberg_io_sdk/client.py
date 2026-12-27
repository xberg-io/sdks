"""High-level dual-target client for the Xberg Enterprise and Xberg Pro HTTP APIs.

One :class:`XbergClient` (and its async twin :class:`AsyncXbergClient`) speaks to
either product. The shared surface — extraction, jobs (including job results and
rendered page images), audit, managed presets, saved presets, auto-tune, tuning
profiles, the RAG API, presigned uploads, usage, enrichment, and the crawl-event
stream — is written once and carries no tier gate. Tier-specific methods are
capability-gated: they probe the
connected instance (``GET /healthz``'s ``tier``, or an explicit ``target``) and
raise a clear error instead of a raw 404 when invoked against the wrong tier.

Both products authenticate identically: ``Authorization: Bearer {api_key}`` —
Enterprise uses a ``kz_`` project key, Pro accepts a ``kz_`` key or an OIDC
session JWT. Both products are self-hosted and require the deployment's
``base_url``.

Enterprise splits into two binaries — the data plane ``base_url`` addresses and
a control plane (projects, API keys, integrations) on its own origin — while Pro
serves both from one. ``control_plane_base_url`` records the origin of the
second and defaults to ``base_url``. Backend operations use ``control_plane_token``
when supplied, otherwise the API key; public sandbox OIDC tokens are passed
separately as ``sandbox_token``.
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import re
import secrets
import threading
import time
from collections.abc import Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, BinaryIO, Generic, Literal, Protocol, TypeAlias, TypeVar, cast
from urllib.parse import quote
from uuid import UUID

import httpx
from typing_extensions import override

from xberg_io_sdk._generated_api.models.accepted_invitation_response import AcceptedInvitationResponse
from xberg_io_sdk._generated_api.models.auto_tune_capabilities_response import AutoTuneCapabilitiesResponse
from xberg_io_sdk._generated_api.models.auto_tune_job_status import AutoTuneJobStatus
from xberg_io_sdk._generated_api.models.auto_tune_result import AutoTuneResult
from xberg_io_sdk._generated_api.models.confirm_upload_response import ConfirmUploadResponse
from xberg_io_sdk._generated_api.models.crawl_event_v1_type_0 import CrawlEventV1Type0
from xberg_io_sdk._generated_api.models.crawl_event_v1_type_1 import CrawlEventV1Type1
from xberg_io_sdk._generated_api.models.crawl_event_v1_type_2 import CrawlEventV1Type2
from xberg_io_sdk._generated_api.models.crawl_event_v1_type_3 import CrawlEventV1Type3
from xberg_io_sdk._generated_api.models.create_auto_tune_job_response import CreateAutoTuneJobResponse
from xberg_io_sdk._generated_api.models.create_document_async_response import CreateDocumentAsyncResponse
from xberg_io_sdk._generated_api.models.create_saved_preset_response import CreateSavedPresetResponse
from xberg_io_sdk._generated_api.models.enrich_job_status_type_0 import EnrichJobStatusType0
from xberg_io_sdk._generated_api.models.enrich_job_status_type_1 import EnrichJobStatusType1
from xberg_io_sdk._generated_api.models.enrich_job_status_type_2 import EnrichJobStatusType2
from xberg_io_sdk._generated_api.models.enrich_job_submitted import EnrichJobSubmitted
from xberg_io_sdk._generated_api.models.extraction_job_response import ExtractionJobResponse
from xberg_io_sdk._generated_api.models.extraction_options import ExtractionOptions
from xberg_io_sdk._generated_api.models.file_extraction_config import FileExtractionConfig
from xberg_io_sdk._generated_api.models.get_job_response_variant_0 import GetJobResponseVariant0
from xberg_io_sdk._generated_api.models.get_job_response_variant_1 import GetJobResponseVariant1
from xberg_io_sdk._generated_api.models.invitation_preview_response import InvitationPreviewResponse
from xberg_io_sdk._generated_api.models.item_content_response import ItemContentResponse
from xberg_io_sdk._generated_api.models.job_result import JobResult
from xberg_io_sdk._generated_api.models.job_status import JOB_STATUS_VALUES
from xberg_io_sdk._generated_api.models.list_auto_tune_jobs_response import ListAutoTuneJobsResponse
from xberg_io_sdk._generated_api.models.list_extraction_events_response import ListExtractionEventsResponse
from xberg_io_sdk._generated_api.models.list_items_response import ListItemsResponse
from xberg_io_sdk._generated_api.models.list_managed_embedding_presets_response import (
    ListManagedEmbeddingPresetsResponse,
)
from xberg_io_sdk._generated_api.models.list_project_documents_response import ListProjectDocumentsResponse
from xberg_io_sdk._generated_api.models.list_rag_documents_response import ListRagDocumentsResponse
from xberg_io_sdk._generated_api.models.list_room_eligible_members_response import ListRoomEligibleMembersResponse
from xberg_io_sdk._generated_api.models.list_room_invitations_response import ListRoomInvitationsResponse
from xberg_io_sdk._generated_api.models.list_room_links_response import ListRoomLinksResponse
from xberg_io_sdk._generated_api.models.list_room_members_response import ListRoomMembersResponse
from xberg_io_sdk._generated_api.models.list_rooms_response import ListRoomsResponse
from xberg_io_sdk._generated_api.models.list_saved_presets_response import ListSavedPresetsResponse
from xberg_io_sdk._generated_api.models.list_tuning_profiles_response import ListTuningProfilesResponse
from xberg_io_sdk._generated_api.models.list_webhook_deliveries_response import ListWebhookDeliveriesResponse
from xberg_io_sdk._generated_api.models.preset_detail import PresetDetail
from xberg_io_sdk._generated_api.models.preset_suggestion_draft_response import PresetSuggestionDraftResponse
from xberg_io_sdk._generated_api.models.preset_summary import PresetSummary
from xberg_io_sdk._generated_api.models.presign_upload_response import PresignUploadResponse
from xberg_io_sdk._generated_api.models.project_extraction_config_response import ProjectExtractionConfigResponse
from xberg_io_sdk._generated_api.models.public_item_content_response import PublicItemContentResponse
from xberg_io_sdk._generated_api.models.public_items_response import PublicItemsResponse
from xberg_io_sdk._generated_api.models.public_room_response import PublicRoomResponse
from xberg_io_sdk._generated_api.models.publication_response import PublicationResponse
from xberg_io_sdk._generated_api.models.rag_job_status_response import RagJobStatusResponse
from xberg_io_sdk._generated_api.models.ranked_availability import RankedAvailability
from xberg_io_sdk._generated_api.models.redact_text_response import RedactTextResponse
from xberg_io_sdk._generated_api.models.reorder_items_response import ReorderItemsResponse
from xberg_io_sdk._generated_api.models.retrieve_response import RetrieveResponse
from xberg_io_sdk._generated_api.models.room_invitation_response import RoomInvitationResponse
from xberg_io_sdk._generated_api.models.room_item_response import RoomItemResponse
from xberg_io_sdk._generated_api.models.room_link_access_response import RoomLinkAccessResponse
from xberg_io_sdk._generated_api.models.room_link_response import RoomLinkResponse
from xberg_io_sdk._generated_api.models.room_member_response import RoomMemberResponse
from xberg_io_sdk._generated_api.models.room_response import RoomResponse
from xberg_io_sdk._generated_api.models.saved_preset_detail import SavedPresetDetail
from xberg_io_sdk._generated_api.models.saved_suggestion_baseline_response import SavedSuggestionBaselineResponse
from xberg_io_sdk._generated_api.models.suggestion_models_response import SuggestionModelsResponse
from xberg_io_sdk._generated_api.models.text_redaction_capabilities import TextRedactionCapabilities
from xberg_io_sdk._generated_api.models.tuning_profile_detail import TuningProfileDetail
from xberg_io_sdk._generated_api.models.update_saved_preset_response import UpdateSavedPresetResponse
from xberg_io_sdk._generated_api.models.webhook_delivery_detail_response import WebhookDeliveryDetailResponse
from xberg_io_sdk._generated_backend.models.analytics_response import AnalyticsResponse as BackendAnalyticsResponse
from xberg_io_sdk._generated_backend.models.auth_config_response import AuthConfigResponse as BackendAuthConfigResponse
from xberg_io_sdk._generated_backend.models.begin_connect_response import (
    BeginConnectResponse as BackendBeginConnectResponse,
)
from xberg_io_sdk._generated_backend.models.create_api_key_response import (
    CreateApiKeyResponse as BackendCreateApiKeyResponse,
)
from xberg_io_sdk._generated_backend.models.create_invitation_response import (
    CreateInvitationResponse as BackendCreateInvitationResponse,
)
from xberg_io_sdk._generated_backend.models.create_scim_connection_response import (
    CreateScimConnectionResponse as BackendCreateScimConnectionResponse,
)
from xberg_io_sdk._generated_backend.models.health_response import HealthResponse as BackendHealthResponse
from xberg_io_sdk._generated_backend.models.integration_response import (
    IntegrationResponse as BackendIntegrationResponse,
)
from xberg_io_sdk._generated_backend.models.integration_sync_response import (
    IntegrationSyncResponse as BackendIntegrationSyncResponse,
)
from xberg_io_sdk._generated_backend.models.list_api_keys_response import (
    ListApiKeysResponse as BackendListApiKeysResponse,
)
from xberg_io_sdk._generated_backend.models.list_audit_entries_response import (
    ListAuditEntriesResponse as BackendListAuditEntriesResponse,
)
from xberg_io_sdk._generated_backend.models.list_documents_response import (
    ListDocumentsResponse as BackendListDocumentsResponse,
)
from xberg_io_sdk._generated_backend.models.list_integrations_response import (
    ListIntegrationsResponse as BackendListIntegrationsResponse,
)
from xberg_io_sdk._generated_backend.models.list_invitations_response import (
    ListInvitationsResponse as BackendListInvitationsResponse,
)
from xberg_io_sdk._generated_backend.models.list_members_response import (
    ListMembersResponse as BackendListMembersResponse,
)
from xberg_io_sdk._generated_backend.models.list_project_roles_response import (
    ListProjectRolesResponse as BackendListProjectRolesResponse,
)
from xberg_io_sdk._generated_backend.models.list_projects_response import (
    ListProjectsResponse as BackendListProjectsResponse,
)
from xberg_io_sdk._generated_backend.models.list_scim_admin_groups_response import (
    ListScimAdminGroupsResponse as BackendListScimAdminGroupsResponse,
)
from xberg_io_sdk._generated_backend.models.list_scim_connections_response import (
    ListScimConnectionsResponse as BackendListScimConnectionsResponse,
)
from xberg_io_sdk._generated_backend.models.list_webhook_deliveries_response import (
    ListWebhookDeliveriesResponse as BackendListWebhookDeliveriesResponse,
)
from xberg_io_sdk._generated_backend.models.list_webhooks_response import (
    ListWebhooksResponse as BackendListWebhooksResponse,
)
from xberg_io_sdk._generated_backend.models.login_response import LoginResponse as BackendLoginResponse
from xberg_io_sdk._generated_backend.models.member_response import MemberResponse as BackendMemberResponse
from xberg_io_sdk._generated_backend.models.project_response import ProjectResponse as BackendProjectResponse
from xberg_io_sdk._generated_backend.models.project_role_response import (
    ProjectRoleResponse as BackendProjectRoleResponse,
)
from xberg_io_sdk._generated_backend.models.rag_config_response import RagConfigResponse as BackendRagConfigResponse
from xberg_io_sdk._generated_backend.models.readiness_response import ReadinessResponse as BackendReadinessResponse
from xberg_io_sdk._generated_backend.models.rebind_project_response import (
    RebindProjectResponse as BackendRebindProjectResponse,
)
from xberg_io_sdk._generated_backend.models.retry_webhook_delivery_response import (
    RetryWebhookDeliveryResponse as BackendRetryWebhookDeliveryResponse,
)
from xberg_io_sdk._generated_backend.models.saml_connection_test_started import SamlConnectionTestStarted
from xberg_io_sdk._generated_backend.models.saml_connection_test_status import SamlConnectionTestStatus
from xberg_io_sdk._generated_backend.models.saml_domain_response import SamlDomainResponse as BackendSamlDomainResponse
from xberg_io_sdk._generated_backend.models.saml_provider_response import (
    SamlProviderResponse as BackendSamlProviderResponse,
)
from xberg_io_sdk._generated_backend.models.sandbox_extract_response import (
    SandboxExtractResponse as BackendSandboxExtractResponse,
)
from xberg_io_sdk._generated_backend.models.scim_connection_response import (
    ScimConnectionResponse as BackendScimConnectionResponse,
)
from xberg_io_sdk._generated_backend.models.usage_response import UsageResponse as BackendUsageResponse
from xberg_io_sdk._generated_backend.models.user_profile_response import (
    UserProfileResponse as BackendUserProfileResponse,
)
from xberg_io_sdk._generated_backend.models.webhook_delivery_detail_response import (
    WebhookDeliveryDetailResponse as BackendWebhookDeliveryDetailResponse,
)
from xberg_io_sdk._generated_backend.models.webhook_response import WebhookResponse as BackendWebhookResponse
from xberg_io_sdk._generated_backend.models.webhook_test_response import (
    WebhookTestResponse as BackendWebhookTestResponse,
)
from xberg_io_sdk._generated_pro.models.begin_o_auth_response import BeginOAuthResponse
from xberg_io_sdk._generated_pro.models.classification_capabilities import ClassificationCapabilities
from xberg_io_sdk._generated_pro.models.create_api_key_response import CreateApiKeyResponse
from xberg_io_sdk._generated_pro.models.create_invitation_response import (
    CreateInvitationResponse as ProCreateInvitationResponse,
)
from xberg_io_sdk._generated_pro.models.document_submission import DocumentSubmission
from xberg_io_sdk._generated_pro.models.document_version_entry import DocumentVersionEntry
from xberg_io_sdk._generated_pro.models.dxf_metadata import DxfMetadata
from xberg_io_sdk._generated_pro.models.geo_json_metadata import GeoJsonMetadata
from xberg_io_sdk._generated_pro.models.gml_metadata import GmlMetadata
from xberg_io_sdk._generated_pro.models.gpx_metadata import GpxMetadata
from xberg_io_sdk._generated_pro.models.health_response import HealthResponse as ProHealthResponse
from xberg_io_sdk._generated_pro.models.ifc_metadata import IfcMetadata
from xberg_io_sdk._generated_pro.models.iges_metadata import IgesMetadata
from xberg_io_sdk._generated_pro.models.integration_response import IntegrationResponse
from xberg_io_sdk._generated_pro.models.integration_sync_response import IntegrationSyncResponse
from xberg_io_sdk._generated_pro.models.item_content_response import ItemContentResponse as ProItemContentResponse
from xberg_io_sdk._generated_pro.models.job_page_inventory import JobPageInventory
from xberg_io_sdk._generated_pro.models.job_status import JOB_STATUS_VALUES as PRO_JOB_STATUS_VALUES
from xberg_io_sdk._generated_pro.models.license_info_response import LicenseInfoResponse
from xberg_io_sdk._generated_pro.models.list_api_keys_response import ListApiKeysResponse
from xberg_io_sdk._generated_pro.models.list_documents_response import ListDocumentsResponse
from xberg_io_sdk._generated_pro.models.list_invitations_response import (
    ListInvitationsResponse as ProListInvitationsResponse,
)
from xberg_io_sdk._generated_pro.models.list_members_response import ListMembersResponse as ProListMembersResponse
from xberg_io_sdk._generated_pro.models.list_project_roles_response import (
    ListProjectRolesResponse as ProListProjectRolesResponse,
)
from xberg_io_sdk._generated_pro.models.list_projects_response import ListProjectsResponse
from xberg_io_sdk._generated_pro.models.member_response import MemberResponse as ProMemberResponse
from xberg_io_sdk._generated_pro.models.pro_integration_list_response import (
    ProIntegrationListResponse as ListIntegrationsResponse,
)
from xberg_io_sdk._generated_pro.models.pro_publication_response import ProPublicationResponse
from xberg_io_sdk._generated_pro.models.project_invitation_capabilities_response import (
    ProjectInvitationCapabilitiesResponse,
)
from xberg_io_sdk._generated_pro.models.project_response import ProjectResponse
from xberg_io_sdk._generated_pro.models.project_role_response import ProjectRoleResponse as ProProjectRoleResponse
from xberg_io_sdk._generated_pro.models.ranked_document_response import RankedDocumentResponse
from xberg_io_sdk._generated_pro.models.registration_attempt_response import RegistrationAttemptResponse
from xberg_io_sdk._generated_pro.models.shapefile_metadata import ShapefileMetadata
from xberg_io_sdk._generated_pro.models.signed_original_policy_response import SignedOriginalPolicyResponse
from xberg_io_sdk.errors import (
    NotFoundError,
    TierError,
    ValidationError,
    XbergError,
    parse_retry_after,
    raise_for_status,
)
from xberg_io_sdk.errors import TimeoutError as ClientTimeoutError

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator, Generator, Iterable, Iterator, Sequence
    from types import TracebackType
    from typing import Self

    from xberg_io_sdk._generated_api.models.add_item_request import AddItemRequest
    from xberg_io_sdk._generated_api.models.add_member_request import AddMemberRequest
    from xberg_io_sdk._generated_api.models.confirm_upload_request import ConfirmUploadRequest
    from xberg_io_sdk._generated_api.models.create_auto_tune_job_request import CreateAutoTuneJobRequest
    from xberg_io_sdk._generated_api.models.create_room_link_request import CreateRoomLinkRequest
    from xberg_io_sdk._generated_api.models.create_room_request import CreateRoomRequest
    from xberg_io_sdk._generated_api.models.create_saved_preset_request import CreateSavedPresetRequest
    from xberg_io_sdk._generated_api.models.enrich_text_request import EnrichTextRequest
    from xberg_io_sdk._generated_api.models.extraction_config import ExtractionConfig
    from xberg_io_sdk._generated_api.models.lexical_document_submission import LexicalDocumentSubmission
    from xberg_io_sdk._generated_api.models.preset_suggestion_request import PresetSuggestionRequest
    from xberg_io_sdk._generated_api.models.presign_upload_request import PresignUploadRequest
    from xberg_io_sdk._generated_api.models.promote_profile_request import PromoteProfileRequest
    from xberg_io_sdk._generated_api.models.ranked_request import RankedRequest
    from xberg_io_sdk._generated_api.models.redact_text_request import RedactTextRequest
    from xberg_io_sdk._generated_api.models.reorder_items_request import ReorderItemsRequest
    from xberg_io_sdk._generated_api.models.room_accept_invitation_request import RoomAcceptInvitationRequest
    from xberg_io_sdk._generated_api.models.room_change_role_request import RoomChangeRoleRequest
    from xberg_io_sdk._generated_api.models.room_invite_request import RoomInviteRequest
    from xberg_io_sdk._generated_api.models.room_transfer_ownership_request import RoomTransferOwnershipRequest
    from xberg_io_sdk._generated_api.models.set_publication_request import SetPublicationRequest
    from xberg_io_sdk._generated_api.models.set_room_link_access_request import SetRoomLinkAccessRequest
    from xberg_io_sdk._generated_api.models.update_room_request_type_0 import UpdateRoomRequestType0
    from xberg_io_sdk._generated_api.models.update_room_request_type_1 import UpdateRoomRequestType1
    from xberg_io_sdk._generated_api.models.update_saved_preset_request import UpdateSavedPresetRequest
    from xberg_io_sdk._generated_backend.models.accept_invitation_request import (
        AcceptInvitationRequest as BackendAcceptInvitationRequest,
    )
    from xberg_io_sdk._generated_backend.models.assign_project_role_request import (
        AssignProjectRoleRequest as BackendAssignProjectRoleRequest,
    )
    from xberg_io_sdk._generated_backend.models.create_api_key_request import (
        CreateApiKeyRequest as BackendCreateApiKeyRequest,
    )
    from xberg_io_sdk._generated_backend.models.create_integration_request import (
        CreateIntegrationRequest as BackendCreateIntegrationRequest,
    )
    from xberg_io_sdk._generated_backend.models.create_invitation_request import (
        CreateInvitationRequest as BackendCreateInvitationRequest,
    )
    from xberg_io_sdk._generated_backend.models.create_project_request import (
        CreateProjectRequest as BackendCreateProjectRequest,
    )
    from xberg_io_sdk._generated_backend.models.create_project_role_request import (
        CreateProjectRoleRequest as BackendCreateProjectRoleRequest,
    )
    from xberg_io_sdk._generated_backend.models.create_role_bound_api_key_request import CreateRoleBoundApiKeyRequest
    from xberg_io_sdk._generated_backend.models.create_scim_connection_request import (
        CreateScimConnectionRequest as BackendCreateScimConnectionRequest,
    )
    from xberg_io_sdk._generated_backend.models.create_webhook_request import (
        CreateWebhookRequest as BackendCreateWebhookRequest,
    )
    from xberg_io_sdk._generated_backend.models.login_request import LoginRequest as BackendLoginRequest
    from xberg_io_sdk._generated_backend.models.rebind_project_request import (
        RebindProjectRequest as BackendRebindProjectRequest,
    )
    from xberg_io_sdk._generated_backend.models.replace_scim_group_roles_request import (
        ReplaceScimGroupRolesRequest as BackendReplaceScimGroupRolesRequest,
    )
    from xberg_io_sdk._generated_backend.models.saml_attribute_mapping import SamlAttributeMapping
    from xberg_io_sdk._generated_backend.models.saml_domain_request import SamlDomainRequest as BackendSamlDomainRequest
    from xberg_io_sdk._generated_backend.models.saml_provider_request import (
        SamlProviderRequest as BackendSamlProviderRequest,
    )
    from xberg_io_sdk._generated_backend.models.set_integration_sync_request import (
        SetIntegrationSyncRequest as BackendSetIntegrationSyncRequest,
    )
    from xberg_io_sdk._generated_backend.models.set_rag_config_request import (
        SetRagConfigRequest as BackendSetRagConfigRequest,
    )
    from xberg_io_sdk._generated_backend.models.update_member_role_request import (
        UpdateMemberRoleRequest as BackendUpdateMemberRoleRequest,
    )
    from xberg_io_sdk._generated_backend.models.update_project_request import (
        UpdateProjectRequest as BackendUpdateProjectRequest,
    )
    from xberg_io_sdk._generated_backend.models.update_project_role_request import (
        UpdateProjectRoleRequest as BackendUpdateProjectRoleRequest,
    )
    from xberg_io_sdk._generated_backend.models.update_user_profile_request import (
        UpdateUserProfileRequest as BackendUpdateUserProfileRequest,
    )
    from xberg_io_sdk._generated_backend.models.update_webhook_request import (
        UpdateWebhookRequest as BackendUpdateWebhookRequest,
    )
    from xberg_io_sdk._generated_pro.models.accept_invitation_request import (
        AcceptInvitationRequest as ProAcceptInvitationRequest,
    )
    from xberg_io_sdk._generated_pro.models.approve_publication_request import ApprovePublicationRequest
    from xberg_io_sdk._generated_pro.models.bind_integration_rag_target_request import BindIntegrationRagTargetRequest
    from xberg_io_sdk._generated_pro.models.create_api_key_request import CreateApiKeyRequest
    from xberg_io_sdk._generated_pro.models.create_integration_request import CreateIntegrationRequest
    from xberg_io_sdk._generated_pro.models.create_invitation_request import (
        CreateInvitationRequest as ProCreateInvitationRequest,
    )
    from xberg_io_sdk._generated_pro.models.create_project_request import CreateProjectRequest
    from xberg_io_sdk._generated_pro.models.create_project_role_request import (
        CreateProjectRoleRequest as ProCreateProjectRoleRequest,
    )
    from xberg_io_sdk._generated_pro.models.create_role_bound_api_key_request import (
        CreateRoleBoundApiKeyRequest as ProCreateRoleBoundApiKeyRequest,
    )
    from xberg_io_sdk._generated_pro.models.ranked_document_request import RankedDocumentRequest
    from xberg_io_sdk._generated_pro.models.registered_document_request import RegisteredDocumentRequest
    from xberg_io_sdk._generated_pro.models.restore_observed_room_request import RestoreObservedRoomRequest
    from xberg_io_sdk._generated_pro.models.set_integration_sync_request import SetIntegrationSyncRequest
    from xberg_io_sdk._generated_pro.models.set_publication_request import (
        SetPublicationRequest as ProSetPublicationRequest,
    )
    from xberg_io_sdk._generated_pro.models.signed_original_policy_request import SignedOriginalPolicyRequest
    from xberg_io_sdk._generated_pro.models.update_project_request import (
        UpdateProjectRequest as ProUpdateProjectRequest,
    )

DEFAULT_TIMEOUT_SECONDS = 30.0


def _q(value: object) -> str:
    """Percent-encode a path parameter.

    Every segment goes through this. A collection name or filename containing
    `/`, `?` or `#` would otherwise retarget the request -- into another route,
    or truncated at the query or fragment marker. `safe=""` because nothing is
    safe in a single path segment, `/` least of all.
    """
    segment = str(value)
    if segment in {".", ".."}:
        return segment.replace(".", "%2E")
    return quote(segment, safe="")


_SAVED_PRESETS_PATH = "/v1/saved_presets"

_AUTO_TUNE_PATH = "/v1/auto-tune"
_TUNING_PROFILES_PATH = "/v1/tuning-profiles"
_ENRICH_PATH = "/v1/enrich"
_REDACTION_PATH = f"{_ENRICH_PATH}/redact"
_EXTRACTIONS_PATH = "/v1/extractions"
_LEXICAL_COLLECTIONS_PATH = "/v1/rag/lexical-collections/"
# ~keep Both extraction submissions take the Pro project selector as `X-Project-ID`, not a query parameter.
_BATCH_JOB_STATUS_PATH = "/v1/jobs/status"
_MAX_JOB_STATUS_IDS = 100
_JOB_DETAIL_CONCURRENCY = 8
_LEGACY_POLL_SPACING = 0.2
_MAX_JOB_RETRY_JITTER_MS = 100
_MIN_JOB_COOLDOWN_SECONDS = 0.001
_REGISTERED_EXTRACT_PATH = "/v1/extract/registered"
_REGISTRATION_ATTEMPTS_PATH = f"{_REGISTERED_EXTRACT_PATH}/attempts"
_REGISTRATION_ATTEMPT_HEADER = "X-Xberg-Registration-Attempt"
_EXTRACT_PATHS = frozenset({"/v1/extract", "/v1/extract/keyed", _REGISTERED_EXTRACT_PATH})
_LOCAL_UPLOADS_PATH = "/v1/uploads/local/"
_ROOMS_PATH = "/v1/rooms"
_PUBLIC_ROOMS_PATH = "/public/rooms"
_PRO_ACCEPT_INVITATION_PATH = "/v1/invitations/accept"

_TERMINAL_STATUSES: frozenset[str] = frozenset(
    {"completed", "failed", "cancelled", "partial_success", "completed_with_errors"}
)
_FAILED_STATUSES: frozenset[str] = frozenset({"failed", "cancelled"})
# ~keep Shared job records are decoded with the Enterprise models, whose status check rejects the statuses only
# ~keep Pro declares, so extend the set the generated check reads.
cast("set[str]", JOB_STATUS_VALUES).update(PRO_JOB_STATUS_VALUES)
_PRO_FORMAT_METADATA: dict[str, Any] = {
    "dxf": DxfMetadata,
    "geojson": GeoJsonMetadata,
    "gml": GmlMetadata,
    "gpx": GpxMetadata,
    "ifc": IfcMetadata,
    "iges": IgesMetadata,
    "shapefile": ShapefileMetadata,
    "step": IfcMetadata,
}

_DEFAULT_POLL_INTERVAL = 1.0
_DEFAULT_WAIT_TIMEOUT = 300.0
_MAX_BACKOFF_INTERVAL = 30.0
_BACKOFF_FACTOR = 2.0

_DEFAULT_RETRIES = 0
_DEFAULT_RETRY_STATUSES: frozenset[int] = frozenset({429, 502, 503, 504})
# ~keep A 502/503/504 can arrive after the server already accepted the work (a
# ~keep handler 504 races a job that was enqueued), so replaying a non-idempotent
# ~keep method duplicates it. 429 is refused before any work starts, so it is safe
# ~keep to replay for every method. A write carrying If-Match is treated like
# ~keep POST: once the first attempt applied, the version has moved and a replay
# ~keep can only answer 412.
_IDEMPOTENT_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})
_READ_METHODS: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS"})
_ALWAYS_RETRYABLE_STATUSES: frozenset[int] = frozenset({429})
_RETRY_BACKOFF_BASE = 0.2

FileInput = Path | bytes | BinaryIO
"""Accepted shapes for a single file argument: filesystem path, raw bytes, or an open binary stream."""

GetJobResponse: TypeAlias = GetJobResponseVariant0 | GetJobResponseVariant1
_EMPTY_ELEMENT_METADATA: dict[str, dict[str, Any]] = {"additional": {}}
_JobRecordT = TypeVar("_JobRecordT", ExtractionJobResponse, GetJobResponseVariant0)

OptionsInput: TypeAlias = ExtractionOptions | dict[str, Any] | None
"""Accepted shapes for the ``options`` argument: typed model, plain dict, or ``None``."""

FileConfigInput: TypeAlias = FileExtractionConfig | dict[str, Any] | None
"""Accepted shapes for one per-file ``config`` override: typed model, plain dict, or ``None`` for no override."""

BackoffStrategy = Literal["constant", "exponential"]
Target = Literal["enterprise", "pro"]

RoomListState = Literal["live", "deleted"]
"""Which data rooms :meth:`XbergClient.list_rooms` asks for: the live ones, or the deleted ones still restorable."""

RoomVersion: TypeAlias = int | str
"""A data room version for ``If-Match``: the integer ``version`` / ``room_version`` read from the room.

An ``int`` is sent quoted. A ``str`` is sent as given and must hold the room
version number, quoted or bare (``'"7"'`` or ``"7"``).
"""


class _SupportsToDict(Protocol):
    """Structural type for the generated request models, which all serialize via ``to_dict()``."""

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON-ready wire representation of this model."""
        ...


BodyInput = _SupportsToDict | Mapping[str, Any]
"""Accepted shapes for a typed JSON request body: a generated request model or a plain mapping."""

EnrichJobStatus: TypeAlias = EnrichJobStatusType0 | EnrichJobStatusType1 | EnrichJobStatusType2
"""The three ``status``-discriminated variants ``GET /v1/enrich/{job_id}`` can return."""

_EnrichJobStatusModel = type[EnrichJobStatusType0] | type[EnrichJobStatusType1] | type[EnrichJobStatusType2]

_ENRICH_STATUS_MODELS: dict[str, _EnrichJobStatusModel] = {
    "pending": EnrichJobStatusType0,
    "completed": EnrichJobStatusType1,
    "failed": EnrichJobStatusType2,
}

CrawlEvent: TypeAlias = CrawlEventV1Type0 | CrawlEventV1Type1 | CrawlEventV1Type2 | CrawlEventV1Type3
"""The four ``kind``-discriminated variants ``GET /v1/crawl-jobs/{id}/events`` streams.

``page`` (:class:`CrawlEventV1Type0`), ``error`` (:class:`CrawlEventV1Type1`),
``discovered`` (:class:`CrawlEventV1Type2`) and ``complete``
(:class:`CrawlEventV1Type3`). Every variant carries ``crawl_job_id`` and ``ts``;
narrow on ``event.kind`` before touching a variant-specific field.
"""

_CrawlEventModel = type[CrawlEventV1Type0] | type[CrawlEventV1Type1] | type[CrawlEventV1Type2] | type[CrawlEventV1Type3]

_CRAWL_EVENT_MODELS: dict[str, _CrawlEventModel] = {
    "page": CrawlEventV1Type0,
    "error": CrawlEventV1Type1,
    "discovered": CrawlEventV1Type2,
    "complete": CrawlEventV1Type3,
}

_OCTET_STREAM_CONTENT_TYPE = "application/octet-stream"

_SSE_ACCEPT = "text/event-stream"
_SSE_DATA_FIELD = "data"
_SSE_COMMENT_PREFIX = ":"
_MAX_SSE_FRAME_BYTES = 1 << 20
_SSE_LINE_END = re.compile(rb"\r\n|\r|\n")


def _user_agent() -> str:
    """Return the ``User-Agent`` header, sourcing the version from the package root."""
    from xberg_io_sdk import __version__  # noqa: PLC0415 — local import breaks the __init__/client cycle  # ~keep

    return f"xberg-io-sdk-python/{__version__}"


def _coerce_options(options: OptionsInput) -> dict[str, Any] | None:
    """Normalize an :class:`ExtractionOptions`/dict/``None`` into a plain dict (or ``None``)."""
    if options is None:
        return None
    if isinstance(options, ExtractionOptions):
        return options.to_dict()
    return dict(options)


def _guess_mime_type(filename: str) -> str:
    if filename.lower().endswith(".md"):
        return "text/markdown"
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def _prepare_file_part(file: FileInput) -> tuple[str, bytes | BinaryIO, str]:
    """Convert a ``FileInput`` into the ``(filename, payload, content-type)`` tuple httpx wants."""
    if isinstance(file, Path):
        return (file.name, file.read_bytes(), _guess_mime_type(file.name))
    if isinstance(file, (bytes, bytearray)):
        return ("upload.bin", bytes(file), "application/octet-stream")
    name = getattr(file, "name", None)
    filename = Path(str(name)).name if isinstance(name, str) and name else "upload.bin"
    return (filename, file, _guess_mime_type(filename))


def _document_lineage_data(
    files: Sequence[FileInput],
    document_ids: Sequence[str | UUID | None] | None,
) -> dict[str, str]:
    """Validate filename-keyed lineage without reading the upload streams."""
    if document_ids is None:
        return {}
    if len(document_ids) != len(files):
        raise XbergError("document_ids length must match files length", status_code=None)
    by_filename: dict[str, str | None] = {}
    for file, document_id in zip(files, document_ids, strict=True):
        name = str(file) if isinstance(file, Path) else getattr(file, "name", None)
        filename = Path(name).name if isinstance(name, str) and name else "upload.bin"
        try:
            canonical = str(UUID(str(document_id))) if document_id is not None else None
        except (ValueError, AttributeError) as exc:
            raise XbergError("document_ids must contain valid UUID values or None", status_code=None) from exc
        if filename in by_filename and by_filename[filename] != canonical:
            raise XbergError("duplicate filename has conflicting document_ids", status_code=None)
        by_filename[filename] = canonical
    return {f"document_id-{filename}": value for filename, value in by_filename.items() if value is not None}


def _multipart_files(files: Iterable[FileInput]) -> list[tuple[str, tuple[str, bytes | BinaryIO, str]]]:
    """Build the ``files=`` argument for a single multipart request carrying every document."""
    return [("file", _prepare_file_part(file)) for file in files]


def _backend_json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as exc:
        raise XbergError("backend response was not valid JSON", status_code=response.status_code) from exc


def _public_sandbox_files(file: FileInput | None, *, mode: str | None, preset: str | None, url: str | None) -> Any:
    if file is None and (mode != "web" or not url):
        raise XbergError("public sandbox requires a file, or web mode with a URL", status_code=None)
    parts: list[Any] = _multipart_files([file]) if file is not None else []
    parts.extend(
        (key, (None, value, "text/plain"))
        for key, value in {"mode": mode, "preset": preset, "url": url}.items()
        if value is not None
    )
    return parts


def _reject_unretryable_files(files: Any) -> None:
    """Refuse to retry a multipart upload whose stream cannot be replayed.

    httpx rewinds seekable file parts itself -- ``_multipart.py`` seeks each
    file to 0 before rendering, on every attempt -- so a retried upload of a
    ``Path``, ``bytes`` or any seekable handle already re-sends the whole body
    and needs no help here.

    A stream that reports ``seekable() is False`` is the case httpx cannot
    save: it swallows the ``UnsupportedOperation`` and reads from an exhausted
    stream, so attempt two uploads zero bytes and the server accepts an empty
    document. Failing loudly is the only honest option, because the caller
    cannot detect the truncation from the response.
    """
    for _, (_, payload, _) in files:
        if isinstance(payload, (bytes, bytearray)):
            continue
        seekable = getattr(payload, "seekable", None)
        if seekable is not None and not seekable():
            raise XbergError(
                "cannot retry this request: an uploaded file stream is not seekable "
                "(pass a pathlib.Path, bytes, or a seekable file handle to allow retries)",
                status_code=None,
            )


def _multipart_data(options: OptionsInput, webhook: Mapping[str, Any] | None) -> dict[str, str]:
    """Build the ``data=`` argument carrying serialized options and webhook config as JSON parts.

    ``webhook`` is optional on the wire -- omit the part entirely rather than
    sending a placeholder ``{"url": ""}`` when the caller supplied none.
    """
    data: dict[str, str] = {}
    if webhook is not None:
        data["webhook"] = json.dumps(dict(webhook))
    coerced = _coerce_options(options)
    if coerced is not None:
        data["options"] = json.dumps(coerced)
    return data


def _coerce_file_config(config: FileConfigInput) -> dict[str, Any] | None:
    """Normalize a :class:`FileExtractionConfig`/dict/``None`` into a plain dict (or ``None``)."""
    if config is None:
        return None
    if isinstance(config, FileExtractionConfig):
        return config.to_dict()
    return dict(config)


def _per_file_config_data(
    file_parts: Sequence[tuple[str, tuple[str, bytes | BinaryIO, str]]],
    configs: Sequence[FileConfigInput] | None,
) -> dict[str, str]:
    """Build the ``config-<filename>`` parts carrying per-file extraction overrides.

    The multipart form keys a per-file override on the *filename*, mirroring the
    existing ``document_id-<filename>`` convention. That means two copies of the
    same filename in one batch cannot carry different overrides -- the wire has
    exactly one slot for that name. Rather than send whichever config happened to
    be written last and silently drop the other, that case raises here. Callers
    who need the same document extracted twice under different instructions give
    the copies distinct filenames.

    Precedence between this override and ``options.extraction_config`` is the
    server's; nothing is merged, validated or reordered client-side.
    """
    if configs is None:
        return {}
    coerced = [_coerce_file_config(config) for config in configs]
    if len(coerced) != len(file_parts):
        raise XbergError(
            f"configs has {len(coerced)} entries but {len(file_parts)} files were supplied; "
            "pass exactly one entry per file (None for no override)",
            status_code=None,
        )
    data: dict[str, str] = {}
    seen: dict[str, dict[str, Any] | None] = {}
    for (_, (filename, _, _)), config in zip(file_parts, coerced, strict=True):
        if filename in seen and seen[filename] != config:
            raise XbergError(
                f"per-file config conflict for {filename!r}: the same filename appears more than "
                "once in this batch with different configs, but a multipart request carries at "
                "most one config part per filename. Give the copies distinct filenames.",
                status_code=None,
            )
        seen[filename] = config
        if config is not None:
            data[f"config-{filename}"] = json.dumps(config)
    return data


def _keyed_extract_parts(
    files: Iterable[FileInput],
    idempotency_key: str,
    options: OptionsInput,
    configs: Sequence[FileConfigInput] | None,
) -> tuple[list[tuple[str, tuple[str, bytes | BinaryIO, str]]], dict[str, str]]:
    """Validate a keyed submission and build its multipart file and text parts before any request."""
    if not idempotency_key.strip():
        raise XbergError("extract_keyed requires a non-blank idempotency_key", status_code=None)
    materialized = list(files)
    if not materialized:
        raise XbergError("extract_keyed called with no files", status_code=None)
    file_parts = _multipart_files(materialized)
    data = _multipart_data(options, None)
    data.update(_per_file_config_data(file_parts, configs))
    return file_parts, data


def _job_ids_from_extract_response(payload: Any) -> list[str]:
    """Pluck the ``job_ids`` list out of a ``POST /v1/extract`` response body."""
    if not isinstance(payload, dict):
        raise XbergError(f"unexpected extract response shape: {payload!r}", status_code=None)
    job_ids = payload.get("job_ids")
    if not isinstance(job_ids, list) or not job_ids:
        raise XbergError(f"extract response missing job_ids: {payload!r}", status_code=None)
    return [str(job_id) for job_id in job_ids]


def _coerce_body(body: BodyInput) -> dict[str, Any]:
    """Normalize a generated request model or plain mapping into a JSON-ready dict."""
    if isinstance(body, Mapping):
        return dict(body)
    return body.to_dict()


def _auto_tune_multipart_data(request: BodyInput) -> dict[str, str]:
    """Build the ``data=`` argument carrying the JSON-encoded ``request`` part of a submit-auto-tune call."""
    return {"request": json.dumps(_coerce_body(request))}


def _expect_object(payload: Any, what: str) -> Mapping[str, Any]:
    """Assert a decoded response body is a JSON object before handing it to a model parser.

    Raises :class:`XbergError`, not ``ValueError``: a server that answers with
    the wrong shape is an SDK-level failure, and a caller wrapping a call in
    ``except XbergError`` should not have to also catch a bare built-in to
    cover it. The TypeScript client raises its base error here too.
    """
    if not isinstance(payload, Mapping):
        raise XbergError(f"unexpected {what} response shape: {payload!r}", status_code=None)
    return payload


def _expect_list(payload: Any, what: str) -> list[Any]:
    """Assert a decoded response body is a JSON array, raising :class:`XbergError` like :func:`_expect_object`."""
    if not isinstance(payload, list):
        raise XbergError(f"unexpected {what} response shape: {payload!r}", status_code=None)
    return payload


def _parse_enrich_status(payload: Any) -> EnrichJobStatus:
    """Parse a ``GET /v1/enrich/{job_id}`` body into the generated variant its ``status`` names."""
    body = _expect_object(payload, "enrich status")
    model = _ENRICH_STATUS_MODELS.get(str(body.get("status", "")))
    if model is None:
        raise XbergError(f"unexpected enrich status response shape: {payload!r}", status_code=None)
    return model.from_dict(body)


class _SSEDecoder:
    """Incremental decoder for a ``text/event-stream`` body, fed response byte chunks.

    Implements the parts of the WHATWG event-stream parser this endpoint can
    exercise. A frame is terminated by a blank line, not by a newline: its
    payload is every ``data:`` field it carried, joined with newlines. Lines
    opening with ``:`` are comments -- the endpoint's 15s heartbeat is one --
    and ``event:``/``id:``/``retry:`` fields are accepted and ignored. A single
    space after a field's colon is framing, not value, so it is stripped.

    All of which is why this exists instead of ``json.loads(line)`` per line:
    against a server that happens to emit one compact frame per line the naive
    version passes every test, then silently drops every multi-line payload and
    raises on the first heartbeat comment against a real one.

    A stream that ends mid-frame -- no terminating blank line -- discards it,
    as the spec requires; the payload is by definition incomplete.
    """

    def __init__(self) -> None:
        self._data: list[str] = []
        self._size = 0
        self._line = bytearray()
        self._after_cr = False

    def feed_bytes(self, chunk: bytes) -> Iterator[str]:
        """Split only SSE line endings, bounding pending bytes before copying them."""
        start = int(self._after_cr and chunk.startswith(b"\n"))
        if not chunk:
            return
        self._after_cr = False
        for ending in _SSE_LINE_END.finditer(chunk, start):
            self._append_line(chunk, start, ending.start())
            line = self._line.decode("utf-8", errors="replace")
            self._line.clear()
            payload = self.feed(line)
            start = ending.end()
            self._after_cr = ending.group() == b"\r" and start == len(chunk)
            if payload is not None:
                yield payload
        self._append_line(chunk, start, len(chunk))

    def _append_line(self, chunk: bytes, start: int, end: int) -> None:
        if len(self._line) + end - start > _MAX_SSE_FRAME_BYTES:
            raise XbergError(
                f"crawl event line exceeded {_MAX_SSE_FRAME_BYTES} bytes before the stream closed it",
                status_code=None,
            )
        self._line.extend(memoryview(chunk)[start:end])

    def feed(self, line: str) -> str | None:
        """Consume one terminator-stripped line, returning a payload if it completed a frame."""
        if not line:
            return self._dispatch()
        if line.startswith(_SSE_COMMENT_PREFIX):
            return None
        field, separator, value = line.partition(":")
        if separator and value.startswith(" "):
            value = value[1:]
        if field == _SSE_DATA_FIELD:
            self._size += len(value.encode("utf-8")) + 1  # +1 for the newline _dispatch joins with
            if self._size > _MAX_SSE_FRAME_BYTES:
                raise XbergError(
                    f"crawl event frame exceeded {_MAX_SSE_FRAME_BYTES} bytes before the stream closed it",
                    status_code=None,
                )
            self._data.append(value)
        return None

    def _dispatch(self) -> str | None:
        """Emit the buffered ``data`` payload, or ``None`` when the blank line closed nothing."""
        if not self._data:
            return None
        payload = "\n".join(self._data)
        self._data.clear()
        self._size = 0
        return payload


def _parse_crawl_event(payload: str) -> CrawlEvent:
    """Parse one SSE frame payload into the ``kind``-discriminated variant it names."""
    try:
        body = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise XbergError(f"crawl event stream sent a non-JSON frame: {payload!r}", status_code=None) from exc
    document = _expect_object(body, "crawl event")
    model = _CRAWL_EVENT_MODELS.get(str(document.get("kind", "")))
    if model is None:
        raise XbergError(f"unexpected crawl event kind: {document.get('kind')!r}", status_code=None)
    return model.from_dict(document)


def _parse_job(payload: Any) -> ExtractionJobResponse:
    """Parse an extraction job record into a typed :class:`ExtractionJobResponse`."""
    if not isinstance(payload, dict):
        raise XbergError(f"unexpected job response shape: {payload!r}", status_code=None)
    return _decode_shared_job(ExtractionJobResponse, payload)


def _object_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _nested_documents(document: Mapping[str, Any]) -> Iterator[tuple[str, int, str, dict[str, Any]]]:
    """Yield where each archive child and image OCR result sits in a document, and the document itself."""
    for field_name, key in (("children", "result"), ("images", "ocr_result")):
        for index, owner in enumerate(_object_list(document.get(field_name))):
            if isinstance(owner, dict) and isinstance(owner.get(key), dict):
                yield field_name, index, key, owner[key]


def _shared_document(document: Mapping[str, Any]) -> dict[str, Any]:
    """Return a Pro document in the shape the Enterprise model decodes, without changing the input.

    Pro may omit ``tables`` and an element's ``additional`` metadata, and describes file formats the
    Enterprise union lacks. :func:`_attach_pro_formats` puts those formats back after decoding.
    """
    shared: dict[str, Any] = {**document}
    shared.setdefault("tables", [])
    metadata = shared.get("metadata")
    if isinstance(metadata, dict) and _pro_format(metadata) is not None:
        shared["metadata"] = {key: value for key, value in metadata.items() if key != "format"}
    if isinstance(shared.get("elements"), list):
        shared["elements"] = [
            {**element, "metadata": {**_EMPTY_ELEMENT_METADATA, **element["metadata"]}}
            if isinstance(element, dict) and isinstance(element.get("metadata"), dict)
            else element
            for element in shared["elements"]
        ]
    for field_name, index, key, nested in _nested_documents(document):
        if shared[field_name] is document[field_name]:
            shared[field_name] = list(document[field_name])
        shared[field_name][index] = {**shared[field_name][index], key: _shared_document(nested)}
    return shared


def _pro_format(metadata: Any) -> Any | None:
    raw = metadata.get("format") if isinstance(metadata, dict) else None
    model = _PRO_FORMAT_METADATA.get(str(raw.get("format_type"))) if isinstance(raw, dict) else None
    return None if model is None else model.from_dict(raw)


def _attach_pro_formats(decoded: Any, document: Mapping[str, Any]) -> None:
    pro_format = _pro_format(document.get("metadata"))
    if pro_format is not None:
        decoded.metadata.format_ = pro_format
    for field_name, index, key, nested in _nested_documents(document):
        _attach_pro_formats(getattr(getattr(decoded, field_name)[index], key), nested)


def _decode_shared_job(model: type[_JobRecordT], payload: Mapping[str, Any]) -> _JobRecordT:
    """Decode a job of either product into the Enterprise-generated record both share."""
    document = payload.get("result")
    if not isinstance(document, dict):
        return model.from_dict(payload)
    job = model.from_dict({**payload, "result": _shared_document(document)})
    _attach_pro_formats(job.result, document)
    return job


def _parse_get_job(payload: Any) -> GetJobResponse:
    """Choose a job record by its wire discriminator, accepting older untagged extraction records."""
    if not isinstance(payload, dict):
        raise XbergError(f"unexpected job response shape: {payload!r}", status_code=None)
    if "job_type" not in payload and isinstance(payload.get("filename"), str):
        payload = {**payload, "job_type": "extraction"}
    kind = payload.get("job_type")
    if kind == "extraction":
        return _decode_shared_job(GetJobResponseVariant0, payload)
    if kind == "crawl":
        return GetJobResponseVariant1.from_dict(payload)
    raise ValidationError(f"unexpected job_type: {kind!r}", status_code=200, payload=payload)


def _extraction_job(job: GetJobResponse) -> ExtractionJobResponse:
    """Keep extraction convenience operations limited to extraction records."""
    if not isinstance(job, GetJobResponseVariant0):
        raise ValidationError("expected extraction job, received crawl job", status_code=200, payload=job.to_dict())
    return _parse_job(job.to_dict())


def _parse_job_result(payload: Any) -> JobResult:
    """Parse a ``GET /v1/jobs/{id}/result`` response body into a typed :class:`JobResult`."""
    return JobResult.from_dict(_expect_object(payload, "job result"))


def _parse_pro_health(payload: Any) -> ProHealthResponse:
    providers: list[str] = []
    health = {
        "connector_rag_sync_enabled": False,
        "dashboard_classification_configured": False,
        "document_history_available": False,
        "document_summary_available": False,
        "integration_hub_enabled": False,
        "lexical_intake": {"enabled": False},
        "outbound_callbacks_enabled": False,
        "room_membership_lifecycle_available": False,
        "room_public_metadata_available": False,
        "room_signed_text_preview_available": False,
        "self_hosted_structured_extraction_providers": providers,
        "structured_extraction": {"model_configured": False, "preset_pipeline_configured": False},
        **_expect_object(payload, "Pro health"),
    }
    return ProHealthResponse.from_dict(health)


def _parse_presets(payload: Any) -> list[PresetSummary]:
    """Parse a ``GET /v1/presets`` response body into a list of :class:`PresetSummary`."""
    if not isinstance(payload, list):
        raise XbergError(f"unexpected preset list response shape: {payload!r}", status_code=None)
    return [PresetSummary.from_dict(_expect_object(item, "preset summary")) for item in payload]


def _query_params(**candidates: Any) -> dict[str, Any] | None:
    """Drop the ``None`` entries from a query-parameter mapping, returning ``None`` when nothing is left."""
    params = {key: value for key, value in candidates.items() if value is not None}
    return params or None


def _check_session_token(session_token: str | None, *, required: bool = False) -> None:
    """Validate the human session token before any request is sent."""
    if required and session_token is None:
        raise ValueError("session_token is required")
    if session_token is not None and not session_token.strip():
        raise ValueError("session_token must not be blank")


def _project_selection_header(project_id: str | None) -> dict[str, str]:
    if project_id is None:
        return {}
    if not project_id.strip():
        raise ValueError("project ID must not be blank")
    return {"X-Project-ID": project_id}


def _collection_selection_header(collection_id: str | UUID | None) -> dict[str, str]:
    if collection_id is None:
        return {}
    value = str(collection_id)
    if not value.strip():
        raise ValueError("collection ID must not be blank")
    return {"X-Collection-ID": value}


def _registration_attempt_id(value: str | UUID, field: str) -> UUID:
    try:
        attempt_id = UUID(str(value))
    except ValueError as exc:
        raise ValueError(f"{field} must be a UUID") from exc
    if not attempt_id.int:
        raise ValueError(f"{field} must not be nil")
    return attempt_id


def _registration_headers(
    project_id: str | None, session_token: str | None, registration_attempt_id: str | UUID | None
) -> dict[str, str]:
    _check_session_token(session_token, required=registration_attempt_id is not None)
    headers = _project_selection_header(project_id)
    if registration_attempt_id is not None:
        headers[_REGISTRATION_ATTEMPT_HEADER] = str(
            _registration_attempt_id(registration_attempt_id, "registration_attempt_id")
        )
    return headers


_PublicRoomMetadata = TypeVar("_PublicRoomMetadata", PublicRoomResponse, PublicItemsResponse)


@dataclass(frozen=True)
class ProPublicRoomMetadata(Generic[_PublicRoomMetadata]):
    """Public metadata and the identity of its reviewed publication."""

    publication_id: str
    metadata: _PublicRoomMetadata


def _pro_publication_id(response: httpx.Response) -> str:
    raise_for_status(response)
    publication_id = response.headers.get("X-Xberg-Room-Publication")
    if publication_id is None or re.fullmatch(r"[0-9a-f]{64}", publication_id) is None:
        raise XbergError("public room response has an invalid publication identity", status_code=response.status_code)
    return publication_id


def _if_match(version: RoomVersion) -> dict[str, str]:
    """Build the ``If-Match`` header for a data-room write from the version the caller read.

    The server reads the room version quoted or bare; an integer is sent quoted,
    as an entity tag. ``bool`` is refused because it is an ``int`` that no room
    version could be.
    """
    if isinstance(version, bool) or not isinstance(version, (int, str)):
        raise TypeError(f"if_match must be the room version (int or str), got {type(version).__name__}")
    value = f'"{version}"' if isinstance(version, int) else version.strip()
    if not value:
        raise ValueError("if_match must not be blank")
    return {"If-Match": value}


def _pagination(limit: int | None, offset: int | None) -> dict[str, Any] | None:
    """Build the shared ``limit``/``offset`` query parameters for the paginated list endpoints."""
    return _query_params(limit=limit, offset=offset)


def _job_failure_detail(job: ExtractionJobResponse) -> str | None:
    """Best-effort extraction of a human-readable error detail from a terminal-failed job."""
    data = job.to_dict()
    if isinstance(data, dict):
        for key in ("error", "detail", "message"):
            value = data.get(key)
            if isinstance(value, str) and value:
                return value
    return None


def _raise_if_failed(job: ExtractionJobResponse) -> None:
    """Raise :class:`XbergError` when ``job`` reached a ``failed``/``cancelled`` terminal state."""
    if job.status in _FAILED_STATUSES:
        detail = _job_failure_detail(job)
        suffix = f": {detail}" if detail else ""
        raise XbergError(
            f"job {job.id} ended with status '{job.status}'{suffix}",
            status_code=None,
            payload=job.to_dict(),
        )


def _next_interval(current: float, backoff: BackoffStrategy) -> float:
    """Advance the polling/backoff interval according to the configured strategy."""
    if backoff == "constant":
        return current
    return min(current * _BACKOFF_FACTOR, _MAX_BACKOFF_INTERVAL)


def _canonical_job_id(job_id: str | UUID) -> str:
    if isinstance(job_id, UUID):
        return str(job_id)
    try:
        return str(UUID(job_id))
    except ValueError:
        return job_id


def _unsupported_job_status_route(error: XbergError) -> bool:
    return (error.status == 405 and error.code == "method_not_allowed") or (
        error.status == 404 and error.code == "not_found" and error.message == "Not Found"
    )


def _terminal_job_ids(ids: list[str], payload: Any) -> list[str]:
    rows = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or len(rows) != len(ids):
        raise ValidationError("unexpected batch job status response", status_code=200, payload=payload)

    terminal = []
    for job_id, row in zip(ids, rows, strict=True):
        if not isinstance(row, dict) or row.get("id") != job_id or "status" not in row:
            raise ValidationError("unexpected batch job status entry", status_code=200, payload=payload)
        status = row["status"]
        if status is None:
            raise NotFoundError(f"Job not found: {job_id}", status_code=404, code="job_not_found")
        if not isinstance(status, str) or status not in JOB_STATUS_VALUES:
            raise ValidationError("unexpected batch job status entry", status_code=200, payload=payload)
        if status in _TERMINAL_STATUSES:
            terminal.append(job_id)
    return terminal


def _remaining_job_wait(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ClientTimeoutError("job did not reach a terminal status within the wait timeout", status_code=None)
    return remaining


def _check_job_deadline(deadline: float | None) -> None:
    if deadline is not None:
        _remaining_job_wait(deadline)


class _SyncJobWaitStream(httpx.SyncByteStream):
    """Check the wait deadline for each body chunk yielded by the transport."""

    def __init__(self, stream: httpx.SyncByteStream, deadline: float) -> None:
        self._stream = stream
        self._deadline = deadline

    @override
    def __iter__(self) -> Iterator[bytes]:
        for chunk in self._stream:
            _remaining_job_wait(self._deadline)
            yield chunk

    @override
    def close(self) -> None:
        self._stream.close()


def _job_wait_delay(delay: float, deadline: float | None) -> float:
    if deadline is None:
        return delay
    return min(delay, _remaining_job_wait(deadline))


class _JobCooldown:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._until = 0.0

    def defer(self, delay: float) -> None:
        with self._lock:
            self._until = max(self._until, time.monotonic() + delay)

    def remaining(self, jitter: float = 0.0) -> float:
        with self._lock:
            return max(0.0, self._until + jitter - time.monotonic())

    def wait_delays(self, deadline: float) -> Iterator[float]:
        if self.remaining() > 0:
            jitter = _job_retry_jitter()
            while (delay := self.remaining(jitter)) > 0:
                yield _job_wait_delay(delay, deadline)


def _job_retry_jitter() -> float:
    return secrets.randbelow(_MAX_JOB_RETRY_JITTER_MS) / 1000


def _response_retry_delay(response: httpx.Response, interval: float, *, jitter: bool) -> float:
    retry_after = parse_retry_after(response.headers.get("Retry-After"))
    delay = retry_after if retry_after is not None else interval
    return delay + (_job_retry_jitter() if jitter else 0)


class _RequestRetries:
    def __init__(self, backoff: BackoffStrategy, cooldown: _JobCooldown | None) -> None:
        self.cooldown = cooldown
        self.attempt = 0
        self._interval = _RETRY_BACKOFF_BASE
        self._rate_limit_interval = _RETRY_BACKOFF_BASE
        self._backoff = backoff

    def next_attempt(self) -> float:
        self.attempt += 1
        interval = self._interval
        self._interval = _next_interval(interval, self._backoff)
        return interval

    def _rate_limit_delay(self, response: httpx.Response, *, jitter: bool) -> float:
        interval = self._rate_limit_interval
        self._rate_limit_interval = _next_interval(interval, self._backoff)
        return _response_retry_delay(response, interval, jitter=jitter)

    def publish_rate_limit(self, response: httpx.Response) -> None:
        if self.cooldown is not None:
            self.cooldown.defer(max(_MIN_JOB_COOLDOWN_SECONDS, self._rate_limit_delay(response, jitter=False)))

    def response_delay(self, response: httpx.Response, deadline: float | None) -> float | None:
        if deadline is not None and response.status_code == 429:
            if self.cooldown is not None:
                return None
            delay = self._rate_limit_delay(response, jitter=True)
        else:
            delay = _response_retry_delay(response, self.next_attempt(), jitter=deadline is not None)
        return _job_wait_delay(delay, deadline)


def _local_upload(method: str, path: str) -> bool:
    return method == "PUT" and path.startswith(_LOCAL_UPLOADS_PATH)


def _single_use_write(method: str, path: str, extra_headers: Mapping[str, str] | None) -> bool:
    """Whether a replay would answer for the first attempt's effect and hide its real outcome."""
    return _local_upload(method, path) or _registration_attempt_write(method, path, extra_headers)


def _registration_attempt_write(method: str, path: str, extra_headers: Mapping[str, str] | None) -> bool:
    return method == "POST" and (
        path == _REGISTRATION_ATTEMPTS_PATH
        or (path == _REGISTERED_EXTRACT_PATH and _REGISTRATION_ATTEMPT_HEADER in (extra_headers or {}))
    )


def _omit_registration_attempt_header(path: str, extra_headers: Mapping[str, str] | None) -> bool:
    registration_path = path in {_REGISTERED_EXTRACT_PATH, _REGISTRATION_ATTEMPTS_PATH} or path.startswith(
        f"{_REGISTRATION_ATTEMPTS_PATH}/"
    )
    return registration_path and _REGISTRATION_ATTEMPT_HEADER not in (extra_headers or {})


def _parse_registration_attempt(payload: Any, expected_attempt_id: UUID | None = None) -> RegistrationAttemptResponse:
    try:
        receipt = RegistrationAttemptResponse.from_dict(_expect_object(payload, "registration attempt"))
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise XbergError("invalid registration attempt response", status_code=None) from exc
    if expected_attempt_id is not None and receipt.attempt_id != expected_attempt_id:
        raise XbergError("registration attempt response ID does not match the requested ID", status_code=None)
    return receipt


def _replay_safe_post(method: str, path: str) -> bool:
    """Whether a POST is safe to repeat after a lost response: a read, or keyed by the caller."""
    return method == "POST" and (
        path in {_BATCH_JOB_STATUS_PATH, "/v1/extract/keyed"} or path.startswith(_LEXICAL_COLLECTIONS_PATH)
    )


def _uncertain_submission(method: str, path: str) -> bool:
    return method == "POST" and path in {
        "/v1/extract",
        _REGISTERED_EXTRACT_PATH,
        _REGISTRATION_ATTEMPTS_PATH,
        "/auth/session/project",
        _REDACTION_PATH,
    }


@dataclass
class _BulkJobWait:
    ids: list[str]
    pending: dict[str, None]
    deadline: float
    completed: dict[str, ExtractionJobResponse] = field(default_factory=dict)
    legacy: bool = False

    @classmethod
    def start(cls, job_ids: Iterable[str | UUID], timeout: float) -> Self:
        ids = [_canonical_job_id(job_id) for job_id in job_ids]
        return cls(ids, dict.fromkeys(ids), time.monotonic() + timeout)

    def batches(self) -> Iterable[list[str]]:
        ids = list(self.pending)
        for offset in range(0, len(ids), _MAX_JOB_STATUS_IDS):
            yield ids[offset : offset + _MAX_JOB_STATUS_IDS]

    def record(self, job_id: str, result: GetJobResponse) -> None:
        job = _extraction_job(result)
        if job.status in _TERMINAL_STATUSES:
            _raise_if_failed(job)
            self.completed[job_id] = job
            del self.pending[job_id]

    def results(self) -> list[ExtractionJobResponse]:
        return [self.completed[job_id] for job_id in self.ids]


def _resolve_base_url(base_url: str | None, target: Target | None) -> str:
    """Resolve the deployer's base URL; neither self-hosted product has a default."""
    resolved = base_url.rstrip("/") if base_url is not None else ""
    if resolved:
        return resolved
    product = "Xberg Pro" if target == "pro" else "Xberg Enterprise" if target == "enterprise" else "Xberg"
    raise XbergError(
        f"{product} has no default base_url; pass base_url=... pointing at your deployment.",
        status_code=None,
    )


def _resolve_control_plane_base_url(control_plane_base_url: str | None, base_url: str) -> str:
    """Resolve the base URL of the Enterprise control plane, defaulting to the data plane's.

    Enterprise runs the control plane (projects, API keys, integrations, RAG
    config, members, invitations, managed webhooks, usage, analytics) as a
    second binary on its own origin; Pro serves it from the same one. The
    default therefore has to be ``base_url``, exactly as the console's
    ``NEXT_PUBLIC_BACKEND_API_URL`` is same-origin unless set — anything else
    would break every Pro control-plane call the moment this argument existed.
    """
    if control_plane_base_url is not None:
        return control_plane_base_url.rstrip("/")
    return base_url


_KNOWN_TIERS: frozenset[str] = frozenset({"enterprise", "pro"})


def _parse_probed_tier(body: Any) -> str:
    """Extract and validate the ``tier`` field of a ``GET /healthz`` response body.

    Raises :class:`XbergError` for a missing, null, or unrecognized tier rather
    than returning a sentinel -- callers must never cache the result of a
    failed probe, or an instance that answers ``/healthz`` without a tier
    would poison every tier-gated method for the client's lifetime.
    """
    tier = body.get("tier") if isinstance(body, Mapping) else None
    if not isinstance(tier, str) or tier not in _KNOWN_TIERS:
        raise XbergError(
            f"/healthz returned an unrecognized tier {tier!r} (expected one of {sorted(_KNOWN_TIERS)})",
            status_code=None,
            payload=body if isinstance(body, Mapping) else None,
        )
    return tier


@dataclass(frozen=True)
class EnterpriseHealth:
    """Decoded Enterprise ``GET /healthz`` body.

    Decoded leniently so an older server still answers: a missing or malformed
    field is ``None`` rather than an error. ``rag``, ``auto_tune`` and
    ``data_rooms`` are each feature's ``enabled`` flag; ``raw`` keeps the full
    body for fields this SDK version does not know yet.
    """

    status: str | None
    tier: str | None
    rag: bool | None
    auto_tune: bool | None
    data_rooms: bool | None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)


def _enabled_flag(body: Mapping[str, Any], key: str) -> bool | None:
    """Read ``body[key]["enabled"]`` when it is a boolean, else ``None``."""
    feature = body.get(key)
    enabled = feature.get("enabled") if isinstance(feature, Mapping) else None
    return enabled if isinstance(enabled, bool) else None


def _parse_enterprise_health(payload: Any) -> EnterpriseHealth:
    """Decode an Enterprise ``/healthz`` body without requiring any one field."""
    body = _expect_object(payload, "Enterprise health")
    status = body.get("status")
    tier = body.get("tier")
    return EnterpriseHealth(
        status=status if isinstance(status, str) else None,
        tier=tier if isinstance(tier, str) else None,
        rag=_enabled_flag(body, "rag"),
        auto_tune=_enabled_flag(body, "auto_tune"),
        data_rooms=_enabled_flag(body, "data_rooms"),
        raw=dict(body),
    )


class _BaseClient:
    """Shared configuration and tier-gating state for the sync and async clients."""

    def __init__(  # noqa: PLR0913 ~keep Keyword-only configuration surface, mirrored across the three SDKs.
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        control_plane_base_url: str | None = None,
        control_plane_token: str | None = None,
        target: Target | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        headers: Mapping[str, str] | None = None,
        retries: int = _DEFAULT_RETRIES,
        retry_on: Iterable[int] | None = None,
        retry_backoff: BackoffStrategy = "exponential",
        retry_non_idempotent: bool = False,
    ) -> None:
        self._control_plane_token = control_plane_token if control_plane_token is not None else api_key
        self._api_key = api_key
        self._target: Target | None = target
        self._base_url = _resolve_base_url(base_url, target)
        self._control_plane_base_url = _resolve_control_plane_base_url(control_plane_base_url, self._base_url)
        # ~keep Readable, unlike the other constructor arguments, because a
        # ~keep two-origin client is the one case where "which host will this
        # ~keep actually call?" is not answerable from the constructor call: the
        # ~keep control plane silently defaults to `base_url`. Go exposes it as
        # ~keep `ControlPlaneBaseURL()` and TypeScript as a public field, so all
        # ~keep three read it back the same way.
        self._timeout = timeout
        self._retries = retries
        self._retry_on: frozenset[int] = frozenset(retry_on) if retry_on is not None else _DEFAULT_RETRY_STATUSES
        self._retry_backoff: BackoffStrategy = retry_backoff
        self._retry_non_idempotent = retry_non_idempotent
        self._probed_tier: str | None = None
        self._poll_cooldown = _JobCooldown()
        self._cancel_cooldown = _JobCooldown()
        self._headers = httpx.Headers({"User-Agent": _user_agent()})
        if headers:
            self._headers.update(headers)
        if api_key is not None:
            self._headers["Authorization"] = f"Bearer {api_key}"

    def _job_cooldown(self, method: str, path: str, deadline: float | None) -> _JobCooldown | None:
        if deadline is None:
            return None
        if method == "POST" and path == _BATCH_JOB_STATUS_PATH:
            return self._poll_cooldown
        if path.startswith("/v1/jobs/") and path.count("/") == 3:
            if method == "GET":
                return self._poll_cooldown
            if method == "DELETE":
                return self._cancel_cooldown
        return None

    def _should_retry_response(
        self,
        *,
        attempt: int,
        method: str,
        path: str,
        status: int,
        conditional: bool,
        wait_deadline: float | None,
    ) -> bool:
        if wait_deadline is not None and status == 429:
            return True
        # ~keep Both POSTs are safe to replay: one only reads, the other is keyed by the caller's job ID.
        replay_safe = path == _BATCH_JOB_STATUS_PATH or path.startswith(_LEXICAL_COLLECTIONS_PATH)
        retry_method = "GET" if replay_safe else method
        return attempt < self._retries and self._should_retry_status(retry_method, status, conditional=conditional)

    def _should_retry_status(self, method: str, status: int, *, conditional: bool = False) -> bool:
        """Whether a response with ``status`` to a ``method`` request is replayed.

        ``status`` must be in ``retry_on``. 429 is then replayed for every method;
        any other status only for an idempotent method that carries no
        ``If-Match`` (``conditional``), or for every other request when the
        client was built with ``retry_non_idempotent=True``.
        """
        if status not in self._retry_on:
            return False
        if status in _ALWAYS_RETRYABLE_STATUSES:
            return True
        if method.upper() in _IDEMPOTENT_METHODS and not conditional:
            return True
        return self._retry_non_idempotent

    def _conditional_write(self, method: str, headers: Mapping[str, str] | None) -> bool:
        """Whether a write carries ``If-Match``. A conditional read changes nothing, so it stays replayable."""
        return method.upper() not in _READ_METHODS and (
            "If-Match" in self._headers or any(name.lower() == "if-match" for name in headers or {})
        )

    def _allows_transport_retry(
        self, error: httpx.TransportError, *, method: str, path: str, uncertain_write: bool
    ) -> bool:
        # A connection or pool failure happened before sending request bytes.
        if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)):
            return True
        if _local_upload(method, path):
            return False
        if self._retry_non_idempotent:
            return True
        return _replay_safe_post(method, path) or (method.upper() in _IDEMPOTENT_METHODS and not uncertain_write)

    def _require_tier_or_raise(self, tier: str, required: Target, method_name: str) -> None:
        if tier != required:
            raise TierError(method=method_name, required=required, actual=tier or "unknown")

    def _require_known_pro_tier(self, method_name: str) -> None:
        known_tier = self._target or self._probed_tier
        if known_tier is not None:
            self._require_tier_or_raise(known_tier, "pro", method_name)

    def _replace_credential(
        self, request: httpx.Request, *, control_plane: bool, public: bool, token: str | None
    ) -> None:
        """Strip every stored credential from ``request``, then attach the one this call uses.

        A public call sends ``token`` or nothing. A data-plane call with ``token``
        sends it in place of the API key. A control-plane call sends the
        control-plane token unless a token is supplied for this request.
        """
        for name in ("Authorization", "Cookie", "Proxy-Authorization", "X-Api-Key"):
            request.headers.pop(name, None)
        credential = self._control_plane_token if control_plane and not public and token is None else token
        if credential:
            request.headers["Authorization"] = f"Bearer {credential}"

    @property
    def control_plane_base_url(self) -> str:
        """Origin the control-plane surface will be addressed at.

        The same as the data-plane base URL unless ``control_plane_base_url``
        was passed: Enterprise runs the control plane as a second binary on its
        own origin, while Pro serves both planes from one.

        """
        return self._control_plane_base_url


class XbergClient(_BaseClient):
    """Synchronous client for Xberg Enterprise and Xberg Pro.

    >>> with XbergClient(api_key="kz_...", base_url="https://xberg.example.com") as client:  # doctest: +SKIP
    ...     job = client.extract(file=Path("invoice.pdf"))
    ...     result = client.wait_for_job(str(job.id))
    """

    def __init__(  # noqa: PLR0913 ~keep Keyword-only configuration surface, mirrored across the three SDKs.
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        control_plane_base_url: str | None = None,
        control_plane_token: str | None = None,
        target: Target | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        headers: Mapping[str, str] | None = None,
        retries: int = _DEFAULT_RETRIES,
        retry_on: Iterable[int] | None = None,
        retry_backoff: BackoffStrategy = "exponential",
        retry_non_idempotent: bool = False,
    ) -> None:
        super().__init__(
            api_key=api_key,
            base_url=base_url,
            control_plane_base_url=control_plane_base_url,
            control_plane_token=control_plane_token,
            target=target,
            timeout=timeout,
            headers=headers,
            retries=retries,
            retry_on=retry_on,
            retry_backoff=retry_backoff,
            retry_non_idempotent=retry_non_idempotent,
        )
        self._http = httpx.Client(base_url=self._base_url, timeout=self._timeout, headers=self._headers)
        self._tier_lock = threading.Lock()

    def __enter__(self) -> Self:
        """Enter the context manager."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Exit the context manager and close the underlying HTTP transport."""
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP transport, releasing connections."""
        self._http.close()

    def _request(  # noqa: PLR0913 ~keep Preserve explicit transport flags and per-request project isolation.
        self,
        method: str,
        path: str,
        *,
        files: Any | None = None,
        data: Any | None = None,
        json_body: Any | None = None,
        content: bytes | None = None,
        params: Mapping[str, Any] | None = None,
        control_plane: bool = False,
        public: bool = False,
        token: str | None = None,
        project_id: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
        omit_project_header: bool = False,
        one_time_write: bool = False,
        wait_deadline: float | None = None,
    ) -> httpx.Response:
        """Issue one HTTP request with the configured retry engine, returning the raw response."""
        retries = _RequestRetries(self._retry_backoff, self._job_cooldown(method, path, wait_deadline))
        single_use_write = _single_use_write(method, path, extra_headers)
        # ~keep The only raw-body route either spec declares is the octet-stream
        # ~keep local upload, so `content` implies that media type; httpx sets no
        # ~keep Content-Type of its own for a bytes body and the route answers 415.
        headers = {"Content-Type": _OCTET_STREAM_CONTENT_TYPE} if content is not None else None
        if project_id is not None:
            if not project_id.strip():
                raise ValueError("Pro project ID must not be blank")
            self._require_tier("pro", "job project selection", wait_deadline)
            if path in _EXTRACT_PATHS:
                headers = {**(headers or {}), "X-Project-ID": project_id}
            else:
                params = {**(params or {}), "project_id": project_id}
        if extra_headers:
            headers = {**(headers or {}), **extra_headers}
        uncertain_write = one_time_write or self._conditional_write(method, headers)
        if files and self._retries > 0:
            _reject_unretryable_files(files)
        while True:
            timeout = self._timeout if wait_deadline is None else min(self._timeout, _remaining_job_wait(wait_deadline))
            try:
                request = self._http.build_request(
                    method,
                    self._control_plane_base_url + path if control_plane else path,
                    files=files,
                    data=data,
                    json=json_body,
                    content=content,
                    headers=headers,
                    params=params,
                    timeout=timeout,
                )
                if control_plane or public or token is not None:
                    self._replace_credential(request, control_plane=control_plane, public=public, token=token)
                if omit_project_header:
                    request.headers.pop("X-Project-ID", None)
                if _omit_registration_attempt_header(path, extra_headers):
                    request.headers.pop(_REGISTRATION_ATTEMPT_HEADER, None)
                response = self._send_job_request(request, wait_deadline, retries)
            except httpx.TransportError as exc:
                _check_job_deadline(wait_deadline)
                if (
                    retries.attempt < self._retries
                    and not _uncertain_submission(method, path)
                    and self._allows_transport_retry(exc, method=method, path=path, uncertain_write=uncertain_write)
                ):
                    time.sleep(_job_wait_delay(retries.next_attempt(), wait_deadline))
                    continue
                raise XbergError(f"network error contacting {path}", status_code=None) from exc
            _check_job_deadline(wait_deadline)
            if response.is_success or (single_use_write and response.status_code != 429):
                return response
            if self._should_retry_response(
                attempt=retries.attempt,
                method=method,
                path=path,
                status=response.status_code,
                conditional=uncertain_write,
                wait_deadline=wait_deadline,
            ):
                delay = retries.response_delay(response, wait_deadline)
                if delay is not None:
                    time.sleep(delay)
                continue
            return response

    def _send_job_request(
        self, request: httpx.Request, deadline: float | None, retries: _RequestRetries
    ) -> httpx.Response:
        if deadline is None:
            return self._http.send(request, follow_redirects=False)
        if retries.cooldown is not None:
            for delay in retries.cooldown.wait_delays(deadline):
                time.sleep(delay)

        # ~keep HTTPX applies a separate timeout to each blocking phase.
        # Refresh the body timeout after receiving the response headers.
        request.extensions["timeout"] = httpx.Timeout(min(self._timeout, _remaining_job_wait(deadline))).as_dict()
        response = self._http.send(request, follow_redirects=False, stream=True)
        try:
            if response.status_code == 429:
                retries.publish_rate_limit(response)
            else:
                request.extensions["timeout"]["read"] = min(self._timeout, _remaining_job_wait(deadline))
                if isinstance(response.stream, httpx.SyncByteStream):
                    response.stream = _SyncJobWaitStream(response.stream, deadline)
                response.read()
            return response
        finally:
            response.close()

    def _request_json(  # noqa: PLR0913 ~keep Mirrors the transport flags `_request` takes.
        self,
        method: str,
        path: str,
        *,
        files: Any | None = None,
        data: Any | None = None,
        json_body: Any | None = None,
        content: bytes | None = None,
        params: Mapping[str, Any] | None = None,
        project_id: str | None = None,
        public: bool = False,
        token: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
        omit_project_header: bool = False,
        one_time_write: bool = False,
        wait_deadline: float | None = None,
    ) -> Any:
        """Issue a request, raise on non-2xx, and decode the JSON body (``None`` for empty bodies)."""
        response = self._request(
            method,
            path,
            files=files,
            data=data,
            json_body=json_body,
            content=content,
            params=params,
            project_id=project_id,
            public=public,
            token=token,
            extra_headers=extra_headers,
            omit_project_header=omit_project_header,
            one_time_write=one_time_write,
            wait_deadline=wait_deadline,
        )
        raise_for_status(response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    def _request_bytes(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        project_id: str | None = None,
        public: bool = False,
        omit_project_header: bool = False,
        token: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
    ) -> bytes:
        """Issue a request, raise on non-2xx, and return the raw (non-JSON) response body."""
        response = self._request(
            method,
            path,
            params=params,
            project_id=project_id,
            public=public,
            omit_project_header=omit_project_header,
            token=token,
            extra_headers=extra_headers,
        )
        raise_for_status(response)
        return response.content

    @contextmanager
    def _request_stream(
        self, method: str, path: str, *, accept: str, project_id: str | None = None
    ) -> Iterator[httpx.Response]:
        """Open a streaming response, closing it on every exit path.

        Deliberately not routed through :meth:`_request`. That method is the
        retry engine, and retrying a partially-consumed stream replays every
        event the caller already handled -- from the client's side an
        indistinguishable duplicate, from the server's a second subscription.
        No ``Retry-After`` makes that safe, so the stream simply opts out.

        The read timeout is lifted for a related reason: ``timeout`` bounds a
        request/response round trip, while a subscription is idle between
        events by design. Connect, write and pool timeouts still apply.
        """
        params = None
        if project_id is not None:
            if not project_id.strip():
                raise ValueError("Pro project ID must not be blank")
            self._require_tier("pro", "job project selection")
            params = {"project_id": project_id}
        timeout = httpx.Timeout(self._timeout, read=None)
        with self._http.stream(method, path, headers={"Accept": accept}, timeout=timeout, params=params) as response:
            if not response.is_success:
                response.read()
                raise_for_status(response)
            yield response

    def _resolve_tier(self, wait_deadline: float | None = None) -> str:
        """Return the effective tier — an explicit ``target`` if set, else probed from ``/healthz``.

        ``_tier_lock`` makes the probe single-flight: concurrent callers share
        one in-flight ``GET /healthz`` instead of each issuing their own. The
        lock is dedicated to tier resolution, so it never serializes unrelated
        requests. A failed probe (see :func:`_parse_probed_tier`) is never
        cached, so a later call can retry instead of being stuck with a bad
        result for the client's lifetime.
        """
        if self._target is not None:
            return self._target
        lock_timeout = -1.0 if wait_deadline is None else min(_remaining_job_wait(wait_deadline), threading.TIMEOUT_MAX)
        if not self._tier_lock.acquire(timeout=lock_timeout):
            raise ClientTimeoutError("tier discovery exceeded the wait timeout", status_code=None)
        try:
            if self._probed_tier is None:
                self._probed_tier = _parse_probed_tier(
                    self._request_json("GET", "/healthz", wait_deadline=wait_deadline)
                )
            return self._probed_tier
        finally:
            self._tier_lock.release()

    def _require_tier(self, required: Target, method_name: str, wait_deadline: float | None = None) -> None:
        self._require_tier_or_raise(self._resolve_tier(wait_deadline), required, method_name)

    def _rag_project_header(self, project_id: str | None) -> dict[str, str] | None:
        if project_id is None:
            return None
        self._require_tier("pro", "RAG project selection")
        if not project_id.strip():
            raise ValueError("Pro project ID must not be blank")
        return {"X-Project-ID": project_id}

    # -- Shared surface (Enterprise + Pro) ---------------------------------

    def extract(
        self,
        *,
        file: FileInput,
        options: OptionsInput = None,
        webhook: Mapping[str, Any] | None = None,
        config: FileConfigInput = None,
        document_id: str | UUID | None = None,
        project_id: str | None = None,
    ) -> ExtractionJobResponse:
        """Submit a single document for extraction via ``POST /v1/extract`` (multipart).

        ``config`` is a per-file :class:`FileExtractionConfig` override sent as the
        ``config-<filename>`` part. The server resolves it against
        ``options.extraction_config``, any preset and the project default.
        Enterprise-only ``document_id`` identifies the document across extraction versions.
        Pro-only ``project_id`` selects the project for submission and subsequent job reads.
        """
        return self.extract_batch(
            [file],
            options=options,
            webhook=webhook,
            configs=None if config is None else [config],
            document_ids=None if document_id is None else [document_id],
            project_id=project_id,
        )[0]

    def extract_batch(
        self,
        files: Iterable[FileInput],
        options: OptionsInput = None,
        webhook: Mapping[str, Any] | None = None,
        configs: Sequence[FileConfigInput] | None = None,
        document_ids: Sequence[str | UUID | None] | None = None,
        *,
        project_id: str | None = None,
    ) -> list[ExtractionJobResponse]:
        """Submit multiple documents in a SINGLE multipart request carrying every file.

        ``configs``, when given, holds one per-file override per entry of ``files``
        in the same order (``None`` for no override) and must be the same length.
        Enterprise-only ``document_ids`` follows the same ordering, with UUIDs or ``None``.
        Duplicate filenames must have identical document IDs, including missing IDs.
        """
        materialized = list(files)
        if not materialized:
            raise XbergError("extract_batch called with no files", status_code=None)
        lineage = _document_lineage_data(materialized, document_ids)
        if lineage:
            self._require_tier("enterprise", "document lineage")
        file_parts = _multipart_files(materialized)
        data = _multipart_data(options, webhook)
        data.update(_per_file_config_data(file_parts, configs))
        data.update(lineage)
        payload = self._request_json("POST", "/v1/extract", files=file_parts, data=data, project_id=project_id)
        job_ids = _job_ids_from_extract_response(payload)
        return [_extraction_job(self.get_job(job_id, project_id=project_id)) for job_id in job_ids]

    def extract_keyed(
        self,
        files: Iterable[FileInput],
        *,
        idempotency_key: str,
        options: OptionsInput = None,
        configs: Sequence[FileConfigInput] | None = None,
        project_id: str | None = None,
    ) -> list[ExtractionJobResponse]:
        """Submit one retryable inline batch via Pro's ``POST /v1/extract/keyed`` (multipart).

        ``idempotency_key`` is sent as the required ``Idempotency-Key`` header. Reusing it
        with the same files and configuration replays the accepted response instead of
        creating new jobs; reusing it with different input answers 409. ``configs``
        follows :meth:`extract_batch`. Webhooks and document lineage are not accepted
        on this route.
        """
        file_parts, data = _keyed_extract_parts(files, idempotency_key, options, configs)
        self._require_tier("pro", "extract_keyed")
        payload = self._request_json(
            "POST",
            "/v1/extract/keyed",
            files=file_parts,
            data=data,
            project_id=project_id,
            extra_headers={"Idempotency-Key": idempotency_key},
        )
        job_ids = _job_ids_from_extract_response(payload)
        return [_extraction_job(self.get_job(job_id, project_id=project_id)) for job_id in job_ids]

    def register_extraction_document(
        self,
        body: RegisteredDocumentRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        registration_attempt_id: str | UUID | None = None,
        session_token: str | None = None,
    ) -> DocumentSubmission:
        """Register a document using Pro's default extraction plan.

        To bind the submission to a receipt, pass the reserved attempt ID with the
        same signed session and project used for reservation. If the upload outcome
        is unconfirmed, read its receipt with :meth:`get_registered_extraction_attempt`.
        """
        headers = _registration_headers(project_id, session_token, registration_attempt_id)
        if session_token is None:
            self._require_tier("pro", "register_extraction_document")
        else:
            self._require_known_pro_tier("register_extraction_document")
        payload = self._request_json(
            "POST",
            _REGISTERED_EXTRACT_PATH,
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=headers,
            omit_project_header=session_token is not None and project_id is None,
        )
        return DocumentSubmission.from_dict(_expect_object(payload, "registered extraction"))

    def reserve_registered_extraction_attempt(
        self, *, session_token: str, project_id: str | None = None
    ) -> RegistrationAttemptResponse:
        """Reserve a Pro document registration attempt with a signed project session."""
        _check_session_token(session_token, required=True)
        self._require_known_pro_tier("reserve_registered_extraction_attempt")
        payload = self._request_json(
            "POST",
            _REGISTRATION_ATTEMPTS_PATH,
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            omit_project_header=project_id is None,
        )
        return _parse_registration_attempt(payload)

    def get_registered_extraction_attempt(
        self, attempt_id: str | UUID, *, session_token: str, project_id: str | None = None
    ) -> RegistrationAttemptResponse:
        """Read a Pro receipt with its original signed session and project.

        A pending receipt or a :class:`NotFoundError` leaves the upload outcome unconfirmed.
        """
        _check_session_token(session_token, required=True)
        expected_id = _registration_attempt_id(attempt_id, "attempt_id")
        self._require_known_pro_tier("get_registered_extraction_attempt")
        payload = self._request_json(
            "GET",
            f"{_REGISTRATION_ATTEMPTS_PATH}/{expected_id}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            omit_project_header=project_id is None,
        )
        return _parse_registration_attempt(payload, expected_id)

    def get_job(self, job_id: str, *, project_id: str | None = None) -> GetJobResponse:
        """Fetch a tagged extraction or crawl job record (``GET /v1/jobs/{id}``)."""
        return self._read_job(job_id, project_id)

    def _read_job(self, job_id: str, project_id: str | None, wait_deadline: float | None = None) -> GetJobResponse:
        return _parse_get_job(
            self._request_json("GET", f"/v1/jobs/{_q(job_id)}", project_id=project_id, wait_deadline=wait_deadline)
        )

    def get_job_result(self, job_id: str, *, project_id: str | None = None) -> JobResult:
        """Fetch a job's stored result envelope (``GET /v1/jobs/{id}/result``).

        Served identically by both tiers. Answers 409 until the job reaches a terminal
        successful status (``completed``, ``partial_success`` or ``completed_with_errors``), and 404 once the stored
        result has passed its retention window.
        """
        return _parse_job_result(self._request_json("GET", f"/v1/jobs/{_q(job_id)}/result", project_id=project_id))

    def list_jobs(self, *, limit: int | None = None, offset: int | None = None, project_id: str | None = None) -> Any:
        """List jobs via ``GET /v1/jobs`` (paginated). Returns the decoded response body."""
        params = {k: v for k, v in (("limit", limit), ("offset", offset)) if v is not None}
        return self._request_json("GET", "/v1/jobs", params=params or None, project_id=project_id)

    def cancel_job(self, job_id: str, *, project_id: str | None = None, timeout: float | None = None) -> None:
        """Cancel an extraction job (``DELETE /v1/jobs/{id}``, 204 whether pending or already terminal).

        A rate-limited cancel is retried only after the server's ``Retry-After``, within ``timeout`` seconds
        (default: the client's request timeout). Pass a longer ``timeout`` to honor a longer ``Retry-After``;
        when the wait would outlast it, :class:`xberg_io_sdk.errors.TimeoutError` is raised instead.
        """
        deadline = time.monotonic() + (self._timeout if timeout is None else timeout)
        self._request_json("DELETE", f"/v1/jobs/{_q(job_id)}", project_id=project_id, wait_deadline=deadline)

    def wait_for_job(
        self,
        job_id: str,
        *,
        timeout: float = _DEFAULT_WAIT_TIMEOUT,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        backoff: BackoffStrategy = "exponential",
        project_id: str | None = None,
    ) -> ExtractionJobResponse:
        """Poll ``GET /v1/jobs/{id}`` until the job reaches a terminal status or ``timeout`` elapses.

        Raises :class:`xberg_io_sdk.errors.TimeoutError` if the deadline is hit first, and
        :class:`xberg_io_sdk.errors.XbergError` if the job ends ``failed``/``cancelled``. A job ending
        ``partial_success`` or ``completed_with_errors`` is returned.
        """
        deadline = time.monotonic() + timeout
        interval = poll_interval
        while True:
            job = _extraction_job(self._read_job(job_id, project_id, deadline))
            if job.status in _TERMINAL_STATUSES:
                _raise_if_failed(job)
                return job
            now = time.monotonic()
            if now >= deadline:
                raise ClientTimeoutError(
                    f"job {job_id} did not reach a terminal status within {timeout}s",
                    status_code=None,
                )
            time.sleep(min(interval, deadline - now))
            interval = _next_interval(interval, backoff)

    def wait_for_jobs(
        self,
        job_ids: Iterable[str | UUID],
        *,
        timeout: float = _DEFAULT_WAIT_TIMEOUT,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        backoff: BackoffStrategy = "exponential",
        project_id: str | None = None,
    ) -> list[ExtractionJobResponse]:
        """Wait for many jobs, checking at most 100 outstanding IDs per status request.

        Raises :class:`xberg_io_sdk.errors.TimeoutError` if ``timeout`` elapses first. A job ending in
        ``failed`` or ``cancelled`` causes the wait to raise :class:`xberg_io_sdk.errors.XbergError`.
        """
        wait = _BulkJobWait.start(job_ids, timeout)
        if wait.pending and project_id is not None:
            if not project_id.strip():
                raise ValueError("Pro project ID must not be blank")
            self._require_tier("pro", "job project selection", wait.deadline)
        interval = poll_interval
        while wait.pending:
            if not wait.legacy:
                self._poll_job_batches(wait, project_id)
            if wait.legacy:
                for index, job_id in enumerate(list(wait.pending)):
                    if index:
                        time.sleep(_job_wait_delay(_LEGACY_POLL_SPACING, wait.deadline))
                    wait.record(job_id, self._read_job(job_id, project_id, wait.deadline))
            if wait.pending:
                delay = max(interval, _LEGACY_POLL_SPACING) if wait.legacy else interval
                time.sleep(_job_wait_delay(delay, wait.deadline))
                interval = _next_interval(interval, backoff)
        return wait.results()

    def _poll_job_batches(self, wait: _BulkJobWait, project_id: str | None) -> None:
        for batch in wait.batches():
            body: dict[str, Any] = {"job_ids": batch}
            if project_id is not None:
                body["project_id"] = project_id
            try:
                payload = self._request_json(
                    "POST", _BATCH_JOB_STATUS_PATH, json_body=body, wait_deadline=wait.deadline
                )
            except XbergError as error:
                if not _unsupported_job_status_route(error):
                    raise
                wait.legacy = True
                return
            for job_id in _terminal_job_ids(batch, payload):
                wait.record(job_id, self._read_job(job_id, project_id, wait.deadline))

    def extract_and_wait(
        self,
        *,
        file: FileInput,
        options: OptionsInput = None,
        webhook: Mapping[str, Any] | None = None,
        config: FileConfigInput = None,
        document_id: str | UUID | None = None,
        timeout: float = _DEFAULT_WAIT_TIMEOUT,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        backoff: BackoffStrategy = "exponential",
        project_id: str | None = None,
    ) -> ExtractionJobResponse:
        """Submit a document and block until extraction completes (raises on failure/timeout)."""
        job = self.extract(
            file=file, options=options, webhook=webhook, config=config, document_id=document_id, project_id=project_id
        )
        return self.wait_for_job(
            str(job.id), timeout=timeout, poll_interval=poll_interval, backoff=backoff, project_id=project_id
        )

    def audit(self, *, action: str | None = None, limit: int | None = None, offset: int | None = None) -> Any:
        """Fetch audit-log entries via ``GET /v1/audit``. Returns the decoded response body."""
        params = {k: v for k, v in (("action", action), ("limit", limit), ("offset", offset)) if v is not None}
        return self._request_json("GET", "/v1/audit", params=params or None)

    def list_rag_collections(self, *, project_id: str | None = None) -> Any:
        """List RAG collections (``GET /v1/rag/collections``)."""
        return self._request_json("GET", "/v1/rag/collections", extra_headers=self._rag_project_header(project_id))

    def create_rag_collection(self, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Create a RAG collection (``POST /v1/rag/collections``)."""
        return self._request_json(
            "POST", "/v1/rag/collections", json_body=body, extra_headers=self._rag_project_header(project_id)
        )

    def get_rag_collection(self, name: str, *, project_id: str | None = None) -> Any:
        """Fetch a RAG collection (``GET /v1/rag/collections/{name}``)."""
        return self._request_json(
            "GET", f"/v1/rag/collections/{_q(name)}", extra_headers=self._rag_project_header(project_id)
        )

    def delete_rag_collection(self, name: str, *, project_id: str | None = None) -> None:
        """Delete a RAG collection (``DELETE /v1/rag/collections/{name}``, 204)."""
        self._request_json(
            "DELETE", f"/v1/rag/collections/{_q(name)}", extra_headers=self._rag_project_header(project_id)
        )

    def list_rag_documents(
        self, name: str, *, limit: int | None = None, cursor: str | None = None, project_id: str | None = None
    ) -> ListRagDocumentsResponse:
        """List live collection documents. Pass the previous page's cursor to continue."""
        payload = self._request_json(
            "GET",
            f"/v1/rag/collections/{_q(name)}/documents",
            params=_query_params(limit=limit, cursor=cursor),
            extra_headers=self._rag_project_header(project_id),
        )
        return ListRagDocumentsResponse.from_dict(_expect_object(payload, "RAG document list"))

    def add_rag_documents(self, name: str, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Add documents to a RAG collection (``POST /v1/rag/collections/{name}/documents``)."""
        return self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/documents",
            json_body=body,
            extra_headers=self._rag_project_header(project_id),
        )

    def delete_rag_documents(self, name: str, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Delete documents from a RAG collection by ID or filter (``DELETE .../documents``).

        Returns the decoded ``{"deleted_count": ...}`` response body.
        """
        return self._request_json(
            "DELETE",
            f"/v1/rag/collections/{_q(name)}/documents",
            json_body=body,
            extra_headers=self._rag_project_header(project_id),
        )

    def reindex_rag_document(
        self, name: str, document_id: str, body: Mapping[str, Any] | None = None, *, project_id: str | None = None
    ) -> Any:
        """Reindex a RAG document (``POST /v1/rag/collections/{name}/documents/{id}/reindex``)."""
        return self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/documents/{_q(document_id)}/reindex",
            json_body=body,
            extra_headers=self._rag_project_header(project_id),
        )

    def rag_retrieve(self, name: str, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Retrieve chunks from a RAG collection (``POST /v1/rag/collections/{name}/retrieve``)."""
        return self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/retrieve",
            json_body=body,
            extra_headers=self._rag_project_header(project_id),
        )

    def rag_ranked_full_text_availability(self, name: str, *, project_id: str | None = None) -> RankedAvailability:
        """Check whether ranked full-text retrieval is available for a collection."""
        payload = self._request_json(
            "GET",
            f"/v1/rag/collections/{_q(name)}/ranked-full-text-availability",
            extra_headers=self._rag_project_header(project_id),
        )
        return RankedAvailability.from_dict(_expect_object(payload, "ranked retrieval availability"))

    def rag_retrieve_ranked_full_text(
        self, name: str, body: RankedRequest | Mapping[str, Any], *, project_id: str | None = None
    ) -> RetrieveResponse:
        """Search a collection using ranked full-text retrieval."""
        payload = self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/retrieve-ranked-full-text",
            json_body=_coerce_body(body),
            extra_headers=self._rag_project_header(project_id),
        )
        return RetrieveResponse.from_dict(_expect_object(payload, "ranked retrieval"))

    def rag_ranked_full_text_documents_availability(
        self, name: str, *, project_id: str, collection_id: str | UUID | None = None
    ) -> RankedAvailability:
        """Pro only: check whether whole-document ranked retrieval is available for a collection.

        Needs a signed human session as the client credential. With ``collection_id``, the answer is
        unavailable unless that ID is the collection currently at ``name``.
        """
        self._require_tier("pro", "rag_ranked_full_text_documents_availability")
        payload = self._request_json(
            "GET",
            f"/v1/rag/collections/{_q(name)}/ranked-full-text-documents-availability",
            extra_headers={**_project_selection_header(project_id), **_collection_selection_header(collection_id)},
        )
        return RankedAvailability.from_dict(_expect_object(payload, "ranked document retrieval availability"))

    def rag_retrieve_ranked_full_text_documents(
        self,
        name: str,
        body: RankedDocumentRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        collection_id: str | UUID | None = None,
    ) -> RankedDocumentResponse:
        """Pro only: rank a collection's whole documents by full text, without embeddings or filters.

        A signed human session must name its ``project_id``. With ``collection_id``, the request is refused
        unless that ID is the collection currently at ``name``.
        """
        self._require_tier("pro", "rag_retrieve_ranked_full_text_documents")
        payload = self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/retrieve-ranked-full-text-documents",
            json_body=_coerce_body(body),
            extra_headers={**_project_selection_header(project_id), **_collection_selection_header(collection_id)},
        )
        return RankedDocumentResponse.from_dict(_expect_object(payload, "ranked document retrieval"))

    def migrate_rag_embeddings(self, name: str, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Kick off an embedding migration (``POST /v1/rag/collections/{name}/migrate-embeddings``)."""
        return self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/migrate-embeddings",
            json_body=body,
            extra_headers=self._rag_project_header(project_id),
        )

    def get_rag_migration_job(self, name: str, job_id: str, *, project_id: str | None = None) -> Any:
        """Poll an embedding-migration job (``GET .../migrate-embeddings/{job_id}``)."""
        return self._request_json(
            "GET",
            f"/v1/rag/collections/{_q(name)}/migrate-embeddings/{_q(job_id)}",
            extra_headers=self._rag_project_header(project_id),
        )

    def create_rag_lexical_document(
        self,
        collection_id: str | UUID,
        body: LexicalDocumentSubmission | Mapping[str, Any],
        *,
        project_id: str | None = None,
    ) -> CreateDocumentAsyncResponse:
        """Submit text to a lexical collection.

        Returns the job to poll.

        The body's ``job_id`` is a caller-chosen ULID, so resubmitting the same ID and text is safe.
        Pro 0.9.0 serves the route when lexical intake is configured.
        """
        headers = None
        if project_id is not None:
            self._require_tier("pro", "RAG project selection")
            headers = _project_selection_header(project_id)
        payload = self._request_json(
            "POST",
            f"/v1/rag/lexical-collections/{_q(str(collection_id))}/documents",
            json_body=_coerce_body(body),
            extra_headers=headers,
        )
        return CreateDocumentAsyncResponse.from_dict(_expect_object(payload, "lexical submission"))

    def get_rag_lexical_job(self, job_id: str, *, project_id: str | None = None) -> RagJobStatusResponse:
        """Poll a lexical intake job. Pro 0.9.0 serves the route when lexical intake is configured."""
        headers = None
        if project_id is not None:
            self._require_tier("pro", "RAG project selection")
            headers = _project_selection_header(project_id)
        payload = self._request_json("GET", f"/v1/rag/lexical-jobs/{_q(job_id)}", extra_headers=headers)
        return RagJobStatusResponse.from_dict(_expect_object(payload, "lexical job status"))

    def get_rag_job(self, job_id: str, *, project_id: str | None = None) -> Any:
        """Fetch a RAG job's status (``GET /v1/rag/jobs/{job_id}``)."""
        return self._request_json(
            "GET", f"/v1/rag/jobs/{_q(job_id)}", extra_headers=self._rag_project_header(project_id)
        )

    def presets(self) -> list[PresetSummary]:
        """List the curated, read-only managed presets (``GET /v1/presets``)."""
        return _parse_presets(self._request_json("GET", "/v1/presets"))

    def get_preset(self, preset_id: str) -> PresetDetail:
        """Fetch one managed preset in full (``GET /v1/presets/{id}``)."""
        return PresetDetail.from_dict(
            _expect_object(self._request_json("GET", f"/v1/presets/{_q(preset_id)}"), "preset")
        )

    def get_preset_sample(self, preset_id: str, name: str) -> bytes:
        """Fetch a preset's bundled sample document (``GET /v1/presets/{id}/sample/{name}``, raw bytes)."""
        return self._request_bytes("GET", f"/v1/presets/{_q(preset_id)}/sample/{_q(name)}")

    def list_preset_suggestion_models(
        self, *, project_id: str | None = None, session_token: str | None = None
    ) -> SuggestionModelsResponse:
        """List models available for preset suggestions."""
        _check_session_token(session_token)
        payload = self._request_json(
            "GET", "/v1/preset-suggestions", token=session_token, extra_headers=_project_selection_header(project_id)
        )
        return SuggestionModelsResponse.from_dict(_expect_object(payload, "preset suggestion models"))

    def get_saved_preset_suggestion_baseline(
        self, preset_id: str | UUID, *, project_id: str | None = None, session_token: str | None = None
    ) -> SavedSuggestionBaselineResponse:
        """Read a saved preset's revision and fingerprint for a suggestion."""
        _check_session_token(session_token)
        payload = self._request_json(
            "GET",
            f"/v1/preset-suggestions/saved-presets/{_q(preset_id)}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return SavedSuggestionBaselineResponse.from_dict(_expect_object(payload, "preset suggestion baseline"))

    def suggest_preset(
        self,
        body: PresetSuggestionRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> PresetSuggestionDraftResponse:
        """Generate a validated preset draft from completed job samples."""
        _check_session_token(session_token)
        payload = self._request_json(
            "POST",
            "/v1/preset-suggestions",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return PresetSuggestionDraftResponse.from_dict(_expect_object(payload, "preset suggestion"))

    def list_saved_presets(
        self,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListSavedPresetsResponse:
        """List the project's saved presets (``GET /v1/saved_presets``, paginated)."""
        payload = self._request_json("GET", _SAVED_PRESETS_PATH, params=_pagination(limit, offset))
        return ListSavedPresetsResponse.from_dict(_expect_object(payload, "saved preset list"))

    def create_saved_preset(self, body: CreateSavedPresetRequest | Mapping[str, Any]) -> CreateSavedPresetResponse:
        """Create a saved preset (``POST /v1/saved_presets``)."""
        payload = self._request_json("POST", _SAVED_PRESETS_PATH, json_body=_coerce_body(body))
        return CreateSavedPresetResponse.from_dict(_expect_object(payload, "saved preset"))

    def get_saved_preset(self, preset_id: str | UUID) -> SavedPresetDetail:
        """Fetch one saved preset in full (``GET /v1/saved_presets/{preset_id}``)."""
        payload = self._request_json("GET", f"{_SAVED_PRESETS_PATH}/{_q(preset_id)}")
        return SavedPresetDetail.from_dict(_expect_object(payload, "saved preset"))

    def update_saved_preset(
        self,
        preset_id: str | UUID,
        body: UpdateSavedPresetRequest | Mapping[str, Any],
    ) -> UpdateSavedPresetResponse:
        """Replace a saved preset's definition (``PATCH /v1/saved_presets/{preset_id}``)."""
        payload = self._request_json("PATCH", f"{_SAVED_PRESETS_PATH}/{_q(preset_id)}", json_body=_coerce_body(body))
        return UpdateSavedPresetResponse.from_dict(_expect_object(payload, "saved preset"))

    def delete_saved_preset(self, preset_id: str | UUID) -> None:
        """Delete a saved preset (``DELETE /v1/saved_presets/{preset_id}``, 204)."""
        self._request_json("DELETE", f"{_SAVED_PRESETS_PATH}/{_q(preset_id)}")

    def list_auto_tune_jobs(self, *, limit: int | None = None, offset: int | None = None) -> ListAutoTuneJobsResponse:
        """List auto-tune jobs (``GET /v1/auto-tune``, paginated)."""
        payload = self._request_json("GET", _AUTO_TUNE_PATH, params=_pagination(limit, offset))
        return ListAutoTuneJobsResponse.from_dict(_expect_object(payload, "auto-tune job list"))

    def submit_auto_tune(
        self,
        request: CreateAutoTuneJobRequest | Mapping[str, Any],
        files: Iterable[FileInput],
    ) -> CreateAutoTuneJobResponse:
        """Submit an auto-tune job (``POST /v1/auto-tune``: a JSON ``request`` part plus one ``file`` part each)."""
        materialized = list(files)
        if not materialized:
            raise XbergError("submit_auto_tune called with no files", status_code=None)
        payload = self._request_json(
            "POST",
            _AUTO_TUNE_PATH,
            files=_multipart_files(materialized),
            data=_auto_tune_multipart_data(request),
        )
        return CreateAutoTuneJobResponse.from_dict(_expect_object(payload, "auto-tune job"))

    def get_auto_tune_capabilities(self) -> AutoTuneCapabilitiesResponse:
        """Fetch the tunable knobs and OCR backends this instance offers (``GET /v1/auto-tune/capabilities``)."""
        payload = self._request_json("GET", f"{_AUTO_TUNE_PATH}/capabilities")
        return AutoTuneCapabilitiesResponse.from_dict(_expect_object(payload, "auto-tune capabilities"))

    def get_auto_tune_status(self, auto_tune_job_id: str) -> AutoTuneJobStatus:
        """Fetch an auto-tune job's progress (``GET /v1/auto-tune/{id}``)."""
        payload = self._request_json("GET", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}")
        return AutoTuneJobStatus.from_dict(_expect_object(payload, "auto-tune status"))

    def delete_auto_tune_job(self, auto_tune_job_id: str) -> None:
        """Delete an auto-tune job and its artifacts (``DELETE /v1/auto-tune/{id}``, 204)."""
        self._request_json("DELETE", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}")

    def promote_auto_tune_profile(
        self,
        auto_tune_job_id: str,
        body: PromoteProfileRequest | Mapping[str, Any],
    ) -> TuningProfileDetail:
        """Promote an auto-tune result to a named tuning profile (``POST /v1/auto-tune/{id}/promote``)."""
        payload = self._request_json(
            "POST", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}/promote", json_body=_coerce_body(body)
        )
        return TuningProfileDetail.from_dict(_expect_object(payload, "tuning profile"))

    def get_auto_tune_result(self, auto_tune_job_id: str) -> AutoTuneResult:
        """Fetch a finished auto-tune job's leaderboard and winning profile (``GET /v1/auto-tune/{id}/result``)."""
        payload = self._request_json("GET", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}/result")
        return AutoTuneResult.from_dict(_expect_object(payload, "auto-tune result"))

    def list_tuning_profiles(
        self, *, limit: int | None = None, offset: int | None = None
    ) -> ListTuningProfilesResponse:
        """List the promoted tuning profiles (``GET /v1/tuning-profiles``, paginated)."""
        payload = self._request_json("GET", _TUNING_PROFILES_PATH, params=_pagination(limit, offset))
        return ListTuningProfilesResponse.from_dict(_expect_object(payload, "tuning profile list"))

    def get_tuning_profile(self, profile_id: str) -> TuningProfileDetail:
        """Fetch one tuning profile in full (``GET /v1/tuning-profiles/{id}``)."""
        payload = self._request_json("GET", f"{_TUNING_PROFILES_PATH}/{_q(profile_id)}")
        return TuningProfileDetail.from_dict(_expect_object(payload, "tuning profile"))

    def delete_tuning_profile(self, profile_id: str) -> None:
        """Delete a tuning profile (``DELETE /v1/tuning-profiles/{id}``, 204)."""
        self._request_json("DELETE", f"{_TUNING_PROFILES_PATH}/{_q(profile_id)}")

    def stop_auto_tune_job(self, auto_tune_job_id: str) -> None:
        """Stop a running auto-tune job, keeping its artifacts (``POST /v1/auto-tune/{id}/stop``, 204)."""
        self._request_json("POST", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}/stop")

    def list_managed_embedding_presets(self, *, project_id: str | None = None) -> ListManagedEmbeddingPresetsResponse:
        """List the curated embedding presets a RAG collection may name (``GET /v1/rag/embedding-presets``)."""
        payload = self._request_json(
            "GET", "/v1/rag/embedding-presets", extra_headers=self._rag_project_header(project_id)
        )
        return ListManagedEmbeddingPresetsResponse.from_dict(_expect_object(payload, "embedding preset list"))

    def presign_upload(self, body: PresignUploadRequest | Mapping[str, Any]) -> PresignUploadResponse:
        """Request presigned upload URLs (``POST /v1/uploads/presign``)."""
        payload = self._request_json("POST", "/v1/uploads/presign", json_body=_coerce_body(body))
        return PresignUploadResponse.from_dict(_expect_object(payload, "presign upload"))

    def confirm_upload(self, body: ConfirmUploadRequest | Mapping[str, Any]) -> ConfirmUploadResponse:
        """Confirm a presigned upload batch and enqueue extraction (``POST /v1/uploads/confirm``, 202)."""
        payload = self._request_json("POST", "/v1/uploads/confirm", json_body=_coerce_body(body))
        return ConfirmUploadResponse.from_dict(_expect_object(payload, "confirm upload"))

    def usage(self, *, params: Mapping[str, Any] | None = None) -> Any:
        """Fetch aggregate extraction usage for a date range (``GET /v1/usage``).

        ``params`` carries the optional ``start``/``end`` ISO-8601 dates; both
        specs default the window to the current month when they are omitted.
        """
        return self._request_json("GET", "/v1/usage", params=params)

    def get_job_page_inventory(self, job_id: str, *, project_id: str | None = None) -> JobPageInventory:
        """List stored one-based page image numbers for an extraction job."""
        if project_id is not None and not project_id.strip():
            raise ValueError("project ID must not be blank")
        payload = self._request_json(
            "GET",
            f"/v1/jobs/{_q(job_id)}/pages",
            params=_query_params(project_id=project_id),
            omit_project_header=project_id is not None,
        )
        return JobPageInventory.from_dict(_expect_object(payload, "job page inventory"))

    def get_job_page(self, job_id: str, page_number: int, *, project_id: str | None = None) -> bytes:
        """Fetch a rendered page image (``GET /v1/jobs/{id}/pages/{n}``, ``image/png`` bytes)."""
        return self._request_bytes(
            "GET",
            f"/v1/jobs/{_q(job_id)}/pages/{_q(page_number)}",
            project_id=project_id,
            omit_project_header=project_id is not None,
        )

    def get_classification_capabilities(
        self, *, session_token: str, project_id: str | None = None
    ) -> ClassificationCapabilities:
        """List Pro classification providers for the project selected by a signed session."""
        _check_session_token(session_token, required=True)
        self._require_known_pro_tier("get_classification_capabilities")
        if project_id is not None and not project_id.strip():
            raise ValueError("project ID must not be blank")
        payload = self._request_json(
            "GET",
            f"{_ENRICH_PATH}/classification-capabilities",
            token=session_token,
            params=_query_params(project_id=project_id),
            omit_project_header=True,
        )
        return ClassificationCapabilities.from_dict(_expect_object(payload, "classification capabilities"))

    def get_captioning_capabilities(
        self, *, session_token: str, project_id: str | None = None
    ) -> ClassificationCapabilities:
        """List Pro captioning providers for the project selected by a signed session."""
        _check_session_token(session_token, required=True)
        self._require_known_pro_tier("get_captioning_capabilities")
        if project_id is not None and not project_id.strip():
            raise ValueError("project ID must not be blank")
        payload = self._request_json(
            "GET",
            f"{_ENRICH_PATH}/captioning-capabilities",
            token=session_token,
            params=_query_params(project_id=project_id),
            omit_project_header=True,
        )
        return ClassificationCapabilities.from_dict(_expect_object(payload, "captioning capabilities"))

    def get_text_redaction_capabilities(
        self, *, session_token: str, project_id: str | None = None
    ) -> TextRedactionCapabilities:
        """Check standalone text redaction with a signed Pro or Enterprise session."""
        _check_session_token(session_token, required=True)
        payload = self._request_json(
            "GET", _REDACTION_PATH, token=session_token, extra_headers=_project_selection_header(project_id)
        )
        return TextRedactionCapabilities.from_dict(_expect_object(payload, "text redaction capabilities"))

    def redact_text(
        self,
        body: RedactTextRequest | Mapping[str, Any],
        *,
        session_token: str | None = None,
        project_id: str | None = None,
    ) -> RedactTextResponse:
        """Redact text on Pro or Enterprise with the configured API key or a signed session."""
        _check_session_token(session_token)
        headers = _project_selection_header(project_id)
        if session_token is not None:
            headers["X-Xberg-Redaction-Mode"] = "signed-session"
        payload = self._request_json(
            "POST",
            _REDACTION_PATH,
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=headers,
        )
        return RedactTextResponse.from_dict(_expect_object(payload, "redacted text"))

    def submit_enrich(
        self, body: EnrichTextRequest | Mapping[str, Any], *, project_id: str | None = None
    ) -> EnrichJobSubmitted:
        """Submit text for enrichment (``POST /v1/enrich``, 202 Accepted)."""
        payload = self._request_json("POST", _ENRICH_PATH, json_body=_coerce_body(body), project_id=project_id)
        return EnrichJobSubmitted.from_dict(_expect_object(payload, "enrich submission"))

    def get_enrich_status(self, job_id: str, *, project_id: str | None = None) -> EnrichJobStatus:
        """Poll an enrichment job (``GET /v1/enrich/{job_id}``)."""
        return _parse_enrich_status(self._request_json("GET", f"{_ENRICH_PATH}/{_q(job_id)}", project_id=project_id))

    def stream_crawl_events(
        self, crawl_job_id: str, *, project_id: str | None = None
    ) -> Generator[CrawlEvent, None, None]:
        """Stream a crawl job's events (``GET /v1/crawl-jobs/{id}/events``).

        Yields the ``kind``-discriminated :data:`CrawlEvent` variants as the
        server publishes them, and returns when the server closes the stream
        (which it does once it has sent the ``complete`` event).

        This is a generator: nothing is requested until iteration begins, and
        the response body is closed when iteration ends, whether that is
        exhaustion, ``break``, or an exception. Closing the generator explicitly
        (or letting it fall out of scope) is enough to hang up on the server.

        >>> for event in client.stream_crawl_events(job_id):  # doctest: +SKIP
        ...     if event.kind == "page":
        ...         print(event.url, event.status_code)
        ...     elif event.kind == "complete":
        ...         break
        """
        decoder = _SSEDecoder()
        with self._request_stream(
            "GET", f"/v1/crawl-jobs/{_q(crawl_job_id)}/events", accept=_SSE_ACCEPT, project_id=project_id
        ) as response:
            for chunk in response.iter_bytes():
                for payload in decoder.feed_bytes(chunk):
                    yield _parse_crawl_event(payload)

    # -- Enterprise health -------------------------------------------------

    def enterprise_healthz(self) -> EnterpriseHealth:
        """Enterprise only: liveness and feature availability (``GET /healthz``), decoded leniently."""
        self._require_tier("enterprise", "enterprise_healthz")
        return _parse_enterprise_health(self._request_json("GET", "/healthz"))

    # -- Pro-only surface --------------------------------------------------

    def pro_healthz(self) -> ProHealthResponse:
        """Pro liveness and coarse license/capability state (``GET /healthz``), rather than dependency readiness."""
        self._require_tier("pro", "pro_healthz")
        payload = self._request_json("GET", "/healthz")
        return _parse_pro_health(payload)

    def auth_config(self) -> Any:
        """Pro only: fetch the instance's accepted auth methods (unauthenticated ``GET /auth/config``)."""
        self._require_tier("pro", "auth_config")
        return self._request_json("GET", "/auth/config")

    def login(self, body: Mapping[str, Any]) -> Any:
        """Pro only: exchange a verified OIDC ID token for a Pro session JWT (``POST /auth/login``)."""
        self._require_tier("pro", "login")
        return self._request_json("POST", "/auth/login", json_body=body)

    def get_rag_config(self, project_id: str) -> Any:
        """Pro only: fetch a project's RAG config (``GET /v1/projects/{project_id}/rag-config``)."""
        self._require_tier("pro", "get_rag_config")
        return self._request_json("GET", f"/v1/projects/{_q(project_id)}/rag-config")

    def set_rag_config(self, project_id: str, body: Mapping[str, Any]) -> Any:
        """Pro only: update a project's RAG config (``PUT /v1/projects/{project_id}/rag-config``)."""
        self._require_tier("pro", "set_rag_config")
        return self._request_json("PUT", f"/v1/projects/{_q(project_id)}/rag-config", json_body=body)

    def get_license_info(self) -> LicenseInfoResponse:
        """Pro only: report the instance's license state and entitlements (``GET /v1/license``)."""
        self._require_tier("pro", "get_license_info")
        return LicenseInfoResponse.from_dict(_expect_object(self._request_json("GET", "/v1/license"), "license"))

    def put_local_upload(self, project_id: str, token: str, content: bytes) -> None:
        """Pro only: write document bytes against a presigned capability (``PUT /v1/uploads/local/{project_id}/{token}``, 204).

        ``token`` is the one-use, expiring capability :meth:`presign_upload` issued
        for this object; the accepted size is the limit recorded when it was minted.
        The upload is sent once: only a failure to connect or a 429 is retried.
        """
        self._require_tier("pro", "put_local_upload")
        self._request_json(
            "PUT",
            f"/v1/uploads/local/{_q(project_id)}/{_q(token)}",
            content=content,
        )

    # -- Pro-only control plane (projects, API keys, integrations) ---------

    def list_projects(self, *, limit: int | None = None, offset: int | None = None) -> ListProjectsResponse:
        """Pro only: list the caller's projects (``GET /v1/projects``, paginated)."""
        self._require_tier("pro", "list_projects")
        payload = self._request_json("GET", "/v1/projects", params=_pagination(limit, offset))
        return ListProjectsResponse.from_dict(_expect_object(payload, "project list"))

    def create_project(self, body: CreateProjectRequest | Mapping[str, Any]) -> ProjectResponse:
        """Pro only: create a project (``POST /v1/projects``)."""
        self._require_tier("pro", "create_project")
        payload = self._request_json("POST", "/v1/projects", json_body=_coerce_body(body))
        return ProjectResponse.from_dict(_expect_object(payload, "project"))

    def pro_invite_user(
        self, project_id: str, body: ProCreateInvitationRequest | Mapping[str, Any], *, session_token: str
    ) -> ProCreateInvitationResponse:
        """Pro Standard: invite a verified email with a signed human session. Deliver the returned token privately."""
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_invite_user")
        payload = self._request_json(
            "POST",
            f"/v1/projects/{_q(project_id)}/invitations",
            json_body=_coerce_body(body),
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )
        return ProCreateInvitationResponse.from_dict(_expect_object(payload, "project invitation"))

    def pro_revoke_invitation(self, project_id: str, invitation_id: str, *, session_token: str) -> None:
        """Pro Standard: revoke a pending project invitation with a signed human session."""
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_revoke_invitation")
        self._request_json(
            "DELETE",
            f"/v1/projects/{_q(project_id)}/invitations/{_q(invitation_id)}",
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )

    def pro_accept_invitation(
        self,
        body: ProAcceptInvitationRequest | Mapping[str, Any],
        *,
        session_token: str,
        project_id: str | None = None,
    ) -> ProMemberResponse:
        """Pro Standard: accept an invitation with the recipient's verified human session.

        Omit ``project_id`` to let the invitation select its project, even when the recipient has no membership yet.
        """
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_accept_invitation")
        payload = self._request_json(
            "POST",
            _PRO_ACCEPT_INVITATION_PATH,
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            omit_project_header=project_id is None,
            one_time_write=True,
        )
        return ProMemberResponse.from_dict(_expect_object(payload, "project membership"))

    def pro_list_members(
        self, project_id: str, *, session_token: str, limit: int | None = None, offset: int | None = None
    ) -> ProListMembersResponse:
        """Pro Standard: list a project's members with a signed human session (paginated)."""
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_list_members")
        payload = self._request_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/members",
            params=_pagination(limit, offset),
            token=session_token,
            omit_project_header=True,
        )
        return ProListMembersResponse.from_dict(_expect_object(payload, "project member list"))

    def pro_remove_member(self, project_id: str, membership_id: str, *, session_token: str) -> None:
        """Pro Standard: remove an ordinary teammate's exact membership (not user) ID with a signed owner session.

        A teammate who still owns a room raises :class:`ConflictError` (409); transfer the rooms first.
        """
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_remove_member")
        self._request_json(
            "DELETE",
            f"/v1/projects/{_q(project_id)}/members/{_q(membership_id)}",
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )

    def pro_list_project_roles(
        self, project_id: str, *, session_token: str, limit: int | None = None, offset: int | None = None
    ) -> ProListProjectRolesResponse:
        """Pro Standard: list a project's custom roles with a signed owner session (paginated)."""
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_list_project_roles")
        payload = self._request_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/roles",
            params=_pagination(limit, offset),
            token=session_token,
            omit_project_header=True,
        )
        return ProListProjectRolesResponse.from_dict(_expect_object(payload, "project role list"))

    def pro_create_project_role(
        self, project_id: str, body: ProCreateProjectRoleRequest | Mapping[str, Any], *, session_token: str
    ) -> ProProjectRoleResponse:
        """Pro Standard: create a custom role with a signed owner session. It may grant only ``data_room.read``.

        A role name already in use raises :class:`ConflictError` (409).
        """
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_create_project_role")
        payload = self._request_json(
            "POST",
            f"/v1/projects/{_q(project_id)}/roles",
            json_body=_coerce_body(body),
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )
        return ProProjectRoleResponse.from_dict(_expect_object(payload, "project role"))

    def pro_create_role_bound_api_key(
        self, project_id: str, body: ProCreateRoleBoundApiKeyRequest | Mapping[str, Any], *, session_token: str
    ) -> CreateApiKeyResponse:
        """Pro Standard: mint an API key limited to a custom role with a signed owner session.

        Pro requires an explicit ``read`` scope. The plaintext ``key`` is returned exactly once, in this response.
        """
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_create_role_bound_api_key")
        payload = self._request_json(
            "POST",
            f"/v1/projects/{_q(project_id)}/api-keys/role-bound",
            json_body=_coerce_body(body),
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )
        return CreateApiKeyResponse.from_dict(_expect_object(payload, "role-bound API key"))

    def pro_list_invitations(
        self, project_id: str, *, session_token: str, limit: int | None = None, offset: int | None = None
    ) -> ProListInvitationsResponse:
        """Pro Standard: list a project's pending invitations, without their tokens, with a signed human session."""
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_list_invitations")
        payload = self._request_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/invitations",
            params=_pagination(limit, offset),
            token=session_token,
            omit_project_header=True,
        )
        return ProListInvitationsResponse.from_dict(_expect_object(payload, "project invitation list"))

    def pro_get_invitation_capabilities(
        self, project_id: str, *, session_token: str
    ) -> ProjectInvitationCapabilitiesResponse:
        """Pro Standard: check whether the signed-in account can invite project teammates, and with which roles."""
        _check_session_token(session_token, required=True)
        self._require_tier("pro", "pro_get_invitation_capabilities")
        payload = self._request_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/invitations/capabilities",
            token=session_token,
            omit_project_header=True,
        )
        return ProjectInvitationCapabilitiesResponse.from_dict(_expect_object(payload, "invitation capabilities"))

    def pro_get_project(self, project_id: str) -> ProjectResponse:
        """Pro only: read a live project visible to the caller."""
        self._require_tier("pro", "pro_get_project")
        payload = self._request_json("GET", f"/v1/projects/{_q(project_id)}")
        return ProjectResponse.from_dict(_expect_object(payload, "project"))

    def pro_update_project(self, project_id: str, body: ProUpdateProjectRequest | Mapping[str, Any]) -> ProjectResponse:
        """Pro only: rename a project."""
        self._require_tier("pro", "pro_update_project")
        payload = self._request_json("PATCH", f"/v1/projects/{_q(project_id)}", json_body=_coerce_body(body))
        return ProjectResponse.from_dict(_expect_object(payload, "project"))

    def pro_delete_project(self, project_id: str) -> None:
        """Pro only: soft-delete a project and revoke its API keys."""
        self._require_tier("pro", "pro_delete_project")
        self._request_json("DELETE", f"/v1/projects/{_q(project_id)}")

    def get_project_extraction_config(self, project_id: str) -> ProjectExtractionConfigResponse:
        """Enterprise only: read the project's stored extraction defaults."""
        self._require_tier("enterprise", "get_project_extraction_config")
        payload = self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/extraction-config", extra_headers={"X-Project-ID": project_id}
        )
        return ProjectExtractionConfigResponse.from_dict(_expect_object(payload, "project extraction config"))

    def set_project_extraction_config(
        self, project_id: str, body: ExtractionConfig | Mapping[str, Any]
    ) -> ProjectExtractionConfigResponse:
        """Enterprise only: replace the project's stored extraction defaults."""
        self._require_tier("enterprise", "set_project_extraction_config")
        payload = self._request_json(
            "PUT",
            f"/v1/projects/{_q(project_id)}/extraction-config",
            extra_headers={"X-Project-ID": project_id},
            json_body=_coerce_body(body),
        )
        return ProjectExtractionConfigResponse.from_dict(_expect_object(payload, "project extraction config"))

    def clear_project_extraction_config(self, project_id: str) -> None:
        """Enterprise only: clear the project's stored extraction defaults."""
        self._require_tier("enterprise", "clear_project_extraction_config")
        self._request_json(
            "DELETE", f"/v1/projects/{_q(project_id)}/extraction-config", extra_headers={"X-Project-ID": project_id}
        )

    def list_api_keys(
        self,
        project_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListApiKeysResponse:
        """Pro only: list a project's API keys (``GET /v1/projects/{project_id}/api-keys``)."""
        self._require_tier("pro", "list_api_keys")
        payload = self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/api-keys", params=_pagination(limit, offset)
        )
        return ListApiKeysResponse.from_dict(_expect_object(payload, "API key list"))

    def create_api_key(
        self,
        project_id: str,
        body: CreateApiKeyRequest | Mapping[str, Any],
    ) -> CreateApiKeyResponse:
        """Pro only: mint a project API key (``POST /v1/projects/{project_id}/api-keys``).

        The plaintext ``key`` is returned exactly once, in this response.
        """
        self._require_tier("pro", "create_api_key")
        payload = self._request_json("POST", f"/v1/projects/{_q(project_id)}/api-keys", json_body=_coerce_body(body))
        return CreateApiKeyResponse.from_dict(_expect_object(payload, "API key"))

    def revoke_api_key(self, project_id: str, key_id: str) -> None:
        """Pro only: revoke an API key (``DELETE /v1/projects/{project_id}/api-keys/{key_id}``)."""
        self._require_tier("pro", "revoke_api_key")
        self._request_json("DELETE", f"/v1/projects/{_q(project_id)}/api-keys/{_q(key_id)}")

    def list_integrations(
        self,
        project_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListIntegrationsResponse:
        """Pro only: list a project's integrations (``GET /v1/projects/{project_id}/integrations``)."""
        self._require_tier("pro", "list_integrations")
        payload = self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations", params=_pagination(limit, offset)
        )
        return ListIntegrationsResponse.from_dict(_expect_object(payload, "integration list"))

    def create_integration(
        self,
        project_id: str,
        body: CreateIntegrationRequest | Mapping[str, Any],
    ) -> IntegrationResponse:
        """Pro only: create an integration (``POST /v1/projects/{project_id}/integrations``)."""
        self._require_tier("pro", "create_integration")
        payload = self._request_json(
            "POST", f"/v1/projects/{_q(project_id)}/integrations", json_body=_coerce_body(body)
        )
        return IntegrationResponse.from_dict(_expect_object(payload, "integration"))

    def get_integration(self, project_id: str, integration_id: str) -> IntegrationResponse:
        """Pro only: fetch one integration (``GET .../integrations/{integration_id}``)."""
        self._require_tier("pro", "get_integration")
        payload = self._request_json("GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}")
        return IntegrationResponse.from_dict(_expect_object(payload, "integration"))

    def get_integration_sync(self, project_id: str, integration_id: str) -> IntegrationSyncResponse:
        """Pro only: read durable synchronization state for an integration."""
        self._require_tier("pro", "get_integration_sync")
        payload = self._request_json("GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync")
        return IntegrationSyncResponse.from_dict(_expect_object(payload, "integration synchronization"))

    def set_integration_sync(
        self, project_id: str, integration_id: str, body: SetIntegrationSyncRequest | Mapping[str, Any]
    ) -> None:
        """Pro only: enable or disable durable synchronization for an integration."""
        self._require_tier("pro", "set_integration_sync")
        self._request_json(
            "PUT", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync", json_body=_coerce_body(body)
        )

    def bind_integration_rag_target(
        self, project_id: str, integration_id: str, body: BindIntegrationRagTargetRequest | Mapping[str, Any]
    ) -> None:
        """Pro only: permanently bind an S3 integration to a managed RAG collection."""
        self._require_tier("pro", "bind_integration_rag_target")
        self._request_json(
            "PUT",
            f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync/rag-target",
            json_body=_coerce_body(body),
        )

    def delete_integration(self, project_id: str, integration_id: str) -> None:
        """Pro only: delete an integration (``DELETE .../integrations/{integration_id}``)."""
        self._require_tier("pro", "delete_integration")
        self._request_json("DELETE", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}")

    def connect_integration(self, project_id: str, integration_id: str) -> BeginOAuthResponse:
        """Pro only: begin the OAuth connect flow (``POST .../integrations/{integration_id}/connect``).

        Returns the provider ``authorize_url`` the end user must visit.
        """
        self._require_tier("pro", "connect_integration")
        payload = self._request_json("POST", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/connect")
        return BeginOAuthResponse.from_dict(_expect_object(payload, "OAuth connect"))

    def disconnect_integration(self, project_id: str, integration_id: str) -> None:
        """Pro only: drop an integration's stored credentials (``POST .../disconnect``)."""
        self._require_tier("pro", "disconnect_integration")
        self._request_json("POST", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/disconnect")

    def list_integration_documents(
        self,
        project_id: str,
        integration_id: str,
        *,
        mime_types: str | None = None,
        folder_id: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListDocumentsResponse:
        """Pro only: list documents visible through an integration (``GET .../documents``)."""
        self._require_tier("pro", "list_integration_documents")
        params = _query_params(mime_types=mime_types, folder_id=folder_id, limit=limit, offset=offset)
        payload = self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/documents", params=params
        )
        return ListDocumentsResponse.from_dict(_expect_object(payload, "integration document list"))

    def fetch_integration_document(self, project_id: str, integration_id: str, document_id: str) -> bytes:
        """Pro only: download one document through an integration (``GET .../documents/{document_id}``)."""
        self._require_tier("pro", "fetch_integration_document")
        return self._request_bytes(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/documents/{_q(document_id)}"
        )

    # -- Enterprise-only surface ------------------------------------------

    def _request_control(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        known_tier = self._target or self._probed_tier
        if known_tier is not None:
            self._require_tier_or_raise(known_tier, "enterprise", "backend operation")
        return self._request(method, path, control_plane=True, **kwargs)

    def _request_control_json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = self._request_control(method, path, **kwargs)
        raise_for_status(response)
        return _backend_json(response)

    def _request_control_bytes(self, method: str, path: str, **kwargs: Any) -> bytes:
        response = self._request_control(method, path, **kwargs)
        raise_for_status(response)
        return response.content

    def _request_control_none(self, method: str, path: str, **kwargs: Any) -> None:
        response = self._request_control(method, path, **kwargs)
        raise_for_status(response)

    def _request_control_redirect(self, method: str, path: str, **kwargs: Any) -> str:
        response = self._request_control(method, path, **kwargs)
        if response.status_code != 303 or not response.headers.get("Location"):
            raise_for_status(response)
            raise XbergError("OAuth callback did not return a redirect location", status_code=response.status_code)
        return response.headers["Location"]

    def delete_account(self) -> None:
        """Enterprise backend: Delete the authenticated user's account and all associated data (``DELETE /auth/account``)."""
        self._request_control_none("DELETE", "/auth/account")

    def get_auth_config(self) -> BackendAuthConfigResponse:
        """Enterprise backend: `GET /auth/config`: which auth methods this instance accepts. (``GET /auth/config``)."""
        payload = self._request_control_json("GET", "/auth/config", public=True)
        return BackendAuthConfigResponse.from_dict(_expect_object(payload, "get_auth_config"))

    def rebind_session_project(
        self, body: BackendRebindProjectRequest | Mapping[str, Any], *, session_token: str
    ) -> BackendRebindProjectResponse:
        """Exchange an original Enterprise session for one with a new default project and the same expiry."""
        _check_session_token(session_token, required=True)
        payload = self._request_control_json(
            "POST", "/auth/session/project", json_body=_coerce_body(body), token=session_token, omit_project_header=True
        )
        return BackendRebindProjectResponse.from_dict(_expect_object(payload, "replacement session"))

    def get_user_profile(self) -> BackendUserProfileResponse:
        """Enterprise backend: Get the authenticated user's durable profile (``GET /auth/profile``)."""
        payload = self._request_control_json("GET", "/auth/profile")
        return BackendUserProfileResponse.from_dict(_expect_object(payload, "get_user_profile"))

    def update_user_profile(
        self, body: BackendUpdateUserProfileRequest | Mapping[str, Any]
    ) -> BackendUserProfileResponse:
        """Enterprise backend: Update the authenticated user's display name (``PATCH /auth/profile``)."""
        payload = self._request_control_json("PATCH", "/auth/profile", json_body=_coerce_body(body))
        return BackendUserProfileResponse.from_dict(_expect_object(payload, "update_user_profile"))

    def backend_login(self, body: BackendLoginRequest | Mapping[str, Any]) -> BackendLoginResponse:
        """Enterprise backend: Authenticate with an OIDC ID token and receive a backend JWT (``POST /auth/login``)."""
        payload = self._request_control_json("POST", "/auth/login", json_body=_coerce_body(body), public=True)
        return BackendLoginResponse.from_dict(_expect_object(payload, "login"))

    def healthz(self) -> BackendHealthResponse:
        """Enterprise backend: Liveness probe - returns 200 if the process is running (``GET /healthz``)."""
        payload = self._request_control_json("GET", "/healthz", public=True)
        return BackendHealthResponse.from_dict(_expect_object(payload, "healthz"))

    def readyz(self) -> BackendReadinessResponse:
        """Enterprise backend: Readiness probe - returns 200 if the service can handle traffic (``GET /readyz``)."""
        payload = self._request_control_json("GET", "/readyz", public=True)
        return BackendReadinessResponse.from_dict(_expect_object(payload, "readyz"))

    def accept_invitation(self, body: BackendAcceptInvitationRequest | Mapping[str, Any]) -> BackendMemberResponse:
        """Enterprise backend: Accept an invitation using a token (``POST /v1/invitations/accept``)."""
        payload = self._request_control_json("POST", "/v1/invitations/accept", json_body=_coerce_body(body))
        return BackendMemberResponse.from_dict(_expect_object(payload, "accept_invitation"))

    def oauth_callback(self, *, code: str, state: str) -> str:
        """Enterprise backend: OAuth callback handler (``GET /v1/oauth/callback``)."""
        return self._request_control_redirect(
            "GET", "/v1/oauth/callback", params=_query_params(code=code, state=state), public=True
        )

    def backend_list_projects(
        self, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListProjectsResponse:
        """Enterprise backend: List all projects for the authenticated user (``GET /v1/projects``)."""
        payload = self._request_control_json("GET", "/v1/projects", params=_query_params(limit=limit, offset=offset))
        return BackendListProjectsResponse.from_dict(_expect_object(payload, "list_projects"))

    def backend_create_project(self, body: BackendCreateProjectRequest | Mapping[str, Any]) -> BackendProjectResponse:
        """Enterprise backend: Create a new project (``POST /v1/projects``)."""
        payload = self._request_control_json("POST", "/v1/projects", json_body=_coerce_body(body))
        return BackendProjectResponse.from_dict(_expect_object(payload, "create_project"))

    def get_project(self, project_id: str) -> BackendProjectResponse:
        """Enterprise backend: Get project details by ID (``GET /v1/projects/{id}``)."""
        payload = self._request_control_json("GET", f"/v1/projects/{_q(project_id)}")
        return BackendProjectResponse.from_dict(_expect_object(payload, "get_project"))

    def delete_project(self, project_id: str, *, erase: bool | None = None) -> None:
        """Enterprise backend: Delete a project (``DELETE /v1/projects/{id}``)."""
        self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}", params=_query_params(erase=erase))

    def update_project(
        self, project_id: str, body: BackendUpdateProjectRequest | Mapping[str, Any]
    ) -> BackendProjectResponse:
        """Enterprise backend: Update project details (``PATCH /v1/projects/{id}``)."""
        payload = self._request_control_json("PATCH", f"/v1/projects/{_q(project_id)}", json_body=_coerce_body(body))
        return BackendProjectResponse.from_dict(_expect_object(payload, "update_project"))

    def get_analytics(self, project_id: str, *, start_date: str, end_date: str) -> BackendAnalyticsResponse:
        """Enterprise backend: Get analytics data for a project within a date range (``GET /v1/projects/{id}/analytics``)."""
        payload = self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/analytics",
            params=_query_params(start_date=start_date, end_date=end_date),
        )
        return BackendAnalyticsResponse.from_dict(_expect_object(payload, "get_analytics"))

    def backend_list_api_keys(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListApiKeysResponse:
        """Enterprise backend: List all API keys for a project (``GET /v1/projects/{id}/api-keys``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/api-keys", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListApiKeysResponse.from_dict(_expect_object(payload, "list_api_keys"))

    def backend_create_api_key(
        self, project_id: str, body: BackendCreateApiKeyRequest | Mapping[str, Any]
    ) -> BackendCreateApiKeyResponse:
        """Enterprise backend: Create a new API key for a project (``POST /v1/projects/{id}/api-keys``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/api-keys", json_body=_coerce_body(body)
        )
        return BackendCreateApiKeyResponse.from_dict(_expect_object(payload, "create_api_key"))

    def backend_create_role_bound_api_key(
        self, project_id: str, body: CreateRoleBoundApiKeyRequest | Mapping[str, Any]
    ) -> BackendCreateApiKeyResponse:
        """Enterprise backend: create an API key scoped to a project role."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/api-keys/role-bound", json_body=_coerce_body(body)
        )
        return BackendCreateApiKeyResponse.from_dict(_expect_object(payload, "role-bound API key"))

    def backend_revoke_api_key(self, project_id: str, key_id: str) -> None:
        """Enterprise backend: Revoke an API key (``DELETE /v1/projects/{id}/api-keys/{key_id}``)."""
        self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/api-keys/{_q(key_id)}")

    def regenerate_api_key(self, project_id: str, key_id: str) -> BackendCreateApiKeyResponse:
        """Enterprise backend: Regenerate an API key (``POST /v1/projects/{id}/api-keys/{key_id}/regenerate``)."""
        payload = self._request_control_json("POST", f"/v1/projects/{_q(project_id)}/api-keys/{_q(key_id)}/regenerate")
        return BackendCreateApiKeyResponse.from_dict(_expect_object(payload, "regenerate_api_key"))

    def list_project_audit(
        self, project_id: str, *, action: str | None = None, limit: int | None = None, offset: int | None = None
    ) -> BackendListAuditEntriesResponse:
        """Enterprise backend: List a project's audit events, most recent first. (``GET /v1/projects/{id}/audit``)."""
        payload = self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/audit",
            params=_query_params(action=action, limit=limit, offset=offset),
        )
        return BackendListAuditEntriesResponse.from_dict(_expect_object(payload, "list_project_audit"))

    def backend_list_integrations(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListIntegrationsResponse:
        """Enterprise backend: List all integrations for a project (``GET /v1/projects/{id}/integrations``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListIntegrationsResponse.from_dict(_expect_object(payload, "list_integrations"))

    def backend_create_integration(
        self, project_id: str, body: BackendCreateIntegrationRequest | Mapping[str, Any]
    ) -> BackendIntegrationResponse:
        """Enterprise backend: Create a new integration (``POST /v1/projects/{id}/integrations``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/integrations", json_body=_coerce_body(body)
        )
        return BackendIntegrationResponse.from_dict(_expect_object(payload, "create_integration"))

    def backend_get_integration(self, project_id: str, integration_id: str) -> BackendIntegrationResponse:
        """Enterprise backend: Get a specific integration (``GET /v1/projects/{id}/integrations/{iid}``)."""
        payload = self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}")
        return BackendIntegrationResponse.from_dict(_expect_object(payload, "get_integration"))

    def backend_delete_integration(self, project_id: str, integration_id: str) -> None:
        """Enterprise backend: Delete an integration (``DELETE /v1/projects/{id}/integrations/{iid}``)."""
        self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}")

    def oauth_connect(self, project_id: str, integration_id: str) -> BackendBeginConnectResponse:
        """Enterprise backend: Begin an OAuth authorization flow for an integration (owner-gated). (``POST /v1/projects/{id}/integrations/{iid}/connect``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/connect"
        )
        return BackendBeginConnectResponse.from_dict(_expect_object(payload, "oauth_connect"))

    def backend_disconnect_integration(self, project_id: str, integration_id: str) -> None:
        """Enterprise backend: Disconnect an integration (revoke OAuth connection) (``POST /v1/projects/{id}/integrations/{iid}/disconnect``)."""
        self._request_control_none(
            "POST", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/disconnect"
        )

    def backend_list_integration_documents(
        self,
        project_id: str,
        integration_id: str,
        *,
        mime_types: str | None = None,
        folder_id: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> BackendListDocumentsResponse:
        """Enterprise backend: List documents in a connected integration (``GET /v1/projects/{id}/integrations/{iid}/documents``)."""
        payload = self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/documents",
            params=_query_params(mime_types=mime_types, folder_id=folder_id, limit=limit, offset=offset),
        )
        return BackendListDocumentsResponse.from_dict(_expect_object(payload, "list_integration_documents"))

    def backend_fetch_integration_document(self, project_id: str, integration_id: str, document_id: str) -> bytes:
        """Enterprise backend: Fetch a single document from a connected integration (``GET /v1/projects/{id}/integrations/{iid}/documents/{doc_id}``)."""
        return self._request_control_bytes(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/documents/{_q(document_id)}"
        )

    def backend_get_integration_sync(self, project_id: str, integration_id: str) -> BackendIntegrationSyncResponse:
        """Enterprise backend: Report the durable synchronization state for one source integration (``GET /v1/projects/{id}/integrations/{iid}/sync``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync"
        )
        return BackendIntegrationSyncResponse.from_dict(_expect_object(payload, "get_integration_sync"))

    def backend_set_integration_sync(
        self, project_id: str, integration_id: str, body: BackendSetIntegrationSyncRequest | Mapping[str, Any]
    ) -> None:
        """Enterprise backend: Enable or disable durable synchronization for one source integration (``PUT /v1/projects/{id}/integrations/{iid}/sync``)."""
        self._request_control_none(
            "PUT", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync", json_body=_coerce_body(body)
        )

    def list_invitations(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListInvitationsResponse:
        """Enterprise backend: List pending invitations for a project (``GET /v1/projects/{id}/invitations``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/invitations", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListInvitationsResponse.from_dict(_expect_object(payload, "list_invitations"))

    def invite_user(
        self, project_id: str, body: BackendCreateInvitationRequest | Mapping[str, Any]
    ) -> BackendCreateInvitationResponse:
        """Enterprise backend: Create a project invitation (sends token for email delivery by frontend) (``POST /v1/projects/{id}/invitations``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/invitations", json_body=_coerce_body(body)
        )
        return BackendCreateInvitationResponse.from_dict(_expect_object(payload, "invite_user"))

    def revoke_invitation(self, project_id: str, invitation_id: str) -> None:
        """Enterprise backend: Revoke a pending invitation (``DELETE /v1/projects/{id}/invitations/{inv_id}``)."""
        self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/invitations/{_q(invitation_id)}")

    def leave_project(self, project_id: str) -> None:
        """Enterprise backend: Self-service: caller leaves a project they belong to (``POST /v1/projects/{id}/leave``)."""
        self._request_control_none("POST", f"/v1/projects/{_q(project_id)}/leave")

    def list_members(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListMembersResponse:
        """Enterprise backend: List all members of a project (``GET /v1/projects/{id}/members``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/members", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListMembersResponse.from_dict(_expect_object(payload, "list_members"))

    def remove_member(self, project_id: str, user_id: str) -> None:
        """Enterprise backend: Remove a member from a project (``DELETE /v1/projects/{id}/members/{user_id}``)."""
        self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/members/{_q(user_id)}")

    def update_member_role(
        self, project_id: str, user_id: str, body: BackendUpdateMemberRoleRequest | Mapping[str, Any]
    ) -> BackendMemberResponse:
        """Enterprise backend: Update a member's role in a project (``PATCH /v1/projects/{id}/members/{user_id}``)."""
        payload = self._request_control_json(
            "PATCH", f"/v1/projects/{_q(project_id)}/members/{_q(user_id)}", json_body=_coerce_body(body)
        )
        return BackendMemberResponse.from_dict(_expect_object(payload, "update_member_role"))

    def assign_project_role(
        self, project_id: str, user_id: str, body: BackendAssignProjectRoleRequest | Mapping[str, Any]
    ) -> None:
        """Enterprise backend: Replace the additive custom roles for an existing MEMBER project membership (``PATCH /v1/projects/{id}/members/{user_id}/custom-role``)."""
        self._request_control_none(
            "PATCH", f"/v1/projects/{_q(project_id)}/members/{_q(user_id)}/custom-role", json_body=_coerce_body(body)
        )

    def backend_get_rag_config(self, project_id: str) -> BackendRagConfigResponse:
        """Enterprise backend: Read a project's RAG configuration. (``GET /v1/projects/{id}/rag-config``)."""
        payload = self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/rag-config")
        return BackendRagConfigResponse.from_dict(_expect_object(payload, "get_rag_config"))

    def backend_set_rag_config(
        self, project_id: str, body: BackendSetRagConfigRequest | Mapping[str, Any]
    ) -> BackendRagConfigResponse:
        """Enterprise backend: Set a project's RAG configuration. (``PUT /v1/projects/{id}/rag-config``)."""
        payload = self._request_control_json(
            "PUT", f"/v1/projects/{_q(project_id)}/rag-config", json_body=_coerce_body(body)
        )
        return BackendRagConfigResponse.from_dict(_expect_object(payload, "set_rag_config"))

    def list_project_roles(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListProjectRolesResponse:
        """Enterprise backend: List the custom authorization roles configured for a project (``GET /v1/projects/{id}/roles``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/roles", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListProjectRolesResponse.from_dict(_expect_object(payload, "list_project_roles"))

    def create_project_role(
        self, project_id: str, body: BackendCreateProjectRoleRequest | Mapping[str, Any]
    ) -> BackendProjectRoleResponse:
        """Enterprise backend: Create a custom project role with an explicit set of permissions (``POST /v1/projects/{id}/roles``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/roles", json_body=_coerce_body(body)
        )
        return BackendProjectRoleResponse.from_dict(_expect_object(payload, "create_project_role"))

    def get_project_role(self, project_id: str, role_id: str) -> BackendProjectRoleResponse:
        """Enterprise backend: Retrieve one custom project role and its exact permission set (``GET /v1/projects/{id}/roles/{role_id}``)."""
        payload = self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/roles/{_q(role_id)}")
        return BackendProjectRoleResponse.from_dict(_expect_object(payload, "get_project_role"))

    def update_project_role(
        self, project_id: str, role_id: str, body: BackendUpdateProjectRoleRequest | Mapping[str, Any]
    ) -> BackendProjectRoleResponse:
        """Enterprise backend: Replace a custom project role's name, description, and permissions (``PATCH /v1/projects/{id}/roles/{role_id}``)."""
        payload = self._request_control_json(
            "PATCH", f"/v1/projects/{_q(project_id)}/roles/{_q(role_id)}", json_body=_coerce_body(body)
        )
        return BackendProjectRoleResponse.from_dict(_expect_object(payload, "update_project_role"))

    def delete_project_role(self, project_id: str, role_id: str) -> None:
        """Enterprise backend: Delete a custom project role and clear it from members and invitations (``DELETE /v1/projects/{id}/roles/{role_id}``)."""
        self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/roles/{_q(role_id)}")

    def list_saml_domains(self, project_id: str) -> list[BackendSamlDomainResponse]:
        """Enterprise backend: List project SAML discovery domains and their DNS verification state (``GET /v1/projects/{project_id}/saml/domains``)."""
        payload = self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/saml/domains")
        return [
            BackendSamlDomainResponse.from_dict(_expect_object(item, "list_domains"))
            for item in _expect_list(payload, "list_domains")
        ]

    def create_saml_domain(
        self, project_id: str, body: BackendSamlDomainRequest | Mapping[str, Any]
    ) -> BackendSamlDomainResponse:
        """Enterprise backend: Create a project SAML discovery domain with a DNS TXT verification challenge (``POST /v1/projects/{project_id}/saml/domains``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/saml/domains", json_body=_coerce_body(body)
        )
        return BackendSamlDomainResponse.from_dict(_expect_object(payload, "create_domain"))

    def verify_saml_domain(self, project_id: str, domain: str) -> None:
        """Enterprise backend: Check the hosted DNS TXT challenge before enabling domain-based SAML discovery (``POST /v1/projects/{project_id}/saml/domains/{domain}/verify``)."""
        self._request_control_none("POST", f"/v1/projects/{_q(project_id)}/saml/domains/{_q(domain)}/verify")

    def list_saml_providers(self, project_id: str) -> list[BackendSamlProviderResponse]:
        """Enterprise backend: List the SAML identity providers configured for a project (``GET /v1/projects/{project_id}/saml/providers``)."""
        payload = self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/saml/providers")
        return [
            BackendSamlProviderResponse.from_dict(_expect_object(item, "list_providers"))
            for item in _expect_list(payload, "list_providers")
        ]

    def create_saml_provider(
        self, project_id: str, body: BackendSamlProviderRequest | Mapping[str, Any]
    ) -> BackendSamlProviderResponse:
        """Enterprise backend: Create a project SAML identity provider from uploaded metadata XML (``POST /v1/projects/{project_id}/saml/providers``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/saml/providers", json_body=_coerce_body(body)
        )
        return BackendSamlProviderResponse.from_dict(_expect_object(payload, "create_provider"))

    def update_saml_provider(
        self, project_id: str, provider_id: str, body: BackendSamlProviderRequest | Mapping[str, Any]
    ) -> BackendSamlProviderResponse:
        """Enterprise backend: Replace a project SAML provider configuration and its signing metadata (``PUT /v1/projects/{project_id}/saml/providers/{provider_id}``)."""
        payload = self._request_control_json(
            "PUT", f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}", json_body=_coerce_body(body)
        )
        return BackendSamlProviderResponse.from_dict(_expect_object(payload, "update_provider"))

    def update_saml_attribute_mapping(
        self, project_id: str, provider_id: str, body: SamlAttributeMapping | Mapping[str, Any]
    ) -> BackendSamlProviderResponse:
        """Enterprise backend: replace a SAML provider's claim mapping."""
        payload = self._request_control_json(
            "PATCH",
            f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}/attribute-mapping",
            json_body=_coerce_body(body),
        )
        return BackendSamlProviderResponse.from_dict(_expect_object(payload, "SAML provider"))

    def start_saml_connection_test(self, project_id: str, provider_id: str) -> SamlConnectionTestStarted:
        """Enterprise backend: start a SAML connection test without authorizing a login."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}/test"
        )
        return SamlConnectionTestStarted.from_dict(_expect_object(payload, "SAML connection test"))

    def get_saml_connection_test_status(
        self, project_id: str, provider_id: str, test_id: str
    ) -> SamlConnectionTestStatus:
        """Enterprise backend: fetch the status of an unexpired SAML connection test."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}/test/{_q(test_id)}"
        )
        return SamlConnectionTestStatus.from_dict(_expect_object(payload, "SAML connection test status"))

    def delete_saml_provider(self, project_id: str, provider_id: str) -> None:
        """Enterprise backend: Delete a project SAML provider and its dependent domains and identities (``DELETE /v1/projects/{project_id}/saml/providers/{provider_id}``)."""
        self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}")

    def sandbox_extract(self, project_id: str, file: FileInput) -> BackendSandboxExtractResponse:
        """Enterprise backend: Extract a document in the sandbox (first page only) (``POST /v1/projects/{id}/sandbox/extract``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/sandbox/extract", files=_multipart_files([file])
        )
        return BackendSandboxExtractResponse.from_dict(_expect_object(payload, "sandbox_extract"))

    def list_scim_connections(self, project_id: str) -> BackendListScimConnectionsResponse:
        """Enterprise backend: List the project's SCIM provisioning connections without client secrets (``GET /v1/projects/{id}/scim/connections``)."""
        payload = self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/scim/connections")
        return BackendListScimConnectionsResponse.from_dict(_expect_object(payload, "list_scim_connections"))

    def create_scim_connection(
        self, project_id: str, body: BackendCreateScimConnectionRequest | Mapping[str, Any]
    ) -> BackendCreateScimConnectionResponse:
        """Enterprise backend: Create the project's SCIM provisioning connection; the client secret is returned once (``POST /v1/projects/{id}/scim/connections``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/scim/connections", json_body=_coerce_body(body)
        )
        return BackendCreateScimConnectionResponse.from_dict(_expect_object(payload, "create_scim_connection"))

    def list_scim_admin_groups(self, project_id: str, connection_id: str) -> BackendListScimAdminGroupsResponse:
        """Enterprise backend: List provisioned SCIM groups and the project roles mapped to each (``GET /v1/projects/{id}/scim/connections/{connection_id}/groups``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/scim/connections/{_q(connection_id)}/groups"
        )
        return BackendListScimAdminGroupsResponse.from_dict(_expect_object(payload, "list_scim_admin_groups"))

    def replace_scim_group_roles(
        self,
        project_id: str,
        connection_id: str,
        group_id: str,
        body: BackendReplaceScimGroupRolesRequest | Mapping[str, Any],
    ) -> None:
        """Enterprise backend: Replace the complete project-role mapping for one provisioned SCIM group (``PUT /v1/projects/{id}/scim/connections/{connection_id}/groups/{group_id}/roles``)."""
        self._request_control_none(
            "PUT",
            f"/v1/projects/{_q(project_id)}/scim/connections/{_q(connection_id)}/groups/{_q(group_id)}/roles",
            json_body=_coerce_body(body),
        )

    def revoke_scim_connection(self, project_id: str, connection_id: str) -> BackendScimConnectionResponse:
        """Enterprise backend: revoke SCIM credentials and tokens without changing provisioned members."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/scim/connections/{_q(connection_id)}/revoke"
        )
        return BackendScimConnectionResponse.from_dict(_expect_object(payload, "revoked SCIM connection"))

    def rotate_scim_connection_secret(self, project_id: str, connection_id: str) -> BackendCreateScimConnectionResponse:
        """Enterprise backend: Rotate a SCIM connection credential and revoke every token issued before it (``POST /v1/projects/{id}/scim/connections/{connection_id}/rotate``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/scim/connections/{_q(connection_id)}/rotate"
        )
        return BackendCreateScimConnectionResponse.from_dict(_expect_object(payload, "rotate_scim_connection_secret"))

    def get_usage(self, project_id: str, *, start_date: str, end_date: str) -> BackendUsageResponse:
        """Enterprise backend: Get usage statistics for a project within a date range (``GET /v1/projects/{id}/usage``)."""
        payload = self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/usage",
            params=_query_params(start_date=start_date, end_date=end_date),
        )
        return BackendUsageResponse.from_dict(_expect_object(payload, "get_usage"))

    def list_webhooks(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListWebhooksResponse:
        """Enterprise backend: List all webhooks for a project (``GET /v1/projects/{id}/webhooks``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/webhooks", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListWebhooksResponse.from_dict(_expect_object(payload, "list_webhooks"))

    def create_webhook(
        self, project_id: str, body: BackendCreateWebhookRequest | Mapping[str, Any]
    ) -> BackendWebhookResponse:
        """Enterprise backend: Create a new webhook for a project (``POST /v1/projects/{id}/webhooks``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/webhooks", json_body=_coerce_body(body)
        )
        return BackendWebhookResponse.from_dict(_expect_object(payload, "create_webhook"))

    def delete_webhook(self, project_id: str, webhook_id: str) -> None:
        """Enterprise backend: Delete a webhook (``DELETE /v1/projects/{id}/webhooks/{wh_id}``)."""
        self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}")

    def update_webhook(
        self, project_id: str, webhook_id: str, body: BackendUpdateWebhookRequest | Mapping[str, Any]
    ) -> BackendWebhookResponse:
        """Enterprise backend: Update a webhook's configuration (``PATCH /v1/projects/{id}/webhooks/{wh_id}``)."""
        payload = self._request_control_json(
            "PATCH", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}", json_body=_coerce_body(body)
        )
        return BackendWebhookResponse.from_dict(_expect_object(payload, "update_webhook"))

    def list_webhook_deliveries(
        self, project_id: str, webhook_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListWebhookDeliveriesResponse:
        """Enterprise backend: List delivery attempts recorded for a webhook. (``GET /v1/projects/{id}/webhooks/{wh_id}/deliveries``)."""
        payload = self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}/deliveries",
            params=_query_params(limit=limit, offset=offset),
        )
        return BackendListWebhookDeliveriesResponse.from_dict(_expect_object(payload, "list_webhook_deliveries"))

    def get_webhook_delivery(
        self, project_id: str, webhook_id: str, delivery_id: str
    ) -> BackendWebhookDeliveryDetailResponse:
        """Enterprise backend: Fetch bounded payload previews for one retained managed attempt. (``GET /v1/projects/{id}/webhooks/{wh_id}/deliveries/{delivery_id}``)."""
        payload = self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}/deliveries/{_q(delivery_id)}"
        )
        return BackendWebhookDeliveryDetailResponse.from_dict(_expect_object(payload, "get_webhook_delivery"))

    def retry_webhook_delivery(
        self, project_id: str, webhook_id: str, delivery_id: str
    ) -> BackendRetryWebhookDeliveryResponse:
        """Enterprise backend: Manually retry one past delivery attempt. (``POST /v1/projects/{id}/webhooks/{wh_id}/deliveries/{delivery_id}/retry``)."""
        payload = self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}/deliveries/{_q(delivery_id)}/retry"
        )
        return BackendRetryWebhookDeliveryResponse.from_dict(_expect_object(payload, "retry_webhook_delivery"))

    def test_webhook(self, project_id: str, webhook_id: str) -> BackendWebhookTestResponse:
        """Enterprise backend: Send a test delivery to a webhook endpoint (``POST /v1/projects/{id}/webhooks/{wh_id}/test``)."""
        payload = self._request_control_json("POST", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}/test")
        return BackendWebhookTestResponse.from_dict(_expect_object(payload, "test_webhook"))

    def public_sandbox_extract(
        self,
        *,
        file: FileInput | None = None,
        mode: str | None = None,
        preset: str | None = None,
        url: str | None = None,
        sandbox_token: str | None = None,
    ) -> BackendSandboxExtractResponse:
        """Extract in the public sandbox; pass its optional OIDC bearer as ``sandbox_token``."""
        payload = self._request_control_json(
            "POST",
            "/v1/sandbox/public/extract",
            files=_public_sandbox_files(file, mode=mode, preset=preset, url=url),
            token=sandbox_token,
            public=True,
        )
        return BackendSandboxExtractResponse.from_dict(_expect_object(payload, "public_sandbox_extract"))

    def versions(self, document_id: str) -> Any:
        """Enterprise only: list a document's versions (``GET /v1/documents/{id}/versions``)."""
        self._require_tier("enterprise", "versions")
        return self._request_json("GET", f"/v1/documents/{_q(document_id)}/versions")

    def diff(self, document_id: str, *, params: Mapping[str, Any] | None = None) -> Any:
        """Enterprise only: diff document versions (``GET /v1/documents/{id}/diff``)."""
        self._require_tier("enterprise", "diff")
        return self._request_json("GET", f"/v1/documents/{_q(document_id)}/diff", params=params)

    def get_diff_job(self, document_id: str, diff_job_id: str) -> Any:
        """Enterprise only: poll a diff job (``GET /v1/documents/{id}/diff/{diff_job_id}``)."""
        self._require_tier("enterprise", "get_diff_job")
        return self._request_json("GET", f"/v1/documents/{_q(document_id)}/diff/{_q(diff_job_id)}")

    def get_document(self, document_id: str) -> Any:
        """Enterprise only: fetch a document's latest version (``GET /v1/documents/{document_id}``).

        The spec declares an inline response schema, so the decoded body is returned as-is.
        """
        self._require_tier("enterprise", "get_document")
        return self._request_json("GET", f"/v1/documents/{_q(document_id)}")

    def list_extraction_events(
        self,
        *,
        days: int | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListExtractionEventsResponse:
        """Enterprise only: list recent extraction events (``GET /v1/extractions``)."""
        self._require_tier("enterprise", "list_extraction_events")
        params = _query_params(days=days, limit=limit, offset=offset)
        payload = self._request_json("GET", _EXTRACTIONS_PATH, params=params)
        return ListExtractionEventsResponse.from_dict(_expect_object(payload, "extraction event list"))

    def list_subscription_deliveries(
        self,
        webhook_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListWebhookDeliveriesResponse:
        """Enterprise only: list a subscription's delivery attempts (``GET /v1/webhooks/{id}/deliveries``).

        Distinct from :meth:`list_webhook_deliveries`, which reads the same
        history through the control plane's project-scoped route.
        """
        self._require_tier("enterprise", "list_subscription_deliveries")
        payload = self._request_json(
            "GET", f"/v1/webhooks/{_q(webhook_id)}/deliveries", params=_pagination(limit, offset)
        )
        return ListWebhookDeliveriesResponse.from_dict(_expect_object(payload, "webhook delivery list"))

    def get_subscription_delivery(self, webhook_id: str, delivery_id: str) -> WebhookDeliveryDetailResponse:
        """Enterprise only: read one delivery's payload previews (``GET /v1/webhooks/{id}/deliveries/{delivery_id}``).

        The previews are bounded at 4096 UTF-8 bytes and may contain project document content.
        """
        self._require_tier("enterprise", "get_subscription_delivery")
        payload = self._request_json("GET", f"/v1/webhooks/{_q(webhook_id)}/deliveries/{_q(delivery_id)}")
        return WebhookDeliveryDetailResponse.from_dict(_expect_object(payload, "webhook delivery"))

    # -- Project documents and data rooms ---------------------------------------------

    def list_documents(self, *, limit: int | None = None, offset: int | None = None) -> ListProjectDocumentsResponse:
        """List the project's documents (``GET /v1/documents``, paginated).

        Each logical document appears once, by its newest finished version, most
        recently updated first. Its ``document_id`` is what :meth:`add_room_item` takes.
        """
        payload = self._request_json("GET", "/v1/documents", params=_pagination(limit, offset))
        return ListProjectDocumentsResponse.from_dict(_expect_object(payload, "document list"))

    def list_document_versions(
        self,
        document_id: str | UUID,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
    ) -> list[DocumentVersionEntry]:
        """Pro only: list a registered document's versions, newest first (``GET /v1/documents/{document_id}/versions``).

        An unknown or invisible document gives an empty list. Enterprise serves its history through :meth:`versions`.
        """
        self._require_tier("pro", "list_document_versions")
        payload = self._request_json(
            "GET",
            f"/v1/documents/{_q(document_id)}/versions",
            params=_pagination(limit, offset),
            extra_headers=_project_selection_header(project_id),
        )
        return [
            DocumentVersionEntry.from_dict(_expect_object(item, "document version"))
            for item in _expect_list(payload, "document version list")
        ]

    def list_rooms(
        self,
        *,
        state: RoomListState | None = None,
        limit: int | None = None,
        offset: int | None = None,
        cursor: str | None = None,
        cursor_pagination: bool = False,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomsResponse:
        """List the data rooms the caller can see (``GET /v1/rooms``, paginated).

        ``state="deleted"`` lists the deleted rooms that :meth:`restore_room` can still bring back.
        On Pro, ``cursor_pagination=True`` asks for the first page of cursor pagination. Continue with
        ``cursor`` set to the previous page's ``additional_properties["next_cursor"]``; ``None`` marks the last page.
        ``project_id`` and ``session_token`` select a Pro project and a human session for this call.
        """
        _check_session_token(session_token)
        if cursor_pagination or cursor is not None:
            self._require_tier("pro", "room cursor pagination")
        params = _query_params(state=state, limit=limit, offset=offset, cursor=cursor)
        headers = _project_selection_header(project_id)
        if cursor_pagination:
            headers["X-Rooms-Pagination"] = "cursor"
        payload = self._request_json("GET", _ROOMS_PATH, params=params, token=session_token, extra_headers=headers)
        return ListRoomsResponse.from_dict(_expect_object(payload, "room list"))

    def create_room(self, body: CreateRoomRequest | Mapping[str, Any]) -> RoomResponse:
        """Create a data room owned by the caller (``POST /v1/rooms``, 201)."""
        payload = self._request_json("POST", _ROOMS_PATH, json_body=_coerce_body(body))
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    def get_room(self, room_id: str) -> RoomResponse:
        """Read one live data room (``GET /v1/rooms/{id}``).

        ``version`` on the answer is what :meth:`update_room` sends as ``if_match``.
        """
        payload = self._request_json("GET", f"{_ROOMS_PATH}/{_q(room_id)}")
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    def update_room(
        self,
        room_id: str,
        body: UpdateRoomRequestType0 | UpdateRoomRequestType1 | Mapping[str, Any],
        *,
        if_match: RoomVersion,
    ) -> RoomResponse:
        """Rename a data room or change its description (``PATCH /v1/rooms/{id}``).

        ``if_match`` is the room ``version`` you read and is sent as ``If-Match``; a
        stale one raises :class:`PreconditionFailedError` (412). The answer carries
        the new ``version``. A ``None`` description clears it; an absent field keeps its value.
        """
        payload = self._request_json(
            "PATCH",
            f"{_ROOMS_PATH}/{_q(room_id)}",
            json_body=_coerce_body(body),
            extra_headers=_if_match(if_match),
        )
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    def delete_room(self, room_id: str) -> None:
        """Delete a data room, restorable until its ``restorable_until`` (``DELETE /v1/rooms/{id}``)."""
        self._request_json("DELETE", f"{_ROOMS_PATH}/{_q(room_id)}")

    def restore_room(self, room_id: str) -> RoomResponse:
        """Restore a deleted data room inside its restore window (``POST /v1/rooms/{id}/restore``)."""
        payload = self._request_json("POST", f"{_ROOMS_PATH}/{_q(room_id)}/restore")
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    def restore_observed_room(
        self,
        room_id: str,
        body: RestoreObservedRoomRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomResponse:
        """Pro only: restore the exact deletion you observed (``POST /v1/rooms/{id}/restore-observed``).

        ``body`` carries the ``deletion_token`` of a room from ``list_rooms(state="deleted")``, found in that
        room's ``additional_properties``. A newer deletion raises :class:`ConflictError` (409).
        """
        _check_session_token(session_token)
        self._require_tier("pro", "restore_observed_room")
        payload = self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/restore-observed",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    def list_room_items(
        self, room_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> ListItemsResponse:
        """List a data room's documents in room order (``GET /v1/rooms/{id}/items``, paginated).

        ``version`` on the answer is what :meth:`reorder_room_items` sends as ``if_match``.
        """
        payload = self._request_json("GET", f"{_ROOMS_PATH}/{_q(room_id)}/items", params=_pagination(limit, offset))
        return ListItemsResponse.from_dict(_expect_object(payload, "room item list"))

    def add_room_item(self, room_id: str, body: AddItemRequest | Mapping[str, Any]) -> RoomItemResponse:
        """Add a project document to the end of a data room (``POST /v1/rooms/{id}/items``, 201).

        It moves the room version without returning it: read it again before the next versioned write.
        """
        payload = self._request_json("POST", f"{_ROOMS_PATH}/{_q(room_id)}/items", json_body=_coerce_body(body))
        return RoomItemResponse.from_dict(_expect_object(payload, "room item"))

    def reorder_room_items(
        self, room_id: str, body: ReorderItemsRequest | Mapping[str, Any], *, if_match: RoomVersion
    ) -> ReorderItemsResponse:
        """Set the order of every item in a data room (``PUT /v1/rooms/{id}/items/order``).

        ``document_ids`` must name each item exactly once. ``if_match`` is the room
        ``version`` from :meth:`list_room_items`; a stale one raises
        :class:`PreconditionFailedError` (412). The answer carries the new ``version``.
        """
        payload = self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/items/order",
            json_body=_coerce_body(body),
            extra_headers=_if_match(if_match),
        )
        return ReorderItemsResponse.from_dict(_expect_object(payload, "room item order"))

    def remove_room_item(self, room_id: str, document_id: str) -> None:
        """Remove a document from a data room, keeping it in the project (``DELETE /v1/rooms/{id}/items/{document_id}``).

        It moves the room version without returning it. A retried call whose
        first attempt applied raises :class:`NotFoundError`.
        """
        self._request_json("DELETE", f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}")

    def remove_room_item_at_revision(
        self,
        room_id: str,
        document_id: str,
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> None:
        """Pro only: remove a document if the room still has the version you read.

        Sends ``DELETE /v1/rooms/{id}/items/{document_id}/revision-bound``. ``if_match`` is the room version;
        a stale one raises :class:`PreconditionFailedError` (412). Pro accepts only a quoted version, so pass
        an ``int`` or an already quoted ``str``.
        """
        _check_session_token(session_token)
        self._require_tier("pro", "remove_room_item_at_revision")
        self._request_json(
            "DELETE",
            f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/revision-bound",
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )

    def get_room_item_content(self, room_id: str, document_id: str) -> ItemContentResponse:
        """Enterprise only: read a room item's extraction result (``GET /v1/rooms/{id}/items/{document_id}/content``).

        ``result`` is ``None`` until the extraction finishes. Pro answers with
        a different shape: use :meth:`get_pro_room_item_content` there.
        """
        self._require_tier("enterprise", "get_room_item_content")
        payload = self._request_json("GET", f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/content")
        return ItemContentResponse.from_dict(_expect_object(payload, "room item content"))

    def get_pro_room_item_content(
        self, room_id: str, document_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> ProItemContentResponse:
        """Pro: preview the verified text of a pinned room item (``GET /v1/rooms/{id}/items/{document_id}/content``).

        Needs a signed room reader. An all-zero ``project_id`` selects only an explicit room grant.
        """
        _check_session_token(session_token)
        self._require_tier("pro", "get_pro_room_item_content")
        payload = self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/content",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ProItemContentResponse.from_dict(_expect_object(payload, "room item content"))

    def download_room_item(
        self,
        room_id: str,
        document_id: str,
        *,
        if_match: RoomVersion | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> bytes:
        """Download a room item's original file (``GET /v1/rooms/{id}/items/{document_id}/download``, bytes).

        A room that does not allow downloads raises :class:`AuthError` (403). On
        Pro the room's signed-original policy must be enabled; supply a project
        selector there when needed. Pro also takes the room version you read as ``if_match``
        and raises :class:`PreconditionFailedError` (412) when it is stale.
        """
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        headers = _project_selection_header(project_id)
        if if_match is not None:
            self._require_tier("pro", "conditional room download")
            headers.update(_if_match(if_match))
        return self._request_bytes(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/download",
            token=session_token,
            extra_headers=headers,
        )

    def get_room_item_page(self, room_id: str, document_id: str, page_number: int) -> bytes:
        """Enterprise only: fetch one page of a room item as PNG (``GET /v1/rooms/{id}/items/{document_id}/pages/{n}``, bytes)."""
        self._require_tier("enterprise", "get_room_item_page")
        return self._request_bytes(
            "GET", f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/pages/{_q(page_number)}"
        )

    def list_room_members(
        self,
        room_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomMembersResponse:
        """List the users holding a room grant. Supply a project selector for Pro."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/members",
            params=_pagination(limit, offset),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ListRoomMembersResponse.from_dict(_expect_object(payload, "room member list"))

    def list_room_eligible_members(
        self,
        room_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomEligibleMembersResponse:
        """List project members who can receive a room grant."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/eligible-members",
            params=_pagination(limit, offset),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ListRoomEligibleMembersResponse.from_dict(_expect_object(payload, "eligible room members"))

    def add_room_member(
        self,
        room_id: str,
        body: AddMemberRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomMemberResponse:
        """Grant a project member a role on a data room (``POST /v1/rooms/{id}/members``, 201)."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/members",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )
        return RoomMemberResponse.from_dict(_expect_object(payload, "room member"))

    def change_room_member_role(
        self,
        room_id: str,
        user_id: str,
        body: RoomChangeRoleRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomMemberResponse:
        """Change a room member's role (``PATCH /v1/rooms/{id}/members/{user_id}``)."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "PATCH",
            f"{_ROOMS_PATH}/{_q(room_id)}/members/{_q(user_id)}",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )
        return RoomMemberResponse.from_dict(_expect_object(payload, "room member"))

    def remove_room_member(
        self, room_id: str, user_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> None:
        """Remove a member's grant on a data room (``DELETE /v1/rooms/{id}/members/{user_id}``)."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        self._request_json(
            "DELETE",
            f"{_ROOMS_PATH}/{_q(room_id)}/members/{_q(user_id)}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )

    def transfer_room_ownership(
        self,
        room_id: str,
        body: RoomTransferOwnershipRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> None:
        """Make another room member the owner (``POST /v1/rooms/{id}/ownership``, 204)."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/ownership",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )

    def leave_room(self, room_id: str, *, project_id: str | None = None, session_token: str | None = None) -> None:
        """Drop the caller's own grant on a data room (``POST /v1/rooms/{id}/leave``, 204)."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/leave",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )

    def list_room_links(
        self,
        room_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomLinksResponse:
        """List a data room's link settings and share links. Supply a project selector for Pro."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/links",
            params=_pagination(limit, offset),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ListRoomLinksResponse.from_dict(_expect_object(payload, "room link list"))

    def set_room_link_access(
        self,
        room_id: str,
        body: SetRoomLinkAccessRequest | Mapping[str, Any],
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomLinkAccessResponse:
        """Enable or disable share-link access using the version from the link list."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/links",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )
        return RoomLinkAccessResponse.from_dict(_expect_object(payload, "room link access"))

    def create_room_link(
        self,
        room_id: str,
        body: CreateRoomLinkRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomLinkResponse:
        """Create a share link for a data room. The token is returned only once."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/links",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return RoomLinkResponse.from_dict(_expect_object(payload, "room link"))

    def revoke_room_link(
        self, room_id: str, link_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> None:
        """Revoke a data room share link and the grants derived from it."""
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        self._request_json(
            "DELETE",
            f"{_ROOMS_PATH}/{_q(room_id)}/links/{_q(link_id)}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )

    def accept_room_link(
        self, body: RoomAcceptInvitationRequest | Mapping[str, Any], *, session_token: str | None = None
    ) -> AcceptedInvitationResponse:
        """Accept a share link with a signed-in user's session. It grants the room, not project membership."""
        _check_session_token(session_token)
        payload = self._request_json("POST", "/v1/room-links/accept", json_body=_coerce_body(body), token=session_token)
        return AcceptedInvitationResponse.from_dict(_expect_object(payload, "accepted room link"))

    def list_room_invitations(
        self,
        room_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomInvitationsResponse:
        """List a data room's invitations (``GET /v1/rooms/{id}/invitations``, paginated).

        Pro requires the project selector.
        """
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/invitations",
            params=_pagination(limit, offset),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ListRoomInvitationsResponse.from_dict(_expect_object(payload, "room invitation list"))

    def create_room_invitation(
        self,
        room_id: str,
        body: RoomInviteRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomInvitationResponse:
        """Invite an email address to a data room (``POST /v1/rooms/{id}/invitations``, 201).

        ``token`` is on the answer only when the delivery channel returns it.
        Pro requires the project selector and a room manager with a verified email.
        """
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        payload = self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/invitations",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return RoomInvitationResponse.from_dict(_expect_object(payload, "room invitation"))

    def revoke_room_invitation(
        self, room_id: str, invitation_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> None:
        """Revoke a pending room invitation (``DELETE /v1/rooms/{id}/invitations/{invitation_id}``).

        Pro requires the project selector.
        """
        _check_session_token(session_token)
        if project_id is not None:
            self._require_tier("pro", "room project selection")
        self._request_json(
            "DELETE",
            f"{_ROOMS_PATH}/{_q(room_id)}/invitations/{_q(invitation_id)}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )

    def preview_room_invitation(
        self, body: RoomAcceptInvitationRequest | Mapping[str, Any], *, session_token: str | None = None
    ) -> InvitationPreviewResponse:
        """Show a signed-in invitee the room a token opens (``POST /v1/room-invitations/preview``).

        The route needs a user session, not a project API key (a key answers 403).
        ``session_token`` sends that session JWT for this call instead of the
        client's ``api_key``; omit it when the client was built with the session token.
        A blank ``session_token`` raises :class:`ValueError` before any request.
        """
        _check_session_token(session_token)
        payload = self._request_json(
            "POST", "/v1/room-invitations/preview", json_body=_coerce_body(body), token=session_token
        )
        return InvitationPreviewResponse.from_dict(_expect_object(payload, "room invitation preview"))

    def accept_room_invitation(
        self, body: RoomAcceptInvitationRequest | Mapping[str, Any], *, session_token: str | None = None
    ) -> AcceptedInvitationResponse:
        """Accept a room invitation for the signed-in user (``POST /v1/room-invitations/accept``).

        Like :meth:`preview_room_invitation`, it needs a user session, sent as
        ``session_token`` or as the client's credential.
        """
        _check_session_token(session_token)
        payload = self._request_json(
            "POST", "/v1/room-invitations/accept", json_body=_coerce_body(body), token=session_token
        )
        return AcceptedInvitationResponse.from_dict(_expect_object(payload, "accepted room invitation"))

    def get_room_signed_original_policy(
        self, room_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> SignedOriginalPolicyResponse:
        """Pro only: read whether signed room readers may download originals (``GET /v1/rooms/{id}/signed-original-policy``).

        ``room_version`` on the answer is what :meth:`set_room_signed_original_policy` sends as ``if_match``.
        """
        _check_session_token(session_token)
        self._require_tier("pro", "get_room_signed_original_policy")
        payload = self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/signed-original-policy",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return SignedOriginalPolicyResponse.from_dict(_expect_object(payload, "signed original policy"))

    def set_room_signed_original_policy(
        self,
        room_id: str,
        body: SignedOriginalPolicyRequest | Mapping[str, Any],
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> SignedOriginalPolicyResponse:
        """Pro only: enable or disable signed original downloads (``PUT /v1/rooms/{id}/signed-original-policy``).

        ``if_match`` is the room version you read; a stale one raises :class:`PreconditionFailedError` (412).
        """
        _check_session_token(session_token)
        self._require_tier("pro", "set_room_signed_original_policy")
        payload = self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/signed-original-policy",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )
        return SignedOriginalPolicyResponse.from_dict(_expect_object(payload, "signed original policy"))

    def get_pro_room_publication(
        self, room_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> ProPublicationResponse:
        """Pro: read settings and approval expiry for a metadata publication."""
        _check_session_token(session_token)
        self._require_tier("pro", "get_pro_room_publication")
        payload = self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/publication",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ProPublicationResponse.from_dict(_expect_object(payload, "room publication"))

    def set_pro_room_publication(
        self,
        room_id: str,
        body: ProSetPublicationRequest | Mapping[str, Any],
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ProPublicationResponse:
        """Pro: stage reviewed metadata for separate approval, or withdraw it. Downloads and live mode are unavailable."""
        _check_session_token(session_token)
        self._require_tier("pro", "set_pro_room_publication")
        payload = self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/publication",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )
        return ProPublicationResponse.from_dict(_expect_object(payload, "room publication"))

    def approve_pro_room_publication(
        self,
        room_id: str,
        body: ApprovePublicationRequest | Mapping[str, Any],
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ProPublicationResponse:
        """Pro: explicitly approve the reviewed generation and revision for 24 hours using the exact room version."""
        _check_session_token(session_token)
        self._require_tier("pro", "approve_pro_room_publication")
        payload = self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/publication/approval",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )
        return ProPublicationResponse.from_dict(_expect_object(payload, "room publication"))

    def get_pro_public_room(self, slug: str) -> ProPublicRoomMetadata[PublicRoomResponse]:
        """Pro: read an approved room's public metadata without sending credentials."""
        self._require_known_pro_tier("get_pro_public_room")
        response = self._request("GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}", public=True, omit_project_header=True)
        publication_id = _pro_publication_id(response)
        metadata = PublicRoomResponse.from_dict(_expect_object(response.json(), "public room"))
        return ProPublicRoomMetadata(publication_id, metadata)

    def list_pro_public_room_items(
        self, slug: str, *, limit: int | None = None, offset: int | None = None
    ) -> ProPublicRoomMetadata[PublicItemsResponse]:
        """Pro: read a public page without credentials. Compare publication IDs to detect changes across pages."""
        self._require_known_pro_tier("list_pro_public_room_items")
        response = self._request(
            "GET",
            f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}/items",
            params=_pagination(limit, offset),
            public=True,
            omit_project_header=True,
        )
        publication_id = _pro_publication_id(response)
        metadata = PublicItemsResponse.from_dict(_expect_object(response.json(), "public room item list"))
        return ProPublicRoomMetadata(publication_id, metadata)

    def get_room_publication(self, room_id: str) -> PublicationResponse:
        """Enterprise only: read a data room's publication settings (``GET /v1/rooms/{id}/publication``).

        ``room_version`` on the answer is what :meth:`set_room_publication` sends as ``if_match``.
        """
        self._require_tier("enterprise", "get_room_publication")
        payload = self._request_json("GET", f"{_ROOMS_PATH}/{_q(room_id)}/publication")
        return PublicationResponse.from_dict(_expect_object(payload, "room publication"))

    def set_room_publication(
        self, room_id: str, body: SetPublicationRequest | Mapping[str, Any], *, if_match: RoomVersion
    ) -> PublicationResponse:
        """Enterprise only: publish or unpublish a data room (``PUT /v1/rooms/{id}/publication``).

        ``if_match`` is the ``room_version`` you read; a stale one raises
        :class:`PreconditionFailedError` (412). The answer carries the new ``room_version``.
        """
        self._require_tier("enterprise", "set_room_publication")
        payload = self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/publication",
            json_body=_coerce_body(body),
            extra_headers=_if_match(if_match),
        )
        return PublicationResponse.from_dict(_expect_object(payload, "room publication"))

    def get_public_room(self, slug: str) -> PublicRoomResponse:
        """Enterprise only: read a published data room by slug, sending no credential (``GET /public/rooms/{slug}``)."""
        self._require_tier("enterprise", "get_public_room")
        payload = self._request_json("GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}", public=True)
        return PublicRoomResponse.from_dict(_expect_object(payload, "public room"))

    def list_public_room_items(
        self, slug: str, *, limit: int | None = None, offset: int | None = None
    ) -> PublicItemsResponse:
        """Enterprise only: list a published room's items, sending no credential (``GET /public/rooms/{slug}/items``)."""
        self._require_tier("enterprise", "list_public_room_items")
        payload = self._request_json(
            "GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}/items", params=_pagination(limit, offset), public=True
        )
        return PublicItemsResponse.from_dict(_expect_object(payload, "public room item list"))

    def get_public_room_item_content(self, slug: str, item_ref: str) -> PublicItemContentResponse:
        """Enterprise only: read a published room item's extraction result, sending no credential (``GET /public/rooms/{slug}/items/{item_ref}/content``)."""
        self._require_tier("enterprise", "get_public_room_item_content")
        payload = self._request_json(
            "GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}/items/{_q(item_ref)}/content", public=True
        )
        return PublicItemContentResponse.from_dict(_expect_object(payload, "public room item content"))

    def download_public_room_item(self, slug: str, item_ref: str) -> bytes:
        """Enterprise only: download a published room item's original file, sending no credential (``GET /public/rooms/{slug}/items/{item_ref}/download``, bytes).

        A room that does not allow downloads answers 404 (:class:`NotFoundError`).
        """
        self._require_tier("enterprise", "download_public_room_item")
        return self._request_bytes("GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}/items/{_q(item_ref)}/download", public=True)


class AsyncXbergClient(_BaseClient):
    """Asynchronous client for Xberg Enterprise and Xberg Pro.

    Mirrors :class:`XbergClient` method-for-method; everything is awaitable.

    >>> async with AsyncXbergClient(api_key="kz_...", base_url="https://xberg.example.com") as client:  # doctest: +SKIP
    ...     result = await client.extract_and_wait(file=Path("invoice.pdf"))
    """

    def __init__(  # noqa: PLR0913 ~keep Keyword-only configuration surface, mirrored across the three SDKs.
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        control_plane_base_url: str | None = None,
        control_plane_token: str | None = None,
        target: Target | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        headers: Mapping[str, str] | None = None,
        retries: int = _DEFAULT_RETRIES,
        retry_on: Iterable[int] | None = None,
        retry_backoff: BackoffStrategy = "exponential",
        retry_non_idempotent: bool = False,
    ) -> None:
        super().__init__(
            api_key=api_key,
            base_url=base_url,
            control_plane_base_url=control_plane_base_url,
            control_plane_token=control_plane_token,
            target=target,
            timeout=timeout,
            headers=headers,
            retries=retries,
            retry_on=retry_on,
            retry_backoff=retry_backoff,
            retry_non_idempotent=retry_non_idempotent,
        )
        self._http = httpx.AsyncClient(base_url=self._base_url, timeout=self._timeout, headers=self._headers)
        self._tier_probe: asyncio.Task[str] | None = None
        self._closing = False

    async def __aenter__(self) -> Self:
        """Enter the async context manager."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Exit the async context manager and close the underlying HTTP transport."""
        await self.aclose()

    async def aclose(self) -> None:
        """Stop tier discovery and close the underlying async transport."""
        probe = self._tier_probe
        if probe is not None and not self._closing:
            probe.cancel()
        self._closing = True
        try:
            if probe is not None:
                await asyncio.gather(probe, return_exceptions=True)
        finally:
            await self._http.aclose()

    async def _request(  # noqa: PLR0913 ~keep Preserve explicit transport flags and per-request project isolation.
        self,
        method: str,
        path: str,
        *,
        files: Any | None = None,
        data: Any | None = None,
        json_body: Any | None = None,
        content: bytes | None = None,
        params: Mapping[str, Any] | None = None,
        control_plane: bool = False,
        public: bool = False,
        token: str | None = None,
        project_id: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
        omit_project_header: bool = False,
        one_time_write: bool = False,
        wait_deadline: float | None = None,
    ) -> httpx.Response:
        """Issue one HTTP request with the configured retry engine, returning the raw response."""
        retries = _RequestRetries(self._retry_backoff, self._job_cooldown(method, path, wait_deadline))
        single_use_write = _single_use_write(method, path, extra_headers)
        # ~keep The only raw-body route either spec declares is the octet-stream
        # ~keep local upload, so `content` implies that media type; httpx sets no
        # ~keep Content-Type of its own for a bytes body and the route answers 415.
        headers = {"Content-Type": _OCTET_STREAM_CONTENT_TYPE} if content is not None else None
        if project_id is not None:
            if not project_id.strip():
                raise ValueError("Pro project ID must not be blank")
            await self._require_tier("pro", "job project selection", wait_deadline)
            if path in _EXTRACT_PATHS:
                headers = {**(headers or {}), "X-Project-ID": project_id}
            else:
                params = {**(params or {}), "project_id": project_id}
        if extra_headers:
            headers = {**(headers or {}), **extra_headers}
        uncertain_write = one_time_write or self._conditional_write(method, headers)
        if files and self._retries > 0:
            _reject_unretryable_files(files)
        while True:
            timeout = self._timeout if wait_deadline is None else min(self._timeout, _remaining_job_wait(wait_deadline))
            try:
                request = self._http.build_request(
                    method,
                    self._control_plane_base_url + path if control_plane else path,
                    files=files,
                    data=data,
                    json=json_body,
                    content=content,
                    headers=headers,
                    params=params,
                    timeout=timeout,
                )
                if control_plane or public or token is not None:
                    self._replace_credential(request, control_plane=control_plane, public=public, token=token)
                if omit_project_header:
                    request.headers.pop("X-Project-ID", None)
                if _omit_registration_attempt_header(path, extra_headers):
                    request.headers.pop(_REGISTRATION_ATTEMPT_HEADER, None)
                response = await self._send_job_request(request, wait_deadline, retries)
            except httpx.TransportError as exc:
                _check_job_deadline(wait_deadline)
                if (
                    retries.attempt < self._retries
                    and not _uncertain_submission(method, path)
                    and self._allows_transport_retry(exc, method=method, path=path, uncertain_write=uncertain_write)
                ):
                    await asyncio.sleep(_job_wait_delay(retries.next_attempt(), wait_deadline))
                    continue
                raise XbergError(f"network error contacting {path}", status_code=None) from exc
            _check_job_deadline(wait_deadline)
            if response.is_success or (single_use_write and response.status_code != 429):
                return response
            if self._should_retry_response(
                attempt=retries.attempt,
                method=method,
                path=path,
                status=response.status_code,
                conditional=uncertain_write,
                wait_deadline=wait_deadline,
            ):
                delay = retries.response_delay(response, wait_deadline)
                if delay is not None:
                    await asyncio.sleep(delay)
                continue
            return response

    async def _send_job_request(
        self, request: httpx.Request, deadline: float | None, retries: _RequestRetries
    ) -> httpx.Response:
        if deadline is None:
            return await self._http.send(request, follow_redirects=False)
        if retries.cooldown is not None:
            for delay in retries.cooldown.wait_delays(deadline):
                await asyncio.sleep(delay)
        try:
            async with asyncio.timeout(_remaining_job_wait(deadline)):
                response = await self._http.send(request, follow_redirects=False, stream=True)
                try:
                    if response.status_code == 429:
                        retries.publish_rate_limit(response)
                    else:
                        await response.aread()
                    return response
                finally:
                    await response.aclose()
        except TimeoutError:
            raise ClientTimeoutError("job status request exceeded the wait timeout", status_code=None) from None

    async def _request_json(  # noqa: PLR0913 ~keep Mirrors the transport flags `_request` takes.
        self,
        method: str,
        path: str,
        *,
        files: Any | None = None,
        data: Any | None = None,
        json_body: Any | None = None,
        content: bytes | None = None,
        params: Mapping[str, Any] | None = None,
        project_id: str | None = None,
        public: bool = False,
        token: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
        omit_project_header: bool = False,
        one_time_write: bool = False,
        wait_deadline: float | None = None,
    ) -> Any:
        """Issue a request, raise on non-2xx, and decode the JSON body (``None`` for empty bodies)."""
        response = await self._request(
            method,
            path,
            files=files,
            data=data,
            json_body=json_body,
            content=content,
            params=params,
            project_id=project_id,
            public=public,
            token=token,
            extra_headers=extra_headers,
            omit_project_header=omit_project_header,
            one_time_write=one_time_write,
            wait_deadline=wait_deadline,
        )
        raise_for_status(response)
        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def _request_bytes(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        project_id: str | None = None,
        public: bool = False,
        omit_project_header: bool = False,
        token: str | None = None,
        extra_headers: Mapping[str, str] | None = None,
    ) -> bytes:
        """Issue a request, raise on non-2xx, and return the raw (non-JSON) response body."""
        response = await self._request(
            method,
            path,
            params=params,
            project_id=project_id,
            public=public,
            omit_project_header=omit_project_header,
            token=token,
            extra_headers=extra_headers,
        )
        raise_for_status(response)
        return response.content

    @asynccontextmanager
    async def _request_stream(
        self, method: str, path: str, *, accept: str, project_id: str | None = None
    ) -> AsyncIterator[httpx.Response]:
        """Async equivalent of :meth:`XbergClient._request_stream` — no retries, no read timeout."""
        params = None
        if project_id is not None:
            if not project_id.strip():
                raise ValueError("Pro project ID must not be blank")
            await self._require_tier("pro", "job project selection")
            params = {"project_id": project_id}
        timeout = httpx.Timeout(self._timeout, read=None)
        async with self._http.stream(
            method, path, headers={"Accept": accept}, timeout=timeout, params=params
        ) as response:
            if not response.is_success:
                await response.aread()
                raise_for_status(response)
            yield response

    async def _resolve_tier(self, wait_deadline: float | None = None) -> str:
        """Share one bounded probe while each caller keeps its own deadline."""
        if self._target is not None:
            return self._target
        if self._probed_tier is not None:
            return self._probed_tier
        if self._closing:
            raise RuntimeError("Cannot discover the tier after the client is closed")
        budget = asyncio.timeout(None if wait_deadline is None else _remaining_job_wait(wait_deadline))
        probe = self._tier_probe
        if probe is None or probe.done():
            probe = asyncio.create_task(self._probe_tier())
            probe.add_done_callback(self._finish_tier_probe)
            self._tier_probe = probe
        try:
            async with budget:
                return await asyncio.shield(probe)
        except TimeoutError:
            if not budget.expired():
                raise
            raise ClientTimeoutError("tier discovery exceeded the wait timeout", status_code=None) from None

    async def _probe_tier(self) -> str:
        budget = asyncio.timeout(self._timeout)
        try:
            async with budget:
                tier = _parse_probed_tier(await self._request_json("GET", "/healthz"))
                self._probed_tier = tier
                return tier
        except TimeoutError:
            if not budget.expired():
                raise
            raise ClientTimeoutError("tier discovery exceeded the request timeout", status_code=None) from None

    def _finish_tier_probe(self, probe: asyncio.Task[str]) -> None:
        if self._tier_probe is probe:
            self._tier_probe = None
        if not probe.cancelled():
            # ~keep All waiters may have abandoned their shields before a probe failed.
            probe.exception()

    async def _require_tier(self, required: Target, method_name: str, wait_deadline: float | None = None) -> None:
        self._require_tier_or_raise(await self._resolve_tier(wait_deadline), required, method_name)

    async def _rag_project_header(self, project_id: str | None) -> dict[str, str] | None:
        if project_id is None:
            return None
        await self._require_tier("pro", "RAG project selection")
        if not project_id.strip():
            raise ValueError("Pro project ID must not be blank")
        return {"X-Project-ID": project_id}

    # -- Shared surface (Enterprise + Pro) ---------------------------------

    async def extract(
        self,
        *,
        file: FileInput,
        options: OptionsInput = None,
        webhook: Mapping[str, Any] | None = None,
        config: FileConfigInput = None,
        document_id: str | UUID | None = None,
        project_id: str | None = None,
    ) -> ExtractionJobResponse:
        """Async equivalent of :meth:`XbergClient.extract`."""
        jobs = await self.extract_batch(
            [file],
            options=options,
            webhook=webhook,
            configs=None if config is None else [config],
            document_ids=None if document_id is None else [document_id],
            project_id=project_id,
        )
        return jobs[0]

    async def extract_batch(
        self,
        files: Iterable[FileInput],
        options: OptionsInput = None,
        webhook: Mapping[str, Any] | None = None,
        configs: Sequence[FileConfigInput] | None = None,
        document_ids: Sequence[str | UUID | None] | None = None,
        *,
        project_id: str | None = None,
    ) -> list[ExtractionJobResponse]:
        """Submit multiple documents in a SINGLE multipart request; fetch jobs concurrently."""
        materialized = list(files)
        if not materialized:
            raise XbergError("extract_batch called with no files", status_code=None)
        lineage = _document_lineage_data(materialized, document_ids)
        if lineage:
            await self._require_tier("enterprise", "document lineage")
        file_parts = _multipart_files(materialized)
        data = _multipart_data(options, webhook)
        data.update(_per_file_config_data(file_parts, configs))
        data.update(lineage)
        payload = await self._request_json("POST", "/v1/extract", files=file_parts, data=data, project_id=project_id)
        job_ids = _job_ids_from_extract_response(payload)
        return [
            _extraction_job(job)
            for job in await asyncio.gather(*(self.get_job(job_id, project_id=project_id) for job_id in job_ids))
        ]

    async def extract_keyed(
        self,
        files: Iterable[FileInput],
        *,
        idempotency_key: str,
        options: OptionsInput = None,
        configs: Sequence[FileConfigInput] | None = None,
        project_id: str | None = None,
    ) -> list[ExtractionJobResponse]:
        """Async equivalent of :meth:`XbergClient.extract_keyed`."""
        file_parts, data = _keyed_extract_parts(files, idempotency_key, options, configs)
        await self._require_tier("pro", "extract_keyed")
        payload = await self._request_json(
            "POST",
            "/v1/extract/keyed",
            files=file_parts,
            data=data,
            project_id=project_id,
            extra_headers={"Idempotency-Key": idempotency_key},
        )
        job_ids = _job_ids_from_extract_response(payload)
        return [
            _extraction_job(job)
            for job in await asyncio.gather(*(self.get_job(job_id, project_id=project_id) for job_id in job_ids))
        ]

    async def register_extraction_document(
        self,
        body: RegisteredDocumentRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        registration_attempt_id: str | UUID | None = None,
        session_token: str | None = None,
    ) -> DocumentSubmission:
        """Register a document using Pro's default extraction plan.

        To bind the submission to a receipt, pass the reserved attempt ID with the
        same signed session and project used for reservation. If the upload outcome
        is unconfirmed, read its receipt with :meth:`get_registered_extraction_attempt`.
        """
        headers = _registration_headers(project_id, session_token, registration_attempt_id)
        if session_token is None:
            await self._require_tier("pro", "register_extraction_document")
        else:
            self._require_known_pro_tier("register_extraction_document")
        payload = await self._request_json(
            "POST",
            _REGISTERED_EXTRACT_PATH,
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=headers,
            omit_project_header=session_token is not None and project_id is None,
        )
        return DocumentSubmission.from_dict(_expect_object(payload, "registered extraction"))

    async def reserve_registered_extraction_attempt(
        self, *, session_token: str, project_id: str | None = None
    ) -> RegistrationAttemptResponse:
        """Reserve a Pro document registration attempt with a signed project session."""
        _check_session_token(session_token, required=True)
        self._require_known_pro_tier("reserve_registered_extraction_attempt")
        payload = await self._request_json(
            "POST",
            _REGISTRATION_ATTEMPTS_PATH,
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            omit_project_header=project_id is None,
        )
        return _parse_registration_attempt(payload)

    async def get_registered_extraction_attempt(
        self, attempt_id: str | UUID, *, session_token: str, project_id: str | None = None
    ) -> RegistrationAttemptResponse:
        """Read a Pro receipt with its original signed session and project.

        A pending receipt or a :class:`NotFoundError` leaves the upload outcome unconfirmed.
        """
        _check_session_token(session_token, required=True)
        expected_id = _registration_attempt_id(attempt_id, "attempt_id")
        self._require_known_pro_tier("get_registered_extraction_attempt")
        payload = await self._request_json(
            "GET",
            f"{_REGISTRATION_ATTEMPTS_PATH}/{expected_id}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            omit_project_header=project_id is None,
        )
        return _parse_registration_attempt(payload, expected_id)

    async def get_job(self, job_id: str, *, project_id: str | None = None) -> GetJobResponse:
        """Async equivalent of :meth:`XbergClient.get_job`."""
        return await self._read_job(job_id, project_id)

    async def _read_job(
        self, job_id: str, project_id: str | None, wait_deadline: float | None = None
    ) -> GetJobResponse:
        return _parse_get_job(
            await self._request_json(
                "GET", f"/v1/jobs/{_q(job_id)}", project_id=project_id, wait_deadline=wait_deadline
            )
        )

    async def get_job_result(self, job_id: str, *, project_id: str | None = None) -> JobResult:
        """Async equivalent of :meth:`XbergClient.get_job_result`."""
        return _parse_job_result(
            await self._request_json("GET", f"/v1/jobs/{_q(job_id)}/result", project_id=project_id)
        )

    async def list_jobs(
        self, *, limit: int | None = None, offset: int | None = None, project_id: str | None = None
    ) -> Any:
        """Async equivalent of :meth:`XbergClient.list_jobs`."""
        params = {k: v for k, v in (("limit", limit), ("offset", offset)) if v is not None}
        return await self._request_json("GET", "/v1/jobs", params=params or None, project_id=project_id)

    async def cancel_job(self, job_id: str, *, project_id: str | None = None, timeout: float | None = None) -> None:
        """Async equivalent of :meth:`XbergClient.cancel_job`, including its ``timeout`` override."""
        deadline = time.monotonic() + (self._timeout if timeout is None else timeout)
        await self._request_json("DELETE", f"/v1/jobs/{_q(job_id)}", project_id=project_id, wait_deadline=deadline)

    async def wait_for_job(
        self,
        job_id: str,
        *,
        timeout: float = _DEFAULT_WAIT_TIMEOUT,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        backoff: BackoffStrategy = "exponential",
        project_id: str | None = None,
    ) -> ExtractionJobResponse:
        """Async equivalent of :meth:`XbergClient.wait_for_job` (raises on failure/timeout)."""
        deadline = time.monotonic() + timeout
        interval = poll_interval
        while True:
            job = _extraction_job(await self._read_job(job_id, project_id, deadline))
            if job.status in _TERMINAL_STATUSES:
                _raise_if_failed(job)
                return job
            now = time.monotonic()
            if now >= deadline:
                raise ClientTimeoutError(
                    f"job {job_id} did not reach a terminal status within {timeout}s",
                    status_code=None,
                )
            await asyncio.sleep(min(interval, deadline - now))
            interval = _next_interval(interval, backoff)

    async def wait_for_jobs(
        self,
        job_ids: Iterable[str | UUID],
        *,
        timeout: float = _DEFAULT_WAIT_TIMEOUT,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        backoff: BackoffStrategy = "exponential",
        project_id: str | None = None,
    ) -> list[ExtractionJobResponse]:
        """Wait for many jobs, checking at most 100 outstanding IDs per status request.

        Raises :class:`xberg_io_sdk.errors.TimeoutError` if ``timeout`` elapses first. A job ending in
        ``failed`` or ``cancelled`` causes the wait to raise :class:`xberg_io_sdk.errors.XbergError`.
        """
        wait = _BulkJobWait.start(job_ids, timeout)
        if wait.pending and project_id is not None:
            if not project_id.strip():
                raise ValueError("Pro project ID must not be blank")
            await self._require_tier("pro", "job project selection", wait.deadline)
        interval = poll_interval
        while wait.pending:
            if not wait.legacy:
                await self._poll_job_batches(wait, project_id)
            if wait.legacy:
                for index, job_id in enumerate(list(wait.pending)):
                    if index:
                        await asyncio.sleep(_job_wait_delay(_LEGACY_POLL_SPACING, wait.deadline))
                    wait.record(job_id, await self._read_job(job_id, project_id, wait.deadline))
            if wait.pending:
                delay = max(interval, _LEGACY_POLL_SPACING) if wait.legacy else interval
                await asyncio.sleep(_job_wait_delay(delay, wait.deadline))
                interval = _next_interval(interval, backoff)
        return wait.results()

    async def _poll_job_batches(self, wait: _BulkJobWait, project_id: str | None) -> None:
        for batch in wait.batches():
            body: dict[str, Any] = {"job_ids": batch}
            if project_id is not None:
                body["project_id"] = project_id
            try:
                payload = await self._request_json(
                    "POST", _BATCH_JOB_STATUS_PATH, json_body=body, wait_deadline=wait.deadline
                )
            except XbergError as error:
                if not _unsupported_job_status_route(error):
                    raise
                wait.legacy = True
                return
            await self._read_terminal_jobs(wait, project_id, _terminal_job_ids(batch, payload))

    async def _read_terminal_jobs(self, wait: _BulkJobWait, project_id: str | None, ids: list[str]) -> None:
        async def record(job_id: str) -> None:
            wait.record(job_id, await self._read_job(job_id, project_id, wait.deadline))

        for offset in range(0, len(ids), _JOB_DETAIL_CONCURRENCY):
            group = ids[offset : offset + _JOB_DETAIL_CONCURRENCY]
            reads = [asyncio.create_task(record(job_id)) for job_id in group]
            try:
                await asyncio.gather(*reads)
            finally:
                for read in reads:
                    read.cancel()
                await asyncio.gather(*reads, return_exceptions=True)

    async def extract_and_wait(
        self,
        *,
        file: FileInput,
        options: OptionsInput = None,
        webhook: Mapping[str, Any] | None = None,
        config: FileConfigInput = None,
        document_id: str | UUID | None = None,
        timeout: float = _DEFAULT_WAIT_TIMEOUT,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        backoff: BackoffStrategy = "exponential",
        project_id: str | None = None,
    ) -> ExtractionJobResponse:
        """Submit a document and await extraction in a single call (raises on failure/timeout)."""
        job = await self.extract(
            file=file, options=options, webhook=webhook, config=config, document_id=document_id, project_id=project_id
        )
        return await self.wait_for_job(
            str(job.id), timeout=timeout, poll_interval=poll_interval, backoff=backoff, project_id=project_id
        )

    async def audit(self, *, action: str | None = None, limit: int | None = None, offset: int | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.audit`."""
        params = {k: v for k, v in (("action", action), ("limit", limit), ("offset", offset)) if v is not None}
        return await self._request_json("GET", "/v1/audit", params=params or None)

    async def list_rag_collections(self, *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.list_rag_collections`."""
        return await self._request_json(
            "GET", "/v1/rag/collections", extra_headers=await self._rag_project_header(project_id)
        )

    async def create_rag_collection(self, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.create_rag_collection`."""
        return await self._request_json(
            "POST", "/v1/rag/collections", json_body=body, extra_headers=await self._rag_project_header(project_id)
        )

    async def get_rag_collection(self, name: str, *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.get_rag_collection`."""
        return await self._request_json(
            "GET", f"/v1/rag/collections/{_q(name)}", extra_headers=await self._rag_project_header(project_id)
        )

    async def delete_rag_collection(self, name: str, *, project_id: str | None = None) -> None:
        """Async equivalent of :meth:`XbergClient.delete_rag_collection`."""
        await self._request_json(
            "DELETE", f"/v1/rag/collections/{_q(name)}", extra_headers=await self._rag_project_header(project_id)
        )

    async def list_rag_documents(
        self, name: str, *, limit: int | None = None, cursor: str | None = None, project_id: str | None = None
    ) -> ListRagDocumentsResponse:
        """List live collection documents. Pass the previous page's cursor to continue."""
        payload = await self._request_json(
            "GET",
            f"/v1/rag/collections/{_q(name)}/documents",
            params=_query_params(limit=limit, cursor=cursor),
            extra_headers=await self._rag_project_header(project_id),
        )
        return ListRagDocumentsResponse.from_dict(_expect_object(payload, "RAG document list"))

    async def add_rag_documents(self, name: str, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.add_rag_documents`."""
        return await self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/documents",
            json_body=body,
            extra_headers=await self._rag_project_header(project_id),
        )

    async def delete_rag_documents(self, name: str, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.delete_rag_documents`."""
        return await self._request_json(
            "DELETE",
            f"/v1/rag/collections/{_q(name)}/documents",
            json_body=body,
            extra_headers=await self._rag_project_header(project_id),
        )

    async def reindex_rag_document(
        self, name: str, document_id: str, body: Mapping[str, Any] | None = None, *, project_id: str | None = None
    ) -> Any:
        """Async equivalent of :meth:`XbergClient.reindex_rag_document`."""
        return await self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/documents/{_q(document_id)}/reindex",
            json_body=body,
            extra_headers=await self._rag_project_header(project_id),
        )

    async def rag_retrieve(self, name: str, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.rag_retrieve`."""
        return await self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/retrieve",
            json_body=body,
            extra_headers=await self._rag_project_header(project_id),
        )

    async def rag_ranked_full_text_availability(
        self, name: str, *, project_id: str | None = None
    ) -> RankedAvailability:
        """Check whether ranked full-text retrieval is available for a collection."""
        payload = await self._request_json(
            "GET",
            f"/v1/rag/collections/{_q(name)}/ranked-full-text-availability",
            extra_headers=await self._rag_project_header(project_id),
        )
        return RankedAvailability.from_dict(_expect_object(payload, "ranked retrieval availability"))

    async def rag_retrieve_ranked_full_text(
        self, name: str, body: RankedRequest | Mapping[str, Any], *, project_id: str | None = None
    ) -> RetrieveResponse:
        """Search a collection using ranked full-text retrieval."""
        payload = await self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/retrieve-ranked-full-text",
            json_body=_coerce_body(body),
            extra_headers=await self._rag_project_header(project_id),
        )
        return RetrieveResponse.from_dict(_expect_object(payload, "ranked retrieval"))

    async def rag_ranked_full_text_documents_availability(
        self, name: str, *, project_id: str, collection_id: str | UUID | None = None
    ) -> RankedAvailability:
        """Pro only: check whether whole-document ranked retrieval is available for a collection.

        Needs a signed human session as the client credential. With ``collection_id``, the answer is
        unavailable unless that ID is the collection currently at ``name``.
        """
        await self._require_tier("pro", "rag_ranked_full_text_documents_availability")
        payload = await self._request_json(
            "GET",
            f"/v1/rag/collections/{_q(name)}/ranked-full-text-documents-availability",
            extra_headers={**_project_selection_header(project_id), **_collection_selection_header(collection_id)},
        )
        return RankedAvailability.from_dict(_expect_object(payload, "ranked document retrieval availability"))

    async def rag_retrieve_ranked_full_text_documents(
        self,
        name: str,
        body: RankedDocumentRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        collection_id: str | UUID | None = None,
    ) -> RankedDocumentResponse:
        """Pro only: rank a collection's whole documents by full text, without embeddings or filters.

        A signed human session must name its ``project_id``. With ``collection_id``, the request is refused
        unless that ID is the collection currently at ``name``.
        """
        await self._require_tier("pro", "rag_retrieve_ranked_full_text_documents")
        payload = await self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/retrieve-ranked-full-text-documents",
            json_body=_coerce_body(body),
            extra_headers={**_project_selection_header(project_id), **_collection_selection_header(collection_id)},
        )
        return RankedDocumentResponse.from_dict(_expect_object(payload, "ranked document retrieval"))

    async def migrate_rag_embeddings(self, name: str, body: Mapping[str, Any], *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.migrate_rag_embeddings`."""
        return await self._request_json(
            "POST",
            f"/v1/rag/collections/{_q(name)}/migrate-embeddings",
            json_body=body,
            extra_headers=await self._rag_project_header(project_id),
        )

    async def get_rag_migration_job(self, name: str, job_id: str, *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.get_rag_migration_job`."""
        return await self._request_json(
            "GET",
            f"/v1/rag/collections/{_q(name)}/migrate-embeddings/{_q(job_id)}",
            extra_headers=await self._rag_project_header(project_id),
        )

    async def create_rag_lexical_document(
        self,
        collection_id: str | UUID,
        body: LexicalDocumentSubmission | Mapping[str, Any],
        *,
        project_id: str | None = None,
    ) -> CreateDocumentAsyncResponse:
        """Async equivalent of :meth:`XbergClient.create_rag_lexical_document`."""
        submission = dict(_coerce_body(body))
        headers = None
        if project_id is not None:
            await self._require_tier("pro", "RAG project selection")
            headers = _project_selection_header(project_id)
        payload = await self._request_json(
            "POST",
            f"/v1/rag/lexical-collections/{_q(str(collection_id))}/documents",
            json_body=submission,
            extra_headers=headers,
        )
        return CreateDocumentAsyncResponse.from_dict(_expect_object(payload, "lexical submission"))

    async def get_rag_lexical_job(self, job_id: str, *, project_id: str | None = None) -> RagJobStatusResponse:
        """Async equivalent of :meth:`XbergClient.get_rag_lexical_job`."""
        headers = None
        if project_id is not None:
            await self._require_tier("pro", "RAG project selection")
            headers = _project_selection_header(project_id)
        payload = await self._request_json("GET", f"/v1/rag/lexical-jobs/{_q(job_id)}", extra_headers=headers)
        return RagJobStatusResponse.from_dict(_expect_object(payload, "lexical job status"))

    async def get_rag_job(self, job_id: str, *, project_id: str | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.get_rag_job`."""
        return await self._request_json(
            "GET", f"/v1/rag/jobs/{_q(job_id)}", extra_headers=await self._rag_project_header(project_id)
        )

    async def presets(self) -> list[PresetSummary]:
        """Async equivalent of :meth:`XbergClient.presets`."""
        return _parse_presets(await self._request_json("GET", "/v1/presets"))

    async def get_preset(self, preset_id: str) -> PresetDetail:
        """Async equivalent of :meth:`XbergClient.get_preset`."""
        payload = await self._request_json("GET", f"/v1/presets/{_q(preset_id)}")
        return PresetDetail.from_dict(_expect_object(payload, "preset"))

    async def get_preset_sample(self, preset_id: str, name: str) -> bytes:
        """Async equivalent of :meth:`XbergClient.get_preset_sample`."""
        return await self._request_bytes("GET", f"/v1/presets/{_q(preset_id)}/sample/{_q(name)}")

    async def list_preset_suggestion_models(
        self, *, project_id: str | None = None, session_token: str | None = None
    ) -> SuggestionModelsResponse:
        """List models available for preset suggestions."""
        _check_session_token(session_token)
        payload = await self._request_json(
            "GET", "/v1/preset-suggestions", token=session_token, extra_headers=_project_selection_header(project_id)
        )
        return SuggestionModelsResponse.from_dict(_expect_object(payload, "preset suggestion models"))

    async def get_saved_preset_suggestion_baseline(
        self, preset_id: str | UUID, *, project_id: str | None = None, session_token: str | None = None
    ) -> SavedSuggestionBaselineResponse:
        """Read a saved preset's revision and fingerprint for a suggestion."""
        _check_session_token(session_token)
        payload = await self._request_json(
            "GET",
            f"/v1/preset-suggestions/saved-presets/{_q(preset_id)}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return SavedSuggestionBaselineResponse.from_dict(_expect_object(payload, "preset suggestion baseline"))

    async def suggest_preset(
        self,
        body: PresetSuggestionRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> PresetSuggestionDraftResponse:
        """Generate a validated preset draft from completed job samples."""
        _check_session_token(session_token)
        payload = await self._request_json(
            "POST",
            "/v1/preset-suggestions",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return PresetSuggestionDraftResponse.from_dict(_expect_object(payload, "preset suggestion"))

    async def list_saved_presets(
        self,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListSavedPresetsResponse:
        """Async equivalent of :meth:`XbergClient.list_saved_presets`."""
        payload = await self._request_json("GET", _SAVED_PRESETS_PATH, params=_pagination(limit, offset))
        return ListSavedPresetsResponse.from_dict(_expect_object(payload, "saved preset list"))

    async def create_saved_preset(
        self,
        body: CreateSavedPresetRequest | Mapping[str, Any],
    ) -> CreateSavedPresetResponse:
        """Async equivalent of :meth:`XbergClient.create_saved_preset`."""
        payload = await self._request_json("POST", _SAVED_PRESETS_PATH, json_body=_coerce_body(body))
        return CreateSavedPresetResponse.from_dict(_expect_object(payload, "saved preset"))

    async def get_saved_preset(self, preset_id: str | UUID) -> SavedPresetDetail:
        """Async equivalent of :meth:`XbergClient.get_saved_preset`."""
        payload = await self._request_json("GET", f"{_SAVED_PRESETS_PATH}/{_q(preset_id)}")
        return SavedPresetDetail.from_dict(_expect_object(payload, "saved preset"))

    async def update_saved_preset(
        self,
        preset_id: str | UUID,
        body: UpdateSavedPresetRequest | Mapping[str, Any],
    ) -> UpdateSavedPresetResponse:
        """Async equivalent of :meth:`XbergClient.update_saved_preset`."""
        payload = await self._request_json(
            "PATCH", f"{_SAVED_PRESETS_PATH}/{_q(preset_id)}", json_body=_coerce_body(body)
        )
        return UpdateSavedPresetResponse.from_dict(_expect_object(payload, "saved preset"))

    async def delete_saved_preset(self, preset_id: str | UUID) -> None:
        """Async equivalent of :meth:`XbergClient.delete_saved_preset`."""
        await self._request_json("DELETE", f"{_SAVED_PRESETS_PATH}/{_q(preset_id)}")

    async def list_auto_tune_jobs(
        self,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListAutoTuneJobsResponse:
        """Async equivalent of :meth:`XbergClient.list_auto_tune_jobs`."""
        payload = await self._request_json("GET", _AUTO_TUNE_PATH, params=_pagination(limit, offset))
        return ListAutoTuneJobsResponse.from_dict(_expect_object(payload, "auto-tune job list"))

    async def submit_auto_tune(
        self,
        request: CreateAutoTuneJobRequest | Mapping[str, Any],
        files: Iterable[FileInput],
    ) -> CreateAutoTuneJobResponse:
        """Async equivalent of :meth:`XbergClient.submit_auto_tune`."""
        materialized = list(files)
        if not materialized:
            raise XbergError("submit_auto_tune called with no files", status_code=None)
        payload = await self._request_json(
            "POST",
            _AUTO_TUNE_PATH,
            files=_multipart_files(materialized),
            data=_auto_tune_multipart_data(request),
        )
        return CreateAutoTuneJobResponse.from_dict(_expect_object(payload, "auto-tune job"))

    async def get_auto_tune_capabilities(self) -> AutoTuneCapabilitiesResponse:
        """Async equivalent of :meth:`XbergClient.get_auto_tune_capabilities`."""
        payload = await self._request_json("GET", f"{_AUTO_TUNE_PATH}/capabilities")
        return AutoTuneCapabilitiesResponse.from_dict(_expect_object(payload, "auto-tune capabilities"))

    async def get_auto_tune_status(self, auto_tune_job_id: str) -> AutoTuneJobStatus:
        """Async equivalent of :meth:`XbergClient.get_auto_tune_status`."""
        payload = await self._request_json("GET", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}")
        return AutoTuneJobStatus.from_dict(_expect_object(payload, "auto-tune status"))

    async def delete_auto_tune_job(self, auto_tune_job_id: str) -> None:
        """Async equivalent of :meth:`XbergClient.delete_auto_tune_job`."""
        await self._request_json("DELETE", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}")

    async def promote_auto_tune_profile(
        self,
        auto_tune_job_id: str,
        body: PromoteProfileRequest | Mapping[str, Any],
    ) -> TuningProfileDetail:
        """Async equivalent of :meth:`XbergClient.promote_auto_tune_profile`."""
        payload = await self._request_json(
            "POST", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}/promote", json_body=_coerce_body(body)
        )
        return TuningProfileDetail.from_dict(_expect_object(payload, "tuning profile"))

    async def get_auto_tune_result(self, auto_tune_job_id: str) -> AutoTuneResult:
        """Async equivalent of :meth:`XbergClient.get_auto_tune_result`."""
        payload = await self._request_json("GET", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}/result")
        return AutoTuneResult.from_dict(_expect_object(payload, "auto-tune result"))

    async def list_tuning_profiles(
        self,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListTuningProfilesResponse:
        """Async equivalent of :meth:`XbergClient.list_tuning_profiles`."""
        payload = await self._request_json("GET", _TUNING_PROFILES_PATH, params=_pagination(limit, offset))
        return ListTuningProfilesResponse.from_dict(_expect_object(payload, "tuning profile list"))

    async def get_tuning_profile(self, profile_id: str) -> TuningProfileDetail:
        """Async equivalent of :meth:`XbergClient.get_tuning_profile`."""
        payload = await self._request_json("GET", f"{_TUNING_PROFILES_PATH}/{_q(profile_id)}")
        return TuningProfileDetail.from_dict(_expect_object(payload, "tuning profile"))

    async def delete_tuning_profile(self, profile_id: str) -> None:
        """Async equivalent of :meth:`XbergClient.delete_tuning_profile`."""
        await self._request_json("DELETE", f"{_TUNING_PROFILES_PATH}/{_q(profile_id)}")

    async def stop_auto_tune_job(self, auto_tune_job_id: str) -> None:
        """Async equivalent of :meth:`XbergClient.stop_auto_tune_job`."""
        await self._request_json("POST", f"{_AUTO_TUNE_PATH}/{_q(auto_tune_job_id)}/stop")

    async def list_managed_embedding_presets(
        self, *, project_id: str | None = None
    ) -> ListManagedEmbeddingPresetsResponse:
        """Async equivalent of :meth:`XbergClient.list_managed_embedding_presets`."""
        payload = await self._request_json(
            "GET", "/v1/rag/embedding-presets", extra_headers=await self._rag_project_header(project_id)
        )
        return ListManagedEmbeddingPresetsResponse.from_dict(_expect_object(payload, "embedding preset list"))

    async def presign_upload(self, body: PresignUploadRequest | Mapping[str, Any]) -> PresignUploadResponse:
        """Async equivalent of :meth:`XbergClient.presign_upload`."""
        payload = await self._request_json("POST", "/v1/uploads/presign", json_body=_coerce_body(body))
        return PresignUploadResponse.from_dict(_expect_object(payload, "presign upload"))

    async def confirm_upload(self, body: ConfirmUploadRequest | Mapping[str, Any]) -> ConfirmUploadResponse:
        """Async equivalent of :meth:`XbergClient.confirm_upload`."""
        payload = await self._request_json("POST", "/v1/uploads/confirm", json_body=_coerce_body(body))
        return ConfirmUploadResponse.from_dict(_expect_object(payload, "confirm upload"))

    async def usage(self, *, params: Mapping[str, Any] | None = None) -> Any:
        """Async equivalent of :meth:`XbergClient.usage`."""
        return await self._request_json("GET", "/v1/usage", params=params)

    async def get_job_page_inventory(self, job_id: str, *, project_id: str | None = None) -> JobPageInventory:
        """List stored one-based page image numbers for an extraction job."""
        if project_id is not None and not project_id.strip():
            raise ValueError("project ID must not be blank")
        payload = await self._request_json(
            "GET",
            f"/v1/jobs/{_q(job_id)}/pages",
            params=_query_params(project_id=project_id),
            omit_project_header=project_id is not None,
        )
        return JobPageInventory.from_dict(_expect_object(payload, "job page inventory"))

    async def get_job_page(self, job_id: str, page_number: int, *, project_id: str | None = None) -> bytes:
        """Async equivalent of :meth:`XbergClient.get_job_page`."""
        return await self._request_bytes(
            "GET",
            f"/v1/jobs/{_q(job_id)}/pages/{_q(page_number)}",
            project_id=project_id,
            omit_project_header=project_id is not None,
        )

    async def get_classification_capabilities(
        self, *, session_token: str, project_id: str | None = None
    ) -> ClassificationCapabilities:
        """List Pro classification providers for the project selected by a signed session."""
        _check_session_token(session_token, required=True)
        self._require_known_pro_tier("get_classification_capabilities")
        if project_id is not None and not project_id.strip():
            raise ValueError("project ID must not be blank")
        payload = await self._request_json(
            "GET",
            f"{_ENRICH_PATH}/classification-capabilities",
            token=session_token,
            params=_query_params(project_id=project_id),
            omit_project_header=True,
        )
        return ClassificationCapabilities.from_dict(_expect_object(payload, "classification capabilities"))

    async def get_captioning_capabilities(
        self, *, session_token: str, project_id: str | None = None
    ) -> ClassificationCapabilities:
        """List Pro captioning providers for the project selected by a signed session."""
        _check_session_token(session_token, required=True)
        self._require_known_pro_tier("get_captioning_capabilities")
        if project_id is not None and not project_id.strip():
            raise ValueError("project ID must not be blank")
        payload = await self._request_json(
            "GET",
            f"{_ENRICH_PATH}/captioning-capabilities",
            token=session_token,
            params=_query_params(project_id=project_id),
            omit_project_header=True,
        )
        return ClassificationCapabilities.from_dict(_expect_object(payload, "captioning capabilities"))

    async def get_text_redaction_capabilities(
        self, *, session_token: str, project_id: str | None = None
    ) -> TextRedactionCapabilities:
        """Check standalone text redaction with a signed Pro or Enterprise session."""
        _check_session_token(session_token, required=True)
        payload = await self._request_json(
            "GET", _REDACTION_PATH, token=session_token, extra_headers=_project_selection_header(project_id)
        )
        return TextRedactionCapabilities.from_dict(_expect_object(payload, "text redaction capabilities"))

    async def redact_text(
        self,
        body: RedactTextRequest | Mapping[str, Any],
        *,
        session_token: str | None = None,
        project_id: str | None = None,
    ) -> RedactTextResponse:
        """Redact text on Pro or Enterprise with the configured API key or a signed session."""
        _check_session_token(session_token)
        headers = _project_selection_header(project_id)
        if session_token is not None:
            headers["X-Xberg-Redaction-Mode"] = "signed-session"
        payload = await self._request_json(
            "POST",
            _REDACTION_PATH,
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=headers,
        )
        return RedactTextResponse.from_dict(_expect_object(payload, "redacted text"))

    async def submit_enrich(
        self, body: EnrichTextRequest | Mapping[str, Any], *, project_id: str | None = None
    ) -> EnrichJobSubmitted:
        """Async equivalent of :meth:`XbergClient.submit_enrich`."""
        payload = await self._request_json("POST", _ENRICH_PATH, json_body=_coerce_body(body), project_id=project_id)
        return EnrichJobSubmitted.from_dict(_expect_object(payload, "enrich submission"))

    async def get_enrich_status(self, job_id: str, *, project_id: str | None = None) -> EnrichJobStatus:
        """Async equivalent of :meth:`XbergClient.get_enrich_status`."""
        return _parse_enrich_status(
            await self._request_json("GET", f"{_ENRICH_PATH}/{_q(job_id)}", project_id=project_id)
        )

    async def stream_crawl_events(
        self, crawl_job_id: str, *, project_id: str | None = None
    ) -> AsyncGenerator[CrawlEvent, None]:
        """Async equivalent of :meth:`XbergClient.stream_crawl_events`.

        An async generator: consume it with ``async for``. Same guarantees as
        the sync form -- nothing is requested until iteration begins, and the
        response body is closed when iteration ends however it ends.
        """
        decoder = _SSEDecoder()
        path = f"/v1/crawl-jobs/{_q(crawl_job_id)}/events"
        async with self._request_stream("GET", path, accept=_SSE_ACCEPT, project_id=project_id) as response:
            async for chunk in response.aiter_bytes():
                for payload in decoder.feed_bytes(chunk):
                    yield _parse_crawl_event(payload)

    # -- Enterprise health -------------------------------------------------

    async def enterprise_healthz(self) -> EnterpriseHealth:
        """Enterprise only: async equivalent of :meth:`XbergClient.enterprise_healthz`."""
        await self._require_tier("enterprise", "enterprise_healthz")
        return _parse_enterprise_health(await self._request_json("GET", "/healthz"))

    # -- Pro-only surface --------------------------------------------------

    async def pro_healthz(self) -> ProHealthResponse:
        """Pro only: async equivalent of :meth:`XbergClient.pro_healthz`."""
        await self._require_tier("pro", "pro_healthz")
        payload = await self._request_json("GET", "/healthz")
        return _parse_pro_health(payload)

    async def auth_config(self) -> Any:
        """Pro only: async equivalent of :meth:`XbergClient.auth_config`."""
        await self._require_tier("pro", "auth_config")
        return await self._request_json("GET", "/auth/config")

    async def login(self, body: Mapping[str, Any]) -> Any:
        """Pro only: async equivalent of :meth:`XbergClient.login`."""
        await self._require_tier("pro", "login")
        return await self._request_json("POST", "/auth/login", json_body=body)

    async def get_rag_config(self, project_id: str) -> Any:
        """Pro only: async equivalent of :meth:`XbergClient.get_rag_config`."""
        await self._require_tier("pro", "get_rag_config")
        return await self._request_json("GET", f"/v1/projects/{_q(project_id)}/rag-config")

    async def set_rag_config(self, project_id: str, body: Mapping[str, Any]) -> Any:
        """Pro only: async equivalent of :meth:`XbergClient.set_rag_config`."""
        await self._require_tier("pro", "set_rag_config")
        return await self._request_json("PUT", f"/v1/projects/{_q(project_id)}/rag-config", json_body=body)

    async def get_license_info(self) -> LicenseInfoResponse:
        """Pro only: async equivalent of :meth:`XbergClient.get_license_info`."""
        await self._require_tier("pro", "get_license_info")
        payload = await self._request_json("GET", "/v1/license")
        return LicenseInfoResponse.from_dict(_expect_object(payload, "license"))

    async def put_local_upload(self, project_id: str, token: str, content: bytes) -> None:
        """Pro only: async equivalent of :meth:`XbergClient.put_local_upload`."""
        await self._require_tier("pro", "put_local_upload")
        await self._request_json(
            "PUT",
            f"/v1/uploads/local/{_q(project_id)}/{_q(token)}",
            content=content,
        )

    # -- Pro-only control plane (projects, API keys, integrations) ---------

    async def list_projects(self, *, limit: int | None = None, offset: int | None = None) -> ListProjectsResponse:
        """Async equivalent of :meth:`XbergClient.list_projects`."""
        await self._require_tier("pro", "list_projects")
        payload = await self._request_json("GET", "/v1/projects", params=_pagination(limit, offset))
        return ListProjectsResponse.from_dict(_expect_object(payload, "project list"))

    async def create_project(self, body: CreateProjectRequest | Mapping[str, Any]) -> ProjectResponse:
        """Async equivalent of :meth:`XbergClient.create_project`."""
        await self._require_tier("pro", "create_project")
        payload = await self._request_json("POST", "/v1/projects", json_body=_coerce_body(body))
        return ProjectResponse.from_dict(_expect_object(payload, "project"))

    async def pro_invite_user(
        self, project_id: str, body: ProCreateInvitationRequest | Mapping[str, Any], *, session_token: str
    ) -> ProCreateInvitationResponse:
        """Pro Standard: invite a verified email with a signed human session. Deliver the returned token privately."""
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_invite_user")
        payload = await self._request_json(
            "POST",
            f"/v1/projects/{_q(project_id)}/invitations",
            json_body=_coerce_body(body),
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )
        return ProCreateInvitationResponse.from_dict(_expect_object(payload, "project invitation"))

    async def pro_revoke_invitation(self, project_id: str, invitation_id: str, *, session_token: str) -> None:
        """Pro Standard: revoke a pending project invitation with a signed human session."""
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_revoke_invitation")
        await self._request_json(
            "DELETE",
            f"/v1/projects/{_q(project_id)}/invitations/{_q(invitation_id)}",
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )

    async def pro_accept_invitation(
        self,
        body: ProAcceptInvitationRequest | Mapping[str, Any],
        *,
        session_token: str,
        project_id: str | None = None,
    ) -> ProMemberResponse:
        """Pro Standard: accept an invitation with the recipient's verified human session.

        Omit ``project_id`` to let the invitation select its project, even when the recipient has no membership yet.
        """
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_accept_invitation")
        payload = await self._request_json(
            "POST",
            _PRO_ACCEPT_INVITATION_PATH,
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            omit_project_header=project_id is None,
            one_time_write=True,
        )
        return ProMemberResponse.from_dict(_expect_object(payload, "project membership"))

    async def pro_list_members(
        self, project_id: str, *, session_token: str, limit: int | None = None, offset: int | None = None
    ) -> ProListMembersResponse:
        """Pro Standard: list a project's members with a signed human session (paginated)."""
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_list_members")
        payload = await self._request_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/members",
            params=_pagination(limit, offset),
            token=session_token,
            omit_project_header=True,
        )
        return ProListMembersResponse.from_dict(_expect_object(payload, "project member list"))

    async def pro_remove_member(self, project_id: str, membership_id: str, *, session_token: str) -> None:
        """Pro Standard: remove an ordinary teammate's exact membership (not user) ID with a signed owner session.

        A teammate who still owns a room raises :class:`ConflictError` (409); transfer the rooms first.
        """
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_remove_member")
        await self._request_json(
            "DELETE",
            f"/v1/projects/{_q(project_id)}/members/{_q(membership_id)}",
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )

    async def pro_list_project_roles(
        self, project_id: str, *, session_token: str, limit: int | None = None, offset: int | None = None
    ) -> ProListProjectRolesResponse:
        """Pro Standard: list a project's custom roles with a signed owner session (paginated)."""
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_list_project_roles")
        payload = await self._request_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/roles",
            params=_pagination(limit, offset),
            token=session_token,
            omit_project_header=True,
        )
        return ProListProjectRolesResponse.from_dict(_expect_object(payload, "project role list"))

    async def pro_create_project_role(
        self, project_id: str, body: ProCreateProjectRoleRequest | Mapping[str, Any], *, session_token: str
    ) -> ProProjectRoleResponse:
        """Pro Standard: create a custom role with a signed owner session. It may grant only ``data_room.read``.

        A role name already in use raises :class:`ConflictError` (409).
        """
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_create_project_role")
        payload = await self._request_json(
            "POST",
            f"/v1/projects/{_q(project_id)}/roles",
            json_body=_coerce_body(body),
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )
        return ProProjectRoleResponse.from_dict(_expect_object(payload, "project role"))

    async def pro_create_role_bound_api_key(
        self, project_id: str, body: ProCreateRoleBoundApiKeyRequest | Mapping[str, Any], *, session_token: str
    ) -> CreateApiKeyResponse:
        """Pro Standard: mint an API key limited to a custom role with a signed owner session.

        Pro requires an explicit ``read`` scope. The plaintext ``key`` is returned exactly once, in this response.
        """
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_create_role_bound_api_key")
        payload = await self._request_json(
            "POST",
            f"/v1/projects/{_q(project_id)}/api-keys/role-bound",
            json_body=_coerce_body(body),
            token=session_token,
            omit_project_header=True,
            one_time_write=True,
        )
        return CreateApiKeyResponse.from_dict(_expect_object(payload, "role-bound API key"))

    async def pro_list_invitations(
        self, project_id: str, *, session_token: str, limit: int | None = None, offset: int | None = None
    ) -> ProListInvitationsResponse:
        """Pro Standard: list a project's pending invitations, without their tokens, with a signed human session."""
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_list_invitations")
        payload = await self._request_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/invitations",
            params=_pagination(limit, offset),
            token=session_token,
            omit_project_header=True,
        )
        return ProListInvitationsResponse.from_dict(_expect_object(payload, "project invitation list"))

    async def pro_get_invitation_capabilities(
        self, project_id: str, *, session_token: str
    ) -> ProjectInvitationCapabilitiesResponse:
        """Pro Standard: check whether the signed-in account can invite project teammates, and with which roles."""
        _check_session_token(session_token, required=True)
        await self._require_tier("pro", "pro_get_invitation_capabilities")
        payload = await self._request_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/invitations/capabilities",
            token=session_token,
            omit_project_header=True,
        )
        return ProjectInvitationCapabilitiesResponse.from_dict(_expect_object(payload, "invitation capabilities"))

    async def pro_get_project(self, project_id: str) -> ProjectResponse:
        """Async equivalent of :meth:`XbergClient.pro_get_project`."""
        await self._require_tier("pro", "pro_get_project")
        payload = await self._request_json("GET", f"/v1/projects/{_q(project_id)}")
        return ProjectResponse.from_dict(_expect_object(payload, "project"))

    async def pro_update_project(
        self, project_id: str, body: ProUpdateProjectRequest | Mapping[str, Any]
    ) -> ProjectResponse:
        """Async equivalent of :meth:`XbergClient.pro_update_project`."""
        await self._require_tier("pro", "pro_update_project")
        payload = await self._request_json("PATCH", f"/v1/projects/{_q(project_id)}", json_body=_coerce_body(body))
        return ProjectResponse.from_dict(_expect_object(payload, "project"))

    async def pro_delete_project(self, project_id: str) -> None:
        """Async equivalent of :meth:`XbergClient.pro_delete_project`."""
        await self._require_tier("pro", "pro_delete_project")
        await self._request_json("DELETE", f"/v1/projects/{_q(project_id)}")

    async def get_project_extraction_config(self, project_id: str) -> ProjectExtractionConfigResponse:
        """Async equivalent of :meth:`XbergClient.get_project_extraction_config`."""
        await self._require_tier("enterprise", "get_project_extraction_config")
        payload = await self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/extraction-config", extra_headers={"X-Project-ID": project_id}
        )
        return ProjectExtractionConfigResponse.from_dict(_expect_object(payload, "project extraction config"))

    async def set_project_extraction_config(
        self, project_id: str, body: ExtractionConfig | Mapping[str, Any]
    ) -> ProjectExtractionConfigResponse:
        """Async equivalent of :meth:`XbergClient.set_project_extraction_config`."""
        await self._require_tier("enterprise", "set_project_extraction_config")
        payload = await self._request_json(
            "PUT",
            f"/v1/projects/{_q(project_id)}/extraction-config",
            extra_headers={"X-Project-ID": project_id},
            json_body=_coerce_body(body),
        )
        return ProjectExtractionConfigResponse.from_dict(_expect_object(payload, "project extraction config"))

    async def clear_project_extraction_config(self, project_id: str) -> None:
        """Async equivalent of :meth:`XbergClient.clear_project_extraction_config`."""
        await self._require_tier("enterprise", "clear_project_extraction_config")
        await self._request_json(
            "DELETE", f"/v1/projects/{_q(project_id)}/extraction-config", extra_headers={"X-Project-ID": project_id}
        )

    async def list_api_keys(
        self,
        project_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListApiKeysResponse:
        """Async equivalent of :meth:`XbergClient.list_api_keys`."""
        await self._require_tier("pro", "list_api_keys")
        payload = await self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/api-keys", params=_pagination(limit, offset)
        )
        return ListApiKeysResponse.from_dict(_expect_object(payload, "API key list"))

    async def create_api_key(
        self,
        project_id: str,
        body: CreateApiKeyRequest | Mapping[str, Any],
    ) -> CreateApiKeyResponse:
        """Async equivalent of :meth:`XbergClient.create_api_key`."""
        await self._require_tier("pro", "create_api_key")
        payload = await self._request_json(
            "POST", f"/v1/projects/{_q(project_id)}/api-keys", json_body=_coerce_body(body)
        )
        return CreateApiKeyResponse.from_dict(_expect_object(payload, "API key"))

    async def revoke_api_key(self, project_id: str, key_id: str) -> None:
        """Async equivalent of :meth:`XbergClient.revoke_api_key`."""
        await self._require_tier("pro", "revoke_api_key")
        await self._request_json("DELETE", f"/v1/projects/{_q(project_id)}/api-keys/{_q(key_id)}")

    async def list_integrations(
        self,
        project_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListIntegrationsResponse:
        """Async equivalent of :meth:`XbergClient.list_integrations`."""
        await self._require_tier("pro", "list_integrations")
        payload = await self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations", params=_pagination(limit, offset)
        )
        return ListIntegrationsResponse.from_dict(_expect_object(payload, "integration list"))

    async def create_integration(
        self,
        project_id: str,
        body: CreateIntegrationRequest | Mapping[str, Any],
    ) -> IntegrationResponse:
        """Async equivalent of :meth:`XbergClient.create_integration`."""
        await self._require_tier("pro", "create_integration")
        payload = await self._request_json(
            "POST", f"/v1/projects/{_q(project_id)}/integrations", json_body=_coerce_body(body)
        )
        return IntegrationResponse.from_dict(_expect_object(payload, "integration"))

    async def get_integration(self, project_id: str, integration_id: str) -> IntegrationResponse:
        """Async equivalent of :meth:`XbergClient.get_integration`."""
        await self._require_tier("pro", "get_integration")
        payload = await self._request_json("GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}")
        return IntegrationResponse.from_dict(_expect_object(payload, "integration"))

    async def get_integration_sync(self, project_id: str, integration_id: str) -> IntegrationSyncResponse:
        """Async equivalent of :meth:`XbergClient.get_integration_sync`."""
        await self._require_tier("pro", "get_integration_sync")
        payload = await self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync"
        )
        return IntegrationSyncResponse.from_dict(_expect_object(payload, "integration synchronization"))

    async def set_integration_sync(
        self, project_id: str, integration_id: str, body: SetIntegrationSyncRequest | Mapping[str, Any]
    ) -> None:
        """Async equivalent of :meth:`XbergClient.set_integration_sync`."""
        await self._require_tier("pro", "set_integration_sync")
        await self._request_json(
            "PUT", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync", json_body=_coerce_body(body)
        )

    async def bind_integration_rag_target(
        self, project_id: str, integration_id: str, body: BindIntegrationRagTargetRequest | Mapping[str, Any]
    ) -> None:
        """Pro only: permanently bind an S3 integration to a managed RAG collection."""
        await self._require_tier("pro", "bind_integration_rag_target")
        await self._request_json(
            "PUT",
            f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync/rag-target",
            json_body=_coerce_body(body),
        )

    async def delete_integration(self, project_id: str, integration_id: str) -> None:
        """Async equivalent of :meth:`XbergClient.delete_integration`."""
        await self._require_tier("pro", "delete_integration")
        await self._request_json("DELETE", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}")

    async def connect_integration(self, project_id: str, integration_id: str) -> BeginOAuthResponse:
        """Async equivalent of :meth:`XbergClient.connect_integration`."""
        await self._require_tier("pro", "connect_integration")
        payload = await self._request_json(
            "POST", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/connect"
        )
        return BeginOAuthResponse.from_dict(_expect_object(payload, "OAuth connect"))

    async def disconnect_integration(self, project_id: str, integration_id: str) -> None:
        """Async equivalent of :meth:`XbergClient.disconnect_integration`."""
        await self._require_tier("pro", "disconnect_integration")
        await self._request_json("POST", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/disconnect")

    async def list_integration_documents(
        self,
        project_id: str,
        integration_id: str,
        *,
        mime_types: str | None = None,
        folder_id: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListDocumentsResponse:
        """Async equivalent of :meth:`XbergClient.list_integration_documents`."""
        await self._require_tier("pro", "list_integration_documents")
        params = _query_params(mime_types=mime_types, folder_id=folder_id, limit=limit, offset=offset)
        payload = await self._request_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/documents", params=params
        )
        return ListDocumentsResponse.from_dict(_expect_object(payload, "integration document list"))

    async def fetch_integration_document(self, project_id: str, integration_id: str, document_id: str) -> bytes:
        """Async equivalent of :meth:`XbergClient.fetch_integration_document`."""
        await self._require_tier("pro", "fetch_integration_document")
        return await self._request_bytes(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/documents/{_q(document_id)}"
        )

    # -- Enterprise-only surface ------------------------------------------

    async def _request_control(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        known_tier = self._target or self._probed_tier
        if known_tier is not None:
            self._require_tier_or_raise(known_tier, "enterprise", "backend operation")
        return await self._request(method, path, control_plane=True, **kwargs)

    async def _request_control_json(self, method: str, path: str, **kwargs: Any) -> Any:
        response = await self._request_control(method, path, **kwargs)
        raise_for_status(response)
        return _backend_json(response)

    async def _request_control_bytes(self, method: str, path: str, **kwargs: Any) -> bytes:
        response = await self._request_control(method, path, **kwargs)
        raise_for_status(response)
        return response.content

    async def _request_control_none(self, method: str, path: str, **kwargs: Any) -> None:
        response = await self._request_control(method, path, **kwargs)
        raise_for_status(response)

    async def _request_control_redirect(self, method: str, path: str, **kwargs: Any) -> str:
        response = await self._request_control(method, path, **kwargs)
        if response.status_code != 303 or not response.headers.get("Location"):
            raise_for_status(response)
            raise XbergError("OAuth callback did not return a redirect location", status_code=response.status_code)
        return response.headers["Location"]

    async def delete_account(self) -> None:
        """Enterprise backend: Delete the authenticated user's account and all associated data (``DELETE /auth/account``)."""
        await self._request_control_none("DELETE", "/auth/account")

    async def get_auth_config(self) -> BackendAuthConfigResponse:
        """Enterprise backend: `GET /auth/config`: which auth methods this instance accepts. (``GET /auth/config``)."""
        payload = await self._request_control_json("GET", "/auth/config", public=True)
        return BackendAuthConfigResponse.from_dict(_expect_object(payload, "get_auth_config"))

    async def rebind_session_project(
        self, body: BackendRebindProjectRequest | Mapping[str, Any], *, session_token: str
    ) -> BackendRebindProjectResponse:
        """Exchange an original Enterprise session for one with a new default project and the same expiry."""
        _check_session_token(session_token, required=True)
        payload = await self._request_control_json(
            "POST", "/auth/session/project", json_body=_coerce_body(body), token=session_token, omit_project_header=True
        )
        return BackendRebindProjectResponse.from_dict(_expect_object(payload, "replacement session"))

    async def get_user_profile(self) -> BackendUserProfileResponse:
        """Enterprise backend: Get the authenticated user's durable profile (``GET /auth/profile``)."""
        payload = await self._request_control_json("GET", "/auth/profile")
        return BackendUserProfileResponse.from_dict(_expect_object(payload, "get_user_profile"))

    async def update_user_profile(
        self, body: BackendUpdateUserProfileRequest | Mapping[str, Any]
    ) -> BackendUserProfileResponse:
        """Enterprise backend: Update the authenticated user's display name (``PATCH /auth/profile``)."""
        payload = await self._request_control_json("PATCH", "/auth/profile", json_body=_coerce_body(body))
        return BackendUserProfileResponse.from_dict(_expect_object(payload, "update_user_profile"))

    async def backend_login(self, body: BackendLoginRequest | Mapping[str, Any]) -> BackendLoginResponse:
        """Enterprise backend: Authenticate with an OIDC ID token and receive a backend JWT (``POST /auth/login``)."""
        payload = await self._request_control_json("POST", "/auth/login", json_body=_coerce_body(body), public=True)
        return BackendLoginResponse.from_dict(_expect_object(payload, "login"))

    async def healthz(self) -> BackendHealthResponse:
        """Enterprise backend: Liveness probe - returns 200 if the process is running (``GET /healthz``)."""
        payload = await self._request_control_json("GET", "/healthz", public=True)
        return BackendHealthResponse.from_dict(_expect_object(payload, "healthz"))

    async def readyz(self) -> BackendReadinessResponse:
        """Enterprise backend: Readiness probe - returns 200 if the service can handle traffic (``GET /readyz``)."""
        payload = await self._request_control_json("GET", "/readyz", public=True)
        return BackendReadinessResponse.from_dict(_expect_object(payload, "readyz"))

    async def accept_invitation(
        self, body: BackendAcceptInvitationRequest | Mapping[str, Any]
    ) -> BackendMemberResponse:
        """Enterprise backend: Accept an invitation using a token (``POST /v1/invitations/accept``)."""
        payload = await self._request_control_json("POST", "/v1/invitations/accept", json_body=_coerce_body(body))
        return BackendMemberResponse.from_dict(_expect_object(payload, "accept_invitation"))

    async def oauth_callback(self, *, code: str, state: str) -> str:
        """Enterprise backend: OAuth callback handler (``GET /v1/oauth/callback``)."""
        return await self._request_control_redirect(
            "GET", "/v1/oauth/callback", params=_query_params(code=code, state=state), public=True
        )

    async def backend_list_projects(
        self, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListProjectsResponse:
        """Enterprise backend: List all projects for the authenticated user (``GET /v1/projects``)."""
        payload = await self._request_control_json(
            "GET", "/v1/projects", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListProjectsResponse.from_dict(_expect_object(payload, "list_projects"))

    async def backend_create_project(
        self, body: BackendCreateProjectRequest | Mapping[str, Any]
    ) -> BackendProjectResponse:
        """Enterprise backend: Create a new project (``POST /v1/projects``)."""
        payload = await self._request_control_json("POST", "/v1/projects", json_body=_coerce_body(body))
        return BackendProjectResponse.from_dict(_expect_object(payload, "create_project"))

    async def get_project(self, project_id: str) -> BackendProjectResponse:
        """Enterprise backend: Get project details by ID (``GET /v1/projects/{id}``)."""
        payload = await self._request_control_json("GET", f"/v1/projects/{_q(project_id)}")
        return BackendProjectResponse.from_dict(_expect_object(payload, "get_project"))

    async def delete_project(self, project_id: str, *, erase: bool | None = None) -> None:
        """Enterprise backend: Delete a project (``DELETE /v1/projects/{id}``)."""
        await self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}", params=_query_params(erase=erase))

    async def update_project(
        self, project_id: str, body: BackendUpdateProjectRequest | Mapping[str, Any]
    ) -> BackendProjectResponse:
        """Enterprise backend: Update project details (``PATCH /v1/projects/{id}``)."""
        payload = await self._request_control_json(
            "PATCH", f"/v1/projects/{_q(project_id)}", json_body=_coerce_body(body)
        )
        return BackendProjectResponse.from_dict(_expect_object(payload, "update_project"))

    async def get_analytics(self, project_id: str, *, start_date: str, end_date: str) -> BackendAnalyticsResponse:
        """Enterprise backend: Get analytics data for a project within a date range (``GET /v1/projects/{id}/analytics``)."""
        payload = await self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/analytics",
            params=_query_params(start_date=start_date, end_date=end_date),
        )
        return BackendAnalyticsResponse.from_dict(_expect_object(payload, "get_analytics"))

    async def backend_list_api_keys(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListApiKeysResponse:
        """Enterprise backend: List all API keys for a project (``GET /v1/projects/{id}/api-keys``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/api-keys", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListApiKeysResponse.from_dict(_expect_object(payload, "list_api_keys"))

    async def backend_create_api_key(
        self, project_id: str, body: BackendCreateApiKeyRequest | Mapping[str, Any]
    ) -> BackendCreateApiKeyResponse:
        """Enterprise backend: Create a new API key for a project (``POST /v1/projects/{id}/api-keys``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/api-keys", json_body=_coerce_body(body)
        )
        return BackendCreateApiKeyResponse.from_dict(_expect_object(payload, "create_api_key"))

    async def backend_create_role_bound_api_key(
        self, project_id: str, body: CreateRoleBoundApiKeyRequest | Mapping[str, Any]
    ) -> BackendCreateApiKeyResponse:
        """Enterprise backend: create an API key scoped to a project role."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/api-keys/role-bound", json_body=_coerce_body(body)
        )
        return BackendCreateApiKeyResponse.from_dict(_expect_object(payload, "role-bound API key"))

    async def backend_revoke_api_key(self, project_id: str, key_id: str) -> None:
        """Enterprise backend: Revoke an API key (``DELETE /v1/projects/{id}/api-keys/{key_id}``)."""
        await self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/api-keys/{_q(key_id)}")

    async def regenerate_api_key(self, project_id: str, key_id: str) -> BackendCreateApiKeyResponse:
        """Enterprise backend: Regenerate an API key (``POST /v1/projects/{id}/api-keys/{key_id}/regenerate``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/api-keys/{_q(key_id)}/regenerate"
        )
        return BackendCreateApiKeyResponse.from_dict(_expect_object(payload, "regenerate_api_key"))

    async def list_project_audit(
        self, project_id: str, *, action: str | None = None, limit: int | None = None, offset: int | None = None
    ) -> BackendListAuditEntriesResponse:
        """Enterprise backend: List a project's audit events, most recent first. (``GET /v1/projects/{id}/audit``)."""
        payload = await self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/audit",
            params=_query_params(action=action, limit=limit, offset=offset),
        )
        return BackendListAuditEntriesResponse.from_dict(_expect_object(payload, "list_project_audit"))

    async def backend_list_integrations(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListIntegrationsResponse:
        """Enterprise backend: List all integrations for a project (``GET /v1/projects/{id}/integrations``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListIntegrationsResponse.from_dict(_expect_object(payload, "list_integrations"))

    async def backend_create_integration(
        self, project_id: str, body: BackendCreateIntegrationRequest | Mapping[str, Any]
    ) -> BackendIntegrationResponse:
        """Enterprise backend: Create a new integration (``POST /v1/projects/{id}/integrations``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/integrations", json_body=_coerce_body(body)
        )
        return BackendIntegrationResponse.from_dict(_expect_object(payload, "create_integration"))

    async def backend_get_integration(self, project_id: str, integration_id: str) -> BackendIntegrationResponse:
        """Enterprise backend: Get a specific integration (``GET /v1/projects/{id}/integrations/{iid}``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}"
        )
        return BackendIntegrationResponse.from_dict(_expect_object(payload, "get_integration"))

    async def backend_delete_integration(self, project_id: str, integration_id: str) -> None:
        """Enterprise backend: Delete an integration (``DELETE /v1/projects/{id}/integrations/{iid}``)."""
        await self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}")

    async def oauth_connect(self, project_id: str, integration_id: str) -> BackendBeginConnectResponse:
        """Enterprise backend: Begin an OAuth authorization flow for an integration (owner-gated). (``POST /v1/projects/{id}/integrations/{iid}/connect``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/connect"
        )
        return BackendBeginConnectResponse.from_dict(_expect_object(payload, "oauth_connect"))

    async def backend_disconnect_integration(self, project_id: str, integration_id: str) -> None:
        """Enterprise backend: Disconnect an integration (revoke OAuth connection) (``POST /v1/projects/{id}/integrations/{iid}/disconnect``)."""
        await self._request_control_none(
            "POST", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/disconnect"
        )

    async def backend_list_integration_documents(
        self,
        project_id: str,
        integration_id: str,
        *,
        mime_types: str | None = None,
        folder_id: str | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> BackendListDocumentsResponse:
        """Enterprise backend: List documents in a connected integration (``GET /v1/projects/{id}/integrations/{iid}/documents``)."""
        payload = await self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/documents",
            params=_query_params(mime_types=mime_types, folder_id=folder_id, limit=limit, offset=offset),
        )
        return BackendListDocumentsResponse.from_dict(_expect_object(payload, "list_integration_documents"))

    async def backend_fetch_integration_document(self, project_id: str, integration_id: str, document_id: str) -> bytes:
        """Enterprise backend: Fetch a single document from a connected integration (``GET /v1/projects/{id}/integrations/{iid}/documents/{doc_id}``)."""
        return await self._request_control_bytes(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/documents/{_q(document_id)}"
        )

    async def backend_get_integration_sync(
        self, project_id: str, integration_id: str
    ) -> BackendIntegrationSyncResponse:
        """Enterprise backend: Report the durable synchronization state for one source integration (``GET /v1/projects/{id}/integrations/{iid}/sync``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync"
        )
        return BackendIntegrationSyncResponse.from_dict(_expect_object(payload, "get_integration_sync"))

    async def backend_set_integration_sync(
        self, project_id: str, integration_id: str, body: BackendSetIntegrationSyncRequest | Mapping[str, Any]
    ) -> None:
        """Enterprise backend: Enable or disable durable synchronization for one source integration (``PUT /v1/projects/{id}/integrations/{iid}/sync``)."""
        await self._request_control_none(
            "PUT", f"/v1/projects/{_q(project_id)}/integrations/{_q(integration_id)}/sync", json_body=_coerce_body(body)
        )

    async def list_invitations(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListInvitationsResponse:
        """Enterprise backend: List pending invitations for a project (``GET /v1/projects/{id}/invitations``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/invitations", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListInvitationsResponse.from_dict(_expect_object(payload, "list_invitations"))

    async def invite_user(
        self, project_id: str, body: BackendCreateInvitationRequest | Mapping[str, Any]
    ) -> BackendCreateInvitationResponse:
        """Enterprise backend: Create a project invitation (sends token for email delivery by frontend) (``POST /v1/projects/{id}/invitations``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/invitations", json_body=_coerce_body(body)
        )
        return BackendCreateInvitationResponse.from_dict(_expect_object(payload, "invite_user"))

    async def revoke_invitation(self, project_id: str, invitation_id: str) -> None:
        """Enterprise backend: Revoke a pending invitation (``DELETE /v1/projects/{id}/invitations/{inv_id}``)."""
        await self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/invitations/{_q(invitation_id)}")

    async def leave_project(self, project_id: str) -> None:
        """Enterprise backend: Self-service: caller leaves a project they belong to (``POST /v1/projects/{id}/leave``)."""
        await self._request_control_none("POST", f"/v1/projects/{_q(project_id)}/leave")

    async def list_members(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListMembersResponse:
        """Enterprise backend: List all members of a project (``GET /v1/projects/{id}/members``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/members", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListMembersResponse.from_dict(_expect_object(payload, "list_members"))

    async def remove_member(self, project_id: str, user_id: str) -> None:
        """Enterprise backend: Remove a member from a project (``DELETE /v1/projects/{id}/members/{user_id}``)."""
        await self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/members/{_q(user_id)}")

    async def update_member_role(
        self, project_id: str, user_id: str, body: BackendUpdateMemberRoleRequest | Mapping[str, Any]
    ) -> BackendMemberResponse:
        """Enterprise backend: Update a member's role in a project (``PATCH /v1/projects/{id}/members/{user_id}``)."""
        payload = await self._request_control_json(
            "PATCH", f"/v1/projects/{_q(project_id)}/members/{_q(user_id)}", json_body=_coerce_body(body)
        )
        return BackendMemberResponse.from_dict(_expect_object(payload, "update_member_role"))

    async def assign_project_role(
        self, project_id: str, user_id: str, body: BackendAssignProjectRoleRequest | Mapping[str, Any]
    ) -> None:
        """Enterprise backend: Replace the additive custom roles for an existing MEMBER project membership (``PATCH /v1/projects/{id}/members/{user_id}/custom-role``)."""
        await self._request_control_none(
            "PATCH", f"/v1/projects/{_q(project_id)}/members/{_q(user_id)}/custom-role", json_body=_coerce_body(body)
        )

    async def backend_get_rag_config(self, project_id: str) -> BackendRagConfigResponse:
        """Enterprise backend: Read a project's RAG configuration. (``GET /v1/projects/{id}/rag-config``)."""
        payload = await self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/rag-config")
        return BackendRagConfigResponse.from_dict(_expect_object(payload, "get_rag_config"))

    async def backend_set_rag_config(
        self, project_id: str, body: BackendSetRagConfigRequest | Mapping[str, Any]
    ) -> BackendRagConfigResponse:
        """Enterprise backend: Set a project's RAG configuration. (``PUT /v1/projects/{id}/rag-config``)."""
        payload = await self._request_control_json(
            "PUT", f"/v1/projects/{_q(project_id)}/rag-config", json_body=_coerce_body(body)
        )
        return BackendRagConfigResponse.from_dict(_expect_object(payload, "set_rag_config"))

    async def list_project_roles(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListProjectRolesResponse:
        """Enterprise backend: List the custom authorization roles configured for a project (``GET /v1/projects/{id}/roles``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/roles", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListProjectRolesResponse.from_dict(_expect_object(payload, "list_project_roles"))

    async def create_project_role(
        self, project_id: str, body: BackendCreateProjectRoleRequest | Mapping[str, Any]
    ) -> BackendProjectRoleResponse:
        """Enterprise backend: Create a custom project role with an explicit set of permissions (``POST /v1/projects/{id}/roles``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/roles", json_body=_coerce_body(body)
        )
        return BackendProjectRoleResponse.from_dict(_expect_object(payload, "create_project_role"))

    async def get_project_role(self, project_id: str, role_id: str) -> BackendProjectRoleResponse:
        """Enterprise backend: Retrieve one custom project role and its exact permission set (``GET /v1/projects/{id}/roles/{role_id}``)."""
        payload = await self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/roles/{_q(role_id)}")
        return BackendProjectRoleResponse.from_dict(_expect_object(payload, "get_project_role"))

    async def update_project_role(
        self, project_id: str, role_id: str, body: BackendUpdateProjectRoleRequest | Mapping[str, Any]
    ) -> BackendProjectRoleResponse:
        """Enterprise backend: Replace a custom project role's name, description, and permissions (``PATCH /v1/projects/{id}/roles/{role_id}``)."""
        payload = await self._request_control_json(
            "PATCH", f"/v1/projects/{_q(project_id)}/roles/{_q(role_id)}", json_body=_coerce_body(body)
        )
        return BackendProjectRoleResponse.from_dict(_expect_object(payload, "update_project_role"))

    async def delete_project_role(self, project_id: str, role_id: str) -> None:
        """Enterprise backend: Delete a custom project role and clear it from members and invitations (``DELETE /v1/projects/{id}/roles/{role_id}``)."""
        await self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/roles/{_q(role_id)}")

    async def list_saml_domains(self, project_id: str) -> list[BackendSamlDomainResponse]:
        """Enterprise backend: List project SAML discovery domains and their DNS verification state (``GET /v1/projects/{project_id}/saml/domains``)."""
        payload = await self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/saml/domains")
        return [
            BackendSamlDomainResponse.from_dict(_expect_object(item, "list_domains"))
            for item in _expect_list(payload, "list_domains")
        ]

    async def create_saml_domain(
        self, project_id: str, body: BackendSamlDomainRequest | Mapping[str, Any]
    ) -> BackendSamlDomainResponse:
        """Enterprise backend: Create a project SAML discovery domain with a DNS TXT verification challenge (``POST /v1/projects/{project_id}/saml/domains``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/saml/domains", json_body=_coerce_body(body)
        )
        return BackendSamlDomainResponse.from_dict(_expect_object(payload, "create_domain"))

    async def verify_saml_domain(self, project_id: str, domain: str) -> None:
        """Enterprise backend: Check the hosted DNS TXT challenge before enabling domain-based SAML discovery (``POST /v1/projects/{project_id}/saml/domains/{domain}/verify``)."""
        await self._request_control_none("POST", f"/v1/projects/{_q(project_id)}/saml/domains/{_q(domain)}/verify")

    async def list_saml_providers(self, project_id: str) -> list[BackendSamlProviderResponse]:
        """Enterprise backend: List the SAML identity providers configured for a project (``GET /v1/projects/{project_id}/saml/providers``)."""
        payload = await self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/saml/providers")
        return [
            BackendSamlProviderResponse.from_dict(_expect_object(item, "list_providers"))
            for item in _expect_list(payload, "list_providers")
        ]

    async def create_saml_provider(
        self, project_id: str, body: BackendSamlProviderRequest | Mapping[str, Any]
    ) -> BackendSamlProviderResponse:
        """Enterprise backend: Create a project SAML identity provider from uploaded metadata XML (``POST /v1/projects/{project_id}/saml/providers``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/saml/providers", json_body=_coerce_body(body)
        )
        return BackendSamlProviderResponse.from_dict(_expect_object(payload, "create_provider"))

    async def update_saml_provider(
        self, project_id: str, provider_id: str, body: BackendSamlProviderRequest | Mapping[str, Any]
    ) -> BackendSamlProviderResponse:
        """Enterprise backend: Replace a project SAML provider configuration and its signing metadata (``PUT /v1/projects/{project_id}/saml/providers/{provider_id}``)."""
        payload = await self._request_control_json(
            "PUT", f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}", json_body=_coerce_body(body)
        )
        return BackendSamlProviderResponse.from_dict(_expect_object(payload, "update_provider"))

    async def update_saml_attribute_mapping(
        self, project_id: str, provider_id: str, body: SamlAttributeMapping | Mapping[str, Any]
    ) -> BackendSamlProviderResponse:
        """Enterprise backend: replace a SAML provider's claim mapping."""
        payload = await self._request_control_json(
            "PATCH",
            f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}/attribute-mapping",
            json_body=_coerce_body(body),
        )
        return BackendSamlProviderResponse.from_dict(_expect_object(payload, "SAML provider"))

    async def start_saml_connection_test(self, project_id: str, provider_id: str) -> SamlConnectionTestStarted:
        """Enterprise backend: start a SAML connection test without authorizing a login."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}/test"
        )
        return SamlConnectionTestStarted.from_dict(_expect_object(payload, "SAML connection test"))

    async def get_saml_connection_test_status(
        self, project_id: str, provider_id: str, test_id: str
    ) -> SamlConnectionTestStatus:
        """Enterprise backend: fetch the status of an unexpired SAML connection test."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}/test/{_q(test_id)}"
        )
        return SamlConnectionTestStatus.from_dict(_expect_object(payload, "SAML connection test status"))

    async def delete_saml_provider(self, project_id: str, provider_id: str) -> None:
        """Enterprise backend: Delete a project SAML provider and its dependent domains and identities (``DELETE /v1/projects/{project_id}/saml/providers/{provider_id}``)."""
        await self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/saml/providers/{_q(provider_id)}")

    async def sandbox_extract(self, project_id: str, file: FileInput) -> BackendSandboxExtractResponse:
        """Enterprise backend: Extract a document in the sandbox (first page only) (``POST /v1/projects/{id}/sandbox/extract``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/sandbox/extract", files=_multipart_files([file])
        )
        return BackendSandboxExtractResponse.from_dict(_expect_object(payload, "sandbox_extract"))

    async def list_scim_connections(self, project_id: str) -> BackendListScimConnectionsResponse:
        """Enterprise backend: List the project's SCIM provisioning connections without client secrets (``GET /v1/projects/{id}/scim/connections``)."""
        payload = await self._request_control_json("GET", f"/v1/projects/{_q(project_id)}/scim/connections")
        return BackendListScimConnectionsResponse.from_dict(_expect_object(payload, "list_scim_connections"))

    async def create_scim_connection(
        self, project_id: str, body: BackendCreateScimConnectionRequest | Mapping[str, Any]
    ) -> BackendCreateScimConnectionResponse:
        """Enterprise backend: Create the project's SCIM provisioning connection; the client secret is returned once (``POST /v1/projects/{id}/scim/connections``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/scim/connections", json_body=_coerce_body(body)
        )
        return BackendCreateScimConnectionResponse.from_dict(_expect_object(payload, "create_scim_connection"))

    async def list_scim_admin_groups(self, project_id: str, connection_id: str) -> BackendListScimAdminGroupsResponse:
        """Enterprise backend: List provisioned SCIM groups and the project roles mapped to each (``GET /v1/projects/{id}/scim/connections/{connection_id}/groups``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/scim/connections/{_q(connection_id)}/groups"
        )
        return BackendListScimAdminGroupsResponse.from_dict(_expect_object(payload, "list_scim_admin_groups"))

    async def replace_scim_group_roles(
        self,
        project_id: str,
        connection_id: str,
        group_id: str,
        body: BackendReplaceScimGroupRolesRequest | Mapping[str, Any],
    ) -> None:
        """Enterprise backend: Replace the complete project-role mapping for one provisioned SCIM group (``PUT /v1/projects/{id}/scim/connections/{connection_id}/groups/{group_id}/roles``)."""
        await self._request_control_none(
            "PUT",
            f"/v1/projects/{_q(project_id)}/scim/connections/{_q(connection_id)}/groups/{_q(group_id)}/roles",
            json_body=_coerce_body(body),
        )

    async def revoke_scim_connection(self, project_id: str, connection_id: str) -> BackendScimConnectionResponse:
        """Enterprise backend: revoke SCIM credentials and tokens without changing provisioned members."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/scim/connections/{_q(connection_id)}/revoke"
        )
        return BackendScimConnectionResponse.from_dict(_expect_object(payload, "revoked SCIM connection"))

    async def rotate_scim_connection_secret(
        self, project_id: str, connection_id: str
    ) -> BackendCreateScimConnectionResponse:
        """Enterprise backend: Rotate a SCIM connection credential and revoke every token issued before it (``POST /v1/projects/{id}/scim/connections/{connection_id}/rotate``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/scim/connections/{_q(connection_id)}/rotate"
        )
        return BackendCreateScimConnectionResponse.from_dict(_expect_object(payload, "rotate_scim_connection_secret"))

    async def get_usage(self, project_id: str, *, start_date: str, end_date: str) -> BackendUsageResponse:
        """Enterprise backend: Get usage statistics for a project within a date range (``GET /v1/projects/{id}/usage``)."""
        payload = await self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/usage",
            params=_query_params(start_date=start_date, end_date=end_date),
        )
        return BackendUsageResponse.from_dict(_expect_object(payload, "get_usage"))

    async def list_webhooks(
        self, project_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListWebhooksResponse:
        """Enterprise backend: List all webhooks for a project (``GET /v1/projects/{id}/webhooks``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/webhooks", params=_query_params(limit=limit, offset=offset)
        )
        return BackendListWebhooksResponse.from_dict(_expect_object(payload, "list_webhooks"))

    async def create_webhook(
        self, project_id: str, body: BackendCreateWebhookRequest | Mapping[str, Any]
    ) -> BackendWebhookResponse:
        """Enterprise backend: Create a new webhook for a project (``POST /v1/projects/{id}/webhooks``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/webhooks", json_body=_coerce_body(body)
        )
        return BackendWebhookResponse.from_dict(_expect_object(payload, "create_webhook"))

    async def delete_webhook(self, project_id: str, webhook_id: str) -> None:
        """Enterprise backend: Delete a webhook (``DELETE /v1/projects/{id}/webhooks/{wh_id}``)."""
        await self._request_control_none("DELETE", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}")

    async def update_webhook(
        self, project_id: str, webhook_id: str, body: BackendUpdateWebhookRequest | Mapping[str, Any]
    ) -> BackendWebhookResponse:
        """Enterprise backend: Update a webhook's configuration (``PATCH /v1/projects/{id}/webhooks/{wh_id}``)."""
        payload = await self._request_control_json(
            "PATCH", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}", json_body=_coerce_body(body)
        )
        return BackendWebhookResponse.from_dict(_expect_object(payload, "update_webhook"))

    async def list_webhook_deliveries(
        self, project_id: str, webhook_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> BackendListWebhookDeliveriesResponse:
        """Enterprise backend: List delivery attempts recorded for a webhook. (``GET /v1/projects/{id}/webhooks/{wh_id}/deliveries``)."""
        payload = await self._request_control_json(
            "GET",
            f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}/deliveries",
            params=_query_params(limit=limit, offset=offset),
        )
        return BackendListWebhookDeliveriesResponse.from_dict(_expect_object(payload, "list_webhook_deliveries"))

    async def get_webhook_delivery(
        self, project_id: str, webhook_id: str, delivery_id: str
    ) -> BackendWebhookDeliveryDetailResponse:
        """Enterprise backend: Fetch bounded payload previews for one retained managed attempt. (``GET /v1/projects/{id}/webhooks/{wh_id}/deliveries/{delivery_id}``)."""
        payload = await self._request_control_json(
            "GET", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}/deliveries/{_q(delivery_id)}"
        )
        return BackendWebhookDeliveryDetailResponse.from_dict(_expect_object(payload, "get_webhook_delivery"))

    async def retry_webhook_delivery(
        self, project_id: str, webhook_id: str, delivery_id: str
    ) -> BackendRetryWebhookDeliveryResponse:
        """Enterprise backend: Manually retry one past delivery attempt. (``POST /v1/projects/{id}/webhooks/{wh_id}/deliveries/{delivery_id}/retry``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}/deliveries/{_q(delivery_id)}/retry"
        )
        return BackendRetryWebhookDeliveryResponse.from_dict(_expect_object(payload, "retry_webhook_delivery"))

    async def test_webhook(self, project_id: str, webhook_id: str) -> BackendWebhookTestResponse:
        """Enterprise backend: Send a test delivery to a webhook endpoint (``POST /v1/projects/{id}/webhooks/{wh_id}/test``)."""
        payload = await self._request_control_json(
            "POST", f"/v1/projects/{_q(project_id)}/webhooks/{_q(webhook_id)}/test"
        )
        return BackendWebhookTestResponse.from_dict(_expect_object(payload, "test_webhook"))

    async def public_sandbox_extract(
        self,
        *,
        file: FileInput | None = None,
        mode: str | None = None,
        preset: str | None = None,
        url: str | None = None,
        sandbox_token: str | None = None,
    ) -> BackendSandboxExtractResponse:
        """Extract in the public sandbox; pass its optional OIDC bearer as ``sandbox_token``."""
        payload = await self._request_control_json(
            "POST",
            "/v1/sandbox/public/extract",
            files=_public_sandbox_files(file, mode=mode, preset=preset, url=url),
            token=sandbox_token,
            public=True,
        )
        return BackendSandboxExtractResponse.from_dict(_expect_object(payload, "public_sandbox_extract"))

    async def versions(self, document_id: str) -> Any:
        """Enterprise only: async equivalent of :meth:`XbergClient.versions`."""
        await self._require_tier("enterprise", "versions")
        return await self._request_json("GET", f"/v1/documents/{_q(document_id)}/versions")

    async def diff(self, document_id: str, *, params: Mapping[str, Any] | None = None) -> Any:
        """Enterprise only: async equivalent of :meth:`XbergClient.diff`."""
        await self._require_tier("enterprise", "diff")
        return await self._request_json("GET", f"/v1/documents/{_q(document_id)}/diff", params=params)

    async def get_diff_job(self, document_id: str, diff_job_id: str) -> Any:
        """Enterprise only: async equivalent of :meth:`XbergClient.get_diff_job`."""
        await self._require_tier("enterprise", "get_diff_job")
        return await self._request_json("GET", f"/v1/documents/{_q(document_id)}/diff/{_q(diff_job_id)}")

    async def get_document(self, document_id: str) -> Any:
        """Enterprise only: async equivalent of :meth:`XbergClient.get_document`."""
        await self._require_tier("enterprise", "get_document")
        return await self._request_json("GET", f"/v1/documents/{_q(document_id)}")

    async def list_extraction_events(
        self,
        *,
        days: int | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListExtractionEventsResponse:
        """Enterprise only: async equivalent of :meth:`XbergClient.list_extraction_events`."""
        await self._require_tier("enterprise", "list_extraction_events")
        params = _query_params(days=days, limit=limit, offset=offset)
        payload = await self._request_json("GET", _EXTRACTIONS_PATH, params=params)
        return ListExtractionEventsResponse.from_dict(_expect_object(payload, "extraction event list"))

    async def list_subscription_deliveries(
        self,
        webhook_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
    ) -> ListWebhookDeliveriesResponse:
        """Enterprise only: async equivalent of :meth:`XbergClient.list_subscription_deliveries`."""
        await self._require_tier("enterprise", "list_subscription_deliveries")
        payload = await self._request_json(
            "GET", f"/v1/webhooks/{_q(webhook_id)}/deliveries", params=_pagination(limit, offset)
        )
        return ListWebhookDeliveriesResponse.from_dict(_expect_object(payload, "webhook delivery list"))

    async def get_subscription_delivery(self, webhook_id: str, delivery_id: str) -> WebhookDeliveryDetailResponse:
        """Enterprise only: async equivalent of :meth:`XbergClient.get_subscription_delivery`."""
        await self._require_tier("enterprise", "get_subscription_delivery")
        payload = await self._request_json("GET", f"/v1/webhooks/{_q(webhook_id)}/deliveries/{_q(delivery_id)}")
        return WebhookDeliveryDetailResponse.from_dict(_expect_object(payload, "webhook delivery"))

    # -- Project documents and data rooms ---------------------------------------------

    async def list_documents(
        self, *, limit: int | None = None, offset: int | None = None
    ) -> ListProjectDocumentsResponse:
        """List the project's documents (``GET /v1/documents``, paginated).

        Each logical document appears once, by its newest finished version, most
        recently updated first. Its ``document_id`` is what :meth:`add_room_item` takes.
        """
        payload = await self._request_json("GET", "/v1/documents", params=_pagination(limit, offset))
        return ListProjectDocumentsResponse.from_dict(_expect_object(payload, "document list"))

    async def list_document_versions(
        self,
        document_id: str | UUID,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
    ) -> list[DocumentVersionEntry]:
        """Pro only: list a registered document's versions, newest first (``GET /v1/documents/{document_id}/versions``).

        An unknown or invisible document gives an empty list. Enterprise serves its history through :meth:`versions`.
        """
        await self._require_tier("pro", "list_document_versions")
        payload = await self._request_json(
            "GET",
            f"/v1/documents/{_q(document_id)}/versions",
            params=_pagination(limit, offset),
            extra_headers=_project_selection_header(project_id),
        )
        return [
            DocumentVersionEntry.from_dict(_expect_object(item, "document version"))
            for item in _expect_list(payload, "document version list")
        ]

    async def list_rooms(
        self,
        *,
        state: RoomListState | None = None,
        limit: int | None = None,
        offset: int | None = None,
        cursor: str | None = None,
        cursor_pagination: bool = False,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomsResponse:
        """List the data rooms the caller can see (``GET /v1/rooms``, paginated).

        ``state="deleted"`` lists the deleted rooms that :meth:`restore_room` can still bring back.
        On Pro, ``cursor_pagination=True`` asks for the first page of cursor pagination. Continue with
        ``cursor`` set to the previous page's ``additional_properties["next_cursor"]``; ``None`` marks the last page.
        ``project_id`` and ``session_token`` select a Pro project and a human session for this call.
        """
        _check_session_token(session_token)
        if cursor_pagination or cursor is not None:
            await self._require_tier("pro", "room cursor pagination")
        params = _query_params(state=state, limit=limit, offset=offset, cursor=cursor)
        headers = _project_selection_header(project_id)
        if cursor_pagination:
            headers["X-Rooms-Pagination"] = "cursor"
        payload = await self._request_json(
            "GET", _ROOMS_PATH, params=params, token=session_token, extra_headers=headers
        )
        return ListRoomsResponse.from_dict(_expect_object(payload, "room list"))

    async def create_room(self, body: CreateRoomRequest | Mapping[str, Any]) -> RoomResponse:
        """Create a data room owned by the caller (``POST /v1/rooms``, 201)."""
        payload = await self._request_json("POST", _ROOMS_PATH, json_body=_coerce_body(body))
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    async def get_room(self, room_id: str) -> RoomResponse:
        """Read one live data room (``GET /v1/rooms/{id}``).

        ``version`` on the answer is what :meth:`update_room` sends as ``if_match``.
        """
        payload = await self._request_json("GET", f"{_ROOMS_PATH}/{_q(room_id)}")
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    async def update_room(
        self,
        room_id: str,
        body: UpdateRoomRequestType0 | UpdateRoomRequestType1 | Mapping[str, Any],
        *,
        if_match: RoomVersion,
    ) -> RoomResponse:
        """Rename a data room or change its description (``PATCH /v1/rooms/{id}``).

        ``if_match`` is the room ``version`` you read and is sent as ``If-Match``; a
        stale one raises :class:`PreconditionFailedError` (412). The answer carries
        the new ``version``. A ``None`` description clears it; an absent field keeps its value.
        """
        payload = await self._request_json(
            "PATCH",
            f"{_ROOMS_PATH}/{_q(room_id)}",
            json_body=_coerce_body(body),
            extra_headers=_if_match(if_match),
        )
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    async def delete_room(self, room_id: str) -> None:
        """Delete a data room, restorable until its ``restorable_until`` (``DELETE /v1/rooms/{id}``)."""
        await self._request_json("DELETE", f"{_ROOMS_PATH}/{_q(room_id)}")

    async def restore_room(self, room_id: str) -> RoomResponse:
        """Restore a deleted data room inside its restore window (``POST /v1/rooms/{id}/restore``)."""
        payload = await self._request_json("POST", f"{_ROOMS_PATH}/{_q(room_id)}/restore")
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    async def restore_observed_room(
        self,
        room_id: str,
        body: RestoreObservedRoomRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomResponse:
        """Pro only: restore the exact deletion you observed (``POST /v1/rooms/{id}/restore-observed``).

        ``body`` carries the ``deletion_token`` of a room from ``list_rooms(state="deleted")``, found in that
        room's ``additional_properties``. A newer deletion raises :class:`ConflictError` (409).
        """
        _check_session_token(session_token)
        await self._require_tier("pro", "restore_observed_room")
        payload = await self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/restore-observed",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )
        return RoomResponse.from_dict(_expect_object(payload, "room"))

    async def list_room_items(
        self, room_id: str, *, limit: int | None = None, offset: int | None = None
    ) -> ListItemsResponse:
        """List a data room's documents in room order (``GET /v1/rooms/{id}/items``, paginated).

        ``version`` on the answer is what :meth:`reorder_room_items` sends as ``if_match``.
        """
        payload = await self._request_json(
            "GET", f"{_ROOMS_PATH}/{_q(room_id)}/items", params=_pagination(limit, offset)
        )
        return ListItemsResponse.from_dict(_expect_object(payload, "room item list"))

    async def add_room_item(self, room_id: str, body: AddItemRequest | Mapping[str, Any]) -> RoomItemResponse:
        """Add a project document to the end of a data room (``POST /v1/rooms/{id}/items``, 201).

        It moves the room version without returning it: read it again before the next versioned write.
        """
        payload = await self._request_json("POST", f"{_ROOMS_PATH}/{_q(room_id)}/items", json_body=_coerce_body(body))
        return RoomItemResponse.from_dict(_expect_object(payload, "room item"))

    async def reorder_room_items(
        self, room_id: str, body: ReorderItemsRequest | Mapping[str, Any], *, if_match: RoomVersion
    ) -> ReorderItemsResponse:
        """Set the order of every item in a data room (``PUT /v1/rooms/{id}/items/order``).

        ``document_ids`` must name each item exactly once. ``if_match`` is the room
        ``version`` from :meth:`list_room_items`; a stale one raises
        :class:`PreconditionFailedError` (412). The answer carries the new ``version``.
        """
        payload = await self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/items/order",
            json_body=_coerce_body(body),
            extra_headers=_if_match(if_match),
        )
        return ReorderItemsResponse.from_dict(_expect_object(payload, "room item order"))

    async def remove_room_item(self, room_id: str, document_id: str) -> None:
        """Remove a document from a data room, keeping it in the project (``DELETE /v1/rooms/{id}/items/{document_id}``).

        It moves the room version without returning it. A retried call whose
        first attempt applied raises :class:`NotFoundError`.
        """
        await self._request_json("DELETE", f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}")

    async def remove_room_item_at_revision(
        self,
        room_id: str,
        document_id: str,
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> None:
        """Pro only: remove a document if the room still has the version you read.

        Sends ``DELETE /v1/rooms/{id}/items/{document_id}/revision-bound``. ``if_match`` is the room version;
        a stale one raises :class:`PreconditionFailedError` (412). Pro accepts only a quoted version, so pass
        an ``int`` or an already quoted ``str``.
        """
        _check_session_token(session_token)
        await self._require_tier("pro", "remove_room_item_at_revision")
        await self._request_json(
            "DELETE",
            f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/revision-bound",
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )

    async def get_room_item_content(self, room_id: str, document_id: str) -> ItemContentResponse:
        """Enterprise only: read a room item's extraction result (``GET /v1/rooms/{id}/items/{document_id}/content``).

        ``result`` is ``None`` until the extraction finishes. Pro answers with
        a different shape: use :meth:`get_pro_room_item_content` there.
        """
        await self._require_tier("enterprise", "get_room_item_content")
        payload = await self._request_json("GET", f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/content")
        return ItemContentResponse.from_dict(_expect_object(payload, "room item content"))

    async def get_pro_room_item_content(
        self, room_id: str, document_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> ProItemContentResponse:
        """Pro: preview the verified text of a pinned room item (``GET /v1/rooms/{id}/items/{document_id}/content``).

        Needs a signed room reader. An all-zero ``project_id`` selects only an explicit room grant.
        """
        _check_session_token(session_token)
        await self._require_tier("pro", "get_pro_room_item_content")
        payload = await self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/content",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ProItemContentResponse.from_dict(_expect_object(payload, "room item content"))

    async def download_room_item(
        self,
        room_id: str,
        document_id: str,
        *,
        if_match: RoomVersion | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> bytes:
        """Download a room item's original file (``GET /v1/rooms/{id}/items/{document_id}/download``, bytes).

        A room that does not allow downloads raises :class:`AuthError` (403). On
        Pro the room's signed-original policy must be enabled; supply a project
        selector there when needed. Pro also takes the room version you read as ``if_match``
        and raises :class:`PreconditionFailedError` (412) when it is stale.
        """
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        headers = _project_selection_header(project_id)
        if if_match is not None:
            await self._require_tier("pro", "conditional room download")
            headers.update(_if_match(if_match))
        return await self._request_bytes(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/download",
            token=session_token,
            extra_headers=headers,
        )

    async def get_room_item_page(self, room_id: str, document_id: str, page_number: int) -> bytes:
        """Enterprise only: fetch one page of a room item as PNG (``GET /v1/rooms/{id}/items/{document_id}/pages/{n}``, bytes)."""
        await self._require_tier("enterprise", "get_room_item_page")
        return await self._request_bytes(
            "GET", f"{_ROOMS_PATH}/{_q(room_id)}/items/{_q(document_id)}/pages/{_q(page_number)}"
        )

    async def list_room_members(
        self,
        room_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomMembersResponse:
        """List the users holding a room grant. Supply a project selector for Pro."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/members",
            params=_pagination(limit, offset),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ListRoomMembersResponse.from_dict(_expect_object(payload, "room member list"))

    async def list_room_eligible_members(
        self,
        room_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomEligibleMembersResponse:
        """List project members who can receive a room grant."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/eligible-members",
            params=_pagination(limit, offset),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ListRoomEligibleMembersResponse.from_dict(_expect_object(payload, "eligible room members"))

    async def add_room_member(
        self,
        room_id: str,
        body: AddMemberRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomMemberResponse:
        """Grant a project member a role on a data room (``POST /v1/rooms/{id}/members``, 201)."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/members",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )
        return RoomMemberResponse.from_dict(_expect_object(payload, "room member"))

    async def change_room_member_role(
        self,
        room_id: str,
        user_id: str,
        body: RoomChangeRoleRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomMemberResponse:
        """Change a room member's role (``PATCH /v1/rooms/{id}/members/{user_id}``)."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "PATCH",
            f"{_ROOMS_PATH}/{_q(room_id)}/members/{_q(user_id)}",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )
        return RoomMemberResponse.from_dict(_expect_object(payload, "room member"))

    async def remove_room_member(
        self, room_id: str, user_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> None:
        """Remove a member's grant on a data room (``DELETE /v1/rooms/{id}/members/{user_id}``)."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        await self._request_json(
            "DELETE",
            f"{_ROOMS_PATH}/{_q(room_id)}/members/{_q(user_id)}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )

    async def transfer_room_ownership(
        self,
        room_id: str,
        body: RoomTransferOwnershipRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> None:
        """Make another room member the owner (``POST /v1/rooms/{id}/ownership``, 204)."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        await self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/ownership",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )

    async def leave_room(
        self, room_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> None:
        """Drop the caller's own grant on a data room (``POST /v1/rooms/{id}/leave``, 204)."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        await self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/leave",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
            one_time_write=True,
        )

    async def list_room_links(
        self,
        room_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomLinksResponse:
        """List a data room's link settings and share links. Supply a project selector for Pro."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/links",
            params=_pagination(limit, offset),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ListRoomLinksResponse.from_dict(_expect_object(payload, "room link list"))

    async def set_room_link_access(
        self,
        room_id: str,
        body: SetRoomLinkAccessRequest | Mapping[str, Any],
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomLinkAccessResponse:
        """Enable or disable share-link access using the version from the link list."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/links",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )
        return RoomLinkAccessResponse.from_dict(_expect_object(payload, "room link access"))

    async def create_room_link(
        self,
        room_id: str,
        body: CreateRoomLinkRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomLinkResponse:
        """Create a share link for a data room. The token is returned only once."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/links",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return RoomLinkResponse.from_dict(_expect_object(payload, "room link"))

    async def revoke_room_link(
        self, room_id: str, link_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> None:
        """Revoke a data room share link and the grants derived from it."""
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        await self._request_json(
            "DELETE",
            f"{_ROOMS_PATH}/{_q(room_id)}/links/{_q(link_id)}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )

    async def accept_room_link(
        self, body: RoomAcceptInvitationRequest | Mapping[str, Any], *, session_token: str | None = None
    ) -> AcceptedInvitationResponse:
        """Accept a share link with a signed-in user's session. It grants the room, not project membership."""
        _check_session_token(session_token)
        payload = await self._request_json(
            "POST", "/v1/room-links/accept", json_body=_coerce_body(body), token=session_token
        )
        return AcceptedInvitationResponse.from_dict(_expect_object(payload, "accepted room link"))

    async def list_room_invitations(
        self,
        room_id: str,
        *,
        limit: int | None = None,
        offset: int | None = None,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ListRoomInvitationsResponse:
        """List a data room's invitations (``GET /v1/rooms/{id}/invitations``, paginated).

        Pro requires the project selector.
        """
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/invitations",
            params=_pagination(limit, offset),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ListRoomInvitationsResponse.from_dict(_expect_object(payload, "room invitation list"))

    async def create_room_invitation(
        self,
        room_id: str,
        body: RoomInviteRequest | Mapping[str, Any],
        *,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> RoomInvitationResponse:
        """Invite an email address to a data room (``POST /v1/rooms/{id}/invitations``, 201).

        ``token`` is on the answer only when the delivery channel returns it.
        Pro requires the project selector and a room manager with a verified email.
        """
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        payload = await self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/invitations",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return RoomInvitationResponse.from_dict(_expect_object(payload, "room invitation"))

    async def revoke_room_invitation(
        self, room_id: str, invitation_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> None:
        """Revoke a pending room invitation (``DELETE /v1/rooms/{id}/invitations/{invitation_id}``).

        Pro requires the project selector.
        """
        _check_session_token(session_token)
        if project_id is not None:
            await self._require_tier("pro", "room project selection")
        await self._request_json(
            "DELETE",
            f"{_ROOMS_PATH}/{_q(room_id)}/invitations/{_q(invitation_id)}",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )

    async def preview_room_invitation(
        self, body: RoomAcceptInvitationRequest | Mapping[str, Any], *, session_token: str | None = None
    ) -> InvitationPreviewResponse:
        """Show a signed-in invitee the room a token opens (``POST /v1/room-invitations/preview``).

        The route needs a user session, not a project API key (a key answers 403).
        ``session_token`` sends that session JWT for this call instead of the
        client's ``api_key``; omit it when the client was built with the session token.
        A blank ``session_token`` raises :class:`ValueError` before any request.
        """
        _check_session_token(session_token)
        payload = await self._request_json(
            "POST", "/v1/room-invitations/preview", json_body=_coerce_body(body), token=session_token
        )
        return InvitationPreviewResponse.from_dict(_expect_object(payload, "room invitation preview"))

    async def accept_room_invitation(
        self, body: RoomAcceptInvitationRequest | Mapping[str, Any], *, session_token: str | None = None
    ) -> AcceptedInvitationResponse:
        """Accept a room invitation for the signed-in user (``POST /v1/room-invitations/accept``).

        Like :meth:`preview_room_invitation`, it needs a user session, sent as
        ``session_token`` or as the client's credential.
        """
        _check_session_token(session_token)
        payload = await self._request_json(
            "POST", "/v1/room-invitations/accept", json_body=_coerce_body(body), token=session_token
        )
        return AcceptedInvitationResponse.from_dict(_expect_object(payload, "accepted room invitation"))

    async def get_room_signed_original_policy(
        self, room_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> SignedOriginalPolicyResponse:
        """Pro only: read whether signed room readers may download originals (``GET /v1/rooms/{id}/signed-original-policy``).

        ``room_version`` on the answer is what :meth:`set_room_signed_original_policy` sends as ``if_match``.
        """
        _check_session_token(session_token)
        await self._require_tier("pro", "get_room_signed_original_policy")
        payload = await self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/signed-original-policy",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return SignedOriginalPolicyResponse.from_dict(_expect_object(payload, "signed original policy"))

    async def set_room_signed_original_policy(
        self,
        room_id: str,
        body: SignedOriginalPolicyRequest | Mapping[str, Any],
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> SignedOriginalPolicyResponse:
        """Pro only: enable or disable signed original downloads (``PUT /v1/rooms/{id}/signed-original-policy``).

        ``if_match`` is the room version you read; a stale one raises :class:`PreconditionFailedError` (412).
        """
        _check_session_token(session_token)
        await self._require_tier("pro", "set_room_signed_original_policy")
        payload = await self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/signed-original-policy",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )
        return SignedOriginalPolicyResponse.from_dict(_expect_object(payload, "signed original policy"))

    async def get_pro_room_publication(
        self, room_id: str, *, project_id: str | None = None, session_token: str | None = None
    ) -> ProPublicationResponse:
        """Pro: read settings and approval expiry for a metadata publication."""
        _check_session_token(session_token)
        await self._require_tier("pro", "get_pro_room_publication")
        payload = await self._request_json(
            "GET",
            f"{_ROOMS_PATH}/{_q(room_id)}/publication",
            token=session_token,
            extra_headers=_project_selection_header(project_id),
        )
        return ProPublicationResponse.from_dict(_expect_object(payload, "room publication"))

    async def set_pro_room_publication(
        self,
        room_id: str,
        body: ProSetPublicationRequest | Mapping[str, Any],
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ProPublicationResponse:
        """Pro: stage reviewed metadata for separate approval, or withdraw it. Downloads and live mode are unavailable."""
        _check_session_token(session_token)
        await self._require_tier("pro", "set_pro_room_publication")
        payload = await self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/publication",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )
        return ProPublicationResponse.from_dict(_expect_object(payload, "room publication"))

    async def approve_pro_room_publication(
        self,
        room_id: str,
        body: ApprovePublicationRequest | Mapping[str, Any],
        *,
        if_match: RoomVersion,
        project_id: str | None = None,
        session_token: str | None = None,
    ) -> ProPublicationResponse:
        """Pro: explicitly approve the reviewed generation and revision for 24 hours using the exact room version."""
        _check_session_token(session_token)
        await self._require_tier("pro", "approve_pro_room_publication")
        payload = await self._request_json(
            "POST",
            f"{_ROOMS_PATH}/{_q(room_id)}/publication/approval",
            json_body=_coerce_body(body),
            token=session_token,
            extra_headers={**_project_selection_header(project_id), **_if_match(if_match)},
        )
        return ProPublicationResponse.from_dict(_expect_object(payload, "room publication"))

    async def get_pro_public_room(self, slug: str) -> ProPublicRoomMetadata[PublicRoomResponse]:
        """Pro: read an approved room's public metadata without sending credentials."""
        self._require_known_pro_tier("get_pro_public_room")
        response = await self._request("GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}", public=True, omit_project_header=True)
        publication_id = _pro_publication_id(response)
        metadata = PublicRoomResponse.from_dict(_expect_object(response.json(), "public room"))
        return ProPublicRoomMetadata(publication_id, metadata)

    async def list_pro_public_room_items(
        self, slug: str, *, limit: int | None = None, offset: int | None = None
    ) -> ProPublicRoomMetadata[PublicItemsResponse]:
        """Pro: read a public page without credentials. Compare publication IDs to detect changes across pages."""
        self._require_known_pro_tier("list_pro_public_room_items")
        response = await self._request(
            "GET",
            f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}/items",
            params=_pagination(limit, offset),
            public=True,
            omit_project_header=True,
        )
        publication_id = _pro_publication_id(response)
        metadata = PublicItemsResponse.from_dict(_expect_object(response.json(), "public room item list"))
        return ProPublicRoomMetadata(publication_id, metadata)

    async def get_room_publication(self, room_id: str) -> PublicationResponse:
        """Enterprise only: read a data room's publication settings (``GET /v1/rooms/{id}/publication``).

        ``room_version`` on the answer is what :meth:`set_room_publication` sends as ``if_match``.
        """
        await self._require_tier("enterprise", "get_room_publication")
        payload = await self._request_json("GET", f"{_ROOMS_PATH}/{_q(room_id)}/publication")
        return PublicationResponse.from_dict(_expect_object(payload, "room publication"))

    async def set_room_publication(
        self, room_id: str, body: SetPublicationRequest | Mapping[str, Any], *, if_match: RoomVersion
    ) -> PublicationResponse:
        """Enterprise only: publish or unpublish a data room (``PUT /v1/rooms/{id}/publication``).

        ``if_match`` is the ``room_version`` you read; a stale one raises
        :class:`PreconditionFailedError` (412). The answer carries the new ``room_version``.
        """
        await self._require_tier("enterprise", "set_room_publication")
        payload = await self._request_json(
            "PUT",
            f"{_ROOMS_PATH}/{_q(room_id)}/publication",
            json_body=_coerce_body(body),
            extra_headers=_if_match(if_match),
        )
        return PublicationResponse.from_dict(_expect_object(payload, "room publication"))

    async def get_public_room(self, slug: str) -> PublicRoomResponse:
        """Enterprise only: read a published data room by slug, sending no credential (``GET /public/rooms/{slug}``)."""
        await self._require_tier("enterprise", "get_public_room")
        payload = await self._request_json("GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}", public=True)
        return PublicRoomResponse.from_dict(_expect_object(payload, "public room"))

    async def list_public_room_items(
        self, slug: str, *, limit: int | None = None, offset: int | None = None
    ) -> PublicItemsResponse:
        """Enterprise only: list a published room's items, sending no credential (``GET /public/rooms/{slug}/items``)."""
        await self._require_tier("enterprise", "list_public_room_items")
        payload = await self._request_json(
            "GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}/items", params=_pagination(limit, offset), public=True
        )
        return PublicItemsResponse.from_dict(_expect_object(payload, "public room item list"))

    async def get_public_room_item_content(self, slug: str, item_ref: str) -> PublicItemContentResponse:
        """Enterprise only: read a published room item's extraction result, sending no credential (``GET /public/rooms/{slug}/items/{item_ref}/content``)."""
        await self._require_tier("enterprise", "get_public_room_item_content")
        payload = await self._request_json(
            "GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}/items/{_q(item_ref)}/content", public=True
        )
        return PublicItemContentResponse.from_dict(_expect_object(payload, "public room item content"))

    async def download_public_room_item(self, slug: str, item_ref: str) -> bytes:
        """Enterprise only: download a published room item's original file, sending no credential (``GET /public/rooms/{slug}/items/{item_ref}/download``, bytes).

        A room that does not allow downloads answers 404 (:class:`NotFoundError`).
        """
        await self._require_tier("enterprise", "download_public_room_item")
        return await self._request_bytes(
            "GET", f"{_PUBLIC_ROOMS_PATH}/{_q(slug)}/items/{_q(item_ref)}/download", public=True
        )


__all__ = [
    "AsyncXbergClient",
    "BackoffStrategy",
    "BodyInput",
    "CrawlEvent",
    "EnrichJobStatus",
    "FileInput",
    "OptionsInput",
    "RoomListState",
    "RoomVersion",
    "Target",
    "XbergClient",
]
