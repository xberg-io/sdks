---
title: Jobs and polling
description: Submit, poll, terminal statuses, the wait helpers, and timeouts.
---

## The job lifecycle

`POST /v1/extract` never returns extracted content — it returns one job id per submitted document
with status `pending`, HTTP **202**. A job then moves through zero or more intermediate states
until it reaches a terminal status: `completed`, `partial_success`, `completed_with_errors`,
`failed` or `cancelled`. The first three carry a usable result; the other two are failures the
wait helpers raise on rather than return. Pro 0.9.0 and later report `completed_with_errors` when
some structured fields did not match the requested schema.

`GET /v1/jobs/{id}` fetches the current status. `GET /v1/jobs/{id}/result` fetches the stored
result document and answers **409** until the job reaches a terminal successful status.

Job detail reads return an extraction or crawl record on both tiers. Python and TypeScript
expose `job_type` for narrowing before accessing variant fields. Go returns `GetJobResponse`;
decode its extraction or crawl variant with `AsGetJobResponse0` or `AsGetJobResponse1`.
The wait and batch extraction helpers return extraction records and reject crawl IDs.

## Polling by hand

```python title="Python"
from pathlib import Path

from xberg_io_sdk import XbergClient

with XbergClient(api_key="kz_...", base_url="https://xberg.example.com") as client:
    job = client.extract(file=Path("invoice.pdf"))
    current = client.get_job(str(job.id))
    if current.job_type == "extraction":
        print(current.filename, current.status)
```

```ts title="TypeScript"
import { XbergClient } from "@xberg-io/sdk";

const client = new XbergClient({ baseUrl: "https://xberg.example.com", apiKey: process.env.XBERG_API_KEY! });

const job = await client.extract({ file: { name: "invoice.pdf", data, mimeType: "application/pdf" } });
const current = await client.getJob(job.id);
if (current.job_type === "extraction") {
  console.log(current.filename, current.status);
}
```

```go title="Go"
job, err := client.Extract(ctx, xberg.FileSource{Name: "invoice.pdf", Reader: file}, nil)
if err != nil {
    log.Fatal(err)
}
current, err := client.GetJob(ctx, job.Id.String())
if err != nil {
    log.Fatal(err)
}
extraction, err := current.AsGetJobResponse0()
if err != nil || extraction.JobType != "extraction" {
    log.Fatal("Expected an extraction job")
}
fmt.Println(extraction.Filename, extraction.Status)
```

## The wait helpers

`wait_for_job` / `waitForJob` / `WaitForJob` poll `GET /v1/jobs/{id}` until the job reaches a
terminal status, backing off between polls, and raise instead of returning a failed job:

```python title="Python"
from xberg_io_sdk.errors import TimeoutError as XbergTimeoutError, XbergError

try:
    result = client.wait_for_job(job.id, timeout=120, poll_interval=1.0, backoff="exponential")
except XbergTimeoutError:
    print("still running after 120s")
except XbergError as exc:
    print(f"job failed: {exc}")
```

```ts title="TypeScript"
import { TimeoutError, XbergError } from "@xberg-io/sdk";

try {
  const result = await client.waitForJob(job.id, { timeoutMs: 120_000, pollIntervalMs: 1000 });
} catch (err) {
  if (err instanceof TimeoutError) {
    console.log("still running after 120s");
  } else if (err instanceof XbergError) {
    console.log(`job failed: ${err.message}`);
  }
}
```

```go title="Go"
result, err := client.WaitForJob(ctx, job.Id.String(), &xberg.WaitOptions{
    Timeout:      120 * time.Second,
    PollInterval: time.Second,
    Backoff:      xberg.BackoffExponential,
})
var timeoutErr *xberg.TimeoutError
if errors.As(err, &timeoutErr) {
    fmt.Println("still running after 120s")
}
```

Defaults (all three clients): a 5-minute wait timeout, a 1-second initial poll interval, and
exponential backoff capped at 30 seconds. Raise the **wait** timeout for large documents rather
than the per-request timeout — the poll itself is always a short status read; only the wait loop
needs to span the whole extraction.

`wait_for_jobs` / `waitForJobs` / `WaitForJobs` return results in the caller's original order, including
repeated IDs. On Pro 0.8.10 or later and Enterprise 0.8.9 or later, they check up to 100 unique outstanding
IDs per `POST /v1/jobs/status` request. The SDK falls back to paced individual reads on older
versions, including Pro 0.8.7, when the server reports that the batch route is absent. Other batch
failures surface as errors. A job ending in `failed` or `cancelled` causes the wait to raise. All
three clients apply poll rate-limit cooldowns across waits on the same client. Cancellation uses a
separate cooldown.

`extract_and_wait` / `extractAndWait` / `ExtractAndWait` combine submit and wait in one call — see
the quickstart for the single-document form.

## Page inventory

`get_job_page_inventory` / `getJobPageInventory` / `GetJobPageInventory` return the available
one-based PNG page numbers, which can be sparse. Both editions accept an authorized project selector
for this operation. Pass `project_id` in Python, `projectId` in TypeScript, or call
`GetJobPageInventoryForProject` in Go.

## Cancelling and listing

`cancel_job` / `cancelJob` / `CancelJob` issues `DELETE /v1/jobs/{id}` and is idempotent: a job
already in a terminal state also answers 204. `list_jobs` / `listJobs` / `ListJobs` paginates
`GET /v1/jobs` with `limit`/`offset`.

The per-cancel deadline described below was added in 0.17.0. In earlier versions a rate-limited
cancel is bounded by the client's request timeout.

A rate-limited cancel retries only after the server's `Retry-After`, and by default only within the
client's request timeout (30 seconds unless configured). To wait out a longer `Retry-After`, give
the cancel its own deadline: `timeout` in Python, `timeoutMs` in TypeScript, or a context deadline
in Go. When the delay would outlast that deadline, the cancel raises a timeout without sending
again, so you can retry it later:

```python title="Python"
from xberg_io_sdk.errors import TimeoutError as XbergTimeoutError

try:
    client.cancel_job(str(job.id), timeout=120)
except XbergTimeoutError:
    print("still rate limited after 120s; try cancelling again later")
```

```ts title="TypeScript"
import { TimeoutError } from "@xberg-io/sdk";

try {
  await client.cancelJob(job.id, { timeoutMs: 120_000 });
} catch (err) {
  if (err instanceof TimeoutError) {
    console.log("still rate limited after 120s; try cancelling again later");
  } else {
    throw err;
  }
}
```

```go title="Go"
cancelCtx, cancel := context.WithTimeout(ctx, 2*time.Minute)
defer cancel()
if err := client.CancelJob(cancelCtx, job.Id.String()); errors.Is(err, context.DeadlineExceeded) {
    fmt.Println("still rate limited after 2m; try cancelling again later")
} else if err != nil {
    log.Fatal(err)
}
```

## Partial success

A batch can end with one job `completed` and another `partial_success` for a different document in
the same request — jobs are independent even when submitted together. A `partial_success` job's
result carries per-document errors alongside whatever did extract; read those before assuming the
whole batch failed. On Pro, a `completed_with_errors` job's result lists the structured fields that
failed the schema in `structured_errors`. See [Batches](/guides/batches/) for how batch results correlate back to inputs.

## Selecting a Pro project

For a job in a specific Pro project, Python's synchronous and asynchronous helpers accept
`project_id=project_id`. Pass it to extraction and to subsequent job, result, page, listing,
cancellation and polling calls. TypeScript accepts the equivalent `{ projectId }` option.

In Go, derive `projectCtx := xberg.WithProProject(ctx, projectID)` and pass that context to the
existing extraction and job methods. The selection follows internal job reads and polling, and
concurrent contexts can select different projects on the same client.

Explicit project selection requires Pro. The SDK sends `X-Project-ID` when submitting extraction
and `project_id` when reading or cancelling jobs. Calls without a selection keep their existing
request URLs. Go's project context leaves unrelated routes unchanged.
