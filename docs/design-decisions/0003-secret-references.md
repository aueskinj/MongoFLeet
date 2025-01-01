# ADR 0003: Secrets are references

Status: accepted

## Context

Manifests are committed to Git and printed in diagnostics.

## Decision

Manifest models accept only `{provider, key}` references. There is no field that takes a password or private key.

## Consequences

Secret providers resolve references at execution time (phase 6). Development uses the `env` provider, which production rejects.
