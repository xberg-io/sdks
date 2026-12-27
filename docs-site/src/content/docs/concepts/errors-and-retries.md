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

| Client     | Fields on every error                                      |
| ---------- | ---------------------------------------------------------- |
| Python     | `status`, `code`, `message`, `details` (a `dict`)          |
| TypeScript | `status`, `code`, `message`, `details`                     |
| Go         | `Status`, `Code`, `Message`, `Details` (`json.RawMessage`) |

## The hierarchy

Each client maps status codes onto typed errors:

| Condition               | Error                                                                                           |
| ----------------------- | ----------------------------------------------------------------------------------------------- |
| 401, 403                | authentication error                                                                            |
| 400, 422                | validation error; TypeScript also maps every 4xx not listed here                                |
| 404                     | not-found error                                                                                 |
| 408                     | `RequestTimeoutError`: the request body stopped arriving; carries the limit and timeout length  |
| 409                     | `ConflictError`: the request clashes with the resource's current state; `code` says how         |
| 410                     | `ResultExpiredError`: the stored result has expired                                             |
| 412                     | `PreconditionFailedError`: the `If-Match` version is stale                                      |
| 413                     | `PayloadTooLargeError`: the request body or requested file exceeds a limit                      |
| 428                     | `PreconditionRequiredError`: the request needs `If-Match`                                       |
| 429                     | rate-limit error, carrying the retry delay when the server sends one                            |
| 504                     | `GatewayTimeoutError`, a server error; carries the limit and timeout length                     |
| other 5xx               | server error                                                                                    |
| client-side timeout     | timeout error                                                                                   |
| method not on this tier | `TierError`, raised before the request; names the method, the tier it needs and the actual tier |

All of them descend from one base error, so you can catch broadly or narrowly. The timeout fields
are `limit` and `timeout_seconds` in Python, `limit` and `timeoutSeconds` in TypeScript, and `Limit`
and `TimeoutSeconds` in Go. `GatewayTimeoutError` is a server error in every client, so an existing
server-error check still matches a 504. In TypeScript the 408, 409, 410, 412, 413 and 428 classes extend
`ValidationError`, the class those statuses mapped to before, so `instanceof ValidationError` still
matches them; in Python and Go they derive from the base error.

## What gets retried

Retries are **off by default**; set the retry count to enable them. For ordinary requests,
all three clients retry transport failures and HTTP 429, 502, 503 and 504, subject to the method
rules below,
with exponential backoff. Python and TypeScript event streams are not retried.
Python and TypeScript let you replace the status set with `retry_on` and `retryOn` respectively.
Go uses the fixed status set. A server-provided `Retry-After` can extend the delay.
Go caps its own exponential backoff at 30 seconds and honors longer server delays.

All three clients filter status retries by HTTP method. A 502, 503 or 504 can arrive after the
server has already accepted the work — a 504 from the handler timeout races a job that was
enqueued — so replaying a `POST` or `PATCH` can submit it twice. The clients therefore retry those
statuses only for `GET`, `HEAD`, `OPTIONS`, `PUT` and `DELETE`, and retry 429 for every method,
because a rate-limited request did no work. Batch job status is a read operation and is retried
like a `GET`, as is lexical submission. Keyed extraction is also replayed after a lost response. Use the following options to opt in to
retries for other `POST` and `PATCH` requests.

| Client     | Option                         |
| ---------- | ------------------------------ |
| Python     | `retry_non_idempotent=True`    |
| TypeScript | `retryNonIdempotent: true`     |
| Go         | `WithRetryNonIdempotent(true)` |

A request that carries `If-Match`, such as the versioned data-room writes (`update_room`,
`reorder_room_items`, `set_room_publication` and their TypeScript and Go counterparts), counts as
non-idempotent even when it is a `PUT`: once an attempt applied, the version moved, so a replay can
only fail with 412. It is retried on 502, 503 or 504 only with the option above. A read that carries
`If-Match`, such as a conditional room item download, is retried like any other `GET`.

A one-use local upload (`put_local_upload`, `putLocalUpload`, `PutLocalUpload`) is the one `PUT` that
is never repeated after a 502, 503, 504 or lost response, even with the option above. Its token may
already be spent, and the repeat's 404 would hide the first error. Request a new upload instead.

`DELETE` stays retryable. When the first attempt applied before the failure, the replay finds
nothing to delete and answers 404, raised as `NotFoundError` (`*NotFoundError` in Go); treat that
404 after a retried delete as already gone.

The status set still decides which statuses are considered at all. 408 is not retried by default:
a stalled upload body is not fixed by sending it again unchanged.

A transport failure may occur after the server accepts a write, so a lost response follows the same
method rule as a 502: `POST`, `PATCH` and `If-Match` writes, such as enrichment and auto-tune
submissions, are not repeated without the option above. A failure to connect sent nothing and is
retried. The exceptions are ordinary extraction submissions, standalone redaction and session
rebinding, which the option does not cover, and one-time writes such as membership changes, which
TypeScript and Go never repeat after a transport failure. (SDK 0.16.0 and earlier repeat other
writes after a lost response.)

## Job polling deadlines

The wait timeout includes status requests, backoff, and rate-limit cooldowns. A polling response
that arrives after the deadline yields a timeout. Blocking Python transports receive the remaining
budget for the request, but their phase timeouts can allow the call to return after that deadline.

When a job poll receives HTTP 429, waits on the same SDK client share the server's retry delay.
Each waiting request adds its own small random delay before retrying. Cancellation has a separate
cooldown. A job ending in `failed` or `cancelled` causes the wait to raise.
A cancel waits out that cooldown only within its own deadline, the client's request timeout unless
you [extend it](/guides/jobs/#cancelling-and-listing) (added in 0.17.0).
