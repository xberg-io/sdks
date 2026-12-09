---
title: Errors and retries
description: The error hierarchy, what is retried, and what is not.
---

## The error envelope

Every error response carries the same JSON shape:

```json
{ "error": { "code": "validation", "message": "documents must not be empty" } }
```

`code` is a stable identifier you can branch on; `message` is for humans and may change. Some errors
add a `details` object with structured context; a timeout carries the limit that fired and its
length:

```json
{
  "error": {
    "code": "gateway_timeout",
    "details": { "limit": "handler", "timeout_seconds": 30 },
    "message": "The server did not produce a response in time"
  }
}
```

Older servers send a flat `{ "error": "<code>", "message": "..." }` body instead. All three clients
decode both shapes and use the server's message as the error message:

| Client | Fields on every error |
| --- | --- |
| Python | `status`, `code`, `message`, `details` (a `dict`) |
| TypeScript | `status`, `code`, `message`, `details` |
| Go | `Status`, `Code`, `Message`, `Details` (`json.RawMessage`) |

## The hierarchy

Each client maps status codes onto typed errors:

| Condition | Error |
| --- | --- |
| 401, 403 | authentication error |
| 400 | validation error; Go also maps 422, and TypeScript 422 and every 4xx not listed here |
| 404 | not-found error |
| 408 | `RequestTimeoutError`: the request body stopped arriving; carries the limit and timeout length |
| 410 | `ResultExpiredError`: the stored result has expired |
| 412 | `PreconditionFailedError`: the `If-Match` version is stale |
| 428 | `PreconditionRequiredError`: the request needs `If-Match` |
| 429 | rate-limit error, carrying the retry delay when the server sends one |
| 504 | `GatewayTimeoutError`, a server error; carries the limit and timeout length |
| other 5xx | server error |
| client-side timeout | timeout error |
| method not on this tier | tier error, raised before the request |

All of them descend from one base error, so you can catch broadly or narrowly. The timeout fields
are `limit` and `timeout_seconds` in Python, `limit` and `timeoutSeconds` in TypeScript, and `Limit`
and `TimeoutSeconds` in Go. `GatewayTimeoutError` is a server error in every client, so an existing
server-error check still matches a 504. In TypeScript the 408, 410, 412 and 428 classes extend
`ValidationError`, the class those statuses mapped to before, so `instanceof ValidationError` still
matches them; in Python and Go they derive from the base error.

## Job wait and cancellation deadlines

Job waits and cancellation retry HTTP 429 within the operation's deadline, even with general
retries disabled. The clients wait at least as long as `Retry-After` specifies and add a small
random delay so many callers do not retry at the same instant. If the delay extends past the
deadline, the operation times out before retrying. Concurrent waits on the same client share
the polling cooldown across batch checks and job metadata reads. Cancellation has its own cooldown,
so throttled polling does not delay a cancellation.

The wait timeout includes status checks and reads of terminal job records. It defaults to five
minutes. In Go an earlier context deadline takes precedence. In TypeScript you can stop the wait
with an `AbortSignal`. Cancellation uses the request timeout, which defaults to 30 seconds.

## General retries

Other automatic retries are off by default. Set `retries` in Python or TypeScript, or
`WithRetries(n)` in Go, to enable them. Enabled retries use exponential backoff by default. The
default status set is 429, 502, 503 and 504. Python and TypeScript let you replace it with
`retry_on` and `retryOn`. Go uses a fixed set. Python and TypeScript event streams skip retries.

With general retries enabled, 429 is eligible for retry across methods. The clients filter
502, 503 and 504 by whether the operation is safe to repeat. A gateway error can arrive after
the server has accepted a submission. The default policy retries eligible reads and idempotent
methods without `If-Match`. Batch status is a read operation even though it uses `POST`.

The clients do not replay an unkeyed extraction submission after a transport failure. On a
supported Pro deployment, use `POST /v1/extract/keyed` when you need to repeat a submission
after losing the response. A 408 is outside the default retry set.

For other writes you can safely repeat, these options extend status retries:

| Client | Option |
| --- | --- |
| Python | `retry_non_idempotent=True` |
| TypeScript | `retryNonIdempotent: true` |
| Go | `WithRetryNonIdempotent(true)` |

Versioned data-room writes that carry `If-Match` use the non-idempotent retry policy for 502,
503, and 504 responses. Connection errors follow the client's transport-retry policy for the
operation. If the first attempt applied, a replay can fail with 412 because the resource's
version has changed.

Job cancellation returns 204 when the job is already terminal. Other `DELETE` endpoints can
return 404 on replay if the first attempt already removed the resource.
