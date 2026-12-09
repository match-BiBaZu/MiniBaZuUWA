# TwinCAT-Austausch zwischen Windows und ROSmini

**Stand 09.12.2026.** Diese Datei ist die gemeinsame Übergabe für den CX9020. Beide Systeme pflegen hier den aktuellen Stand, die nächsten Schritte und die überprüften Ergebnisse.

## Bestätigter Stand

| Merkmal | Ergebnis |
| --- | --- |
| Zielsystem | `CX-4B91F8`, IP `10.77.18.2`, AMS Net ID `5.75.145.248.1.1` |
| TwinCAT laut Windows-Nachweis | CX9020 mit TwinCAT 3.1 `4024.65`, Windows-Projekt mit XAE `4024.79` und Zielplattform `TwinCAT CE7 (ARMV7)` |
| SPS-Runtime | AMS-Port `851`, Zustand `Run` |
| EtherCAT | Master `5.75.145.248.2.1`, sieben Klemmen in `Operational` |
| Live per ADS gelesen | 26 Anwendungssymbole im `Run`. `MAIN.EtherCATSlaveCount = 7` und `MAIN.WcState = FALSE`. |
| Schreiben | Der Integrationstest schreibt `BOOL` und `INT` im ADS-Simulator und liest beide zurück. Ein Schreibtest am CX9020 steht aus. |
| Windows-Arbeit | Die Zuordnung der bestehenden 26 SPS-Symbole wurde mit der Projektdatei abgeglichen. ROSmini hat alle 26 unabhängig per ADS gelesen. Die gemeinsame Schrittmotorsteuerung steht noch aus. |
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

Die Richtung stammt aus den ADS-Prozessabbildern. Die bestätigten PDO-Verknüpfungen stehen unter «Rückmeldung aus Windows». Für einen ADS-Schreibtest ohne Betätigung der Anlage eignet sich eine ausdrücklich dafür vorgesehene, unverknüpfte SPS-Variable.

## EL7062, Live-Prüfung am 09.12.2026

Die zweikanalige EL7062 auf EtherCAT-Adresse `1001` war in `Operational`. Die direkte CoE-Abfrage der Klemme lieferte für beide Kanäle den aktiven Modus `8` (Cyclic Synchronous Position, CSP) und das Statuswort `0x0060`. Bit 6 meldet **Switch on disabled**, Bit 2 (**Operation enabled**) ist aus. [Beckhoff-Objektverzeichnis und Statuswort](https://infosys.beckhoff.com/content/1033/el7062/17070217355.html)

| Kanal | ADS-SPS-Eingänge auf Port 851 | Direkt über EtherCAT-AMS-Port 1001 | Gelesene Werte |
| --- | --- | --- | --- |
| 1 | `GVL_IO.udiStepper1Position` (`UDINT`), `GVL_IO.uiStepper1Statusword` (`UINT`), `GVL_IO.diStepper1FollowingError` (`DINT`) | `6010:01` Statuswort, `6010:03` Betriebsart | Position roh `0`, Statuswort `0x0060`, Schleppfehler roh `0`, Betriebsart `8` |
| 2 | `GVL_IO.udiStepper2Position` (`UDINT`), `GVL_IO.uiStepper2Statusword` (`UINT`), `GVL_IO.diStepper2FollowingError` (`DINT`) | `6110:01` Statuswort, `6110:03` Betriebsart | Position roh `0`, Statuswort `0x0060`, Schleppfehler roh `0`, Betriebsart `8` |

Die SPS-Runtime veröffentlicht aktuell keine Stepper-Befehlssymbole. ADS-Statusabfragen an die dokumentierten NC-Ports `500` und `501` ergaben `0x6` (Ziel-Port nicht gefunden). Gemessen wurde ausschließlich lesend. [Beckhoff-ADS-Ports](https://infosys.beckhoff.com/content/1031/tc3_grundlagen/116159883.html)

## Windows-Auftrag für die gemeinsame Schrittmotorsteuerung

Die beiden EL7062-Kanäle bilden für die Bedienung **einen Antrieb**. Sie erhalten denselben Geschwindigkeitssollwert und starten und stoppen gemeinsam. Der Start- und der Stoppbefehl werden jeweils im selben SPS-Zyklus an beide Kanäle ausgegeben. Die Istgeschwindigkeiten werden weder miteinander verglichen noch nachgeregelt. Diagnosewerte bleiben pro Motor lesbar.

1. **Achszuordnung und Runtime prüfen.** In TwinCAT XAE das vorhandene Projekt für `CX-4B91F8` öffnen. EL7062 an Adresse `1001` mit beiden Kanälen, Firmware, aktiven PDOs, exaktem Build, Zielplattform und Lizenzstatus prüfen. Bei verfügbarer NC-PTP-Runtime beide Kanäle mit je einer Achse derselben NC-Task und die beiden SPS-Achsreferenzen mit diesen Achsen verknüpfen. Falls NC nicht verfügbar ist, `Tc3_DriveMotionControl` als Variante für die konkrete EL7062-Firmware und die installierte CX9020-Runtime prüfen. Den gewählten Pfad dokumentieren. [TwinCAT-NC-Einbindung](https://infosys.beckhoff.com/content/1031/el7062/16497935243.html) · [Drive Motion Control](https://infosys.beckhoff.com/content/1031/el7062/16497196939.html)
2. **Beide Achsen in derselben zyklischen SPS-Task ansteuern.** Den gemeinsamen Sollwert beim Start einmal übernehmen und beiden Achsen in derselben Einheit mit gemeinsamem Beschleunigungs- und Bremsprofil mitgeben. Die Kanalrichtung passend zur Mechanik konfigurieren. Die Startflanke nur annehmen, wenn beide Kanäle bereit sind, und beide Startbefehle im selben Zyklus auslösen. Den normalen Halt im selben Zyklus für beide anfordern. Wenn ein Kanal den Start ablehnt oder im Lauf mit Fehler ausfällt, den anderen anhalten und den betroffenen Kanal melden. Einen erneuten Start nur auf einen neuen Bedienbefehl auslösen. Falls Sollwertwechsel während der Fahrt unterstützt werden, den neuen Wert im selben Zyklus an beide Achsen übernehmen. [Beckhoff zu Geschwindigkeitsfahrt](https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70102411.html) · [Beckhoff zum normalen Halt](https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70107019.html)
3. **Eine gemeinsame ADS-Schnittstelle veröffentlichen.** Einen Geschwindigkeitssollwert und ein gemeinsames Start-/Stoppsignal bereitstellen. Als Schnittstellenvorschlag dienen `GVL_STEPPER.fVelocitySetpoint` (`LREAL`) und `GVL_STEPPER.bRunRequest` (`BOOL`). Den Sollwert vor der Startflanke schreiben, mit `TRUE` starten und mit `FALSE` beide Kanäle anhalten. Beim SPS-Start ist die Anforderung aus. Rückmeldungen für Bereitschaft beider Achsen, gemeinsamen Lauf, Stillstand beider Achsen und Fehler je Kanal veröffentlichen. Die bestehenden sechs Diagnosesymbole weiterführen. Namen, Typen, Richtung, Einheit, zulässigen Sollwertbereich und AMS-Port in die Rückmeldung eintragen. Die Schnittstelle erhält keine Einzelbefehle für Kanal 1 oder 2.
4. **Bauen, prüfen und zurückmelden.** Im Projekt für das konkrete Ziel bauen. In TwinCAT online oder im Trace nachweisen, dass beide Achsen denselben Sollwert erhalten, Start und Stopp jeweils im selben SPS-Zyklus ausgelöst werden und Stillstand erst bei beiden angehaltenen Achsen gemeldet wird. Auch prüfen, dass ein abgelehnter Start keinen dauerhaften Einzellauf hinterlässt. Beim freigegebenen Fahrtest mit dem Bediener beobachten, ob beide Motoren zusammen anlaufen und anhalten. Projektstand, Kanal-PDOs, Achsreferenzen, ADS-Schnittstelle und Prüfergebnis hier festhalten.

## Offen auf Windows in TwinCAT

1. **EL7062-Steuerung im Projekt ergänzen.** Die Windows-Rückmeldung bestätigt eine `PlcTask` mit 10 ms und keine NC-Task. Drive Motion Control ist der zu prüfende Pfad ohne NC. Beckhoff nennt für die EL7062 mindestens TwinCAT 3.1 Build `4024.7`. Die auf XAE installierte Bibliothek `Tc3_DriveMotionControl 3.0.16.0` im bestehenden Projekt für `TwinCAT CE7 (ARMV7)` einbinden und die gemeinsame Steuerung vor der Zielaktivierung für diese Plattform bauen. Die DMC-PDO-Zuordnung für beide Kanäle und den Erhalt der vorhandenen Diagnose-Schnittstelle im Projekt prüfen. [Beckhoff-DMC-Anforderungen](https://infosys.beckhoff.com/content/1033/el7062/16495236747.html) · [TwinCAT-DMC-Inbetriebnahme](https://infosys.beckhoff.com/content/1033/el7062/16497196939.html)
2. **Zuordnung der Lichtschranken abschließen.** Je Lichtschranke einen Signalwechsel beobachten und den physischen Kanal dem vorhandenen `GVL_IO.DI_*`-Symbol zuordnen.
3. **Steuerungsstand zurückmelden.** Projektstand, Build-Ergebnis, aktive Zuordnung und gemeinsame ADS-Symbole dokumentieren. Aktivierung und Fahrtest mit dem Bediener abstimmen. Im Trace den gleichen Sollwert und die Start-/Stoppbefehle im selben SPS-Zyklus nachweisen.

## Rückmeldung aus Windows

### Prüfung am 09.12.2026 unter Windows

Geprüft wurde `BiBaZuMiniTest2/BiBaZuMiniTest.sln` mit XAE `3.1.4024.79`, Projektplattform `TwinCAT CE7 (ARMV7)` und SPS-Projekt `Untitled1`. Das vorhandene Projekt ließ sich lokal ohne SPS-Compilerfehler bauen. Der CX9020 lief mit Runtime `3.1.4024.65` und SPS-Port `851` im Zustand `Run`.

Alle aufgeführten Verknüpfungen stammen aus der Projektdatei. Die 26 ADS-Werte wurden um 06:18:17 Uhr (UTC+01:00) direkt am CX9020 gelesen. Die zwei Lichtschranken sind erst nach einem beobachteten Signalwechsel einzelnen physischen Kanälen zuzuordnen. Die Ausgangswerte sind Abbilder der SPS und kein Nachweis einer Betätigung. Für diese Prüfung wurden ausschließlich Lesezugriffe ausgeführt.

Die EL7062 an Adresse `1001` meldete per CoE Hardware `03`, Firmware `02` und Revision `0x00100000`. Beide Kanäle meldeten Betriebsart `8` und Statuswort `0x0060`. Im Projekt gibt es eine `PlcTask` mit 10 ms und keine NC-Task. Online waren `TC1000`, `TC1100` und `TC1200` sichtbar. Die NC-Ports `500` und `501` meldeten ADS-Fehler `0x6`. Für eine Umsetzung ohne NC kommt `Tc3_DriveMotionControl` infrage. Version `3.0.16.0` ist in XAE installiert. Der vorhandene CSP-PDO-Satz müsste dafür auf die DMC-Konfiguration umgestellt und beide Kanäle passend zur Mechanik parametriert werden. Die SPS- und Achskonfiguration für die gemeinsame Schrittmotorsteuerung wartet auf die Freigabe des geänderten Arbeitsumfangs. [Beckhoff zu DMC-PDO-Sätzen und Firmware](https://infosys.beckhoff.com/content/1033/el7062/16495250059.html) · [Beckhoff zur DMC-Inbetriebnahme](https://infosys.beckhoff.com/content/1033/el7062/16497196939.html)

| Klemme | Kanal und PDO | Richtung | Typ | AMS-Port | ADS-Symbol oder `IGrp` und `IOffs` | Nachweis |
| --- | --- | --- | --- | --- | --- | --- |
| Device 1 (EtherCAT) | Master-Prozessabbild, «Inputs / SlaveCount» | Eingang | `UINT` | `851` | `MAIN.EtherCATSlaveCount` | ADS `7` |
| `1001` EL7062 | «FB Position Channel 1 / Position» `0x1A00`, `0x6000:11` | Eingang | `UDINT` | `851` | `GVL_IO.udiStepper1Position` | ADS `0` |
| `1001` EL7062 | «DRV Statusword Channel 1 / Statusword» `0x1A01`, `0x6010:01` | Eingang | `UINT` | `851` | `GVL_IO.uiStepper1Statusword` | ADS `0x0060` |
| `1001` EL7062 | «DRV Following error actual value Channel 1 / Following error actual value» `0x1A06`, `0x6010:06` | Eingang | `DINT` | `851` | `GVL_IO.diStepper1FollowingError` | ADS `0` |
| `1001` EL7062 | «FB Position Channel 2 / Position» `0x1A80`, `0x6100:11` | Eingang | `UDINT` | `851` | `GVL_IO.udiStepper2Position` | ADS `0` |
| `1001` EL7062 | «DRV Statusword Channel 2 / Statusword» `0x1A81`, `0x6110:01` | Eingang | `UINT` | `851` | `GVL_IO.uiStepper2Statusword` | ADS `0x0060` |
| `1001` EL7062 | «DRV Following error actual value Channel 2 / Following error actual value» `0x1A86`, `0x6110:06` | Eingang | `DINT` | `851` | `GVL_IO.diStepper2FollowingError` | ADS `0` |
| `1002` EL1014 | «Channel 1 / Input» `0x1A00`, `0x6000:01` | Eingang | `BOOL` | `851` | `GVL_IO.DI_1002_01` | ADS `FALSE` |
| `1002` EL1014 | «Channel 2 / Input» `0x1A01`, `0x6010:01` | Eingang | `BOOL` | `851` | `GVL_IO.DI_1002_02` | ADS `FALSE` |
| `1002` EL1014 | «Channel 3 / Input» `0x1A02`, `0x6020:01` | Eingang | `BOOL` | `851` | `GVL_IO.DI_1002_03` | ADS `FALSE` |
| `1002` EL1014 | «Channel 4 / Input» `0x1A03`, `0x6030:01` | Eingang | `BOOL` | `851` | `GVL_IO.DI_1002_04` | ADS `FALSE` |
| `1002` EL1014 | Klemmenstatus, «WcState / WcState» | Eingang | `BOOL` | `851` | `MAIN.WcState` | ADS `FALSE` |
| `1003` EL1014 | «Channel 1 / Input» `0x1A00`, `0x6000:01` | Eingang | `BOOL` | `851` | `GVL_IO.DI_1003_01` | ADS `FALSE` |
| `1003` EL1014 | «Channel 2 / Input» `0x1A01`, `0x6010:01` | Eingang | `BOOL` | `851` | `GVL_IO.DI_1003_02` | ADS `FALSE` |
| `1003` EL1014 | «Channel 3 / Input» `0x1A02`, `0x6020:01` | Eingang | `BOOL` | `851` | `GVL_IO.DI_1003_03` | ADS `FALSE` |
| `1003` EL1014 | «Channel 4 / Input» `0x1A03`, `0x6030:01` | Eingang | `BOOL` | `851` | `GVL_IO.DI_1003_04` | ADS `FALSE` |
| `1004` EL4102 | «Channel 1 / Output» `0x1600`, `0x6411:01` | Ausgang | `INT` | `851` | `GVL_IO.iSetRegulatorPressure` | ADS `0` |
| `1005` EL3164 | «AI Standard Channel 1 / Value» `0x1A00`, `0x6000:11` | Eingang | `INT` | `851` | `GVL_IO.iReadNozzlePressure` | ADS `44` |
| `1005` EL3164 | «AI Standard Channel 2 / Value» `0x1A02`, `0x6010:11` | Eingang | `INT` | `851` | `GVL_IO.iReadNozzleFlow` | ADS `3307` |
| `1005` EL3164 | «AI Standard Channel 3 / Value» `0x1A04`, `0x6020:11` | Eingang | `INT` | `851` | `GVL_IO.iReadRegulatorFeedback` | ADS `156` |
| `1006` EL2004 | «Channel 1 / Output» `0x1600`, `0x7000:01` | Ausgang | `BOOL` | `851` | `GVL_IO.bSetNozzleOn1` | ADS `FALSE` |
| `1006` EL2004 | «Channel 2 / Output» `0x1601`, `0x7010:01` | Ausgang | `BOOL` | `851` | `GVL_IO.bSetNozzleOn2` | ADS `FALSE` |
| `1006` EL2004 | «Channel 3 / Output» `0x1602`, `0x7020:01` | Ausgang | `BOOL` | `851` | `GVL_IO.bSetNozzleOn3` | ADS `FALSE` |
| `1006` EL2004 | «Channel 4 / Output» `0x1603`, `0x7030:01` | Ausgang | `BOOL` | `851` | `GVL_IO.bSetNozzleOn4` | ADS `FALSE` |
| `1007` EL2004 | «Channel 1 / Output» `0x1600`, `0x7000:01` | Ausgang | `BOOL` | `851` | `GVL_IO.bSetNozzleOn5` | ADS `FALSE` |
| `1007` EL2004 | «Channel 2 / Output» `0x1601`, `0x7010:01` | Ausgang | `BOOL` | `851` | `GVL_IO.bSetNozzleOn6` | ADS `FALSE` |

## ROSmini und Kamera-Laptop

- ROSmini hat die 26 Windows-Einträge am 09.12.2026 mit der ADS-Symboltabelle auf AMS-Port `851` abgeglichen. Namen, Typen und Richtungen stimmen vollständig überein. Alle 26 Werte ließen sich lesen. Die physische PDO-Zuordnung stammt aus der unter Windows geprüften Projektdatei.
- Das Kamera-Dashboard lieferte um 14:29:26 AWST alle 26 Werte und sieben EtherCAT-Klemmen in `Operational`. Die aktive Dashboard-Konfiguration enthält alle 26 SPS-Signale. [Dashboard per LAN](http://169.254.171.85:8767/)
- Der lesende ROSmini-Nachtest bestätigte an der EL7062 für beide Kanäle erneut CSP und Statuswort `0x0060`. Die NC-Ports `500/501` sowie die zusätzlich geprüften SPS-Ports `852–854` meldeten `0x6` (Ziel-Port nicht gefunden). Die gemeinsame Befehlsschnittstelle erschien auf Port `851` bisher nicht. [Beckhoff-ADS-Fehlercodes](https://infosys.beckhoff.com/content/1031/tcplclib_tc2_system/374277003.html)

Neue ADS-Symbole nach Bereitstellung lesend prüfen. Anwendungsvariablen für die Rubrik **PLC signals** gehören in `plc-signals.toml`. `source.toml` enthält Zuordnungen für die Klemmenübersicht. Sobald die gemeinsame Schrittmotor-Schnittstelle bestätigt ist, verwendet die lokale Bedienansicht einen Sollwert sowie gemeinsamen Start und Stopp mit Rückmeldung für beide Kanäle. [Hinweise zur Dashboard-Konfiguration](README.md#ea-status-auf-dem-kamera-laptop)

### Plant Overview

Die 3D-Übersicht verwendet die sechs bestehenden Nozzle-Befehlssymbole. Für beide Lichtschranken noch das SPS-Symbol samt Logikpegel bei unterbrochenem Strahl ermitteln und `SICK_GTE6_Left` beziehungsweise `SICK_GTE6_Right` zuordnen. Für die Walzenanimation wird eine lesbare gemeinsame Bewegungsrückmeldung (`BOOL`) aus der Antriebssteuerung benötigt. Das tatsächliche ADS-Symbol und seine Semantik bei der Windows-Rückmeldung eintragen. Die Übersicht zeigt fehlende Rückmeldungen an und kann ihre Effekte mit simulierten Daten darstellen. [Plant Overview](http://169.254.171.85:8767/overview)
