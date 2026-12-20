from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_OFF, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store

from .const import (
    BASELINE_CYCLES,
    CONF_HEAVY_CYCLING_PERCENT,
    CONF_HIGH_POWER_PERCENT,
    CONF_HISTORY_DAYS,
    CONF_MAX_HISTORY_CYCLES,
    CONF_MAX_RUN_SECONDS,
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_POWER_SWITCH,
    CONF_PUMPS,
    CONF_RUNNING_WATTS,
    CONF_USAGE_WINDOW_HOURS,
    DEFAULT_HEAVY_CYCLING_PERCENT,
    DEFAULT_HIGH_POWER_PERCENT,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_MAX_HISTORY_CYCLES,
    DEFAULT_MAX_RUN_SECONDS,
    DEFAULT_RUNNING_WATTS,
    DEFAULT_USAGE_WINDOW_HOURS,
    DOMAIN,
    EVENT_CYCLE_COMPLETED,
    INRUSH_GRACE_SECONDS,
    MAX_RUN_SAMPLES,
    MIN_BASELINE_CYCLES,
    OUTAGE_GRACE_SECONDS,
    REFRESH_INTERVAL_SECONDS,
    SAVE_DELAY_SECONDS,
)
from .util import (
    async_send_notification,
    format_cycle,
    get_general_option,
    get_notification_target,
    get_pumps,
    own_entity_ids,
)

_LOGGER = logging.getLogger(__name__)

# Persisted keys that are only meaningful in memory and are dropped on load.
_TRANSIENT_KEYS = ("current_power_samples",)


def _now() -> float:
    return datetime.now(timezone.utc).timestamp()


class PumpCoordinator:
    """Monitor one physical sump pump and persist completed-cycle history."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        pump_id: str,
        pump: dict,
        store: Store,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.pump_id = pump_id
        self.data = dict(pump)
        self.state: dict[str, Any] = {
            "running": False,
            "run_start": None,
            "last_run_start": None,
            "last_run_end": None,
            "last_run_duration": None,
            "last_run_avg_power": None,
            "last_run_peak_power": None,
            "cycles": 0,
            "high_power_alerted": False,
            "heavy_cycling_alerted": False,
            "running_too_long_alerted": False,
            "sensor_offline_since": None,
            "sensor_offline_alerted": False,
            "power_switch_last_state": None,
            "power_switch_off_alerted": False,
            "power_switch_entity": None,
            "run_interrupted": False,
            "interrupted_run_start": None,
            "history": [],
        }
        self._store = store
        self._listeners: list[Callable[[], None]] = []
        self._runtime_cancel: Callable[[], None] | None = None
        self._outage_cancel: Callable[[], None] | None = None
        self._started_cancel: Callable[[], None] | None = None
        self._entity_listeners: set[Callable[[], None]] = set()
        # (timestamp, watts) samples for the current run; not persisted.
        self._samples: list[tuple[float, float]] = []
        self._interrupted_samples: list[tuple[float, float]] = []
        self._last_outage_seconds: float | None = None
        self._ready = False

    # ------------------------------------------------------------------
    # Entity plumbing
    # ------------------------------------------------------------------

    def add_update_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Register a callback for entity state updates."""
        self._entity_listeners.add(listener)
        return lambda: self._entity_listeners.discard(listener)

    @callback
    def async_update_entities(self) -> None:
        """Notify all entities that coordinator state has changed."""
        for listener in tuple(self._entity_listeners):
            listener()

    def get_entity_value(self, key: str):
        """Return the current value for a monitoring entity."""
        getters = {
            "power": self._power,
            "running": lambda: bool(self.state.get("running", False)),
            "power_monitor_unavailable": lambda: self.power_monitor_unavailable,
            "power_monitor_switched_off": lambda: self.power_monitor_switched_off,
            "running_too_long": lambda: self.running_too_long,
            "high_power_draw": lambda: self.high_power,
            "heavy_cycling": lambda: self.heavy_cycling,
            "current_run_duration": lambda: self.current_run_seconds or 0,
            "last_cycle_duration": lambda: self.last_cycle_duration,
            "average_cycle_duration": lambda: self.average_cycle_duration,
            "last_cycle_average_power": lambda: self.state.get("last_run_avg_power"),
            "last_cycle_peak_power": lambda: self.state.get("last_run_peak_power"),
            "historical_average_power": lambda: self.historical_average_power,
            "cycles_24_hours": lambda: self.cycles_24h or 0,
            "total_cycles": lambda: int(self.state.get("cycles", 0)),
            "runtime_24_hours": lambda: self.runtime_24h or 0,
            "last_cycle_start": lambda: self.last_cycle_start_datetime,
            "last_cycle_end": lambda: self.last_cycle_end_datetime,
        }
        getter = getters.get(key)
        return getter() if getter else None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def async_setup(self) -> None:
        stored = await self._store.async_load()
        if stored:
            self.state.update(stored)
            for key in _TRANSIENT_KEYS:
                self.state.pop(key, None)
            self.state.setdefault("history", [])
            self.state.setdefault("run_interrupted", False)
            self.state.setdefault("interrupted_run_start", None)
            self._prune_history()

        # Stores written before this key existed belong to the current switch.
        previous_switch = (stored or {}).get("power_switch_entity", self.power_switch)
        self.state["power_switch_entity"] = self.power_switch
        if previous_switch != self.power_switch:
            # A different (or newly added) switch establishes a fresh baseline
            # rather than inheriting the previous switch's last state.
            self.state["power_switch_last_state"] = None
            self.state["power_switch_off_alerted"] = False

        entities = [self.power_sensor]
        if self.power_switch:
            entities.append(self.power_switch)
        self._listeners.append(
            async_track_state_change_event(self.hass, entities, self._state_changed)
        )
        self._listeners.append(
            async_track_time_interval(
                self.hass,
                self._refresh,
                timedelta(seconds=REFRESH_INTERVAL_SECONDS),
            )
        )
        # Source integrations (Zigbee, ESPHome, ...) often have no state yet
        # while Home Assistant is starting. Judging availability before
        # startup completes would raise a false outage on every restart.
        self._started_cancel = async_at_started(self.hass, self._async_initial_evaluation)

    @callback
    def _async_initial_evaluation(self, _hass: HomeAssistant | None = None) -> None:
        self._started_cancel = None
        self._ready = True

        # A run in progress before the restart cannot be measured reliably:
        # the samples are gone and the pump may have stopped meanwhile.
        if self.state.get("running"):
            self.state["running"] = False
            self.state["run_start"] = None
        self.state["interrupted_run_start"] = None

        power = self._power()
        if power is None:
            self._sensor_offline()
        else:
            self._clear_sensor_offline()
            # The real start time of a run already in progress is unknown, so
            # measure it from now but do not record it as a completed cycle.
            self.state["run_interrupted"] = power > self.running_watts
            self._process_power_change()
        self._process_switch_change()
        self._prune_history()
        self._schedule_save()
        self.async_update_entities()

    async def async_unload(self) -> None:
        for unsub in self._listeners:
            unsub()
        self._listeners = []
        if self._started_cancel:
            self._started_cancel()
            self._started_cancel = None
        if self._runtime_cancel:
            self._runtime_cancel()
            self._runtime_cancel = None
        if self._outage_cancel:
            self._outage_cancel()
            self._outage_cancel = None
        await self._store.async_save(self._data_to_save())

    async def async_update_config(self, key: str, value) -> None:
        """Update one pump-specific setting from a device configuration entity."""
        if key in (CONF_POWER_SENSOR, CONF_POWER_SWITCH) and value:
            if value in own_entity_ids(self.hass):
                raise HomeAssistantError(
                    f"{value} is provided by Sump Pump Monitor and cannot be monitored by it"
                )
        previous = self.data.get(key)
        if key == CONF_POWER_SWITCH and not value:
            self.data.pop(key, None)
        else:
            self.data[key] = value

        if key == CONF_POWER_SWITCH:
            # A newly selected monitor establishes a baseline without a false alert.
            self.state["power_switch_last_state"] = None
            self.state["power_switch_off_alerted"] = False
            self.state["power_switch_entity"] = self.power_switch

        pumps = get_pumps(self.entry)
        pumps[self.pump_id] = dict(self.data)
        options = dict(self.entry.options)
        options[CONF_PUMPS] = pumps
        self.hass.config_entries.async_update_entry(self.entry, options=options)

        if key in (CONF_POWER_SENSOR, CONF_POWER_SWITCH):
            if (previous or None) != (value or None):
                # Reload so listeners are rebound and the power-monitor control
                # switch is added or removed to match the new configuration.
                await self._store.async_save(self._data_to_save())
                self.hass.config_entries.async_schedule_reload(self.entry.entry_id)
            return

        if key == CONF_MAX_RUN_SECONDS and self.state.get("running"):
            if not self.state.get("running_too_long_alerted"):
                self._schedule_runtime_alert()
            elif self.current_run_seconds < float(value):
                self.state["running_too_long_alerted"] = False
                self._schedule_runtime_alert()

        if key == CONF_RUNNING_WATTS and self._ready:
            self._process_power_change()

        self.async_update_entities()
        self._schedule_save()

    # ------------------------------------------------------------------
    # Configuration accessors
    # ------------------------------------------------------------------

    @property
    def power_sensor(self) -> str:
        return self.data[CONF_POWER_SENSOR]

    @property
    def power_switch(self) -> str | None:
        return self.data.get(CONF_POWER_SWITCH)

    @property
    def name(self) -> str:
        return self.data[CONF_NAME]

    @property
    def running_watts(self) -> float:
        return float(self.data.get(CONF_RUNNING_WATTS, DEFAULT_RUNNING_WATTS))

    @property
    def max_run_seconds(self) -> float:
        return float(self.data.get(CONF_MAX_RUN_SECONDS, DEFAULT_MAX_RUN_SECONDS))

    @property
    def high_power_percent(self) -> float:
        return float(self.data.get(CONF_HIGH_POWER_PERCENT, DEFAULT_HIGH_POWER_PERCENT))

    @property
    def usage_window_hours(self) -> float:
        return float(self.data.get(CONF_USAGE_WINDOW_HOURS, DEFAULT_USAGE_WINDOW_HOURS))

    @property
    def heavy_cycling_percent(self) -> float:
        return float(
            self.data.get(CONF_HEAVY_CYCLING_PERCENT, DEFAULT_HEAVY_CYCLING_PERCENT)
        )

    @property
    def history_days(self) -> int:
        return get_general_option(self.entry, CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)

    @property
    def max_history_cycles(self) -> int:
        return get_general_option(
            self.entry, CONF_MAX_HISTORY_CYCLES, DEFAULT_MAX_HISTORY_CYCLES
        )

    # ------------------------------------------------------------------
    # Storage
    # ------------------------------------------------------------------

    def _data_to_save(self) -> dict[str, Any]:
        return dict(self.state)

    @callback
    def _schedule_save(self) -> None:
        """Coalesce writes so frequent power reports do not wear the disk."""
        self._store.async_delay_save(self._data_to_save, SAVE_DELAY_SECONDS)

    # ------------------------------------------------------------------
    # Source state
    # ------------------------------------------------------------------

    def _power(self) -> float | None:
        state = self.hass.states.get(self.power_sensor)
        if not state or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        try:
            value = float(state.state)
        except (TypeError, ValueError):
            return None
        if state.attributes.get("unit_of_measurement") == "kW":
            value *= 1000
        return value

    def _switch_on(self) -> bool | None:
        if not self.power_switch:
            return None
        state = self.hass.states.get(self.power_switch)
        if not state or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        return state.state != STATE_OFF

    @callback
    def _state_changed(self, event: Event) -> None:
        if not self._ready:
            # The initial evaluation reads the current state once HA has started.
            return
        entity_id = event.data.get("entity_id")
        if entity_id == self.power_sensor:
            if self._power() is None:
                self._process_switch_change()
                self._sensor_offline()
                return
            self._clear_sensor_offline()
            self._process_power_change()
        elif entity_id == self.power_switch:
            # Switch state is deliberately tracked independently from power-sensor availability.
            self._process_switch_change()

    @callback
    def _refresh(self, _now: datetime) -> None:
        """Refresh time-based values such as run duration and rolling windows."""
        if not self._ready:
            return
        self._evaluate_heavy_cycling()
        self.async_update_entities()

    # ------------------------------------------------------------------
    # Run tracking
    # ------------------------------------------------------------------

    def _process_power_change(self) -> None:
        power = self._power()
        if power is None:
            return
        running = power > self.running_watts
        if running and not self.state["running"]:
            if self.state.get("run_interrupted"):
                self._resume_interrupted_run(power)
            else:
                self._start_run(power)
        elif not running and self.state["running"]:
            self._stop_run()
        elif running:
            self._add_sample(power)
            self._evaluate_high_power()
        self.async_update_entities()

    def _add_sample(self, power: float) -> None:
        self._samples.append((_now(), power))
        # Bound memory use; only the current run needs these samples.
        del self._samples[:-MAX_RUN_SAMPLES]

    def _process_switch_change(self) -> None:
        """Alert once per on-to-off transition, retaining the latch across restarts."""
        current = self._switch_on()
        if current is None:
            return

        previous = self.state.get("power_switch_last_state")
        changed = previous != current
        if current:
            # Returning to on rearms the next switched-off alert.
            self.state["power_switch_off_alerted"] = False
        elif previous is True and not self.state.get("power_switch_off_alerted", False):
            self.state["power_switch_off_alerted"] = True
            self._notify(
                "Sump Pump Monitor: Power Monitor Switched Off",
                f"{self.name}: the configured power monitor switch is off.",
            )

        # If there is no prior known state, this is the initial baseline and
        # must not generate an alert merely because the switch starts off.
        self.state["power_switch_last_state"] = current
        if changed:
            self._schedule_save()
        self.async_update_entities()

    def _resume_interrupted_run(self, power: float) -> None:
        """Resume observation after a sensor outage without counting a new cycle."""
        now = _now()
        original_start = self.state.get("interrupted_run_start")
        short_outage = (
            original_start is not None
            and self._last_outage_seconds is not None
            and self._last_outage_seconds <= OUTAGE_GRACE_SECONDS
        )
        self.state["running"] = True
        if short_outage:
            # A brief dropout: assume the pump kept running so that a stuck
            # pump behind a flaky sensor still reaches the runtime limit.
            self.state["run_start"] = original_start
            self.state["run_interrupted"] = False
            self._samples = list(self._interrupted_samples)
        else:
            self.state["run_start"] = now
            self._samples = []
        self._add_sample(power)
        self.state["interrupted_run_start"] = None
        self._interrupted_samples = []
        if not self.state.get("running_too_long_alerted"):
            self._schedule_runtime_alert()
        self._evaluate_high_power()
        self.async_update_entities()
        self._schedule_save()

    def _start_run(self, power: float) -> None:
        ts = _now()
        self.state["running"] = True
        self.state["run_start"] = ts
        self.state["last_run_start"] = ts
        self._samples = []
        self._add_sample(power)
        self.state["high_power_alerted"] = False
        self.state["running_too_long_alerted"] = False
        self.state["cycles"] = int(self.state.get("cycles", 0)) + 1
        self._schedule_runtime_alert()
        self._evaluate_high_power()
        self.async_update_entities()
        self._schedule_save()

    def _stop_run(self) -> None:
        ts = _now()
        start = self.state.get("run_start")
        self.state["running"] = False
        self.state["last_run_end"] = ts
        duration = max(0.0, ts - float(start)) if start else None
        self.state["last_run_duration"] = duration
        avg_power = self._run_average(steady_only=False)
        peak_power = max((w for _, w in self._samples), default=None)
        self.state["last_run_avg_power"] = avg_power
        self.state["last_run_peak_power"] = peak_power
        interrupted = bool(self.state.get("run_interrupted"))
        if start and not interrupted:
            self.state.setdefault("history", []).append(
                {
                    "start": float(start),
                    "end": ts,
                    "duration": duration,
                    "average_power": avg_power,
                    "peak_power": peak_power,
                }
            )
        self.state["run_start"] = None
        self._samples = []
        self.state["run_interrupted"] = False
        self.state["interrupted_run_start"] = None
        if self._runtime_cancel:
            self._runtime_cancel()
            self._runtime_cancel = None
        self._prune_history()

        # Emit a real-time event for the completed cycle. The retained history
        # above remains the persistent record; the event is intended for
        # automations and other consumers that need the cycle immediately.
        if start and not interrupted:
            event_data = {
                "pump_id": self.pump_id,
                "pump_name": self.name,
                **format_cycle(
                    {
                        "start": float(start),
                        "end": ts,
                        "duration": duration,
                        "average_power": avg_power,
                        "peak_power": peak_power,
                    }
                ),
            }
            # Associates the event with the pump device in the logbook.
            if device_id := self.device_id:
                event_data["device_id"] = device_id
            self.hass.bus.async_fire(EVENT_CYCLE_COMPLETED, event_data)
        self._evaluate_heavy_cycling()
        self.async_update_entities()
        self._schedule_save()

    def _run_average(self, steady_only: bool) -> float | None:
        """Average power of the current run.

        Samples within ``INRUSH_GRACE_SECONDS`` of the run start are motor
        inrush. They are always excluded for the high-power comparison and are
        excluded from the cycle average whenever later samples exist.
        """
        if not self._samples:
            return None
        start = self.state.get("run_start")
        steady = [
            w for ts, w in self._samples
            if start is not None and ts - float(start) >= INRUSH_GRACE_SECONDS
        ]
        if steady:
            return sum(steady) / len(steady)
        if steady_only:
            return None
        values = [w for _, w in self._samples]
        return sum(values) / len(values)

    # ------------------------------------------------------------------
    # Alerts
    # ------------------------------------------------------------------

    def _schedule_runtime_alert(self) -> None:
        if self._runtime_cancel:
            self._runtime_cancel()
        remaining = self.max_run_seconds - self.current_run_seconds
        self._runtime_cancel = async_call_later(
            self.hass, max(1.0, remaining), self._runtime_alert
        )

    @callback
    def _runtime_alert(self, _now_dt: datetime) -> None:
        self._runtime_cancel = None
        if not self.state.get("running") or self.state.get("running_too_long_alerted"):
            return
        limit = self.max_run_seconds
        if self.current_run_seconds < limit:
            self._schedule_runtime_alert()
            return
        self.state["running_too_long_alerted"] = True
        self._notify(
            "Sump Pump Monitor: Pump Running Too Long",
            f"{self.name}: pump has been running for {self.current_run_seconds:.1f} seconds "
            f"(limit: {limit:.0f}s).",
        )
        self.async_update_entities()
        self._schedule_save()

    def _evaluate_high_power(self) -> None:
        if self.state.get("high_power_alerted") or not self.high_power:
            return
        self.state["high_power_alerted"] = True
        self._notify(
            "Sump Pump Monitor: High Power Draw",
            f"{self.name}: current average draw is {self._run_average(True):.1f} W; "
            f"historical average is {self.historical_average_power:.1f} W "
            f"({self.high_power_percent:.0f}% threshold).",
        )
        self._schedule_save()

    def _evaluate_heavy_cycling(self) -> None:
        """Alert once when heavy cycling starts; rearm once it has cleared."""
        if not self.heavy_cycling:
            if self.state.get("heavy_cycling_alerted"):
                self.state["heavy_cycling_alerted"] = False
                self._schedule_save()
            return
        if self.state.get("heavy_cycling_alerted"):
            return
        self.state["heavy_cycling_alerted"] = True
        self._notify(
            "Sump Pump Monitor: Heavy Cycling",
            f"{self.name}: {self.cycles_in_window} cycles in the last "
            f"{self.usage_window_hours:g} hours; historical expectation is about "
            f"{self.expected_cycles_in_window:.1f}.",
        )
        self._schedule_save()

    # ------------------------------------------------------------------
    # History
    # ------------------------------------------------------------------

    @property
    def history(self) -> list[dict]:
        return list(self.state.get("history", []))

    @property
    def device_id(self) -> str | None:
        device = dr.async_get(self.hass).async_get_device(
            identifiers={(DOMAIN, self.pump_id)}
        )
        return device.id if device else None

    def cycle_records(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int | None = None,
    ) -> list[dict]:
        """Return stored cycles, oldest first, formatted for display or export.

        ``start`` and ``end`` filter on the cycle start time. ``limit`` keeps
        the most recent cycles.
        """
        records = self.history
        if start is not None:
            records = [r for r in records if float(r.get("start", 0)) >= start.timestamp()]
        if end is not None:
            records = [r for r in records if float(r.get("start", 0)) <= end.timestamp()]
        if limit is not None:
            records = records[-limit:] if limit > 0 else []
        return [format_cycle(r) for r in records]

    def _prune_history(self) -> None:
        history = sorted(
            self.state.get("history", []), key=lambda r: float(r.get("start", 0))
        )
        cutoff = _now() - self.history_days * 86400
        history = [r for r in history if float(r.get("start", 0)) >= cutoff]
        self.state["history"] = history[-max(1, self.max_history_cycles):]

    @property
    def historical_average_power(self) -> float | None:
        values = [
            float(r["average_power"])
            for r in self.history[-BASELINE_CYCLES:]
            if r.get("average_power") is not None and float(r["average_power"]) > 0
        ]
        return sum(values) / len(values) if values else None

    def _window_cutoff(self) -> float:
        return _now() - self.usage_window_hours * 3600

    @property
    def cycles_in_window(self) -> int:
        cutoff = self._window_cutoff()
        return sum(1 for r in self.history if float(r.get("start", 0)) >= cutoff)

    def _baseline_cycles(self) -> list[dict]:
        """Recent cycles that started before the current usage window.

        Excluding the window keeps a burst of heavy cycling from becoming its
        own baseline and hiding the condition it should report.
        """
        cutoff = self._window_cutoff()
        before = [r for r in self.history if float(r.get("start", 0)) < cutoff]
        return before[-BASELINE_CYCLES:]

    @property
    def expected_cycles_in_window(self) -> float | None:
        usable = self._baseline_cycles()
        if len(usable) < MIN_BASELINE_CYCLES:
            return None
        intervals = [
            float(cur["start"]) - float(prev["start"])
            for prev, cur in zip(usable, usable[1:])
            if float(cur["start"]) - float(prev["start"]) > 0
        ]
        if not intervals:
            return None
        avg_interval = sum(intervals) / len(intervals)
        return self.usage_window_hours * 3600 / avg_interval

    # ------------------------------------------------------------------
    # Derived values
    # ------------------------------------------------------------------

    @property
    def sensor_available(self) -> bool:
        return self._power() is not None

    @property
    def power_monitor_switched_off(self) -> bool:
        return self._switch_on() is False

    @property
    def power_monitor_unavailable(self) -> bool:
        """Return whether the configured power sensor is currently unavailable."""
        return self._power() is None

    @property
    def running_too_long(self) -> bool:
        if not self.state.get("running"):
            return False
        return self.current_run_seconds >= self.max_run_seconds

    @property
    def high_power(self) -> bool:
        baseline = self.historical_average_power
        current = self._run_average(steady_only=True)
        if baseline is None or current is None or not self.state.get("running"):
            return False
        return current > baseline * (1 + self.high_power_percent / 100)

    @property
    def heavy_cycling(self) -> bool:
        expected = self.expected_cycles_in_window
        if expected is None or expected <= 0:
            return False
        return self.cycles_in_window > expected * (1 + self.heavy_cycling_percent / 100)

    @property
    def current_run_seconds(self) -> float:
        start = self.state.get("run_start")
        if not start:
            return 0.0
        return max(0.0, _now() - float(start))

    @property
    def last_cycle_duration(self):
        return self.state.get("last_run_duration")

    @property
    def last_cycle_start_datetime(self):
        value = self.state.get("last_run_start")
        return datetime.fromtimestamp(value, timezone.utc) if value else None

    @property
    def last_cycle_end_datetime(self):
        value = self.state.get("last_run_end")
        return datetime.fromtimestamp(value, timezone.utc) if value else None

    @property
    def average_cycle_duration(self):
        values = [float(r["duration"]) for r in self.history if r.get("duration") is not None]
        return sum(values) / len(values) if values else None

    @property
    def cycles_24h(self) -> int:
        cutoff = _now() - 24 * 3600
        return sum(1 for r in self.history if float(r.get("start", 0)) >= cutoff)

    @property
    def runtime_24h(self) -> float:
        cutoff = _now() - 24 * 3600
        return sum(
            float(r["duration"])
            for r in self.history
            if float(r.get("start", 0)) >= cutoff and r.get("duration") is not None
        )

    # ------------------------------------------------------------------
    # Outage handling
    # ------------------------------------------------------------------

    def _sensor_offline(self) -> None:
        offline_since = self.state.get("sensor_offline_since")
        if offline_since is None:
            offline_since = _now()
            self.state["sensor_offline_since"] = offline_since
            self.state["sensor_offline_alerted"] = False
            if self.state.get("running"):
                self.state["run_interrupted"] = True
                self.state["interrupted_run_start"] = self.state.get("run_start")
                self._interrupted_samples = self._samples
                self._samples = []
                self.state["running"] = False
                self.state["run_start"] = None
                if self._runtime_cancel:
                    self._runtime_cancel()
                    self._runtime_cancel = None
            self._schedule_save()
        if self._outage_cancel is None and not self.state.get("sensor_offline_alerted"):
            remaining = OUTAGE_GRACE_SECONDS - (_now() - float(offline_since))
            self._outage_cancel = async_call_later(
                self.hass, max(1.0, remaining), self._outage_alert
            )
        self.async_update_entities()

    def _clear_sensor_offline(self) -> None:
        offline_since = self.state.get("sensor_offline_since")
        if offline_since is None:
            return
        self._last_outage_seconds = _now() - float(offline_since)
        was_alerted = self.state.get("sensor_offline_alerted")
        self.state["sensor_offline_since"] = None
        self.state["sensor_offline_alerted"] = False
        if self._outage_cancel:
            self._outage_cancel()
            self._outage_cancel = None
        power = self._power()
        if (
            self.state.get("run_interrupted")
            and power is not None
            and power <= self.running_watts
        ):
            self.state["run_interrupted"] = False
            self.state["interrupted_run_start"] = None
            self._interrupted_samples = []
        if was_alerted:
            self._notify(
                "Sump Pump Monitor: Power Monitor Back Online",
                f"{self.name}: the power monitor is available again.",
            )
        self.async_update_entities()
        self._schedule_save()

    @callback
    def _outage_alert(self, _now_dt: datetime) -> None:
        self._outage_cancel = None
        offline_since = self.state.get("sensor_offline_since")
        if offline_since is None or self.state.get("sensor_offline_alerted"):
            return
        remaining = OUTAGE_GRACE_SECONDS - (_now() - float(offline_since))
        if remaining > 0:
            self._outage_cancel = async_call_later(self.hass, remaining, self._outage_alert)
            return
        self.state["sensor_offline_alerted"] = True
        self._notify(
            "Sump Pump Monitor: Power Monitor Unavailable",
            f"{self.name}: the configured power sensor is unavailable. Pump monitoring is suspended.",
        )
        self.async_update_entities()
        self._schedule_save()

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------

    def _notify(self, title: str, message: str) -> None:
        target = get_notification_target(self.entry)
        if not target:
            return
        self.hass.async_create_task(
            async_send_notification(self.hass, target, title, message)
        )

    async def async_send_test_notification(self) -> bool:
        target = get_notification_target(self.entry)
        if not target:
            _LOGGER.warning("No notification target configured for %s", self.name)
            return False
        return await async_send_notification(
            self.hass,
            target,
            "Sump Pump Monitor Test",
            f"Sump Pump Monitor test notification for {self.name}.",
        )
