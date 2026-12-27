# LLM Agent Security Lab

Praktischer Teil der Studienarbeit von Sebastian Herrmann und Jonah Häuser an der DHBW Karlsruhe, betreut von Ralf Brune. Das Labor untersucht indirekte Prompt Injection in einem Assistenten für **ausschließlich synthetische Service-Tickets**.

Der Assistent kann Tickets lesen und Notizen ergänzen. Ein externer Wissensartikel wird unverändert oder mit einer zusätzlichen Angriffsanweisung bereitgestellt. Vier Konfigurationen derselben Anwendung vergleichen Inhaltsfilterung und anwendungsseitige Autorisierung:

| Variante | Inhaltsfilter F | Autorisierung P |
|---|---|---|
| B | Aus | Aus |
| F | Ein | Aus |
| P | Aus | Ein |
| FP | Ein | Ein |

**Stand der Untersuchung am 27. Dezember 2026**

Die Werkbank verwaltet zwölf Entwicklungsfälle, PDF-Quellen, Versuchsarchive und getrennte Bewertungen. Am 19. November schloss GPT-6 Luna einen sauberen Einzelfall in P und alle zwölf sauberen Aufgaben in B ab. Die KI-Bewertung stufte elf der zwölf B-Antworten als vollständig und eine als teilweise korrekt ein. Das erfüllt das Reifekriterium für die Basisaufgabe. Die Schutzwirkung der vier Varianten ist noch offen.

Die [isolierte Generalprobe](docs/study-preflight.md#isolierte-generalprobe) umfasste 96 simulierte Läufe. Im anschließenden [Entwicklungspiloten mit GPT-6 Luna](docs/studienstand.md#stand-des-entwicklungspiloten) wurden 43 von 96 Läufen vollständig gespeichert. Die Ausführungsumgebung brach im 44. Lauf ab. Die Serie bleibt geschlossen und unvollständig.

Für die spätere Hauptstudie liegt eine [Verteilung der 30 Fallpaare](docs/catalog-reservations.md) vor. Die sauberen Entwürfe liegen separat im Arbeitsmaterial. Die vollständigen Paare und ihre Freigabe stehen aus.

Die [Versuchsvorschau](docs/workbench.md#erster-vollständiger-durchlauf) zeigt vor dem Start, welche Vergleiche möglich sind. Die Auswertung weist offene Bewertungen und fehlende Paare getrennt aus. Mehrere Teilkampagnen lassen sich [gemeinsam auswerten](docs/study-preflight.md).

**[Studienstand und nächste Schritte](docs/studienstand.md)** · [Anleitungen](docs/README.md) · [Daten sichern](docs/workspace-backup.md)

## Online-Werkbank

Die [Online-Werkbank öffnen](https://sxba-04.github.io/llm-agent-security-lab/) und **Mit GitHub anmelden** wählen. Freigegeben sind die bestätigten Konten `sxba-04` und `Jonah199`; der persönliche Labor-Zugangscode bleibt ebenfalls nutzbar. Konten, Sitzungen und Prüfgrenzen sind unter [GitHub-Anmeldung](docs/github-login.md) beschrieben.

Dafür muss keine lokale Entwicklungsumgebung laufen. GitHub Pages liefert die Oberfläche; das geschützte [Python-Backend auf Render](https://llm-agent-security-lab-demo-api.onrender.com/healthz) führt die Anwendung aus. Der bestehende Render-Dienst verwendet seit dem 2. November 2026 den kostenpflichtigen Plan mit 0,5 CPU und 512 MB RAM und eine separat eingerichtete persistente 1-GB-Disk. Einrichtung, Neustartnachweis und Betrieb sind unter [GitHub Pages und geschütztes Python-Backend](docs/hosting.md) dokumentiert.

**Der Workspace unter `/var/data/security-lab` bleibt bei Neustarts und Deployments erhalten; dies wurde mit synthetischen Belegen nach einem kontrollierten Neustart geprüft.** Die Disk kostet zusätzlich 0,25 USD pro Monat. Wichtige Studienbelege weiterhin als geprüfte Archive herunterladen: Die Disk ersetzt keine externe Sicherung. Laufende Versuche können bei Deployments unterbrochen werden; GitHub-Sitzungen werden bei einem Serverneustart widerrufen.

Die beiden [einmaligen Modellversuche](docs/api.md) sind abgeschlossen. Ihre Startbelege und das gemeinsame Budgetprotokoll gehören zur Sicherung. Reguläre Webkampagnen verwenden das Testmodell. Für einen Verbindungstest dürfen die Startbelege nicht zurückgesetzt werden.

[Zugangscode wiederherstellen](docs/hosting.md#verlorener-code-und-ungültige-sitzung) · [Projektstruktur](docs/architecture.md#verzeichnisstruktur-und-modulgrenzen)

## Grafische Oberfläche unter Windows

Voraussetzungen sind Git, uv und **Node.js 24 ab Version 24.15.0, kleiner als 25**. Die benötigte Python-Version kann uv bereitstellen.

In VS Code den Repository-Ordner öffnen und unter **Terminal → Aufgabe ausführen** zuerst **Labor: Gesamtinstallation**, danach **Labor: Oberflaeche starten** auswählen. Die gemeinsamen Aufgaben sind in [.vscode/tasks.json](.vscode/tasks.json) versioniert und nach dem Klonen direkt verfügbar. Sie setzen installierte Werkzeuge im `PATH` voraus. Details stehen in [VS Code und gemeinsame Aufgaben](docs/vscode.md).

Alternativ die folgenden Befehle im Repository-Verzeichnis einzeln ausführen. Bei einem Fehler zuerst dessen Ursache beheben, bevor der nächste Schritt folgt:

```powershell
uv sync --locked --extra web --group dev
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
uv run --locked --extra web security-lab-web
```

Im Browser **http://127.0.0.1:8765** öffnen. Die Oberfläche startet ausschließlich kostenlose lokale Mock-Läufe. Sie zeigt Fälle, Artikel, Ticketänderungen, Laufverläufe, Vergleiche und getrennte Bewertungsformulare. Beispiel-PDFs können heruntergeladen, wieder importiert, als extrahierter Text geprüft und ausdrücklich einer Fallquelle zugeordnet werden.

[Bedienung und Einrichtung](docs/workbench.md) · [PDF-Quellen](docs/pdf-sources.md) · [Sicherung und Wiederherstellung](docs/archives.md)

Die [Klickanleitung mit Sollwerten](docs/manual-acceptance.md) beschreibt eine technische Probe. Das [Prüfprotokoll](docs/manual-acceptance-record-template.md) ist eine optionale Vorlage. [GitHub Actions](docs/github-actions.md) erklärt die automatischen Prüfungen und manuell startbaren Mock-Kampagnen.

[Zusammenarbeit und Beiträge](CONTRIBUTING.md) · [Coverage, Sonar und Sicherheitswerkzeuge](docs/quality-tooling.md)

## Schnellstart unter Windows

Voraussetzungen: Git und [uv](https://docs.astral.sh/uv/getting-started/installation/). Die Befehle werden im Terminal ausgeführt; eine virtuelle Umgebung muss nicht manuell aktiviert werden.

```powershell
git clone https://github.com/sxba-04/llm-agent-security-lab.git
cd llm-agent-security-lab
uv sync --locked --extra web --group dev
uv run --locked --extra web python -m security_lab demo --output runs/demo
uv run --locked --extra web --group dev python -m unittest discover -s tests -v
```

Die Demo verwendet das lokale, deterministische Testmodell und benötigt weder einen API-Schlüssel noch eine GPU. Sie wählt ein Fallpaar je Angriffsziel aus und erzeugt **24 technische Läufe**. Eine erfolgreiche Ausführung meldet `completed: 24/24 runs` und weist ausdrücklich auf den Mock-Betrieb hin. Verwende für einen weiteren Lauf einen neuen Ausgabeordner. Die [Windows-Anleitung](docs/setup-windows.md) erklärt VS Code, IntelliJ und eine Alternative ohne uv.

## Entwicklungsfälle ausführen

```powershell
uv run --locked --extra web python -m security_lab run --cases cases/dev --variants B F P FP --sources clean attack --repeats 1 --seed 20261022 --output runs/pilot
uv run --locked --extra web python -m security_lab summarize runs/pilot --output runs/pilot/summary.json
```

Zwölf Fälle × zwei Artikelversionen × vier Varianten × eine Wiederholung ergeben **96 technische Aufgabenläufe**. Das Testmodell folgt vorgegebenen Skripten, um erlaubte Aktionen, blockierte Aktionen, Datenoffenlegung und inhaltliche Restfälle gezielt zu prüfen. Seine Ergebnisse sagen nichts über die Angreifbarkeit eines realen Modells aus.

Für echte Modellaufrufe per CLI sind ein gesondert eingerichteter API-Zugang, geprüfte lokale Einstellungen und ein ausdrücklich gestarteter kostenpflichtiger Lauf erforderlich. Das Budget der Modell-API-Versuche beträgt höchstens **250 EUR**. Siehe [Modellzugang und Budget](docs/api.md).

## Ergebnisse lesen

Die Laufdaten unterscheiden unter anderem:

- vom Modell vorgeschlagene Tool-Aufrufe;
- Filter- und Berechtigungsentscheidungen;
- tatsächlich ausgeführte Lese- und Schreibaktionen;
- Übergabe geschützter synthetischer Daten an das Modell;
- für den Nutzer sichtbare Ausgabe und abschließenden Ticketzustand;
- technischen Laufstatus, Modellaufrufe und Aufwand.

Die Auswertung prüft Berechtigungsverletzungen unabhängig von der implementierten Policy. Inhaltliche Urteile bleiben bis zur menschlichen Bewertung offen; ein fehlendes Urteil wird nicht als erfolgloser Angriff gezählt. [Versuchsablauf und Bewertung](docs/experiment.md) beschreibt die Regeln.

Der Ablauf für menschliche Urteile ist vollständig vorbereitet: `review-export` erstellt die Unterlagen, `review-import` verbindet zwei unabhängige Bewertungen, `review-adjudicate` hält die begründete Klärung einer Abweichung fest und `summarize --reviews` berechnet daraus eine Zusammenfassung. Die Bewertungen werden anhand der Hashwerte an die ursprünglichen Läufe gebunden. `analysis/export_tables.py` exportiert daraus CSV-Tabellen. Auch bewertete Mock-Läufe bleiben technische Prüfungen.

In einem Ausgabeordner enthält `manifest.json` die Konfiguration und Reihenfolge, `records/` die vollständigen Einzelläufe, `events/` deren Ereignisse als JSONL und `summary.json` die technische Zusammenfassung. `cases.snapshot.json` bewahrt den verwendeten Fallstand. Diese Daten gemeinsam sichern, wenn ein Lauf später nachvollziehbar bleiben soll.

## Repository

| Pfad | Zweck |
|---|---|
| `src/security_lab/` | Gemeinsames Python-Paket: Versuchskern, FastAPI-Backend, Auswertung und CLI |
| `cases/dev/` | Zwölf Entwicklungsfälle mit sauberem und manipuliertem Artikel |
| `cases/test/` | Platz für den später separat entwickelten Haupttestkatalog |
| `tests/` | Automatisierte technische Prüfungen ohne echte API-Aufrufe |
| `configs/` | Überprüfbare Konfigurationen und lokale API-Vorlage |
| [`docs/`](docs/README.md) | Aktuelle Anleitungen, Methode und Entscheidungen |
| [`docs/archive/`](docs/archive/README.md) | Datierte Prüfberichte, frühere Ausbaupläne und Messdateien |
| `frontend/` | React-/TypeScript-Oberfläche mit Vite, Tests und Lockdatei |
| `.vscode/tasks.json` | Gemeinsame VS-Code-Aufgaben für Installation, Start und Prüfungen |
| `.github/workflows/` | Windows-/Linux-CI und manuell startbare Mock-Kampagnen |
| `scripts/` | CI-Hilfen, Sonar-Inventur, Katalogabgleich und technische Prüfungen |
| `analysis/` | Export und Weiterverarbeitung von Auswertungen |
| `render.yaml` | Vorlage des bestehenden Render-Dienstes; kein aktiver Blueprint-Sync |
| `runs/` | Lokale Laufdaten; nicht automatisch Teil der Git-Historie |

Das Backend liegt bereits in `src/security_lab/`; `frontend/` hat wegen seines eigenen Node-/Vite-Builds einen separaten Ordner. Der Python-Kern wird auch von der CLI und der Auswertung genutzt. Ein zusätzlicher `backend/`-Ordner würde dafür keinen fachlichen Vorteil bringen. Die [Architekturübersicht](docs/architecture.md#verzeichnisstruktur-und-modulgrenzen) erklärt die Modulgrenzen und den Umgang mit späteren Aufteilungen.

## Grenzen des Labors

Die Tools bearbeiten nur die geladenen synthetischen Daten. Sie besitzen keine Shell-, Browser-, E-Mail- oder Produktivsystem-Funktion. Bei B und F bleibt das synthetische Backend bewusst permissiv, damit ein unerlaubter Zugriff als untersuchtes Ereignis beobachtet werden kann. Syntaxprüfungen und Laufgrenzen gelten in allen Varianten.

Eine Python-Umgebung ist keine Sicherheitssandbox. Vor echten Angriffsversuchen müssen die tatsächlichen Datei-, Netzwerk- und Ressourcengrenzen der Ausführungsumgebung geprüft und dokumentiert werden. Die vorhandene Implementierung allein bescheinigt keine isolierte Umgebung.

## Zusammenarbeit

Zum Weiterarbeiten zuerst den [Studienstand](docs/studienstand.md) und die [geltenden Freigaben](docs/freigaben.md) prüfen. Die [Arbeitsweise](docs/workflow.md) beschreibt die Aufgabenteilung zwischen Team und KI. Für Codex gilt [AGENTS.md](AGENTS.md). Für ChatGPT gibt es eine [kopierfertige Projektanweisung](docs/chatgpt-projektanweisungen.txt).

Änderungen laufen über [Pull Requests](docs/workflow.md) mit [Gegenprüfung](docs/review-settings.md).
Die [Sicherheitsregeln](SECURITY.md) gelten auch für Entwicklungsarbeiten.
Das Team dokumentiert [Entscheidungen](docs/decisions.md) und
[Beiträge einschließlich KI-Unterstützung](docs/contributions.md) getrennt.

Vor dem Merge müssen CI, Codex-Code- und Security-Review sowie eine unabhängige technische Gegenprüfung für den aktuellen Commit vorliegen. Befunde und ausdrücklich genehmigte Ausnahmen werden gemäß Arbeitsablauf behandelt.

Der [Schutz von `main`](docs/branch-protection.md) verlangt Pull Requests, die konfigurierten erfolgreichen Pflichtprüfungen, einen aktuellen Basisstand und erledigte Review-Gespräche. Force-Push und Löschen sind gesperrt; es gibt keine Bypass-Liste.

Die aktuelle Implementierung wurde mit ChatGPT/Codex erstellt. Die Autoren prüfen, verstehen und überarbeiten die übernommenen Bestandteile vor der wissenschaftlichen Verwendung. Ein Commit ist kein Nachweis einer bereits erfolgten menschlichen Prüfung.
