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

### ROSmini-Nachprüfung nach der Windows-Arbeit, 09.12.2026

- Port `851` lief in `Run`. Die 26 Anwendungssymbole einschließlich Namen, Typen und ADS-Adressen entsprachen der vorherigen Symboltabelle. Die sechs Stepper-Diagnosewerte waren lesbar, die gemeinsame ADS-Befehlsschnittstelle erschien in der Tabelle noch nicht.
- Die EL7062 an Adresse `1001` war `Operational`. Direkt per CoE meldeten beide Kanäle erneut Modus `8` und Statuswort `0x0060`. Die NC-Ports `500/501` und die geprüften zusätzlichen SPS-Ports `852–854` meldeten `0x6` (Ziel-Port nicht gefunden). [Beckhoff-ADS-Fehlercodes](https://infosys.beckhoff.com/content/1031/tcplclib_tc2_system/374277003.html)
- GitHub `main` stand bei der Prüfung auf `6c5aa90`. Eine Windows-Rückmeldung, ein TwinCAT-Projektstand und ein Trace für den gemeinsamen Start und Stopp lagen dort noch nicht vor. Für die Abnahme bitte den Windows-Commit oder Projektexport, den Aktivierungsstand auf `CX-4B91F8`, den AMS-Port mit den tatsächlichen ADS-Symbolen und das Trace-Ergebnis in der Rückmeldung unten vermerken.

## Windows-Auftrag für die gemeinsame Schrittmotorsteuerung

Die beiden EL7062-Kanäle bilden für die Bedienung **einen Antrieb**. Sie erhalten denselben Geschwindigkeitssollwert und starten und stoppen gemeinsam. Der Start- und der Stoppbefehl werden jeweils im selben SPS-Zyklus an beide Kanäle ausgegeben. Die Istgeschwindigkeiten werden weder miteinander verglichen noch nachgeregelt. Diagnosewerte bleiben pro Motor lesbar.

1. **Achszuordnung und Runtime prüfen.** In TwinCAT XAE das vorhandene Projekt für `CX-4B91F8` öffnen. EL7062 an Adresse `1001` mit beiden Kanälen, Firmware, aktiven PDOs, exaktem Build, Zielplattform und Lizenzstatus prüfen. Bei verfügbarer NC-PTP-Runtime beide Kanäle mit je einer Achse derselben NC-Task und die beiden SPS-Achsreferenzen mit diesen Achsen verknüpfen. Falls NC nicht verfügbar ist, `Tc3_DriveMotionControl` als Variante für die konkrete EL7062-Firmware und die installierte CX9020-Runtime prüfen. Den gewählten Pfad dokumentieren. [TwinCAT-NC-Einbindung](https://infosys.beckhoff.com/content/1031/el7062/16497935243.html) · [Drive Motion Control](https://infosys.beckhoff.com/content/1031/el7062/16497196939.html)
2. **Beide Achsen in derselben zyklischen SPS-Task ansteuern.** Den gemeinsamen Sollwert beim Start einmal übernehmen und beiden Achsen in derselben Einheit mit gemeinsamem Beschleunigungs- und Bremsprofil mitgeben. Die Kanalrichtung passend zur Mechanik konfigurieren. Die Startflanke nur annehmen, wenn beide Kanäle bereit sind, und beide Startbefehle im selben Zyklus auslösen. Den normalen Halt im selben Zyklus für beide anfordern. Wenn ein Kanal den Start ablehnt oder im Lauf mit Fehler ausfällt, den anderen anhalten und den betroffenen Kanal melden. Einen erneuten Start nur auf einen neuen Bedienbefehl auslösen. Falls Sollwertwechsel während der Fahrt unterstützt werden, den neuen Wert im selben Zyklus an beide Achsen übernehmen. [Beckhoff zu Geschwindigkeitsfahrt](https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70102411.html) · [Beckhoff zum normalen Halt](https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70107019.html)
3. **Eine gemeinsame ADS-Schnittstelle veröffentlichen.** Einen Geschwindigkeitssollwert und ein gemeinsames Start-/Stoppsignal bereitstellen. Als Schnittstellenvorschlag dienen `GVL_STEPPER.fVelocitySetpoint` (`LREAL`) und `GVL_STEPPER.bRunRequest` (`BOOL`). Den Sollwert vor der Startflanke schreiben, mit `TRUE` starten und mit `FALSE` beide Kanäle anhalten. Beim SPS-Start ist die Anforderung aus. Rückmeldungen für Bereitschaft beider Achsen, gemeinsamen Lauf, Stillstand beider Achsen und Fehler je Kanal veröffentlichen. Die bestehenden sechs Diagnosesymbole weiterführen. Namen, Typen, Richtung, Einheit, zulässigen Sollwertbereich und AMS-Port in die Rückmeldung eintragen. Die Schnittstelle erhält keine Einzelbefehle für Kanal 1 oder 2.
4. **Bauen, prüfen und zurückmelden.** Im Projekt für das konkrete Ziel bauen. In TwinCAT online oder im Trace nachweisen, dass beide Achsen denselben Sollwert erhalten, Start und Stopp jeweils im selben SPS-Zyklus ausgelöst werden und Stillstand erst bei beiden angehaltenen Achsen gemeldet wird. Auch prüfen, dass ein abgelehnter Start keinen dauerhaften Einzellauf hinterlässt. Beim freigegebenen Fahrtest mit dem Bediener beobachten, ob beide Motoren zusammen anlaufen und anhalten. Projektstand, Kanal-PDOs, Achsreferenzen, ADS-Schnittstelle und Prüfergebnis hier festhalten.

## Offen auf Windows in TwinCAT

1. **Vorhandenes Projekt öffnen.** In TwinCAT XAE `CX-4B91F8` als Ziel prüfen und im vorhandenen SPS-Projekt die Prozessabbilder `PlcTask Inputs` und `PlcTask Outputs` ansehen. Bestehende Verknüpfungen im Klemmenbaum prüfen und bereits vorhandene Signale in die Rückmeldung unten übernehmen. [Beckhoff-Ansicht für verknüpfte Variablen in Build 4024](https://infosys.beckhoff.com/content/1033/tc3_plc_intro/8119688587.html)
2. **Digitalkanäle zuordnen.** Pro gewünschtem EL1014-Kanal eine SPS-Variable vom Typ `BOOL` als Eingang und pro gewünschtem EL2004-Kanal eine `BOOL`-Variable als Ausgang mit dem jeweiligen PDO verknüpfen. Wenn noch keine passenden Variablen existieren, eine GVL mit sprechenden Namen anlegen, etwa `GVL_IO.DI_1002_01` (`AT %I*`) und `GVL_IO.DO_1006_01` (`AT %Q*`). Je Klemme Adresse und Kanal im Projekt kontrollieren. [Beckhoff-Anleitung zum Verknüpfen von SPS-Variablen](https://infosys.beckhoff.com/content/1033/cx8180_hw/5115677067.html)
3. **Weitere benötigte Kanäle ergänzen.** Den Typ aus der aktiven PDO-Darstellung übernehmen. Für die Analogkanäle ist `INT` der erwartete Typ für den 16-Bit-Rohwert. Für die EL7062 gilt der gemeinsame Steuerungsauftrag oben.
4. **Projekt bauen und Ergebnis prüfen.** Die Verknüpfungen in TwinCAT kontrollieren. Für die Inbetriebnahme des neuen Stands die Aktivierung und den SPS-Start am Ziel mit dem Bediener abstimmen. Nach der Aktivierung den konkreten AMS-Port, die sichtbar gewordenen ADS-Symbole oder die Angaben aus **ADS Info** notieren. Ein beobachteter Wechsel eines bekannten Digitaleingangs eignet sich als erster Nachweis. Ausgangswerte für die Statusanzeige sind logische Werte aus dem Prozessabbild.

| EtherCAT-Adresse | Klemme | Kanäle für die Zuordnung |
| --- | --- | --- |
| `1002`, `1003` | EL1014 | Je 4 digitale Eingänge, Priorität für die nächste Prüfung |
| `1006`, `1007` | EL2004 | Je 4 digitale Ausgänge, Status im Prozessabbild |
| `1005` | EL3164 | 4 analoge Eingänge, zyklisches Abbild bei Bedarf |
| `1004` | EL4102 | 2 analoge Ausgänge, Sollwerte im Prozessabbild bei Bedarf |
| `1001` | EL7062 | Zwei Kanäle mit gemeinsamem Sollwert und Start/Stopp, Diagnose je Kanal |

## Rückmeldung aus Windows

Hier nach einer Änderung Datum, Projektstand, Aktivierungszustand und die bestätigte Zuordnung eintragen. Für ein Symbol genügt der vollständige ADS-Name. Beim direkten Zugriff `IGrp` und `IOffs` aus **ADS Info** übernehmen.

| Klemme | Kanal und PDO | Richtung | Typ | AMS-Port | ADS-Symbol oder `IGrp` und `IOffs` | Nachweis |
| --- | --- | --- | --- | --- | --- | --- |
|  |  |  |  |  |  |  |

## Danach auf dem ROSmini

Die gemeldeten Signale über ADS lesend prüfen. Bestätigte Zuordnungen in `~/.config/minibazuuwa-dashboard/source.toml` ergänzen, den Statusdienst neu laden und die Anzeige auf dem Kamera-Laptop prüfen. Sobald die gemeinsame Schrittmotor-Schnittstelle aus Windows bestätigt ist, verwendet die lokale Bedienansicht einen Sollwert und eine gemeinsame Start-/Stopp-Bedienung mit Rückmeldung für beide Kanäle. [Hinweise zur Dashboard-Konfiguration](README.md#ea-status-auf-dem-kamera-laptop)
