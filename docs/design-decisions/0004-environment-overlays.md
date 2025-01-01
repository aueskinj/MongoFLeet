# ADR 0004: Environment overlays

Status: accepted

## Context

Environments differ in a few values and must not copy the whole manifest.

## Decision

Overlays are deep-merged onto the base. Mappings merge by key; lists of objects that all have a `name` merge by name; other lists are replaced. An overlay cannot delete a member or policy.

## Consequences

Removing something requires editing the base, which keeps removals explicit and reviewable.
