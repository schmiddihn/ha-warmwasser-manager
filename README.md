# Warmwasser-Manager für Home Assistant

Steuert die Warmwasserbereitung einer Buderus-Wärmepumpe nach Temperatur, PV-Überschuss, Speicher-Ladezustand und Prognose. Benötigt Home Assistant ab 2025.8.

Kein offizielles Produkt von Bosch, Buderus oder EMS-ESP. Nutzung auf eigene Verantwortung: Die Integration schaltet eine echte Heizungsanlage. Zuerst im Testbetrieb prüfen.

## Installation

**Über den Marketplace (Home Assistant ab 2026.11):**

[Direkt im Marketplace öffnen](https://my.home-assistant.io/redirect/marketplace_repository/?owner=schmiddihn&repository=ha-warmwasser-manager&category=integration)

Oder: Einstellungen → Marketplace → „Über Link hinzufügen“ → `https://github.com/schmiddihn/ha-warmwasser-manager`. Beim ersten Mal muss der Marketplace mit GitHub verbunden werden. Danach installieren und mit Schritt 2 weitermachen.

**In älteren Versionen über HACS:** Drei-Punkte-Menü → „Benutzerdefinierte Repositories“ → dieselbe Adresse, Typ „Integration“.

**Von Hand:**

1. Ordner `custom_components/warmwasser_manager` nach `/config/custom_components/` kopieren.
2. Home Assistant neu starten.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → „Warmwasser-Manager“.
4. Entitäten in drei Schritten auswählen. „Testbetrieb“ zunächst eingeschaltet lassen.

Parameter ändern: Zahnrad an der Integration. Entitäten ändern: Drei-Punkte-Menü → „Neu konfigurieren“.

## Entitäten

Die EMS-ESP-Namen sind die Standardnamen; sie können bei dir abweichen.

| Feld | Vorschlag |
|---|---|
| Warmwasser-Isttemperatur | `sensor.boiler_dhw_curtemp` |
| Warmwasser-Solltemperatur | `number.boiler_dhw_seltempsingle` (Temperatur der Einmalladung) |
| Schalter Warmwasser-Ladung | `switch.thermostat_dhw_charge` |
| Rückmeldung Bereitung aktiv | `binary_sensor.boiler_tapwateractive` |
| Ladedauer der Wärmepumpe | `number.thermostat_dhw_chargeduration` |
| Nachrangiger Verbraucher | optional: aktuelle Leistung der Wallbox, wenn sie im Hausverbrauch enthalten ist |
| Abzug sperren | optional: Schalter oder Binärsensor, z. B. ein Helfer „Auto hat Vorrang“ |
| Zirkulation Betriebsart | `select.thermostat_dhw_circmode` |
| Status Heizung | Entität, die du beim Start/Stopp der Heizperiode umschaltest, z. B. `switch.boiler_heatingactivated` oder `select.thermostat_hc1_mode` |
| PV-Erzeugung | aktuelle PV-Leistung des Wechselrichters in W oder kW |
| Hausverbrauch | Verbrauch des Hauses ohne Batterieladung, bei Fronius die Verbrauchsleistung („Leistung Verbrauch“) |
| Einspeisung | nur nötig ohne Hausverbrauch. Ist Einspeisung negativ, „Vorzeichen umkehren“ einschalten |
| Ladezustand | Ladezustand (SoC) des Batteriespeichers in % |
| Tagesprognose | Solar Forecast ML „Prognose (heute)“, **nicht** „Resttag“ |
| Nächste Stunde | Solar Forecast ML „Prognose Nächste Stunde“ |

**PV-Überschuss:** Der Manager rechnet Erzeugung minus Hausverbrauch. Damit zählt auch die Leistung, die gerade in den PV-Speicher fließt. Bei der Einspeisung allein wäre der Überschuss fast null, bis der Speicher voll ist.

`binary_sensor.boiler_heatingactive` eignet sich nicht als Heizungsstatus: Er folgt dem Verdichter und würde ständig zwischen Winter und Sommer wechseln.

Der Ladeschalter ist Pflicht: Die Solltemperatur der Einmalladung allein startet nichts.

## An der Wärmepumpe einstellen

- Das eigene Warmwasserprogramm der Buderus so niedrig stellen, dass es nicht vor dem Manager heizt.
- Die Dauer der Einmalladung stellt der Manager bei jedem Start auf die maximale Laufzeit (240 min), wenn die Entität „Ladedauer“ gewählt ist. Sonst von Hand mindestens so lang einstellen.

## Regeln

**Winter (Heizung an):** unter 43 °C sofort auf die Winter-Zieltemperatur, zu jeder Uhrzeit.

**Sommer (Heizung aus)**, in dieser Reihenfolge:

| Bedingung | Ziel |
|---|---|
| Ab Startzeit, Überschuss, nächste Stunde und PV-Speicher (ab 40 %) über den Schwellen (Boost) | 65 °C |
| Unter 43 °C, Tagesprognose unter 15 kWh | 55 °C, sofort |
| Unter 43 °C ab 12:00 | 65 °C bzw. 55 °C je nach Prognose, ab 18:00 immer 55 °C |
| Unter 43 °C, gute Prognose, ab Startzeit und Überschuss vorhanden | 65 °C |
| Ab Startzeit, gute Prognose, PV-Speicher über 50 %, heute noch keine Bereitung | 65 °C |
| 12:00 bis 18:00, heute noch keine Bereitung | 65 °C bzw. 55 °C je nach Prognose |

Die Startzeit ist 10:00, bei PV-Speicher über 50 % 09:00.

Für jeden Start gilt außerdem:

- kein Sperrtag
- Speicher mindestens um die Hysterese unter dem Ziel
- Cooldown seit der letzten Bereitung abgelaufen

Eine laufende Bereitung endet am Ziel, nach der maximalen Laufzeit oder wenn die Wärmepumpe sie selbst beendet. Fällt der Überschuss weg, läuft sie weiter, damit der Verdichter nicht taktet. Danach wird die vorherige Solltemperatur wiederhergestellt.

## Vorheizen vor dem Sperrtag

Wurde am Tag vor einem Sperrtag bis 22:00 noch nicht geheizt und liegt der Speicher unter 50 °C, heizt der Manager auf 55 °C. Das gilt im Winter und im Sommer. Die Desinfektion startet so nicht mit kaltem Speicher. Die Bereitung darf nach Mitternacht zu Ende laufen.

## Dashboard-Karte

Die Karte wird mit der Integration geladen, eine Ressource muss nicht eingetragen werden. Nach Installation oder Update die Seite im Browser einmal neu laden. Dann: Dashboard bearbeiten → Karte hinzufügen → „Warmwasser-Manager“. Oder als YAML:

```yaml
type: custom:warmwasser-manager-card
entity: sensor.warmwasser_manager_status
title: Warmwasser        # optional
show_controls: true      # Regler und Knöpfe
show_logic: true         # Logikplan
show_values: true        # PV-Werte
```

Die Karte zeigt Temperatur und Status, die Bedienung von Hand und den Logikplan. Jeder Zweig verknüpft seine Bedingungen mit UND (&), die Zweige sind mit ODER (≥1) verknüpft, danach folgen die Freigaben. Erfüllte Leitungen sind grün. Der Plan zeigt genau die Zweige, nach denen die Steuerung entscheidet. Sind mehrere erfüllt, gilt der oberste. Eine laufende Bereitung läuft bis zum Ziel weiter, auch wenn Bedingungen wegfallen.

## Bedienung von Hand

Über die Karte oder als Aktion in eigenen Automationen:

| Aktion | Wirkung |
|---|---|
| `warmwasser_manager.start_hot_water` | heizt sofort auf `temperature` (40 bis 70 °C) |
| `warmwasser_manager.stop_hot_water` | beendet die laufende Bereitung |
| `warmwasser_manager.start_circulation` | schaltet die Zirkulation ein, optional mit `duration` in Minuten |
| `warmwasser_manager.stop_circulation` | stellt die vorherige Betriebsart wieder her |

Der Handstart gilt auch am Sperrtag und während des Taktschutzes. Im Testbetrieb ist er gesperrt.

## Wallbox nachrangig behandeln

Ist ein nachrangiger Verbraucher gewählt, wird seine Leistung vom Hausverbrauch abgezogen: Überschuss = Erzeugung − (Hausverbrauch − Wallbox). Warmwasser startet dann auch, während das Auto lädt. Die Wallbox wird dabei nicht gedrosselt. Regelt sie sich nicht selbst nach dem Überschuss, kommt der fehlende Strom aus Speicher oder Netz.

Ist „Abzug sperren“ an, zählt die Wallbox normal als Verbrauch und das Auto hat Vorrang. Notwendiges Heizen (unter Minimum, Fallback, Vorheizen) läuft trotzdem, eine laufende Bereitung wird nicht abgebrochen.

## Zirkulation

Steigt der Speicher während einer Bereitung über 55 °C, läuft die Zirkulation 30 Minuten dauerhaft, höchstens einmal täglich. Danach wird die vorherige Betriebsart (z. B. `own prog`) wiederhergestellt, auch wenn die Bereitung schon beendet ist oder Home Assistant zwischendurch neu startet.

Bei einem Ziel von 55 °C startet sie mit dieser Schwelle nicht, weil die Bereitung bei 54,5 °C endet. Soll sie auch dann laufen, die Schwelle auf 54 °C stellen.

## Testen

1. **Testbetrieb, einige Tage:** `sensor.warmwasser_manager_status` beobachten. Er zeigt z. B. „Testbetrieb – würde starten: Boost 65 °C“. In den Attributen stehen alle gelesenen Werte. Prüfen: Ist `pv_ueberschuss_w` gleich Erzeugung minus Hausverbrauch? Stimmt `betriebsmodus`?
2. **Schaltbefehl von Hand:** Unter Entwicklerwerkzeuge → Aktionen `number.set_value` auf 55 und danach `switch.turn_on` für den Ladeschalter ausführen. Startet der Verdichter? Bleibt `sensor.boiler_dhw_auxelecheatnrgcons` (Heizstab-Energie) unverändert? Wird der Schalter in Home Assistant „an“?
3. **Scharf schalten:** Testbetrieb in den Optionen ausschalten. Den ersten 65-°C-Boost beobachten.
4. **Schnelltest:** Minimale WW-Temperatur und Ziele vorübergehend anheben, sodass ein Start fällig ist. Danach zurückstellen.

Ausführliches Protokoll in `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.warmwasser_manager: debug
```

## Statusattribute für Automatisierungen

`code` enthält den festen, maschinenlesbaren Grund (z. B. `pv_boost`, `sperrtag`, `taktschutz`), `letzter_endgrund` den Grund des letzten Endes. „wartet auf Bestätigung“ heißt: Der Ladeschalter wurde noch nicht als „an“ zurückgemeldet; der Befehl wird alle 10 Minuten wiederholt.

## Aufbau

| Datei | Aufgabe |
|---|---|
| `logic.py` | Entscheidungslogik als reine Funktion, ohne Home Assistant |
| `coordinator.py` | Messwerte lesen, Zustand führen und speichern, Entscheidung ausführen |
| `actuator.py` | Schreibzugriffe auf die Wärmepumpe |
| `values.py` | Einheiten und Heizungsstatus normalisieren |
| `config_flow.py`, `options_flow.py` | Einrichtung und Parameter |
| `sensor.py` | Status, aktives Ziel, letzter Start |

Automatische Tests: `pip install pytest-homeassistant-custom-component home-assistant-frontend`, dann `pytest`.
