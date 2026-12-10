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
| Windows-Arbeit | Die 26 bestehenden SPS-Symbole sind mit der Projektdatei abgeglichen. Die DMC-Steuerung ist am CX9020 geladen. Ein kurzer Lauf über ROSmini wurde ausgeführt. Der zyklusgenaue Trace und der gespeicherte Projektstand bleiben abzugleichen. |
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

### Regler-Sollwert und Istwert in bar

Lesende Prüfung am 09.12.2026. Der Sollwert `GVL_IO.iSetRegulatorPressure` (`INT`) auf Port `851` war `6969`. Die Rückmeldung `GVL_IO.iReadRegulatorFeedback` (`INT`) war `6994`; direkt auf EL3164 `1005.3`, CoE `6020:11`, lag sie kurz danach bei `7006`. EL4102 `1004.1` meldete Anwenderskalierung aus. EL3164-Kanal 3 meldete vorzeichenbehaftete Darstellung, Anwenderskalierung aus, Herstellerkalibrierung aktiv sowie keine Unter- oder Überbereichsflags. Beide Signale entsprechen in der Standarddarstellung jeweils rund 2,13 V. [Beckhoff zur EL4102](https://infosys.beckhoff.com/content/1033/el41xx/1851316619.html) · [Beckhoff zur EL3164](https://infosys.beckhoff.com/content/1033/el31xx/12061138571.html)

Der Bediener bestätigte den Typ **VPPM-8L-L-1-G14-0L6H-V1N-S1** (Artikel 571294). Festo gibt 0–10 V für den analogen Ein- und Ausgang, 0,06–6 bar geregelten Ausgangsdruck und 0–8 bar Eingangsdruck an. Das Dashboard verwendet `full_scale_bar = 6.0` und akzeptiert Sollwerte von 0 bis 6 bar. Die Umrechnung läuft auf Linux anhand der vorhandenen Analogvariablen. [Festo Artikel 571294](https://www.festo.com/de/de/a/571294) · [Technische Daten](https://ftp.festo.com/Public/PNEUMATIC/SOFTWARE_SERVICE/DataSheet/ZH_CN/571294.pdf#page=1)

## EL7062, Live-Prüfung am 09.12.2026

Die zweikanalige EL7062 auf EtherCAT-Adresse `1001` war in `Operational`. Die direkte CoE-Abfrage der Klemme lieferte für beide Kanäle den aktiven Modus `8` (Cyclic Synchronous Position, CSP) und das Statuswort `0x0060`. Bit 6 meldet **Switch on disabled**, Bit 2 (**Operation enabled**) ist aus. [Beckhoff-Objektverzeichnis und Statuswort](https://infosys.beckhoff.com/content/1033/el7062/17070217355.html)

| Kanal | ADS-SPS-Eingänge auf Port 851 | Direkt über EtherCAT-AMS-Port 1001 | Gelesene Werte |
| --- | --- | --- | --- |
| 1 | `GVL_IO.udiStepper1Position` (`UDINT`), `GVL_IO.uiStepper1Statusword` (`UINT`), `GVL_IO.diStepper1FollowingError` (`DINT`) | `6010:01` Statuswort, `6010:03` Betriebsart | Position roh `0`, Statuswort `0x0060`, Schleppfehler roh `0`, Betriebsart `8` |
| 2 | `GVL_IO.udiStepper2Position` (`UDINT`), `GVL_IO.uiStepper2Statusword` (`UINT`), `GVL_IO.diStepper2FollowingError` (`DINT`) | `6110:01` Statuswort, `6110:03` Betriebsart | Position roh `0`, Statuswort `0x0060`, Schleppfehler roh `0`, Betriebsart `8` |

In dieser früheren CSP-Prüfung veröffentlichte die SPS-Runtime noch keine Stepper-Befehlssymbole. ADS-Statusabfragen an die NC-Ports `500` und `501` ergaben `0x6`. Der DMC-Nachtest steht unter der Windows-Rückmeldung. [Beckhoff-ADS-Ports](https://infosys.beckhoff.com/content/1031/tc3_grundlagen/116159883.html)

## Windows-Auftrag für die gemeinsame Schrittmotorsteuerung

Die beiden EL7062-Kanäle bilden für die Bedienung **einen Antrieb**. Sie erhalten denselben Geschwindigkeitssollwert und starten und stoppen gemeinsam. Der Start- und der Stoppbefehl werden jeweils im selben SPS-Zyklus an beide Kanäle ausgegeben. Die Istgeschwindigkeiten werden weder miteinander verglichen noch nachgeregelt. Diagnosewerte bleiben pro Motor lesbar.

1. **Achszuordnung und Runtime prüfen.** In TwinCAT XAE das vorhandene Projekt für `CX-4B91F8` öffnen. EL7062 an Adresse `1001` mit beiden Kanälen, Firmware, aktiven PDOs, exaktem Build, Zielplattform und Lizenzstatus prüfen. Bei verfügbarer NC-PTP-Runtime beide Kanäle mit je einer Achse derselben NC-Task und die beiden SPS-Achsreferenzen mit diesen Achsen verknüpfen. Falls NC nicht verfügbar ist, `Tc3_DriveMotionControl` als Variante für die konkrete EL7062-Firmware und die installierte CX9020-Runtime prüfen. Den gewählten Pfad dokumentieren. [TwinCAT-NC-Einbindung](https://infosys.beckhoff.com/content/1031/el7062/16497935243.html) · [Drive Motion Control](https://infosys.beckhoff.com/content/1031/el7062/16497196939.html)
2. **Beide Achsen in derselben zyklischen SPS-Task ansteuern.** Den gemeinsamen Sollwert beim Start einmal übernehmen und beiden Achsen in derselben Einheit mit gemeinsamem Beschleunigungs- und Bremsprofil mitgeben. Die Kanalrichtung passend zur Mechanik konfigurieren. Die Startflanke nur annehmen, wenn beide Kanäle bereit sind, und beide Startbefehle im selben Zyklus auslösen. Den normalen Halt im selben Zyklus für beide anfordern. Wenn ein Kanal den Start ablehnt oder im Lauf mit Fehler ausfällt, den anderen anhalten und den betroffenen Kanal melden. Einen erneuten Start nur auf einen neuen Bedienbefehl auslösen. Falls Sollwertwechsel während der Fahrt unterstützt werden, den neuen Wert im selben Zyklus an beide Achsen übernehmen. [Beckhoff zu Geschwindigkeitsfahrt](https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70102411.html) · [Beckhoff zum normalen Halt](https://infosys.beckhoff.com/content/1033/tcplclib_tc2_mc2/70107019.html)
3. **Eine gemeinsame ADS-Schnittstelle veröffentlichen.** Einen Geschwindigkeitssollwert und ein gemeinsames Start-/Stoppsignal bereitstellen. Als Schnittstellenvorschlag dienen `GVL_STEPPER.fVelocitySetpoint` (`LREAL`) und `GVL_STEPPER.bRunRequest` (`BOOL`). Den Sollwert vor der Startflanke schreiben, mit `TRUE` starten und mit `FALSE` beide Kanäle anhalten. Beim SPS-Start ist die Anforderung aus. Rückmeldungen für Bereitschaft beider Achsen, gemeinsamen Lauf, Stillstand beider Achsen und Fehler je Kanal veröffentlichen. Die bestehenden sechs Diagnosesymbole weiterführen. Namen, Typen, Richtung, Einheit, zulässigen Sollwertbereich und AMS-Port in die Rückmeldung eintragen. Die Schnittstelle erhält keine Einzelbefehle für Kanal 1 oder 2.
4. **Bauen, prüfen und zurückmelden.** Im Projekt für das konkrete Ziel bauen. In TwinCAT online oder im Trace nachweisen, dass beide Achsen denselben Sollwert erhalten, Start und Stopp jeweils im selben SPS-Zyklus ausgelöst werden und Stillstand erst bei beiden angehaltenen Achsen gemeldet wird. Auch prüfen, dass ein abgelehnter Start keinen dauerhaften Einzellauf hinterlässt. Beim freigegebenen Fahrtest mit dem Bediener beobachten, ob beide Motoren zusammen anlaufen und anhalten. Projektstand, Kanal-PDOs, Achsreferenzen, ADS-Schnittstelle und Prüfergebnis hier festhalten.

## Offen auf Windows in TwinCAT

1. **DMC-Antrieb in Betrieb nehmen.** Der Build, die aktive PDO-Zuordnung und die Online-Bereitschaft beider Achsen sind bestätigt. Die physischen Kanalrichtungen, Motorparameter und den Stand der Projektfreigabe mit dem Bediener abgleichen. [TwinCAT-DMC-Inbetriebnahme](https://infosys.beckhoff.com/content/1031/el7062/16497196939.html)
2. **Signalflanken bei Bedarf im Trace aufzeichnen.** Die Betreiberzuordnung der Lichtschranken ist im Abschnitt „Plant Overview“ eingetragen.
3. **Fahrtest zurückmelden.** Den folgenden Ablauf verwenden und die Ergebnisse unter „Rückmeldung aus Windows“ eintragen.

## Fahrtest der beiden Schrittmotoren

**Lesender Vorabcheck, 09.12.2026 um 15:20 AWST.** Der CX9020 ist in `Run`, die EL7062 ist in DMC (`0x83`) und `MAIN.bBusValid` meldet `TRUE`. `GVL_STEPPER.bConfigured`, `bBothReady`, `bRunRequest` und `bBothStopped` melden `FALSE`. Die laufende SPS meldet `fMaxVelocity = 1000` Motor-U/min. Beide Richtungsparameter `GVL_DMC.cDirection1` und `cDirection2` sind `+1`. Beide Rampen betragen 250 Motor-U/min/s. Die physischen Kanalrichtungen und der gemeinsame Fahrablauf sind noch ungeprüft.

**Nachprüfung um 16:18 AWST.** `GVL_STEPPER.bConfigured`, `bBothReady` und `bBothStopped` sind jetzt `TRUE`. Beide `MC_Power.Status`-Signale sind `TRUE`, beide Kanalfehler sind `FALSE` und `bRunRequest` ist `FALSE`. `GVL_DMC.cMotionConfigured` liefert am selben Ziel weiterhin `FALSE`. Windows soll bestätigen, wie die Online-Freigabe zustande kam und welcher Stand im Projekt hinterlegt ist. Ein Fahrtest oder Trace wurde bei dieser lesenden Prüfung nicht beobachtet.

**Fahrtest über ROSmini um 16:23 AWST.** Der Bediener bestätigte die Motoren und die Beobachtung vor Ort. ROSmini schrieb auf AMS-Port `851` den Sollwert `+30` Motor-U/min, setzte `bRunRequest` für etwa eine Sekunde und schrieb danach `FALSE`. Die SPS übernahm `30` Motor-U/min. Nach dem Halt wechselten beide `bAtRest`-Rückmeldungen wieder auf `TRUE`. `bBothStopped` war `TRUE`, die beiden Kanalfehler und die Startablehnung blieben `FALSE`. Der Eingangssollwert wurde auf den vorherigen Wert `0` zurückgesetzt.

Die schnellen Abfragen während des Laufs liefen mit der ersten Messmethode in Zeitüberschreitungen. Die beiden Fahrbausteine lieferten in der anschließenden Direktabfrage denselben gespeicherten internen Sollwert `0,5`. Die einmalige Auflösung der Symbole mit anschließendem ADS-Batchread war lesend mit 20 von 20 erfolgreichen Abfragen im Stillstand prüfbar. Der Ablauf der beiden Flanken im selben SPS-Zyklus ist für diesen Fahrtest offen.

**Zweiter Fahrtest über ROSmini um 16:27 AWST.** Beim ersten Fahrtest beobachtete der Bediener bei einem Motor die korrekte Drehung. Beim zweiten Lauf lag die Anforderung mit `+30` Motor-U/min rund drei Sekunden an. Die ADS-Aufzeichnung zeigt die beiden Startbefehle und die beiden Haltbefehle jeweils im gleichen Messwertpaar. Beide Kanäle meldeten denselben Sollwert und denselben Positionszuwachs. Nach dem Halt meldeten beide Kanäle Stillstand ohne Kanalfehler. Der Sollwerteingang wurde wieder auf `0` gesetzt.

Beide Kanäle verwenden laut CoE `8010:64` und `8110:64` den internen Schrittzähler (Wert `16`). Ob sich die zweite Welle tatsächlich gedreht hat, ist anhand der Beobachtung vor Ort zu bestätigen. Die Netzabtastung hatte Lücken. Sie belegt die gemeinsamen Befehle in denselben ADS-Abfragen, lässt aber keine zyklusgenaue Zuordnung der Flanken zu. [Beckhoff zu den Rückmeldungsarten](https://infosys.beckhoff.com/content/1033/el7062/16883046667.html)

1. **Reale Motoren zuordnen.** Die tatsächlich an EL7062-Kanal 1 und 2 angeschlossenen Motoren und deren Parameter in XAE mit dem Bediener abgleichen. Das V28-CAD führt an der fernen unteren Walze `Motor42BL40` als Referenz. Unter der Bezeichnung 42BL40 gibt es auch dreiphasige BLDC-Motoren. Am Typenschild oder anhand der realen Verdrahtung klären, welches Modell eingebaut ist. Die EL7062 unterstützt zweiphasige Schrittmotoren. Wenn tatsächlich ein BLDC an ihr angeschlossen ist, den betroffenen Anschluss vor dem Fahrtest klären. [Beckhoff zu den unterstützten Motoren](https://infosys.beckhoff.com/content/1033/el7062/16284010123.html) · [42BL40-Herstellerbeispiel](https://zjdzmotor.com/en/product_details.html?id=310)
2. **Trace vorbereiten.** In XAE das Ziel `CX-4B91F8` und SPS-Port `851` wählen. Die Signale in der Tabelle unten mit der Task-Abtastzeit von `PlcTask` (10 ms) auf einer gemeinsamen Zeitachse aufzeichnen. Bei einer Start- oder Stoppflanke die beiden Bausteine direkt vergleichen. [Beckhoff zur Scope-ADS-Abtastung](https://infosys.beckhoff.com/content/1033/te13xx_tc3_scopeview/10380004619.html)
3. **Antrieb für den Test bereitstellen.** Bei `bRunRequest = FALSE` die bestätigten Motorparameter und Kanalrichtungen im XAE-Projekt übernehmen. `GVL_DMC.cMotionConfigured` im Projekt auf `TRUE` setzen und den Stand mit dem Bediener auf dem CX9020 laden. Vor der Startflanke online prüfen, dass `bConfigured` und `bBothReady` auf `TRUE` stehen. Bei fehlender Bereitschaft oder einem Kanalfehler den gemeldeten Zustand und beide Fehlernummern aufnehmen.
4. **Kurzen gemeinsamen Lauf prüfen.** In der XAE-Onlineansicht bei `bRunRequest = FALSE` den vor Ort vereinbarten niedrigen Sollwert in `GVL_STEPPER.fVelocitySetpoint` schreiben, zum Beispiel `+30` Motor-U/min. Den akzeptierten Betrag an `fMaxVelocity` prüfen. Mit **Write values** `GVL_STEPPER.bRunRequest` auf `TRUE` schreiben. Beide Motoren sollen gemeinsam in Förderrichtung anlaufen. Zum gemeinsamen Halt `bRunRequest = FALSE` schreiben und `bBothStopped = TRUE` sowie den tatsächlichen Stillstand beider Motoren prüfen. Bei unerwarteter Bewegung den Lauf direkt beenden. [Beckhoff zu Write values](https://infosys.beckhoff.com/content/1033/tc3_plc_intro/2531621771.html)
5. **Ergebnis zurückmelden.** Im Trace müssen die beiden Startflanken und die beiden Haltflanken jeweils im selben SPS-Zyklus liegen. Beide Fahrbausteine müssen denselben Geschwindigkeitssollwert erhalten. Bei einer Ablehnung oder Störung den Fehler und den Halt des anderen Kanals auswerten. Ein erneuter Lauf braucht eine neue steigende Flanke. Trace, Test-Sollwert, Zuordnung und Drehrichtung je Kanal, beobachteten Start und Halt sowie Fehlernummern im Windows-Abschnitt festhalten. Den Versuch mit `bRunRequest = FALSE` und beiden Motoren im Stillstand abschließen.

| Trace | Symbole auf Port `851` |
| --- | --- |
| Bedienanforderung und Sollwert | `bRunRequest`, `fVelocitySetpoint`, `fAppliedVelocity` unter `GVL_STEPPER` |
| Start beider Bausteine | `MAIN.bStartBoth`, `MAIN.fbMove1.Execute`, `MAIN.fbMove2.Execute`, `MAIN.fbMove1.Velocity`, `MAIN.fbMove2.Velocity` |
| Stopp beider Bausteine | `MAIN.bHaltBoth`, `MAIN.fbHalt1.Execute`, `MAIN.fbHalt2.Execute`, `MAIN.bAtRest1`, `MAIN.bAtRest2` |
| Gemeinsame Rückmeldung und Fehler | `bBothReady`, `bBothRunning`, `bBothStopped`, `bStartRejected`, `bChannel1Error`, `bChannel2Error`, `nChannel1ErrorId`, `nChannel2ErrorId` unter `GVL_STEPPER` |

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

### IDS-Kameratrigger, 10.12.2026

**SPS-Trigger bestätigt um 11:06 AWST.** Der ROSmini stellte den IDS-Rekorder auf eine steigende Flanke an `Line0` scharf und pulsierte `GVL_IO.bTriggerCamera` auf EL2004 `1007.3`. ADS bestätigte `TRUE` und den Rückgang auf `FALSE`. Der Rekorder speicherte 151 Bilder in 2,012 Sekunden bei 75,06 fps ohne verworfene Bilder. Die Aufnahme ist als `plc` gekennzeichnet. Der Server liefert das WebM. Der Rekorder ist wieder inaktiv. Für diesen Triggerpfad steht keine TwinCAT-Änderung aus. [SPS-Testaufnahme](http://169.254.171.85:8765/recordings/20261210T030635-0f1e9693/slowmo.webm)

| Klemme | PDO und Kanal | Richtung und Typ | ADS-Symbol | Nachweis |
| --- | --- | --- | --- | --- |
| `1007` EL2004 (zweite EL2004) | Kanal 3, `0x1602`, `0x7020:01` | Ausgang, `BOOL` | Port `851`, `GVL_IO.bTriggerCamera` | TwinCAT-Projektverknüpfung, live `FALSE` bei SPS in `Run` |
| `1007` EL2004 | Kanal 4, `0x1603`, `0x7030:01` | Ausgang, `BOOL` | Port `851`, `GVL_IO.bTriggerLights` | TwinCAT-Projektverknüpfung, live `FALSE` |

Kanal `1006.3` steuert Düse 3. Nach der USB-Freigabe für das Rekorderkonto durch den Bediener ließ sich die IDS auf eine steigende Flanke an `Line0` scharfstellen. Der Softwaretrigger lieferte 150 Bilder in 1,998 Sekunden ohne Aussetzer. Der Einzelimpuls über ADS lieferte keine Aufnahme. Bei einem zweiten Impuls wurden `TRUE` und danach `FALSE` am SPS-Symbol zurückgelesen. Der direkte IDS-Eingang blieb bei 1.519 Abfragen auf `FALSE`. EL2004 `1007` meldete `Operational`.

Verdrahtung zwischen der zweiten EL2004 und der IDS. Beckhoff führt Ausgang 3 an Klemmstelle 4 und 0 V an Klemmstelle 3. Der optogekoppelte Kameraeingang liegt laut IDS-Datenblatt an Hirose-Pin 7 (+) und 4 (−). Für Windows bleibt die dokumentierte PDO-Zuordnung Grundlage für den Vergleich mit der online aktiven Konfiguration. [Beckhoff-Klemmenbelegung](https://infosys.beckhoff.com/content/1033/el20xx_el2124/1636424587.html) · [IDS-Anschlussbelegung](https://en.ids-imaging.com/IDS/datasheet_pdf.php?sku=AB02780#page=2)

**Nachtest nach korrigierter Verkabelung.** Der IDS-Rekorder war auf `Line0` scharf. ADS bestätigte den SPS-Impuls per Rücklesen von `TRUE` und danach `FALSE`. Die IDS zeichnete keine Aufnahme auf. Bei einem weiteren Impuls blieben der optogekoppelte Eingang `Line0` und die Pegelmaske `LineStatusAll` in 1.339 direkten Abfragen unverändert. EL2004 `1007` meldete `Operational`. Ein direkter CoE-Leseversuch von `7020:01` lieferte ADS `0xD`. Der Kameraausgang steht wieder auf `FALSE`, der Rekorder ist inaktiv.

**IDS-Aufnahme beim Software-Druckluftimpuls.** Die lokale Plant Overview bietet **Record with IDS** für **Trigger pulse**. Der ROSmini stellt die IDS auf `Line0` scharf, sendet eine Flanke über `GVL_IO.bTriggerCamera` und übergibt den Drucklufttrigger an `GVL_PULSE`, sobald die Aufnahme läuft. Die Schnittstelle auf ADS-Port `851` bleibt unverändert. Wenn künftig ein SPS-Eingang beide Aktionen auslösen soll, braucht der TwinCAT-Baustein eine mit dem Preset übernommene Kameraoption. Die Kamera-Flanke soll vor der Ventilöffnung im Trace erscheinen. Für die spätere Umstellung den Kameraausgang zentral im zyklischen Baustein schreiben und den direkten ROSmini-Schreibpfad entsprechend ablösen.

## ROSmini und Kamera-Laptop

- ROSmini hat die 26 Windows-Einträge am 09.12.2026 mit der ADS-Symboltabelle auf AMS-Port `851` abgeglichen. Namen, Typen und Richtungen stimmen vollständig überein. Alle 26 Werte ließen sich lesen. Die physische PDO-Zuordnung stammt aus der unter Windows geprüften Projektdatei.
- Das Kamera-Dashboard lieferte um 14:29:26 AWST alle 26 Werte und sieben EtherCAT-Klemmen in `Operational`. Die aktive Dashboard-Konfiguration enthält alle 26 SPS-Signale. [Dashboard per LAN](http://169.254.171.85:8767/)
- Beim früheren CSP-Nachtest meldeten beide Kanäle das Statuswort `0x0060`. Die NC-Ports `500/501` sowie die zusätzlich geprüften SPS-Ports `852–854` meldeten `0x6` (Ziel-Port nicht gefunden). Port `851` zeigte zu diesem Zeitpunkt die bisherigen 26 Symbole. [Beckhoff-ADS-Fehlercodes](https://infosys.beckhoff.com/content/1031/tcplclib_tc2_system/374277003.html)

### DMC-Build und aktiver Stand, 09.12.2026

Windows meldete einen erfolgreichen Build von `BiBaZuMiniTest2/BiBaZuMiniTest.sln` mit XAE `4024.79` für **Release | TwinCAT CE7 (ARMV7)**. Die 10-ms-`PlcTask` verwendet `Tc3_DriveMotionControl 3.0.16.0` ohne NC. XAE bestätigte zwölf neue und 26 bestehende Verknüpfungen.

| Kanal | SPS-Referenz | DMC-PDO Eingang | DMC-PDO Ausgang |
| --- | --- | --- | --- |
| 1 | `GVL_DMC.Axis1` | `0x1A60`, 512 Bit | `0x1660`, 320 Bit |
| 2 | `GVL_DMC.Axis2` | `0x1AE0`, 512 Bit | `0x16E0`, 320 Bit |

Der ROSmini-Nachtest bestätigte beide Kanäle in DMC (`0x83`) und die EL7062 in `Operational`. CoE meldete auf `1C12` die beiden DMC-Ausgangs-PDOs und auf `1C13` beide DMC-Eingangs-PDOs sowie `0x1A00/01/06` und `0x1A80/81/86` weiter für die bisherigen Diagnosen. `MAIN.WcState = FALSE` und die SPS auf AMS-Port `851` ist in `Run`. [Beckhoff-PDO-Verzeichnis](https://infosys.beckhoff.com/content/1033/el7062/16882969995.html)

| ADS-Symbole unter `GVL_STEPPER` | Typ | Funktion und Live-Befund |
| --- | --- | --- |
| `fVelocitySetpoint`, `bRunRequest` | `LREAL`, `BOOL` | Gemeinsamer Sollwert mit Vorzeichen in Motor-U/min und gemeinsamer Start/Stopp. Sollwert `0`, Anforderung `FALSE`. |
| `fAppliedVelocity`, `fMaxVelocity` | `LREAL` | Übernommener Sollwert `0`, aktuelle Obergrenze `1000 U/min`. |
| `bConfigured`, `bBothReady`, `bBothRunning`, `bBothStopped` | `BOOL` | Inbetriebnahmestand, gemeinsame Bereitschaft, gemeinsamer Lauf und bestätigter Stillstand. Alle vier `FALSE`. |
| `bStartRejected`, `bChannel1Error`, `bChannel2Error` | `BOOL` | Startablehnung und Fehler je Kanal. Alle `FALSE`. |
| `nChannel1ErrorId`, `nChannel2ErrorId` | `UDINT` | Beide Fehlernummern `0`. |

Die Windows-Logik übernimmt den Sollwert beim Start und verwendet für beide Motoren 250 U/min/s zum Beschleunigen und Bremsen. Aus dem Windows-Bericht stammt eine geplante Obergrenze von 1600 U/min. Die tatsächlich gelesenen CoE-Nenndrehzahlen `8011:2E` und `8111:2E` betragen je 1000 U/min. `GVL_DMC.cMotionConfigured` ist `FALSE`. Für den Fahrnachweis stehen `MAIN.bStartBoth`, `MAIN.bHaltBoth` und `GVL_STEPPER.fAppliedVelocity` im Trace zur Verfügung. Die Live-Prüfung war lesend. [Beckhoff zur Nenndrehzahl](https://infosys.beckhoff.com/content/1033/el7062/16576158091.html)

Anwendungsvariablen für die Rubrik **PLC signals** gehören in `plc-signals.toml`. `source.toml` enthält Zuordnungen für die Klemmenübersicht. [Hinweise zur Dashboard-Konfiguration](README.md#ea-status-auf-dem-kamera-laptop)

### Plant Overview

Die Windows-Lösung liegt unter [`TwinCAT/BiBaZuMiniTest.sln`](TwinCAT/BiBaZuMiniTest.sln). Die zum Start der 3D-Ansicht benötigten V30-Webdateien liegen im selben Repository unter `web/plant/assets/`.

**V30 am 10.12.2026.** Plant Overview nutzt die Home-Geometrie aus `BiBaZu_Conveyor_V30_NozzleAlign_CharucoTop`. Die Düsenreihen folgen den Schlitzen im CAD. Die beiden ChArUco-Halter sitzen auf der oberen hinteren Schiene. Die Profile erscheinen in Aluminiumoptik, die Walzen in Dunkelgrau, die Walzenhalter in Hellgrau und beide PTFE-Flächen in Weiß. Der Browser hat die Einzelmarkierung von Ventil und Düse im Demo-Modus bestätigt. Die V30-Ansicht ist auf ROSmini und Kamera-Laptop installiert. Sensorpunkte, Walzenachsen und Ventilzuordnung wurden mit den bisherigen Interaktionsdaten abgeglichen.

**Lichtschranken und ChArUco am 10.12.2026.** Blick auf die Rutschenebene. Die Betreiberzuordnung ist links EL1014 `1002.2`, PDO `0x1A01` / `0x6010:01`, `GVL_IO.DI_1002_02`. Rechts ist EL1014 `1002.1`, PDO `0x1A00` / `0x6000:01`, `GVL_IO.DI_1002_01`. Beide sind `BOOL`-Eingänge auf ADS-Port `851`. Beide Symbole wurden live als `TRUE` gelesen. Bei der aktuellen Nutzung des Bauteils als Reflektor bedeutet `FALSE` Bauteil erkannt (grau) und `TRUE` kein Bauteil (rot). Eine fallende Flanke entspricht dem Einsetzen eines Bauteils für ein Hardware-Preset. Das Referenzfoto identifiziert Board A links und Board B rechts mit einer Drehung um 180°.

Die Kachel **Regulator pressure** neben dem 3D-Modell zeigt `GVL_IO.iReadRegulatorFeedback` (EL3164 `1005.3`) als Istwert in bar und `GVL_IO.iSetRegulatorPressure` (EL4102 `1004.1`) als Sollwert. Beide Werte kommen aus der bestehenden Statusabfrage auf ADS-Port `851`. Die Ansicht ist lesend.

**Windows-Auftrag für Druckluftimpulse, 09.12.2026.** ROSmini und Kamera-Dashboard sind für eine SPS-seitig getaktete Impulsfunktion mit Software- oder Eingangstrigger, Verzögerung in Millisekunden und Ventilmaske vorbereitet. In TwinCAT `GVL_PULSE` und den zyklischen Baustein implementieren, die gemeinsame Ausgangslogik integrieren und den Zeitablauf prüfen. [Vollständiger Windows-Auftrag mit Typen, I/O-Zuordnung und Abnahme](TWINCAT_DRUCKLUFTIMPULS.md)

**Live-Nachtest um 19:07 AWST.** ADS-Port `851` liefert `GVL_PULSE` Version `1` mit lesbaren Status- und Konfigurationssymbolen. Beide Dashboards melden **Idle**, Request und Ack `0`, effektive Ausgangsmaske `0`, Abschlusszähler `0`. Die SPS meldet `1–1000 ms` Dauer und `0–1000 ms` Verzögerung als Parametrierbereich. Der reale Impulsablauf und seine Zeiten stehen separat zur Prüfung an.

**Softwaretrigger in der GUI.** **Trigger pulse** sendet einen Einzelbefehl und bleibt sofort verfügbar. Die Prüfung weiterer Trigger erfolgt weiter in der SPS. Für Einstellungen, Scharfschalten und Abbruch liest die GUI wie bisher die Quittierung.

Die 3D-Übersicht verwendet die sechs bestehenden Nozzle-Befehlssymbole. Die Lichtschranken verwenden die oben dokumentierte Zuordnung. Der Walzenstatus und die Animation folgen dem gemeinsamen Befehl `GVL_STEPPER.bRunRequest`. Die Übersicht zeigt den zuletzt übernommenen Drehzahlsollwert und meldet Kanalfehler mit Fehlercode. Die Förderanwendung benötigt für diese Anzeige keine Positionswerte. [Plant Overview](http://169.254.171.85:8767/overview)

**V29-Pneumatik am 09.12.2026.** Das Home-Modell enthält sechs Lechler-Düsen (`Lechler_Nozzle_2` bis `Lechler_Nozzle_7`) und den Ventilbank-Körper `Valve_Bank_61x32`. Positionen der zwei Sensoren und vier Walzen stimmen mit V28 überein. Die vorhandenen `BOOL`-Befehle `GVL_IO.bSetNozzleOn1` bis `GVL_IO.bSetNozzleOn6` auf ADS-Port `851` färben die Ventile von unten nach oben einzeln ein. Die Einteilung folgt den sechs Anschlussmitten im CAD. Die Düsen folgen standardmäßig der CAD-Reihenfolge. Die reale Schlauchzuordnung durch die Bedienung abgleichen und bei Bedarf die Düsenreihenfolge in `plant/signals.json` eintragen. In **Demo** und mit simulierten Live-Werten geprüft. [Signalzuordnung](README.md#live-signale-zuordnen)

Die [lokale Plant Overview](http://127.0.0.1:8768/overview) bietet einen gemeinsamen Regler von 0 bis 100 U/min, **Reverse** und **Start both / Stop both**. Ein Start schreibt den bestätigten vorzeichenbehafteten Sollwert auf `GVL_STEPPER.fVelocitySetpoint` und fordert anschließend den gemeinsamen Lauf über `GVL_STEPPER.bRunRequest` an. Stopp setzt diese Anforderung zurück. Der Einzeltest wurde auf Wunsch des Bedieners verworfen.

**Nachprüfung am 09.12.2026.** Um 16:43 AWST meldete die SPS bei zuletzt 5 U/min für Kanal 1 den Fehler `0x4BC3` (ungültige E/A-Daten oder Klemme im Fehlerzustand). Direkt in der EL7062 meldete Kanal 1 in `6060:37` den Fehler `0x840C`, Kanal 2 in `6160:37` den Wert `0`. Beckhoff bezeichnet `0x840C` bei seinen Motorklemmen als **Motor not connected**. Der Bediener bestätigte einen nicht vollständig eingesteckten Motorstecker und quittierte die Störung nach dem Einstecken. [Beckhoff-SPS-Fehlercodes](https://infosys.beckhoff.com/content/1031/tc3ncerrcode/513151243.html) · [Beckhoff zum Motorklemmen-Code](https://infosys.beckhoff.com/content/1033/elm72xx/17733250571.html)

Um 16:51 AWST meldeten beide Kanäle direkt `0x8105` (**PD-Watchdog**). Die SPS meldete für beide Kanäle `0x4BC3`, `bRunRequest = FALSE`, `bBothStopped = FALSE` und `fAppliedVelocity = 0`. Um 16:52 AWST war die EL7062 in **Operational** und die SPS meldete weiterhin die Kanalfehler. Beide Dashboards geben die SPS-Fehler mit `0 rpm` aus. In TwinCAT steht die Prüfung der EL7062-Diagnosehistorie und des EtherCAT-Ereignisprotokolls zum Watchdog an. Die Prüfung auf ROSmini war lesend. [Beckhoff-EL7062-Diagnose, S. 71](https://download.beckhoff.com/download/Document/io/ethercat-terminals/el7062_de.pdf#page=71)

Um 16:52:47 AWST meldeten beide Fehlerregister der EL7062 den Wert `0`. Bei der Folgeprüfung um 16:53 AWST war der E/A-Dienst auf ADS-Port `300` in **Run** (Zustand `5`). ADS-Port `851` meldete Zustand `0`, und `GVL_STEPPER.bRunRequest` war mit ADS `0x710` nicht verfügbar. Beide GUIs zeigten **Run command unavailable**. Als Nächstes in TwinCAT den Zustand der PLC-Runtime auf Port `851` und die geladenen `GVL_STEPPER`-Symbole prüfen. Nach deren Rückkehr kann ROSmini die gemeinsame Startfreigabe lesend bestätigen.

**Erneute Prüfung am 09.12.2026 um 16:55 AWST.** Nach dem vom Bediener bestätigten erneuten Start des TwinCAT-Projekts meldete ADS-Port `851` Zustand `5` (**Run**). Die EL7062-Fehlerregister `6060:37` und `6160:37` lieferten beide `0`. Die SPS meldete beide Kanäle bereit und stillstehend, ohne Fehler. Um 16:56:31 AWST zeigten beide GUIs **Run command off** und zuletzt 4 U/min als übernommenen Sollwert. In der lokalen Bedienansicht war **Start both** nach der Wahl einer Drehzahl verfügbar. Die Prüfung erfolgte lesend.

**Fahrbefehl ohne beobachtete Drehung am 09.12.2026 um 16:58–17:00 AWST.** Der Bediener meldete, dass sich keiner der beiden Motoren sichtbar bewegt. Die SPS übernahm den Sollwert 4 Motor-U/min, `bRunRequest` und `bBothRunning` standen auf `TRUE`, `bBothStopped` auf `FALSE`. Beide `MC_Power.Status` und `MAIN.bBusValid` waren `TRUE`. Die SPS meldete weder eine Startablehnung noch einen Kanalfehler. `MC_MoveVelocity.InVelocity` war bei beiden Kanälen `FALSE`.

Direkt an der EL7062 waren beide DMC-Kanäle auf `Enable = TRUE` und meldeten `Ready`, `Moving positive` sowie Fehlercode `0`. `6060:32` und `6160:32` zeigten jeweils den Rohsollwert `40`, die Sollpositionen `6060:31` und `6160:31` stiegen. Istgeschwindigkeit und Istposition (`:35` und `:36`) blieben bei mehreren Stichproben auf beiden Kanälen `0`. Die Klemme meldete etwa 24 V Zwischenkreisspannung und die Motorparameter auf beiden Kanälen je 1.500 mA Nenn- und Konfigurationsstrom. Beide verwenden den internen Zähler (`8010:64` und `8110:64` je `16`, Encoder-Typ je `0`). [Beckhoff zu den DMC-Prozessdaten](https://infosys.beckhoff.com/content/1033/el7062/17070217355.html) · [Beckhoff zu den Motorparametern](https://infosys.beckhoff.com/content/1033/el7062/16883046667.html)

Windows soll den geladenen Projektstand und die beiden DMC-Achszuordnungen mit der Vor-Ort-Beobachtung abgleichen. Bei genau dieser Abweichung Freigabe, Soll- und Istgeschwindigkeit im TwinCAT-Trace erfassen und Motorverdrahtung, realen Motortyp sowie mechanischen Antrieb vor Ort abgleichen. ROSmini hat ausschließlich gelesen.
