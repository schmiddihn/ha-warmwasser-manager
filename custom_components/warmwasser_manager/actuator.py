"""Schreibzugriffe auf die Wärmepumpe."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
import logging
from math import ceil
from typing import Any

from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, State, split_entity_id
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CIRCULATION_ON_OPTIONS,
    CONF_CHARGE_DURATION,
    CONF_CIRCULATION,
    CONF_DHW_CHARGE,
    CONF_DHW_SETPOINT,
)
from .values import parse_float

_LOGGER = logging.getLogger(__name__)


class DhwActuator:
    """Kapselt Solltemperatur und (optionalen) Ladeschalter."""

    def __init__(self, hass: HomeAssistant, data: Mapping[str, Any]) -> None:
        self._hass = hass
        self._setpoint_entity: str = data[CONF_DHW_SETPOINT]
        self._charge_entity: str | None = data.get(CONF_DHW_CHARGE)
        self._duration_entity: str | None = data.get(CONF_CHARGE_DURATION)
        self._circulation_entity: str | None = data.get(CONF_CIRCULATION)

    @property
    def has_switch(self) -> bool:
        """Ladeschalter gewählt? Fehlt nur in Einträgen aus Versionen vor 1.4.2."""
        return self._charge_entity is not None

    @property
    def switch_is_on(self) -> bool | None:
        """Zustand des Ladeschalters; None = unbekannt oder nicht vorhanden."""
        if self._charge_entity is None:
            return None
        state = self._hass.states.get(self._charge_entity)
        if state is None or state.state not in ("on", "off"):
            return None
        return state.state == STATE_ON

    @property
    def setpoint(self) -> float | None:
        """Aktuelle Solltemperatur."""
        state = self._setpoint_state
        if state is None:
            return None
        if state.domain == "water_heater":
            return parse_float(state.attributes.get("temperature"))
        return parse_float(state.state)

    @property
    def max_setpoint(self) -> float | None:
        """Höchster Wert, den die Solltemperatur-Entität annimmt."""
        state = self._setpoint_state
        if state is None:
            return None
        key = "max_temp" if state.domain == "water_heater" else "max"
        maximum = parse_float(state.attributes.get(key))
        return maximum if maximum is not None and maximum > 0 else None

    async def async_start(
        self, target: float, original: float, max_runtime: timedelta
    ) -> None:
        """Ziel setzen und Bereitung auslösen."""
        await self._async_set_setpoint(target)
        try:
            await self._async_set_duration(max_runtime)
            await self._async_switch(on=True)
        except HomeAssistantError:
            # Kein halb ausgeführter Start: Solltemperatur zurücknehmen.
            await self._async_set_setpoint(original)
            raise

    async def async_set_target(self, target: float) -> None:
        """Ziel einer laufenden Bereitung ändern."""
        await self._async_set_setpoint(target)

    async def async_stop(
        self, target: float, original: float, *, already_off: bool = False
    ) -> None:
        """Bereitung beenden und vorherige Solltemperatur wiederherstellen."""
        if not already_off:
            await self._async_switch(on=False)
        current = self.setpoint
        changed_by_user = (
            current is not None
            and abs(current - target) > 0.5
            and abs(current - original) > 0.5
        )
        if changed_by_user:
            _LOGGER.info(
                "%s wurde zwischenzeitlich geändert und bleibt bei %.1f °C",
                self._setpoint_entity,
                current,
            )
            return
        await self._async_set_setpoint(original)

    @property
    def circulation_option(self) -> str | None:
        """Aktuelle Betriebsart der Zirkulation; None = nicht verfügbar."""
        state = self._circulation_state
        if state is None or state.state not in state.attributes.get("options", []):
            return None
        return state.state

    @property
    def circulation_on_option(self) -> str | None:
        """Auswahlwert für „dauerhaft ein“."""
        return find_on_option(self._circulation_state)

    async def async_set_circulation(self, option: str) -> None:
        """Betriebsart der Zirkulation wählen."""
        if self._circulation_entity is None:
            return
        await self._hass.services.async_call(
            split_entity_id(self._circulation_entity)[0],
            "select_option",
            {"entity_id": self._circulation_entity, "option": option},
            blocking=True,
        )

    async def async_restore_circulation(self, original: str) -> None:
        """Vorherige Betriebsart wiederherstellen, außer sie wurde umgestellt."""
        current = self.circulation_option
        if current is not None and current not in (
            original,
            self.circulation_on_option,
        ):
            _LOGGER.info("Zirkulation wurde umgestellt und bleibt auf %s", current)
            return
        await self.async_set_circulation(original)

    @property
    def _circulation_state(self) -> State | None:
        if self._circulation_entity is None:
            return None
        return self._hass.states.get(self._circulation_entity)

    @property
    def _setpoint_state(self) -> State | None:
        return self._hass.states.get(self._setpoint_entity)

    async def _async_set_setpoint(self, value: float) -> None:
        domain = split_entity_id(self._setpoint_entity)[0]
        if domain == "water_heater":
            service, key = "set_temperature", "temperature"
        else:  # number, input_number
            service, key = "set_value", "value"
        await self._hass.services.async_call(
            domain,
            service,
            {"entity_id": self._setpoint_entity, key: value},
            blocking=True,
        )

    async def _async_set_duration(self, max_runtime: timedelta) -> None:
        """Ladedauer der Wärmepumpe an die maximale Laufzeit anpassen."""
        if self._duration_entity is None:
            return
        # Die Regelung kennt nur Schritte von 15 Minuten.
        minutes = float(ceil(max_runtime / timedelta(minutes=15)) * 15)
        state = self._hass.states.get(self._duration_entity)
        maximum = parse_float(state.attributes.get("max")) if state else None
        if maximum:
            minutes = min(minutes, maximum)
        await self._hass.services.async_call(
            split_entity_id(self._duration_entity)[0],
            "set_value",
            {"entity_id": self._duration_entity, "value": minutes},
            blocking=True,
        )

    async def _async_switch(self, *, on: bool) -> None:
        if self._charge_entity is None:
            return
        await self._hass.services.async_call(
            split_entity_id(self._charge_entity)[0],
            "turn_on" if on else "turn_off",
            {"entity_id": self._charge_entity},
            blocking=True,
        )


def find_on_option(state: State | None) -> str | None:
    """Auswahlwert finden, der die Zirkulation dauerhaft einschaltet."""
    if state is None:
        return None
    options: list[str] = state.attributes.get("options") or []
    return next((o for o in options if o.lower() in CIRCULATION_ON_OPTIONS), None)
