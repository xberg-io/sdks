---
title: Jobs and polling
description: Submit, poll, terminal statuses, the wait helpers, and timeouts.
---

## The job lifecycle

`POST /v1/extract` never returns extracted content — it returns one job id per submitted document
with status `pending`, HTTP **202**. A job then moves through zero or more intermediate states
until it reaches one of four terminal statuses: `completed`, `partial_success`, `failed` or
`cancelled`. Only `completed` and `partial_success` carry a usable result; the other two are
failures the wait helpers raise on rather than return.

`GET /v1/jobs/{id}` fetches the current status. `GET /v1/jobs/{id}/result` fetches the stored
result document and answers **409** until the job reaches a terminal successful status.

Job detail reads return an extraction or crawl record on both tiers. Python and TypeScript
expose `job_type` for narrowing before accessing variant fields. Go returns `GetJobResponse`;
decode its extraction or crawl variant with `AsGetJobResponse0` or `AsGetJobResponse1`.
The wait and batch extraction helpers return extraction records and reject crawl IDs.

## Rendered page inventory

Call `get_job_page_inventory` / `getJobPageInventory` / `GetJobPageInventory` to list the
rendered pages exposed by `GET /v1/jobs/{id}/pages` on Pro and Enterprise. Use an authorized
project selector when reading outside the client's default project. Supply `project_id` in
Python, `projectId` in TypeScript, or call `GetJobPageInventoryForProject` in Go. Use `get_job_page` /
`getJobPage` / `GetJobPage` to download a specific rendered page.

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

Use `wait_for_jobs` / `waitForJobs` / `WaitForJobs` for several jobs. The client sends up to 100
distinct outstanding IDs per request to `POST /v1/jobs/status`. Pro accepts read-scope keys on
this route when they have job-read access. The client reads full job records for terminal IDs.
Successful results follow the input order, including repeated IDs. The client spaces out
individual checks on older servers that report the batch status route as unavailable.

The wait deadline includes tier detection, polling, terminal record reads and
[rate-limit delays](/concepts/errors-and-retries/#job-wait-and-cancellation-deadlines).
The synchronous Python client checks the deadline between blocking transport operations.
A blocking operation can return after the deadline, in which case the wait raises a timeout.

`extract_and_wait` / `extractAndWait` / `ExtractAndWait` combine submit and wait in one call — see
the quickstart for the single-document form.

## Cancelling and listing

`cancel_job` / `cancelJob` / `CancelJob` issues `DELETE /v1/jobs/{id}` and is idempotent: a job
already in a terminal state also answers 204. A rate-limited cancel retries after `Retry-After`
within its deadline. Read the job to confirm its final state. `list_jobs` / `listJobs` / `ListJobs`
paginates `GET /v1/jobs` with `limit` and `offset`.

## Partial success

A batch can end with one job `completed` and another `partial_success` for a different document in
the same request — jobs are independent even when submitted together. A `partial_success` job's
result carries per-document errors alongside whatever did extract; read those before assuming the
whole batch failed. See [Batches](/guides/batches/) for how batch results correlate back to inputs.

## Selecting a Pro project

For a job in a specific Pro project, Python's synchronous and asynchronous helpers accept
`project_id=project_id`. Pass it to extraction and to subsequent job, result, page, listing,
cancellation and polling calls. TypeScript accepts the equivalent `{ projectId }` option.

In Go, derive `projectCtx := xberg.WithProProject(ctx, projectID)` and pass that context to the
existing extraction and job methods. The selection follows internal job reads and polling, and
concurrent contexts can select different projects on the same client.

Project selection for extraction, polling, and cancellation requires Pro. The SDK sends `X-Project-ID` when submitting extraction,
`project_id` in the batch status request body, and `project_id` in the query when reading or
cancelling individual jobs. Go's project context leaves unrelated routes unchanged.
