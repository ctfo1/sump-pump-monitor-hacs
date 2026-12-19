"""Logbook, statistics, cycle-history action and diagnostics tests."""
from __future__ import annotations

from datetime import timedelta

from homeassistant.components.sensor import ATTR_STATE_CLASS, SensorStateClass
from homeassistant.helpers import device_registry as dr
from homeassistant.core import Event
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_capture_events,
    async_fire_time_changed,
)

from custom_components.sump_pump_monitor.const import DOMAIN, EVENT_CYCLE_COMPLETED
from custom_components.sump_pump_monitor.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)
from custom_components.sump_pump_monitor.logbook import (
    async_describe_events,
    describe_cycle,
)

from .conftest import POWER, SWITCH, make_entry, setup_entry


async def _run_cycle(hass, freezer, seconds=12, watts=300):
    hass.states.async_set(POWER, str(watts))
    await hass.async_block_till_done()
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass)
    hass.states.async_set(POWER, "0")
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=5))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def _setup(hass):
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    entry = make_entry(target="notify.mobile_app_phone")
    coordinator = await setup_entry(hass, entry)
    return entry, coordinator


async def test_cycle_event_has_device_id(hass, freezer):
    events = async_capture_events(hass, EVENT_CYCLE_COMPLETED)
    _, coordinator = await _setup(hass)
    await _run_cycle(hass, freezer)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "pump1")})
    assert events[0].data["device_id"] == device.id
    assert events[0].data["duration"] == 12


async def test_logbook_description(hass, freezer):
    assert describe_cycle(
        {"duration": 23, "average_power": 305.2, "peak_power": 610.0}
    ) == "completed a 23 s cycle averaging 305.2 W, peak 610 W"
    assert describe_cycle({}) == "completed a cycle"

    registered = {}
    async_describe_events(
        hass, lambda domain, event, fn: registered.__setitem__((domain, event), fn)
    )
    describe = registered[(DOMAIN, EVENT_CYCLE_COMPLETED)]
    entry = describe(
        Event(EVENT_CYCLE_COMPLETED, {"pump_name": "Main Pump", "duration": 5})
    )
    assert entry == {"name": "Main Pump", "message": "completed a 5 s cycle"}


async def test_statistics_state_classes(hass):
    await _setup(hass)
    assert (
        hass.states.get("sensor.main_pump_last_cycle_duration").attributes[ATTR_STATE_CLASS]
        == SensorStateClass.MEASUREMENT
    )
    total = hass.states.get("sensor.main_pump_total_cycles")
    assert total.attributes[ATTR_STATE_CLASS] == SensorStateClass.TOTAL_INCREASING
    assert ATTR_STATE_CLASS not in hass.states.get(
        "sensor.main_pump_last_cycle_start"
    ).attributes


async def test_get_cycle_history_action(hass, freezer):
    _, coordinator = await _setup(hass)
    for _ in range(3):
        await _run_cycle(hass, freezer)
    assert hass.states.get("sensor.main_pump_total_cycles").state == "3"

    response = await hass.services.async_call(
        DOMAIN, "get_cycle_history", {}, blocking=True, return_response=True
    )
    pump = response["pumps"][0]
    assert pump["name"] == "Main Pump"
    assert len(pump["cycles"]) == 3
    assert pump["cycles"][0]["duration"] == 12

    response = await hass.services.async_call(
        DOMAIN, "get_cycle_history", {"limit": 2}, blocking=True, return_response=True
    )
    assert len(response["pumps"][0]["cycles"]) == 2

    future = (dt_util.now() + timedelta(days=1)).isoformat()
    response = await hass.services.async_call(
        DOMAIN, "get_cycle_history", {"start": future}, blocking=True, return_response=True
    )
    assert response["pumps"][0]["cycles"] == []

    response = await hass.services.async_call(
        DOMAIN,
        "get_cycle_history",
        {"device_id": [coordinator.device_id]},
        blocking=True,
        return_response=True,
    )
    assert len(response["pumps"]) == 1


async def test_diagnostics(hass, freezer):
    entry, coordinator = await _setup(hass)
    await _run_cycle(hass, freezer)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["pumps"][0]["cycle_count"] == 1
    assert len(result["pumps"][0]["cycles"]) == 1
    assert result["entry"]["data"]["notification_target"] == "**REDACTED**"
    device = dr.async_get(hass).async_get(coordinator.device_id)
    device_result = await async_get_device_diagnostics(hass, entry, device)
    assert device_result["name"] == "Main Pump"
