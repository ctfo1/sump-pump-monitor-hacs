# Sump Pump Monitor

A Home Assistant custom integration for monitoring one or more sump pumps using existing Home Assistant power-monitor entities. Each configured pump is represented as a Home Assistant device.

## Monitoring

The integration monitors:

- **Power monitor unavailable** — the selected power sensor is unknown or unavailable. A fixed one-minute grace period is used before an alert is sent; monitoring resumes when the sensor returns. Availability is first checked once Home Assistant has finished starting, so slow-starting sensors do not cause an alert on every restart.
- **Power monitor switched off** — the optional smart-plug switch is explicitly off. An alert is sent once on an on-to-off transition, and is rearmed when the switch returns on. The alert latch is persisted so Home Assistant restarts do not repeat the same alert.
- **Pump running too long** — continuous runtime exceeds the configured maximum.
- **High power draw** — the current run's average draw exceeds the historical average of up to the 20 most recent completed cycles by the configured percentage. Readings from the first 5 seconds of a run (motor start-up surge) are ignored.
- **Heavy cycling** — cycle frequency in the configured rolling window exceeds the historical expected rate. The baseline uses up to 20 completed cycles from before the window and requires at least 10. One alert is sent per heavy-cycling episode; it rearms once the condition clears.

A pump reporting 0 W while its power monitor is available and switched on is a normal **pump off** condition.

## Pump device controls

When a power-monitor switch is configured for a pump, the pump device includes a **Power Monitor Control** toggle in its Controls section. It mirrors the selected switch's live state and forwards on/off commands to that same switch entity. If the underlying switch is unavailable, the control remains visible but unavailable. Pumps without a configured switch do not get this control.

## Cycle history

Completed cycles are persisted independently for each pump with their start time, end time, duration, average power, and peak power. History is stored by the integration, not in helper entities or Recorder, and survives Home Assistant restarts.

The **Cycle History** sensor reports the number of retained cycles and a compact summary of the latest cycle. It intentionally does not duplicate the full history in entity attributes.

When a cycle completes, the integration fires the `sump_pump_monitor_cycle_completed` Home Assistant event. The event data contains:

- `pump_id` and `pump_name`
- `start` and `end` timestamps
- `duration` in seconds
- `average_power` and `peak_power` in watts

Automations can listen for this event to process each completed cycle immediately.

Default history retention is **90 days** and **2,000 cycles per pump**. Both limits can be changed from **Cycle history settings**.

## Installation with HACS

1. Open **HACS → Integrations**.
2. Select the three-dot menu → **Custom repositories**.
3. Add this GitHub repository URL and select **Integration**.
4. Install **Sump Pump Monitor** and restart Home Assistant.
5. Go to **Settings → Devices & services → Add integration** and search for **Sump Pump Monitor**.

## Configuration

For each pump, configure its name, power sensor, and optional power-monitor switch. Additional thresholds and rolling-window settings are available as device configuration entities. The integration-wide notification target can be a Home Assistant `notify` entity (including Notification Group helpers) or a notify action such as `notify.mobile_app_<phone>` for Companion App push notifications.

Historical baselines use fixed sample counts: up to 20 recent completed cycles, with a minimum of 10 cycles for heavy-cycling evaluation. These counts are not configuration options.

Requires Home Assistant 2025.8 or later. Entries created by earlier releases of this integration are migrated automatically.

The integration retains up to 300 power samples for the current run (approximately 50 minutes when the source reports every 10 seconds).

## Operational notes

If Home Assistant starts while a pump is already running, the actual start time is unknowable. Runtime measurement therefore begins when the integration observes the running pump after startup; it does not fabricate a historical start time, and that partial run is not recorded as a completed cycle.

If the power sensor drops out for one minute or less while the pump is running and the pump is still running when it returns, the run continues from its original start time, so a stuck pump behind a flaky sensor still reaches the runtime limit. After a longer outage, runtime is measured afresh and the run is not recorded as a cycle.

Removing a pump also removes its device, entities and stored history.

The integration is event-driven and reacts to state changes from the configured power sensor and optional switch. It is intended as a monitoring aid, not as a replacement for independent sump-pump safety measures.
