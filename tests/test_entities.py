"""Entity set, dropdown filtering and cleanup tests."""
from __future__ import annotations

from homeassistant.const import EntityCategory
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sump_pump_monitor.const import CONF_NOTIFICATION_TARGET, DOMAIN

from custom_components.sump_pump_monitor.util import async_send_test_notification

from .conftest import POWER, PUMP_ID, SWITCH, make_entry, setup_entry

W = {"unit_of_measurement": "W", "device_class": "power"}


def _plug(hass, name: str):
    """Register a smart-plug device with a power sensor and switches."""
    source = MockConfigEntry(domain="test_plug")
    source.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=source.entry_id, identifiers={("test_plug", name)}
    )
    registry = er.async_get(hass)

    def add(domain, object_id, **kwargs):
        return registry.async_get_or_create(
            domain, "test_plug", f"{name}_{object_id}",
            suggested_object_id=f"{name}_{object_id}",
            device_id=device.id, config_entry=source, **kwargs,
        ).entity_id

    return add


async def test_dropdowns_filter_inputs(hass):
    add_a = _plug(hass, "plug_a")
    power_a = add_a("sensor", "power")
    switch_a = add_a("switch", "relay")
    led_a = add_a("switch", "led", entity_category=EntityCategory.CONFIG)
    add_b = _plug(hass, "plug_b")
    switch_b = add_b("switch", "relay")
    hidden = add_b("sensor", "hidden_power", hidden_by=er.RegistryEntryHider.USER)

    hass.states.async_set(power_a, "0", W)
    hass.states.async_set(hidden, "0", W)
    hass.states.async_set("sensor.energy", "5", {"unit_of_measurement": "kWh"})
    hass.states.async_set("sensor.big_power", "0.2", {"unit_of_measurement": "kW"})
    for entity_id in (switch_a, led_a, switch_b):
        hass.states.async_set(entity_id, "on")

    entry = MockConfigEntry(
        domain=DOMAIN, version=4,
        data={"pumps": {PUMP_ID: {"name": "Main Pump", "power_sensor": power_a}},
              CONF_NOTIFICATION_TARGET: ""},
    )
    await setup_entry(hass, entry)

    sensors = hass.states.get("select.main_pump_power_sensor").attributes["options"]
    assert sorted(sensors) == ["big power", "plug a power"]

    switches = hass.states.get("select.main_pump_power_monitor_switch").attributes["options"]
    # Only the plug's own relay: not its LED switch, not another plug's relay.
    assert switches == ["None — no power monitor switch", "plug a relay"]


async def test_switch_dropdown_falls_back_to_all_switches(hass):
    hass.states.async_set(POWER, "0", W)  # not attached to a device
    hass.states.async_set(SWITCH, "on")
    hass.states.async_set("switch.other", "off")
    await setup_entry(hass, make_entry(with_switch=False))
    switches = hass.states.get("select.main_pump_power_monitor_switch").attributes["options"]
    assert set(switches) == {"None — no power monitor switch", "plug", "other"}


async def test_kilowatt_sensor_converted(hass):
    hass.states.async_set(POWER, "0", {"unit_of_measurement": "kW"})
    coordinator = await setup_entry(hass, make_entry(with_switch=False))
    hass.states.async_set(POWER, "0.3", {"unit_of_measurement": "kW"})
    await hass.async_block_till_done()
    assert coordinator.state["running"]
    assert hass.states.get("sensor.main_pump_power").state == "300.0"


async def test_cycle_history_sensor_removed(hass):
    hass.states.async_set(POWER, "0")
    entry = make_entry(with_switch=False)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "sensor", DOMAIN, f"{PUMP_ID}_cycle_history", config_entry=entry
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(old.entity_id) is None
    assert not any(
        e.unique_id.endswith("_cycle_history")
        for e in er.async_entries_for_config_entry(registry, entry.entry_id)
    )


async def test_legacy_notification_service_key_ignored(hass):
    """Only the migration reads the pre-v4 key; a v4 entry ignores it."""
    hass.states.async_set(POWER, "0")
    entry = make_entry(with_switch=False)
    data = dict(entry.data)
    data.pop(CONF_NOTIFICATION_TARGET)
    data["notification_service"] = "mobile_app_phone"
    entry = MockConfigEntry(domain=DOMAIN, version=4, data=data)
    await setup_entry(hass, entry)
    assert not await async_send_test_notification(hass, entry)



async def test_test_notification_is_an_integration_option(hass):
    """No per-pump button; the Configure menu sends the test instead."""
    hass.states.async_set(POWER, "0")
    entry = make_entry(target="notify.phone", with_switch=False)
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "button", DOMAIN, f"{PUMP_ID}_test_notification", config_entry=entry
    )
    calls = []
    hass.services.async_register("notify", "phone", lambda call: calls.append(call))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get(old.entity_id) is None
    assert not [
        e for e in er.async_entries_for_config_entry(registry, entry.entry_id)
        if e.domain == "button"
    ]

    options_before = dict(entry.options)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "test_notification" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "test_notification"}
    )
    await hass.async_block_till_done()
    assert result["type"] == "abort"
    assert result["reason"] == "test_notification_sent"
    assert len(calls) == 1
    assert dict(entry.options) == options_before


async def test_test_notification_option_without_target(hass):
    hass.states.async_set(POWER, "0")
    entry = make_entry(with_switch=False)
    await setup_entry(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "test_notification"}
    )
    assert result["reason"] == "test_notification_failed"
