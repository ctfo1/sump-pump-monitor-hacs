"""Monitoring behaviour tests."""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.sump_pump_monitor.const import (
    CONF_MAX_RUN_SECONDS,
    EVENT_CYCLE_COMPLETED,
)

from .conftest import POWER, SWITCH, make_entry, setup_entry


async def _advance(hass, freezer, seconds: float) -> None:
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _set_power(hass, watts) -> None:
    hass.states.async_set(POWER, str(watts))
    await hass.async_block_till_done()


async def test_cycle_recorded(hass, freezer):
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    events = async_capture_events(hass, EVENT_CYCLE_COMPLETED)
    coordinator = await setup_entry(hass, make_entry())

    await _set_power(hass, 600)  # inrush
    await _advance(hass, freezer, 6)
    await _set_power(hass, 300)
    await _advance(hass, freezer, 6)
    await _set_power(hass, 310)
    await _advance(hass, freezer, 3)
    await _set_power(hass, 0)

    assert len(coordinator.history) == 1
    cycle = coordinator.history[0]
    assert round(cycle["duration"]) == 15
    # Inrush excluded from the average, included in the peak.
    assert cycle["average_power"] == 305
    assert cycle["peak_power"] == 600
    assert len(events) == 1


async def test_idle_readings_do_not_write_storage(hass):
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    coordinator = await setup_entry(hass, make_entry())
    with patch.object(coordinator._store, "async_delay_save") as delay_save, patch.object(
        coordinator._store, "async_save"
    ) as save:
        for watts in (0, 1, 2, 0, 1):
            await _set_power(hass, watts)
    delay_save.assert_not_called()
    save.assert_not_called()


async def test_legacy_notify_service_used(hass, freezer):
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    await setup_entry(
        hass, make_entry(target="notify.mobile_app_phone", **{CONF_MAX_RUN_SECONDS: 10})
    )
    await _set_power(hass, 300)
    await _advance(hass, freezer, 11)
    assert len(calls) == 1
    assert "running too long" in calls[0].data["title"].lower()


async def test_no_outage_alert_while_starting(hass, freezer):
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    hass.set_state(CoreState.not_running)
    entry = make_entry(target="notify.mobile_app_phone", with_switch=False)
    coordinator = await setup_entry(hass, entry)
    # The power sensor has no state yet while Home Assistant starts.
    await _advance(hass, freezer, 120)
    assert not calls
    hass.states.async_set(POWER, "0")
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    hass.set_state(CoreState.running)
    await hass.async_block_till_done()
    await _advance(hass, freezer, 120)
    assert not calls
    assert coordinator.state["sensor_offline_since"] is None


async def test_outage_alert_after_grace(hass, freezer):
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    hass.states.async_set(POWER, "0")
    await setup_entry(hass, make_entry(target="notify.mobile_app_phone", with_switch=False))
    hass.states.async_set(POWER, "unavailable")
    await hass.async_block_till_done()
    await _advance(hass, freezer, 30)
    assert not calls
    await _advance(hass, freezer, 31)
    assert len(calls) == 1


async def test_short_outage_keeps_run_start(hass, freezer):
    hass.states.async_set(POWER, "0")
    coordinator = await setup_entry(
        hass, make_entry(with_switch=False, **{CONF_MAX_RUN_SECONDS: 60})
    )
    await _set_power(hass, 300)
    start = coordinator.state["run_start"]
    await _advance(hass, freezer, 40)
    hass.states.async_set(POWER, "unavailable")
    await hass.async_block_till_done()
    await _advance(hass, freezer, 10)
    await _set_power(hass, 300)
    assert coordinator.state["run_start"] == start
    await _advance(hass, freezer, 15)
    assert coordinator.running_too_long
    assert coordinator.state["running_too_long_alerted"]


async def test_heavy_cycling_baseline_and_latch(hass, freezer):
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    hass.states.async_set(POWER, "0")
    coordinator = await setup_entry(
        hass, make_entry(target="notify.mobile_app_phone", with_switch=False)
    )
    now = dt_util.utcnow().timestamp()
    # Baseline: one cycle every 6 hours over the previous days (1 per window).
    coordinator.state["history"] = [
        {"start": now - 7 * 3600 - i * 6 * 3600, "end": None, "duration": 10,
         "average_power": 300, "peak_power": 300}
        for i in range(15)
    ][::-1]
    # Then a burst of short cycles, more than the 50% threshold allows.
    for _ in range(3):
        await _set_power(hass, 300)
        await _advance(hass, freezer, 10)
        await _set_power(hass, 0)
        await _advance(hass, freezer, 60)
    assert coordinator.heavy_cycling
    assert len(calls) == 1
    # Further cycles during the same episode do not alert again.
    for _ in range(3):
        await _set_power(hass, 300)
        await _advance(hass, freezer, 10)
        await _set_power(hass, 0)
        await _advance(hass, freezer, 60)
    assert len(calls) == 1
    # Once the window has passed, the condition clears and the latch rearms.
    await _advance(hass, freezer, 7 * 3600)
    assert not coordinator.heavy_cycling
    assert not coordinator.state["heavy_cycling_alerted"]


async def test_select_excludes_own_entities(hass):
    hass.states.async_set(POWER, "0", {"device_class": "power"})
    hass.states.async_set(SWITCH, "on")
    await setup_entry(hass, make_entry())
    options = hass.states.get("select.main_pump_power_monitor_switch").attributes["options"]
    assert not any("Power Monitor Control" in option for option in options)
    sensor_options = hass.states.get("select.main_pump_power_sensor").attributes["options"]
    assert not any(option.startswith("Main Pump") for option in sensor_options)


async def test_switch_change_establishes_new_baseline(hass):
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    hass.states.async_set("switch.other", "off")
    entry = make_entry(target="notify.mobile_app_phone")
    coordinator = await setup_entry(hass, entry)
    assert coordinator.state["power_switch_last_state"] is True
    await hass.services.async_call(
        "select",
        "select_option",
        {"entity_id": "select.main_pump_power_monitor_switch", "option": "other"},
        blocking=True,
    )
    await hass.async_block_till_done()
    assert not calls
