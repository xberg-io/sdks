---
title: Extracting documents
description: Single documents, batches, and the options that shape a result.
---

## Submitting

`POST /v1/extract` accepts up to **10 documents** per request on both tiers, as either
`application/json` with base64 bytes or `multipart/form-data` with raw bytes. The SDK extraction methods use
multipart, avoiding the base64 expansion required by JSON uploads.

The response is **202** with one job id per document — never the extracted content. Extraction is
asynchronous on both tiers precisely so a large document cannot ride on a single HTTP request.

## Batches

A batch is a fan-out, not a single unit of work: each document becomes its own job with its own id
and its own result. That matters for failure handling — one document failing does not discard the
others, and each job reports its own status.

[Job wait helpers](/guides/jobs/) coordinate polling for a set of job IDs.

## Classification providers on Pro

`get_classification_capabilities` / `getClassificationCapabilities` /
`GetClassificationCapabilities` report the local providers available to an admitted Pro project.
Supply a signed human session. Pass a project selector when the request should use an authorized
project other than the session's default.

## Redacting plain text

Standalone text redaction requires a licensed Standard Pro singleton with authentication enabled
or an admitted Enterprise Standard deployment using the legacy data plane. Use `get_text_redaction_capabilities` /
`getTextRedactionCapabilities` / `GetTextRedactionCapabilities` with a signed human session to check
availability for the selected project.

`redact_text` / `redactText` / `RedactText` accept plain text with local redaction patterns and optional
literal terms. Use a full-write key or supply a signed human session explicitly. The SDK sets the
signed session mode when you pass that session. The response includes redacted text and replacement
counts. Review the text before sharing it.

## Confirming a registered Pro upload

Reserve a receipt with `reserve_registered_extraction_attempt` /
`reserveRegisteredExtractionAttempt` / `ReserveRegisteredExtractionAttempt` before uploading.
Supply a signed human session and the authorized project. The receipt contains an attempt ID,
the eventual job ID, and the reservation expiry.

Pass the attempt ID and the same session when registering the document. Use
`registration_attempt_id` and `session_token` in Python, `registrationAttemptId` and `sessionToken`
in TypeScript, or `RegisterExtractionDocumentWithAttempt` in Go.

If the upload response is lost, query `get_registered_extraction_attempt` /
`getRegisteredExtractionAttempt` / `GetRegisteredExtractionAttempt` with that attempt ID and
session. An accepted receipt confirms registration. A pending receipt or a 404 leaves the outcome
unconfirmed. Keep the receipt and check again before uploading another copy.

## Reading results

`GET /v1/jobs/{id}/result` returns the job's documents. Each carries `content`, `mime_type`,
`metadata`, `tables` and `counts` — the last being `{pages, tables, images}`. Read the `results`
collection inside the job-result envelope; the envelope is not itself an extracted document.

A job can end `partial_success`: some documents extracted, others did not. The per-document errors
list says which, and why.

## Document versions on Enterprise

Supply a stable UUID to associate later extractions with the same document. Python accepts
`document_id` on `extract` and `extract_and_wait`; TypeScript accepts `documentId` on `extract`
and `extractAndWait`. Go uses `ExtractOptions.DocumentIDs`, with one entry for a single file.

For batches, supply one entry per file using Python `document_ids`, TypeScript `documentIds`, or
Go `ExtractOptions.DocumentIDs`. Use `None`, `null`, or `nil` for files without lineage. Duplicate
filenames must carry the same ID, including whether the ID is absent; use distinct filenames to
assign different IDs. Invalid IDs and conflicting assignments fail before the SDK reads file data.

These options require Enterprise. Omitting IDs preserves ordinary extraction on either tier.
