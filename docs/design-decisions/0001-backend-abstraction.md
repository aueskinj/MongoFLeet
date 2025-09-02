# ADR 0001: Backend abstraction

Status: accepted

## Context

Juju, Linux and Docker expose different primitives, and business logic must not branch on which one is in use.

## Decision

An abstract `Backend` class defines the operations. Each backend declares a capability set, and backends are registered explicitly in a `BackendRegistry` that is passed to callers. No entry-point discovery or global registry.

## Consequences

Capability mismatches are reported before any change. Adding a backend needs no orchestration change. Registration is one explicit line.

## Amendment (phase 2)

`execute` also receives the manifest: a member alone does not carry the replica set
name, version or fleet identity that a real backend needs.
