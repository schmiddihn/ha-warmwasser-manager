"""Lesen und Normalisieren von Entitätszuständen."""

from __future__ import annotations

from math import isfinite
from typing import Any

from homeassistant.core import State

from .const import HEATING_OFF_STATES, HEATING_ON_STATES

# Einheit -> Faktor auf die Basiseinheit
POWER_TO_W: dict[str | None, float] = {None: 1, "W": 1, "kW": 1000, "MW": 1_000_000}
ENERGY_TO_KWH: dict[str | None, float] = {None: 1, "Wh": 0.001, "kWh": 1, "MWh": 1000}
# Eine mittlere Leistung über die nächste Stunde entspricht zahlengleich kWh.
HOUR_TO_KWH: dict[str | None, float] = {**ENERGY_TO_KWH, "W": 0.001, "kW": 1}
CELSIUS: dict[str | None, float] = {None: 1, "°C": 1}
PERCENT: dict[str | None, float] = {None: 1, "%": 1}


def parse_float(value: Any) -> float | None:
    """Zahl lesen; None bei unbekannt, nicht verfügbar oder Text."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None


def read_number(state: State | None, units: dict[str | None, float]) -> float | None:
    """Zustand in die Basiseinheit umrechnen."""
    if state is None or (number := parse_float(state.state)) is None:
        return None
    factor = units.get(state.attributes.get("unit_of_measurement"))
    return None if factor is None else number * factor


def read_heating(state: State | None) -> bool | None:
    """Heizung an? None, wenn der Zustand nicht zuzuordnen ist."""
    if state is None:
        return None
    value = state.state.strip().lower()
    if value in HEATING_ON_STATES:
        return True
    if value in HEATING_OFF_STATES:
        return False
    return None
