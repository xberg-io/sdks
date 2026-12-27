package xberg

import (
	"context"
	"encoding/json"
	"fmt"
	"net/url"
	"strconv"
)

// The RAG API is part of the shared surface (Enterprise + Pro). Its request and
// response bodies are returned as [json.RawMessage] so callers can decode
// against whichever server version they target — mirroring the Python/TS SDKs,
// which expose these endpoints untyped.

const embeddingPresetsPath = "/v1/rag/embedding-presets"

// ListManagedEmbeddingPresets lists the curated embedding presets a RAG
// collection may name (GET /v1/rag/embedding-presets). Both specs give this
// response a named schema, so unlike the rest of this file it is returned
// typed rather than as [json.RawMessage].
func (c *Client) ListManagedEmbeddingPresets(ctx context.Context) (*ListManagedEmbeddingPresetsResponse, error) {
	var out ListManagedEmbeddingPresetsResponse
	if err := c.getJSON(ctx, embeddingPresetsPath, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ListRagCollections lists RAG collections (GET /v1/rag/collections).
func (c *Client) ListRagCollections(ctx context.Context) (json.RawMessage, error) {
	return c.rawGet(ctx, "/v1/rag/collections")
}

// CreateRagCollection creates a RAG collection (POST /v1/rag/collections).
func (c *Client) CreateRagCollection(ctx context.Context, body any) (json.RawMessage, error) {
	return c.rawSend(ctx, methodPost, "/v1/rag/collections", body)
}

// GetRagCollection fetches a RAG collection (GET /v1/rag/collections/{name}).
func (c *Client) GetRagCollection(ctx context.Context, name string) (json.RawMessage, error) {
	return c.rawGet(ctx, "/v1/rag/collections/"+escapePathSegment(name))
}

// DeleteRagCollection deletes a RAG collection (DELETE /v1/rag/collections/{name}).
// The endpoint answers 204 with no body.
func (c *Client) DeleteRagCollection(ctx context.Context, name string) error {
	return c.callJSON(ctx, methodDelete, "/v1/rag/collections/"+escapePathSegment(name), nil, nil)
}

// ListRagDocuments lists a page of documents in a RAG collection
// (GET /v1/rag/collections/{name}/documents). Pass the response's NextCursor
// to continue. [WithProProject] selects the project on Pro.
func (c *Client) ListRagDocuments(ctx context.Context, name string, params *ListRagDocumentsParams) (*ListRagDocumentsResponse, error) {
	query := url.Values{}
	if params != nil {
		if params.Limit != nil {
			query.Set("limit", strconv.FormatInt(*params.Limit, 10))
		}
		if params.Cursor != nil {
			query.Set("cursor", params.Cursor.String())
		}
	}
	path := "/v1/rag/collections/" + escapePathSegment(name) + "/documents" + querySuffix(query)
	var out ListRagDocumentsResponse
	if err := c.getJSON(ctx, path, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// AddRagDocuments adds documents to a RAG collection
// (POST /v1/rag/collections/{name}/documents).
func (c *Client) AddRagDocuments(ctx context.Context, name string, body any) (json.RawMessage, error) {
	return c.rawSend(ctx, methodPost, "/v1/rag/collections/"+escapePathSegment(name)+"/documents", body)
}

// DeleteRagDocuments deletes documents from a RAG collection by ID or filter
// expression (DELETE /v1/rag/collections/{name}/documents). The response
// carries the deleted count.
func (c *Client) DeleteRagDocuments(ctx context.Context, name string, body any) (json.RawMessage, error) {
	return c.rawSend(ctx, methodDelete, "/v1/rag/collections/"+escapePathSegment(name)+"/documents", body)
}

// ReindexRagDocument reindexes a RAG document
// (POST /v1/rag/collections/{name}/documents/{id}/reindex).
func (c *Client) ReindexRagDocument(ctx context.Context, name, documentID string, body any) (json.RawMessage, error) {
	path := "/v1/rag/collections/" + escapePathSegment(name) + "/documents/" + escapePathSegment(documentID) + "/reindex"
	return c.rawSend(ctx, methodPost, path, body)
}

// RagRetrieve retrieves chunks from a RAG collection
// (POST /v1/rag/collections/{name}/retrieve).
func (c *Client) RagRetrieve(ctx context.Context, name string, body any) (json.RawMessage, error) {
	return c.rawSend(ctx, methodPost, "/v1/rag/collections/"+escapePathSegment(name)+"/retrieve", body)
}

// RagRankedFullTextAvailability reports whether a collection supports ranked full-text retrieval.
func (c *Client) RagRankedFullTextAvailability(ctx context.Context, name string) (*RankedAvailability, error) {
	path := "/v1/rag/collections/" + escapePathSegment(name) + "/ranked-full-text-availability"
	var out RankedAvailability
	if err := c.getJSON(ctx, path, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// RagRetrieveRankedFullText searches a collection using ranked full-text retrieval.
func (c *Client) RagRetrieveRankedFullText(ctx context.Context, name string, body RankedRequest) (*RetrieveResponse, error) {
	path := "/v1/rag/collections/" + escapePathSegment(name) + "/retrieve-ranked-full-text"
	var out RetrieveResponse
	if err := c.callJSON(ctx, methodPost, path, body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// RagRankedFullTextDocumentsAvailability reports whether a collection supports
// ranked full-text document search
// (GET /v1/rag/collections/{name}/ranked-full-text-documents-availability). It
// needs a signed human session as the bearer ([WithAPIKey]) and a project
// selected with [WithProProject]. A non-empty collectionID also requires name to
// still refer to that collection. Pro only.
func (c *Client) RagRankedFullTextDocumentsAvailability(
	ctx context.Context,
	name, collectionID string,
) (*RankedAvailability, error) {
	const operation = "RagRankedFullTextDocumentsAvailability"
	if err := c.requireTier(ctx, TargetPro, operation); err != nil {
		return nil, err
	}
	if _, selected := ctx.Value(proProjectKey{}).(string); !selected {
		return nil, fmt.Errorf("xberg: %s requires a project selected with WithProProject", operation)
	}
	path := "/v1/rag/collections/" + escapePathSegment(name) + "/ranked-full-text-documents-availability"
	var out RankedAvailability
	if err := c.doJSON(ctx, requestSpec{method: methodGet, path: path, collectionID: collectionID}, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// RagRetrieveRankedFullTextDocuments ranks whole documents in a collection using
// Unicode text (POST /v1/rag/collections/{name}/retrieve-ranked-full-text-documents).
// A human session must select a project with [WithProProject]; a project write
// API key may omit it. A non-empty collectionID must match the collection name
// refers to. Pro only.
func (c *Client) RagRetrieveRankedFullTextDocuments(
	ctx context.Context,
	name string,
	body RankedDocumentRequest,
	collectionID string,
) (*RankedDocumentResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "RagRetrieveRankedFullTextDocuments"); err != nil {
		return nil, err
	}
	path := "/v1/rag/collections/" + escapePathSegment(name) + "/retrieve-ranked-full-text-documents"
	spec, err := withJSONBody(requestSpec{method: methodPost, path: path, collectionID: collectionID}, body)
	if err != nil {
		return nil, err
	}
	var out RankedDocumentResponse
	if err := c.doJSON(ctx, spec, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// MigrateRagEmbeddings kicks off an embedding migration
// (POST /v1/rag/collections/{name}/migrate-embeddings).
func (c *Client) MigrateRagEmbeddings(ctx context.Context, name string, body any) (json.RawMessage, error) {
	return c.rawSend(ctx, methodPost, "/v1/rag/collections/"+escapePathSegment(name)+"/migrate-embeddings", body)
}

// GetRagMigrationJob polls an embedding-migration job
// (GET /v1/rag/collections/{name}/migrate-embeddings/{jobID}).
func (c *Client) GetRagMigrationJob(ctx context.Context, name, jobID string) (json.RawMessage, error) {
	path := "/v1/rag/collections/" + escapePathSegment(name) + "/migrate-embeddings/" + escapePathSegment(jobID)
	return c.rawGet(ctx, path)
}

// CreateRagLexicalDocument submits text to a lexical collection.
// Pro 0.9.0 serves the lexical routes when lexical intake is configured.
// It calls POST /v1/rag/lexical-collections/{collectionID}/documents and returns
// the job to poll. body.JobId is a caller-chosen ULID, so resubmitting the same
// ID and text is safe.
func (c *Client) CreateRagLexicalDocument(
	ctx context.Context,
	collectionID string,
	body LexicalDocumentSubmission,
) (*CreateDocumentAsyncResponse, error) {
	path := "/v1/rag/lexical-collections/" + escapePathSegment(collectionID) + "/documents"
	spec, err := withJSONBody(requestSpec{method: methodPost, path: path, retrySafe: true}, body)
	if err != nil {
		return nil, err
	}
	var out CreateDocumentAsyncResponse
	if err := c.doJSON(ctx, spec, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// GetRagLexicalJob polls a lexical intake job.
// Pro 0.9.0 serves the lexical routes when lexical intake is configured.
// It calls GET /v1/rag/lexical-jobs/{jobID}; only the submitting credential can poll.
func (c *Client) GetRagLexicalJob(ctx context.Context, jobID string) (*RagJobStatusResponse, error) {
	var out RagJobStatusResponse
	if err := c.getJSON(ctx, "/v1/rag/lexical-jobs/"+escapePathSegment(jobID), &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// GetRagJob fetches a RAG job's status (GET /v1/rag/jobs/{jobID}).
func (c *Client) GetRagJob(ctx context.Context, jobID string) (json.RawMessage, error) {
	return c.rawGet(ctx, "/v1/rag/jobs/"+escapePathSegment(jobID))
}
