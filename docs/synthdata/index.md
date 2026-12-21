# Synthetic vehicle data (`cvsynth`)

`cvsynth` simulates a fleet of electric vehicles and writes the result as signals, CAN logs and DLT logs, with labelled faults. Uses:

* test log analysers, dashboards, data pipelines and diagnostics without real vehicle data;
* train and evaluate anomaly-detection models against known ground truth;
* demos and training material that can be shared freely.

## How it works

1. **Scenario**: a YAML file sets the fleet, days, climate, driving, charging, outputs and faults ([Scenarios](scenarios.md)).
2. **Plan**: for each vehicle and day the generator plans trips (city, highway, traffic jam) and charging sessions. All randomness comes from one seed, split into a separate stream per vehicle, so adding a vehicle does not change the others.
3. **Simulate**: a simple physical model runs each trip at 1 Hz and each charge at 0.1 Hz:
    * road load (rolling resistance and aerodynamic drag on flat roads) and regenerative braking;
    * battery as open-circuit voltage plus internal resistance, with state of charge from current;
    * lumped thermal models for cells and motor, driven by losses and ambient temperature;
    * 12 V system with a DC-DC converter that is active when the vehicle is on;
    * wheel speeds with small per-wheel noise, and the odometer.
4. **Faults**: injected faults change the physics or the logs, and every visible effect is recorded as an episode ([Faults and labels](faults.md)).
5. **Write**: signals, CAN, DLT and labels are written, plus `manifest.json` with file hashes ([Outputs](outputs.md)).

Vehicle presets: `ev-4w` (car), `ev-3w` (three-wheeler), `ev-2w` (scooter). Each sets mass, drag, battery size, motor and charger limits. Override any parameter under `vehicle.overrides`.

## Limits

The models aim for plausible behaviour (consumption, temperatures, voltages in sensible ranges), not for a calibrated digital twin. There is no gradient, no tyre slip, no HVAC load model, and drivers are statistical. Use the data to exercise tools, not to draw conclusions about real vehicles.
