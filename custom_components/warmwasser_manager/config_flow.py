"""Config Flow: Entitäten abfragen und prüfen."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State, callback
from homeassistant.helpers import entity_registry as er, selector
import voluptuous as vol

from .actuator import find_on_option
from .const import (
    CONF_BATTERY_SOC,
    CONF_CHARGE_DURATION,
    CONF_CIRCULATION,
    CONF_CONSUMPTION,
    CONF_DEDUCT,
    CONF_DEDUCT_LOCK,
    CONF_DHW_ACTIVE,
    CONF_DHW_CHARGE,
    CONF_DHW_SETPOINT,
    CONF_DHW_TEMP,
    CONF_DRY_RUN,
    CONF_FORECAST_NEXT_HOUR,
    CONF_FORECAST_TODAY,
    CONF_HEATING,
    CONF_PV_POWER,
    CONF_SURPLUS,
    CONF_SURPLUS_INVERT,
    DEFAULT_OPTIONS,
    DOMAIN,
)
from .options_flow import WarmwasserOptionsFlow
from .values import (
    CELSIUS,
    ENERGY_TO_KWH,
    HOUR_TO_KWH,
    PERCENT,
    POWER_TO_W,
    parse_float,
    read_heating,
)

NUMERIC_ENTITIES: dict[str, dict[str | None, float]] = {
    CONF_DHW_TEMP: CELSIUS,
    CONF_CONSUMPTION: POWER_TO_W,
    CONF_DEDUCT: POWER_TO_W,
    CONF_SURPLUS: POWER_TO_W,
    CONF_PV_POWER: POWER_TO_W,
    CONF_BATTERY_SOC: PERCENT,
    CONF_FORECAST_TODAY: ENERGY_TO_KWH,
    CONF_FORECAST_NEXT_HOUR: HOUR_TO_KWH,
}


def _entity(*domains: str) -> selector.EntitySelector:
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=list(domains)))


HEATPUMP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DHW_TEMP): _entity("sensor"),
        vol.Required(CONF_DHW_SETPOINT): _entity(
            "number", "input_number", "water_heater"
        ),
        vol.Required(CONF_DHW_CHARGE): _entity("switch", "input_boolean"),
        vol.Optional(CONF_CHARGE_DURATION): _entity("number", "input_number"),
        vol.Optional(CONF_CIRCULATION): _entity("select", "input_select"),
        vol.Optional(CONF_DHW_ACTIVE): _entity("binary_sensor", "input_boolean"),
        vol.Required(CONF_HEATING): _entity(
            "switch", "binary_sensor", "input_boolean", "select", "input_select",
            "climate", "sensor",
        ),
    }
)  # fmt: skip
PV_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PV_POWER): _entity("sensor", "input_number"),
        vol.Optional(CONF_CONSUMPTION): _entity("sensor", "input_number"),
        vol.Optional(CONF_SURPLUS): _entity("sensor", "input_number"),
        vol.Required(CONF_SURPLUS_INVERT, default=False): selector.BooleanSelector(),
        vol.Required(CONF_BATTERY_SOC): _entity("sensor", "input_number"),
        vol.Optional(CONF_DEDUCT): _entity("sensor", "input_number"),
        vol.Optional(CONF_DEDUCT_LOCK): _entity(
            "binary_sensor", "input_boolean", "switch"
        ),
    }
)
FORECAST_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_FORECAST_TODAY): _entity("sensor", "input_number"),
        vol.Required(CONF_FORECAST_NEXT_HOUR): _entity("sensor", "input_number"),
    }
)
DRY_RUN_SCHEMA = vol.Schema(
    {
        vol.Required(
            CONF_DRY_RUN, default=DEFAULT_OPTIONS[CONF_DRY_RUN]
        ): selector.BooleanSelector()
    }
)


def validate_entities(
    hass: HomeAssistant, schema: vol.Schema, user_input: Mapping[str, Any]
) -> dict[str, str]:
    """Existenz, Einheit und Wert jeder Entität des Schritts prüfen.

    Eine vorhandene, aber gerade nicht verfügbare Entität ist erlaubt: die
    Prognose der nächsten Stunde fehlt z. B. nachts.
    """
    errors: dict[str, str] = {}
    registry = er.async_get(hass)
    for marker, field in schema.schema.items():
        key = str(marker)
        entity_id = user_input.get(key)
        if not isinstance(field, selector.EntitySelector) or not entity_id:
            continue
        state = hass.states.get(entity_id)
        if state is None and registry.async_get(entity_id) is None:
            errors[key] = "entity_not_found"
        elif state is not None and (error := _check_state(key, state)):
            errors[key] = error
    return errors


def _check_state(key: str, state: State) -> str | None:
    if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        return None
    if units := NUMERIC_ENTITIES.get(key):
        if parse_float(state.state) is None:
            return "not_numeric"
        if state.attributes.get("unit_of_measurement") not in units:
            return "wrong_unit"
    elif key == CONF_HEATING and read_heating(state) is None:
        return "unknown_heating_state"
    elif key == CONF_CIRCULATION and find_on_option(state) is None:
        return "no_on_option"
    return None


class WarmwasserConfigFlow(ConfigFlow, domain=DOMAIN):
    """Drei Schritte: Wärmepumpe, PV und Speicher, Prognose."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options Flow aus options_flow.py."""
        return WarmwasserOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Einrichtung starten."""
        return await self.async_step_heatpump()

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Entitäten nachträglich ändern."""
        return await self.async_step_heatpump()

    async def async_step_heatpump(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Buderus-Entitäten."""
        errors = self._process(HEATPUMP_SCHEMA, user_input)
        if user_input is not None and not errors:
            return await self.async_step_pv()
        return self._form("heatpump", HEATPUMP_SCHEMA, user_input, errors)

    async def async_step_pv(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Fronius-Entitäten."""
        errors = self._process(PV_SCHEMA, user_input)
        if user_input is not None and not (
            user_input.get(CONF_CONSUMPTION) or user_input.get(CONF_SURPLUS)
        ):
            errors["base"] = "surplus_source_missing"
        if user_input is not None and not errors:
            return await self.async_step_forecast()
        return self._form("pv", PV_SCHEMA, user_input, errors)

    async def async_step_forecast(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Prognose-Entitäten; danach abschließen."""
        reconfigure = self.source == SOURCE_RECONFIGURE
        schema = (
            FORECAST_SCHEMA
            if reconfigure
            else FORECAST_SCHEMA.extend(DRY_RUN_SCHEMA.schema)
        )
        errors = self._process(FORECAST_SCHEMA, user_input)
        if user_input is None or errors:
            return self._form("forecast", schema, user_input, errors)
        if reconfigure:
            return self.async_update_reload_and_abort(
                self._get_reconfigure_entry(), data=self._data
            )
        return self.async_create_entry(
            title="Warmwasser-Manager",
            data=self._data,
            options={**DEFAULT_OPTIONS, CONF_DRY_RUN: user_input[CONF_DRY_RUN]},
        )

    def _process(
        self, schema: vol.Schema, user_input: dict[str, Any] | None
    ) -> dict[str, str]:
        if user_input is None:
            return {}
        errors = validate_entities(self.hass, schema, user_input)
        if not errors:
            keys = {str(marker) for marker in schema.schema}
            self._data.update({k: v for k, v in user_input.items() if k in keys})
        return errors

    def _form(
        self,
        step_id: str,
        schema: vol.Schema,
        user_input: dict[str, Any] | None,
        errors: dict[str, str],
    ) -> ConfigFlowResult:
        suggested: Mapping[str, Any] = user_input or {}
        if user_input is None and self.source == SOURCE_RECONFIGURE:
            suggested = self._get_reconfigure_entry().data
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )
