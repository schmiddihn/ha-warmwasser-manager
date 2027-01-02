"""Entscheidungslogik ohne Home Assistant."""

from dataclasses import replace
from datetime import datetime, timedelta
import random
from zoneinfo import ZoneInfo

import pytest

from custom_components.warmwasser_manager.logic import (
    Action,
    Measurements,
    Mode,
    Reason,
    Runtime,
    Session,
    Settings,
    boost_ok,
    branches,
    decide,
    releases,
    surplus_ok,
)

TZ = ZoneInfo("Europe/Berlin")
S = Settings.from_options({})
SUMMER = Measurements(
    temperature=50, mode=Mode.SUMMER, surplus=0, pv_power=0,
    battery_soc=30, forecast_today=30, forecast_next_hour=1,
)  # fmt: skip
WINTER = replace(SUMMER, mode=Mode.WINTER)
# „Stabil“ setzt voraus, dass die Messwerte den Überschuss auch hergeben.
SUN = {"surplus": 3000, "pv_power": 4000, "forecast_next_hour": 3, "battery_soc": 45}


def at(clock: str, day: int = 1) -> datetime:
    """1. Juli 2026 = Mittwoch, 4. Juli = Samstag."""
    hour, minute = clock.split(":")
    return datetime(2026, 7, day, int(hour), int(minute), tzinfo=TZ)


def session(start: datetime, target=55.0, mode=Mode.SUMMER, reason=Reason.FALLBACK):
    return Session(start, target, reason, mode, 48.0, start, True)


@pytest.mark.parametrize(
    ("clock", "changes", "runtime", "expected"),
    [
        # Unter 43 °C, schwache Prognose: direkt, 55 °C
        ("06:00", {"temperature": 42.9, "forecast_today": 14.9}, {}, (55, Reason.COLD_POOR_FORECAST)),
        # Unter 43 °C, gute Prognose: warten ...
        ("10:30", {"temperature": 42.9, "forecast_today": 15}, {}, (None, Reason.WAIT_SURPLUS)),
        ("06:00", {"temperature": 42.9}, {}, (None, Reason.WAIT_START_TIME)),
        # ... bis Überschuss da ist ...
        ("10:30", {"temperature": 42.9}, {"surplus_stable": True}, (65, Reason.COLD_SURPLUS)),
        # ... oder es 12:00 ist
        ("11:59", {"temperature": 42.9}, {}, (None, Reason.WAIT_SURPLUS)),
        ("12:00", {"temperature": 42.9}, {}, (65, Reason.FALLBACK)),
        ("12:00", {"temperature": 42.9}, {"prepared_today": True}, (65, Reason.FALLBACK)),
        # Abends kein 65-°C-Puffer mehr aus dem Netz
        ("20:00", {"temperature": 42.9}, {}, (55, Reason.FALLBACK)),
        # Genau 43 °C ist nicht "unter 43 °C"
        ("06:00", {"temperature": 43, "forecast_today": 5}, {}, (None, Reason.WAIT_START_TIME)),
        # Fallback ohne bisherige Aufbereitung
        ("12:00", {}, {}, (65, Reason.FALLBACK)),
        ("12:00", {"forecast_today": 10}, {}, (55, Reason.FALLBACK)),
        ("12:00", {}, {"prepared_today": True}, (None, Reason.DONE_TODAY)),
        ("18:00", {}, {}, (None, Reason.WARM_ENOUGH)),
        # Speicher ist schon warm: Fallback startet nicht
        ("12:00", {"temperature": 51, "forecast_today": 10}, {}, (None, Reason.WARM_ENOUGH)),
        # PV-Speicher > 50 %: ab 09:00, bei genau 50 % nicht
        ("08:59", {"battery_soc": 80}, {}, (None, Reason.WAIT_START_TIME)),
        ("09:00", {"battery_soc": 80}, {}, (65, Reason.BATTERY_DRAIN)),
        ("09:00", {"battery_soc": 50}, {}, (None, Reason.WAIT_START_TIME)),
        ("09:30", {"battery_soc": 80, "forecast_today": 10}, {}, (None, Reason.WAIT_FALLBACK)),
        ("09:30", {"battery_soc": 80}, {"prepared_today": True}, (None, Reason.DONE_TODAY)),
        # Boost
        ("09:30", {}, {"boost_stable": True}, (None, Reason.WAIT_START_TIME)),
        ("10:00", {}, {"boost_stable": True}, (65, Reason.BOOST)),
        ("14:00", {}, {"boost_stable": True, "prepared_today": True}, (65, Reason.BOOST)),
        ("14:00", {"temperature": 61}, {"boost_stable": True}, (None, Reason.WARM_ENOUGH)),
        # Prognose fehlt: nicht sofort starten, Fallback auf 55 °C
        ("06:00", {"temperature": 40, "forecast_today": None}, {}, (None, Reason.WAIT_START_TIME)),
        ("12:00", {"temperature": 40, "forecast_today": None}, {}, (55, Reason.FALLBACK)),
        # Fehlende Pflichtwerte
        ("12:00", {"temperature": None}, {}, (None, Reason.NO_TEMPERATURE)),
        ("12:00", {"mode": None}, {}, (None, Reason.NO_MODE)),
    ],
)  # fmt: skip
def test_summer(clock, changes, runtime, expected) -> None:
    sun = SUN if {"boost_stable", "surplus_stable"} & runtime.keys() else {}
    m = replace(SUMMER, **{**sun, **changes})
    result = decide(at(clock), m, S, Runtime(**runtime))
    target, reason = expected
    assert result.reason is reason
    assert result.action is (Action.START if target else Action.NONE)
    assert result.target == target


@pytest.mark.parametrize(("temp", "start"), [(42.9, True), (43, False), (55, False)])
@pytest.mark.parametrize("clock", ["03:00", "13:00"])
def test_winter(temp, start, clock) -> None:
    result = decide(at(clock), replace(WINTER, temperature=temp), S, Runtime())
    assert (result.action is Action.START) is start
    if start:
        assert result.target == 50


def test_lock_day_blocks_everything() -> None:
    for m in (replace(SUMMER, temperature=30), replace(WINTER, temperature=30)):
        result = decide(at("12:00", day=4), m, S, Runtime(boost_stable=True))
        assert (result.action, result.text) == (Action.NONE, "Sperre Samstag")


def test_texts() -> None:
    assert decide(at("08:00"), SUMMER, S, Runtime()).text == "Wartet auf 10:00"
    sunny = replace(SUMMER, **SUN)
    boost = decide(at("10:00"), sunny, S, Runtime(boost_stable=True))
    assert boost.text == "Boost 65 °C"


def test_cooldown() -> None:
    m = replace(WINTER, temperature=40)
    rt = Runtime(last_end=at("12:00").astimezone(ZoneInfo("UTC")))
    blocked = decide(at("12:59"), m, S, rt)
    assert (blocked.reason, blocked.text) == (Reason.COOLDOWN, "Taktschutz bis 13:00")
    assert decide(at("13:00"), m, S, rt).action is Action.START


def test_cold_start_can_respect_start_time() -> None:
    s = replace(S, cold_start_immediate=False)
    m = replace(SUMMER, temperature=40, forecast_today=5)
    assert decide(at("06:00"), m, s, Runtime()).action is Action.NONE
    assert decide(at("10:00"), m, s, Runtime()).action is Action.START


def test_boost_conditions() -> None:
    m = replace(
        SUMMER, surplus=1500, pv_power=2000, forecast_next_hour=2, battery_soc=40
    )
    assert boost_ok(m, S)
    for change in (
        {"surplus": 1499}, {"pv_power": 1999}, {"forecast_next_hour": 1.9},
        {"battery_soc": 39}, {"battery_soc": None},
        {"surplus": None}, {"pv_power": None}, {"forecast_next_hour": None},
    ):  # fmt: skip
        assert not boost_ok(replace(m, **change), S)
    empty = replace(m, battery_soc=5)
    assert surplus_ok(empty, S)  # notwendiges Heizen bleibt möglich
    assert boost_ok(empty, replace(S, boost_min_soc=0))
    poor = replace(m, forecast_today=5)
    assert boost_ok(poor, S)
    assert not boost_ok(poor, replace(S, boost_on_poor_day=False))


@pytest.mark.parametrize(
    ("minutes", "temp", "mode", "released", "action", "reason"),
    [
        (5, 54.4, Mode.SUMMER, False, Action.NONE, Reason.FALLBACK),
        (5, 54.5, Mode.SUMMER, False, Action.STOP, Reason.TARGET_REACHED),
        (5, 50, Mode.SUMMER, True, Action.STOP, Reason.RELEASED),
        (240, 50, Mode.SUMMER, False, Action.STOP, Reason.MAX_RUNTIME),
        (240, None, Mode.SUMMER, False, Action.STOP, Reason.MAX_RUNTIME),
        (29, 50, Mode.WINTER, False, Action.NONE, Reason.FALLBACK),
        (30, 50, Mode.WINTER, False, Action.STOP, Reason.MODE_CHANGED),
        (30, 42, Mode.WINTER, False, Action.NONE, Reason.FALLBACK),
    ],
)
def test_running(minutes, temp, mode, released, action, reason) -> None:
    start = at("12:00")
    rt = Runtime(session=session(start), released=released)
    m = replace(SUMMER, temperature=temp, mode=mode)
    result = decide(start + timedelta(minutes=minutes), m, S, rt)
    assert (result.action, result.reason) == (action, reason)


def test_lock_day_ends_running_session_after_min_runtime() -> None:
    start = at("23:45", day=3)
    rt = Runtime(session=session(start))
    assert decide(at("00:05", day=4), SUMMER, S, rt).action is Action.NONE
    assert decide(at("00:15", day=4), SUMMER, S, rt).reason is Reason.LOCK_DAY


def test_running_session_is_raised_to_boost_once() -> None:
    start = at("12:00")
    running = session(start)
    rt = Runtime(session=running, boost_stable=True)
    result = decide(at("12:10"), SUMMER, S, rt)
    assert (result.action, result.target) == (Action.RAISE_TARGET, 65)
    running.target = 65
    assert decide(at("12:11"), SUMMER, S, rt).action is Action.NONE


@pytest.mark.parametrize("base", [SUMMER, WINTER])
@pytest.mark.parametrize(
    ("clock", "day", "temp", "prepared", "start"),
    [
        ("22:00", 3, 49.9, False, True),  # Freitag
        ("23:59", 3, 44, False, True),
        ("22:00", 3, 40, False, True),  # auch unter 43 °C auf 55 °C
        ("21:59", 3, 49.9, False, False),
        ("22:00", 3, 50, False, False),
        ("22:00", 3, 49.9, True, False),
        ("22:00", 2, 49.9, False, False),  # Donnerstag
        ("22:00", 4, 49.9, False, False),  # Sperrtag selbst
    ],
)
def test_preheat_before_lock_day(base, clock, day, temp, prepared, start) -> None:
    m = replace(base, temperature=temp)
    result = decide(at(clock, day), m, S, Runtime(prepared_today=prepared))
    assert (result.reason is Reason.PREHEAT) is start
    if start:
        assert (result.action, result.target) == (Action.START, 55)
    off = decide(at(clock, day), m, replace(S, preheat=False), Runtime())
    assert off.reason is not Reason.PREHEAT


def test_preheat_sunday_to_monday_wraps() -> None:
    s = replace(S, lock_days=frozenset({0}))
    result = decide(at("22:00", day=5), replace(WINTER, temperature=45), s, Runtime())
    assert result.reason is Reason.PREHEAT


def test_preheat_may_finish_on_lock_day() -> None:
    start = at("23:50", day=3)
    rt = Runtime(session=session(start, reason=Reason.PREHEAT))
    m = replace(WINTER, temperature=50)
    rt.session.mode = Mode.WINTER
    assert decide(at("01:00", day=4), m, S, rt).action is Action.NONE
    done = decide(at("01:10", day=4), replace(m, temperature=54.5), S, rt)
    assert done.reason is Reason.TARGET_REACHED


# --- Logikplan -----------------------------------------------------------------


def test_plan_matches_decision() -> None:
    """Gestartet wird genau dann, wenn ein Zweig und alle Freigaben erfüllt sind."""
    rnd = random.Random(7)
    starts = 0
    for _ in range(20000):
        now = at(f"{rnd.randint(0, 23)}:{rnd.choice([0, 30])}", rnd.randint(1, 7))
        m = Measurements(
            temperature=rnd.choice([None, 40, 46, 55, 62]),
            mode=rnd.choice([Mode.SUMMER, Mode.WINTER]),
            surplus=rnd.choice([None, 0, 3000]),
            pv_power=rnd.choice([0, 4000]),
            battery_soc=rnd.choice([None, 20, 45, 90]),
            forecast_today=rnd.choice([None, 5, 30]),
            forecast_next_hour=rnd.choice([None, 0, 3]),
        )
        rt = Runtime(
            last_end=rnd.choice([None, now - timedelta(minutes=10)]),
            prepared_today=rnd.random() < 0.5,
            surplus_stable=True,
            boost_stable=True,
        )
        first = next((b for b in branches(now, m, S, rt) if b.ok), None)
        expected = first is not None and all(c.ok for c in releases(now, S, rt))
        result = decide(now, m, S, rt)
        assert (result.action is Action.START) is expected
        if expected:
            starts += 1
            assert (result.reason, result.target) == (first.reason, first.target)
    assert starts > 1000


def test_plan_explains_missing_condition() -> None:
    m = replace(SUMMER, **{**SUN, "battery_soc": 34})
    boost = next(b for b in branches(at("10:30"), m, S, Runtime()) if b.name == "Boost")
    missing = [(c.text, c.value) for c in boost.conditions if not c.ok]
    assert missing == [("PV-Speicher ab 40 %", "34 %"), ("Stabil seit 5 min", "")]


# --- Von Hand ------------------------------------------------------------------


def test_manual_session_ignores_lock_day_mode_and_boost() -> None:
    start = at("10:00", day=4)  # Samstag
    running = session(start, target=58, reason=Reason.MANUAL)
    rt = Runtime(session=running, boost_stable=True)
    for m in (replace(SUMMER, **SUN), replace(WINTER, **SUN)):
        result = decide(at("11:00", day=4), m, S, rt)
        assert (result.action, result.target) == (Action.NONE, 58)
        assert result.text == "Von Hand: heizt auf 58 °C"
    done = decide(at("11:00", day=4), replace(SUMMER, temperature=57.5), S, rt)
    assert done.reason is Reason.TARGET_REACHED
