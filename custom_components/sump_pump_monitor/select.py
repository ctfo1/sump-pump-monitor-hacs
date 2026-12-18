from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.exceptions import ServiceValidationError

from .const import CONF_POWER_SENSOR, CONF_POWER_SWITCH, DOMAIN
from .entity import PumpEntity
from .util import own_entity_ids

NO_SWITCH_OPTION = "None — no power monitor switch"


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
        hass = self.coordinator.hass
        if self.key == CONF_POWER_SENSOR:
            entities = [
                s.entity_id
                for s in hass.states.async_all("sensor")
                if s.attributes.get("device_class") == "power"
                or s.attributes.get("unit_of_measurement") in ("W", "kW")
            ]
        else:
            entities = [s.entity_id for s in hass.states.async_all("switch")]
        # Never offer this integration's own entities: monitoring them would
        # create a feedback loop (the control switch would toggle itself).
        own = own_entity_ids(hass)
        entities = [entity_id for entity_id in entities if entity_id not in own]
        current = self.coordinator.data.get(self.key)
        if current and current not in entities:
            entities.insert(0, current)
        return entities

    def _choices(self) -> dict[str, str]:
        """Map unique display labels to entity IDs."""
        hass = self.coordinator.hass
        entities = self._candidates()
        names = {}
        for entity_id in entities:
            state = hass.states.get(entity_id)
            names[entity_id] = state.name if state else entity_id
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
