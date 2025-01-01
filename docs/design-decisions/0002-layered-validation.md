# ADR 0002: Layered validation

Status: accepted

## Context

A manifest can be well formed yet impossible on the chosen infrastructure, or possible yet dangerous.

## Decision

Validation runs in four layers: structural (Pydantic), semantic (MongoDB rules), capability (backend) and safety (operational risk). Findings carry a stable code and a severity. Any error blocks mutation through `require_valid`.

## Consequences

Static checks cannot see live cluster state; the planner must re-check quorum against the running replica set.
