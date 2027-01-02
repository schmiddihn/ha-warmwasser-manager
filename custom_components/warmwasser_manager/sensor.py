"""Diagnose-Sensoren des Warmwasser-Managers."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import CoordinatorData, WarmwasserConfigEntry, WarmwasserCoordinator
from .logic import Condition

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class WarmwasserSensorDescription(SensorEntityDescription):
    """Sensorbeschreibung mit Zugriff auf die Koordinatordaten."""

    value_fn: Callable[[CoordinatorData], str | float | datetime | None]
    attributes_fn: Callable[[CoordinatorData], dict[str, Any]] | None = None


def _conditions(conditions: list[Condition]) -> list[dict[str, Any]]:
    return [{"text": c.text, "wert": c.value, "erfuellt": c.ok} for c in conditions]


def _status_attributes(data: CoordinatorData) -> dict[str, Any]:
    m = data.measurements
    return {
        "code": data.reason,
        "betriebsmodus": m.mode,
        "bereitung_aktiv": data.session is not None,
        "aktives_ziel": data.session.target if data.session else None,
        "letzter_start": data.last_start,
        "heute_aufbereitet": data.prepared_today,
        "letztes_ende": data.last_end,
        "letzter_endgrund": data.last_end_reason,
        "zirkulation_bis": data.circulation_until,
        "testbetrieb": data.dry_run,
        "letzter_fehler": data.error,
        "minimum": data.min_temp,
        "boost_ziel": data.boost_target,
        "ww_temperatur": m.temperature,
        "pv_ueberschuss_w": m.surplus,
        "pv_erzeugung_w": m.pv_power,
        "pv_speicher_soc": m.battery_soc,
        "prognose_heute_kwh": m.forecast_today,
        "prognose_naechste_stunde_kwh": m.forecast_next_hour,
        "abzug_w": data.deducted,
        "abzug_gesperrt": data.deduct_locked,
        "zirkulation_verfuegbar": data.has_circulation,
        "handziel": data.manual_target,
        "logikplan": {
            "zweige": [
                {
                    "name": branch.name,
                    "ziel": branch.target,
                    "erfuellt": branch.ok,
                    "bedingungen": _conditions(branch.conditions),
                }
                for branch in data.branches
            ],
            "freigaben": _conditions(data.releases),
        },
    }


SENSORS: tuple[WarmwasserSensorDescription, ...] = (
    WarmwasserSensorDescription(
        key="status",
        translation_key="status",
        icon="mdi:water-boiler",
        value_fn=lambda data: data.status,
        attributes_fn=_status_attributes,
    ),
    WarmwasserSensorDescription(
        key="target",
        translation_key="target",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda data: data.session.target if data.session else None,
    ),
    WarmwasserSensorDescription(
        key="last_start",
        translation_key="last_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.last_start,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: WarmwasserConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Sensoren anlegen."""
    async_add_entities(
        WarmwasserSensor(entry.runtime_data, description) for description in SENSORS
    )


class WarmwasserSensor(CoordinatorEntity[WarmwasserCoordinator], SensorEntity):
    """Sensor auf Basis der Koordinatordaten."""

    _attr_has_entity_name = True
    # Messwerte stehen schon in ihren Ursprungssensoren im Verlauf.
    _unrecorded_attributes = frozenset(
        {
            "ww_temperatur",
            "pv_ueberschuss_w",
            "pv_erzeugung_w",
            "pv_speicher_soc",
            "prognose_heute_kwh",
            "prognose_naechste_stunde_kwh",
            "logikplan",
            "abzug_w",
            "handziel",
            "zirkulation_verfuegbar",
            "boost_ziel",
            "minimum",
        }
    )
    entity_description: WarmwasserSensorDescription

    def __init__(
        self,
        coordinator: WarmwasserCoordinator,
        description: WarmwasserSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Warmwasser-Manager",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> str | float | datetime | None:
        """Aktueller Wert."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Zusatzinformationen des Statussensors."""
        if self.entity_description.attributes_fn is None:
            return None
        return self.entity_description.attributes_fn(self.coordinator.data)
