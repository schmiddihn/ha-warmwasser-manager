"""Warmwasser-Manager: PV- und prognosegeführte Warmwasserbereitung."""

from __future__ import annotations

import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .actuator import DhwActuator
from .coordinator import (
    PersistentState,
    WarmwasserConfigEntry,
    WarmwasserCoordinator,
    get_store,
)

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: WarmwasserConfigEntry) -> bool:
    """Integration einrichten."""
    coordinator = WarmwasserCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    # Der Koordinator plant nur mit mindestens einem Zuhörer weiter. So läuft die
    # Steuerung auch dann, wenn alle Sensoren deaktiviert sind.
    entry.async_on_unload(coordinator.async_add_listener(lambda: None))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WarmwasserConfigEntry) -> bool:
    """Integration entladen.

    Beim Neuladen (z. B. nach geänderten Optionen) läuft eine Bereitung weiter
    und wird danach fortgesetzt. Beim Deaktivieren wird sie beendet.
    """
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and entry.disabled_by is not None:
        await entry.runtime_data.async_release()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: WarmwasserConfigEntry) -> None:
    """Beim Löschen laufende Bereitung beenden und Speicher entfernen."""
    store = get_store(hass, entry.entry_id)
    if raw := await store.async_load():
        state = PersistentState.from_dict(raw)
        actuator = DhwActuator(hass, entry.data)
        if (circulation := state.circulation) is not None:
            try:
                await actuator.async_restore_circulation(circulation.original_option)
            except HomeAssistantError as err:
                _LOGGER.error(
                    "Zirkulation bitte von Hand auf %s stellen: %s",
                    circulation.original_option,
                    err,
                )
        if (session := state.session) is not None:
            try:
                await actuator.async_stop(session.target, session.original_setpoint)
            except HomeAssistantError as err:
                _LOGGER.error(
                    "Solltemperatur %.1f °C bitte von Hand wiederherstellen: %s",
                    session.original_setpoint,
                    err,
                )
    await store.async_remove()
