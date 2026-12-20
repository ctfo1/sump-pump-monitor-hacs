from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .const import CONF_POWER_SENSOR, CONF_POWER_SWITCH, DOMAIN
from .entity import PumpEntity
from .util import own_entity_ids

NO_SWITCH_OPTION = "None — no power monitor switch"
POWER_UNITS = ("W", "kW")


async def async_setup_entry(hass, entry, async_add_entities):
    coordinators = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        PumpEntitySelect(coordinator, key)
        for key in (CONF_POWER_SENSOR, CONF_POWER_SWITCH)
        for coordinator in coordinators.values()
    )


class PumpEntitySelect(PumpEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, key):
        super().__init__(
            coordinator,
            f"config_{key}",
            "Power Sensor" if key == CONF_POWER_SENSOR else "Power Monitor Switch",
        )
        self.key = key

    def _candidates(self) -> list[str]:
        """Entities that make sense for this setting.

        Hidden entities, configuration/diagnostic entities (such as a smart
        plug's LED or child-lock switches) and this integration's own entities
        are left out. Power sensors must report in W or kW. Switches are
        narrowed to the device of the selected power sensor (normally the
        smart plug itself) when that device has any.
        """
        hass = self.coordinator.hass
        registry = er.async_get(hass)
        own = own_entity_ids(hass)

        def usable(entity_id: str) -> bool:
            if entity_id in own:
                return False
            entry = registry.async_get(entity_id)
            return entry is None or (
                entry.hidden_by is None and entry.entity_category is None
            )

        if self.key == CONF_POWER_SENSOR:
            entities = [
                state.entity_id
                for state in hass.states.async_all("sensor")
                if state.attributes.get("unit_of_measurement") in POWER_UNITS
                and usable(state.entity_id)
            ]
        else:
            entities = [
                state.entity_id
                for state in hass.states.async_all("switch")
                if usable(state.entity_id)
            ]
            sensor_entry = registry.async_get(self.coordinator.power_sensor)
            if sensor_entry and sensor_entry.device_id:
                same_device = [
                    entity_id
                    for entity_id in entities
                    if (entry := registry.async_get(entity_id))
                    and entry.device_id == sensor_entry.device_id
                ]
                if same_device:
                    entities = same_device

        entities.sort(key=lambda entity_id: self._label(entity_id).casefold())
        current = self.coordinator.data.get(self.key)
        if current and current not in entities:
            entities.insert(0, current)
        return entities

    def _label(self, entity_id: str) -> str:
        state = self.coordinator.hass.states.get(entity_id)
        return state.name if state else entity_id

    def _choices(self) -> dict[str, str]:
        """Map unique display labels to entity IDs."""
        entities = self._candidates()
        names = {entity_id: self._label(entity_id) for entity_id in entities}
        counts: dict[str, int] = {}
        for name in names.values():
            counts[name] = counts.get(name, 0) + 1
        choices: dict[str, str] = {}
        if self.key == CONF_POWER_SWITCH:
            choices[NO_SWITCH_OPTION] = ""
        for entity_id in entities:
            label = names[entity_id]
            if counts[label] > 1 or label in choices:
                label = f"{label} ({entity_id})"
            choices[label] = entity_id
        return choices

    @property
    def options(self) -> list[str]:
        return list(self._choices())

    @property
    def current_option(self) -> str | None:
        current = self.coordinator.data.get(self.key) or ""
        for label, entity_id in self._choices().items():
            if entity_id == current:
                return label
        return None

    async def async_select_option(self, option: str) -> None:
        choices = self._choices()
        if option not in choices:
            raise ServiceValidationError(f"{option} is not a valid choice")
        await self.coordinator.async_update_config(self.key, choices[option])
        self.async_write_ha_state()
