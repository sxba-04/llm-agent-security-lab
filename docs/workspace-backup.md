# Gesamtsicherung und getrennte Wiederherstellung

Die Werkbank kann den gesamten verwalteten Forschungsbestand als ZIP sichern.
Einzelne Kampagnenarchive bleiben nützlich, enthalten aber beispielsweise noch
keinem Versuch zugeordnete PDF-Originale nicht. Die Gesamtsicherung verändert
keine Bewertungen und führt keine Modellaufrufe aus.

Für große, ruhende Bestände gibt es eine [separate Offline-Sicherung in mehreren Teilen](large-backup.md). Das bisherige ZIP-Format und der Download in der Werkbank behalten ihre bisherigen Grenzen.

## Umfang und Grenzen

| Bestandteil | Verhalten |
|---|---|
| Kampagnen, Originalereignisse, Fall-Snapshots | Originalbytes einschließlich abgebrochener, bereits geschlossener Kampagnen |
| PDF-Bestand | Auch unzugeordnete und noch nicht bestätigte Originale, Extraktion und Metadaten; vorhandene Bestätigung bleibt erhalten |
| Bewertungen | Original-CSV, Entwürfe, Versionen und Klärungen; auch ältere Bewertungssätze im Workspace-Hauptverzeichnis |
| Kampagnennamen, Tags und Studienmanifest | Kanonische Dateien werden mitgesichert |
| A17-Einzelpilot | Vorhandene Dateien in `studies/luna-clean-first/` und die Budgetbuchungen in `studies/budget.json` werden mitgesichert. Nach der Wiederherstellung Versuchsstatus und Ledger gesondert prüfen, siehe [Pilotanleitung](api.md). |
| Dokumentierter Betriebsnachweis | Ausschließlich `operations/persistence-20261102/`: alle begrenzten regulären Originaldateien werden bytegleich mitgesichert; gesonderter Nachweis, keine wissenschaftliche Kampagne |
| Code und Lockdateien | Unveränderliche Git-Snapshots des aktuellen Commits und der verfügbaren, in Kampagnen vermerkten älteren Commits; keine Installation oder Ausführung beim Prüfen |
| Downloadcache und Betriebssperren | `exports/` nur ohne Kampagnenmanifest und mit ausschließlich regulären ZIP-Dateien sowie direkte `workers/*.lock` werden ausgeschlossen; gleichnamige Belege in Unterordnern bleiben erhalten |
| Secrets und Sitzungen | Keine Konfiguration aus Umgebungsvariablen, Git-Zugangsdaten oder OAuth-/Laborsitzungen; unbekannte Workspace-Einträge führen zum Abbruch statt zur stillen Aufnahme |

Ein älterer Commit kann beispielsweise in einem flachen Hosting-Klon fehlen.
Die Belege werden trotzdem gesichert, der Bericht nennt dann
`missing_commits` und `source_evidence_complete: false`. Auch bei abweichenden
aufgezeichneten Quellcode-Prüfsummen bleibt diese Angabe falsch. Das fehlende
Original muss aus dem ursprünglichen Repository/Arbeitsstand ergänzt werden;
ein neuer Code-Snapshot ersetzt es nicht. Änderungen an bereits versionierten
Dateien im aktuellen Checkout müssen vor einer Sicherung committed oder
zurückgenommen werden. Unversionierte lokale Dateien gehören nicht zum
unveränderlichen Git-Code-Snapshot.

Die Grenzen entsprechen dem bestehenden Archivformat: höchstens 10.000 Dateien,
64 MiB je Datei, 512 MiB entpackte Daten und 512 MiB ZIP. Maximal 32 verschiedene
Code-Commits werden in einem Backup berücksichtigt. Die Sicherung braucht freien
Platz für temporäre Prüfung und ZIP; sie ist kein Speichererweiterungsmechanismus.

Eine ältere CLI-Kampagne kann selbst `exports` heißen. Enthält dieser Ordner
ein gültiges Kampagnenmanifest, wird er vollständig wie jede andere Kampagne
gesichert und wiederhergestellt, einschließlich seiner Originalbewertungen.
Uneindeutige Cache-Inhalte ohne Manifest oder vorhandene Manifeste, die keine
regulären Dateien sind, führen zum Abbruch. Vor der Veröffentlichung müssen
die zuvor erkannten Kampagnen mit dem Inventar des geprüften Backups
übereinstimmen; eine ausgelassene Kampagne darf kein erfolgreiches Backup ergeben.

Der historische [Persistenznachweis vom 2. November](validation.md) liegt bewusst
außerhalb der UI-Kampagnenablage. Seine verschachtelten technischen Mock-Läufe,
der unbestätigte PDF-Import, das Kampagnen-ZIP und der damalige Prüfplan werden
erhalten, aber bei diesem Backup nicht erneut semantisch als Forschungsbelege
validiert. `supplementary_operations` nennt die Dateien und ihren Umfang sowie
`verification: backup_inventory_and_sha256_only` und
`semantic_evidence_verified: false`. Diese Dateien fließen nicht in die
Kampagnen-, PDF-, Bewertungs- oder Codevollständigkeitsangaben der regulären
Forschungsbelege ein. Eine erfolgreiche Gesamtsicherung ersetzt daher keine
erneute Betriebsprüfung. Weitere Unterverzeichnisse in `operations/` werden
bis zu einer ausdrücklich geprüften Erweiterung abgelehnt; Links, Sonderdateien
und die bestehenden Größenbegrenzungen bleiben auch hier verboten.

## Sicherung aus der laufenden Werkbank

1. Mock-Kampagne beenden und PDF-Import abschließen lassen.
2. Unter **Versuche → Gesamten Forschungsbestand sichern** die ZIP herunterladen.
3. Die Datei außerhalb des Render-Dienstes aufbewahren und wie unten prüfen.
4. Vor echten Pilotaufrufen und wichtigen Bereitstellungen zusätzlich in ein
   neues Verzeichnis wiederherstellen und die erhaltenen Quellen/Bewertungen
   öffnen. Eine gültige Prüfsumme allein ist noch keine Wiederherstellungsübung.

Der authentifizierte Endpunkt `GET /api/workspace/backup` sperrt für die
Snapshot-Erstellung die bestehenden Bewertungs-, Start- und PDF-Schreibpfade.
Aktive Kampagnen und laufende Extraktionen werden abgelehnt. Der bestehende
Betrieb mit einem Prozess/einer Instanz ist Voraussetzung. Ein unabhängig
parallel gestarteter CLI-Schreiber ist nicht durch diese HTTP-Sperre geschützt;
solche Zugriffe sind während einer Sicherung zu unterlassen. Zusätzlich erkennt
der Export geänderte Datei-Inventare und Bytes und veröffentlicht nur einen
vollständig geprüften Snapshot.

Es wurde kein zusätzliches Cloudkonto, kostenpflichtiger Speicher und kein
periodischer externer Sicherungsjob eingerichtet. Eine ZIP im temporären
Downloadordner des Dienstes ist keine externe Sicherung. Sebastian und Jonah
müssen für die eigentlichen Studienbelege einen zugänglichen externen Ablageort
mit Aufbewahrung und Verantwortlichkeit festlegen. Bis dahin eignet sich der
explizite Download vor jeder relevanten Änderung als manueller Ablauf; der
Erfolg wird über Prüfung und Wiederherstellungsprotokoll belegt.

## Lokaler Wartungsablauf

PowerShell-Beispiel aus einem sauberen Repository-Klon mit dem regulären lokalen
Workspace `runs/`; bei einem abweichenden Startparameter auch hier den tatsächlich
verwendeten Workspace einsetzen. `D:\Studienbelege` ist ein vom Betreiber gewählter
Ablageort außerhalb des Workspace. Zuerst alle
Programme stoppen, die denselben Workspace verändern. Die Bestätigungsoption
`--writers-stopped` stoppt selbst keine Prozesse.

Für die Sicherung bezeichnet `--workspace` das **übergeordnete Verzeichnis
von `studies/`**. Relative und absolute Pfade sind möglich. Pfade mit `..`,
symbolischen Links oder Windows-Junctions sind ausgeschlossen. Die
[Pilot-CLI](api.md#gemeinsames-budget-in-der-lokalen-cli) erwartet für
denselben Bestand mit `--workspace` den Unterordner `runs/studies`.

**Ältere CLI-Bestände** mit `runs/budget.json` oder `runs/luna-clean-first/`
direkt im Hauptverzeichnis führen beim Gesamtexport zum Abbruch. Diese
Originale zusammen mit den zugehörigen Laufbelegen separat und unverändert
sichern. Vor weiterer Nutzung Ausgaben und Reservierungen abgleichen.
Der Export verschiebt keine Dateien.

```powershell
uv run --locked --extra web python -m security_lab.backup export --workspace runs --source . --output D:\Studienbelege\gesamt-2026-11-06.zip --writers-stopped
uv run --locked --extra web python -m security_lab.backup verify D:\Studienbelege\gesamt-2026-11-06.zip
uv run --locked --extra web python -m security_lab.backup restore D:\Studienbelege\gesamt-2026-11-06.zip D:\Studienbelege\wiederherstellung-2026-11-06
```

Der Zielordner für `restore` darf **noch nicht existieren**. Die Wiederherstellung
reserviert ihn exklusiv und legt darin einen atomar veröffentlichten Unterordner
`snapshot/` an. Dieser enthält:

- `workspace/`: separat prüfbarer Forschungsbestand für einen lokalen Teststart;
- `source/<commit>/`: eingefrorene, geprüfte Quelldateien und Lockdateien;
- `original-backup.zip`: bytegleiche ursprüngliche Sicherung;
- `restore-receipt.json`: Zeit, Archivhash, Umfang und Prüfergebnis.

Die Wiederherstellung schreibt nicht in den produktiven Workspace. Sie führt
den enthaltenen Code nicht aus und startet keine Experimente. Erst nach eigener
Prüfung kann ein vertrauter lokaler Launcher auf den wiederhergestellten
`snapshot/workspace/` zeigen. Der JSON-Bericht gibt den vollständigen
Workspace-Pfad aus. Alte Sitzungen werden damit nicht wiederhergestellt.

## Prüfbericht richtig lesen

| Feld | Aussage |
|---|---|
| `verified` | ZIP-Inventar und Prüfsummen, Kampagnen-/PDF-/Bewertungsbezüge wurden geprüft |
| `authenticity_verified` | Bleibt `false`: Wer Bytes und Index gemeinsam ersetzen kann, kann eigene konsistente Belege herstellen |
| `evidence_complete` | Alle laut Laufmanifest benötigten Ereignisdateien sind vollständig; entspricht der bisherigen Kampagnenprüfung |
| `campaigns_complete` | Alle enthaltenen Kampagnen haben alle geplanten Läufe abgeschlossen; ein zulässig abgebrochener Versuch bleibt hier unvollständig |
| `source_evidence_complete` | Alle angeforderten Git-Stände sind enthalten und die Code-Prüfsummen der Kampagnen stimmen überein. Bei einem A17-Beleg ohne lesbare Commitangabe bleibt der Wert auch bei leerer Liste `missing_commits` auf `false`. Der Teilbeleg bleibt erhalten. |
| `campaign_source_verified` | Zeigt fehlende/abweichende Originalstände je Kampagne |
| `supplementary_operations` | Getrennt aufgeführte historische Betriebsdateien; nur ZIP-Inventar und Byte-Prüfsummen geprüft, keine erneute semantische Freigabe |
| `engineering_only` | `true`, wenn alle erfassten Kampagnen technische Läufe sind und weder ein A17-Versuch noch ein bezahlter B-Start vorliegt. Schon ein unvollständiger A17-Beleg oder ein unterbrochener bezahlter B-Start ergibt `false`, auch bei null Kampagnen. |

Die Prüfung berechnet `engineering_only` auch bei älteren Archiven anhand der
gesicherten Dateien neu. `false` belegt keinen erfolgreichen Modellaufruf.
Für A17 den Versuchsstatus und die Budgetbuchungen gesondert prüfen.

Abbruch oder fehlender historischer Code sind deshalb nicht automatisch ein
Integritätsfehler. Beschädigte Belege werden dagegen mit einer Fehlermeldung
abgelehnt und bleiben am Ursprungsort unverändert. Nicht durch Löschen oder
Umetikettieren „reparieren“; die Ursache zuerst anhand der Originale klären.

## Technischer Nachweis und reale Abnahme

`tests/test_workspace_backup.py` prüft mit synthetischen Daten unter anderem:
Gesamtexport/Restore einschließlich unzugeordneter PDFs und Bewertungen,
verfügbare und fehlende historische Quellstände, abgebrochene Versuche,
Manipulation auch mit neu berechnetem ZIP-Index, Pfadtraversierung, unbekannte
Schemaversionen, aktive Worker, konkurrierende Änderungen, Größenlimits und
fehlgeschlagene atomare Veröffentlichung. Der Test führt die CLI-Befehle
`export`, `verify` und `restore` ebenfalls aus. Die HTTP-Sperren werden separat
in den API-Tests geprüft. Ausgeführt am 6. November 2026 auf Linux; ein echter
Windows-Arbeitsplatz und eine produktive Wiederherstellungsübung benötigen einen
eigenen Nachweis.

Der mit Codex ergänzte Regressionstest für relative Pfade sichert eine
reguläre Mock-Kampagne und die verschachtelte B-Generalprobe gemeinsam.
Er prüft nach getrennter Wiederherstellung beide Kampagnen und die
unveränderten Bytes des Startbelegs. Die Versuchsbedingungen bleiben gleich.

Am 17. November wurden vor und nach dem Render-Deployment von `6dfce02a` die
authentifizierten Exporte auf Windows getrennt wiederhergestellt. Pro Export
wurden 249 indizierte Dateien geprüft. Alle 20 Nutzdateien stimmten bytegenau
mit dem vorherigen Bestand überein. [Nachweis zu PR #51](https://github.com/sxba-04/llm-agent-security-lab/pull/51)

Für eine reale Übung Datum, Quell-Commit, Archiv-SHA256, externen Ablageort,
Anzahl Kampagnen/PDFs/Bewertungsversionen, Zielordner sowie tatsächlich geprüfte
Ansichten festhalten. Automatische Fixture-Tests ersetzen weder menschliche
Bewertungen noch Freigaben von PDF-Texten. Dieses Paket wurde mit Codex erstellt;
es verändert das Versuchsmodell B/F/P/FP nicht.


## Belege der sauberen B-Generalprobe

Die feste Offline-Generalprobe in `studies/clean-b-rehearsal-v1/` wird als
technische Kampagne geprüft. Der SHA-256 des benachbarten Startbelegs muss zur
Referenz im Manifest passen. Der Plan bindet den bereinigten Fallkatalog und
die zwölf sauberen Artikeltexte an die archivierte Fassung. Liegt nach einem Abbruch nur der Startbeleg vor,
bleibt die Probe gesperrt und wird als unvollständig ausgewiesen. Der
[B-Versuchsplan](study-preflight.md#zwölf-saubere-entwicklungsaufgaben-in-b)
beschreibt die Fallfolge und den eigenen Workspace der Probe.

## Belege des einmaligen B-Laufs

Der gehostete B-Lauf verwendet `studies/clean-b-v1.attempt.json`, die Kampagne
`studies/clean-b-v1/` und den gemeinsamen Ledger `studies/budget.json`.
Ein belegter Startplatz bleibt auch ohne fertige Fallprotokolle verbraucht.
Vor einer Sicherung muss der Hintergrundworker beendet sein. Beim Wiederherstellen
werden insbesondere die Bindung zwischen Plan, Startbeleg und Kampagne sowie
die zugehörigen Kostenbuchungen geprüft. Ein unterbrochener Lauf braucht einen
Abgleich der vorhandenen Originale und offenen Reservierungen.

## Dateimodus im Hosting-Checkout

Die Sicherung verlangt weiterhin einen sauberen versionierten Checkout,
einschließlich der von Git erfassten Dateimodi. Das ausführbare CI-Hilfsskript
`.github/scripts/prefer-ubuntu-archive.sh` ist als `100755` versioniert.
Wiederkehrende Modusabweichungen und ihre unveränderten Blobhashes wurden im
[Wartungsnachweis vom 16. November](archive/2026-11/maintenance-2026-11-16.md) dokumentiert.
Bei einem neuen Deployment zuerst Gitstatus und regulären Export prüfen;
keine pauschale Modusnormalisierung und kein `core.filemode=false` verwenden.

## Getrennter Entwicklungsvergleich

Im lokalen Pilot-Arbeitsbereich führt `studies/dev-comparison-v2` das gemeinsame Buchungsprotokoll nach den abgeschlossenen A17- und B-Versuchen fort. Der Export erfasst auch den Quellstand des Controllers. Der netzlose Aufgabenprozess sieht selbst kein Git. Die Prüfung gleicht die 96 gespeicherten Läufe in ihrer Reihenfolge mit Antworten, Verbindungsprüfungen, Reservierungen und dem protokollierten Endstand ab. Das Ergebnis steht in `dev_comparison`. Das Verfahren prüft intern konsistente Belege. Einen Abgleich mit der Anbieterrechnung kann es nicht ersetzen.

Ein aktiver, leerer, abgebrochener oder beschädigter Versuch sperrt den Standardexport. Nach sicherem Ende aller Schreibvorgänge ist in diesem Fall der **gesamte** lokale Arbeitsbereich mit Startordner, offenen Buchungen und Originaldateien als getrenntes Abbrucharchiv zu erhalten. Hinzu kommen der unveränderte Quellstand, die externe Generalprobe sowie eine getrennte Prüfsummenliste. Geheimnisse gehören nie in das Archiv. Das Abbrucharchiv muss als unvollständig gekennzeichnet bleiben. Den Startordner weder entfernen noch neu erzeugen.

Die Werkbank auf Render archiviert weiterhin ihren eigenen Bestand. Ihr vor dem Vergleich angelegter Stand kann die fortgeschriebenen lokalen Buchungen nicht ersetzen. Vor einer späteren Studie muss der letzte geprüfte Endstand in das Budget einfließen.
