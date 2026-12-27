"""Official Python client for the Xberg Enterprise and Xberg Pro APIs."""

from __future__ import annotations

from typing import TypeAlias

from xberg_io_sdk._generated_api.models.accepted_invitation_response import AcceptedInvitationResponse
from xberg_io_sdk._generated_api.models.create_room_link_request import CreateRoomLinkRequest
from xberg_io_sdk._generated_api.models.extracted_document import ExtractedDocument
from xberg_io_sdk._generated_api.models.extraction_config import ExtractionConfig
from xberg_io_sdk._generated_api.models.extraction_job_response import ExtractionJobResponse
from xberg_io_sdk._generated_api.models.extraction_options import ExtractionOptions
from xberg_io_sdk._generated_api.models.file_extraction_config import FileExtractionConfig
from xberg_io_sdk._generated_api.models.job_result import JobResult
from xberg_io_sdk._generated_api.models.job_result_error import JobResultError
from xberg_io_sdk._generated_api.models.job_status import JobStatus as EnterpriseJobStatus
from xberg_io_sdk._generated_api.models.list_room_eligible_members_response import ListRoomEligibleMembersResponse
from xberg_io_sdk._generated_api.models.list_room_links_response import ListRoomLinksResponse
from xberg_io_sdk._generated_api.models.preset_suggestion_draft_response import PresetSuggestionDraftResponse
from xberg_io_sdk._generated_api.models.preset_suggestion_request import PresetSuggestionRequest
from xberg_io_sdk._generated_api.models.project_extraction_config_response import ProjectExtractionConfigResponse
from xberg_io_sdk._generated_api.models.ranked_availability import RankedAvailability
from xberg_io_sdk._generated_api.models.ranked_request import RankedRequest
from xberg_io_sdk._generated_api.models.redact_text_request import RedactTextRequest
from xberg_io_sdk._generated_api.models.redact_text_response import RedactTextResponse
from xberg_io_sdk._generated_api.models.retrieve_response import RetrieveResponse
from xberg_io_sdk._generated_api.models.room_accept_invitation_request import RoomAcceptInvitationRequest
from xberg_io_sdk._generated_api.models.room_link_response import RoomLinkResponse
from xberg_io_sdk._generated_api.models.saved_suggestion_baseline_response import SavedSuggestionBaselineResponse
from xberg_io_sdk._generated_api.models.suggestion_models_response import SuggestionModelsResponse
from xberg_io_sdk._generated_api.models.text_redaction_capabilities import TextRedactionCapabilities
from xberg_io_sdk._generated_backend.models.rebind_project_request import (
    RebindProjectRequest as BackendRebindProjectRequest,
)
from xberg_io_sdk._generated_backend.models.rebind_project_response import (
    RebindProjectResponse as BackendRebindProjectResponse,
)
from xberg_io_sdk._generated_pro.models.accept_invitation_request import (
    AcceptInvitationRequest as ProAcceptInvitationRequest,
)
from xberg_io_sdk._generated_pro.models.approve_publication_request import ApprovePublicationRequest
from xberg_io_sdk._generated_pro.models.classification_capabilities import ClassificationCapabilities
from xberg_io_sdk._generated_pro.models.create_invitation_request import (
    CreateInvitationRequest as ProCreateInvitationRequest,
)
from xberg_io_sdk._generated_pro.models.create_invitation_response import (
    CreateInvitationResponse as ProCreateInvitationResponse,
)
from xberg_io_sdk._generated_pro.models.create_project_role_request import (
    CreateProjectRoleRequest as ProCreateProjectRoleRequest,
)
from xberg_io_sdk._generated_pro.models.create_role_bound_api_key_request import (
    CreateRoleBoundApiKeyRequest as ProCreateRoleBoundApiKeyRequest,
)
from xberg_io_sdk._generated_pro.models.document_submission import DocumentSubmission
from xberg_io_sdk._generated_pro.models.document_version_entry import DocumentVersionEntry
from xberg_io_sdk._generated_pro.models.health_response import HealthResponse as ProHealthResponse
from xberg_io_sdk._generated_pro.models.item_content_response import ItemContentResponse as ProItemContentResponse
from xberg_io_sdk._generated_pro.models.job_status import JobStatus as ProJobStatus
from xberg_io_sdk._generated_pro.models.list_invitations_response import (
    ListInvitationsResponse as ProListInvitationsResponse,
)
from xberg_io_sdk._generated_pro.models.list_members_response import ListMembersResponse as ProListMembersResponse
from xberg_io_sdk._generated_pro.models.list_project_roles_response import (
    ListProjectRolesResponse as ProListProjectRolesResponse,
)
from xberg_io_sdk._generated_pro.models.member_response import MemberResponse as ProMemberResponse
from xberg_io_sdk._generated_pro.models.pro_integration_list_response import ProIntegrationListResponse
from xberg_io_sdk._generated_pro.models.pro_publication_response import ProPublicationResponse
from xberg_io_sdk._generated_pro.models.project_invitation_capabilities_response import (
    ProjectInvitationCapabilitiesResponse,
)
from xberg_io_sdk._generated_pro.models.project_role_response import ProjectRoleResponse as ProProjectRoleResponse
from xberg_io_sdk._generated_pro.models.ranked_document_request import RankedDocumentRequest
from xberg_io_sdk._generated_pro.models.ranked_document_response import RankedDocumentResponse
from xberg_io_sdk._generated_pro.models.receipt_state import ReceiptState
from xberg_io_sdk._generated_pro.models.registered_document_request import RegisteredDocumentRequest
from xberg_io_sdk._generated_pro.models.registration_attempt_response import RegistrationAttemptResponse
from xberg_io_sdk._generated_pro.models.restore_observed_room_request import RestoreObservedRoomRequest
from xberg_io_sdk._generated_pro.models.set_publication_request import SetPublicationRequest as ProSetPublicationRequest
from xberg_io_sdk._generated_pro.models.signed_original_policy_request import SignedOriginalPolicyRequest
from xberg_io_sdk._generated_pro.models.signed_original_policy_response import SignedOriginalPolicyResponse
from xberg_io_sdk._generated_pro.models.update_project_request import UpdateProjectRequest as ProUpdateProjectRequest
from xberg_io_sdk.client import AsyncXbergClient, EnterpriseHealth, GetJobResponse, ProPublicRoomMetadata, XbergClient
from xberg_io_sdk.errors import (
    AuthError,
    ConflictError,
    DataRoomsDisabledError,
    GatewayTimeoutError,
    NotFoundError,
    PayloadTooLargeError,
    PreconditionFailedError,
    PreconditionRequiredError,
    RateLimitError,
    RequestTimeoutError,
    ResultExpiredError,
    ServerError,
    TierError,
    TimeoutError,  # noqa: A004 — domain-specific timeout, intentionally shadows builtin in this namespace
    ValidationError,
    XbergError,
)
from xberg_io_sdk.webhooks import (
    DEFAULT_WEBHOOK_TOLERANCE_SECONDS,
    WEBHOOK_SIGNATURE_HEADER,
    WebhookSignatureError,
    verify_webhook_signature,
    verify_webhook_signature_or_raise,
)

ListIntegrationsResponse = ProIntegrationListResponse
ExtractionResult = ExtractedDocument
# ~keep Upstream renamed this schema to `ExtractionJobResponse`; `JobResponse` was
# ~keep already exported here, so it stays as an alias rather than breaking callers.
JobResponse = ExtractionJobResponse
Job = ExtractionJobResponse
# ~keep Pro reports `completed_with_errors`, which the Enterprise enum lacks.
JobStatus: TypeAlias = EnterpriseJobStatus | ProJobStatus

__all__ = [
    "DEFAULT_WEBHOOK_TOLERANCE_SECONDS",
    "WEBHOOK_SIGNATURE_HEADER",
    "AcceptedInvitationResponse",
    "ApprovePublicationRequest",
    "AsyncXbergClient",
    "AuthError",
    "BackendRebindProjectRequest",
    "BackendRebindProjectResponse",
    "ClassificationCapabilities",
    "ConflictError",
    "CreateRoomLinkRequest",
    "DataRoomsDisabledError",
    "DocumentSubmission",
    "DocumentVersionEntry",
    "EnterpriseHealth",
    "ExtractedDocument",
    "ExtractionConfig",
    "ExtractionJobResponse",
    "ExtractionOptions",
    "ExtractionResult",
    "FileExtractionConfig",
    "GatewayTimeoutError",
    "GetJobResponse",
    "Job",
    "JobResponse",
    "JobResult",
    "JobResultError",
    "JobStatus",
    "ListIntegrationsResponse",
    "ListRoomEligibleMembersResponse",
    "ListRoomLinksResponse",
    "NotFoundError",
    "PayloadTooLargeError",
    "PreconditionFailedError",
    "PreconditionRequiredError",
    "PresetSuggestionDraftResponse",
    "PresetSuggestionRequest",
    "ProAcceptInvitationRequest",
    "ProCreateInvitationRequest",
    "ProCreateInvitationResponse",
    "ProCreateProjectRoleRequest",
    "ProCreateRoleBoundApiKeyRequest",
    "ProHealthResponse",
    "ProIntegrationListResponse",
    "ProItemContentResponse",
    "ProListInvitationsResponse",
    "ProListMembersResponse",
    "ProListProjectRolesResponse",
    "ProMemberResponse",
    "ProProjectRoleResponse",
    "ProPublicRoomMetadata",
    "ProPublicationResponse",
    "ProSetPublicationRequest",
    "ProUpdateProjectRequest",
    "ProjectExtractionConfigResponse",
    "ProjectInvitationCapabilitiesResponse",
    "RankedAvailability",
    "RankedDocumentRequest",
    "RankedDocumentResponse",
    "RankedRequest",
    "RateLimitError",
    "ReceiptState",
    "RedactTextRequest",
    "RedactTextResponse",
    "RegisteredDocumentRequest",
    "RegistrationAttemptResponse",
    "RequestTimeoutError",
    "RestoreObservedRoomRequest",
    "ResultExpiredError",
    "RetrieveResponse",
    "RoomAcceptInvitationRequest",
    "RoomLinkResponse",
    "SavedSuggestionBaselineResponse",
    "ServerError",
    "SignedOriginalPolicyRequest",
    "SignedOriginalPolicyResponse",
    "SuggestionModelsResponse",
    "TextRedactionCapabilities",
    "TierError",
    "TimeoutError",
    "ValidationError",
    "WebhookSignatureError",
    "XbergClient",
    "XbergError",
    "__version__",
    "verify_webhook_signature",
    "verify_webhook_signature_or_raise",
]

__version__ = "0.17.0"
