"""Konstanten des Warmwasser-Managers."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Final

DOMAIN: Final = "warmwasser_manager"

# --- Entitäten (Config Flow, entry.data) ------------------------------------
CONF_DHW_TEMP: Final = "dhw_temp_entity"
CONF_DHW_SETPOINT: Final = "dhw_setpoint_entity"
CONF_DHW_CHARGE: Final = "dhw_charge_entity"
CONF_DHW_ACTIVE: Final = "dhw_active_entity"
CONF_CHARGE_DURATION: Final = "charge_duration_entity"
CONF_CIRCULATION: Final = "circulation_entity"
CONF_HEATING: Final = "heating_entity"
CONF_CONSUMPTION: Final = "consumption_entity"
CONF_DEDUCT: Final = "deduct_entity"
CONF_DEDUCT_LOCK: Final = "deduct_lock_entity"
CONF_SURPLUS: Final = "surplus_entity"
CONF_SURPLUS_INVERT: Final = "surplus_invert"
CONF_PV_POWER: Final = "pv_power_entity"
CONF_BATTERY_SOC: Final = "battery_soc_entity"
CONF_FORECAST_TODAY: Final = "forecast_today_entity"
CONF_FORECAST_NEXT_HOUR: Final = "forecast_next_hour_entity"

# --- Parameter (Options Flow, entry.options) --------------------------------
CONF_DRY_RUN: Final = "dry_run"

CONF_MIN_TEMP: Final = "min_temp"
CONF_TARGET_WINTER: Final = "target_winter"
CONF_TARGET_SUMMER_LOW: Final = "target_summer_low"
CONF_TARGET_SUMMER_HIGH: Final = "target_summer_high"
CONF_HYSTERESIS: Final = "hysteresis"
CONF_TARGET_TOLERANCE: Final = "target_tolerance"

CONF_LOCK_DAYS: Final = "lock_days"
CONF_START_REGULAR: Final = "start_regular"
CONF_START_EARLY: Final = "start_early"
CONF_FALLBACK_START: Final = "fallback_start"
CONF_FALLBACK_END: Final = "fallback_end"
CONF_COLD_START_IMMEDIATE: Final = "cold_start_immediate"

CONF_FORECAST_THRESHOLD: Final = "forecast_threshold"
CONF_NEXT_HOUR_THRESHOLD: Final = "next_hour_threshold"
CONF_SURPLUS_THRESHOLD: Final = "surplus_threshold"
CONF_PV_POWER_THRESHOLD: Final = "pv_power_threshold"
CONF_SOC_THRESHOLD: Final = "soc_threshold"
CONF_BOOST_MIN_SOC: Final = "boost_min_soc"
CONF_BATTERY_DRAIN: Final = "battery_drain"
CONF_BOOST_ON_POOR_DAY: Final = "boost_on_poor_day"

CONF_MIN_RUNTIME: Final = "min_runtime"
CONF_MAX_RUNTIME: Final = "max_runtime"
CONF_COOLDOWN: Final = "cooldown"
CONF_STABLE_TIME: Final = "stable_time"

CONF_CIRCULATION_TEMP: Final = "circulation_temp"
CONF_CIRCULATION_RUNTIME: Final = "circulation_runtime"

CONF_PREHEAT: Final = "preheat"
CONF_PREHEAT_START: Final = "preheat_start"
CONF_PREHEAT_BELOW: Final = "preheat_below"
CONF_PREHEAT_TARGET: Final = "preheat_target"

WEEKDAYS: Final = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

DEFAULT_OPTIONS: Final[dict[str, Any]] = {
    CONF_DRY_RUN: True,
    # Temperaturen (°C / K)
    CONF_MIN_TEMP: 43.0,
    CONF_TARGET_WINTER: 50.0,
    CONF_TARGET_SUMMER_LOW: 55.0,
    CONF_TARGET_SUMMER_HIGH: 65.0,
    CONF_HYSTERESIS: 5.0,
    CONF_TARGET_TOLERANCE: 0.5,
    # Zeiten
    CONF_LOCK_DAYS: ["sat"],
    CONF_START_REGULAR: "10:00:00",
    CONF_START_EARLY: "09:00:00",
    CONF_FALLBACK_START: "12:00:00",
    CONF_FALLBACK_END: "18:00:00",
    CONF_COLD_START_IMMEDIATE: True,
    # PV, Speicher, Prognose
    CONF_FORECAST_THRESHOLD: 15.0,
    CONF_NEXT_HOUR_THRESHOLD: 2.0,
    CONF_SURPLUS_THRESHOLD: 1500.0,
    CONF_PV_POWER_THRESHOLD: 2000.0,
    CONF_SOC_THRESHOLD: 50.0,
    CONF_BOOST_MIN_SOC: 40.0,
    CONF_BATTERY_DRAIN: True,
    CONF_BOOST_ON_POOR_DAY: True,
    # Taktschutz (Minuten)
    CONF_MIN_RUNTIME: 30,
    CONF_MAX_RUNTIME: 240,
    CONF_COOLDOWN: 60,
    CONF_STABLE_TIME: 5,
    # Zirkulation (nur mit gewählter Zirkulations-Entität)
    CONF_CIRCULATION_TEMP: 55.0,
    CONF_CIRCULATION_RUNTIME: 30,
    # Vorheizen am Abend vor einem Sperrtag
    CONF_PREHEAT: True,
    CONF_PREHEAT_START: "22:00:00",
    CONF_PREHEAT_BELOW: 50.0,
    CONF_PREHEAT_TARGET: 55.0,
}

# --- Heizungsstatus: Zustand (klein geschrieben) -> Heizung an / aus --------
HEATING_ON_STATES: Final = frozenset(
    {
        "on", "true", "1", "an", "ein", "aktiv",
        "heat", "heating", "heizen", "winter",
        "auto", "automatik", "automatisch", "manual", "manuell",
    }
)  # fmt: skip
HEATING_OFF_STATES: Final = frozenset(
    {
        "off", "false", "0", "aus", "inaktiv",
        "summer", "sommer", "cool", "cooling", "kühlen",
    }
)  # fmt: skip

# Auswahlwert, der die Zirkulationspumpe dauerhaft einschaltet
CIRCULATION_ON_OPTIONS: Final = frozenset(
    {"on", "an", "ein", "continuous", "dauerhaft"}
)

# --- Laufzeitverhalten ------------------------------------------------------
UPDATE_INTERVAL: Final = timedelta(minutes=1)
# Solange die Wärmepumpe den Schaltbefehl nicht bestätigt, wird er wiederholt.
RESEND_INTERVAL: Final = timedelta(minutes=10)
# Der Ladeschalter muss so lange aus sein, bis die Bereitung als von der
# Wärmepumpe beendet gilt (überbrückt kurze Rückmelde-Aussetzer).
RELEASE_DELAY: Final = timedelta(minutes=2)
# Pause nach einem fehlgeschlagenen Service-Aufruf.
ERROR_BACKOFF: Final = timedelta(minutes=5)

# Laufzeit der Zirkulation von Hand, wenn die Automatik abgeschaltet ist (0 min)
DEFAULT_MANUAL_CIRCULATION: Final = timedelta(minutes=30)

# Von Hand wählbare Solltemperatur (°C)
MANUAL_TEMP_MIN: Final = 40
MANUAL_TEMP_MAX: Final = 70

STORAGE_VERSION: Final = 1
