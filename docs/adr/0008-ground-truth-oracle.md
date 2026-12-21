# 0008. Generator ground truth as the analyser's test oracle

* Status: Accepted
* Date: 2026-12-21

## Context

Without real logs, we need another way to show the analyser finds real problems and stays quiet on healthy data.

## Decision

* `cvsynth` writes the injected faults and their episodes as labels (`labels.csv`, `fault_events.csv`, `dtc_events.csv`).
* The analyser's integration tests generate a faulty fleet and a healthy fleet with fixed seeds, run `cvlog`, and score the findings against the labels:
  * recall of at least 95% per episode kind,
  * no high-severity findings on the healthy fleet apart from known benign chatter,
  * every CAN gap finding explained by an injected `can_loss`.

## Consequences

* Detector changes are measured, not guessed.
* The oracle is only as realistic as the generator. Both models and detectors must be reviewed with that in mind, and real-world limits stated in docs.
