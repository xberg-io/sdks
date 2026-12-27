---
status: accepted
date: 2026-12-27
decision-makers: ["Na'aman Hirschfeld"]
---

# Warn rather than fail on a lagging demo surface at release

## Context and Problem Statement

The live census requires the Enterprise demo to serve every operation in the vendored `spec/api` document, and
publishing waits for the census. A spec sync can land before the demo runs that server build, which blocks a release
on a server the SDK does not control.

## Considered Options

* Warn about missing operations when a release calls the census, and fail on nightly and manual runs
* Enforce the row only when the demo reports a version at or above the vendored spec's

## Decision Outcome

Chosen option: "Warn about missing operations when a release calls the census, and fail on nightly and manual runs",
because the vendored specs carry a fixed `info.version`, so there is no version to compare the demo against.

### Consequences

* Good, because a lagging demo no longer blocks a publish.
* Bad, because a release can ship a client method the demo does not serve, visible only as a workflow warning.

### Confirmation

`scripts/tests/test_ci_workflows.py` pins `XBERG_LIVE_SURFACE_GATE` in `live-deployments.yml`, and the census tests of
all three languages cover both modes. A surface document that cannot be fetched or parsed still fails the row.
