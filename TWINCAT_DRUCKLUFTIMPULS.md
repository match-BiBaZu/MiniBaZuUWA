# Windows-Auftrag für Druckluftimpulse

Stand 09.12.2026. Ziel ist der CX9020 mit dem aktuellen TwinCAT-Projekt für MiniBaZu. Linux ist für Konfiguration, Softwaretrigger und Status vorbereitet. TwinCAT soll die Zeit vom erkannten Trigger bis zur Ventilöffnung und die Öffnungsdauer in der SPS bestimmen. Die bisher dokumentierte `PlcTask` läuft mit 10 ms. Die tatsächlich verwendete Task- und EtherCAT-Zykluszeit bitte beim Windows-Abgleich festhalten.

## Funktionsablauf

1. Einen zyklisch aufgerufenen Funktionsbaustein für **Idle**, **Input armed**, **Delay** und **Pulse active** anlegen. Das Preset umfasst die sechs Ventile als Bitmaske, Impulsdauer und Verzögerung in ganzen Millisekunden sowie Triggerquelle und Eingangsflanke. Grenzen aus der freigegebenen Anlagenkonfiguration übernehmen. Das Dashboard liest diese Grenzen aus der SPS.
2. Softwaretrigger einmalig aus einem quittierten ADS-Befehl ableiten. Beim Hardwaretrigger den gewählten digitalen Eingang zyklisch lesen und nur die gewählte steigende oder fallende Flanke akzeptieren. Beim Scharfschalten den aktuellen Eingangswert als Ausgangswert übernehmen. Ein bereits anliegender Pegel bleibt ohne Impuls, bis eine neue passende Flanke eintritt. Nach einem Hardwareimpuls bleibt diese Quelle scharf. Flanken während Verzögerung und geöffnetem Ventil werden verworfen. Die Quelle wird anschließend mit dem aktuellen Pegel weiter ausgewertet.
3. Beim gültigen Trigger das übernommene Preset für den Lauf verwenden. Nach der Verzögerung gemeinsam alle gewählten Ventile in demselben SPS-Zyklus öffnen. Nach Ablauf der Öffnungsdauer gemeinsam schließen und den Abschlusszähler einmal inkrementieren. Bei 0 ms Verzögerung die Ventile im Triggerzyklus öffnen. **Cancel / disarm** hat Vorrang vor Flanke und Timerübergang. Es verwirft einen ausstehenden Impuls, schließt laufende Ventile und wechselt zu **Idle**. Ein abgebrochener Impuls erhöht den Abschlusszähler nicht.
4. Die Flankenerkennung und Zeitsteuerung in der zyklischen SPS ausführen. `TON` und ein eigener Zustandsübergang für das Schließen sind eine mögliche Umsetzung. Auch `TP` ist für die Impulsdauer geeignet, wenn **Cancel / disarm** die physische Ausgabe sofort sperrt und der Timerzustand vor einem neuen Trigger sauber zurückgesetzt wird. Die SPS-Zykluszeit, Eingangsfilterung, EtherCAT-Aktualisierung und Ventilreaktion bestimmen gemeinsam die physische Zeit. Bei 10 ms Zyklus sind 70 ms sieben Taskperioden. Ein Trace soll zeigen, ob Implementierung oder Prozessabbild einen weiteren Zyklus hinzufügen. [Beckhoff zu TON](https://infosys.beckhoff.com/content/1031/tcplclib_tc2_standard/74406539.html) · [Beckhoff zu TP](https://infosys.beckhoff.com/content/1031/tcplclib_tc2_standard/74408075.html) · [Beckhoff zur Flankenerkennung](https://infosys.beckhoff.com/content/1033/tc3_plc_intro/7647315979.html)

## Ventile und Eingänge

Die bereits les- und schreibbaren `GVL_IO.bSetNozzleOn1` bis `bSetNozzleOn6` als manuelle `BOOL`-Anforderungen erhalten. Falls diese Variablen direkt auf `%Q*` liegen, die Linkziele auf sechs separate effektive SPS-Ausgänge umziehen. Eine gemeinsame zyklische Ausgangslogik schreibt die physischen Kanäle. Im Zustand **Idle** folgt sie der manuellen Anforderung. Solange der Impulsbaustein scharf ist, die Verzögerung läuft oder der Impuls aktiv ist, hält die SPS die manuellen Anforderungen zurückgesetzt. Im Impulsbetrieb bleiben die Ventile bis zur Öffnungszeit geschlossen und nur die gewählten Bits werden gesetzt. Beim Rückwechsel die manuellen Anforderungen vor der Freigabe löschen. **Fire** und **Arm** bei aktuell manuell geöffnetem Ventil mit Ergebnis `4` ablehnen. Beim SPS-Anlauf ohne laufenden oder scharfen Impuls und mit geschlossenen Ventilen starten. Ein ggf. gespeichertes Preset startet erst nach einem neuen Trigger.

| Maske / Kanal | Physisches PDO | Manuelle Anforderung auf ADS-Port 851 |
| --- | --- | --- |
| Bit 0 / 1 | EL2004 `1006.1` | `GVL_IO.bSetNozzleOn1` |
| Bit 1 / 2 | EL2004 `1006.2` | `GVL_IO.bSetNozzleOn2` |
| Bit 2 / 3 | EL2004 `1006.3` | `GVL_IO.bSetNozzleOn3` |
| Bit 3 / 4 | EL2004 `1006.4` | `GVL_IO.bSetNozzleOn4` |
| Bit 4 / 5 | EL2004 `1007.1` | `GVL_IO.bSetNozzleOn5` |
| Bit 5 / 6 | EL2004 `1007.2` | `GVL_IO.bSetNozzleOn6` |

Triggerquelle `0` ist Software. Quellen `1–4` sind `GVL_IO.DI_1002_01` bis `DI_1002_04`, Quellen `5–8` sind `GVL_IO.DI_1003_01` bis `DI_1003_04` an den beiden EL1014. Welcher Eingang zu welcher Lichtschranke führt und welcher Pegel bei Strahlunterbrechung anliegt, vor Ort bestätigen und zurückmelden. Die GUI zeigt bis zum Abgleich die Klemmenkanäle.

## ADS-Vertrag auf Port 851

Alle folgenden Namen in `GVL_PULSE` veröffentlichen. Den geschriebenen Befehl über eine laufende Transaktionsnummer übernehmen. Linux schreibt bei **Configure** zuerst alle Staging-Felder, danach das Kommando und zuletzt `udiRequestId`. Bei anderen Aktionen schreibt Linux nur Kommando und anschließend Request-ID. Eine abgebrochene Übertragung vor der Request-ID ändert das wirksame Preset nicht. Die SPS verarbeitet eine neue Request-ID höchstens einmal. Bei jeder Entscheidung setzt sie Status, ggf. übernommenes Preset und `uiResult` und schreibt `udiAckId` als Letztes. **Fire** quittiert die Annahme des Impulses, der Abschluss wird separat gezählt. Requests werden einzeln verarbeitet und IDs als `UDINT` verglichen. Linux erhöht die ID modulo 32 Bit und überspringt `0`.

| Name | Typ | ADS-Richtung | Bedeutung |
| --- | --- | --- | --- |
| `uiInterfaceVersion` | `UINT` | lesen | `1`, sobald die Schnittstelle verfügbar ist |
| `usiCommand` | `USINT` | schreiben | `1` Configure, `2` Fire, `3` Arm, `4` Cancel |
| `udiRequestId` | `UDINT` | lesen / schreiben | Erst `0`, neuer Wert startet genau eine Bearbeitung |
| `udiDurationMs`, `udiDelayMs` | `UDINT` | schreiben | Staging für Dauer und Verzögerung in Millisekunden |
| `usiValveMask` | `USINT` | schreiben | Staging für Ventilbitmaske `1–63` |
| `usiInput` | `USINT` | schreiben | Staging für Software `0` oder Eingang `1–8` |
| `bFallingEdge` | `BOOL` | schreiben | Staging für fallende Flanke bei TRUE und steigende Flanke bei FALSE. Bei Software FALSE |
| `udiAckId` | `UDINT` | lesen | Erst `0`, zuletzt entschiedene Request-ID |
| `uiResult` | `UINT` | lesen | `0` angenommen, `1` ungültige Parameter, `2` Impuls aktiv oder Eingang scharf, `3` kein passendes Preset, `4` manuelles Ventil geöffnet, `5` ungültiges Kommando |
| `uiState` | `UINT` | lesen | `0` Idle, `1` Input armed, `2` Delay, `3` Pulse active |
| `usiOutputMask` | `USINT` | lesen | Effektiver Ventilbefehl der Ausgangslogik, auch bei manueller Ansteuerung |
| `udiCompletedCount` | `UDINT` | lesen | Abgeschlossene Impulse seit SPS-Anlauf |
| `udiAppliedDurationMs`, `udiAppliedDelayMs` | `UDINT` | lesen | Übernommene Werte in Millisekunden |
| `usiAppliedValveMask` | `USINT` | lesen | Übernommene Ventilmaske. `0` steht für kein gültiges Preset |
| `usiAppliedInput` | `USINT` | lesen | Übernommener Trigger. `0` Software, `1–8` Hardware |
| `bAppliedFallingEdge` | `BOOL` | lesen | Übernommene Eingangsflanke |
| `udiMinDurationMs`, `udiMaxDurationMs`, `udiMaxDelayMs` | `UDINT` | lesen | Geprüfte Grenzen. Mindestdauer > 0. Mindestverzögerung 0 |

**Configure** darf nur in **Idle** ein gültiges Preset übernehmen. **Fire** darf nur in **Idle** mit gültigem Softwarepreset starten. **Arm** darf nur in **Idle** mit gültigem Hardwarepreset scharfschalten. **Cancel** ist in jedem Zustand zulässig und endet in **Idle**. Die SPS validiert die Grenzen vor der Umwandlung in einen Zeitwert und lässt bei Ablehnung ein bisher gültiges Preset bestehen. Die Laufzeit hält `udiAckId` und `udiRequestId` beim Anlauf gleich und sauber initialisiert. Impulsphase, Scharfschaltung und ausstehende Commands beim Neustart nicht remanent übernehmen.

## Nachweis und Rückmeldung

1. Projekt bauen und im Testbetrieb die symbolischen ADS-Typen auf Port `851` prüfen. Mit **Apply settings** ein Preset übernehmen. Der Trace muss zeigen, dass das Anwenden der Einstellungen allein keine Ventilöffnung auslöst.
2. Softwaretrigger und Hardwaretrigger mit einer freigegebenen Kombination testen. Beispiel für die Zeitmessung ist eine Verzögerung von 70 ms, die Öffnungsdauer und Ventilmaske passend zur Anlage wählen. Im Trace Triggerzeit, `uiState`, effektive Ventilbits und Abschlusszähler erfassen. Die steigende und fallende Flanke sowie einen länger anliegenden Pegel prüfen. Bei mehreren Ventilen sollen sie zugleich öffnen und schließen.
3. Verzögerung `0`, Abbruch während der Verzögerung und während des Impulses, weitere Flanken während eines Impulses sowie Rückkehr zum manuellen Zugriff prüfen. Einen manuell geöffneten Kanal bei **Fire** oder **Arm** mit Status `4` nachweisen. Die letzte Rückmeldung soll den SPS-Build, Zeitmessungen, verwendete Filter, bestätigte Lichtschrankenkanäle und Flanken sowie Abweichungen vom ADS-Vertrag enthalten.

## Lokale HTTP-Schnittstelle

`POST /api/pulse` ist über die lokale Bedienadresse mit JSON und dem zugehörigen `Origin` erreichbar. Beispiel für ein Preset mit Flankentrigger an Klemme `1002.1` und Ventilen 1 und 3.

```json
{"action":"configure","duration_ms":40,"delay_ms":70,"valve_mask":5,"input":1,"falling":false}
```

Für einen Software-Preset `input` auf `0` und `falling` auf `false` setzen. `{"action":"fire"}`, `{"action":"arm"}` und `{"action":"cancel"}` verwenden die beschriebenen SPS-Kommandos. Der HTTP-Erfolg liefert die geschriebene `request_id`. `GET /api/status` liefert im Feld `pulse` die SPS-Quittierung `ack_id` und deren `result`. Bei einem unbekannten Schreibausgang erst den SPS-Status abgleichen. Die Oberfläche sendet Befehle einmalig.

Die Bedienung steht unter **Pressure pulse** in **Plant Overview**. Der LAN-Status ist lesend. Benutzeroberfläche und Linux-Anbindung können vor dem Laden des Windows-Projekts gegen eine simulierte SPS geprüft werden. Kurze Pulse können zwischen zwei Browserabfragen liegen. Für den Zeitnachweis den SPS-Trace und für die Bedienrückmeldung den gehaltenen Abschlusszähler verwenden.

## Live-Nachtest am 09.12.2026

Um 19:07 AWST hat ROSmini Version `1` und alle Status- und Staging-Symbole auf ADS-Port `851` gelesen. Der Baustein meldete **Idle**, effektive Ausgangsmaske `0`, Request und Ack `0` und Abschlusszähler `0`. Gemeldete Grenzen sind 1–1000 ms Dauer und 0–1000 ms Verzögerung. Der Nachtest war lesend. Der funktionale Impuls- und Zeitnachweis bleibt offen.

Um 19:10 AWST meldete die SPS Request und Ack `7`, Ergebnis `0` und fünf abgeschlossene Impulse. Das zu diesem Zeitpunkt geladene Softwarepreset war 50 ms Dauer, 0 ms Verzögerung und Ventilmaske `63`. Der Baustein stand wieder auf **Idle** mit Ausgangsmaske `0`. Beim anschließenden Browsercheck zeigten beide Dashboards **Idle · 6 completed**. Eine Messung der physischen Öffnungsdauer liegt aus dieser lesenden Prüfung nicht vor.

### Fehlende Luftabgabe um 19:12 AWST

Der Bediener meldete, dass an den Düsen keine Luft ankommt. Die SPS meldete für den letzten Softwarebefehl Request und Ack `9`, Ergebnis `0` und Abschlusszähler `7`. Das übernommene Preset enthielt 50 ms Dauer, 0 ms Verzögerung und alle sechs Ventile. Beide EL2004 waren in **Operational**, `MAIN.WcState` war `FALSE`. Der Regler meldete während der anschließenden Prüfung etwa 2 bar. Die lokale GUI zeigte **Trigger pulse** als verfügbar.

`GVL_IO.bNozzleOutput1` bis `bNozzleOutput6` sind im SPS-Ausgangsprozessabbild `0xF030` veröffentlicht. In zwei lesenden Aufzeichnungen zwischen 19:14:10–19:14:58 und 19:15:31–19:16:25 AWST lagen 6.415 erfolgreiche Stichproben vor. Der typische Abstand betrug rund 15 ms. Request, Ack und Abschlusszähler veränderten sich in diesen Intervallen nicht. Die effektive Maske und die sechs Ausgangsbits blieben im Idle-Zustand auf 0. Beim vorherigen quittierten Impuls bleiben die tatsächlichen Ausgangsflanken offen. [Beckhoff zum SPS-Ausgangsprozessabbild](https://infosys.beckhoff.com/content/1031/tcadscommon/12495372427.html)

Für den nächsten Test denselben Bedienertrigger zusammen mit `uiState`, `usiOutputMask`, `bNozzleOutput1..6` und den verlinkten EL2004-PDOs `1006.1–4` und `1007.1–2` aufzeichnen. Steigen die SPS-Ausgangsbits, die PDO-Verknüpfung und die Kanal-LEDs prüfen. Zeigen auch die Kanal-LEDs den Befehl, liegt die weitere Prüfung bei der Ventilversorgung, Ansteuerung und Luftabgabe. Druck- und Durchflusswerte als Rohsignale im selben Trace ergänzen. [Beckhoff zu den EL2004-Kanal-LEDs](https://infosys.beckhoff.com/content/1033/el20xx_el2124/1636424587.html)
