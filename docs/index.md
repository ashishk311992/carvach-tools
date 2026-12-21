# CarVach open-source automotive tools

Free, offline command-line tools for automotive engineers.

* **`cvsynth`** generates realistic, labelled synthetic EV fleet data: signal time series, DBC-encoded CAN logs and head-unit DLT logs, with injected faults and ground-truth labels.
* **`cvlog`** reads DLT, CAN and text logs in bulk, flags issues, groups failures that share a cause, compares runs and writes a self-contained HTML report.

Both tools run fully offline and send no usage data. All data in this project is synthetic.

Start with [Getting started](getting-started.md).

!!! note "Synthetic data is not safety evidence"
    Data from `cvsynth` is for testing tools, pipelines and people. It does not show that a real vehicle or ECU is safe or correct.
