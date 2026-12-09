# TwinCAT-Austausch zwischen Windows und ROSmini

**Stand 09.12.2026.** Diese Datei ist die gemeinsame Übergabe für den CX9020. Beide Systeme pflegen hier den aktuellen Stand, die nächsten Schritte und die überprüften Ergebnisse.

## Bestätigter Stand

| Merkmal | Ergebnis |
| --- | --- |
| Zielsystem | `CX-4B91F8`, IP `10.77.18.2`, AMS Net ID `5.75.145.248.1.1` |
| TwinCAT auf dem CX9020 | TwinCAT 3.1, Build-Reihe `4024` |
| SPS-Runtime | AMS-Port `851`, Zustand `Run` |
| EtherCAT | Master `5.75.145.248.2.1`, sieben Klemmen in `Operational` |
| Live per ADS gelesen | 26 Anwendungssymbole im `Run`. `MAIN.EtherCATSlaveCount = 7` und `MAIN.WcState = FALSE`. |
| Schreiben | Der Integrationstest schreibt `BOOL` und `INT` im ADS-Simulator und liest beide zurück. Ein Schreibtest am CX9020 steht aus. |
| Windows-Arbeit offen | Tatsächliche Klemmen- und PDO-Zuordnung für die neuen `GVL_IO`-Symbole ergänzen. |
| Dashboard | Zeigt Bus- und Linkstatus, vier EL3164-ADC-Rohwerte, zwei EL4102-DAC-Rohwerte und alle 26 SPS-Variablen. Bei kurzen Aussetzern bleiben die letzten Werte mit Zeitstempel sichtbar. Der Kamera-Laptop nutzt bevorzugt den kabelgebundenen SSH-Tunnel mit Rückfall auf die reguläre ROSmini-Quelle. [Dashboard per LAN](http://169.254.171.85:8767/) |
| Lokale Bedienansicht | `http://127.0.0.1:8768/` auf ROSmini und Kamera-Laptop. Sechs Nozzle-Befehle und der Regler-Sollwert lassen sich als Einzelwerte schreiben und zurücklesen. **Toggle** liest und invertiert den SPS-Wert eines digitalen Ausgangs. Schreiben, Toggle in beide Richtungen und Rücklesen sind im Simulator geprüft. |

## Vom ROSmini über Port 851 bestätigt

| Richtung | Veröffentlichte Symbole | Typ |
| --- | --- | --- |
| Eingang | `GVL_IO.DI_1002_01` bis `_04` und `GVL_IO.DI_1003_01` bis `_04` | `BOOL` |
| Eingang | `GVL_IO.iReadNozzleFlow`, `iReadNozzlePressure`, `iReadRegulatorFeedback` | `INT` |
| Eingang | Positions-, Statuswort- und Schleppfehler-Symbole für Stepper 1 und 2 unter `GVL_IO` | `UDINT`, `UINT`, `DINT` |
| Ausgangswert | `GVL_IO.bSetNozzleOn1` bis `bSetNozzleOn6` | `BOOL` |
| Ausgangswert | `GVL_IO.iSetRegulatorPressure` | `INT` |

Die Richtung stammt aus den ADS-Prozessabbildern. Die konkrete PDO-Verknüpfung bitte in TwinCAT ergänzen. Für einen ADS-Schreibtest ohne Betätigung der Anlage eignet sich eine ausdrücklich dafür vorgesehene, unverknüpfte SPS-Variable.

## EL7062, Live-Prüfung am 09.12.2026

Die zweikanalige EL7062 auf EtherCAT-Adresse `1001` war in `Operational`. Die direkte CoE-Abfrage der Klemme lieferte für beide Kanäle den aktiven Modus `8` (Cyclic Synchronous Position, CSP) und das Statuswort `0x0060`. Bit 6 meldet **Switch on disabled**, Bit 2 (**Operation enabled**) ist aus. [Beckhoff-Objektverzeichnis und Statuswort](https://infosys.beckhoff.com/content/1033/el7062/17070217355.html)

| Kanal | ADS-SPS-Eingänge auf Port 851 | Direkt über EtherCAT-AMS-Port 1001 | Gelesene Werte |
| --- | --- | --- | --- |
| 1 | `GVL_IO.udiStepper1Position` (`UDINT`), `GVL_IO.uiStepper1Statusword` (`UINT`), `GVL_IO.diStepper1FollowingError` (`DINT`) | `6010:01` Statuswort, `6010:03` Betriebsart | Position roh `0`, Statuswort `0x0060`, Schleppfehler roh `0`, Betriebsart `8` |
| 2 | `GVL_IO.udiStepper2Position` (`UDINT`), `GVL_IO.uiStepper2Statusword` (`UINT`), `GVL_IO.diStepper2FollowingError` (`DINT`) | `6110:01` Statuswort, `6110:03` Betriebsart | Position roh `0`, Statuswort `0x0060`, Schleppfehler roh `0`, Betriebsart `8` |

Die SPS-Runtime veröffentlicht aktuell keine Stepper-Befehlssymbole. ADS-Statusabfragen an die dokumentierten NC-Ports `500` und `501` ergaben `0x6` (Ziel-Port nicht gefunden). Gemessen wurde ausschließlich lesend. [Beckhoff-ADS-Ports](https://infosys.beckhoff.com/content/1031/tc3_grundlagen/116159883.html)

Für die Steuerung unter Windows in XAE zuerst prüfen, ob die beiden EL7062-Kanäle bereits TwinCAT-NC-Achsen zugeordnet sind und ob die passende NC-Lizenz im Ziel verfügbar ist. Aktive PDO-Zuordnungen und Achsenreferenzen hier eintragen. Für die Fernbedienung über ROSmini ist eine SPS-Schnittstelle mit Fahrbefehl und Rückmeldung vorzusehen. Beckhoff dokumentiert für die Klemme auch Drive Motion Control aus der SPS. Die Eignung dieser Variante für die installierte Firmware und Runtime ist noch zu prüfen. [TwinCAT-NC-Einbindung](https://infosys.beckhoff.com/content/1031/el7062/16497935243.html) · [Drive Motion Control](https://infosys.beckhoff.com/content/1031/el7062/16497196939.html)

## Offen auf Windows in TwinCAT

1. **Vorhandenes Projekt öffnen.** In TwinCAT XAE `CX-4B91F8` als Ziel prüfen und im vorhandenen SPS-Projekt die Prozessabbilder `PlcTask Inputs` und `PlcTask Outputs` ansehen. Bestehende Verknüpfungen im Klemmenbaum prüfen und bereits vorhandene Signale in die Rückmeldung unten übernehmen. [Beckhoff-Ansicht für verknüpfte Variablen in Build 4024](https://infosys.beckhoff.com/content/1033/tc3_plc_intro/8119688587.html)
2. **Digitalkanäle zuordnen.** Pro gewünschtem EL1014-Kanal eine SPS-Variable vom Typ `BOOL` als Eingang und pro gewünschtem EL2004-Kanal eine `BOOL`-Variable als Ausgang mit dem jeweiligen PDO verknüpfen. Wenn noch keine passenden Variablen existieren, eine GVL mit sprechenden Namen anlegen, etwa `GVL_IO.DI_1002_01` (`AT %I*`) und `GVL_IO.DO_1006_01` (`AT %Q*`). Je Klemme Adresse und Kanal im Projekt kontrollieren. [Beckhoff-Anleitung zum Verknüpfen von SPS-Variablen](https://infosys.beckhoff.com/content/1033/cx8180_hw/5115677067.html)
3. **Weitere benötigte Kanäle ergänzen.** Den Typ aus der aktiven PDO-Darstellung übernehmen. Für die Analogkanäle ist `INT` der erwartete Typ für den 16-Bit-Rohwert. Die EL7062-Statuswerte richten sich nach dem im Projekt gewählten PDO-Profil. Den gewünschten Status oder Istwert konkret benennen, bevor er in die Zuordnung aufgenommen wird.
4. **Projekt bauen und Ergebnis prüfen.** Die Verknüpfungen in TwinCAT kontrollieren. Für die Inbetriebnahme des neuen Stands die Aktivierung und den SPS-Start am Ziel mit dem Bediener abstimmen. Nach der Aktivierung den konkreten AMS-Port, die sichtbar gewordenen ADS-Symbole oder die Angaben aus **ADS Info** notieren. Ein beobachteter Wechsel eines bekannten Digitaleingangs eignet sich als erster Nachweis. Ausgangswerte für die Statusanzeige sind logische Werte aus dem Prozessabbild.

| EtherCAT-Adresse | Klemme | Kanäle für die Zuordnung |
| --- | --- | --- |
| `1002`, `1003` | EL1014 | Je 4 digitale Eingänge, Priorität für die nächste Prüfung |
| `1006`, `1007` | EL2004 | Je 4 digitale Ausgänge, Status im Prozessabbild |
| `1005` | EL3164 | 4 analoge Eingänge, zyklisches Abbild bei Bedarf |
| `1004` | EL4102 | 2 analoge Ausgänge, Sollwerte im Prozessabbild bei Bedarf |
| `1001` | EL7062 | Diagnose- und Istwerte nach aktivem PDO-Profil |

## Rückmeldung aus Windows

Hier nach einer Änderung Datum, Projektstand, Aktivierungszustand und die bestätigte Zuordnung eintragen. Für ein Symbol genügt der vollständige ADS-Name. Beim direkten Zugriff `IGrp` und `IOffs` aus **ADS Info** übernehmen.

| Klemme | Kanal und PDO | Richtung | Typ | AMS-Port | ADS-Symbol oder `IGrp` und `IOffs` | Nachweis |
| --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |

## Danach auf dem ROSmini

Die gemeldeten Signale über ADS lesend prüfen. Bestätigte Zuordnungen in `~/.config/minibazuuwa-dashboard/source.toml` ergänzen, den Statusdienst neu laden und die Anzeige auf dem Kamera-Laptop prüfen. [Hinweise zur Dashboard-Konfiguration](README.md#ea-status-auf-dem-kamera-laptop)
