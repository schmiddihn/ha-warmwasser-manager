# Änderungen

## 1.5.0
- Karte: Logikplan mit allen Zweigen bis zum Start, erfüllte Leitungen grün
- Karte: Warmwasser mit wählbarer Solltemperatur von Hand starten und beenden, Zirkulation ein und aus; dieselben Funktionen als Aktionen
- Nachrangiger Verbraucher (z. B. Wallbox) kann vom Hausverbrauch abgezogen werden, mit Sperr-Eingang
- Attribut `boost_bedingungen` durch `logikplan` ersetzt

## 1.4.2
- Ladeschalter ist jetzt ein Pflichtfeld. Fehlt er in einer bestehenden Einrichtung, zeigt der Status das an, statt einen Start vorzutäuschen
- Eine nie bestätigte Bereitung zählt nicht mehr als „heute aufbereitet“
- Die Karte zeigt im Testbetrieb deutlich, dass nichts geschaltet wird

## 1.4.1
- Kategorien für den Marketplace, Anleitung auf den Marketplace umgestellt
- Mit Home Assistant 2026.12 geprüft

## 1.4.0
- Dashboard-Karte, wird automatisch geladen
- Einstellbarer Mindest-Ladestand des PV-Speichers für den Boost (Standard 40 %)

## 1.3.0
- PV-Überschuss wird aus Erzeugung und Hausverbrauch berechnet; Einspeisung bleibt als Alternative

## 1.2.0
- Vorheizen am Abend vor einem Sperrtag

## 1.1.0
- Zirkulation während der Bereitung
- Ladedauer der Wärmepumpe wird beim Start gesetzt

## 1.0.0
- Erste Version
