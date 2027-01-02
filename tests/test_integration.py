"""Flows und Koordinator in einer echten Home-Assistant-Instanz."""

from datetime import timedelta

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntryDisabler,
    ConfigEntryState,
)
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.warmwasser_manager.const import DEFAULT_OPTIONS, DOMAIN
from custom_components.warmwasser_manager.coordinator import PersistentState
from custom_components.warmwasser_manager.options_flow import SECTIONS, validate_options

HEATPUMP = {
    "dhw_temp_entity": "sensor.boiler_dhw_curtemp",
    "dhw_setpoint_entity": "number.boiler_dhw_seltempsingle",
    "dhw_charge_entity": "switch.thermostat_dhw_charge",
    "dhw_active_entity": "binary_sensor.boiler_tapwateractive",
    "heating_entity": "switch.boiler_heatingactivated",
}
PV = {
    "surplus_entity": "sensor.netz",
    "surplus_invert": True,
    "pv_power_entity": "sensor.pv_leistung",
    "battery_soc_entity": "sensor.batterie_soc",
}
FORECAST = {
    "forecast_today_entity": "sensor.prognose_heute",
    "forecast_next_hour_entity": "sensor.prognose_naechste_stunde",
}
STATUS = "sensor.warmwasser_manager_status"


@pytest.fixture(autouse=True)
async def states(hass, freezer):
    """Sommertag (Mittwoch), 08:00 Uhr; Speicher 50 °C, gute Prognose."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to("2026-07-01T06:00:00+00:00")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "50", {"unit_of_measurement": "°C"}
    )
    hass.states.async_set(
        "number.boiler_dhw_seltempsingle", "48", {"min": 0, "max": 254}
    )
    hass.states.async_set("switch.thermostat_dhw_charge", "off")
    hass.states.async_set("binary_sensor.boiler_tapwateractive", "off")
    hass.states.async_set("switch.boiler_heatingactivated", "off")
    hass.states.async_set("sensor.netz", "300", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.pv_leistung", "500", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.batterie_soc", "30", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.prognose_heute", "30", {"unit_of_measurement": "kWh"})
    hass.states.async_set(
        "sensor.prognose_naechste_stunde", "0.5", {"unit_of_measurement": "kWh"}
    )


@pytest.fixture
def pump(hass):
    """Simulierte Wärmepumpe, die Befehle übernimmt und protokolliert."""
    calls = []

    async def set_value(call):
        calls.append(("set", call.data["value"]))
        attrs = hass.states.get("number.boiler_dhw_seltempsingle").attributes
        hass.states.async_set(
            "number.boiler_dhw_seltempsingle", str(call.data["value"]), attrs
        )

    async def switch(call):
        calls.append((call.service, None))
        hass.states.async_set(
            "switch.thermostat_dhw_charge", call.service.removeprefix("turn_")
        )

    hass.services.async_register("number", "set_value", set_value)
    hass.services.async_register("switch", "turn_on", switch)
    hass.services.async_register("switch", "turn_off", switch)
    return calls


async def setup(hass, **options):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Warmwasser-Manager",
        data={**HEATPUMP, **PV, **FORECAST},
        options={**DEFAULT_OPTIONS, "dry_run": False, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def advance(hass, freezer, minutes=1):
    for _ in range(minutes):
        freezer.tick(timedelta(seconds=61))
        async_fire_time_changed(hass, dt_util.utcnow())
        await hass.async_block_till_done()


def status(hass):
    return hass.states.get(STATUS).state


def sunny(hass):
    hass.states.async_set("sensor.batterie_soc", "45", {"unit_of_measurement": "%"})
    hass.states.async_set("sensor.netz", "-2.5", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.pv_leistung", "4000", {"unit_of_measurement": "W"})
    hass.states.async_set(
        "sensor.prognose_naechste_stunde", "3500", {"unit_of_measurement": "Wh"}
    )


# --- Flows -------------------------------------------------------------------


async def test_config_flow_validates_and_creates_entry(hass) -> None:
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["step_id"] == "heatpump"

    hass.states.async_set("sensor.text", "abc")
    hass.states.async_set("sensor.leistung", "5", {"unit_of_measurement": "W"})
    for change, error in (
        ({"dhw_temp_entity": "sensor.gibt_es_nicht"}, "entity_not_found"),
        ({"dhw_temp_entity": "sensor.text"}, "not_numeric"),
        ({"dhw_temp_entity": "sensor.leistung"}, "wrong_unit"),
        ({"heating_entity": "sensor.text"}, "unknown_heating_state"),
    ):
        result = await flow.async_configure(result["flow_id"], {**HEATPUMP, **change})
        assert result["errors"] == {next(iter(change)): error}

    result = await flow.async_configure(result["flow_id"], HEATPUMP)
    assert result["step_id"] == "pv"
    result = await flow.async_configure(result["flow_id"], PV)
    assert result["step_id"] == "forecast"
    # Nachts nicht verfügbar: trotzdem erlaubt
    hass.states.async_set("sensor.prognose_naechste_stunde", "unavailable")
    result = await flow.async_configure(
        result["flow_id"], {**FORECAST, "dry_run": True}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**HEATPUMP, **PV, **FORECAST}
    assert result["options"] == DEFAULT_OPTIONS
    await hass.async_block_till_done()
    assert status(hass) == "Testbetrieb – Wartet auf 10:00"

    second = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert second["reason"] == "single_instance_allowed"


async def test_reconfigure_can_remove_optional_entity(hass, pump) -> None:
    entry = await setup(hass)
    flow = hass.config_entries.flow
    result = await entry.start_reconfigure_flow(hass)
    data = {k: v for k, v in HEATPUMP.items() if k != "dhw_active_entity"}
    result = await flow.async_configure(result["flow_id"], data)
    result = await flow.async_configure(result["flow_id"], PV)
    result = await flow.async_configure(result["flow_id"], FORECAST)
    assert result["reason"] == "reconfigure_successful"
    assert "dhw_active_entity" not in entry.data
    await hass.async_block_till_done()


async def test_options_flow(hass, pump) -> None:
    entry = await setup(hass)
    options = hass.config_entries.options
    result = await options.async_init(entry.entry_id)
    user_input = {
        "dry_run": False,
        **{
            n: {k: DEFAULT_OPTIONS[k] for k in fields} for n, fields in SECTIONS.items()
        },
    }
    user_input["temperatures"]["target_winter"] = 45
    result = await options.async_configure(result["flow_id"], user_input)
    assert result["errors"] == {"base": "target_too_low"}
    user_input["temperatures"]["target_winter"] = 52
    user_input["schedule"]["start_regular"] = "10:30:00"
    user_input["schedule"]["lock_days"] = ["sat", "sun"]
    result = await options.async_configure(result["flow_id"], user_input)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["lock_days"] == ["sat", "sun"]
    assert status(hass) == "Wartet auf 10:30"


def test_options_cover_all_defaults() -> None:
    fields = {key for section in SECTIONS.values() for key in section}
    assert fields | {"dry_run"} == set(DEFAULT_OPTIONS)
    assert validate_options(DEFAULT_OPTIONS) is None


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"target_summer_high": 50}, "high_below_low"),
        ({"target_tolerance": 5}, "tolerance_too_high"),
        ({"start_early": "11:00:00"}, "time_order"),
        ({"max_runtime": 30}, "runtime_order"),
        ({"preheat_target": 54}, "preheat_too_low"),
    ],
)
def test_option_errors(change, error) -> None:
    assert validate_options({**DEFAULT_OPTIONS, **change}) == error


# --- Steuerung ---------------------------------------------------------------


async def test_full_boost_cycle(hass, freezer, pump) -> None:
    await setup(hass)
    assert status(hass) == "Wartet auf 10:00"
    sunny(hass)
    freezer.move_to("2026-07-01T08:01:00+00:00")  # 10:01
    await advance(hass, freezer)
    assert pump == []  # Anti-Flatter-Zeit läuft
    assert status(hass) == "Wartet auf Boost oder 12:00"
    await advance(hass, freezer, 6)
    assert pump == [("set", 65.0), ("turn_on", None)]
    await advance(hass, freezer)
    assert status(hass) == "Boost 65 °C"
    assert hass.states.get("sensor.warmwasser_manager_active_target").state == "65.0"

    # Überschuss bricht ein: Bereitung läuft trotzdem durch
    hass.states.async_set("sensor.netz", "1000", {"unit_of_measurement": "W"})
    await advance(hass, freezer, 40)
    assert len(pump) == 2
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "64.6", {"unit_of_measurement": "°C"}
    )
    await advance(hass, freezer)
    assert pump[2:] == [("turn_off", None), ("set", 48.0)]
    assert hass.states.get(STATUS).attributes["heute_aufbereitet"] is True

    # Cooldown trotz erneuter Boost-Bedingungen
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "42", {"unit_of_measurement": "°C"}
    )
    sunny(hass)
    await advance(hass, freezer, 10)
    assert status(hass).startswith("Taktschutz bis")
    assert len(pump) == 4
    await advance(hass, freezer, 60)
    assert pump[4:] == [("set", 65.0), ("turn_on", None)]


async def test_dry_run_never_switches(hass, freezer, pump) -> None:
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "40", {"unit_of_measurement": "°C"}
    )
    hass.states.async_set("sensor.prognose_heute", "5", {"unit_of_measurement": "kWh"})
    await setup(hass, dry_run=True)
    await advance(hass, freezer, 5)
    assert pump == []
    assert status(hass) == (
        "Testbetrieb – würde starten: Heizt auf 55 °C (schwache Prognose)"
    )


async def test_session_survives_reload_and_unavailable_sensors(
    hass, freezer, pump, hass_storage
) -> None:
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "42", {"unit_of_measurement": "°C"}
    )
    entry = await setup(hass)
    assert pump == [("set", 50.0), ("turn_on", None)]
    await advance(hass, freezer)
    await hass.config_entries.async_unload(entry.entry_id)
    for entity in (*HEATPUMP.values(), "sensor.netz"):
        hass.states.async_set(entity, "unavailable")
    assert await hass.config_entries.async_setup(entry.entry_id)
    await advance(hass, freezer, 5)
    assert len(pump) == 2
    assert status(hass) == "Winter: heizt auf 50 °C"
    hass.states.async_set("switch.thermostat_dhw_charge", "on")
    hass.states.async_set("number.boiler_dhw_seltempsingle", "50")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "50", {"unit_of_measurement": "°C"}
    )
    await advance(hass, freezer)
    assert pump[2:] == [("turn_off", None), ("set", 48.0)]


async def test_heatpump_ends_charge_itself(hass, freezer, pump) -> None:
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "42", {"unit_of_measurement": "°C"}
    )
    await setup(hass)
    await advance(hass, freezer)
    hass.states.async_set("switch.thermostat_dhw_charge", "off")
    await advance(hass, freezer, 1)
    assert len(pump) == 2  # kurzer Aussetzer zählt noch nicht
    await advance(hass, freezer, 3)
    assert pump[2:] == [("set", 48.0)]
    attrs = hass.states.get(STATUS).attributes
    assert attrs["letzter_endgrund"] == "von_waermepumpe_beendet"


async def test_unconfirmed_start_is_repeated(hass, freezer) -> None:
    set_calls = async_mock_service(hass, "number", "set_value")
    on_calls = async_mock_service(hass, "switch", "turn_on")
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "42", {"unit_of_measurement": "°C"}
    )
    await setup(hass)
    assert status(hass) == "Winter: heizt auf 50 °C – wartet auf Bestätigung"
    await advance(hass, freezer, 9)
    assert len(on_calls) == 1
    await advance(hass, freezer, 2)
    assert len(on_calls) == len(set_calls) == 2


async def test_service_error_backs_off_and_retries(hass, freezer, pump) -> None:
    broken = True
    attempts = []

    async def turn_on(call):
        attempts.append(call)
        if broken:
            raise HomeAssistantError("Bus belegt")
        hass.states.async_set("switch.thermostat_dhw_charge", "on")

    hass.services.async_register("switch", "turn_on", turn_on)
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "42", {"unit_of_measurement": "°C"}
    )
    await setup(hass)
    assert pump == [("set", 50.0), ("set", 48.0)]  # Solltemperatur zurückgenommen
    assert status(hass).startswith("Fehler beim Schalten")
    await advance(hass, freezer, 3)
    assert len(attempts) == 1
    broken = False
    await advance(hass, freezer, 3)
    assert len(attempts) == 2
    assert hass.states.get(STATUS).attributes["letzter_fehler"] is None


async def test_target_is_limited_to_entity_maximum(hass, freezer, pump) -> None:
    hass.states.async_set("number.boiler_dhw_seltempsingle", "48", {"max": 60})
    hass.states.async_set("sensor.batterie_soc", "80", {"unit_of_measurement": "%"})
    freezer.move_to("2026-07-01T07:00:00+00:00")  # 09:00
    await setup(hass)
    await advance(hass, freezer)
    assert pump == [("set", 60.0), ("turn_on", None)]
    assert status(hass) == "Heizt auf 60 °C (PV-Speicher freiziehen)"


@pytest.mark.parametrize("dry_run", [True, False])
async def test_missing_switch_is_reported(hass, freezer, pump, dry_run) -> None:
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "42", {"unit_of_measurement": "°C"}
    )
    data = {**HEATPUMP, **PV, **FORECAST}
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={k: v for k, v in data.items() if k != "dhw_charge_entity"},
        options={"dry_run": dry_run},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await advance(hass, freezer)
    assert pump == []
    assert status(hass).startswith("Ladeschalter fehlt")


async def test_unconfirmed_charge_does_not_count_as_done(hass, freezer) -> None:
    async_mock_service(hass, "number", "set_value")
    async_mock_service(hass, "switch", "turn_on")
    async_mock_service(hass, "switch", "turn_off")
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "42", {"unit_of_measurement": "°C"}
    )
    await setup(hass, max_runtime=40)
    await advance(hass, freezer, 41)
    attrs = hass.states.get(STATUS).attributes
    assert attrs["letzter_endgrund"] == "maximale_laufzeit"
    assert attrs["heute_aufbereitet"] is False


@pytest.mark.parametrize("how", ["disable", "remove"])
async def test_disable_and_remove_release_heatpump(hass, freezer, pump, how) -> None:
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", "42", {"unit_of_measurement": "°C"}
    )
    entry = await setup(hass)
    if how == "disable":
        await hass.config_entries.async_set_disabled_by(
            entry.entry_id, ConfigEntryDisabler.USER
        )
        assert entry.state is ConfigEntryState.NOT_LOADED
    else:
        await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert pump[2:] == [("turn_off", None), ("set", 48.0)]


async def test_external_charge_counts_as_done_today(hass, freezer, pump) -> None:
    await setup(hass)
    hass.states.async_set("binary_sensor.boiler_tapwateractive", "on")
    await advance(hass, freezer)
    hass.states.async_set("binary_sensor.boiler_tapwateractive", "off")
    freezer.move_to("2026-07-01T10:05:00+00:00")  # 12:05
    await advance(hass, freezer)
    assert status(hass) == "Heute bereits aufbereitet"
    assert pump == []


async def test_runs_without_enabled_sensors(hass, freezer, pump) -> None:
    from homeassistant.helpers import entity_registry as er

    entry = await setup(hass)
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        registry.async_update_entity(
            entity.entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("sensor.batterie_soc", "80", {"unit_of_measurement": "%"})
    freezer.move_to("2026-07-01T07:00:00+00:00")
    await advance(hass, freezer)
    assert pump == [("set", 65.0), ("turn_on", None)]


# --- Zirkulation und Ladedauer -------------------------------------------------

CIRC = "select.thermostat_dhw_circmode"
CIRC_OPTIONS = {"options": ["off", "on", "auto", "own prog"]}


async def _circulation_setup(hass, pump, **options):
    async def select(call):
        pump.append(("circ", call.data["option"]))
        hass.states.async_set(CIRC, call.data["option"], CIRC_OPTIONS)

    async def set_number(call):
        name = "dauer" if "duration" in call.data["entity_id"] else "set"
        pump.append((name, call.data["value"]))

    hass.services.async_register("select", "select_option", select)
    hass.services.async_register("number", "set_value", set_number)
    hass.states.async_set(CIRC, "own prog", CIRC_OPTIONS)
    hass.states.async_set("number.thermostat_dhw_chargeduration", "60", {"max": 2880})
    hass.states.async_set("sensor.batterie_soc", "80", {"unit_of_measurement": "%"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            **HEATPUMP,
            **PV,
            **FORECAST,
            "circulation_entity": CIRC,
            "charge_duration_entity": "number.thermostat_dhw_chargeduration",
        },
        options={"dry_run": False, **options},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _temp(hass, value):
    hass.states.async_set(
        "sensor.boiler_dhw_curtemp", str(value), {"unit_of_measurement": "°C"}
    )


async def test_circulation_cycle(hass, freezer, pump) -> None:
    freezer.move_to("2026-07-01T07:00:00+00:00")
    entry = await _circulation_setup(hass, pump, max_runtime=170)
    assert pump == [("set", 65.0), ("dauer", 180.0), ("turn_on", None)]
    _temp(hass, 55)
    await advance(hass, freezer)
    assert len(pump) == 3
    _temp(hass, 55.5)
    await advance(hass, freezer)
    assert pump[3:] == [("circ", "on")]
    assert "(Zirkulation bis " in status(hass)

    # Bereitung endet vorher, Neuladen dazwischen: Zirkulation läuft zu Ende
    _temp(hass, 65)
    await advance(hass, freezer)
    assert ("turn_off", None) in pump
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await advance(hass, freezer, 25)
    assert ("circ", "own prog") not in pump
    await advance(hass, freezer, 5)
    assert pump[-1] == ("circ", "own prog")
    assert hass.states.get(STATUS).attributes["zirkulation_bis"] is None

    # Zweite Bereitung am selben Tag: keine weitere Zirkulation
    _temp(hass, 42)
    freezer.move_to("2026-07-01T12:00:00+00:00")
    await advance(hass, freezer)
    assert pump[-1] == ("turn_on", None)
    _temp(hass, 60)
    await advance(hass, freezer)
    assert pump[-1] == ("turn_on", None)


async def test_circulation_keeps_manual_change(hass, freezer, pump) -> None:
    freezer.move_to("2026-07-01T07:00:00+00:00")
    await _circulation_setup(hass, pump)
    _temp(hass, 56)
    await advance(hass, freezer)
    hass.states.async_set(CIRC, "off", CIRC_OPTIONS)
    await advance(hass, freezer, 31)
    assert ("circ", "own prog") not in pump


async def test_circulation_error_does_not_stop_heating(hass, freezer, pump) -> None:
    freezer.move_to("2026-07-01T07:00:00+00:00")
    await _circulation_setup(hass, pump)

    async def fail(call):
        raise HomeAssistantError("Bus belegt")

    hass.services.async_register("select", "select_option", fail)
    _temp(hass, 56)
    await advance(hass, freezer)
    attrs = hass.states.get(STATUS).attributes
    assert attrs["letzter_fehler"] == "Zirkulation: Bus belegt"
    assert attrs["bereitung_aktiv"] is True
    _temp(hass, 65)
    await advance(hass, freezer)
    assert ("turn_off", None) in pump


@pytest.mark.parametrize("how", ["disable", "remove"])
async def test_disable_and_remove_restore_circulation(hass, freezer, pump, how) -> None:
    freezer.move_to("2026-07-01T07:00:00+00:00")
    entry = await _circulation_setup(hass, pump)
    _temp(hass, 56)
    await advance(hass, freezer)
    if how == "disable":
        await hass.config_entries.async_set_disabled_by(
            entry.entry_id, ConfigEntryDisabler.USER
        )
    else:
        await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert ("circ", "own prog") in pump
    assert ("turn_off", None) in pump


async def test_config_flow_rejects_select_without_on(hass) -> None:
    hass.states.async_set("select.falsch", "a", {"options": ["a", "b"]})
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await flow.async_configure(
        result["flow_id"], {**HEATPUMP, "circulation_entity": "select.falsch"}
    )
    assert result["errors"] == {"circulation_entity": "no_on_option"}


async def test_preheat_runs_past_midnight(hass, freezer, pump) -> None:
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    _temp(hass, 44)
    freezer.move_to("2026-07-03T19:55:00+00:00")  # Freitag 21:55
    await setup(hass)
    assert pump == []
    freezer.move_to("2026-07-03T20:00:00+00:00")
    await advance(hass, freezer)
    assert pump == [("set", 55.0), ("turn_on", None)]
    freezer.move_to("2026-07-03T22:30:00+00:00")  # Samstag 00:30
    await advance(hass, freezer)
    assert len(pump) == 2
    _temp(hass, 55)
    await advance(hass, freezer)
    assert pump[2:] == [("turn_off", None), ("set", 48.0)]
    await advance(hass, freezer)
    assert status(hass) == "Sperre Samstag"


# --- Überschuss aus Erzeugung und Verbrauch --------------------------------------


@pytest.mark.parametrize(
    ("load", "unit", "expected"),
    [
        ("600", "W", 3400),
        ("-600", "W", 3400),  # Fronius: Verbrauch negativ
        ("0.6", "kW", 3400),
        ("5000", "W", -1000),
        ("unavailable", "W", None),
    ],
)
async def test_surplus_from_consumption(hass, pump, load, unit, expected) -> None:
    hass.states.async_set("sensor.pv_leistung", "4", {"unit_of_measurement": "kW"})
    hass.states.async_set("sensor.verbrauch", load, {"unit_of_measurement": unit})
    entry = MockConfigEntry(
        domain=DOMAIN,
        # Die Einspeisung ist ebenfalls gewählt; der Verbrauch hat Vorrang.
        data={**HEATPUMP, **PV, **FORECAST, "consumption_entity": "sensor.verbrauch"},
        options={"dry_run": False},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(STATUS).attributes["pv_ueberschuss_w"] == expected


async def test_config_flow_needs_one_surplus_source(hass) -> None:
    hass.states.async_set("sensor.verbrauch", "600", {"unit_of_measurement": "W"})
    flow = hass.config_entries.flow
    result = await flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await flow.async_configure(result["flow_id"], HEATPUMP)
    data = {k: v for k, v in PV.items() if k != "surplus_entity"}
    result = await flow.async_configure(result["flow_id"], data)
    assert result["errors"] == {"base": "surplus_source_missing"}
    result = await flow.async_configure(
        result["flow_id"], {**data, "consumption_entity": "sensor.verbrauch"}
    )
    assert result["step_id"] == "forecast"


# --- Karte ---------------------------------------------------------------------


async def test_card_is_served(hass, pump, hass_client_no_auth) -> None:
    await setup(hass)
    urls = hass.data[DATA_EXTRA_MODULE_URL].urls
    url = next(u for u in urls if "warmwasser-manager-card.js?v=" in u)
    client = await hass_client_no_auth()
    response = await client.get(url)
    assert response.status == 200
    assert "warmwasser-manager-card" in await response.text()


async def test_card_attributes(hass, freezer, pump) -> None:
    await setup(hass)
    sunny(hass)
    await advance(hass, freezer)
    attrs = hass.states.get(STATUS).attributes
    plan = attrs["logikplan"]
    boost = next(b for b in plan["zweige"] if b["name"] == "Boost")
    checks = {c["text"]: c["erfuellt"] for c in boost["bedingungen"]}
    assert checks["PV-Überschuss ab 1,5 kW"] is True
    assert checks["Ab 10:00 Uhr"] is False
    assert boost["erfuellt"] is False
    assert all(c["erfuellt"] for c in plan["freigaben"])
    assert (attrs["minimum"], attrs["boost_ziel"]) == (43, 65)


# --- Von Hand ------------------------------------------------------------------


async def _call(hass, service, **data):
    await hass.services.async_call(DOMAIN, service, data, blocking=True)
    await hass.async_block_till_done()


async def test_manual_start_and_stop(hass, freezer, pump) -> None:
    freezer.move_to("2026-07-04T08:00:00+00:00")  # Samstag: Sperrtag
    await setup(hass)
    assert status(hass) == "Sperre Samstag"
    await _call(hass, "start_hot_water", temperature=60)
    assert pump == [("set", 60.0), ("turn_on", None)]
    await advance(hass, freezer, 45)
    assert status(hass) == "Von Hand: heizt auf 60 °C"
    await _call(hass, "stop_hot_water")
    assert pump[2:] == [("turn_off", None), ("set", 48.0)]
    attrs = hass.states.get(STATUS).attributes
    assert attrs["letzter_endgrund"] == "von_hand_beendet"
    assert attrs["bereitung_aktiv"] is False
    with pytest.raises(ServiceValidationError):
        await _call(hass, "stop_hot_water")


async def test_manual_start_takes_over_running_charge(hass, freezer, pump) -> None:
    hass.states.async_set("switch.boiler_heatingactivated", "on")
    _temp(hass, 42)
    await setup(hass)
    await _call(hass, "start_hot_water", temperature=60)
    _temp(hass, 60)
    await advance(hass, freezer)
    # Die ursprüngliche Solltemperatur kommt zurück, nicht das Winterziel.
    assert pump[-2:] == [("turn_off", None), ("set", 48.0)]


@pytest.mark.parametrize(
    ("options", "temperature", "key"),
    [
        ({"dry_run": True}, 60, "dry_run"),
        ({}, 50, "already_warm"),
        ({}, 66, "target_too_high"),
    ],
)
async def test_manual_start_is_refused(hass, pump, options, temperature, key) -> None:
    hass.states.async_set("number.boiler_dhw_seltempsingle", "48", {"max": 65})
    await setup(hass, **options)
    with pytest.raises(ServiceValidationError) as error:
        await _call(hass, "start_hot_water", temperature=temperature)
    assert error.value.translation_key == key
    assert pump == []


async def test_manual_circulation(hass, freezer, pump) -> None:
    await _circulation_setup(hass, pump)
    attrs = hass.states.get(STATUS).attributes
    assert attrs["zirkulation_verfuegbar"] is True
    await _call(hass, "start_circulation", duration=10)
    await advance(hass, freezer, 5)
    await _call(hass, "start_circulation", duration=10)  # Zeit beginnt neu
    await advance(hass, freezer, 7)
    assert ("circ", "own prog") not in pump
    await advance(hass, freezer, 4)
    assert pump[-1] == ("circ", "own prog")

    await _call(hass, "start_circulation")
    assert "Zirkulation bis" in status(hass)
    await _call(hass, "stop_circulation")
    assert pump[-1] == ("circ", "own prog")

    # Von Hand zählt nicht als tägliche Spülung der Automatik.
    pump.clear()
    await _call(hass, "start_hot_water", temperature=60)
    _temp(hass, 56)
    await advance(hass, freezer)
    assert ("circ", "on") in pump


async def test_circulation_button_needs_entity(hass, pump) -> None:
    await setup(hass)
    assert hass.states.get(STATUS).attributes["zirkulation_verfuegbar"] is False
    with pytest.raises(ServiceValidationError):
        await _call(hass, "start_circulation")


async def test_stored_circulation_from_older_version(hass, freezer, pump) -> None:
    raw = {
        "circulation": {
            "started": "2026-07-01T05:50:00+00:00",
            "original_option": "own prog",
        }
    }
    state = PersistentState.from_dict(raw)
    assert state.circulation.until.isoformat() == "2026-07-01T06:20:00+00:00"
    assert PersistentState.from_dict(state.as_dict()) == state


# --- Nachrangiger Verbraucher (Wallbox) --------------------------------------------


@pytest.mark.parametrize(
    ("wallbox", "lock", "source", "expected"),
    [
        ("3000", "off", "consumption_entity", 3300),  # 4000 - (3700 - 3000)
        ("3", "off", "consumption_entity", 3300),  # kW
        ("3000", "on", "consumption_entity", 300),  # Auto hat Vorrang
        ("3000", "unavailable", "consumption_entity", 3300),
        ("unavailable", "off", "consumption_entity", 300),
        ("5000", "off", "consumption_entity", 4000),  # Zähler nicht zeitgleich
        ("3000", "off", "surplus_entity", 3300),  # Einspeisung 300 + 3000
    ],
)
async def test_deducted_consumer(hass, pump, wallbox, lock, source, expected) -> None:
    unit = "kW" if wallbox == "3" else "W"
    hass.states.async_set("sensor.pv_leistung", "4000", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.verbrauch", "3700", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.netz", "-300", {"unit_of_measurement": "W"})
    hass.states.async_set("sensor.wallbox", wallbox, {"unit_of_measurement": unit})
    hass.states.async_set("input_boolean.auto", lock)
    data = {
        **HEATPUMP,
        **PV,
        **FORECAST,
        "deduct_entity": "sensor.wallbox",
        "deduct_lock_entity": "input_boolean.auto",
    }
    if source == "consumption_entity":
        data["consumption_entity"] = "sensor.verbrauch"
    entry = MockConfigEntry(domain=DOMAIN, data=data, options={"dry_run": False})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    attrs = hass.states.get(STATUS).attributes
    assert attrs["pv_ueberschuss_w"] == expected
    assert attrs["abzug_gesperrt"] is (lock == "on")


async def test_lock_changes_deduction(hass, pump) -> None:
    hass.states.async_set("sensor.wallbox", "3000", {"unit_of_measurement": "W"})
    hass.states.async_set("input_boolean.auto", "off")
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            **HEATPUMP,
            **PV,
            **FORECAST,
            "deduct_entity": "sensor.wallbox",
            "deduct_lock_entity": "input_boolean.auto",
        },
        options={"dry_run": False},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set("input_boolean.auto", "on")
    await hass.async_block_till_done()
    await entry.runtime_data.async_refresh()
    assert hass.states.get(STATUS).attributes["abzug_gesperrt"] is True
