# VoxDrop

<img align="right" src="docs/images/voxdrop-icon.png" alt="" width="112">

VoxDrop macht aus Audio- und Videoaufnahmen durchsuchbare Textdateien. So kannst du eine Besprechung, ein Interview oder eine Sprachnachricht später nachlesen und gezielt nach einer Stelle suchen. Die Transkription läuft auf deinem Mac oder Windows-PC. Deine Aufnahmen bleiben bei dir.

## Aktuelle stabile Version

**VoxDrop 1.8.0** ist der stabile Stand für macOS auf Apple Silicon und Windows 11 x64. Prüfsummen und Paketnachweise stehen beim gemeinsamen Release. [VoxDrop 1.8.0](https://github.com/adriantagonist87/VoxDrop/releases/tag/v1.8.0)

**[macOS-DMG herunterladen](https://github.com/adriantagonist87/VoxDrop/releases/download/v1.8.0/VoxDrop-1.8.0-macOS-arm64.dmg)** · **[Windows-ZIP herunterladen](https://github.com/adriantagonist87/VoxDrop/releases/download/v1.8.0/VoxDrop-1.8.0-Windows-x64.zip)** · [Alle Versionen](https://github.com/adriantagonist87/VoxDrop/releases)

## Hardware und System

| Paket | Prozessor und Betriebssystem | GPU und Laufzeit |
| --- | --- | --- |
| macOS | Apple Silicon (ARM64), ab macOS 26.2 | Integrierte Apple-GPU mit Metal. CPU und GPU teilen sich den Arbeitsspeicher. |
| Windows | x64-PC mit Intel- oder AMD-Prozessor und Windows 11 | Für CUDA eine kompatible NVIDIA-GPU mit Treiber für CUDA 12.8. Getestet mit RTX 5060 und 8 GB VRAM. Die Laufzeit benötigt das [Visual C++ Redistributable für x64](https://learn.microsoft.com/de-de/cpp/windows/latest-supported-vc-redist). |

**RAM und Speicherplatz.** Als Richtwert für den Einstieg sind 16 GB Arbeitsspeicher sinnvoll. Eine allgemeine RAM- oder VRAM-Untergrenze wurde bisher nicht vermessen. Der Bedarf hängt von Modell, Audiolänge und Sprecheroptionen ab. Auf dem Mac belegten Programm, beide Modelle und Download-Cache zusammen rund 11,3 GiB. Plane freien Platz für die Einrichtung und zusätzlich für Arbeitskopien deiner Aufnahmen ein. Unter Windows lädt VoxDrop beim ersten Start auch die Laufzeit herunter.

Für die Ersteinrichtung brauchst du Internet und einen beschreibbaren Programmordner. Unter **Einstellungen → Transkription → Rechengerät** kannst du auch **CPU** wählen.

Neue Windows-Profile starten mit **CPU-Schutz für alle wartenden und neuen Aufträge**. Er verarbeitet auch bereits für CUDA eingeplante Aufträge auf der CPU. Bestehende Profile behalten ihre Einstellungen. Erkennt VoxDrop während der CUDA-Verarbeitung einen Grafikfehler, pausiert die Warteschlange und der Auftrag bleibt für einen erneuten Start erhalten. [Windows-Release und bekannter Grafikvorfall](docs/WINDOWS_1.6.0.md)

Für die Rückkehr zur GPU wähle unter **Einstellungen → Transkription** das Rechengerät **NVIDIA-GPU (CUDA)** und schalte den **CPU-Schutz** aus. Speichere, stoppe den laufenden Auftrag über **■** und starte die Verarbeitung wieder mit **▶**. Der zuvor für CUDA eingeplante Auftrag beginnt auf der GPU neu. Diese Gerätewahl gilt auch bei einem regulären Wiederanlauf. [Beobachteter Windows-Langlauf](docs/PROJEKTSTATUS.md#gpu-neustart-und-timeout-bei-qwen-wortzeiten)

## Was VoxDrop kann

- **Dateien und Ordner ablegen.** Zieh eine Aufnahme oder einen ganzen Ordner ins Fenster. VoxDrop nimmt auch Dateien aus Unterordnern auf und speichert die TXT-Dateien neben den Originalen. Unterstützt werden unter anderem MP3, M4A, WAV, OPUS, MP4 und MOV.
- **Eingänge automatisch überwachen.** Lass einen oder mehrere lokale Ordner oder eingebundene Netzwerkordner prüfen. VoxDrop wartet, bis eine neue Datei stabil ist. Du kannst Ordner einzeln pausieren und die Ausgabe pro Ordner festlegen. Auf Wunsch landen Aufnahme und TXT gemeinsam in einem Ordner für Fertiggestelltes.
- **Sprache, Zeitmarken und Sprecher erfassen.** Wähle zwischen Qwen3-ASR 1.7B und Whisper Large v3 Turbo. VoxDrop erkennt die Sprache auf Wunsch automatisch, kennzeichnet Sprecher und kann lange Stille überspringen. Die Zeitmarken beziehen sich weiterhin auf die Originalaufnahme.
- **Sprecher mit DOVER-Lap genauer zuordnen.** VoxDrop kombiniert drei Prüfdurchgänge. Das kann die Zuordnung bei häufigen Sprecherwechseln und gleichzeitigem Sprechen verbessern. Die zusätzliche Prüfung kostet Rechenzeit und kann mehr Speicher belegen.
- **GPU-Auslastung reduzieren.** Senke das GPU-Budget, wenn nebenbei etwa ein BIM-Modell oder ein Video geöffnet ist. VoxDrop gibt anderen Programmen Rechenzeit, auch während eines laufenden Auftrags. Die Verarbeitung dauert dafür länger. Der Regler steuert die Rechenzeit. Lastspitzen und Speicherbedarf hängen weiterhin vom Modell ab.
- **Aufträge steuern und Ergebnisse wiederfinden.** Ändere die Reihenfolge, halte die Verarbeitung an oder starte einen Auftrag erneut. Suche im Verlauf nach Dateinamen oder im Transkripttext. Eine erneute Transkription erhält eine eigene TXT-Datei.
- **Daten sichern und mitnehmen.** Unter **Einstellungen → Import & Export** kannst du Einstellungen, Verlauf und Warteschlange sichern. Modelle sowie Aufnahmen und TXT-Dateien lassen sich separat dazuwählen. Der Import zeigt dir vorab die enthaltenen Daten und lässt dich Ordner auf dem Zielgerät zuordnen.

### Ab VoxDrop 1.6.0

- **Aufnahmen aus dem Verlauf anhören.** Der kleine Player bietet einen Zeitbalken, Lautstärke und Wiedergabetempo mit erhaltener Tonhöhe. Er öffnet auch Aufnahmen, deren Transkription fehlgeschlagen ist.
- **Verlauf aufräumen.** Markiere mehrere Einträge und entferne sie gemeinsam. Die Originalaufnahmen bleiben standardmäßig erhalten. Die Löschvorschau zeigt, welche Dateien in den Papierkorb kommen. Auf Netzlaufwerken ist diese Aktion gesperrt.
- **Modelle verwalten.** Sieh nach, welche Modelle wie viel Platz belegen, und entferne einzelne Modelle im Leerlauf. Downloads zeigen Fortschritt und Übertragungsrate. Die Erreichbarkeit der Modellserver kannst du separat prüfen.
- **Überwachung und Verarbeitung getrennt steuern.** Schalte die Ordnerüberwachung direkt in der Arbeitsübersicht ein oder aus. Beim Stopp kannst du den laufenden Auftrag sofort unterbrechen oder ihn fertigstellen und anschließend die Warteschlange anhalten.

### Persönliche Stimmprofile

Unter **Einstellungen → Stimmprofile** kannst du eine Soloaufnahme laden oder einen Text am Mikrofon vorlesen. VoxDrop erstellt daraus lokal ein Stimmprofil und schreibt bei eindeutiger Übereinstimmung den hinterlegten Namen ins Transkript. Gäste und unsichere Treffer behalten eine nummerierte Sprecherbezeichnung. [Persönliche Stimmprofile](docs/PERSOENLICHE_STIMMPROFILE.md)

## Ein Blick in die App

TGA-Schulungen, Software-Supportvideos und interne Freitagsrunden in einer Arbeitsübersicht. Alle Beispieldateien und angezeigten Auftragsdaten sind fiktiv.

![VoxDrop mit TGA-Schulungen, Software-Supportvideos und Freitagsrunden in Warteschlange und Verlauf](docs/images/voxdrop-arbeitsuebersicht.png)

<details>
<summary>Transkripte durchsuchen</summary>

Die Suche nach „Freigabe“ findet drei Transkripte, obwohl das Wort in keinem ihrer Dateinamen steht.

![Drei Volltexttreffer zur Suche nach Freigabe im Verlauf](docs/images/voxdrop-volltextsuche.png)

</details>

<details>
<summary>Verlauf und Auftragsdetails</summary>

Im Verlauf lassen sich Transkripte öffnen und Aufträge erneut ausführen. Die Details zeigen Modell, Dauer und das Verfahren der Sprecherzuordnung.

![Details einer Freitagsrunde mit Verarbeitungszeit und drei DOVER-Lap-Durchgängen](docs/images/voxdrop-auftragsdetails.png)

</details>

<details>
<summary>DOVER-Lap und GPU-Budget einstellen</summary>

![Aktive DOVER-Lap-Sprecherprüfung und GPU-Budget auf 50 Prozent](docs/images/voxdrop-sprecher-und-gpu.png)

</details>

<details>
<summary>Mehrere Ordner überwachen</summary>

Die TGA-Schulungen landen mit ihren TXT-Dateien im Zielunterordner. Bei den Supportvideos bleibt der Text neben der Quelle. Die Freitagsrunden sind vorübergehend pausiert.

![Drei überwachte Ordner mit eigenen Ausgaberegeln und Einzelpause](docs/images/voxdrop-ordnerueberwachung.png)

</details>

<details>
<summary>Einstellungen, Verlauf und weitere Daten exportieren</summary>

![Import und Export mit auswählbaren Einstellungen, Datenbanken, Modellen und Medien](docs/images/voxdrop-import-export.png)

</details>

## Installation

### macOS

1. Lade die [DMG für macOS](#aktuelle-stabile-version) herunter und öffne sie im Finder.
2. Ziehe bei einer Neuinstallation den gesamten Ordner **VoxDrop** aus der DMG nach **Programme**. Bei einem Upgrade ersetze nur **VoxDrop.app** im vorhandenen Ordner. Wirf die DMG aus und öffne **Programme → VoxDrop → VoxDrop.app**.
3. Falls macOS die App beim ersten Start blockiert, schließe die Meldung mit **Fertig**. Öffne **Systemeinstellungen → Datenschutz & Sicherheit**, wähle bei VoxDrop **Dennoch öffnen** und bestätige die Abfrage.
4. Öffne **Einstellungen → Transkription**. Der korrigierte Build zeigt als Modellspeicher `~/Library/Application Support/VoxDrop/data` an. Beim ersten Start prüft und übernimmt er die vorhandenen Modelle aus `/Applications/VoxDrop/Modelle`. Fehlen Modelle für die gewählte Konfiguration, wähle **Modelle herunterladen**.

Die oben verlinkte DMG der Version 1.8.0 verwendet noch den Modellspeicher im Programmordner und kann den Download bei einem translozierten Start blockieren.

### Windows

1. Lade die [ZIP für Windows](#aktuelle-stabile-version) herunter und entpacke sie vollständig in einen lokalen Ordner, in den du schreiben kannst.
2. Öffne **`VoxDrop.exe`** im entpackten Ordner. Beim ersten Start richtet VoxDrop seine Laufzeit automatisch im Unterordner **Laufzeit** ein.
3. Öffne **Einstellungen → Transkription → Modelle herunterladen**. Die Modelle landen im Ordner **Modelle** neben der EXE.

Sobald die Modelle eingerichtet sind, zieh eine Aufnahme ins Fenster und starte die Verarbeitung mit **▶**. Für die automatische Verarbeitung fügst du unter **Einstellungen → Ordner & Überwachung** einen Ordner hinzu und schaltest die Überwachung ein.

### Updates

Ab 1.8.0 findest du **Nach Updates suchen** unter **Einstellungen → App & Daten**. Lade eine angebotene Version in VoxDrop herunter und wähle **Aktualisieren und neu starten**. Die App wartet auf laufende Verarbeitung und setzt danach den vorherigen Zustand der Warteschlange fort. VoxDrop erhält Einstellungen, Verlauf, Stimmprofile und vorhandene Modelle. Auf dem Mac kann eine Freigabe in **Datenschutz & Sicherheit** nötig sein.

Für den einmaligen Umstieg von einer älteren Version beende VoxDrop und ersetze die Programmdateien im vorhandenen Ordner. Bewahre **Modelle** und unter Windows auch **Laufzeit** auf. Die Datensicherung findest du unter **Einstellungen → Import & Export**. [Sicherung und Gerätewechsel](docs/IMPORT_EXPORT.md)

## Gemessene Laufzeit und Speichernutzung

### Mac mini M5 Pro

Messreihe mit **16 Kombinationen** auf derselben realen MP4-Aufnahme (20:59 min Audio) auf einem **Mac mini M5 Pro mit 64 GB**. VoxDrop 1.5.0 nutzt Metal mit Qwen3-ASR 1.7B und Whisper Large v3 Turbo. Jede Variante beginnt mit einem frischen Auftragsprozess. Die Sprechererkennung ist immer aktiv, mit einem Durchgang ohne DOVER-Lap und drei mit DOVER-Lap. Die Option „Lange Stille überspringen“ blieb aus.

| Modell | GPU-Budget | DOVER-Lap | Sprache | Gesamt | Echtzeitfaktor | Sprecherphase | RAM-Spitze | Ø GPU |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Whisper | 100 % | Aus | Automatisch | 2:23 min | 8,8× | 0:47 min | 5,74 GiB | 74,4 % |
| Whisper | 100 % | Aus | Deutsch | 2:16 min | 9,3× | 0:51 min | 5,75 GiB | 71,9 % |
| Whisper | 100 % | An | Automatisch | 2:48 min | 7,5× | 1:13 min | 5,72 GiB | 79,0 % |
| Whisper | 100 % | An | Deutsch | 2:35 min | 8,1× | 1:13 min | 5,79 GiB | 75,8 % |
| Whisper | 50 % | Aus | Automatisch | 4:21 min | 4,8× | 1:35 min | 5,97 GiB | 58,3 % |
| Whisper | 50 % | Aus | Deutsch | 4:16 min | 4,9× | 1:33 min | 5,99 GiB | 62,9 % |
| Whisper | 50 % | An | Automatisch | 5:16 min | 4,0× | 2:30 min | 5,88 GiB | 66,0 % |
| Whisper | 50 % | An | Deutsch | 5:23 min | 3,9× | 2:34 min | 5,96 GiB | 64,7 % |
| Qwen | 100 % | Aus | Automatisch | 2:07 min | 9,9× | 1:11 min | 5,65 GiB | 68,5 % |
| Qwen | 100 % | Aus | Deutsch | 1:36 min | 13,1× | 0:47 min | 5,64 GiB | 85,8 % |
| Qwen | 100 % | An | Automatisch | 2:06 min | 10,0× | 1:15 min | 5,67 GiB | 87,3 % |
| Qwen | 100 % | An | Deutsch | 2:06 min | 10,0× | 1:16 min | 5,72 GiB | 87,0 % |
| Qwen | 50 % | Aus | Automatisch | 11:23 min | 1,8× | 1:34 min | 5,91 GiB | 47,1 % |
| Qwen | 50 % | Aus | Deutsch | 11:14 min | 1,9× | 1:39 min | 5,90 GiB | 48,1 % |
| Qwen | 50 % | An | Automatisch | 12:01 min | 1,7× | 2:31 min | 5,86 GiB | 49,5 % |
| Qwen | 50 % | An | Deutsch | 12:08 min | 1,7× | 2:33 min | 5,90 GiB | 49,6 % |

**Gesamt** umfasst Dekodierung, Spracherkennung und Sprecherzuordnung aus der lokalen Kopie. **Echtzeitfaktor** ist Audiolänge geteilt durch Gesamtzeit. Bei 4× dauert die Verarbeitung ein Viertel der Aufnahmedauer. **RAM-Spitze** ist der höchste gemessene Speicherbedarf des Auftragsprozesses samt Kindprozessen. Der Mac teilt sich den Speicher zwischen CPU und GPU. **Ø GPU** ist der Mittelwert der gesamten Apple-GPU aus Stichproben im Abstand von rund zwei Sekunden. Das eingestellte GPU-Budget steuert die Rechenpausen von VoxDrop. Die Messreihe erfasst Laufzeit und Speicherbedarf. Die Transkriptionsqualität wurde nicht benotet.

### Windows 11 mit GeForce RTX 5060

Alle 16 Varianten auf derselben Aufnahme lieferten ein gültiges Ergebnis. Je Variante lief ein frischer CUDA-Worker aus VoxDrop 1.5.0 unter Windows 11 Pro (Ryzen 9 7900X, GeForce RTX 5060 mit 8 GB, NVIDIA-Treiber 596.36). Die Einstellungen entsprechen der Mac-Matrix. Die Zeit umfasst die Verarbeitung bis zum fertigen Text. Zwischen den Aufträgen lagen 35 Sekunden Pause.

| Modell | GPU-Budget | DOVER-Lap | Sprache | Gesamt RTX | Echtzeitfaktor | Sprecherphase | RAM-Spitze | VRAM-Spitze | Ø GPU |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Whisper | 100 % | Aus | Automatisch | 1:41 min | 12,4× | 0:44 min | 2,29 GiB | 3,80 GiB | 55,7 % |
| Whisper | 100 % | Aus | Deutsch | 1:42 min | 12,3× | 0:44 min | 2,25 GiB | 3,80 GiB | 59,6 % |
| Whisper | 100 % | An | Automatisch | 2:06 min | 10,0× | 1:08 min | 2,26 GiB | 3,80 GiB | 64,4 % |
| Whisper | 100 % | An | Deutsch | 2:05 min | 10,1× | 1:08 min | 2,27 GiB | 3,76 GiB | 67,5 % |
| Whisper | 50 % | Aus | Automatisch | 2:59 min | 7,0× | 1:18 min | 2,27 GiB | 3,83 GiB | 36,9 % |
| Whisper | 50 % | Aus | Deutsch | 2:41 min | 7,8× | 1:09 min | 2,25 GiB | 3,70 GiB | 33,0 % |
| Whisper | 50 % | An | Automatisch | 3:24 min | 6,2× | 1:49 min | 2,26 GiB | 3,71 GiB | 30,8 % |
| Whisper | 50 % | An | Deutsch | 3:28 min | 6,0× | 1:49 min | 2,26 GiB | 3,77 GiB | 32,3 % |
| Qwen | 100 % | Aus | Automatisch | 3:50 min | 5,5× | 0:40 min | 3,19 GiB | 6,88 GiB | 50,5 % |
| Qwen | 100 % | Aus | Deutsch | 3:44 min | 5,6× | 0:40 min | 3,16 GiB | 6,77 GiB | 49,1 % |
| Qwen | 100 % | An | Automatisch | 3:49 min | 5,5× | 1:01 min | 2,77 GiB | 6,71 GiB | 59,2 % |
| Qwen | 100 % | An | Deutsch | 4:07 min | 5,1× | 1:01 min | 3,03 GiB | 6,73 GiB | 51,8 % |
| Qwen | 50 % | Aus | Automatisch | 6:55 min | 3,0× | 1:09 min | 2,75 GiB | 6,88 GiB | 25,7 % |
| Qwen | 50 % | Aus | Deutsch | 6:47 min | 3,1× | 1:09 min | 2,99 GiB | 6,85 GiB | 28,9 % |
| Qwen | 50 % | An | Automatisch | 7:33 min | 2,8× | 1:49 min | 3,24 GiB | 6,87 GiB | 29,4 % |
| Qwen | 50 % | An | Deutsch | 7:27 min | 2,8× | 1:50 min | 2,92 GiB | 6,78 GiB | 28,5 % |

**RAM-Spitze** ist der höchste gemessene Arbeitsspeicher des Windows-Auftragsprozesses und seiner Kinder. **VRAM-Spitze** und **Ø GPU** beziehen sich auf die gesamte Grafikkarte, gemessen ungefähr alle zwei Sekunden. Die unterschiedlich erfassten RAM-Werte von Windows und macOS eignen sich nur eingeschränkt zum direkten Vergleich. Die Messreihe bewertet Laufzeit und Speicherbedarf. Für die Beurteilung der Dauerstabilität am KVM ist ein durchgehender Mehrstundenbetrieb erforderlich.

### Auftragsdetails zum Langtest auf der RTX 5060

<details>
<summary>Frühere Windows-Messung mit einer anderen Aufnahme anzeigen</summary>

Die Auftragsdetails zeigen **7 min 36 s Verarbeitung** für **48 min 55 s Audio** mit Qwen und drei DOVER-Lap-Durchgängen. Die Anzeige nennt **3,40 GiB RAM** für den Auftrag. Beim selben Lauf erreichte die **gesamte Grafikkarte 7,29 GiB VRAM** in der höchsten Stichprobe. Der VRAM-Wert stammt aus einer separaten GPU-Messung und umfasst weitere Programme. [Messprotokoll](docs/WINDOWS_ABNAHME_2026-11-18.md#aktueller-paketstand-und-fortsetzung)

![Nachgestellte Auftragsdetails mit 48 Minuten 55 Sekunden Audio, 7 Minuten 36 Sekunden Verarbeitung und 3,40 GiB RAM](docs/images/voxdrop-langtest-rtx5060.png)

Nachgestellte Ansicht mit den Messwerten des echten Langtests. Dateiname und Uhrzeiten sind Beispiele.

In einer früheren kontrollierten Messung auf der RTX 5060 senkte ein GPU-Budget von 50 % die durchschnittliche Auslastung von 92,4 % auf 42,3 %. [Windows-Messprotokoll](docs/GPU_ARBEITSBUDGET.md#geprüfter-stand--windows-v134)

</details>

VoxDrop ist Open Source unter der [AGPL-3.0](LICENSE). [Hinweise für Entwickler](docs/ENTWICKLUNG.md) · [Qt-Lizenzhinweise](desktop/Qt-Lizenzen.md)
