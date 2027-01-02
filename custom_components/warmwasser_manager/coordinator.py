"""Koordinator: Messwerte lesen, Logik fragen, Wärmepumpe schalten."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .actuator import DhwActuator
from .const import (
    CONF_BATTERY_SOC,
    CONF_CONSUMPTION,
    CONF_DEDUCT,
    CONF_DEDUCT_LOCK,
    CONF_DHW_ACTIVE,
    CONF_DHW_CHARGE,
    CONF_DHW_TEMP,
    CONF_DRY_RUN,
    CONF_FORECAST_NEXT_HOUR,
    CONF_FORECAST_TODAY,
    CONF_HEATING,
    CONF_PV_POWER,
    CONF_SURPLUS,
    CONF_SURPLUS_INVERT,
    DEFAULT_MANUAL_CIRCULATION,
    DEFAULT_OPTIONS,
    DOMAIN,
    ERROR_BACKOFF,
    RELEASE_DELAY,
    RESEND_INTERVAL,
    STORAGE_VERSION,
    UPDATE_INTERVAL,
)
from .logic import (
    Action,
    Branch,
    Circulation,
    Condition,
    Decision,
    Measurements,
    Mode,
    Reason,
    Runtime,
    Session,
    Settings,
    boost_ok,
    branches,
    decide,
    decide_circulation,
    releases,
    surplus_ok,
)
from .values import (
    CELSIUS,
    ENERGY_TO_KWH,
    HOUR_TO_KWH,
    PERCENT,
    POWER_TO_W,
    read_heating,
    read_number,
)

_LOGGER = logging.getLogger(__name__)

type WarmwasserConfigEntry = ConfigEntry[WarmwasserCoordinator]


@dataclass(frozen=True, slots=True)
class CoordinatorData:
    """Daten für die Sensoren."""

    status: str
    reason: Reason
    measurements: Measurements
    session: Session | None
    last_start: datetime | None
    last_end: datetime | None
    last_end_reason: Reason | None
    prepared_today: bool
    dry_run: bool
    error: str | None
    circulation_until: datetime | None
    min_temp: float
    boost_target: float
    manual_target: float
    branches: list[Branch]
    releases: list[Condition]
    has_circulation: bool
    deducted: float | None  # W, vom Hausverbrauch abgezogen; None = kein Abzug
    deduct_locked: bool


@dataclass(slots=True)
class PersistentState:
    """Zustand, der Neustarts von Home Assistant überdauert."""

    session: Session | None = None
    mode: Mode | None = None
    last_start: datetime | None = None
    last_end: datetime | None = None
    last_end_reason: Reason | None = None
    prepared_on: date | None = None
    circulation: Circulation | None = None
    circulated_on: date | None = None

    def as_dict(self) -> dict[str, Any]:
        """Für den JSON-Speicher; Zeitpunkte und Tage als ISO-Text."""
        return asdict(self, dict_factory=_json_dict)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> PersistentState:
        """Aus dem JSON-Speicher."""
        session = None
        if data := raw.get("session"):
            session = Session(
                started=datetime.fromisoformat(data["started"]),
                target=data["target"],
                reason=Reason(data["reason"]),
                mode=Mode(data["mode"]),
                original_setpoint=data["original_setpoint"],
                last_command=datetime.fromisoformat(data["last_command"]),
                confirmed=data["confirmed"],
                end_reason=Reason(data["end_reason"]) if data["end_reason"] else None,
            )

        def _dt(key: str) -> datetime | None:
            return datetime.fromisoformat(raw[key]) if raw.get(key) else None

        circulation = None
        if data := raw.get("circulation"):
            circulation = Circulation(
                started=datetime.fromisoformat(data["started"]),
                original_option=data["original_option"],
                # Bis 1.4 ohne eigene Laufzeit gespeichert
                runtime=timedelta(minutes=data.get("runtime", 30)),
            )
        circulated = raw.get("circulated_on")
        prepared = raw.get("prepared_on")
        end_reason = raw.get("last_end_reason")
        return cls(
            session=session,
            mode=Mode(raw["mode"]) if raw.get("mode") else None,
            last_start=_dt("last_start"),
            last_end=_dt("last_end"),
            last_end_reason=Reason(end_reason) if end_reason else None,
            prepared_on=date.fromisoformat(prepared) if prepared else None,
            circulation=circulation,
            circulated_on=date.fromisoformat(circulated) if circulated else None,
        )


def _json_dict(items: list[tuple[str, Any]]) -> dict[str, Any]:
    return {
        key: (
            value.isoformat()
            if isinstance(value, date)
            else value / timedelta(minutes=1)
            if isinstance(value, timedelta)
            else value
        )
        for key, value in items
    }


def get_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Speicher eines Konfigurationseintrags."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


class WarmwasserCoordinator(DataUpdateCoordinator[CoordinatorData]):
    """Wertet jede Minute und bei wichtigen Zustandsänderungen aus."""

    config_entry: WarmwasserConfigEntry

    def __init__(self, hass: HomeAssistant, entry: WarmwasserConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.settings = Settings.from_options(entry.options)
        self.dry_run: bool = entry.options.get(
            CONF_DRY_RUN, DEFAULT_OPTIONS[CONF_DRY_RUN]
        )
        self._actuator = DhwActuator(hass, entry.data)
        self._store = get_store(hass, entry.entry_id)
        self._state = PersistentState()
        self._surplus_since: datetime | None = None
        self._boost_since: datetime | None = None
        self._off_since: datetime | None = None
        self._next_attempt: datetime | None = None
        self._limited = False
        self._error: str | None = None
        self._circulation_retry_at: datetime | None = None
        self._circulation_error: str | None = None
        self._last_logged: str | None = None
        self._deducted: float | None = None
        self._deduct_locked = False
        # Auswertung und Bedienung von Hand dürfen sich nicht überschneiden.
        self._lock = asyncio.Lock()

    async def _async_setup(self) -> None:
        """Gespeicherten Zustand laden und auf Änderungen hören."""
        if raw := await self._store.async_load():
            self._state = PersistentState.from_dict(raw)

        data = self.config_entry.data
        watched = [
            data[key]
            for key in (
                CONF_DHW_TEMP,
                CONF_DHW_CHARGE,
                CONF_DHW_ACTIVE,
                CONF_HEATING,
                CONF_DEDUCT_LOCK,
            )
            if data.get(key)
        ]
        self.config_entry.async_on_unload(
            async_track_state_change_event(self.hass, watched, self._on_state_change)
        )

    @callback
    def _on_state_change(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if old is None or new is None or old.state != new.state:
            self.hass.async_create_task(self.async_request_refresh())

    async def _async_update_data(self) -> CoordinatorData:
        async with self._lock:
            return await self._async_evaluate()

    async def _async_evaluate(self) -> CoordinatorData:
        now = dt_util.now()
        before = self._state.as_dict()
        measurements = self._read_measurements()
        settings = self._limited_settings()

        if self._is_on(CONF_DHW_ACTIVE):
            self._state.prepared_on = now.date()
        self._track_switch(now)

        runtime = self._runtime(now, measurements)
        decision = decide(now, measurements, settings, runtime)
        # Vor dem Ausführen: Beim Erreichen des Ziels darf sie noch starten.
        await self._async_circulate(now, measurements.temperature)
        status = await self._async_execute(now, decision, measurements)
        circulation = self._state.circulation
        circulation_until = None
        if circulation is not None:
            circulation_until = dt_util.as_local(circulation.until)
            status = f"{status} (Zirkulation bis {circulation_until:%H:%M})"

        if self._state.as_dict() != before:
            await self._store.async_save(self._state.as_dict())
        if status != self._last_logged:
            _LOGGER.info("Status: %s", status)
            self._last_logged = status

        return CoordinatorData(
            status=status,
            reason=decision.reason,
            measurements=measurements,
            session=self._state.session,
            last_start=self._state.last_start,
            last_end=self._state.last_end,
            last_end_reason=self._state.last_end_reason,
            prepared_today=self._state.prepared_on == now.date(),
            dry_run=self.dry_run,
            error=self._error or self._circulation_error,
            circulation_until=circulation_until,
            min_temp=settings.min_temp,
            boost_target=settings.target_high,
            manual_target=settings.target_low,
            branches=branches(now, measurements, settings, runtime),
            releases=self._all_releases(now, settings, runtime),
            has_circulation=self._actuator.circulation_on_option is not None,
            deducted=self._deducted,
            deduct_locked=self._deduct_locked,
        )

    def _all_releases(
        self, now: datetime, settings: Settings, runtime: Runtime
    ) -> list[Condition]:
        """Freigaben der Logik, ergänzt um die des Koordinators."""
        result = releases(now, settings, runtime)
        result.append(Condition("Testbetrieb aus", "", not self.dry_run))
        if not self._actuator.has_switch:
            result.append(Condition("Ladeschalter gewählt", "fehlt", False))
        return result

    # --- Lesen ---------------------------------------------------------------

    def _read_measurements(self) -> Measurements:
        data = self.config_entry.data

        def number(key: str, units: dict[str | None, float]) -> float | None:
            entity_id = data.get(key)
            state = self.hass.states.get(entity_id) if entity_id else None
            return read_number(state, units)

        # Fällt der Heizungsstatus kurz aus, gilt der zuletzt bekannte Modus.
        heating = read_heating(self.hass.states.get(data[CONF_HEATING]))
        if heating is not None:
            self._state.mode = Mode.WINTER if heating else Mode.SUMMER

        # Nachrangiger Verbraucher (z. B. Wallbox): Seine Leistung zählt wie
        # Überschuss, außer er hat gerade selbst Vorrang.
        self._deduct_locked = self._is_on(CONF_DEDUCT_LOCK)
        deduct = None if self._deduct_locked else number(CONF_DEDUCT, POWER_TO_W)
        self._deducted = None if deduct is None else abs(deduct)
        deducted = self._deducted or 0.0

        pv_power = number(CONF_PV_POWER, POWER_TO_W)
        surplus: float | None
        if data.get(CONF_CONSUMPTION):
            # Enthält auch die Leistung, die gerade in den PV-Speicher fließt.
            # Fronius meldet Verbrauch je nach Entität negativ, daher der Betrag.
            consumption = number(CONF_CONSUMPTION, POWER_TO_W)
            surplus = (
                # Nie unter null: Beide Zähler melden nicht exakt gleichzeitig.
                pv_power - max(0.0, abs(consumption) - deducted)
                if pv_power is not None and consumption is not None
                else None
            )
        else:
            surplus = number(CONF_SURPLUS, POWER_TO_W)
            if surplus is not None:
                surplus = (-surplus if data.get(CONF_SURPLUS_INVERT) else surplus) + (
                    deducted
                )

        return Measurements(
            temperature=number(CONF_DHW_TEMP, CELSIUS),
            mode=self._state.mode,
            surplus=surplus,
            pv_power=pv_power,
            battery_soc=number(CONF_BATTERY_SOC, PERCENT),
            forecast_today=number(CONF_FORECAST_TODAY, ENERGY_TO_KWH),
            forecast_next_hour=number(CONF_FORECAST_NEXT_HOUR, HOUR_TO_KWH),
        )

    def _is_on(self, key: str) -> bool:
        """Ist die optionale Entität gewählt und an?"""
        entity_id = self.config_entry.data.get(key)
        state = self.hass.states.get(entity_id) if entity_id else None
        return state is not None and state.state == STATE_ON

    def _track_switch(self, now: datetime) -> None:
        """Rückmeldung des Ladeschalters zur laufenden Bereitung verfolgen."""
        session = self._state.session
        if session is not None and self._actuator.switch_is_on:
            session.confirmed = True
        self._off_since = _since(
            self._off_since,
            now,
            session is not None
            and session.confirmed
            and self._actuator.switch_is_on is False,
        )

    def _limited_settings(self) -> Settings:
        """Zieltemperaturen auf das begrenzen, was die Wärmepumpe annimmt."""
        s = self.settings
        maximum = self._actuator.max_setpoint
        highest = max(s.target_winter, s.target_low, s.target_high, s.preheat_target)
        if maximum is None or highest <= maximum:
            self._limited = False
            return s
        if not self._limited:
            _LOGGER.warning(
                "Zieltemperatur %.1f °C wird auf das Maximum der "
                "Solltemperatur-Entität (%.1f °C) begrenzt",
                highest,
                maximum,
            )
            self._limited = True
        return replace(
            s,
            target_winter=min(s.target_winter, maximum),
            target_low=min(s.target_low, maximum),
            target_high=min(s.target_high, maximum),
            preheat_target=min(s.preheat_target, maximum),
        )

    def _runtime(self, now: datetime, m: Measurements) -> Runtime:
        self._surplus_since = _since(
            self._surplus_since, now, surplus_ok(m, self.settings)
        )
        self._boost_since = _since(self._boost_since, now, boost_ok(m, self.settings))
        return Runtime(
            session=self._state.session,
            released=self._off_since is not None
            and now - self._off_since >= RELEASE_DELAY,
            last_end=self._state.last_end,
            prepared_today=self._state.prepared_on == now.date(),
            surplus_stable=self._is_stable(self._surplus_since, now),
            boost_stable=self._is_stable(self._boost_since, now),
        )

    def _is_stable(self, since: datetime | None, now: datetime) -> bool:
        return since is not None and now - since >= self.settings.stable_time

    # --- Schalten ------------------------------------------------------------

    async def _async_execute(
        self, now: datetime, decision: Decision, m: Measurements
    ) -> str:
        """Entscheidung ausführen und Statustext zurückgeben."""
        if not self._actuator.has_switch:
            # Ohne Schalter startet die Wärmepumpe nicht: nichts vortäuschen.
            if self._state.session is not None:
                await self._async_guard(now, self._async_finish(now, Reason.DISABLED))
            return "Ladeschalter fehlt – bitte „Neu konfigurieren“"
        if self.dry_run:
            if self._state.session is not None:
                # Testbetrieb wurde während einer Bereitung eingeschaltet.
                await self._async_guard(now, self._async_finish(now, Reason.DISABLED))
            if decision.action is Action.START:
                return f"Testbetrieb – würde starten: {decision.text}"
            return f"Testbetrieb – {decision.text}"

        if self._next_attempt is not None and now < self._next_attempt:
            return f"Fehler beim Schalten – neuer Versuch {self._retry_local(now)}"

        ok = True
        if decision.action is Action.START and decision.target is not None:
            original = self._actuator.setpoint
            if original is None:
                return "Solltemperatur-Entität nicht verfügbar"
            assert m.mode is not None
            ok = await self._async_guard(
                now,
                self._async_begin(
                    now, decision.target, decision.reason, m.mode, original
                ),
            )
        elif decision.action is Action.RAISE_TARGET and decision.target is not None:
            ok = await self._async_guard(now, self._async_raise(decision.target))
        elif decision.action is Action.STOP:
            ok = await self._async_guard(now, self._async_finish(now, decision.reason))
        elif self._needs_resend(now):
            ok = await self._async_guard(now, self._async_resend(now))

        if not ok:
            return f"Fehler beim Schalten – neuer Versuch {self._retry_local(now)}"
        session = self._state.session
        if session is not None and not session.confirmed:
            return f"{decision.text} – wartet auf Bestätigung"
        return decision.text

    async def _async_begin(
        self, now: datetime, target: float, reason: Reason, mode: Mode, original: float
    ) -> None:
        await self._actuator.async_start(target, original, self.settings.max_runtime)
        self._state.session = Session(
            started=now,
            target=target,
            reason=reason,
            mode=mode,
            original_setpoint=original,
            last_command=now,
        )
        self._state.last_start = now

    async def _async_raise(self, target: float) -> None:
        session = self._state.session
        assert session is not None
        await self._actuator.async_set_target(target)
        session.target = target
        session.reason = Reason.BOOST

    async def _async_finish(self, now: datetime, reason: Reason) -> None:
        session = self._state.session
        assert session is not None
        # Vor dem Schalten merken: Schlägt es fehl, wird das Beenden wiederholt.
        session.end_reason = session.end_reason or reason
        await self._actuator.async_stop(
            session.target,
            session.original_setpoint,
            already_off=session.end_reason is Reason.RELEASED,
        )
        # Eine nie bestätigte Bereitung hat nicht stattgefunden.
        if session.end_reason is Reason.TARGET_REACHED or (
            session.confirmed and now - session.started >= self.settings.min_runtime
        ):
            self._state.prepared_on = dt_util.as_local(session.started).date()
        if session.end_reason is Reason.MAX_RUNTIME:
            _LOGGER.warning(
                "Ziel %.1f °C nicht innerhalb der maximalen Laufzeit erreicht",
                session.target,
            )
        self._state.last_end = now
        self._state.last_end_reason = session.end_reason
        self._state.session = None

    async def _async_circulate(self, now: datetime, temperature: float | None) -> None:
        """Zirkulation schalten; Fehler hier stören das Heizen nicht."""
        action = decide_circulation(
            now,
            temperature,
            self.settings,
            self._state.session,
            self._state.circulation,
            done_today=self._state.circulated_on == now.date(),
        )
        if self.dry_run:
            action = Action.STOP if self._state.circulation else Action.NONE
        retry_at = self._circulation_retry_at
        if action is Action.NONE or (retry_at is not None and now < retry_at):
            return
        try:
            if action is Action.START:
                if await self._async_begin_circulation(
                    now, self.settings.circulation_runtime
                ):
                    self._state.circulated_on = now.date()
            else:
                await self._async_end_circulation()
        except HomeAssistantError as err:
            self._circulation_error = f"Zirkulation: {err or type(err).__name__}"
            self._circulation_retry_at = now + ERROR_BACKOFF
            _LOGGER.error("Zirkulation konnte nicht geschaltet werden: %s", err)
        else:
            self._circulation_error = None
            self._circulation_retry_at = None

    async def _async_begin_circulation(self, now: datetime, runtime: timedelta) -> bool:
        """Zirkulation einschalten; False, wenn das nicht möglich oder nötig ist."""
        original = self._actuator.circulation_option
        option = self._actuator.circulation_on_option
        if (running := self._state.circulation) is not None:
            original = running.original_option
        if original is None or option is None or original == option:
            return False  # nicht gewählt, nicht verfügbar oder ohnehin dauerhaft ein
        await self._actuator.async_set_circulation(option)
        self._state.circulation = Circulation(now, original, runtime)
        return True

    async def _async_end_circulation(self) -> None:
        circulation = self._state.circulation
        if circulation is not None:
            await self._actuator.async_restore_circulation(circulation.original_option)
            self._state.circulation = None

    # --- Bedienung von Hand ---------------------------------------------------

    async def async_manual_start(self, target: float) -> None:
        """Warmwasser sofort auf ein gewähltes Ziel heizen.

        Sperrtag, Taktschutz und Hysterese gelten hier bewusst nicht.
        """
        async with self._lock:
            self._check_manual()
            now = dt_util.now()
            m = self._read_measurements()
            maximum = self._actuator.max_setpoint
            if maximum is not None and target > maximum:
                raise _invalid("target_too_high", maximum=f"{maximum:g}")
            reached = target - self.settings.tolerance
            if m.temperature is not None and m.temperature >= reached:
                raise _invalid("already_warm", temperature=f"{m.temperature:g}")
            running = self._state.session
            original = running.original_setpoint if running else self._actuator.setpoint
            if original is None:
                raise _invalid("setpoint_unavailable")
            await self._async_begin(
                now, target, Reason.MANUAL, m.mode or Mode.SUMMER, original
            )
            self._error = self._next_attempt = None
            await self._store.async_save(self._state.as_dict())
        await self.async_refresh()

    async def async_manual_stop(self) -> None:
        """Laufende Bereitung beenden."""
        async with self._lock:
            if self._state.session is None:
                raise _invalid("not_running")
            await self._async_finish(dt_util.now(), Reason.MANUAL_STOP)
            self._error = self._next_attempt = None
            await self._store.async_save(self._state.as_dict())
        await self.async_refresh()

    async def async_manual_circulation(self, runtime: timedelta | None) -> None:
        """Zirkulation sofort einschalten; läuft sie schon, beginnt die Zeit neu."""
        async with self._lock:
            self._check_manual()
            duration = (
                runtime
                or self.settings.circulation_runtime
                or DEFAULT_MANUAL_CIRCULATION
            )
            if not await self._async_begin_circulation(dt_util.now(), duration):
                raise _invalid("circulation_unavailable")
            await self._store.async_save(self._state.as_dict())
        await self.async_refresh()

    async def async_manual_circulation_stop(self) -> None:
        """Zirkulation beenden und vorherige Betriebsart wiederherstellen."""
        async with self._lock:
            if self._state.circulation is None:
                raise _invalid("circulation_not_running")
            await self._async_end_circulation()
            await self._store.async_save(self._state.as_dict())
        await self.async_refresh()

    def _check_manual(self) -> None:
        if self.dry_run:
            raise _invalid("dry_run")
        if not self._actuator.has_switch:
            raise _invalid("switch_missing")

    def _needs_resend(self, now: datetime) -> bool:
        session = self._state.session
        return (
            session is not None
            and not session.confirmed
            and now - session.last_command >= RESEND_INTERVAL
        )

    async def _async_resend(self, now: datetime) -> None:
        session = self._state.session
        assert session is not None
        _LOGGER.warning("Start noch nicht bestätigt, Befehl wird wiederholt")
        await self._actuator.async_start(
            session.target, session.original_setpoint, self.settings.max_runtime
        )
        session.last_command = now

    async def _async_guard(self, now: datetime, action: Awaitable[None]) -> bool:
        """Service-Fehler abfangen, damit die Regelung weiterläuft."""
        try:
            await action
        except HomeAssistantError as err:
            self._error = str(err) or type(err).__name__
            self._next_attempt = now + ERROR_BACKOFF
            _LOGGER.error("Wärmepumpe konnte nicht geschaltet werden: %s", self._error)
            return False
        self._error = None
        self._next_attempt = None
        return True

    def _retry_local(self, now: datetime) -> str:
        return f"{self._next_attempt or now:%H:%M}"

    async def async_release(self) -> None:
        """Laufende Bereitung beenden (Integration wird deaktiviert)."""
        now = dt_util.now()
        if self._state.session is not None:
            await self._async_guard(now, self._async_finish(now, Reason.DISABLED))
        await self._async_guard(now, self._async_end_circulation())
        await self._store.async_save(self._state.as_dict())


def _invalid(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders,
    )


def _since(since: datetime | None, now: datetime, active: bool) -> datetime | None:
    """Zeitpunkt, seit dem eine Bedingung durchgehend erfüllt ist."""
    if not active:
        return None
    return since or now
