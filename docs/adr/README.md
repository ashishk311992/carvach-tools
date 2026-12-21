# Architecture decision records

Each record explains one significant decision: the context, the choice and its consequences. Copy [0000-template.md](0000-template.md) for a new record, give it the next number, and set the status to Proposed until Ashish accepts it.

| No. | Decision | Status |
|---|---|---|
| [0001](0001-monorepo.md) | One repository with two packages | **Proposed** |
| [0002](0002-python-stack.md) | Python 3.11, Typer, Polars and PyArrow | Accepted |
| [0003](0003-clean-room-synthetic-data.md) | Clean-room implementation and synthetic data only | Accepted |
| [0004](0004-licence-and-dependencies.md) | Apache 2.0 and the dependency licence policy | Accepted |
| [0005](0005-own-dlt-codec.md) | Our own DLT reader and writer | Accepted |
| [0006](0006-event-table.md) | One Parquet event table for every input | Accepted |
| [0007](0007-drain-clustering.md) | Drain-style log template clustering | Accepted |
| [0008](0008-ground-truth-oracle.md) | Generator ground truth as the analyser's test oracle | Accepted |
| [0009](0009-offline-and-silent.md) | Offline and silent | Accepted |

"Accepted" here means accepted for this first draft. All records are open to Ashish's review in the first pull request.
