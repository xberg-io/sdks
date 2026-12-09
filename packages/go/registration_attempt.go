package xberg

import (
	"context"
	"fmt"

	"github.com/google/uuid"
)

const registrationAttemptsPath = extractRegisteredPath + "/attempts"

// ReserveRegisteredExtractionAttempt reserves an attempt for the original signed Pro
// session and project. Pass an empty projectID to use that session's default project.
// A pending receipt leaves the outcome unconfirmed.
func (c *Client) ReserveRegisteredExtractionAttempt(
	ctx context.Context,
	sessionToken string,
	projectID string,
) (*RegistrationAttemptResponse, error) {
	if err := c.requireKnownTier(TargetPro, "ReserveRegisteredExtractionAttempt"); err != nil {
		return nil, err
	}
	spec := registrationAttemptSpec(methodPost, registrationAttemptsPath, projectID)
	return c.readRegistrationAttempt(ctx, spec, sessionToken, uuid.Nil)
}

// GetRegisteredExtractionAttempt reads a receipt with the same signed Pro session and
// project used for reservation. A pending receipt or [NotFoundError] leaves the
// outcome unconfirmed. Both accepted states confirm admission, but
// [ReceiptStateAcceptedUnavailable] indicates the registered document is unavailable.
func (c *Client) GetRegisteredExtractionAttempt(
	ctx context.Context,
	attemptID string,
	sessionToken string,
	projectID string,
) (*RegistrationAttemptResponse, error) {
	if err := c.requireKnownTier(TargetPro, "GetRegisteredExtractionAttempt"); err != nil {
		return nil, err
	}
	id, err := parseRegistrationAttemptID(attemptID)
	if err != nil {
		return nil, err
	}
	spec := registrationAttemptSpec(methodGet, registrationAttemptsPath+"/"+id.String(), projectID)
	return c.readRegistrationAttempt(ctx, spec, sessionToken, id)
}

// RegisterExtractionDocumentWithAttempt submits once using the reserved attempt and
// the original signed Pro session and project. After an uncertain response, use
// [Client.GetRegisteredExtractionAttempt] to look up that attempt.
func (c *Client) RegisterExtractionDocumentWithAttempt(
	ctx context.Context,
	body RegisteredDocumentRequest,
	attemptID string,
	sessionToken string,
	projectID string,
) (*DocumentSubmission, error) {
	if err := c.requireKnownTier(TargetPro, "RegisterExtractionDocumentWithAttempt"); err != nil {
		return nil, err
	}
	id, err := parseRegistrationAttemptID(attemptID)
	if err != nil {
		return nil, err
	}
	spec := registrationAttemptSpec(methodPost, extractRegisteredPath, projectID)
	spec.registrationAttemptID = id.String()
	var out DocumentSubmission
	if err := c.callSessionJSON(ctx, sessionToken, spec, body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func registrationAttemptSpec(method, path, projectID string) requestSpec {
	return requestSpec{
		method: method, path: path, projectID: projectID,
		skipProProject: true, noUncertainRetry: method == methodPost,
	}
}

func parseRegistrationAttemptID(value string) (uuid.UUID, error) {
	id, err := uuid.Parse(value)
	if err != nil || id == uuid.Nil {
		return uuid.Nil, fmt.Errorf("xberg: registration attempt ID must be a non-nil UUID")
	}
	return id, nil
}

func (c *Client) readRegistrationAttempt(
	ctx context.Context,
	spec requestSpec,
	sessionToken string,
	expectedID uuid.UUID,
) (*RegistrationAttemptResponse, error) {
	var receipt RegistrationAttemptResponse
	if err := c.callSessionJSON(ctx, sessionToken, spec, nil, &receipt); err != nil {
		return nil, err
	}
	if receipt.AttemptId == uuid.Nil || (expectedID != uuid.Nil && receipt.AttemptId != expectedID) ||
		receipt.JobId == uuid.Nil || receipt.ExpiresAt.IsZero() || !receipt.Status.Valid() {
		return nil, fmt.Errorf("xberg: invalid registration attempt receipt")
	}
	return &receipt, nil
}
