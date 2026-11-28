# ADR 0001: Run the landscape on a real cloud, not only on emulators

- **Status:** Accepted
- **Date:** 2026-11 (GCP-01)
- **Deciders:** repository owner

## Context

Identity (IAM and ID tokens), Pub/Sub delivery, scale-to-zero revisions, traffic splitting and failure behaviour only show their real characteristics on a real cloud. Emulators are used in CI, but they do not prove how the system behaves when a VM stops, a push subscription pauses, or a revision is promoted.

## Options considered

A) Emulators and stand-ins only. B) A real Google Cloud project for the landscape, with emulators kept for CI.

## Decision

B. The five services run in one Google Cloud project in `us-central1`; the cloud scenario, the failure drills and the promotion pipeline run against it; CI keeps using emulators. The project is provisioned from Terraform so that it can be snapshotted and destroyed (see the teardown plan).

## Consequences

Evidence comes from real services, identities and failures (drills 1 to 4, the gated promotion). The cost is that cloud work depends on access to the project; the repository, tests and documents do not.
