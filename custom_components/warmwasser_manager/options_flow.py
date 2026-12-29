"""Options Flow: alle Parameter in der Oberfläche ändern."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigFlowResult, OptionsFlowWithReload
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector
import voluptuous as vol

from .const import (
    CONF_BATTERY_DRAIN,
    CONF_BOOST_MIN_SOC,
    CONF_BOOST_ON_POOR_DAY,
    CONF_CIRCULATION_RUNTIME,
    CONF_CIRCULATION_TEMP,
    CONF_COLD_START_IMMEDIATE,
    CONF_COOLDOWN,
    CONF_DRY_RUN,
    CONF_FALLBACK_END,
    CONF_FALLBACK_START,
    CONF_FORECAST_THRESHOLD,
    CONF_HYSTERESIS,
    CONF_LOCK_DAYS,
    CONF_MAX_RUNTIME,
    CONF_MIN_RUNTIME,
    CONF_MIN_TEMP,
    CONF_NEXT_HOUR_THRESHOLD,
    CONF_PREHEAT,
    CONF_PREHEAT_BELOW,
    CONF_PREHEAT_START,
    CONF_PREHEAT_TARGET,
    CONF_PV_POWER_THRESHOLD,
    CONF_SOC_THRESHOLD,
    CONF_STABLE_TIME,
    CONF_START_EARLY,
    CONF_START_REGULAR,
    CONF_SURPLUS_THRESHOLD,
    CONF_TARGET_SUMMER_HIGH,
    CONF_TARGET_SUMMER_LOW,
    CONF_TARGET_TOLERANCE,
    CONF_TARGET_WINTER,
    DEFAULT_OPTIONS,
    WEEKDAYS,
)
from .logic import Settings


def _number(
    minimum: float, maximum: float, step: float, unit: str
) -> selector.NumberSelector:
    return selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=selector.NumberSelectorMode.BOX,
        )
    )


_WEEKDAYS = selector.SelectSelector(
    selector.SelectSelectorConfig(
        options=WEEKDAYS,
        multiple=True,
        mode=selector.SelectSelectorMode.DROPDOWN,
        translation_key="weekday",
    )
)
_TIME = selector.TimeSelector()
_BOOL = selector.BooleanSelector()

# Abschnitt -> Feld -> Eingabeelement
SECTIONS: dict[str, dict[str, selector.Selector[Any]]] = {
    "temperatures": {
        CONF_MIN_TEMP: _number(30, 60, 0.5, "°C"),
        CONF_TARGET_WINTER: _number(40, 65, 0.5, "°C"),
        CONF_TARGET_SUMMER_LOW: _number(40, 65, 0.5, "°C"),
        CONF_TARGET_SUMMER_HIGH: _number(45, 70, 0.5, "°C"),
        CONF_HYSTERESIS: _number(1, 20, 0.5, "K"),
        CONF_TARGET_TOLERANCE: _number(0, 3, 0.1, "K"),
    },
    "schedule": {
        CONF_LOCK_DAYS: _WEEKDAYS,
        CONF_START_REGULAR: _TIME,
        CONF_START_EARLY: _TIME,
        CONF_FALLBACK_START: _TIME,
        CONF_FALLBACK_END: _TIME,
        CONF_COLD_START_IMMEDIATE: _BOOL,
    },
    "preheat_section": {
        CONF_PREHEAT: _BOOL,
        CONF_PREHEAT_START: _TIME,
        CONF_PREHEAT_BELOW: _number(35, 65, 0.5, "°C"),
        CONF_PREHEAT_TARGET: _number(40, 65, 0.5, "°C"),
    },
    "pv": {
        CONF_FORECAST_THRESHOLD: _number(0, 200, 0.5, "kWh"),
        CONF_NEXT_HOUR_THRESHOLD: _number(0, 50, 0.1, "kWh"),
        CONF_SURPLUS_THRESHOLD: _number(0, 30000, 50, "W"),
        CONF_PV_POWER_THRESHOLD: _number(0, 30000, 50, "W"),
        CONF_SOC_THRESHOLD: _number(0, 100, 1, "%"),
        CONF_BOOST_MIN_SOC: _number(0, 100, 1, "%"),
        CONF_BATTERY_DRAIN: _BOOL,
        CONF_BOOST_ON_POOR_DAY: _BOOL,
    },
    "protection": {
        CONF_MIN_RUNTIME: _number(0, 240, 5, "min"),
        CONF_MAX_RUNTIME: _number(30, 720, 5, "min"),
        CONF_COOLDOWN: _number(0, 720, 5, "min"),
        CONF_STABLE_TIME: _number(0, 60, 1, "min"),
    },
    "circulation": {
        CONF_CIRCULATION_TEMP: _number(40, 70, 0.5, "°C"),
        CONF_CIRCULATION_RUNTIME: _number(0, 240, 5, "min"),
    },
}


def build_schema(values: Mapping[str, Any]) -> vol.Schema:
    """Formular mit den aktuellen Werten als Vorbelegung."""
    schema: dict[vol.Marker, Any] = {
        vol.Required(CONF_DRY_RUN, default=values[CONF_DRY_RUN]): _BOOL
    }
    for index, (name, fields) in enumerate(SECTIONS.items()):
        schema[vol.Required(name)] = section(
            vol.Schema(
                {
                    vol.Required(key, default=values[key]): field
                    for key, field in fields.items()
                }
            ),
            {"collapsed": index > 0},
        )
    return vol.Schema(schema)


def validate_options(options: Mapping[str, Any]) -> str | None:
    """Zusammenhänge prüfen; liefert einen Fehlerschlüssel oder None."""
    s = Settings.from_options(options)
    if min(s.target_winter, s.target_low) < s.min_temp + s.hysteresis:
        return "target_too_low"
    if s.target_high < s.target_low:
        return "high_below_low"
    if s.tolerance >= s.hysteresis:
        return "tolerance_too_high"
    if not s.start_early <= s.start_regular <= s.fallback_start < s.fallback_end:
        return "time_order"
    if s.preheat and s.preheat_target < s.preheat_below + s.hysteresis:
        return "preheat_too_low"
    if s.min_runtime >= s.max_runtime:
        return "runtime_order"
    return None


class WarmwasserOptionsFlow(OptionsFlowWithReload):
    """Ein Formular mit einklappbaren Abschnitten."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Parameter anzeigen und speichern."""
        errors: dict[str, str] = {}
        values = {**DEFAULT_OPTIONS, **self.config_entry.options}
        if user_input is not None:
            values[CONF_DRY_RUN] = user_input[CONF_DRY_RUN]
            for name in SECTIONS:
                values.update(user_input[name])
            if (error := validate_options(values)) is None:
                return self.async_create_entry(data=values)
            errors["base"] = error
        return self.async_show_form(
            step_id="init", data_schema=build_schema(values), errors=errors
        )
