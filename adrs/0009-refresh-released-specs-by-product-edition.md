---
status: accepted
date: 2026-12-09
decision-makers: ["Na'aman Hirschfeld"]
amends: ["0004", "0008"]
---

# Refresh released specs by product edition

## Context and Problem Statement

Pro and Enterprise can publish from different source revisions. Refreshing all vendored OpenAPI documents from either tag can change the other edition's contract before that contract ships.

## Considered Options

* Refresh only the documents that belong to the edition named by a release tag.
* Refresh every document from whichever release tag triggered the sync.

## Decision Outcome

Chosen option: "Refresh only the documents that belong to the edition named by a release tag", because independently published editions need independent released baselines. A Pro tag refreshes the Pro document. An Enterprise tag refreshes its data-plane and control-plane documents together. Scheduled and unpinned manual refreshes still scan all three documents from product main as described in ADR 0008.

### Consequences

* Good, because either edition can publish first without overwriting the other edition's vendored documents.
* Bad, because separate release tags can require separate refresh pull requests and recorded source revisions.

### Confirmation

The resolver tests in `scripts/tests/spec-sync.bats` cover both tag prefixes and reject contradictory editions. The fixtures in `scripts/tests/spec-fetch.bats` run the normalizer and verify the other edition's files stay byte-identical.
