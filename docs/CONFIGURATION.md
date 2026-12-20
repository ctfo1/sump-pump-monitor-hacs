# Configuration

## Initial setup

1. Install Sump Pump Monitor and restart Home Assistant.
2. Add **Sump Pump Monitor**.
3. Configure the pump name and the existing Home Assistant power sensor that reports the pump's electrical consumption.
4. Optionally select the smart-plug switch used to power the monitor.
5. Select a notification target if alerts are desired.

Additional pumps can be added from the integration's **Configure** menu, where **Rename pump** also changes a pump's name. Renaming keeps its cycle history, thresholds and entity IDs; the new name is used for the device and in alert messages. If you have renamed the device yourself on its device page, that name stays on the device page. A pump's power sensor, switch and thresholds are changed with the configuration entities on its device. The **Power Sensor** dropdown lists sensors reporting in W or kW; kW values are converted to watts. The **Power Monitor Switch** dropdown lists the switches on the power sensor's device, or all switches if that device has none. Both leave out hidden, configuration, diagnostic and Sump Pump Monitor entities. Changing either reloads the integration.

## Monitored conditions

### Power monitor unavailable

If the configured power sensor becomes `unknown` or `unavailable`, pump-cycle monitoring is suspended. A fixed one-minute grace period applies before an unavailable alert is sent. This delay is not configurable. The check starts only once Home Assistant has finished starting. When the sensor becomes available again, monitoring resumes and a recovery notification is sent if an outage alert had been issued.

### Power monitor switched off

If an optional power-monitor switch is configured and its state changes from on to off, the integration sends one switched-off alert. The alert latch is persisted across Home Assistant restarts, so a switch that remains off does not generate a new alert on every startup. Returning the switch to on clears the latch and rearms the next on-to-off alert.

If no previous switch state has been recorded, the first known state is treated as a baseline. This avoids a spurious alert merely because the switch is already off during initial setup. If Home Assistant was offline during an on-to-off transition and the last persisted state was on, startup detects the transition and sends one alert.

A pump drawing 0 W while the monitor is available and switched on is normal and is not an alert.

### Pump running too long

A run begins when power rises above the configured running threshold. If continuous runtime reaches **Maximum Run Duration**, a notification is sent once for that run.

If Home Assistant starts while the pump is already running, the actual start time is unknowable. Runtime measurement begins when the integration observes the running pump after startup; the integration does not invent a historical start time, and that partial run is not added to the cycle history.

If the power sensor is unavailable for one minute or less mid-run and the pump is still running when it returns, the run keeps its original start time.

### High power draw

The integration records average and peak power for each completed cycle. The historical average power baseline uses up to the 20 most recent completed cycles with usable average-power values.

During a run, the integration calculates the average power observed so far, ignoring readings from the first 5 seconds (motor start-up surge). The recorded cycle average also excludes those readings when later readings exist; the peak includes them. If that average exceeds the historical average by **High Power Threshold (%)**, the high-power condition is raised.

The current run's power buffer retains up to 300 samples. At a typical 10-second reporting interval, this represents approximately 50 minutes of readings.

### Heavy cycling

The integration uses recent completed cycle start times to calculate a historical average cycle interval. The configured **Heavy Usage Window** is converted to an expected number of cycles.

The baseline uses up to 20 completed cycles that started before the current window, and requires at least 10 such cycles before heavy-cycling evaluation becomes active. Excluding the window keeps a burst of cycling from becoming its own baseline. If the current number of completed cycles in the rolling window exceeds the historical expectation by **Heavy Cycling Threshold (%)**, the heavy-cycling condition is raised. One notification is sent per episode; the alert rearms once the condition clears.

## Historical cycle storage

Each completed cycle stores:

- Start date/time
- End date/time
- Duration
- Average running power
- Peak running power

Default retention is **90 days** and **2,000 cycles per pump**. Both limits are enforced, with the oldest records removed first.

History is stored in Home Assistant's integration storage and survives Home Assistant restarts. It is separate from Recorder retention.

The full history can be viewed with the `sump_pump_monitor.get_cycle_history` action or downloaded from diagnostics (see [Reviewing cycle history](#reviewing-cycle-history)).

When a cycle completes, the integration fires the `sump_pump_monitor_cycle_completed` Home Assistant event. Event data includes `pump_id`, `pump_name`, `start`, `end`, `duration`, `average_power`, and `peak_power`. The timestamps are local-time ISO 8601 strings; duration is in seconds and power values are in watts. Automations can listen for this event to process each completed cycle.

## Reviewing cycle history

- **Logbook:** each `sump_pump_monitor_cycle_completed` event carries the pump's `device_id`, so it appears in that device's Logbook with a one-line summary.
- **Statistics:** Power, Current Run Duration, Last Cycle Duration, Average Cycle Duration, Last Cycle Average Power, Last Cycle Peak Power, Historical Average Power, Cycles — 24 Hours and Runtime — 24 Hours use the `measurement` state class. Total Cycles uses `total_increasing`. Home Assistant keeps long-term statistics for these beyond Recorder retention.
- **Action:** `sump_pump_monitor.get_cycle_history` returns the stored cycles, oldest first. It accepts these optional fields:
  - `device_id`: one or more pump devices; all pumps by default.
  - `start` and `end`: limits on the cycle start time. A time without a time zone is treated as Home Assistant's local time.
  - `limit`: the most recent N cycles per pump.

  The response is `{"pumps": [{"pump_id", "name", "device_id", "cycles": [{"start", "end", "duration", "average_power", "peak_power"}]}]}`.
- **Diagnostics:** the integration and device diagnostics downloads include the pump configuration, the current state and the full cycle history.

## Default settings

- Running power threshold: **50 W**
- Maximum continuous runtime: **120 seconds**
- High power threshold: **20%**
- High-power baseline: **up to 20 recent completed cycles**
- Heavy usage window: **6 hours**
- Heavy cycling threshold: **50%**
- Heavy-cycling baseline: **at least 10 and up to 20 completed cycles from before the usage window**
- Power-monitor unavailable grace period: **1 minute**
- Current-run power buffer: **300 samples**
- History age: **90 days**
- Maximum cycles per pump: **2,000**
- Notification target: disabled until selected

## Notification target

Notifications can use a Home Assistant `notify` entity (Notification Group helpers are notify entities) or a notify action such as `notify.mobile_app_<phone>`, which is how Companion App push notifications are delivered. The list offers both; a name can also be typed in.

Use the integration's **Notification settings** option to change the target. Press **Test Notification** on the **Sump Pump Monitor** device (on the integration's page) to verify it.
