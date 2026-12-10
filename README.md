# MiniBaZuUWA ADS

Die C++20-Bibliothek `MiniBaZuUWA::ads` und das Kommandozeilenprogramm `minibazu-ads` verbinden einen Linux-Rechner mit dem TwinCAT-ADS-Router. Der Treiber liest das EtherCAT-Inventar und kann auf typisierte Eingänge und Ausgänge einer TwinCAT-E/A-Task oder SPS-Runtime zugreifen. Wiederholte Bibliotheksaufrufe nutzen eine bestehende ADS-Verbindung. `read_many()` fasst die Signalwerte in einem ADS-Sammelaufruf zusammen, nachdem die Symbol-Handles aufgelöst sind.

Die Windows-Lösung steht in [TwinCAT/BiBaZuMiniTest.sln](TwinCAT/BiBaZuMiniTest.sln). Die SPS-Schnittstellen und der geprüfte Anlagenstand stehen in der [TwinCAT-Austauschdatei](TWINCAT_AUSTAUSCH.md).

## Bauen und testen

Benötigt werden CMake ab 3.24, ein C++20-Compiler und Git. Die Tests verwenden Python 3. CMake lädt einen festgelegten Stand der offiziellen [Beckhoff AdsLib](https://github.com/Beckhoff/ADS). Für einen Offline-Build kann `-DFETCHCONTENT_SOURCE_DIR_BECKHOFF_ADS=/pfad/zum/ADS-checkout` angegeben werden. Mit `-DBUILD_TESTING=OFF` lässt sich der Treiber ohne Python bauen.

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build --output-on-failure
```

Der Test startet eine simulierte AMS/TCP-Gegenstelle auf `127.0.0.42:48898`. Er prüft Inventar, symbolischen und direkten Zugriff, Sammelabfragen, Fehler und Schreibzugriffe mit Rücklesen.

## CX9020 vom ROSmini aus abfragen

```bash
target=(--host 10.77.18.2 --local-net-id 10.77.18.1.1.1 --net-id 5.75.145.248.1.1)
build/minibazu-ads "${target[@]}" inventory
build/minibazu-ads "${target[@]}" --port 300 state
```

`inventory` liest die projektierten Teilnehmer und ihren Link- und EtherCAT-Zustand am I/O Server und EtherCAT-Master. Die Ausgabe enthält die EtherCAT-Adresse, Produktcode und Revision. Beckhoff dokumentiert die [ADS-Identitäts- und Zustandsabfragen am EtherCAT-Master](https://infosys.beckhoff.com/content/1033/tcsystemmanager/1089026187.html).

### Direkt gemessene EL3164-Rohwerte

Die EL3164 an Adresse `1005` liefert ihre vier Analogwerte per CoE. Für diesen Zugriff wird die AMS Net ID des EtherCAT-Masters verwendet. Das Byte `0x11` im IndexOffset bezeichnet den Subindex des Werts. Die folgende lesende Abfrage funktionierte am CX9020 in der vorhandenen Konfiguration. [Beckhoff-Objektbeschreibung für die Analogwerte](https://infosys.beckhoff.com/content/1033/el31xx/12078195979.html)

```bash
for offset in 0x60000011 0x60100011 0x60200011 0x60300011; do
  build/minibazu-ads --host 10.77.18.2 --local-net-id 10.77.18.1.1.1 \
    --net-id 5.75.145.248.2.1 --port 1005 read i16 "@0xF302:$offset"
done
```

## Prozesswerte in TwinCAT bereitstellen

Die Klemmenkanäle werden in TwinCAT mit einer vorhandenen SPS oder einer E/A-Task mit Prozessabbild verknüpft. Für symbolische Adressen müssen die Task oder SPS Symbole bereitstellen. Für direkte Adressen übernimmt der Client den Port, `IGrp` und `IOffs` aus **ADS Info** der verknüpften Variable. Der Port ist derjenige des Prozessabbilds. Beispiele sind `301` für eine separate E/A-Task und `851` für die erste TwinCAT-3-SPS. [Beckhoff-Beispiel für eine E/A-Task mit Prozessabbild](https://download.beckhoff.com/download/document/automation/twincat3/TF6720_TC3_IoT_Data_Agent_EN.pdf#page=60)

Die folgenden Symbolnamen sind Beispiele für eine SPS-Variablenliste. Nach dem Verknüpfen werden die Namen und der Port aus dem konkreten TwinCAT-Projekt eingesetzt.

```bash
build/minibazu-ads "${target[@]}" --port 851 read bool GVL_IO.DigitalIn1
build/minibazu-ads "${target[@]}" --port 851 read-many bool GVL_IO.DigitalIn1 i16 GVL_IO.AnalogIn1
build/minibazu-ads "${target[@]}" --port 851 write bool GVL_IO.DigitalOut1 true
```

Die CLI unterstützt `bool`, `i8`, `u8`, `i16`, `u16`, `i32`, `u32`, `f32` und `f64`. Die EL1014 und EL2004 verwenden typischerweise `bool`. Für die EL3164 und EL4102 liefert der Treiber den Rohwert der verknüpften Variable. Die Umrechnung in Volt richtet sich nach der konfigurierten Darstellung der Klemme. Die Werte für die EL7062 richten sich nach dem projektierten PDO oder der SPS-Schnittstelle. Die SPS bzw. E/A-Task behält die Verantwortung für zyklische Ausgänge und Antriebssteuerung.

Der Schreibbefehl setzt den Wert im adressierten ADS-Dienst. Ein erfolgreiches ADS-Acknowledgement bestätigt die Annahme des Befehls. Die physische Wirkung hängt von der Projektverknüpfung, dem EtherCAT-Zustand und der Logik der SPS ab. Wähle für ein Signal einen eindeutigen Schreiber, damit ein zweiter zyklischer Schreiber den Wert nicht überschreibt. [EtherCAT-Buszustände](https://infosys.beckhoff.com/content/1033/el2535/1036980875.html)

## Als Bibliothek verwenden

Bindet ein CMake-Projekt diesen Checkout per `add_subdirectory()` ein, kann es gegen `MiniBaZuUWA::ads` linken.

```cpp
#include <minibazuuwa/ads.hpp>

namespace ads = minibazuuwa::ads;

ads::Client io({"10.77.18.2", "10.77.18.1.1.1", "5.75.145.248.1.1", 851});
const ads::Signal input{std::string{"GVL_IO.DigitalIn1"}, ads::Type::boolean};
const ads::Signal output{std::string{"GVL_IO.DigitalOut1"}, ads::Type::boolean, ads::Direction::output};

const bool value = std::get<bool>(io.read(input));
io.write(output, ads::Value{value});
```

`Signal` akzeptiert alternativ `Address{group, offset}`. Ein `Client` bündelt Aufrufe pro Zielport. AdsLib verwendet pro Prozess eine lokale AMS Net ID. Der Client hält aufgelöste Symbol-Handles, prüft deren TwinCAT-Typ und verwirft sie bei einem ADS-Symbolversionsfehler. Nach einer abgebrochenen Verbindung sollte der Aufrufer einen neuen `Client` öffnen. Ein Schreibfehler wird an den Aufrufer gemeldet. Prüfe bei einem Timeout das Ziel, bevor du einen Schreibbefehl erneut sendest. [Beckhoff ADS-Fehlercodes](https://infosys.beckhoff.com/content/1031/tcadsnetref/374277003.html)

## E/A-Status auf dem Kamera-Laptop

Das Dashboard auf `MiniDashasMiniBazuBook` aktualisiert den EtherCAT-Zustand und die vorhandenen Signalwerte ungefähr alle zwei Sekunden. Der ROSmini liest den CX9020 über die bestehende ADS-Route. Die LAN-Ansicht auf Port `8767` zeigt beide Bereiche lesend an.

Das Inventar zeigt den Zustand und Linkstatus jeder Klemme. Die EL3164 liefert vier Eingangsrohwerte und die EL4102 zwei DAC-Rohwerte. Für weitere Signale auf dem ROSmini je einen `[[signals]]`-Eintrag in `~/.config/minibazuuwa-dashboard/source.toml` mit dem tatsächlichen ADS-Port, Symbol oder der Adresse der verknüpften TwinCAT-Variablen anlegen. `No signal mapping` kennzeichnet eine Klemme ohne verfügbare Signalzuordnung. Die beiden Live-Ansichten verwenden ADC- bzw. DAC-Rohwerte. [Beckhoff-Dokumentation zum DAC-Rohwert](https://infosys.beckhoff.com/content/1031/el41xx/1851316619.html)

### Reglerdruck

Unter **PLC signals** zeigt **Regulator setpoint** zusätzlich den Istwert als **Feedback**. Der Sollwert läuft über EL4102-Kanal `1004.1`. Der Regler-Istwert kommt über EL3164-Kanal `1005.3` und das SPS-Symbol `GVL_IO.iReadRegulatorFeedback`. Die Standarddarstellung ordnet dem Bereich 0–10 V die PLC-Rohwerte 0–32767 zu. Die Rohwerte stehen weiterhin in der Status-API und als Tooltip. [Beckhoff zur EL4102-Darstellung](https://infosys.beckhoff.com/content/1033/el41xx/1851316619.html) · [Beckhoff zur EL3164](https://infosys.beckhoff.com/content/1033/el31xx/12061138571.html)

Für den verbauten Festo VPPM-8L-L-1-G14-0L6H-V1N-S1 (Artikel 571294) ist `full_scale_bar = 6.0` unter `[plc.regulator]` in `~/.config/minibazuuwa-dashboard/plc-signals.toml` hinterlegt. Der Analogbereich beträgt 0–10 V, der geregelte Ausgangsbereich 0,06–6 bar und der zulässige Eingangsdruck bis 8 bar. Die lokale Bedienansicht akzeptiert Sollwerte von 0 bis einschließlich 6 bar. Bei dieser Kennlinie entsprechen 3 bar ungefähr dem Rohwert 16384. Änderungen der Konfiguration werden beim Neustart der Statusquelle geladen. Ohne hinterlegten Endwert zeigt das Dashboard die Spannung. [Festo Artikel 571294](https://www.festo.com/de/de/a/571294) · [Technische Daten](https://ftp.festo.com/Public/PNEUMATIC/SOFTWARE_SERVICE/DataSheet/ZH_CN/571294.pdf#page=1)

Der Abschnitt **PLC signals** zeigt die bestätigten 26 SPS-Variablen auf ADS-Port `851`. Der ROSmini und der Kamera-Laptop bieten ihre Bedienansicht unter `http://127.0.0.1:8768/` an. Der Laptop erreicht die Adresse über einen SSH-Tunnel auf seinem Loopback-Interface. In der Bedienansicht wird pro Ausgang ein Wert gewählt und mit **Apply** geschrieben. Bei digitalen Ausgängen steht **Toggle** neben **PLC value**. Der Dienst liest den aktuellen SPS-Wert und schreibt dessen Inverse. Das Rücklesen zeigt den logischen SPS-Wert. Der Regler-Sollwert wird als roher `INT` eingegeben.

Bei einem kurzen Verbindungsfehler hält die Seite die letzten Werte mit Zeitstempel sichtbar und fragt schneller erneut ab. Währenddessen zeigt sie **Update delayed** und pausiert die Bedienknöpfe. Bei einem anhaltenden Ausfall zeigt sie **Unavailable**.

### Installation als Benutzer-Dienste

Auf dem ROSmini `web/dashboard.py`, `web/index.html`, `web/dashboard.css`, `web/dashboard.js` und `build/minibazu-ads` nach `~/.local/share/minibazuuwa-dashboard/` installieren. `web/source.toml` und `web/plc-signals.toml` gehören nach `~/.config/minibazuuwa-dashboard/`. Vorhandene Konfigurationsdateien enthalten die aktiven Zuordnungen. `web/minibazuuwa-status-source.service` und, für den Kamera-Laptop, `web/minibazuuwa-control-tunnel.service` gehören nach `~/.config/systemd/user/`.

Auf dem Kamera-Laptop die Dateien `web/dashboard.py`, `web/index.html`, `web/dashboard.css` und `web/dashboard.js` nach `~/.local/share/minibazuuwa-dashboard/` installieren. `web/minibazuuwa-io-dashboard.service` gehört nach `~/.config/systemd/user/`. Beide Dienste verwenden Python ab 3.11. Bind-Adresse und Datenquelle lassen sich unter `~/.config/minibazuuwa-dashboard/web.env` mit `MINIBAZU_SOURCE_LISTEN`, `MINIBAZU_DASHBOARD_LISTEN` und `MINIBAZU_UPSTREAM` einstellen.

Bei aktivem kabelgebundenem SSH-Tunnel kann der Kamera-Laptop die lokale Datenquelle mit `MINIBAZU_PREFERRED_UPSTREAM=http://127.0.0.1:8768/api/status` in seiner `web.env` bevorzugen. Wenn diese Quelle nicht antwortet, fragt der Dienst die reguläre ROSmini-Quelle auf Port `8766` ab. Die LAN-Ansicht auf Port `8767` zeigt den Status an.

```bash
# ROSmini
systemctl --user daemon-reload
systemctl --user enable --now minibazuuwa-status-source.service
systemctl --user enable --now minibazuuwa-control-tunnel.service

# Kamera-Laptop
systemctl --user daemon-reload
systemctl --user enable --now minibazuuwa-io-dashboard.service
```

Die Seite ist am [Kamera-Laptop auf Port 8767](http://MiniDashasMiniBazuBook.isolated.uwa.edu.au:8767/) erreichbar. Auf dem Laptop selbst funktioniert `http://localhost:8767/`. Der Quellstatus liegt beim ROSmini auf Port 8766 unter `/api/status`.

## Plant Overview

Die Seite [Plant Overview](http://169.254.171.85:8767/overview) visualisiert die Förderanlage in der V30-Home-Stellung. Die sechs Düsenreihen folgen den Schlitzen im CAD und die ChArUco-Halter sitzen auf der oberen hinteren Schiene. **Live** zeigt den SPS-Stand an. **Demo** bietet pro ausgewählter Komponente eine Aktion im Browser. Klicks auf Sensoren, Rollen oder Düsen im Modell und auf Einträge in der Seitenleiste öffnen das jeweilige Signaldetail. **Pneumatics view** zeigt Düsen und Ventilbank aus der Nähe. Aktive Ausgangsbefehle färben jeweils das zugehörige Ventil und die zugeordnete Düse ein. Die Strahlen und die Walzengeschwindigkeit sind schematisch.

Die Kachel **Regulator pressure** zeigt den Istwert des Druckreglers und den Sollwert in bar. Auf breiten Bildschirmen steht sie links neben dem zentrierten 3D-Modell. Bei schmaleren Fenstern steht sie oberhalb des Modells. Beide Werte stammen aus derselben SPS-Statusabfrage wie das I/O-Dashboard. Bei einer Verbindungsunterbrechung trägt der letzte verfügbare Messwert den Status **Last known** und seinen Zeitstempel.

Auf ROSmini oder dem Kamera-Laptop öffnet `http://127.0.0.1:8768/overview` die lokale Bedienansicht. Unter **Conveyor drive** stellst du für beide Motoren gemeinsam 0 bis 100 U/min und die Richtung ein. **Start both** übernimmt Tempo und Richtung. **Stop both** fordert den gemeinsamen Halt an. Der Regler zeigt die Auswahl für den nächsten Start. Die letzte von der SPS übernommene Einstellung steht bei **Last applied setpoint**. Bei 0 U/min bleibt der Startknopf deaktiviert.

### Modell exportieren und installieren

Das V30-Modell, die Geometriedaten, der JavaScript-Build und die Three.js-Lizenz sind in `web/plant/assets/` enthalten. Der Dashboard-Server kann diese Dateien direkt aus dem Checkout ausliefern.

Die V30-STEP-Datei stammt aus `BiBaZu_Conveyor_V30_NozzleAlign_CharucoTop`. Beim Export erhalten die Profile Aluminiumoptik, die Walzen Dunkelgrau, die Walzenhalter Hellgrau und beide PTFE-Flächen Weiß. Der Export verwendet Python mit CadQuery-OCP `8.0.1.1.0`, im UWA-Workspace unter `.venvs/oak-model` verfügbar. Three.js und esbuild sind im Lockfile von `web/plant` versioniert.

```bash
cad_python=~/UWA_ws/.venvs/oak-model/bin/python
model=~/Downloads/BiBaZu_Conveyor_V30_NozzleAlign_CharucoTop/V30_Conveyor_Home.step
"$cad_python" tools/export_plant.py "$model" web/plant/assets
npm --prefix web/plant ci --ignore-scripts
npm --prefix web/plant run build
```

Zur Installation neben den Dashboard-Dateien auch `web/status.js`, `web/plant/{index.html,overview.css,overview.js,pulse.js}` und `web/plant/assets/{conveyor.glb,geometry.json,scene.bundle.js,three-LICENSE}` unter `~/.local/share/minibazuuwa-dashboard/` in derselben Verzeichnisstruktur ablegen. `web/plant/signals.json` bei der Erstinstallation ergänzen. Bei Updates eine vorhandene Anlagenzuordnung erhalten. Nach einem reinen Web-Asset-Update die Seite neu laden.

### Live-Signale zuordnen

Die Lichtschranken sind aus Sicht auf die Rutsche in `plant/signals.json` mit EL1014 `1002.2` links und `1002.1` rechts verknüpft. Das Bauteil dient als Reflektor. Bei `LOW` zeigt die GUI **Part detected** mit grauem Strahl, bei `HIGH` **No part** mit rotem Strahl. `blockedWhen` setzt den Pegel für **Part detected**.

Walzenanimation und Status folgen der gemeinsamen SPS-Laufanforderung `GVL_STEPPER.bRunRequest`. **Last applied setpoint** zeigt den zuletzt übernommenen Drehzahlsollwert. Aktive Kanalfehler erscheinen am betroffenen Motor mit SPS-Fehlercode. Die optionalen SPS-Werte sind in `plc-signals.toml` konfiguriert. Die Darstellung kann in **Demo** geprüft werden.

Standardmäßig folgen die CAD-Düsen `Lechler_Nozzle_2` bis `Lechler_Nozzle_7` den SPS-Ausgängen `GVL_IO.bSetNozzleOn1` bis `GVL_IO.bSetNozzleOn6` in dieser Reihenfolge. Nach Abgleich der Schläuche kann `plant/signals.json` den optionalen Schlüssel `nozzles` mit allen sechs CAD-Namen in SPS-Ausgangsreihenfolge enthalten. Der CAD-Körper `Valve_Bank_61x32` erhält seine sechs farblich getrennten Bereiche anhand der Anschlussmitten im STEP-Modell. Ausgang 1 markiert das unterste Ventil, Ausgang 6 das oberste.

Die ChArUco-Texturen folgen den gedruckten 7 × 5 Boards aus BiBaZu_6DoF_Pose_Tracker (DICT_4X4_50, Feldgröße 12 mm, Markergröße 9 mm). Die Frontaufnahme vom 07.12.2026 zeigt links Board A (IDs 0–16) und rechts Board B (IDs 20–36), um 180° gedreht. Der Exporter positioniert die Texturen anhand der beiden V30-Halter. Der JavaScript-Build enthält beide Texturen.

### Druckluftimpuls

Die [lokale Plant Overview](http://127.0.0.1:8768/overview) bietet unter **Pressure pulse** die Auswahl von Ventilen, Impulsdauer, Verzögerung und Trigger. Mit **Apply settings** übernimmst du die Parameter in die SPS. Danach löst **Trigger pulse** einen Softwareimpuls aus oder **Arm input** schaltet den ausgewählten SPS-Eingang und die gewählte Flanke scharf. **Cancel / disarm** beendet oder entwaffnet die Impulsfunktion. Die SPS übernimmt die Zeitsteuerung und schreibt die Ventilausgänge. Für kurze Impulse bleibt der Zähler abgeschlossener Impulse in der Anzeige erhalten.

**Trigger pulse** bleibt nach dem Absenden sofort verfügbar. Die SPS entscheidet über jeden weiteren Trigger. **Apply settings**, **Arm input** und **Cancel / disarm** zeigen weiterhin die SPS-Quittierung an.

Bei einem Softwaretrigger startet **Record with IDS** zuerst die Kameraaufnahme und sendet danach den Druckluftbefehl. Die Kamera erhält ihre steigende Flanke an `Line0` über EL2004 `1007.3`. Die SPS steuert weiterhin die eingestellte Verzögerung und Öffnungsdauer der Ventile. Die Option steht in der lokalen Bedienansicht bereit, wenn in `source.toml` unter `[camera]` die `recorder_url` gesetzt ist und die installierte ADS-CLI `trigger-camera` unterstützt. Den laufenden Live-Preview bei Bedarf mit `q` oder `Esc` schließen. Die fertige Aufnahme erscheint unter **Open IDS recorder**. Für **Arm input** erfordert eine Kameraauslösung durch dieselbe Eingangsflanke eine Erweiterung des TwinCAT-Bausteins.

Die Bedienelemente erscheinen, sobald TwinCAT die Schnittstelle `GVL_PULSE` auf ADS-Port `851` bereitstellt. In der LAN-Ansicht sind Impulszustand und zuletzt übernommene Einstellungen lesbar. [TwinCAT-Auftrag und ADS-Vertrag](TWINCAT_DRUCKLUFTIMPULS.md)
