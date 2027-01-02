"""Aktionen für die Bedienung von Hand."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
import voluptuous as vol

from .const import DOMAIN, MANUAL_TEMP_MAX, MANUAL_TEMP_MIN
from .coordinator import WarmwasserConfigEntry, WarmwasserCoordinator

SERVICE_START = "start_hot_water"
SERVICE_STOP = "stop_hot_water"
SERVICE_START_CIRCULATION = "start_circulation"
SERVICE_STOP_CIRCULATION = "stop_circulation"

ATTR_TEMPERATURE = "temperature"
ATTR_DURATION = "duration"

START_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_TEMPERATURE): vol.All(
            vol.Coerce(float), vol.Range(min=MANUAL_TEMP_MIN, max=MANUAL_TEMP_MAX)
        )
    }
)
CIRCULATION_SCHEMA = vol.Schema(
    {vol.Optional(ATTR_DURATION): vol.All(vol.Coerce(float), vol.Range(min=1, max=240))}
)
EMPTY_SCHEMA = vol.Schema({})


def _coordinator(hass: HomeAssistant) -> WarmwasserCoordinator:
    entries: list[WarmwasserConfigEntry] = hass.config_entries.async_loaded_entries(
        DOMAIN
    )
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    return entries[0].runtime_data


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Aktionen anmelden."""

    async def start(call: ServiceCall) -> None:
        await _coordinator(hass).async_manual_start(call.data[ATTR_TEMPERATURE])

    async def stop(call: ServiceCall) -> None:
        await _coordinator(hass).async_manual_stop()

    async def start_circulation(call: ServiceCall) -> None:
        minutes = call.data.get(ATTR_DURATION)
        await _coordinator(hass).async_manual_circulation(
            timedelta(minutes=minutes) if minutes else None
        )

    async def stop_circulation(call: ServiceCall) -> None:
        await _coordinator(hass).async_manual_circulation_stop()

    for name, handler, schema in (
        (SERVICE_START, start, START_SCHEMA),
        (SERVICE_STOP, stop, EMPTY_SCHEMA),
        (SERVICE_START_CIRCULATION, start_circulation, CIRCULATION_SCHEMA),
        (SERVICE_STOP_CIRCULATION, stop_circulation, EMPTY_SCHEMA),
    ):
        hass.services.async_register(DOMAIN, name, handler, schema)
