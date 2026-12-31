from __future__ import annotations

from typing import Any
import uuid

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_HISTORY_DAYS,
    CONF_MAX_HISTORY_CYCLES,
    CONF_NAME,
    CONF_NOTIFICATION_TARGET,
    CONF_POWER_SENSOR,
    CONF_POWER_SWITCH,
    CONF_PUMPS,
    CONF_PUMP_ID,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_MAX_HISTORY_CYCLES,
    DOMAIN,
)
from .util import (
    async_send_test_notification,
    get_general_option,
    get_notification_target,
    get_pumps,
    normalize_notify_target,
    notification_target_options,
    own_entity_ids,
)


def _pump_schema(exclude: list[str]) -> vol.Schema:
    """Return the minimal per-pump configuration schema.

    Optional selectors carry no ``default``: voluptuous validates defaults, and
    an entity selector rejects ``None``. Current values are supplied as
    suggested values instead.
    """
    return vol.Schema(
        {
            vol.Required(CONF_NAME): str,
            vol.Required(CONF_POWER_SENSOR): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="sensor",
                    device_class="power",
                    multiple=False,
                    exclude_entities=exclude,
                )
            ),
            vol.Optional(CONF_POWER_SWITCH): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain="switch", multiple=False, exclude_entities=exclude
                )
            ),
        }
    )


def _notification_field(hass: HomeAssistant, current: str = "") -> dict:
    return {
        vol.Optional(CONF_NOTIFICATION_TARGET): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=notification_target_options(hass, current),
                custom_value=True,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
    }


def _history_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HISTORY_DAYS): vol.All(vol.Coerce(int), vol.Range(min=1)),
            vol.Required(CONF_MAX_HISTORY_CYCLES): vol.All(
                vol.Coerce(int), vol.Range(min=1)
            ),
        }
    )


def _validate_pump(hass: HomeAssistant, user_input: dict) -> dict[str, str]:
    errors: dict[str, str] = {}
    own = own_entity_ids(hass)
    for key in (CONF_POWER_SENSOR, CONF_POWER_SWITCH):
        if user_input.get(key) and user_input[key] in own:
            errors[key] = "own_entity"
    if not str(user_input.get(CONF_NAME, "")).strip():
        errors[CONF_NAME] = "name_required"
    return errors


def _apply_pump_input(pump: dict, user_input: dict) -> dict:
    """Merge form input into a pump, keeping thresholds set on the device."""
    updated = dict(pump)
    updated[CONF_NAME] = str(user_input[CONF_NAME]).strip()
    updated[CONF_POWER_SENSOR] = user_input[CONF_POWER_SENSOR]
    if user_input.get(CONF_POWER_SWITCH):
        updated[CONF_POWER_SWITCH] = user_input[CONF_POWER_SWITCH]
    else:
        updated.pop(CONF_POWER_SWITCH, None)
    return updated


def _pump_choice_schema(pumps: dict) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_PUMP_ID): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        {"value": pid, "label": p.get(CONF_NAME, pid)}
                        for pid, p in pumps.items()
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            )
        }
    )


class SumpPumpMonitorConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 4

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_pump(self.hass, user_input)
            if not errors:
                pump = _apply_pump_input({}, user_input)
                return self.async_create_entry(
                    title="Sump Pump Monitor",
                    data={
                        CONF_PUMPS: {uuid.uuid4().hex: pump},
                        CONF_NOTIFICATION_TARGET: normalize_notify_target(
                            user_input.get(CONF_NOTIFICATION_TARGET, "")
                        ),
                        CONF_HISTORY_DAYS: DEFAULT_HISTORY_DAYS,
                        CONF_MAX_HISTORY_CYCLES: DEFAULT_MAX_HISTORY_CYCLES,
                    },
                )

        schema = vol.Schema(
            {
                **_pump_schema(sorted(own_entity_ids(self.hass))).schema,
                **_notification_field(self.hass),
            }
        )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SumpPumpMonitorOptionsFlow()


class SumpPumpMonitorOptionsFlow(config_entries.OptionsFlowWithReload):
    def _save_options(self, pumps: dict | None = None, **overrides) -> dict:
        entry = self.config_entry
        options = dict(entry.options)
        options[CONF_PUMPS] = pumps if pumps is not None else get_pumps(entry)
        options[CONF_NOTIFICATION_TARGET] = get_notification_target(entry)
        options[CONF_HISTORY_DAYS] = get_general_option(
            entry, CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS
        )
        options[CONF_MAX_HISTORY_CYCLES] = get_general_option(
            entry, CONF_MAX_HISTORY_CYCLES, DEFAULT_MAX_HISTORY_CYCLES
        )
        options.update(overrides)
        return options

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(
            step_id="init",
            menu_options=[
                "add_pump",
                "rename_pump",
                "remove_pump",
                "notification",
                "test_notification",
                "history",
            ],
        )

    async def async_step_test_notification(self, user_input=None):
        """Send a test message to the saved target; nothing is changed."""
        if await async_send_test_notification(self.hass, self.config_entry):
            return self.async_abort(reason="test_notification_sent")
        return self.async_abort(reason="test_notification_failed")

    async def async_step_notification(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(
                data=self._save_options(
                    **{
                        CONF_NOTIFICATION_TARGET: normalize_notify_target(
                            user_input.get(CONF_NOTIFICATION_TARGET, "")
                        )
                    }
                )
            )
        current = get_notification_target(self.config_entry)
        schema = vol.Schema(_notification_field(self.hass, current))
        return self.async_show_form(
            step_id="notification",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {CONF_NOTIFICATION_TARGET: normalize_notify_target(current)} if current else {},
            ),
        )

    async def async_step_history(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(
                data=self._save_options(
                    **{
                        CONF_HISTORY_DAYS: int(user_input[CONF_HISTORY_DAYS]),
                        CONF_MAX_HISTORY_CYCLES: int(user_input[CONF_MAX_HISTORY_CYCLES]),
                    }
                )
            )
        entry = self.config_entry
        return self.async_show_form(
            step_id="history",
            data_schema=self.add_suggested_values_to_schema(
                _history_schema(),
                {
                    CONF_HISTORY_DAYS: get_general_option(
                        entry, CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS
                    ),
                    CONF_MAX_HISTORY_CYCLES: get_general_option(
                        entry, CONF_MAX_HISTORY_CYCLES, DEFAULT_MAX_HISTORY_CYCLES
                    ),
                },
            ),
        )

    async def async_step_add_pump(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_pump(self.hass, user_input)
            if not errors:
                pumps = get_pumps(self.config_entry)
                pumps[uuid.uuid4().hex] = _apply_pump_input({}, user_input)
                return self.async_create_entry(data=self._save_options(pumps))
        return self.async_show_form(
            step_id="add_pump",
            data_schema=self.add_suggested_values_to_schema(
                _pump_schema(sorted(own_entity_ids(self.hass))), user_input or {}
            ),
            errors=errors,
        )

    async def async_step_rename_pump(self, user_input=None):
        """Rename a pump; its history, settings and entity IDs are kept."""
        pumps = get_pumps(self.config_entry)
        if not pumps:
            return self.async_abort(reason="no_pumps")
        errors: dict[str, str] = {}
        if user_input is not None:
            pump_id = user_input[CONF_PUMP_ID]
            name = str(user_input.get(CONF_NAME, "")).strip()
            if pump_id not in pumps:
                return self.async_abort(reason="pump_not_found")
            if not name:
                errors[CONF_NAME] = "name_required"
            else:
                pumps[pump_id][CONF_NAME] = name
                return self.async_create_entry(data=self._save_options(pumps))
        schema = _pump_choice_schema(pumps).extend({vol.Required(CONF_NAME): str})
        return self.async_show_form(
            step_id="rename_pump",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    async def async_step_remove_pump(self, user_input=None):
        pumps = get_pumps(self.config_entry)
        if not pumps:
            return self.async_abort(reason="no_pumps")
        if user_input is not None:
            pumps.pop(user_input[CONF_PUMP_ID], None)
            if not pumps:
                return self.async_abort(reason="last_pump")
            return self.async_create_entry(data=self._save_options(pumps))
        return self.async_show_form(
            step_id="remove_pump", data_schema=_pump_choice_schema(pumps)
        )
