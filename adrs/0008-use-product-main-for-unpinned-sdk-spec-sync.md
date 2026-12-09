---
status: accepted
date: 2026-12-09
decision-makers: ["Na'aman Hirschfeld"]
amends: ["0004"]
---

# Use product main for unpinned SDK spec sync

## Context and Problem Statement

The upstream product repository now develops and publishes its API changes on `main`. The unpinned SDK refresh still points to the retired `development` branch, so it fails at checkout before it can detect OpenAPI drift. Manually supplied and release-supplied refs still provide reproducible inputs.

## Considered Options

* Default unpinned refreshes to product `main` and preserve explicit refs.
* Require an explicit release ref for every refresh, including scheduled drift detection.

## Decision Outcome

Chosen option: "Default unpinned refreshes to product `main` and preserve explicit refs", because scheduled and manual refreshes need to detect drift on the branch that receives product changes. An explicit ref still takes precedence, and SDK release preparation verifies the schema for each edition against the appropriate released product revision.

### Consequences

* Good, because scheduled and blank manual refreshes can identify current drift and open a reviewable update.
* Good, because release-driven refreshes retain their exact provenance.
* Bad, because a preview refresh from `main` may include operations that have yet to ship. Verify release compatibility against released product refs before publishing SDKs.

### Confirmation

The default and explicit-ref cases are exercised in `scripts/tests/spec-sync.bats`. The sync workflow records the resolved revision and normalizes all three schema planes before generating a refresh pull request.
