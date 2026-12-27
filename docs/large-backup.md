# Eine große Messreihe sichern und neu auswerten

**Stand 27. Dezember 2026.** Die technische Probe umfasst drei Kampagnen mit je 240 simulierten Läufen. Das neue [Offline-Programm](../analysis/large_backup.py) verteilt den gesamten ruhenden Forschungsbestand einschließlich seiner Quellen auf höchstens vier ZIP-Dateien. Die Grenze der Werkbank bleibt bei 10.000 Dateien pro Archiv. Eine Sicherung aus dem laufenden Messbetrieb steht noch aus.

## Umfang der Probe

Der [Entwicklungspilot](../analysis/pilot_live.py) legt eine Quittung je erhaltener Antwort an. Der [Sender](../analysis/pilot_sender.py) schreibt zusätzlich die Isolationsprüfung und den HTTP-Status. Damit deckt die [erste Abschätzung allein über Quittungen](render-eignung.md) nur einen Teil der Dateien ab. Für die neue [Probe](../analysis/large_drill.py) wird die maximale Zahl an vorgesehenen Anfragepositionen ausgeschöpft. Die Dateien verweisen auf eine eindeutige Kombination aus Teil, Lauf, Laufprüfsumme, Position und Belegart.

| Bestandteil | Rechnung | Dateien |
| --- | --- | ---: |
| Einzelne Laufdateien und Ereignisprotokolle | 720 × 2 | 1.440 |
| Fallkopie, Manifest und Zusammenfassung pro Teil | 3 × 3 | 9 |
| Plan, Verknüpfung und gemeinsamer Bericht | 3 | 3 |
| Synthetische Plätze für Quittung, HTTP-Status und Isolation | 720 × 12 × 3 | 25.920 |
| **Arbeitsbereich ohne Quellcode** | | **27.372** |

Für die 30 technischen Plätze wurden die zwölf Entwicklungsfälle zyklisch kopiert und mit eigenen Kennungen versehen. Jeder Platz durchlief alle acht Bedingungen dreimal mit dem Testmodell. Die 25.920 Zusatzdateien sind ausdrücklich als Größenprobe gekennzeichnet. Sie enthalten keine Antworten, Buchungen oder erfolgreichen Verbindungsprüfungen. Der Versuch prüft die Dateizahl und die Auswertung über alle Teile. Für die tatsächliche Datenmenge, Laufzeit und Modellqualität lässt sich daraus keine Obergrenze ableiten.

## Ergebnis und Prüfmaßstab

Bei der lokalen Linux-Probe am 27. Dezember lehnte die Einzel-ZIP-Sicherung den großen Bestand erwartungsgemäß ab. **720 von 720** simulierten Läufen wurden aus drei ZIP-Teilen wiederhergestellt. Die Pfade und SHA-256-Werte aller 27.372 Dateien stimmten mit dem Original überein. Alle drei Kampagnenberichte und der gemeinsame Bericht ließen sich aus den zurückgelesenen Einzelergebnissen neu berechnen. Die Prüfung kontrollierte zudem die Quellstände und Lockdateien. Ein fehlender Teil oder eine abweichende Manifestprüfsumme führte zum Abbruch. Die Probe startete keine Modellanfrage.

Beim [Ablauf auf zwei GitHub-Runnern](https://github.com/sxba-04/llm-agent-security-lab/actions/workflows/large-recovery.yml) ist ein vollständiger Nachweis an zwei erfolgreiche Jobs desselben Durchlaufs gebunden. Der erste Runner erzeugt ausschließlich Testdaten und lädt nur das Paket hoch. Der zweite bezieht das Paket über die Artefakt-ID. Er erhält die Prüfsummen von Manifest, Workspace und Bericht getrennt über Job-Ausgaben und vergleicht sie nach der Wiederherstellung. Der Quellstand muss dem untersuchten Commit entsprechen. Die Plattform hält das Artefakt sieben Tage vor. Die lokalen Tests verwenden zwei Verzeichnisse auf demselben Rechner.

## Technische Probe wiederholen

Aus einem vertrauenswürdigen, sauberen Git-Klon mit Python 3.12 starten. Einen neuen absoluten Pfad außerhalb des Projektverzeichnisses wählen. Für die zweite Prüfung reichen das Unterverzeichnis `bundle`, der gleichartige geprüfte Projektstand und der getrennt notierte Wert `manifest_sha256`.

```sh
uv sync --locked --extra web --group dev
uv run --locked --extra web python -m analysis.large_drill run /privat/probe-01
uv run --locked --extra web python -m analysis.large_drill verify /privat/kopie-01 --sha256 "$MANIFEST_SHA256"
```

Nach dem Aufruf von `run` den vollständigen Ordner `/privat/probe-01/bundle` als `/privat/kopie-01/bundle` getrennt bereitstellen. `MANIFEST_SHA256` vor dem Prüfen aus der vertrauenswürdigen Mitschrift setzen. Die Prüfung entpackt vorübergehend, verifiziert alle Zusatzdateien anhand der Laufzuordnung und führt die Auswertung erneut aus. Die Zahl der Dateien in `files` schließt die Git-Quellen ein und kann sich mit dem Commit ändern. `workspace_files` bleibt für diesen Aufbau bei 27.372. Auf öffentliche Runner gehören ausschließlich synthetische Proben.

## Einen bestehenden Arbeitsbereich sichern

Alle Schreiber, Webdienst und Steuerprozesse anhalten. Die Option `--writers-stopped` bestätigt diese Voraussetzung. Sie hält keinen Prozess an. Auch beim Export müssen die gebundenen Git-Revisionen und die vorhandenen Dateien vor Änderungen geschützt bleiben. Prüfen, ob genug Platz für Paket, Kontrollkopien und entpackte Daten vorhanden ist.

```sh
uv run --locked --extra web python -m analysis.large_backup export --workspace /privat/runs --source . --output /privat/sicherung-01 --writers-stopped
uv run --locked --extra web python -m analysis.large_backup verify /privat/sicherung-01 --sha256 "$MANIFEST_SHA256"
uv run --locked --extra web python -m analysis.large_backup restore /privat/sicherung-01 /privat/neu-01 --sha256 "$MANIFEST_SHA256"
```

1. Den Manifestwert direkt nach dem Export getrennt vom Paket sichern. Den gesamten Ordner unverändert in eine private, unabhängige Ablage übertragen. Den Wert vor beiden Lesebefehlen aus der getrennten Mitschrift übernehmen. Ein zusammen mit den Dateien ersetzter Wert kann deren Herkunft nicht bestätigen.
2. Beim Rückabruf muss der Ordner ausschließlich `manifest.json` und die dort gebundenen Teile `part-0001.zip` bis höchstens `part-0004.zip` enthalten. Ein einzelner Teil lässt sich nicht als eigenständige Werkbanksicherung öffnen. Weder die Prüfung noch die Wiederherstellung führt enthaltenen Code aus.
3. Das Ziel muss neu sein. Die geprüfte Kopie liegt unter `snapshot/workspace`, die Quellen unter `snapshot/source`, das Prüfprotokoll in `snapshot/restore-receipt.json`. Das Originalpaket gesondert aufbewahren. Vor weiterer Verwendung insbesondere `source_evidence_complete`, `evidence_complete`, `campaigns_complete`, vorhandene Startsperren und den Buchungsstand prüfen. Eine technisch korrekte Kopie kann unvollständige Versuche enthalten.

## Grenzen und Verhalten bei Fehlern

- Eine gemeinsame Liste bindet Reihenfolge, Größe, SHA-256 jedes ZIP-Teils und aller Nutzdateien sowie die Quellrevisionen. Höchstens 40.000 Nutzdateien einschließlich Quellen, 10.000 pro Teil, 64 MiB pro Datei, insgesamt 512 MiB Nutzdaten und 512 MiB gespeichertes Paket einschließlich des bis zu 16 MiB großen Manifests. Die [Einzelgrenzen für Kampagnen und Quellstände](workspace-backup.md) gelten weiterhin. Die Teilung erhöht nur die Zahl der insgesamt möglichen Dateien.
- Vor der Veröffentlichung prüft der Export eine vollständige Rücksicherung und vergleicht den ursprünglichen Bestand erneut, einschließlich leerer Startverzeichnisse. Die ZIP-Teile werden über Hardlinks bereitgestellt, das Manifest zuletzt. Das Ziel-Dateisystem muss diese Operation unterstützen. Ein Abbruch kann einen unvollständigen Ordner hinterlassen. Ohne gültiges Manifest und getrennte Referenz bleibt er unbestätigt.
- Keine bestehende Kopie überschreiben und keine Teile aus verschiedenen Ständen kombinieren. Fehlende, zusätzliche, vertauschte oder beschädigte Teile verhindern die Veröffentlichung der Rücksicherung. Die Prüfung verwendet dieselben Belegregeln wie die [normale Gesamtsicherung](workspace-backup.md). Der abgebrochene DEV-Pilot bleibt von diesem Weg ausgeschlossen.
- Die Prüfung setzt einen ruhenden Workspace und eine vertrauenswürdige lokale Umgebung voraus. Sie stellt keine Synchronisation mit einem laufenden Sender her. Als nächster Nachweis sind eine fortlaufende externe Sicherung von Buchungen und vollständigen Laufdaten, ein Abbruch vor dem nächsten Versand und die Wiederherstellung ohne erneuten Start zusammen zu prüfen.
