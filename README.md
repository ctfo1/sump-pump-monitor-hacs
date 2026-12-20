# Sump Pump Monitor

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/ctfo1/sump-pump-monitor-hacs/actions/workflows/validate.yml/badge.svg)](https://github.com/ctfo1/sump-pump-monitor-hacs/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A Home Assistant custom integration that monitors one or more sump pumps through the power sensor of the smart plug they are connected to. It tracks every pump cycle, keeps a persistent cycle history, and sends alerts when a pump runs too long, cycles more than usual, draws more power than usual, or when the power monitor itself goes offline or is switched off.

Each pump appears as a Home Assistant device.

> **Safety note:** this integration is a monitoring aid. It does not replace a backup pump, a high-water alarm or other independent sump-pump safety measures.

## Requirements

- Home Assistant **2025.8** or later.
- A power sensor (in W) for each pump, typically from a smart plug with energy monitoring.
- Optional: the smart plug's switch entity, so a switched-off monitor can be told apart from an offline one.
- Optional: a notification target (see [Notifications](#notifications)).

## Installation

### HACS

1. Open **HACS → Integrations**.
2. Open the three-dot menu, select **Custom repositories**, add `https://github.com/ctfo1/sump-pump-monitor-hacs` and choose **Integration**.
3. Install **Sump Pump Monitor** and restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration** and search for **Sump Pump Monitor**.

### Manual

Copy `custom_components/sump_pump_monitor` into your Home Assistant `config/custom_components` folder, restart Home Assistant, then add the integration as in step 4 above.

## Setup

When adding the integration, enter:

- **Pump name**
- **Pump power sensor**: the sensor that reports the pump's power in watts.
- **Power monitor switch** (optional): the smart plug's switch entity.
- **Notification target** (optional): where alerts are sent.

Use **Configure** on the integration to:

- **Add pump**, **Rename pump** or **Remove pump**. Renaming keeps the pump's history, settings and entity IDs; the new name is used for the device and in alerts. Removing a pump also removes its device, entities and stored history.
- Change the **Notification settings**.
- Change the **Cycle history settings** (retention).

To change a pump's power sensor, switch or thresholds, use the configuration entities on the pump device (see below). The **Power Sensor** dropdown lists only sensors that report in W or kW. The **Power Monitor Switch** dropdown lists the switches on the same device as the power sensor (normally the smart plug itself), or all switches if that device has none. Both dropdowns leave out hidden entities, configuration and diagnostic entities (such as a plug's LED or child-lock switch) and this integration's own entities.

## Alerts

| Alert | When it fires |
| --- | --- |
| **Power monitor unavailable** | The power sensor has been `unknown` or `unavailable` for 1 minute. Monitoring is suspended until it returns, and a "back online" notification follows. The check starts only after Home Assistant has finished starting, so slow sensors don't cause an alert on every restart. |
| **Power monitor switched off** | The optional switch goes from on to off. Sent once per transition and rearmed when the switch is back on. The latch survives restarts. If Home Assistant was down while the switch turned off, the alert is sent at startup. |
| **Pump running too long** | A single run reaches **Maximum Run Duration**. Sent once per run. |
| **High power draw** | The current run's average power exceeds the average of the last 20 completed cycles by **High Power Threshold**. Readings from the first 5 seconds of a run (motor start-up surge) are ignored. Sent once per run. |
| **Heavy cycling** | More cycles than expected in the **Heavy Usage Window**, by more than **Heavy Cycling Threshold**. The expected rate comes from up to 20 cycles that started before the window (at least 10 are needed), so a burst of cycling can't become its own baseline. Sent once per episode and rearmed once the condition clears. |

A pump drawing 0 W while its monitor is online and switched on is simply **off** and is not an alert.

## Notifications

The notification target can be either:

- a **notify entity**, including **Notification Group** helpers, or
- a **notify action** such as `notify.mobile_app_yourphone`, which is how Home Assistant Companion App push notifications are sent.

The picker lists both kinds, and you can also type a name. Leave it empty to disable notifications. To check the target, press **Test Notification** on the **Sump Pump Monitor** device, which is listed on the integration's page alongside the pumps.

## Entities

Each pump device has the following entities.

**Sensors**

| Entity | Description |
| --- | --- |
| Power | Live power from the configured sensor. |
| Current Run Duration | Seconds since the current run started; 0 when idle. |
| Last Cycle Duration, Average Cycle Duration | In seconds. |
| Last Cycle Average Power, Last Cycle Peak Power | In watts. |
| Historical Average Power | Average power of the last 20 completed cycles. |
| Cycles — 24 Hours, Runtime — 24 Hours | Completed cycles and total runtime in the last 24 hours. |
| Total Cycles | Lifetime count of pump starts. |
| Last Cycle Start, Last Cycle End | Timestamps. |

**Binary sensors:** Running, Power Monitor Unavailable, Power Monitor Switched Off, Running Too Long, High Power Draw, Heavy Cycling.

**Configuration entities**

| Entity | Default |
| --- | --- |
| Running Power Threshold: power above which the pump counts as running | 50 W |
| Maximum Run Duration | 120 s |
| High Power Threshold | 20 % |
| Heavy Usage Window | 6 h |
| Heavy Cycling Threshold | 50 % |
| Power Sensor, Power Monitor Switch (dropdowns) | chosen at setup |

**Controls:** **Power Monitor Control** is added only when a switch is configured. It mirrors the configured switch and turns it on or off.

## Cycle history and events

Every completed cycle is stored with its start, end, duration, average power and peak power. History is kept in the integration's own storage, separate from Recorder, and survives restarts. The default retention is **90 days** and **2,000 cycles per pump**, whichever limit is reached first.

When a cycle completes, the integration fires a `sump_pump_monitor_cycle_completed` event with the following data:

- `pump_id`, `pump_name`
- `start` and `end`: local-time ISO 8601 timestamps
- `duration`: seconds
- `average_power` and `peak_power`: watts

Example automation:

```yaml
triggers:
  - trigger: event
    event_type: sump_pump_monitor_cycle_completed
actions:
  - action: logbook.log
    data:
      name: "{{ trigger.event.data.pump_name }}"
      message: >-
        ran for {{ trigger.event.data.duration }} s
        at {{ trigger.event.data.average_power }} W
```

## Reviewing cycle history

Choose the view that fits what you want to see:

- **Logbook:** every completed cycle is listed in the pump device's **Logbook**, for example "Main Pump completed a 23 s cycle averaging 305.2 W, peak 610 W". It also appears in the main Logbook panel. Entries follow your Recorder retention (10 days by default).
- **Long-term charts:** the cycle duration, power and count sensors record long-term statistics, which are kept indefinitely. Use a **Statistics graph** card. For example, *Total Cycles* with the stat type **Change** and the period **Day** shows cycles per day, and *Last Cycle Duration* with **Mean** shows how cycle length changes over time.
- **Full stored history:** run the **Get cycle history** action (`sump_pump_monitor.get_cycle_history`) from **Developer tools → Actions**. It returns every stored cycle and can be filtered by pump, a start and end time, and a maximum number of cycles. It can also be used in scripts, for example to send a weekly summary:

  ```yaml
  actions:
    - action: sump_pump_monitor.get_cycle_history
      data:
        start: "{{ now() - timedelta(days=7) }}"
      response_variable: history
    - action: notify.mobile_app_yourphone
      data:
        title: Sump pump weekly summary
        message: >-
          {% for pump in history.pumps %}{{ pump.name }}: {{ pump.cycles | count }} cycles
          {% endfor %}
  ```
- **Export:** **Download diagnostics** on the pump device (or on the integration) saves the full history as a JSON file, which you can open in a spreadsheet or analyse elsewhere. The notification target is redacted.

## How runs are measured

- A run starts when power rises above **Running Power Threshold** and ends when it falls back to the threshold or below.
- If Home Assistant starts while a pump is running, the real start time can't be known. The run is timed from when the integration first sees it, and it is not recorded as a completed cycle.
- If the power sensor drops out for one minute or less mid-run and the pump is still running afterwards, the run continues from its original start time. This means a stuck pump behind a flaky sensor still reaches the runtime limit. After a longer outage, timing restarts and the run is not recorded as a cycle.
- Up to 300 power readings are kept for the current run. That is about 50 minutes at one reading every 10 seconds.

## Upgrade notes

### 0.6.1

- **Test Notification** has moved from each pump to a single **Sump Pump Monitor** device on the integration's page, because the notification target is shared by all pumps. The old per-pump buttons are removed automatically; update any automation or dashboard that pressed one.

### 0.6.0

- The **Cycle History** sensor has been removed. Use the Logbook, the **Get cycle history** action or diagnostics instead (see [Reviewing cycle history](#reviewing-cycle-history)).
- **Edit pump** has been replaced by **Rename pump** in the integration options. Change a pump's sensor and switch with the dropdowns on its device.

### From 0.4.x

- Existing configuration entries, including ones from the earliest releases, are migrated automatically.
- The default **Maximum Run Duration** is now 120 s (it was 30 s). Pumps that never had it changed use the new default.
- Entity display names now include the pump name (for example "Main Pump Power"). Existing entity IDs don't change.

## Development

Tests use [pytest-homeassistant-custom-component](https://github.com/MatthewFlamm/pytest-homeassistant-custom-component):

```bash
pip install -r requirements_test.txt
```

```bash
pytest
```

CI runs hassfest, HACS validation and the tests on every push and pull request.

More detail on configuration is in [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## License

[MIT](LICENSE)
