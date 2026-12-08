# Entwicklung auf macOS und Windows

## In-App-Updates ab 1.8.0

Die gemeinsame Bedienung liegt in `desktop/app_updates.py`. Der separat gestartete, mit Go 1.27.4 gebaute Helfer unter `updater/` prüft den eingebetteten öffentlichen Ed25519-Schlüssel gegen `VoxDrop-update-v1.json` des neuesten stabilen GitHub-Releases. Das Manifest enthält für beide Plattformen die Version, Paketgröße und SHA-256. Der Helfer akzeptiert nur höhere Stable-Versionen und lädt die passenden Assets aus demselben Release. Mac-Updates enthalten das vollständige App-Bundle. Unter Windows tauscht der Helfer die in der ZIP enthaltenen eigenen Programmelemente aus. Modelle und Windows-Laufzeit liegen daneben.

Nach dem Download pausiert die Anwendung die Queue, lässt laufende und bereits ausdrücklich gestartete Sofortaufträge fertig werden und beendet ihre Dienste. Der Helfer wartet auf den Desktop-Prozess, sichert die bisherigen Programmdateien im Staging-Ordner, startet das neue Paket und wartet auf die Bestätigung der Desktop-Einrichtung. Bei einem fehlgeschlagenen Start versucht er, die gesicherten Programmdateien zurückzusetzen. Der Neustart stellt den zuvor gespeicherten Zustand der Queue wieder her. Lokale Updatefehler stehen in `updates/helper.log` des Profils. Gatekeeper-Freigaben werden weiterhin über macOS erteilt.

Für die Builder muss Go über `PATH` oder einen absoluten `VOXDROP_GO`-Pfad verfügbar sein. `scripts/build-dmg.sh` erzeugt aus derselben App zusätzlich das Mac-Update-ZIP. Die beiden ZIP-Dateien mit den in `updater/internal/feed` definierten Assetnamen in ein gemeinsames Verzeichnis legen. `go run ./cmd/sign-release SCHLÜSSEL VERSION PAKETORDNER AUSGABE` aus `updater/` signiert das gemeinsame Manifest. Der private Schlüssel verbleibt auf dem Release-Rechner außerhalb des Checkouts. Bei einer Freigabe beide Pakete und das Manifest zunächst im selben GitHub-Entwurf hochladen. `go test ./...` aus `updater/` prüft Signatur und Paketgrenzen sowie Austausch und Rücksetzung auf Windows und macOS.

## Mac 1.6.0 Build 28

Für den Audioplayer benötigt die vorhandene 1.5-Laufzeit das in `desktop/requirements-macos.txt` gepinnte Addons-Wheel. Vor einem Build mit `--runtime-from` die drei dort aufgeführten Pakete über den Desktop-Schritt aus `scripts/bootstrap.sh` samt Hashprüfung in `.runtime/desktop-packages` installieren. Der Build übernimmt die Qt-Multimedia-Bindung, ihre Framework- und Codec-Dateien und die beiden Medienplugins in die Arbeitskopie. Der Installer legt die temporäre signaturgeprüfte App im vorhandenen Programmordner `VoxDrop` ab. So kann dessen Eigentümer ein Update auch dann durchführen, wenn nur Administratoren direkt in `/Applications` schreiben dürfen.

Für den unten beschriebenen nativen Testlauf mit dem Bundle-Interpreter zusätzlich `PYTHONDONTWRITEBYTECODE=1` exportieren. Einige synthetische Kindprozesse der Testsuite starten Python ohne `-B` und erzeugen sonst nachträglich Bytecode im signierten Prüfpaket. Vor und nach der Abnahme mit `codesign --verify --deep --strict` prüfen. Der Paketprüfer `scripts/check-macos-app.py` übt alle drei Entscheidungen des Stoppdialogs aus. `scripts/check-macos-smb.py` prüft zusätzlich die verweigerte Löschvorschau auf der Freigabe. Die Mac-Papierkorbprüfung verwendet das native Merkmal für lokale Dateisysteme auch bei anderen Netzwerkprotokollen.

Für die Zuordnung zum Windows-Stable-Paket gilt der `code_commit` des veröffentlichten Paketmanifests. Der Release-Tag verweist bei 1.6.0 auf die ursprüngliche Revision. Für einen isolierten Start- und Wiederanlauftest `scripts/check-macos-recovery.py` mit dem Bundle-Interpreter, der `.app`, einem separaten Modellspeicher, einer synthetischen WAV und einem neuen Ausgabeverzeichnis ausführen. Beim Layouttest `scripts/check-workspace-ui.py --native` zeigt `--app` auf `Contents/Resources` des Bundles. [Geprüfte Commits und Testergebnisse](PROJEKTSTATUS.md#github-abgleich-mit-windows-160-8-dezember-2026)

## Gemeinsame Vorschau für mehrere Löschvorgänge

`prepare-delete-record JOB_ID [JOB_ID ...]` ermittelt die verknüpften Vorgänge, dedupliziert Dateipfade und speichert die gemeinsame Auswahl im bestätigbaren Journal. `delete-record TOKEN --keep-original` und die Bestätigung ohne Option gelten für die gesamte Vorschau. Eine Modelllöschung im Leerlauf verwendet weiterhin die bestehenden Modell- und SQLite-Sperren. [Datensatzlöschung](DATENSATZ_LOESCHEN.md) · [Modellverwaltung](MODELLVERWALTUNG.md)

## Originaldateien bei der Datensatzlöschung erhalten

Der vorbereitete Löschplan gilt für beide Modi. Der Controller übergibt die Auswahl an `delete-record TOKEN --keep-original`. Das Journal bindet begonnene Löschungen an den bestätigten Modus. Die additive SQLite-Tabelle `retained_media` speichert die behaltene Dateiversion anhand des normalisierten Pfads, der Dateigröße und der Änderungszeit. Die Löschtransaktion aktualisiert gleichzeitig diese Tabelle. Nur die automatische Überwachung prüft sie. Der vollständige Datenbankreset leert die Tabelle. [Implementierung und Regressionen](DATENSATZ_LOESCHEN.md)

## Windows Stable 1.6.0 bauen und verifizieren

Das aktualisierte Paket für den bestehenden Release verwendet Code `5aed5c184cefeb27b0cde2f375c65a39623be99a`. Der ursprüngliche Tag verweist auf `6fc12c5d54aa177c0f6ac43f5c431d0525936feb` vom Branch `release/windows-1.6.0`. Der native Builder `scripts/build-windows.py --release-version 1.6.0` nutzt die verifizierte 1.5.0-Referenz für Drittanbieterquellen und die bestehenden Laufzeitpins. `scripts/verify_windows_release.py --manifest releases/v1.6.0/windows-release.json --download` verifiziert ZIP und Programmdateien des aktuellen Downloads. [Testumfang und Plattformgrenzen](WINDOWS_1.6.0.md)

## Modellbestand und bestätigtes Löschen

`model_inventory.py` liest den lokalen Bestand aus den bestehenden Modellmanifesten. Alle App-Builder übernehmen das Modul. Die Verwaltung arbeitet in einem Hintergrundthread und prüft den Bestand vor dem Löschen erneut. Eine gemeinsame Dateisperre für Modellzugriffe sowie die Auftragsprüfung unter SQLite-Schreibreservierung sichern den Löschpfad. [Modellverwaltung und Plattformprüfung](MODELLVERWALTUNG.md)

## Offener Systemstillstand nach CUDA-Transkriptionsstart, 23.11.2026

Nutzer meldete vollständigen PC-Stillstand nach Transkriptionsstart um 13:05; zeitnaher Grafik-Live-Dump 193 um 13:07, harter Neustart. **Ursache nicht geklärt, keine neue CUDA-Stabilitätsfreigabe.** App/Dienste beendet, Queue pausiert, vorhandener CPU-Schutz vorübergehend aktiv, Daten/Protokolle gesichert. Erweiterte 193-Erkennung im Code `c0aa811345bd87d5680534dd5e30d0eef6e520e7`, Branch `fix/windows-watchdog-193`: 41 modellfreie Fälle grün und installierte Erkennung am echten Ereignis geprüft, keine GPU-/GUI-Wiederholung. KD hat die vom Nutzer bereitgestellte Dump-Kopie mit Microsoft-Symbolen ausgewertet. Der Stack zeigt die Deadlock-Behandlung des DirectX-Grafikkernels. Der blockierte Thread und der Auslöser bleiben offen. [Vorfall, Belege, Grenzen und nächste Diagnoseschritte](SYSTEMSTILLSTAND_2026-11-23.md). Kein Release.

## Bestätigte Datensatzlöschung in den nativen Papierkorb

Windows-geprüfter Code `6b4722c394ca42844754e54b66283e3f6812e992`, [PR #31](https://github.com/adriantagonist87/VoxDrop/pull/31): neues Engine-Modul `record_delete.py`, von allen drei Buildern übernommen; `prepare-delete-record`/`delete-record`/`discard-delete-record` über asynchronen Controller und gemeinsamen QML-Dialog. Exakter Datei-/SQL-Snapshot, lokale native Qt-Papierkorboperation mit dauerhaftem Teilvorgangsjournal, danach selektive SQL-/Suchbereinigung unter Speichersperre. Kein permanenter Löschfallback; SMB/Netzlaufwerke werden nach Nutzerentscheidung verweigert. Keine neue Pin-/Schemaänderung. Lokaler kombinierter Stand installiert; keine Veröffentlichung. [Architektur, Grenzen, native Prüfungen und Mac-Gegenprüfung](DATENSATZ_LOESCHEN.md).

## Popup-Player mit Qt-Tonhöhenkorrektur

Windows-geprüfter Code `6f0bb63d1afd843d5bacb9f1ef63026d23adca49`, [PR #29](https://github.com/adriantagonist87/VoxDrop/pull/29), enthält die bestehende Playerbasis aus #20 als Voraussetzung und ersetzt ihre eingebettete Bedienung durch ein eigenes Popup. Öffnen/Schließen über Controllersignale, separate Generation für ausstehende Play-Prüfungen, `QMediaPlayer.setPlaybackRate` mit ausdrücklich eingeschalteter `pitchCompensation`. Keine zusätzliche Abhängigkeit gegenüber dem Playerstand, vorhandene Qt-Addons weiter nötig. Kein Modell-/Runtime-/DB-Wechsel. [Architektur, Tests, lokaler kombinierter Stand und konkrete Mac-Übernahme](AUDIOPLAYER_POPUP.md). Kein Release.

## Überwachung im Header und explizite Stoppauswahl

Windows-geprüfter Funktionscode `5405d8e365171e6cecbc636c586fba866b0a7f87`, [PR #27](https://github.com/adriantagonist87/VoxDrop/pull/27): `Main.qml` ergänzt den unmittelbar an den gespeicherten Überwachungszustand gebundenen Switch und den Stoppdialog; `PlaybackButton.qml` meldet dafür `stopRequested`. Starten, `setMonitoring`, `stopProcessing` und `pauseQueue(true)` nutzen die bestehenden Controller-/CLI-/SQLite-Pfade. Neue/angepasste Qt-Regressionen und Dialogaufnahme im 8.000-/20.000-Workspace-Test. Keine neue Datei im App-Paket, keine Abhängigkeit oder DB-Änderung. [Bedienung, native Prüfungen, kombinierter lokaler Stand und Mac-Gegenprüfung](UEBERWACHUNG_UND_STOPP.md). Kein Release.

## Streaming beim Modell-Setup und Serverprüfung

Geprüfter Windows-Code `79d42538022573fc32d6927115c99ebf3c4dc9c3`, [PR #25](https://github.com/adriantagonist87/VoxDrop/pull/25): eigener `model_download.py`-Prozess, begrenzte parallele Pipe-Ausgabe, JSON-Ereignisse per Qt-Signal, Größe/Dateiposition getrennt vom tatsächlichen Netzwerktransfer und eigener API-/CDN-Range-Test. Alle drei Builder übernehmen das neue Engine-Modul; Desktop/QML werden wie bisher gemeinsam kopiert. Keine Pin-/Schemaänderung. [Architektur, reproduzierbare Tests und Mac-Hub-Versionsgrenze](MODELLDOWNLOAD.md).

Lokal kombiniert mit Player und SMB-Fix geprüft und installiert; Basis/Overlay-Dateihashes stehen in `local-development.json`. Kein Release. Der Quellfix bleibt bis zur nativen Mac-Prüfung im PR; insbesondere den dort abweichenden Hub und die Callback-/Xet-Pfade gegenprüfen. Bestätigter Mac-Stand bleibt 1.5.0 Build 27.

## Freigabe öffentlicher Releases

Nutzerregel vom 23.11.2026: Neue öffentliche GitHub-Releases und neue für Dritte angebotene Builds werden nur auf eine ausdrückliche Release-Anweisung veröffentlicht. Bugfixes werden über Commits, Branches, PRs und lokale Tests entwickelt; ein erfolgreicher Test oder ein lokales Update löst keine Veröffentlichung aus. Weitere beauftragte Fehler werden ohne automatische Releases abgearbeitet. Die bereits veröffentlichte Windows-Vorschau 1.5.1 ist ein bestehender Stand, keine Freigabe für weitere Releases. Die Regel ist auch in `AGENTS.md` verbindlich festgehalten.

## Unabhängige manuelle Drops und Windows-Pfadaliase

In [PR #23](https://github.com/adriantagonist87/VoxDrop/pull/23), geprüfter funktionaler Code `f43e27fdf74dda4b1a492513cc548b9f7a4a54f1`, berücksichtigt `verify_source_directory` den ursprünglichen Quellstamm zusätzlich zu dessen kanonischem Pfad. Nur wenn dieser Stamm strikt zum erwarteten Stamm auflöst, werden seine relativen Unterordner anhand des kanonischen Stamms einzeln geprüft. Die gespeicherte Schreibweise bleibt erhalten; Unterordnerlinks werden nicht durch ein pauschales `parent.resolve()` verdeckt. Benachbarte Neutranskriptionen benutzen denselben Prüfpfad.

Datei- und Ordner-Drops verwenden einen eigenen Quell-/Ausgabesnapshot statt der normalen Überwachungs-/Archivgrenzen. Neue Regressionen sichern moderne und alte Konfigurationen, Überwachung aus, beliebige Quellen, vorhandene Pause und unveränderte Originale. [Reproduktion, SMB-/ASR-Nachweise und Mac-Gegenprüfung](DRAG_DROP_PFADE.md). Keine Abhängigkeits-/Modell-/DB-Änderung, kein Release. Der lokale Windows-Entwicklungsstand kombiniert die vorhandene Player-Basis aus PR #20 mit ausschließlich dieser neuen Engine-Datei; `local-development.json` hält das Overlay fest. Der gemeinsame Fix bleibt bis zur nativen Mac-Prüfung in PR #23.

## Audioplayer im Windows-Prüfstand 1.5.1

Die gemeinsame Implementierung liegt in [PR #20](https://github.com/adriantagonist87/VoxDrop/pull/20), geprüft unter Windows am Code `6278335acb6589a97b4973c26cf0e931fb5ac369`; bis zur nativen Mac-Gegenprüfung bleibt sie im Feature-PR. `desktop/audio_preview.py` und `AudioPreview.qml` verwenden lazy `QMediaPlayer`/`QAudioOutput` ohne Video-/Hardwaredecoder oder KI-Modelle. Dateiauflösung erfolgt über `detail_files.py` in einem appgebundenen Prozess mit Zeitlimit; vorhandene Dateien zählen unabhängig vom Jobstatus. Detailwechsel, Schließen und Beenden leeren die Medienquelle. [Architektur, Tests, Qt-Stop-Befund und Plattformgrenzen](AUDIOPLAYER.md).

PySide6-Addons **6.10.2** ist zusätzlich im Windows-Lockfile, in den Mac-Requirements mit Wheel-Hash und in den CI-Abhängigkeiten gepinnt. Die neue Windows-Runtime heißt `runtime-2ce5d3d2adcc`; Modellpins, Python-/Torch-/Essentials-Pins und DB bleiben erhalten. Mac benötigt einen frischen Bootstrap mit Addons; `--runtime-from` einer alten 1.5.0-App erfüllt die neue Builderprüfung nicht. Native Mac-Freigabe weiterhin 1.5.0 Build 27. Gegenprüfung und Signatur-/Lizenzaufgaben stehen in der [Mac-Checkliste](AUDIOPLAYER.md#nächste-mac-prüfung).

## Windows-CPU-Schutz und Grafikfehler

Unter **Einstellungen → Transkription** wählt `windows_cpu_only` bei Übernahme des nächsten Auftrags CPU für alle Windows-CUDA-Aufträge. Die ursprüngliche Auftragswahl bleibt in `hardware`. `execution_hardware` zeichnet einen tatsächlich verwendeten CPU-Override auf. Die Anzeige unterscheidet geplantes und verwendetes Gerät. Windows-CPU-Worker verwenden niedrigere Prozesspriorität und bis zu sechs Threads für PyTorch/BLAS bzw. CTranslate2.

Während CUDA prüft ein Wächter alle zehn Sekunden die direkten Windows-Ereignisse Display 4101 und NVIDIA 153 sowie WER-Fehlerberichte 141/117. Ab Quellstand `4089d673` verwirft er alte WATCHDOG-Abbilder und Berichtskennungen, die bereits vor dem Auftrag im Ereignisprotokoll standen. Windows kann dieselbe Kennung noch Monate später erneut protokollieren. Der Wächter prüft die weiteren Treffer im Zeitfenster und speichert bis zu 256 erfolgreich gelesene Erstmeldezeiten im Arbeitsspeicher. Kann er eine WER-Kennung nicht zuordnen, bleibt deren Zuordnung offen. Bei undatierten Berichten ist das erste noch vorhandene Auftreten die verfügbare Zeitgrenze. Die direkten Treibersignale und bekannte CUDA-Fehler beim Prozessende wirken weiterhin. Der Prozessbaum wird beendet, die SQLite-Queue pausiert atomar und der Auftrag bleibt wiederholbar. Die Erklärung steht in `queue_graphics_hold` und wird über `status` angezeigt. Explizites Play hebt die Pause auf. Beim Wiederanlauf gilt dieselbe Auswertung. [Native Prüfung und untersuchte Ereignisse](PROJEKTSTATUS.md#gpu-neustart-und-timeout-bei-qwen-wortzeiten)

## Profilübertragung und symmetrische Ordnerauswahl (1.5)

`desktop/profile_transfer.py` implementiert das versionierte `.voxdrop.zip`-Format ohne zusätzliche Abhängigkeiten. Die Desktop-Paketlisten nehmen das Modul über den vorhandenen Verzeichniskopiervorgang auf. `manifest.json` enthält Bestandteile, Quellplattform, Ordnerwurzeln und Größen/SHA-256; `blobs/<sha256>` enthält jeden unterschiedlichen Dateiinhalt einmal. SQLite-Snapshots schließen bestätigte WAL-Änderungen ein. Export erfordert keinen Dienstabbruch. Logs, Laufzeitsperren, Arbeitskopien und Anmeldetokens bleiben außen vor; alle regulären `service/*.sqlite3` werden angeboten.

Ein Import in ein frisches oder bereits gestopptes Profil prüft zuerst die vorhandenen Dienstsperren und überspringt den unnötigen Start eines separaten Stop-CLI-Prozesses. Die verbindliche Dienst-/Suchsperre vor dem Ersetzen bleibt bestehen. Der GUI-Roundtriptest läuft damit auch in der isolierten Windows-CI ohne kalte Prozessenumeration.

Import: Vorschau und Auswahl → Detailsuche/CLI-Aktionen auslaufen lassen → eigene Dienste stoppen → getrennt vorbereiten und prüfen → vorheriges App-Profil als importierbare ZIP sichern → kontrollierte Dateiersetzung unter Dienst-/Suchsperren. Das atomar geschriebene `.migration-journal.json` ermöglicht Rollback und wird beim nächsten App-Start vor dem Dienststart ausgewertet. Importierte Besitzer-PIDs und flüchtige Token/Drop-/Sofortauswahlen werden entfernt; Queue und Überwachung bleiben zunächst pausiert. Gewählte Medien erhalten ein neues Ziel mit automatischer Präfixzuordnung einschließlich DB-/Indexpfaden und Dateizeitauflösung; ungewählte Einstellungen/Datenbanken werden nicht umgeleitet. Plattformspezifische Modelle werden nur auf derselben Plattform übernommen; Zielgeräte-Tokens bleiben erhalten. [Vollständige Bedienung und Grenzen](IMPORT_EXPORT.md).

Checkboxen für die Sicherungsbestandteile verwenden `onCheckedChanged` mit idempotenten Settern, damit native Qt-Accessibility-Aktionen dieselbe Auswahl speichern wie Maus-/Tastaturbedienung. Nach dem ZIP-Abschluss wird zum Synchronisieren ein beschreibbarer Dateideskriptor geöffnet; Windows lehnt `fsync` auf einem reinen Lesedeskriptor ab. Die nativen und CI-Roundtriptests prüfen diese Pfade.

Die beiden globalen Unterordneroptionen sind gegenseitig ausschließend, aber gleichartig anwählbar. `Controller.setSetting` schaltet beim Aktivieren jeweils die andere aus; QML sperrt keine der beiden Checkboxen. Abweichende Ausgabeoptionen eines einzelnen Pfads bleiben erhalten. Neue Regressionen prüfen echte Klicks in beide Richtungen.

## Ergänzung Mac 1.4.1

Die während der Mac-Arbeit neu veröffentlichte Windows-Ordnersteuerung ist auch im Mac-Build 26 enthalten. `folder_options`, `watch_deferred`, `rescan-folders` und `reconcile-folders` verwenden dieselbe gemeinsame Implementierung. 214 native Mac-Regressionen sowie Paket-, SMB- und Layoutprüfungen bestanden; Modelle und Laufzeit sind unverändert. Maßgeblicher Stand: [Mac-Abnahme](MAC_ABNAHME_2026-11-21.md).

## Mac-Portierung vom 21.11.2026

1.4.0 Build 25 ist auf dem Mac mini produktiv installiert. Programmdateien/Signatur, unveränderte Modelle/Einstellungen und der aktive appgebundene Dienst wurden geprüft. Der aktuelle vollständige native Testlauf umfasst 209 Fälle mit sieben reinen Windows-Skips; zwölf Metal-Sprachläufe, Paketsteuerung, SMB und harte Ausfälle ergänzen ihn. [Exakte SHAs, Werkzeuge und Grenzen](MAC_ABNAHME_2026-11-21.md).

Der Mac übernimmt die gemeinsame 1.4-Arbeitsübersicht. MLX-ASR und Aligner laufen jetzt nacheinander; Metal-GPU-Budget synchronisiert MLX-Blöcke, native CTranslate2-Aufrufe und Torch-MPS-Sprechermodelle. `posix_guard.py` muss in jedem Mac-Engine-Paket liegen. Auch macOS verwendet nun den bestehenden Supervisor, Logrotation und automatische Wiederaufnahme. Cmd-Q wird vor QML-Fensterschließen zum vollständigen App-Abschluss geleitet. Alle späteren Hinweise „Mac unverändert/Portierung offen“ beschreiben historische Übergaben; die tatsächlichen neuen Prüfungen und Grenzen stehen in der [Mac-Abnahme](MAC_ABNAHME_2026-11-21.md).

Für ein Update mit unveränderten Abhängigkeiten kann `sh scripts/build-app.sh --runtime-from /pfad/zu/VoxDrop.app` eine signaturgeprüfte Laufzeit verwenden. Der normale Bootstrap-Build bleibt erhalten. Pins werden geprüft; eigene Desktop-/Engine-Dateien und Icon werden immer neu kopiert, das Swift-Programm neu kompiliert. `scripts/verify-macos-bundle.py APP` prüft 43 Paketdateien gegen `build-info.json`; `--write --source REPO` wird nur vom Builder verwendet. Die DMG enthält nun zusätzlich den genauen VoxDrop-Quellcode. Native Prüfwerkzeuge: `scripts/check-macos-models.py` und `scripts/check-macos-app.py`, jeweils mit `--help`.

## Ordnersteuerung und Warteschlange

`folders` bleibt eine Liste von Pfadstrings. Die optionale Zuordnung `folder_options` speichert je Pfad `paused` und `output` (`global`, `beside`, `subfolder`). Alte Profile erben die globalen Einstellungen. Ein expliziter Zielunterordner deaktiviert die rekursive Suche für diesen Pfad, verwendet den gemeinsamen Zielordnernamen und archiviert Aufnahme und TXT gemeinsam. Die Transkriptionsoptionen bereits wartender Aufträge bleiben beim Wechsel der Ausgabe erhalten, solange der Auftrag nicht erneut entdeckt wird.

Die Auftragszuordnung folgt `watch_path` (bei alten Aufträgen `input_dir`). Einmalige Drops, Neutranskriptionen und ausdrücklich angeforderte Wiederholungen gelten als manuell. `reconcile-folders CONFIG` setzt wartende automatische Aufträge deaktivierter Pfade auf `watch_deferred` und entfernt fällige automatische Wiederholungen aus der Queue. Gespeicherte Fehlertexte bleiben im Verlauf. Der Scanner verwirft überholte Scanergebnisse und der Worker prüft den Pfad vor der Übernahme. Beim Wiederfinden derselben Dateiversion durch einen aktiven Pfad werden zurückgestellte Aufträge unter Beachtung des Stabilitätsintervalls wieder sichtbar.

„Warteschlange leeren“ pausiert die Verarbeitung und stellt ungestartete automatische Aufträge zurück. Aktive Ordner füllen die Queue über normale Scans wieder. Einzelentfernung blendet eine Dateiversion bis zu einer ausdrücklichen Aktion aus. `rescan-folders CONFIG` plant einen sofortigen Scan der aktiven Pfade und markiert auch ältere, ungestartete Abbrüche dieser Pfade zur erneuten Prüfung. Ein bereits gestarteter Abbruch sowie abgeschlossene oder fehlgeschlagene Aufträge werden dadurch nicht neu transkribiert. Es gibt keine Schemaänderung.

## Aktuell: Arbeitsübersicht für Windows 1.4.0

Queue und Verlauf stehen im breiten Fenster nebeneinander, im Mindestfenster als Reiter. Aktueller Auftrag, kompakter 44×44-Play-/Stopp-Knopf, Überwachungsstatus und GPU-Budget bleiben auch in den drei Einstellungsgruppen erreichbar. Entwürfe speichern/verwerfen; sofortige Aktionen sind getrennt. Alle bisherigen Such-, Detail-, Drop-, Abbruch-, Dateischutz-, Reset- und Lebensdauerfunktionen bleiben erhalten. Inkrementelle Qt-Listen erhalten Scrollanker und aufgeklappte Zeilen. Der Verlauf ist über 250er-Seiten vollständig zugänglich. [Funktionsmatrix, Architektur und reproduzierbare Prüfung](WORKSPACE_LAYOUT.md).

Lokale Quellprüfung: **203 Tests in 74,412 s, 196 bestanden, sieben bekannte Plattformskips**. Nativer Windows-Qt-Lasttest mit 8.000 wartenden und 20.000 historischen Aufträgen bei 100/125/150 % Qt-Skalierung bestanden; 20.000 synthetische TXT durchsucht und Abbruch geprüft. Keine neue Abhängigkeit, kein Modell-/Laufzeitpinwechsel, keine DB-Migration. Die native Mac-Abnahme bleibt separat. Funktionaler Paket-Code `48ff35f43f07c07b4b7abd0b22561c9096fbe1cc`; [Windows-1.4.0-Manifest mit allen 94 Programmdateien](../releases/v1.4.0/windows-release.json), ZIP-SHA-256 `f91c03dbbd093fa983b8a55688e682ae47571a5772f2600495833884dfd00565`. Finale Paketabnahme desselben Codes unter Windows: echte QML-Klicks Play → Stopp während CUDA-Qwen → Play, Modellende nach 0,656 s, erhaltene Queue/Optionen und erfolgreicher Wiederanlauf vor Cache-Export bei ausgeschalteter Überwachung. Drei weitere CUDA-Sprachtests bestanden: Qwen Deutsch/Englisch und Whisper Deutsch bei 75 % Budget, jeweils Sprecherzuordnung mit drei DOVER-Durchgängen und erwarteten Textankern. Die tatsächliche EXE startet GUI und appgebundene Überwachung; beim Wegfall der GUI beendet der Owner-Watchdog den Dienst. SQLite-Integrität und Fremdschlüssel ok.

Das eingefrorene ZIP wurde am lokalen PC bei leerem aktivem Slot installiert und über alle 94 Programmdateien abgeglichen. Aktueller Auftrag regulär fertiggestellt; vollständige Profil-/Code-Sicherung, erhaltene Aufträge und Reihenfolge, bestehende TXT-Hashes, frische Nutzereinstellungen einschließlich 75-%-Budget, Modelle und Laufzeit geprüft. Ausschließlich die für diese Wartung gesetzte Pause wurde danach aufgehoben. Der öffentliche Download und die Installation lassen sich mit `scripts/verify_windows_release.py --download --app-dir <Installationsordner>` gegen dasselbe Manifest prüfen; der abschließende Downloadnachweis gehört zum Windows-Release. Keine persönlichen Pfade, Medien oder Rohlogs im öffentlichen Nachweis.

## Vorangegangener Stand: Windows v1.3.5 – kompakter Play-/Stopp-Knopf

Normaler quadratischer **44 × 44**-Knopf an fester Stelle oben in der Mitte: grünes Play zum Starten, rotes Stopp zum Anhalten. Er wächst im Vollbild nicht mit. Stopp beendet die aktuelle Erkennung, erhält die Queue samt Reihenfolge und wartet vor erneutem Start auf deren tatsächliches Ende. Fertiger Export wird noch abgeschlossen. „Warteschlange leeren …“ bleibt getrennt. Die zunächst breite Variante wurde auf Nutzerkorrektur ersetzt. [Bedienung und Grenzen](PLAY_STOPP.md).

Geprüfter Code `a7166f0039f9aafb1c710079f167c22b4512595f`, [Windows v1.3.5](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.5), ZIP-SHA-256 `adc19a6ad86e299099050e545357e9435caf22df6c9d57b29efbfa2c52e33ec4`, [93-Dateien-Manifest](../releases/v1.3.5/windows-release.json). 180 Tests in 51,249 s, 173 bestanden/sieben bekannte Plattformskips. Native finale Paketprüfung in 63.608 s: echte QML-Klicks Play → Stopp während CUDA-Qwen → Play, Modellprozesse nach 0.953 s beendet, Queue/Optionen/Originalhashes erhalten, gestoppter Zustand bleibt bestehen, erfolgreiche Wiederaufnahme vor folgendem Cache-Export bei ausgeschalteter Überwachung. SQLite/Fremdschlüssel ok. Größenregression normal/maximiert/Vollbild durchlaufen. Laufzeit, Modelle und GPU-Budget unverändert.

## Wiedergabesteuerung

`PlaybackButton.qml` sitzt fest über der aktuellen Verarbeitung und gehört durch die rekursive Desktop-Kopie in beide Pakete. `stop-queue` verwendet die vorhandene persistente Pause/Abbruch-/Preemption-Mechanik, erhält Queuepositionen und schützt fertige Exporte. Keine neue Tabelle oder Abhängigkeit. UI-Wartesperre und CLI-Guard verhindern vorzeitigen Neustart während eines Abbruchs. [Details und neue Tests](PLAY_STOPP.md).

## Vorangegangener Stand: Windows v1.3.4 – GPU-Arbeitsbudget

Regler links unter dem Rechengerät: 10–100 % für Windows-CUDA, unabhängig von anderen Entwurfsänderungen sofort gespeichert und auch für laufende/alte Queueaufträge wirksam. Qwen, Aligner, Whisper und beide Sprechermodelle geben gezielt Rechenzeit frei. Kein exaktes systemweites Prozent-/VRAM-Limit; CPU/Mac-Regler deaktiviert. [Umsetzung, Messungen und Mac-Aufgabe](GPU_ARBEITSBUDGET.md).

Geprüfter Paket-Code `c2624c9e7465e273924e21d1ca279bd41f76f4a1`, [Windows v1.3.4](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.4), ZIP-SHA-256 `bea3500c659dfd8e8b703dc96de50cb0490e24e51c6368c30bdd710c8cef83b6`, [92-Dateien-Manifest](../releases/v1.3.4/windows-release.json). Laufzeit/Modellpins unverändert. 174 Fälle in 49,555 s: 167 bestanden, sieben Plattformskips. Nativer QML-Mauszug 100 → 50 einschließlich Mindestfenster und separater Speicherung bestanden; eine echte Status-/Speicherrace davor reproduziert und korrigiert.

RTX-5060-Kontrolllast: 100 % Budget → durchschnittlich 92,44 % GPU; 50 % → 42,29 %, unveränderte Ergebnistensoren. Echter Livewechsel 100 → 50 → 100 am selben CUDA-Modell bestanden. Fünf echte GPU-Sprachläufe mit Qwen/Whisper und jeweils drei DOVER-Prüfungen erfolgreich; deutsche Texte bei 100/50 je Modell bytegleich, separate englische Qwen-Aufnahme bei 50 % vollständig anhand Testankern geprüft. Echter CUDA-Abbruch bei 50 % ohne Modell-/Audioreste bestanden. Keine Behauptung eines exakten systemweiten 50-%-Limits oder einer physischen Desktop-Latenzmessung.

## GPU-Arbeitsbudget

`gpu_budget.py` gehört in sämtliche Engine-Paketlisten. `gpu_budget_percent` (10–100, Standard 100) ist eine globale Live-Ressourceneinstellung und wird dem Worker über den aktuellen Konfigurationspfad übergeben. Historische Jobparameter und Queue-Reihenfolge bleiben erhalten. Die GUI speichert nur diesen Regler sofort; Windows-CUDA unterstützt Torch-Modellhooks und eine unveränderte native Whisper-Delegation. CPU/Mac-Regler deaktiviert, Metal-Portierung und Messstand ausdrücklich separat. [Details und Tests](GPU_ARBEITSBUDGET.md).

## Vorangegangener Stand: Windows v1.3.3 – Verarbeitung starten und Status erkennen

Die Produktivdiagnose zeigte eine laufende, nicht pausierte Verarbeitung; der erste lange Auftrag befand sich in der Sprecherphase. Automatischer Start war aktiv. Dennoch fehlte eine klar erkennbare eigenständige Startaktion, und Phasen ohne Prozentangabe wirkten zu leicht wie Stillstand. V1.3.3 ergänzt den sichtbaren grünen Start-/Fortsetzen-Knopf, eine separate Pause und „Verarbeitung läuft“ auch ohne Prozentwert.

App-Code `ca9e3e8ca2ae6b6294eb667c61768bc8dd402506`, [Windows v1.3.3](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.3), ZIP-SHA-256 `8b213066f23c0a18e59bd4567a38a19fb8a053f16486d35d6136a3888dd5add4`. [Manifest mit 91 Dateien](../releases/v1.3.3/windows-release.json). Ein ausdrücklicher Start bearbeitet die bereits eingereihte Queue unabhängig von ausgeschalteter Ordnerüberwachung. Einstellungen, Reihenfolge, bewusste Abbrüche und Originale bleiben geschützt. Gespeicherte Pause wird beim normalen App-Start weiterhin respektiert; neue unpausierte Queues werden automatisch verarbeitet.

163 Regressionen in 55,421 s bestanden, sieben bekannte Plattformskips. Nach der abschließenden Trennung der beiden QML-Buttons zusätzlich alle 24 Qt-Fälle in 8,244 s bestanden. Finales natives Paket in 9.201 s: echter QML-Klick setzt eine normale pausierte Queue bei ausgeschalteter Überwachung fort und veröffentlicht einen vorbereiteten Export; Konfiguration, Originalhash und Eigentümer bleiben erhalten, SQLite/Fremdschlüssel ok, explizites Beenden ohne Orphans. Kein zusätzlicher GPU-Lauf neben dem laufenden Produktivauftrag. [Ursache, Bedienung und Update](VERARBEITUNG_STARTEN.md).


## Vorangegangener Stand: Windows v1.3.2 und gemeinsame Mac-Entwicklungsbasis

Der Nutzer beauftragt den GitHub-Abschluss und die anschließende Mac-Portierung auf denselben Funktionsstand. [Windows v1.3.2](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2) liefert exakt die 91 Programmdateien der abgenommenen PC-Installation: App-Code `a5efd22a241368e5e0d8e5b9c933e39cf965b20b`, ZIP-SHA-256 `be621da30940ab64ff3dfe14ac2d29a9c18b5a05ee6b76edc8deb0cfa8cc9775`. [Dateimanifest](../releases/v1.3.2/windows-release.json) und `scripts/verify_windows_release.py` machen ZIP und Installation prüfbar. Keine Änderung an der produktiven App, ihren Modellen oder Einstellungen durch diesen GitHub-Abschluss.

Der gemeinsame Entwicklungsstand wird über PR #1 auf `main` zusammengeführt. Die bisherige Mac-DMG bleibt auf v1.3.1; native Mac-Funktionsfreigabe steht aus. **[Konkreter Auftrag für den Mac-Codex](MAC_PORTIERUNG_WINDOWS_2026-11-18.md)** mit Start-/Buildbefehlen, vollständiger Funktionsmatrix und Pflichtprüfungen für Cmd-Q, Unix-Prozesse, offene Aufnahmen, SQLite/FTS und Icons. Frühere Draft-/Integrationshinweise unten sind historische Übergabestände, keine aktuelle Arbeitssperre.

`main` ist tatsächlich geschützt: kein Force-Push/Löschen, Pull Requests und erfolgreicher aktueller Check „Windows regression“ von GitHub Actions, auch für Administratoren. README mit transparentem kanonischem Logo, getrennten Downloads und allen heutigen Windows-Funktionen aktualisiert. [Abschluss-/Releasebericht](GITHUB_ABSCHLUSS_2026-11-18.md).

Neue frische lokale CI-Umgebung: 159 Fälle in 47,992 s, 152 bestanden/sieben bekannte Skips. [GitHub-Windows-Prüfung auf `efd209bca441828143273227ddd6ea0c406b3c03`](https://github.com/adriantagonist87/VoxDrop/actions/runs/44357386673) erfolgreich: 159 Fälle in 70,690 s, 154 bestanden/fünf reine Mac-Skips; Symlink-Fälle auf dem Runner ebenfalls bestanden. Die erste GitHub-Python-Cache-Fehlkonfiguration wurde auf den App-eigenen uv/Python-Weg korrigiert. Diese synthetischen CI-Prüfungen ergänzen die früheren nativen GPU-/GUI-Abnahmen, ersetzen keine Mac-Abnahme.


[Windows Preview 13](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.13), App-Code `a5efd22a241368e5e0d8e5b9c933e39cf965b20b`, ZIP-SHA-256 `be621da30940ab64ff3dfe14ac2d29a9c18b5a05ee6b76edc8deb0cfa8cc9775`. Neue ausdrückliche Nutzerpräzisierung: **Fenster-X blendet in den Systemtray aus**, **Minimieren minimiert in die Taskleiste**. App, Überwachung und Verarbeitung laufen in beiden Fällen weiter. **„VoxDrop beenden“ im Tray** beendet weiterhin alles und entlädt Modelle aus RAM/VRAM. Ohne verfügbaren Tray minimiert X in die Taskleiste. [Bedienung, native Tests und Mac-Übergabe](FENSTER_TRAY_UND_TASKLEISTE.md).

22 vollständige Qt-Fälle in 7,231 s bestanden. Finales natives Paket in 30.927 s: echtes unsichtbares Fenster nach X, neue synthetische Datei weiter überwacht, Wiederöffnung über reale Tray-QAction mit gleicher Eigentümer-PID; native Windows-Minimierung mit IsIconic und taskleistenfähigem Fenster bestätigt. Ausdrückliches Tray-Beenden stoppt alle erfassten Prozesse und verhindert weitere Scans (6.375 s). Alle 34 Engine-Dateien bytegleich zu Preview 12; dessen native CUDA-/Abbruchabnahme bleibt exakt auf Code `53e69cee39ac5a0721f02eb79034db33e792c6a7`.

Frischer GitHub-Download, SHA und 91 installierte Dateien bestätigt. Profil mit 61 Dateien und alter Code hashgesichert; aktuelle leere Datenbank, Überwachung aus und Queuepause erhalten. Modelle/Laufzeit unverändert. Keine produktiven X-/Abbruch-/Löschtests. Gemeinsamer Funktionscode bleibt bis nativer Mac-Gegenprüfung im Draft-PR; main erhält die aktuelle Bedienregel und Übergabe.

### Vorangegangener Stand: Windows Preview 12

[Windows Preview 12](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.12), App-Code `53e69cee39ac5a0721f02eb79034db33e792c6a7`, ZIP-SHA-256 `61596492494e5ac6cb8d9185144cb9f8561527dc8fb10a83f170d5c5d69cc0e4`. „VoxDrop beenden“ und Fenster-X stoppen jetzt die vollständige App einschließlich Überwachung, Dienst/Supervisor, Such-/Download-/Modellprozessen. Minimieren lässt die App laufen. RAM/VRAM wird freigegeben; Modelldateien, Warteschlange, Pause und Einstellungen bleiben auf dem Datenträger erhalten. Auch der unerwartete Verlust des GUI-Eigentümers stoppt den Dienst. [Verhalten, Ursachen, native Belege und Mac-Aufgaben](APP_BEENDEN_UND_LEBENSDAUER.md).

153 Windows-Tests in 51,512 s: 146 bestanden, sieben bekannte Skips. Finales Paket nativ mit geladenem CUDA-Qwen über echte Tray-QAction beendet (5.844 s), keine weiteren Scans, erfolgreiche automatische Wiederaufnahme nach Neustart; echter Fenster-Schließevent (5.610 s) und tatsächlicher EXE-Einstieg mit GUI-Absturz ohne verwaiste Dienste geprüft. Gesamtabnahme 99.037 s, SQLite/Fremdschlüssel ok. Keine produktiven Abbruch-/Löschaktionen als Test.

GitHub-ZIP/SHA und alle 91 installierten Dateien bestätigt, vollständiges Profil/Code hashgesichert. Beim Update aktueller Nutzerzustand: 0 bisherige Aufträge, Warteschlange pausiert, Überwachung laut gesicherter Konfiguration unverändert. Frühere Auftragszahlen/Ordner wurden nicht zurückgespielt. Modelle/Laufzeit erhalten. Dokumentation und verbindliche neue Lebensdauerregel auf main, gemeinsamer Funktionscode bis nativer Mac-Gegenprüfung im Draft-PR.


Vorangegangener installierter Stand: [Windows Preview 11](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.11), App-Code `2a1ae7feb5c9c2125b20e630875bed13b316250e`, ZIP-SHA-256 `83822f1f5d39d48cf8328c67013699d6001cfdb675deeaa40cf6940ba91b3a86`. [Verlauf/Bestand/Reset und Mac-Aufgaben](VERLAUF_BESTAND_BEREINIGUNG.md). Neues Engine-Modul `history_store.py` in allen Buildern, `status --filter all|errors|done|cancelled|existing`, globale Zähler und `stored_jobs/has_stored_data`. Neue operative Speicherrevision `storage_state`; Clear entfernt alle Fach-/Suchdaten, beendet vorher eigene Suche, verwirft alte Scans/Tokens und stößt beim nächsten regulären Intervall die vollständige Neuerfassung an. Bestehende Pause/Überwachung erhalten. `transcript_search.py` nutzt dieselbe Prozesssperre. RGBA-Master/ICO/README transparent, [Bildprompt](ICON_FREISTELLUNG.md). 144 Fälle und reale EXE-/QML-/SQLite-/Wiederimportprüfung bestanden; Mac nativ prüfen.

Vorangegangener installierter Stand: [Windows Preview 10](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.10), App-Code `4e565d426167b55a900a2c35d449ae0f29a98493`, ZIP-SHA-256 `4bcdc831057c93227530f73a08b553c4a725a78962945097dc3dd91cb0bd6e0d`. [Icon-/Layoutübergabe](APP_ICON_UND_LAYOUT.md). Kanonischer PNG-Master `macos/VoxDropLogo.png`, Windows-ICO `assets/VoxDrop.ico` und README-Vorschau `docs/images/voxdrop-icon.png`. Beide Windows-Builder verwenden das aktuelle ICO aus dem Checkout; der native Builder übernimmt kein altes Referenz-Icon mehr. Mac-Icongenerator zeichnet die bereits gestaltete Vorlage ohne zusätzliche Kachel. QML-Header vollständig entfernt; Statuswellen im Controller unverändert. 15 Qt-Fälle und native finale Paket-/Icon-/SQLite-Prüfung bestanden. Mac-Swift/ICNS/Dock nativ nachprüfen.

Vorangegangener installierter Stand: [Windows Preview 9](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.9), App-Code `c434d5c4921873d387cefc8cdc55f23f201e61de`, ZIP-SHA-256 `7dd6e52dadff40a73f8ce9b79c09609f2d2cd21ed3a6917d338af10937422da4`. Queue-Reihenfolge auch bei Suchfilter bedienbar. `move-queue-relative JOB_ID first|up|down|last` bestimmt die vollständige aktuelle Reihenfolge innerhalb einer SQLite-Schreibtransaktion. `move-queue JOB_ID ANCHOR_ID --after` fügt unmittelbar hinter dem Zieleintrag ein; ohne Flag weiterhin davor, Anker 0 bedeutet Ende. QML verwendet globale Positionen für Grenzen und konkrete Zielanker für gefiltertes Drag-and-drop. Keine Migration, neue Abhängigkeit oder ASR-/Exportänderung. 135 Windows-Fälle (128 bestanden, sieben Skips); native Paket-/QML-/SQLite-Prüfung in 8,584 s bestanden. [Details und Mac-Gegenprüfung](SUCHE_UND_DROP_KONFLIKTE.md).

Vorangegangener installierter Stand: [Windows Preview 8](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.8), App-Code `d40b00526494155979d19d6b0b67fcf1853d618f`. [Suche, Drop-Konflikte und Explorer-Auswahl](SUCHE_UND_DROP_KONFLIKTE.md). Neue Desktopmodule `file_actions.py`, `transcript_search.py` und QML-Komponenten `SearchToggle.qml`, `DropConflictDialog.qml` werden durch die rekursive Desktop-Paketaufnahme mitgeliefert. `status --search` und optionale tokengebundene `--content-results/--content-token`; `prepare-drop CONFIG`, `resolve-drop TOKEN queue|front|retranscribe|immediate|ignore`. Additive Tabellen `drop_batches`, `preemptions`, `immediate_jobs` und Dateiversionsindizes; lokale Datenbank/Originale erhalten. Volltextcache erst auf ausdrücklichen Start, eigener abbrechbarer Prozess im vorhandenen OS-Prozessadapter. Bestehende Queuepause wird durch Sofort-Auswahl nicht global aufgehoben. Modelle, Lockfiles und ASR-Pipeline unverändert. Native Mac-Gegenprüfung erforderlich.

Vorangegangener installierter Stand: [Windows Preview 7](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.7), App-Code `f4f5287679652579a74ec244255f5b7872fbe265`. `status --filter all|errors|done` filtert den Verlauf vor `--limit` und liefert globale `history_counts`; laufende/wartefähige normale Aufträge gehören weiter in die Queue. Controller-Refresh berücksichtigt Filterwechsel während einer laufenden Abfrage. `layout.ini` speichert `queueCompact` (Standard true); QML bietet zusätzlich einzelne Zeilen zum Aufklappen und ein Aktionsmenü. Keine Datenbankmigration oder neue Abhängigkeit. ASR-/Exportcode unverändert. [Prüf-/Updatebericht](WARTESCHLANGE_UND_DATEISCHUTZ.md). Mac-Gegenprüfung für neue QML-Layouts, Zähler/Filter und Ansichtsspeicherung erforderlich.

Vorangegangener Windows-Funktionsstand: [Preview 6](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.6), App-Code `97cbfb81ed3b91b927f51db9d412adb6536387c9`; native vollständige Engine-Abnahme auf bytegleichem Preview-5-Stand `94e333153db90dc57c917575a8ba39040716a170`. [Warteschlange, Transkriptöffnung und Dateierkennung](WARTESCHLANGE_UND_DATEISCHUTZ.md). Neue Module `queue_control.py` und `media_history.py` gehören in alle Engine-Paketlisten. SQLite wird additiv um Queuezustand, Reihenfolge, Abbruchanforderungen und Ergebnisbeziehungen erweitert; lokale Datenbank/Arbeitskopien und vorhandene Historie erhalten.

Zusätzliche Dienst-CLI-Aktionen: `move-queue JOB_ID BEFORE_ID` (0 bedeutet Ende), `queue-pause on|off`, `cancel-job JOB_ID`, `cancel-queue`. `status` liefert `queue` vollständig und unabhängig vom begrenzten terminalen Verlauf sowie `queue_paused` und `cancel_requested` am aktuellen Auftrag. Testoberfläche niemals mit produktiven Abbruchaktionen prüfen. Produktivupdates nach Null-Aktiv-Guard und vollständiger verifizierter Profil-/Codesicherung durchführen; Modelle/Laufzeit unverändert lassen. Echte QML-Interaktion und native Paketprüfung stehen im Funktionsbericht. Gemeinsame Änderungen unter macOS ungeprüft.

### Vorherige Neuinstallationsabnahme

Die Windows-Neuinstallationsabnahme vom 18.11.2026 verwendet aktuell den [Preview-4-Download](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.3.2-windows-preview.4). Interne Paketversion 1.3.1, App-Code `f35bff9f8f1222d176b987382d3214dfbd9148c1`; ZIP-SHA-256 `1be623b71f02177e46f402b43a53cf4232bc5e8bae513b7263c1c12553ba241a`. Vollständige leere Einrichtung von Preview 2 und anschließende reguläre GitHub-Updates auf Preview 3/4 mit Profilsicherung und erhaltenen Modellen unterscheiden. [Laufender Bericht und genaue Prüfstände](WINDOWS_ABNAHME_2026-11-18.md). Keine gemeinsame Integration vor Mac-Gegenprüfung.

`scripts/check-windows-login.py PRIVATE_CONFIG.json` ist ein einmaliger Beobachter für die echte Windows-Anmeldung. Er startet die App nicht selbst, verlangt einen neuen Boot gegenüber `prepared_boot_time`, prüft genau einen Hintergrund-GUI-/Supervisor-/Dienstprozess des erwarteten Pakets und legt erst danach eine synthetische Aufnahme im isolierten Prüfordner ab. Die private Konfiguration enthält `app`, `profile`, `incoming`, `fixture`, `report`, `prepared_boot_time`, `code_commit` und den exakten `observer_run_value`. Ein eigener HKCU-Run-Wert `VoxDropAcceptanceObserver` startet den Beobachter; nach neuem Boot entfernt er nur diesen Wert und nur bei übereinstimmendem Befehl. Der produktive VoxDrop-Anmeldestart bleibt erhalten. Das Skript und seine Registrierung allein belegen noch keinen bestandenen Neustart.

Für den temporären Run-Wert einen kurzen lokalen Bootstrap verwenden: Windows dokumentiert höchstens 260 Zeichen pro [Run-Befehlszeile](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys). Der ursprünglich vorbereitete lange Arbeitsordneraufruf hatte 298 Zeichen und wurde vor dem echten Neustart durch einen 151-Zeichen-Aufruf ersetzt. Der Beobachter verweigert inzwischen längere Befehle. Ein nativer Aufruf des tatsächlichen kurzen Bootstrap im selben Boot bestätigt: keine App gestartet, keine Produktivänderung, keine falsche Anmeldung bestanden und Registrierung erhalten. Private Pfade/Konfiguration/Bootstrap und Ergebnisse nicht veröffentlichen.

Für den Bootnachweis zusätzlich `prepared_windows_boot` aus `Win32_OperatingSystem.LastBootUpTime` speichern; der Beobachter liest denselben nativen Wert verborgen über PowerShell/CIM und vergleicht die UTC-Zeitpunkte. `psutil.boot_time()` bleibt Diagnosewert: dessen berechneter Fließkommawert variierte beim Vorcheck um weniger als eine Mikrosekunde und ist für exakte Gleichheit ungeeignet. Der korrigierte native Negativtest und die anschließende Sicherungsvorprüfung bestanden. Sicherheits- und Windows-Anmeldedialoge werden nicht automatisiert.

Vor jeder Aufgabe gelten die verbindlichen Arbeitsregeln. Der Projektstatus enthält die nachgewiesenen Prüfstände und offenen Fehler. [Arbeitsregeln](../AGENTS.md) · [Projektstatus](PROJEKTSTATUS.md)

## Repository und Zusammenarbeit

Das gemeinsame Repository ist `https://github.com/adriantagonist87/VoxDrop.git`. Für einen neuen Rechner genügt ein normaler Clone.

```sh
git clone https://github.com/adriantagonist87/VoxDrop.git
cd VoxDrop
git fetch origin
git switch main
git status --short --branch
git rev-parse HEAD
```

`main` ist die gemeinsame geprüfte Basis für macOS und Windows. Neue Aufgaben beginnen auf dem aktuellen `origin/main`. Vorhandene Branches werden regulär ausgecheckt. In gemeinsam genutzten Arbeitskopien prüft Codex vor dem Wechsel lokale Änderungen.

```sh
git fetch origin
git switch main
git merge --ff-only origin/main
git switch -c fix/windows-start-diagnose
```

Commits und Statusupdates auf dem Aufgabenbranch machen Änderungen für den anderen Rechner nachvollziehbar. Nach Push folgt die Integration über den üblichen GitHub-Review-/Merge-Ablauf im beauftragten Umfang. Beim nächsten Codex-Lauf wird der Remote-Stand erneut abgeglichen.

Die Mac-Arbeitskopie wurde für diese Zusammenarbeit an die öffentliche Historie angebunden. Ihre frühere lokale Historie war zunächst im lokalen Branch `archive/macos-local-before-shared-github` gesichert. Bei der ausdrücklich beauftragten vollständigen Deinstallation einschließlich alter Arbeitskopien am 17.11.2026 wurde dieser lokale Branch entfernt und das Repository frisch von GitHub geklont. Für neue Arbeiten dienen `origin/main` und die freigegebenen Aufgabenbranches als gemeinsame Basis.

## Architektur und Rolle des Mac mini

Der Nutzer hat das Betriebsmodell am 17.11.2026 bestätigt. VoxDrop läuft als eigenständige macOS-App auf dem Mac mini und als eigenständige Windows-App beispielsweise auf einem Büro-PC in einem anderen Netzwerk. Jede App führt die KI-Verarbeitung auf ihrem eigenen Rechner aus und erreicht lokale Ordner beziehungsweise SMB-Freigaben aus ihrem jeweiligen Netzwerk.

Der Mac mini ist gleichzeitig Entwicklungs-, Test- und Build-Rechner. Die Bezeichnung „Mac als KI-Server“ ist für diesen Stand als lokale KI-Laufzeit einzuordnen. Die implementierte Schnittstelle zwischen Desktop-App und KI ist eine lokale Prozessschnittstelle. GitHub führt den gemeinsamen Quellstand zusammen.

```mermaid
flowchart TD
    M["macOS · Swift-Launcher"] --> Q["Gemeinsame Qt-/QML-Desktop-App"]
    W["Windows · C-Launcher und uv-Laufzeit"] --> Q
    Q --> C["controller.py · lokale CLI-Unterprozesse"]
    C --> S["watch_service.py · Ordnerprüfung und Warteschlange"]
    S <--> D["Lokale SQLite-Historie und Arbeitskopien"]
    S --> T["transcription_worker.py · Prozess pro Aufnahme"]
    T --> V["voxdrop.py · Dekodierung und Transkription"]
    V --> A["Qwen oder Whisper auf dem jeweiligen Rechner"]
    V --> P["pyannote und optional DOVER-Lap"]
    S <--> F["Lokale Medienordner oder SMB-Freigaben"]
```

- `desktop/desktop.py` startet Qt, Fenster und Einzelinstanz-Erkennung. `QLocalServer`/`QLocalSocket` dienen zum Wiederöffnen derselben lokalen Profilinstanz.
- `desktop/window_state.py` aktiviert das vorhandene Fenster und erhält dessen normalen, maximierten oder Vollbildmodus. Für erneutes Anzeigen `setVisible(True)` verwenden; `QWindow.show()` setzt auf Desktop-Systemen den Standardmodus und kann eine vorhandene Maximierung aufheben. Minimierte Fenster kehren in ihren zuletzt sichtbaren Modus zurück.
- `desktop/controller.py` ruft `watch_service.py` per `subprocess` auf. Einstellungen und Status werden als JSON übertragen.
- `watch_service.py` verwaltet Dateiversionen, SQLite-Aufträge, eine serielle Verarbeitung, Fehler, Wiederholungen und die Ergebnisveröffentlichung. Hängende Ordnerprüfungen sind in zeitbegrenzten Unterprozessen isoliert.
- `transcription_worker.py` führt eine Aufnahme im eigenen Prozess aus und misst Spitzenbelegung. Fortschrittsereignisse kommen über Standardausgabe mit dem Präfix `smb-transcription:`.
- `voxdrop.py` verwendet aTrain/PyAV für Audio, Qwen oder Whisper für ASR, optional pyannote und DOVER-Lap für Sprecher. `silence.py` hält die Rückrechnung der Zeitstempel bei ausgelassenen Pausen vor.
- `qwen_backend.py` startet den Qwen-Unterprozess. Auf macOS nutzt er MLX. Unter Windows verzweigt er in `qwen_cuda.py` mit Transformers/PyTorch.
- `smb_paths.py` und `platform_io.py` kapseln Pfadauflösung, Dateioperationen, Sperren und Prozessflags.

Aktuelle Nutzerregel ab Windows Preview 13: Fenster-X blendet in den Systemtray aus und lässt die App weiterlaufen; Minimieren legt das Fenster in die Taskleiste. Ohne Tray minimiert auch X in die Taskleiste. Erst „VoxDrop beenden“ im Tray beziehungsweise natives App-Beenden stoppen Überwachung und alle eigenen Prozesse und entladen Modelle aus RAM/VRAM. Einstellungen, Queue und Modelldateien bleiben gespeichert. [Native Abnahme und Mac-Übergabe](FENSTER_TRAY_UND_TASKLEISTE.md).

## Plattformabhängigkeiten

| Bereich | macOS | Windows |
| --- | --- | --- |
| Ziel | Apple Silicon, Bundle-Mindestversion macOS 26.2 | Windows 11 x64, NVIDIA RTX 5060 mit 8 GB oder kompatibel leistungsfähiger |
| App-Einstieg | `macos/Launcher.swift` lädt `libpython3.12.dylib` und ruft `Py_BytesMain` auf. Der native App-Prozess bleibt erhalten. | `windows/launcher.c` setzt Benutzerpfade, richtet per uv die gesperrte Laufzeit ein und startet `pythonw.exe`. `--diagnose` startet `python.exe`. |
| Gemeinsames GUI | PySide6 Essentials/Shiboken6 6.10.2, QML, Basic-Stil, gebündeltes Inter | Dieselben QML-/Controller-Dateien, **UNGEPRÜFT unter Windows** |
| Qwen | MLX-Audio 0.6.5, separate Qwen-Packages, Metal/CPU | Transformers 5.22.0, PyTorch 2.9.1+cu128, CUDA/CPU. ASR und Aligner werden nacheinander geladen. **UNGEPRÜFT unter Windows**. |
| Whisper | CTranslate2 4.9.0 aus `metal/`, Gerät `mps`, FP16 | CTranslate2 4.8.0, CUDA FP16, Torch-DLL-Pfad. **UNGEPRÜFT unter Windows**. |
| Modelle | `qwen-models.json` | `qwen-windows-models.json`, eigener Format-/Dateibestand |
| DOVER-Lap | Separate `.runtime/dover-packages`, NumPy-2-Anpassung im Bootstrap | Cross-Build übernimmt diese Packages und lädt den unbenutzten nativen DER-Import erst bei Bedarf. **UNGEPRÜFT unter Windows**. |
| Anmeldestart | `login_agent.py`, `~/Library/LaunchAgents/local.voxdrop.worker.plist`, App-Launcher mit `--background` für Menüleiste und Dienst | HKCU `Software\Microsoft\Windows\CurrentVersion\Run`, Wert `VoxDrop`, EXE mit `--background`. Registry-Adapter isoliert geprüft; echter Windows-Neustart weiterhin **UNGEPRÜFT**. |
| SMB | Bereits eingehängte Freigabe, Auflösung über `/sbin/mount -t smbfs` | Netzlaufwerk, UNC oder SMB-URL mit Windows-Zugangsdaten. **UNGEPRÜFT unter Windows**. |
| Dateischutz | `fcntl`, `O_NOFOLLOW`, exklusives `renamex_np` | `msvcrt`, Reparse-Point-Prüfung, Windows-Prozessflags und Umbenennung. **UNGEPRÜFT unter Windows**. |
| RAM-Messung | Physischer Footprint über `proc_pid_rusage` | Prozess-RSS über psutil, **UNGEPRÜFT unter Windows**. Die Kennzahl ist plattformabhängig. |
| Pakete | Swift, AppKit/Icon-Werkzeuge, codesign, hdiutil, DMG | Vorhandener Build auf macOS mit Zig, Windows-EXE und portablem ZIP |

Linux ist eine offene Portierungsaufgabe. Die aktuelle Hardwareauswahl und mehrere POSIX-/macOS-Zweige benötigen dafür Anpassung und Zielsystemtests.

## Daten und Konfiguration

Das Desktop-Standardprofil liegt unter `~/Library/Application Support/VoxDrop` beziehungsweise `%LOCALAPPDATA%\VoxDrop`. Unter macOS liegen Modellgewichte und Download-Cache im Unterordner `data` des Benutzerprofils, auch bei AppTranslocation. Einstellungen, Verlauf und temporäre Medien bleiben im Benutzerprofil. Ein für die GUI gesetztes `VOXDROP_PROFILE` wählt ein isoliertes Profil samt eigenem Modellspeicher. `VOXDROP_MODEL_DATA` kann für einen gezielten Installationstest einen separaten Modellspeicher wählen. CLI-Werkzeuge erhalten die Pfade ausdrücklich über `--state-dir`, `--model-data` oder `--data-dir`.

| Pfad im Profil | Inhalt |
| --- | --- |
| `config.json` | Ordner und Verarbeitungseinstellungen |
| `layout.ini` | Spaltenbreiten und weitere GUI-Einstellungen |
| `data/models/` | Modellgewichte unter macOS und bei Quellstarts |
| `data/huggingface/` | Modell-Cache unter macOS und bei Quellstarts |
| `service/jobs.sqlite3` | Historie und Warteschlange, SQLite mit WAL |
| `service/jobs/<id>/` | Temporäre Medien-/Transkript-Arbeitsdateien |
| `service/service.log` | Dienstdiagnose |
| `service/desktop.log` | Details zu CLI-Fehlern aus dem Controller |

Unter Windows liegen die verwaltete Python-Installation zusätzlich unter `python/` und die vom Lockfile-Hash abhängige virtuelle Umgebung unter `runtime-<hash>/`. Der `ready`-Marker und die Windows-Installationssperre gehören zum Launcher. Der Launcher setzt außerdem `VOXDROP_LAUNCHER` auf seinen EXE-Pfad. Diesen Wert benötigt die GUI zur Einrichtung des Windows-Anmeldestarts.

Die zentrale Konfiguration enthält `folders`, `include_subfolders`, `create_output_subfolder`, `output_subfolder`, `interval_seconds`, `monitoring`, `model`, `hardware`, `language`, `speakers`, `speaker_count`, `dover_lap` und `skip_silence`. Historische `input_dir`/`completed_dir`-Konfigurationen haben einen Kompatibilitätspfad.

Abgelegte Ordner lösen einen einmaligen Scan aus und erzeugen persistente Aufträge mit `folder_drop` in ihren gespeicherten Einstellungen. Die dauerhafte Konfiguration behält ihre bisherigen Ordner. Für die Ablage gilt stets TXT neben Original. Bei rekursiver Überwachung sperrt die GUI den Zielunterordner, und der Dienst erzwingt dieselbe Regel. Versteckte Ordner, Symlinks/Reparse-Points und abweichende Dateisystemgeräte werden beim rekursiven Scan übersprungen.

Modell-Downloads benötigen Internet. Die eigentliche Verarbeitung schaltet Hugging Face in den Offline-Modus. SMB-Verbindungen werden durch das Betriebssystem bereitgestellt. Beim ersten Start im Mac-Standardprofil übernimmt VoxDrop gepinnte Modelldateien aus `/Applications/VoxDrop/Modelle`. Auch der frühere Installer unter `~/Applications` und sein Symlink `data` werden berücksichtigt. Die Migration prüft vorhandene Zieldateien und neue Kopien per SHA-256. Sie verwendet bei Bedarf Dateien aus dem gepinnten Hub-Snapshot und lässt den alten Download-Cache am Ursprungsort. Die Markierung `.modelle-1.8-importiert` im Profil verhindert, dass bewusst entfernte Modelle beim nächsten Start wieder erscheinen. Der nächste Download verwendet `data/huggingface`.

## macOS einrichten und starten

Voraussetzungen sind Git, Xcode Command Line Tools einschließlich Swift und ein geeigneter Apple-Silicon-Mac. Alle Befehle werden im Repository-Root ausgeführt.

```sh
sh scripts/bootstrap.sh
sh scripts/build-app.sh
```

Der Bootstrap lädt uv 0.13.7, Python 3.12.13 und den gepinnten aTrain-Commit. Er richtet aTrain, Metal, Qwen, DOVER-Lap und die Qt-Packages getrennt unter `.runtime/` ein. Der Entwicklungsbuild startet für GUI-Tests mit isoliertem Profil.

```sh
trial=$(mktemp -d "${TMPDIR:-/tmp}/voxdrop-dev.XXXXXX")
VOXDROP_PROFILE="$trial" \
  .runtime/package/VoxDrop.app/Contents/MacOS/VoxDrop
```

Beim ersten Test im leeren Profil die gewünschten Modelle über „Modelle herunterladen“ bereitstellen. Die installierte produktive App kann parallel ihr eigenes Profil verwenden.

### macOS-Tests und Diagnose

```sh
mkdir -p .runtime/test-mpl
MPLCONFIGDIR="$PWD/.runtime/test-mpl" \
  .runtime/aTrain/.venv/bin/python -m unittest discover -s tests
git diff --check
sh -n scripts/bootstrap.sh scripts/build-app.sh scripts/build-dmg.sh scripts/build-windows.sh
```

Ein direkter Dienststatus mit Testprofil verwendet den Interpreter aus dem App-Bundle.

```sh
res="$PWD/.runtime/package/VoxDrop.app/Contents/Resources"
"$res/Python/bin/python3.12" -BEs -Xutf8 "$res/Engine/watch_service.py" \
  --state-dir "$trial/service" --model-data "$trial/data" status --limit 10
```

Die `tests/`-Suite testet teilweise mit Mock-Engines. Zusätzlich sind GUI-Ereignisse, Ordnerablage, beide Modellpfade und Ausgabeorte mit synthetischen Sprachaufnahmen durch den normalen App-Einstieg zu prüfen.

Die Fensterregressionen in `tests/test_window_state.py` verwenden echte Qt-Fensterobjekte. Für eine Prüfung ohne sichtbare Fenster kann `QT_QPA_PLATFORM=offscreen` gesetzt werden. Die native Cocoa-Prüfung erfolgt ohne diese Variable in einer angemeldeten macOS-Sitzung. Ein erfolgreicher Offscreen-Test belegt noch kein natives Dock-/Taskleistenverhalten. Bei Änderungen an der Aktivierung zusätzlich das vollständige QML-Fenster über Controller-Signal, Einzelinstanz-Socket und Plattformaktivierung prüfen.

### macOS-Pakete und Installation

```sh
sh scripts/build-app.sh
codesign --verify --deep --strict .runtime/package/VoxDrop.app
sh scripts/build-dmg.sh
cd .runtime/package
shasum -a 256 VoxDrop-1.3.0-macOS-arm64.dmg > VoxDrop-1.3.0-macOS-arm64.dmg.sha256
shasum -a 256 -c VoxDrop-1.3.0-macOS-arm64.dmg.sha256
```

Für andere Versionen die aus `macos/Info.plist` erzeugten Dateinamen verwenden. Das DMG enthält den Programmordner `VoxDrop`, einen Applications-Link und den aTrain-Quellstand. Bei einer Neuinstallation wird der ganze VoxDrop-Ordner nach Programme gezogen. Bei einem manuellen Update wird die App innerhalb des bestehenden VoxDrop-Ordners ersetzt, sodass der Modellspeicher erhalten bleibt. Der zugehörige Qt-/PySide-Quellcode wird als separates Release-Asset bereitgestellt.

Die Distribution ist ad hoc signiert. Der Nutzer hat die Verwendung eines kostenpflichtigen Apple-Developer-Kontos abgelehnt. Auf einem neuen Mac gehört daher die einmalige Bestätigung unter „Systemeinstellungen → Datenschutz & Sicherheit → Dennoch öffnen“ zum Installationsablauf. [Apples Anleitung](https://support.apple.com/de-de/102445)

Bei der ersten macOS-Warnung „Fertig“ wählen und anschließend die App unter „Datenschutz & Sicherheit“ freigeben. „In den Papierkorb“ entfernt die installierte App. Den gesamten Ordner aus der DMG mit dem Finder nach Programme kopieren und die darin enthaltene App öffnen. Bei AppTranslocation muss die Oberfläche denselben Modellspeicher `~/Library/Application Support/VoxDrop/data` anzeigen und der Download dort schreiben können.

Für überwachte Ordner unter „Dokumente“, auf dem Schreibtisch oder auf Netzvolumes kann macOS eine zusätzliche Dateizugriffsfreigabe verlangen. Diese im normalen Einrichtungsablauf bestätigen und den Ordner vor dem unbeaufsichtigten Betrieb prüfen. Bei einem Login-Test die App nicht selbst öffnen: erst den tatsächlichen automatischen App-/Dienststart nachweisen, danach eine neue Testaufnahme in einem freigegebenen überwachten Ordner ablegen.

Für eine Abnahme ohne Entwicklerlaufzeit kann die Testsuite auch mit dem Interpreter des installierten Bundles ausgeführt werden. Dabei den separaten DOVER-Paketpfad ausdrücklich ergänzen, wie es die App für ihre Verarbeitung selbst übernimmt:

```sh
res="$HOME/Applications/VoxDrop/VoxDrop.app/Contents/Resources"
MPLCONFIGDIR="${TMPDIR:-/tmp}/voxdrop-test-mpl" \
  "$res/Python/bin/python3.12" -BEs - "$res/DoverPackages" <<'PY'
import sys, unittest
sys.path.append(sys.argv[1])
suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner().run(suite)
raise SystemExit(not result.wasSuccessful())
PY
```

Für ein beauftragtes Update aus der Entwicklungsumgebung dient `sh scripts/install-app.sh`. Das Script ruft den Installer `macos/install.py` auf. Er prüft das Bundle, beendet die eigenen App-/Dienstprozesse geordnet, wartet auf laufende Aufträge, übernimmt Modelle, erhält Konfiguration/Historie und aktualisiert eine vorhandene eigene Anmelderegistrierung. Der Swift-Helfer `macos/UpdateDock.swift` setzt eine vorhandene VoxDrop-Dock-Verknüpfung vom früheren Pfad auf den neuen App-Pfad. Danach lässt sich die ausgegebene App öffnen.

Für einen isolierten Installationstest sind `--applications <Testverzeichnis>` und `--profile <Testprofil>` verfügbar. Zum Entfernen aller Modelle wird der gesamte installierte VoxDrop-Ordner gelöscht. Einstellungen, Verlauf und eine eingerichtete Anmelderegistrierung werden gesondert im Benutzerkonto verwaltet.

Windows-Inferenzprozesse erhalten TMPDIR/TEMP/TMP im lokalen `transcription-*`-Verzeichnis ihres Auftrags. Damit erfasst die Auftragsbereinigung auch Qwen-Numpy-Audiodaten und Bibliotheks-Temporärdateien nach Prozessabbrüchen. Der Test `test_transcription_temp.py` verwendet einen echten kleinen abstürzenden Kindprozess und bestätigt, dass keine dekodierte Audiodatei im sonstigen System-Temp liegen bleibt. Mac-Umgebung unverändert.

## Modellphasen und GPU-Speicher

Die großen Pipelinephasen werden nacheinander ausgeführt: Qwen-ASR → ASR-Gewichte freigeben → Forced Aligner → Qwen-Prozess beenden → Sprecherpipeline; alternativ Whisper → `close()` und Referenzfreigabe/Garbage Collection → Sprecherpipeline. Die drei DOVER-Lap-Durchgänge verwenden dieselbe Sprecherpipeline nacheinander. Der Auftragsprozess endet nach dem Export des Ergebnisses; der Dienst wartet darauf, bevor der nächste Auftrag beginnt. Dadurch bleiben keine Modelle zwischen Aufträgen absichtlich im GPU-Speicher.

`tests/test_model_lifetime.py` prüft Whisper-Entladung vor Eintritt in die Sprecherphase sowie ASR- und Sprecherfehler. Hardwaremessungen müssen an den Phasengrenzen erfolgen und die übrige Desktop-GPU-Belegung berücksichtigen. Cachefreigabe allein ersetzt keine Freigabe der Modellreferenzen. Die echte Neuinstallationsabnahme umfasst beide ASR-Modelle, den Aligner, Sprecherzuordnung/DOVER und VRAM-Rückgang nach Abschluss/Abbruch.

Reproduzierbare VRAM-Phasenmessung mit vorhandenen lokalen Modellen und synthetischer Aufnahme:

```powershell
& $py -BEs -Xutf8 scripts/check-windows-model-memory.py '<App>' '<kuenstliche.wav>' '<neuer Messordner>' --model large-v3-turbo
& $py -BEs -Xutf8 scripts/check-windows-model-memory.py '<App>' '<kuenstliche.wav>' '<anderer neuer Messordner>' --model qwen3-asr-1.7b
```

Der Prüfer misst synchron vor/nach Whisper-Entladung und vor Sprecherladen bzw. nach Qwen-Prozessende, verwendet tatsächliche CUDA-/DOVER-Verarbeitung und prüft die Phasenreihenfolge. Er zeichnet GPU-Gesamtwerte inklusive Desktop auf, keinen isolierten Modellverbrauch und keinen lückenlosen Inferenzspitzenwert. Native Prüfungen auf `dbfcf833ef80617929101e321decac3219e76291` bestanden; Neuinstallation bleibt separat offen.

## Geplante Windows-Endabnahme nach Bereinigung

Für die nächste gemeinsame Sitzung ist die [Neuinstallations- und Produktivabnahme](WINDOWS_NEUINSTALLATION_ABNAHME.md) verbindlich beauftragt: zugeordnete App-/Testbestände samt Modellen, Laufzeiten, Profilen und eigenen Autostarteinträgen bereinigen; Speicherfreigabe belegen; ein passendes SHA-verifiziertes Paket direkt von GitHub vollständig frisch über EXE einrichten; alle Funktionen im tatsächlichen Produktivablauf einschließlich echtem Windows-Neustart prüfen. Keine übernommenen Modelle/Laufzeiten oder lokalen Quellüberlagerungen als saubere Neuinstallation zählen. Aktuell **GEPLANT, NICHT DURCHGEFÜHRT**.

## Windows einrichten und starten

### Windows-Arbeitsbranch: portable Daten und nativer Build

Für den unbeaufsichtigten Windows-Betrieb startet `start` jetzt einen lokalen Supervisor, der `run` nach unerwartetem Ende mit 2 Sekunden bis maximal 5 Minuten Abstand neu startet. `supervisor.lock` verhindert doppelte Supervisoren, `service.lock` weiterhin parallele Verarbeitung. Aktive unterbrochene Windows-Aufträge werden erneut eingereiht; bestehende Resultate und verifizierte Export-Arbeitsstände bleiben geschützt. Temporäre I/O-Fehler verwenden zusätzlich die persistente Tabelle `job_retries` mit 10 Sekunden bis 15 Minuten Backoff. Dauerhafte Modellfehler und Ergebniskollisionen bleiben sichtbar und erfordern eine bewusste Entscheidung.

`service.log` rotiert im laufenden Windows-Supervisor bei rund 4 MiB mit zwei Sicherungen. `bootstrap.log` enthält frühe Startfehler. `runtime_logs.py` ist Bestandteil beider Paketbuilder. Das bisherige Mac-Startverfahren bleibt erhalten. Tests für Windows-Job-Objects verwenden echte eigene Kind-/Enkelprozesse und benötigen keine neuen Systemfreigaben. Ein Ausfalltest ist keine Abnahme eines tatsächlichen Windows-Neustarts.

Reproduzierbare native Ausfallprüfung mit vorhandenen Modellen und einer künstlichen WAV-Datei:

```powershell
& $py -BEs -Xutf8 scripts/check-windows-recovery.py '<App>' '<neues lokales Testverzeichnis>' '<kuenstliche.wav>'
# Qwen einschließlich tatsächlicher dekodierter Audiodatei und Abbruchbereinigung:
& $py -BEs -Xutf8 scripts/check-windows-recovery.py '<App>' '<anderes neues lokales Testverzeichnis>' '<kuenstliche.wav>' qwen3-asr-1.7b
```

Der Prüfer verwendet ein neues isoliertes Profil, beendet ausschließlich dessen Testprozesse und prüft Dienst-Wiederanlauf, Inferenzbereinigung und Auftragswiederaufnahme. Er startet den PC nicht neu und verändert keinen produktiven Anmeldestart. Windows-CRT-Dateisperren können als errno 13 ohne WinError erscheinen; auch dieser I/O-Fehler erhält einen begrenzten Retry, ohne Rechte zu ändern.

Für den längeren Pakettest steht `scripts/check-windows-soak.py` zur Verfügung:

```powershell
& $py -BEs -Xutf8 scripts/check-windows-soak.py '<App>' '<neues lokales Testverzeichnis>' '<kuenstliche-15s.wav>' 1800
```

Der Prüfer startet die echte EXE mit neuem Profil, überwacht zwei eigene Ordner und injiziert Dateisperre, ungültiges Medium, GUI-/Dienst-/Supervisorende, Ordnerausfälle, Pause/Fortsetzen, langsames Kopieren, doppelte Startaufrufe, kurze ungültige Konfiguration und abschließenden Qwen-Modellwechsel. Er verwendet vorhandene Modelle, keine neue Einrichtung. JSON-Berichte bleiben privat, weil sie lokale Pfade enthalten. Parameter unter 1800 Sekunden sind unzulässig, damit alle geplanten Fälle stattfinden. Ein erneuter Start nach beendetem Test-Supervisor prüft den gleichen `--background`-Einstieg wie die Anmeldung, ersetzt keinen Betriebssystem-Neustart.

Nachholen der **UNGEPRÜFTEN echten Windows-Neustartabnahme**, sobald eine passende Nutzersitzung möglich ist:

1. Test-App in ihrem endgültigen beschreibbaren lokalen Ordner belassen; vorhandene Laufzeit/Modelle und eine isolierte synthetische Überwachungsablage verwenden.
2. Anmeldestart bewusst aktivieren und in Windows prüfen, dass VoxDrop als Autostart-App zugelassen ist. Pfad und gespeicherte Überwachungseinstellungen festhalten.
3. Windows tatsächlich neu starten und normal anmelden. VoxDrop dabei nicht manuell öffnen. Sichtbarkeit im Infobereich, genau einen Supervisor/Dienst und die letzte Ordnerprüfung belegen.
4. Erst nach diesem Nachweis eine neue künstliche Aufnahme ablegen; automatische Verarbeitung, TXT neben Original und unveränderten SHA-256 prüfen. Testregistrierung danach gezielt zurücknehmen und vorherige produktive Einstellungen erhalten.

Der bisherige Registry-Test verwendet stattdessen nur einen temporären HKCU-Testschlüssel und verändert keinen produktiven Run-Wert. Die vorbereitete Prüfanleitung richtet auch keinen zukünftigen Startauftrag ein. Finales Paket `bfd4e8ade80c2973cb77541571fa99a374977589`: 88 Regressionen mit sieben expliziten Skips bestanden. Der 1803,7-s-Überwachungstest auf `2889268f52c9a69a42a3c4df38a0f029323ac9e8` bestand mit 22 erfolgreichen CUDA-Aufträgen; der finale Qwen-Abbruchtest bestätigte Prozess- und temporäre Audiobereinigung sowie automatische Fertigstellung.

Im Branch `fix/windows-native-validation` liegen heruntergeladene Modelle und Hugging-Face-Cache bei einer Windows-Paketinstallation unter `VoxDrop/Modelle`. `VoxDrop/Laufzeit` enthält Python, die virtuelle CUDA-Umgebung und den uv-Cache. Der gesamte entpackte Programmordner muss beschreibbar sein. Entfernen dieses Ordners entfernt diese großen Bestände; Konfiguration/Verlauf unter `%LOCALAPPDATA%/VoxDrop` bleiben erhalten. Ein Update ersetzt App-Dateien unter Erhalt von `Modelle` und `Laufzeit`. Ältere Pakete verwendeten externe Verzeichnisse; diese werden nicht stillschweigend gelöscht oder als migriert behauptet.

`VOXDROP_PROFILE` isoliert Konfiguration/Verlauf. Beim neuen Windows-Paket bleiben Modelle trotzdem neben der EXE. `VOXDROP_MODEL_DATA` ist die ausdrückliche Überschreibung für Entwicklerprüfungen. Quellstarts ohne Paketmarker behalten ihren bisherigen Profilspeicher. Der Mac-Speicherpfad bleibt unverändert; Gegenprüfung **UNGEPRÜFT unter macOS**.

Ein nativer Entwicklungsbuild benötigt Python 3.12 und Zig 0.15.2 sowie den unveränderten, geprüften Referenz-Download v1.3.1. Zig stammt aus dem [offiziellen Downloadindex](https://ziglang.org/download/index.json); Windows-x64-ZIP-SHA-256 `3a0ed1e8799a2f8ce2a6e6290a9ff22e6906f8227865911fb7ddedc3cc14cb0c`. Aus dem sauberen, committeten Repository:

```powershell
& $py -BEs -Xutf8 scripts/build-windows.py --zig C:/Tools/zig/zig.exe `
  --base-zip C:/Downloads/VoxDrop-1.3.1-Windows-x64.zip `
  --base-sha256 b6ab4c819d9fe48db52633ab80eccf4829750e1384ae215582e2503c1ba2b897
```

Der Builder benötigt keine Mac-Werkzeuge. Er erhält Vendor-Lizenzen und Quellarchive, normalisiert Textzeilenenden für einen identischen Lockfile-Hash und schreibt `build-info.json` mit vollständigem Code-SHA, aTrain-Pin und Referenzprüfsumme. Ausgabe: `.runtime/package/VoxDrop-<Version>-Windows-x64-<SHA>.zip` samt SHA-256. Keine Veröffentlichung oder Ersetzung stabiler Assets. Native Prüfung und endgültige Ergebnisse stehen im Projektstatus.

Bei einer Windows-Netzwerkfreigabe entscheidet der Nutzer im Systemdialog selbst. Der Launcher wartet nach einem fehlgeschlagenen Setup mit „Wiederholen/Abbrechen“ und protokolliert uv unter `Laufzeit/setup.log`. Nach der Freigabe „Wiederholen“ wählen. Für Modellfehler WinError 10013 wartet die QML-Oberfläche und wiederholt den tatsächlichen Download alle fünf Sekunden, bis er gelingt oder „Warten abbrechen“ gewählt wird. Dieser reale Download ist gleichzeitig die Verbindungsprüfung für den betroffenen Python-Prozess und seine Modellziele; ein curl-Test in einem anderen Prozess wäre dafür kein Ersatz. Bei anderen Fehlern Details im privaten Desktop-/Setup-Log prüfen.

Die Meldung setzt keine offene Firewall-Anfrage voraus: „Einrichtung unterbrochen“ nennt zuerst das Setup-Protokoll; bei Fehler 10013 verweist die Oberfläche ohne sichtbare Freigabeanfrage ebenfalls auf das Protokoll. Bereits erteilte Freigaben müssen nicht pauschal erneut gesetzt werden. Ein Test mit künstlich verweigertem Download ist von einer tatsächlichen Systemanfrage zu unterscheiden.

Die Testsuite kann mit dem Release-Interpreter laufen. Beim Quellcheckout die im Referenzpaket enthaltenen `Engine`- und `DoverPackages`-Verzeichnisse an `sys.path` anhängen, damit die unveränderten Vendor-Abhängigkeiten gefunden werden. `QT_QPA_PLATFORM=offscreen` prüft Qt-Logik; native Fenster zusätzlich ohne diese Variable prüfen. Mac-Migrationstests sind unter Windows explizit übersprungen; Symlinktests melden WinError 1314 als fehlendes Recht, während rekursive und normale Dateiabläufe weiter geprüft werden. Keine Aktivierung von Entwicklermodus oder Änderung von Sicherheitsrichtlinien erforderlich.

`tests/test_desktop_window.py` lädt zusätzlich das vollständige QML-Fenster mit isolierten Einstellungen. Die Vollbild-Minimierungsregression wartet auf native Fensterereignisse; der frühere unmittelbar abgefragte Qt-Zustand allein verfehlte den Windows-Zwischenzustand. Für native Abnahme `QT_QPA_PLATFORM` entfernen; für kontrollierte Skalierung `QT_SCALE_FACTOR=1`, `1.25` oder `1.5` vor dem jeweiligen Prozessstart setzen. Windows behandelt den kurzzeitigen `Windowed`-Zustand beim Minimieren erst nach Abschluss des Ereigniswechsels als bewusste Normalmoduswahl. Den Mac-Ablauf separat gegenprüfen.

Die folgenden ursprünglichen Release-/Quellstartbefehle beschreiben v1.3.1. Die tatsächlich ausgeführten Windows-Prüfungen und die neue portable Ablage stehen oben und im Projektstatus; nicht aufgeführte Varianten bleiben **UNGEPRÜFT unter Windows**.

Die ZIP vollständig entpacken und `VoxDrop.exe` öffnen. Der Launcher führt im Ordner `windows/` folgenden Einrichtungsschritt mit dem mitgelieferten `tools/uv.exe` aus.

```text
uv sync --locked --no-dev --managed-python --python 3.12.13
```

Danach startet er `Desktop/desktop.py` mit der eingerichteten `pythonw.exe`. Voraussetzung ist eine passende Windows-x64-/NVIDIA-Umgebung gemäß `windows/README.md`. Der Diagnoseeinstieg ist `VoxDrop.exe --diagnose`. [Windows-Paket](../windows/README.md) · [Diagnoseauftrag](UEBERGABE_WINDOWS.md)

### Windows-Quellstart in einer isolierten Entwicklungsumgebung

Diese Schritte sind ein aus dem Code abgeleiteter, **UNGEPRÜFTER Windows-Einrichtungsweg**. Benötigt werden Git und uv. PowerShell steht im Repository-Root. Prüfe nach jedem Programmaufruf den Exitcode.

```powershell
$repo = (Get-Location).Path
New-Item -ItemType Directory -Force .runtime | Out-Null
$env:UV_PROJECT_ENVIRONMENT = Join-Path $repo '.runtime\windows-venv'
uv sync --directory windows --locked --no-dev --managed-python --python 3.12.13
if ($LASTEXITCODE -ne 0) { throw 'Windows-Laufzeit konnte nicht eingerichtet werden.' }
$py = Join-Path $env:UV_PROJECT_ENVIRONMENT 'Scripts\python.exe'

git clone https://github.com/aTrainTranscription/aTrain.git .runtime/aTrain
git -C .runtime/aTrain checkout --detach ea8a7057857220b4299c0ba0b2aaf6def2f35b87
uv pip install --python $py --no-deps .runtime/aTrain
if ($LASTEXITCODE -ne 0) { throw 'aTrain konnte nicht installiert werden.' }

$env:VOXDROP_PROFILE = Join-Path $repo '.runtime\dev-profile-windows'
& $py -BEs -Xutf8 desktop/desktop.py
```

Bei vorhandenem aTrain-Checkout dessen Änderungen und Pin prüfen, bevor er weiterverwendet wird. Für DOVER-Lap zusätzlich die im passenden Windows-Release enthaltenen `DoverPackages` nach `.runtime/dover-packages` der Quell-Arbeitskopie übernehmen. Das Paket enthält die Build-Anpassungen aus `scripts/bootstrap.sh` und `scripts/build-windows.sh`. Den Quellstart zunächst mit deaktiviertem DOVER-Lap isolieren, anschließend dessen vollständigen Lauf prüfen.

### Windows-Tests und Logs

```powershell
New-Item -ItemType Directory -Force .runtime/test-mpl | Out-Null
$env:MPLCONFIGDIR = Join-Path $repo '.runtime\test-mpl'
& $py -m unittest discover -s tests
git diff --check
```

Der Gesamtlauf hat bekannte Plattformannahmen unter TEST-01. Importfehler, fehlende Voraussetzungen, übersprungene Tests und echte Funktionsfehler im Ergebnis getrennt erfassen. Gemeinsame Tests lassen sich zur Diagnose dateiweise ausführen.

```powershell
& $py -m unittest discover -s tests -p test_multi_folders.py
& $py -m unittest discover -s tests -p test_watch_service.py
& $py -m unittest discover -s tests -p test_qwen_backend.py
```

Für ein entpacktes Release benutzt der Controller das Profil und die Laufzeit des Launchers. Die vollständige Abfrage dieses Interpreters sowie Befehle für Diagnose und Modell-Setup stehen im Übergabeauftrag.

### Windows-Paket bauen

Der vorhandene reproduzierte Build läuft auf dem Mac nach dem Bootstrap. Benötigt werden ein ausführbares Zig und das offizielle Windows-x64-uv-Archiv zusammen mit seiner `.sha256`-Datei.

```sh
sh scripts/build-windows.sh /pfad/zu/zig /pfad/zu/uv-x86_64-pc-windows-msvc.zip
```

Das Script prüft die uv-Prüfsumme, erstellt Icon-Ressourcen und ein `x86_64-windows-gnu`-GUI-Programm. Es bündelt dieselben Desktop-/Engine-Quellen sowie `windows/uv.lock`, DOVER-Lap und den aTrain-Quellstand im ZIP. Die Paketversion folgt `macos/Info.plist`. Halte `windows/pyproject.toml` und den Eintrag `voxdrop-windows` in `windows/uv.lock` synchron dazu.

Ein nativer Windows-Buildweg ist als BUILD-01 offen. Änderungen am Windows-Code können zunächst über den beschriebenen Quellstart getestet und über den bestehenden Mac-Build paketiert werden. Die Tests auf dem Windows-PC bestimmen die Plattformfreigabe.

BUILD-01 ist auf dem Windows-Arbeitsbranch durch `scripts/build-windows.py` umgesetzt und nativ geprüft. Der vorstehende Mac-Cross-Build bleibt erhalten. Abschluss-Code `8b80572b1fc8196f310a89b82b526fa2112098a3`: 76 Tests, sieben explizite Skips; abschließender Lauf mit `QT_QPA_PLATFORM=offscreen` in 13,143 s. Native Tests wurden zuvor ohne diese Variable ausgeführt. Beispiel für den Quellcheckout mit paketierten Vendor-Abhängigkeiten:

```powershell
$env:MPLCONFIGDIR = Join-Path (Get-Location).Path '.runtime/test-mpl'
& $py -BEs -Xutf8 -c "import sys,unittest; sys.path.append(r'<App>/Engine'); sys.path.append(r'<App>/DoverPackages'); r=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover('tests')); raise SystemExit(not r.wasSuccessful())"
```

Zusätzlich wurden echte Dienstaufträge über `enqueue-folders`, `next_job`, `retranscribe`, `retry` und `probe_pending_folders` mit neuen lokalen Testverzeichnissen sowie einer ausdrücklich freigegebenen UNC-Testablage ausgeführt. Modelle sind dabei lokal unter `<App>/Modelle`, Auftragsdatenbanken/Arbeitskopien außerhalb des öffentlichen Repositorys. Die genauen geprüften Fälle und Messwerte stehen im Projektstatus; persönliche Testpfade und Inhalte gehören nicht in öffentliche Befehlsbeispiele.

## Dokumentation und Veröffentlichung

Nach relevanten Änderungen Projektstatus und betroffene Anleitung aktualisieren. Für Plattformtests jeweils den vollständigen getesteten Code-SHA erfassen. Die Lizenzhinweise und erforderlichen Quellcode-Assets bleiben Teil des Releaseumfangs. [Qt-Lizenzhinweise](../desktop/Qt-Lizenzen.md)

Quellcode, gemeinsame Dokumentation und der geprüfte Mac-Build werden auf `main` zusammengeführt. Windows-Prüfstände bleiben nach tatsächlich durchgeführten Tests gekennzeichnet.

### Windows-Übergabe am 18.11.2026

Der [Windows-Übergabestatus](WINDOWS_STATUS_2026-11-17.md) verweist auf PR #1 und den installierten Preview-13-Code `a5efd22a241368e5e0d8e5b9c933e39cf965b20b`. Auch im Suchfilter bedienbare Queue-Menü-/Drag-Reihenfolge, schnelle Metadaten-/optionale FTS-Inhaltssuche, Batch-Konfliktentscheidungen und native Explorer-Auswahl ergänzen die bisherigen Queue-/Dateischutz-/Windows-Korrekturen. Modelle/Lockfiles unverändert, neue additive Tabellen für Droppläne, Unterbrechung und begrenzte Sofort-Auswahl. Implementierung, exakte native Prüfstände und Mac-Checkliste stehen im Aufgabenbranch. Transparenter Icon-Master/ICO/README-Vorschau und Dokumentation auf Main aktualisiert. Zusätzlich `history_store.py`, fünf Verlaufskategorien, vollständigen Reset und nächsten Intervall-/Suchwiederimport nativ prüfen. Der neue GitHub-Abschluss integriert den gemeinsamen Entwicklungsstand; vor neuem Mac-Binaryrelease bleiben Swift-ICNS/Dock, Cocoa, Paket, SQLite, Suchprozesse und Queuepause nativ zu prüfen. Bisherige Mac-DMG bis dahin erhalten.

Aktuelle Architekturergänzung: `app_lifecycle.py` in allen Engine-Paketlisten und `desktop/command_process.py`; native App-Lebensdauer-/Cmd-Q-/Eigentümerverlustprüfung vor Mac-Integration. Vorherige Abnahmen mit unabhängigem Hintergrundbetrieb sind historische Belege, keine aktuelle Sollvorgabe.

Fensterbedienung ab Preview 13: X → Tray, Minimieren → Taskleiste, ausdrücklich Beenden → vollständiger Stopp. Diese Präzisierung auch bei allen nativen Mac-Abnahmeskripten berücksichtigen.

## GitHub-CI, Releaseprüfung und Mac-Portierung

`scripts/ci-tests.py prepare` erzeugt Testconstraints aus `windows/uv.lock` und lädt nur SHA-geprüfte aTrain-/DOVER-Quellen. `scripts/ci-tests.py run` führt die vollständige synthetische Suite aus. Die eigene Windows-CI-Venv nutzt Python 3.12.13 über uv; CPU-Torch derselben Basisversion unterstützt synthetische Sprecherprüfungen. Keine CUDA-/Modellabnahme daraus ableiten. Die CI-Umgebung wird separat vom produktiven Lockfile eingerichtet.

`scripts/verify_windows_release.py --download` prüft den finalen Download gegen `releases/v1.3.2/windows-release.json`; `--app-dir` prüft zusätzlich die 91 App-Dateien einer Installation. Persönliche Daten und Zusatzverzeichnisse werden nicht geändert. Der Release-Tag enthält Dokumentation/CI, das eingefrorene Paket behält den tatsächlichen Build-SHA a5efd22 und die unveränderten Laufzeit-/Modellpins. Unter Windows liegen aktuelle Modelle/Cache unter `<App>/Modelle`, Python/Laufzeit/uv-Cache unter `<App>/Laufzeit`; ältere Profilablagen sind historische Kompatibilitätspfade.

`main` verlangt Pull Requests, aktuelle erfolgreiche Windows-CI und gelöste Diskussionen. Keine Force-Pushes, keine Branchlöschung, Regeln auch für Administratoren. Für den Mac auf einem neuen Branch von origin/main beginnen, [Portierungsauftrag](MAC_PORTIERUNG_WINDOWS_2026-11-18.md) ausführen und erst nach nativer Abnahme die Mac-DMG/README aktualisieren.
