"""Entscheidungslogik – bewusst ohne Home-Assistant-Abhängigkeiten.

`decide()` ist eine reine Funktion: Messwerte + Parameter + Laufzeitzustand
ergeben genau eine Entscheidung. Alles Zustandsbehaftete (Schalten, Speichern)
liegt im Koordinator.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from enum import StrEnum
from typing import Any, Self

from .const import (
    CONF_BATTERY_DRAIN,
    CONF_BOOST_MIN_SOC,
    CONF_BOOST_ON_POOR_DAY,
    CONF_CIRCULATION_RUNTIME,
    CONF_CIRCULATION_TEMP,
    CONF_COLD_START_IMMEDIATE,
    CONF_COOLDOWN,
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

WEEKDAY_NAMES = [
    "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag",
]  # fmt: skip


class Mode(StrEnum):
    """Betriebsmodus, abgeleitet aus dem Heizungsstatus."""

    WINTER = "winter"
    SUMMER = "sommer"


class Action(StrEnum):
    """Was der Koordinator tun soll."""

    NONE = "none"
    START = "start"
    RAISE_TARGET = "raise_target"
    STOP = "stop"


class Reason(StrEnum):
    """Maschinenlesbarer Grund (Attribut `code` des Statussensors)."""

    # Start
    WINTER_COLD = "winter_unter_minimum"
    BOOST = "pv_boost"
    COLD_POOR_FORECAST = "unter_minimum_schwache_prognose"
    COLD_SURPLUS = "unter_minimum_pv_ueberschuss"
    BATTERY_DRAIN = "pv_speicher_freiziehen"
    FALLBACK = "fallback"
    PREHEAT = "vorheizen_vor_sperrtag"
    # Warten / Sperren
    LOCK_DAY = "sperrtag"
    COOLDOWN = "taktschutz"
    WAIT_START_TIME = "wartet_auf_startzeit"
    WAIT_SURPLUS = "wartet_auf_pv_ueberschuss"
    WAIT_FALLBACK = "wartet_auf_boost_oder_fallback"
    DONE_TODAY = "heute_bereits_aufbereitet"
    WARM_ENOUGH = "warm_genug"
    NO_TEMPERATURE = "temperatur_fehlt"
    NO_MODE = "heizungsstatus_fehlt"
    # Ende
    TARGET_REACHED = "ziel_erreicht"
    MAX_RUNTIME = "maximale_laufzeit"
    RELEASED = "von_waermepumpe_beendet"
    MODE_CHANGED = "betriebsmodus_gewechselt"
    DISABLED = "steuerung_abgeschaltet"


@dataclass(frozen=True, slots=True)
class Settings:
    """Typisierte Sicht auf die Optionen."""

    min_temp: float
    target_winter: float
    target_low: float
    target_high: float
    hysteresis: float
    tolerance: float
    lock_days: frozenset[int]
    start_regular: time
    start_early: time
    fallback_start: time
    fallback_end: time
    cold_start_immediate: bool
    forecast_threshold: float
    next_hour_threshold: float
    surplus_threshold: float
    pv_power_threshold: float
    soc_threshold: float
    boost_min_soc: float
    battery_drain: bool
    boost_on_poor_day: bool
    min_runtime: timedelta
    max_runtime: timedelta
    cooldown: timedelta
    stable_time: timedelta
    circulation_temp: float
    circulation_runtime: timedelta
    preheat: bool
    preheat_start: time
    preheat_below: float
    preheat_target: float

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> Self:
        """Optionen mit Standardwerten auffüllen und umwandeln."""
        opt = {**DEFAULT_OPTIONS, **options}
        return cls(
            min_temp=float(opt[CONF_MIN_TEMP]),
            target_winter=float(opt[CONF_TARGET_WINTER]),
            target_low=float(opt[CONF_TARGET_SUMMER_LOW]),
            target_high=float(opt[CONF_TARGET_SUMMER_HIGH]),
            hysteresis=float(opt[CONF_HYSTERESIS]),
            tolerance=float(opt[CONF_TARGET_TOLERANCE]),
            lock_days=frozenset(WEEKDAYS.index(d) for d in opt[CONF_LOCK_DAYS]),
            start_regular=time.fromisoformat(opt[CONF_START_REGULAR]),
            start_early=time.fromisoformat(opt[CONF_START_EARLY]),
            fallback_start=time.fromisoformat(opt[CONF_FALLBACK_START]),
            fallback_end=time.fromisoformat(opt[CONF_FALLBACK_END]),
            cold_start_immediate=bool(opt[CONF_COLD_START_IMMEDIATE]),
            forecast_threshold=float(opt[CONF_FORECAST_THRESHOLD]),
            next_hour_threshold=float(opt[CONF_NEXT_HOUR_THRESHOLD]),
            surplus_threshold=float(opt[CONF_SURPLUS_THRESHOLD]),
            pv_power_threshold=float(opt[CONF_PV_POWER_THRESHOLD]),
            soc_threshold=float(opt[CONF_SOC_THRESHOLD]),
            boost_min_soc=float(opt[CONF_BOOST_MIN_SOC]),
            battery_drain=bool(opt[CONF_BATTERY_DRAIN]),
            boost_on_poor_day=bool(opt[CONF_BOOST_ON_POOR_DAY]),
            min_runtime=timedelta(minutes=float(opt[CONF_MIN_RUNTIME])),
            max_runtime=timedelta(minutes=float(opt[CONF_MAX_RUNTIME])),
            cooldown=timedelta(minutes=float(opt[CONF_COOLDOWN])),
            stable_time=timedelta(minutes=float(opt[CONF_STABLE_TIME])),
            circulation_temp=float(opt[CONF_CIRCULATION_TEMP]),
            circulation_runtime=timedelta(minutes=float(opt[CONF_CIRCULATION_RUNTIME])),
            preheat=bool(opt[CONF_PREHEAT]),
            preheat_start=time.fromisoformat(opt[CONF_PREHEAT_START]),
            preheat_below=float(opt[CONF_PREHEAT_BELOW]),
            preheat_target=float(opt[CONF_PREHEAT_TARGET]),
        )


@dataclass(frozen=True, slots=True)
class Measurements:
    """Aktuelle Messwerte in Basiseinheiten; None = nicht verfügbar."""

    temperature: float | None  # °C
    mode: Mode | None
    surplus: float | None  # W, positiv = Überschuss
    pv_power: float | None  # W
    battery_soc: float | None  # %
    forecast_today: float | None  # kWh
    forecast_next_hour: float | None  # kWh


@dataclass(slots=True)
class Session:
    """Eine von uns gestartete, laufende Warmwasserbereitung."""

    started: datetime
    target: float
    reason: Reason
    mode: Mode
    original_setpoint: float
    last_command: datetime
    confirmed: bool = False  # Ladeschalter wurde einmal als "an" gesehen
    end_reason: Reason | None = None  # gesetzt, solange das Beenden aussteht


@dataclass(slots=True)
class Circulation:
    """Von uns eingeschaltete Zirkulationspumpe."""

    started: datetime
    original_option: str


@dataclass(frozen=True, slots=True)
class Runtime:
    """Laufzeitzustand, den der Koordinator führt."""

    session: Session | None = None
    released: bool = False  # Wärmepumpe hat die Ladung selbst beendet
    last_end: datetime | None = None
    prepared_today: bool = False
    surplus_stable: bool = False  # Überschuss liegt lange genug an
    boost_stable: bool = False  # Überschuss + nächste Stunde lange genug gut


@dataclass(frozen=True, slots=True)
class Decision:
    """Ergebnis der Logik."""

    action: Action
    reason: Reason
    text: str
    target: float | None = None


@dataclass(frozen=True, slots=True)
class Check:
    """Eine Bedingung mit Messwert und Schwelle."""

    name: str
    value: float | None
    threshold: float
    unit: str

    @property
    def ok(self) -> bool:
        """Schwelle erreicht? Ein fehlender Messwert gilt als nicht erfüllt."""
        return self.value is not None and self.value >= self.threshold


def surplus_checks(m: Measurements, s: Settings) -> list[Check]:
    """Bedingungen für „aktuell genügend PV-Überschuss“."""
    return [
        Check("PV-Überschuss", m.surplus, s.surplus_threshold, "W"),
        Check("PV-Erzeugung", m.pv_power, s.pv_power_threshold, "W"),
    ]


def boost_checks(m: Measurements, s: Settings) -> list[Check]:
    """Bedingungen für den Boost."""
    checks = surplus_checks(m, s)
    checks.append(
        Check("Nächste Stunde", m.forecast_next_hour, s.next_hour_threshold, "kWh")
    )
    if s.boost_min_soc > 0:
        checks.append(Check("PV-Speicher", m.battery_soc, s.boost_min_soc, "%"))
    if not s.boost_on_poor_day:
        checks.append(
            Check("Tagesprognose", m.forecast_today, s.forecast_threshold, "kWh")
        )
    return checks


def surplus_ok(m: Measurements, s: Settings) -> bool:
    """Aktuell genügend PV-Überschuss und PV-Erzeugung?"""
    return all(check.ok for check in surplus_checks(m, s))


def boost_ok(m: Measurements, s: Settings) -> bool:
    """Alle Bedingungen für den Boost erfüllt?"""
    return all(check.ok for check in boost_checks(m, s))


def earliest_start(m: Measurements, s: Settings) -> time:
    """Startzeit im Sommer; bei gut gefülltem PV-Speicher vorgezogen."""
    if m.battery_soc is not None and m.battery_soc > s.soc_threshold:
        return min(s.start_early, s.start_regular)
    return s.start_regular


def decide(now: datetime, m: Measurements, s: Settings, rt: Runtime) -> Decision:
    """Nächste Aktion bestimmen. `now` ist die lokale Zeit (mit Zeitzone)."""
    if rt.session is not None:
        return _decide_running(now, m, s, rt, rt.session)

    if now.weekday() in s.lock_days:
        return _wait(Reason.LOCK_DAY, f"Sperre {WEEKDAY_NAMES[now.weekday()]}")
    if m.temperature is None:
        return _wait(Reason.NO_TEMPERATURE, "Warmwassertemperatur nicht verfügbar")
    if m.mode is None:
        return _wait(Reason.NO_MODE, "Heizungsstatus nicht verfügbar")

    if _preheat_due(now, m.temperature, s, rt):
        wanted = _start(Reason.PREHEAT, s.preheat_target)
    elif m.mode is Mode.WINTER:
        wanted = _evaluate_winter(m.temperature, s)
    else:
        wanted = _evaluate_summer(now, m.temperature, m, s, rt)

    if wanted.action is not Action.START or wanted.target is None:
        return wanted
    if m.temperature > wanted.target - s.hysteresis:
        return _wait(Reason.WARM_ENOUGH, f"Speicher warm genug ({_deg(m.temperature)})")
    if rt.last_end is not None and now < (until := rt.last_end + s.cooldown):
        until_local = until.astimezone(now.tzinfo)
        return _wait(Reason.COOLDOWN, f"Taktschutz bis {until_local:%H:%M}")
    return wanted


def decide_circulation(
    now: datetime,
    temperature: float | None,
    s: Settings,
    session: Session | None,
    circulation: Circulation | None,
    *,
    done_today: bool,
) -> Action:
    """Zirkulation während einer Bereitung starten, höchstens einmal täglich.

    Das Ende hängt nur an der Zeit: Die Pumpe läuft auch dann zu Ende, wenn die
    Bereitung vorher fertig ist.
    """
    if circulation is not None:
        expired = now - circulation.started >= s.circulation_runtime
        return Action.STOP if expired else Action.NONE
    if (
        session is not None
        and not done_today
        and s.circulation_runtime > timedelta(0)
        and temperature is not None
        and temperature > s.circulation_temp
    ):
        return Action.START
    return Action.NONE


def _decide_running(
    now: datetime, m: Measurements, s: Settings, rt: Runtime, session: Session
) -> Decision:
    if session.end_reason is not None:
        return _stop(session.end_reason, "Beenden wird wiederholt")
    if m.temperature is not None and m.temperature >= session.target - s.tolerance:
        return _stop(Reason.TARGET_REACHED, f"Ziel {_deg(session.target)} erreicht")
    if rt.released:
        return _stop(Reason.RELEASED, "Von der Wärmepumpe beendet")

    elapsed = now - session.started
    if elapsed >= s.max_runtime:
        return _stop(Reason.MAX_RUNTIME, "Maximale Laufzeit erreicht")

    locked = now.weekday() in s.lock_days
    if elapsed >= s.min_runtime:
        # Das Vorheizen darf in den Sperrtag hinein zu Ende laufen.
        if locked and session.reason is not Reason.PREHEAT:
            day = WEEKDAY_NAMES[now.weekday()]
            return _stop(Reason.LOCK_DAY, f"Beendet: Sperre {day}")
        still_cold = m.temperature is None or m.temperature < s.min_temp
        if m.mode is not None and m.mode is not session.mode and not still_cold:
            return _stop(Reason.MODE_CHANGED, "Beendet: Betriebsmodus gewechselt")

    # Läuft bereits mit niedrigerem Ziel und jetzt lohnt der Boost: Ziel nur
    # anheben, das kostet keinen zusätzlichen Verdichterstart.
    if (
        not locked
        and m.mode is Mode.SUMMER
        and session.mode is Mode.SUMMER
        and session.target < s.target_high
        and rt.boost_stable
        and now.time() >= earliest_start(m, s)
    ):
        return Decision(
            Action.RAISE_TARGET,
            Reason.BOOST,
            _running_text(Reason.BOOST, s.target_high),
            s.target_high,
        )
    return Decision(
        Action.NONE,
        session.reason,
        _running_text(session.reason, session.target),
        session.target,
    )


def _preheat_due(now: datetime, temperature: float, s: Settings, rt: Runtime) -> bool:
    """Speicher vor dem Sperrtag anwärmen, damit die Desinfektion warm startet."""
    return (
        s.preheat
        and (now.weekday() + 1) % 7 in s.lock_days
        and now.time() >= s.preheat_start
        and not rt.prepared_today
        and temperature < s.preheat_below
    )


def _evaluate_winter(temperature: float, s: Settings) -> Decision:
    if temperature < s.min_temp:
        return _start(Reason.WINTER_COLD, s.target_winter)
    return _wait(Reason.WARM_ENOUGH, f"Winter: warm genug ({_deg(temperature)})")


def _evaluate_summer(
    now: datetime, temperature: float, m: Measurements, s: Settings, rt: Runtime
) -> Decision:
    good = _good_forecast(m, s)
    poor = m.forecast_today is not None and not good
    day_target = s.target_high if good else s.target_low
    cold = temperature < s.min_temp

    clock = now.time()
    earliest = earliest_start(m, s)
    in_window = clock >= earliest
    fallback_due = clock >= s.fallback_start
    evening = clock >= s.fallback_end
    battery_full = m.battery_soc is not None and m.battery_soc > s.soc_threshold

    # 1. Boost: nächste Stunde ertragreich und Überschuss vorhanden
    if in_window and rt.boost_stable:
        return _start(Reason.BOOST, s.target_high)
    if cold:
        # 2. Schwacher Tag: Warten bringt nichts
        if poor and (s.cold_start_immediate or in_window):
            return _start(Reason.COLD_POOR_FORECAST, s.target_low)
        # 3. Spätestens zur Fallback-Zeit; abends nicht mehr auf 65 °C puffern
        if fallback_due:
            return _start(Reason.FALLBACK, s.target_low if evening else day_target)
        # 4. Guter Tag: Überschuss ist da
        if in_window and rt.surplus_stable:
            return _start(Reason.COLD_SURPLUS, day_target)
    if not rt.prepared_today and not evening:
        # 5. PV-Speicher für die kommende Erzeugung freiziehen
        if in_window and good and battery_full and s.battery_drain:
            return _start(Reason.BATTERY_DRAIN, s.target_high)
        # 6. Heute noch keine Aufbereitung
        if fallback_due:
            return _start(Reason.FALLBACK, day_target)

    # Kein Start: verständlich sagen, worauf gewartet wird
    if cold and in_window:
        return _wait(
            Reason.WAIT_SURPLUS,
            f"Wartet auf PV-Überschuss (spätestens {s.fallback_start:%H:%M})",
        )
    if not in_window:
        return _wait(Reason.WAIT_START_TIME, f"Wartet auf {earliest:%H:%M}")
    if rt.prepared_today:
        return _wait(Reason.DONE_TODAY, "Heute bereits aufbereitet")
    if evening:
        return _wait(Reason.WARM_ENOUGH, f"Speicher warm genug ({_deg(temperature)})")
    return _wait(
        Reason.WAIT_FALLBACK, f"Wartet auf Boost oder {s.fallback_start:%H:%M}"
    )


def _good_forecast(m: Measurements, s: Settings) -> bool:
    return m.forecast_today is not None and m.forecast_today >= s.forecast_threshold


def _start(reason: Reason, target: float) -> Decision:
    return Decision(Action.START, reason, _running_text(reason, target), target)


def _stop(reason: Reason, text: str) -> Decision:
    return Decision(Action.STOP, reason, text)


def _wait(reason: Reason, text: str) -> Decision:
    return Decision(Action.NONE, reason, text)


def _running_text(reason: Reason, target: float) -> str:
    details = {
        Reason.BOOST: f"Boost {_deg(target)}",
        Reason.WINTER_COLD: f"Winter: heizt auf {_deg(target)}",
        Reason.COLD_POOR_FORECAST: f"Heizt auf {_deg(target)} (schwache Prognose)",
        Reason.COLD_SURPLUS: f"Heizt auf {_deg(target)} (PV-Überschuss)",
        Reason.BATTERY_DRAIN: f"Heizt auf {_deg(target)} (PV-Speicher freiziehen)",
        Reason.PREHEAT: f"Heizt auf {_deg(target)} (Vorheizen vor Sperrtag)",
        Reason.FALLBACK: f"Heizt auf {_deg(target)} (Fallback)",
    }
    return details.get(reason, f"Heizt auf {_deg(target)}")


def _deg(value: float) -> str:
    return f"{value:.1f}".removesuffix(".0").replace(".", ",") + " °C"
