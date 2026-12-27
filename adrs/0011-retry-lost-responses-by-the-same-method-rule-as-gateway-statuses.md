---
status: accepted
date: 2026-12-27
decision-makers: ["Na'aman Hirschfeld"]
---

# Retry lost responses by the same method rule as gateway statuses

## Context and Problem Statement

With retries enabled, the clients did not repeat a `POST` after a 502, 503 or 504 without an opt-in, but did repeat it
when the response was lost. Both leave the server's outcome unknown, so a lost response could duplicate a submission.

## Considered Options

* Apply the gateway-status method rule to lost responses, and still retry failures to connect
* Keep retrying every transport failure and document the duplicate risk

## Decision Outcome

Chosen option: "Apply the gateway-status method rule to lost responses, and still retry failures to connect", because
a request that never left the client cannot duplicate anything, and any other lost response is as uncertain as a 502.

### Consequences

* Good, because enrichment, auto-tune and other submissions are sent once unless the caller opts in.
* Bad, because read-only `POST` requests such as search are no longer retried after a lost response.

### Confirmation

The retry tests of all three languages count attempts for a lost response, with and without the opt-in, for a
failure to connect and for keyed extraction.
