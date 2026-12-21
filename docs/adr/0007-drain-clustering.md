# 0007. Drain-style log template clustering

* Status: Accepted
* Date: 2026-12-21

## Context

Engineers need to see "which kinds of message are new or growing" without writing rules for each one. Head-unit logs contain numbers, IDs and addresses that make identical events look different.

## Decision

* Mask variable parts first (numbers, hex, UUIDs, IP addresses) with `<*>`, keeping tokens such as DTC codes intact.
* Group the masked messages with a simplified Drain algorithm: route by token count and leading tokens, then join the most similar template above a threshold, generalising differing tokens to `<*>`.
* A cluster ID is a stable hash of the template, so the same template gets the same ID across runs and `cvlog diff` can match clusters.
* Rank clusters by spread across files, size, or a score that combines both with severity.

## Consequences

* Deterministic, fast, needs no training.
* Very different messages with the same structure can merge. The masking and the threshold are configurable.

## Alternatives considered

* Machine-learning embeddings: heavier, non-deterministic and hard to explain. Possibly an optional plug-in later.
