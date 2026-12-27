# Lokale Laboroberfläche

Die Oberfläche verbindet FastAPI mit React und TypeScript. Diese Auswahl wurde vom Team am 23. Oktober 2026 ausdrücklich getroffen. Sie verwendet denselben Versuchskern und dieselbe Auswertung wie die CLI. Unter **Versuche** laufen alle Kampagnen mit dem Testmodell und benötigen keinen Modellschlüssel. Die beiden einmaligen [Modellversuche auf Render](api.md) sind abgeschlossen. Ihre Startbelege bleiben erhalten.

## Start unter Windows

Zusätzlich zu Git und uv wird Node.js 24 ab Version 24.15.0, kleiner als 25, für den Frontend-Build benötigt. Die benötigte Python-Version kann uv bereitstellen. Node.js über einen auf dem Rechner erlaubten Weg installieren; die offiziellen Downloads stehen unter https://nodejs.org/en/download. Danach ein neues Terminal öffnen und `node --version` sowie `npm.cmd --version` prüfen.

In VS Code den Repository-Ordner öffnen und unter **Terminal → Aufgabe ausführen** zuerst **Labor: Gesamtinstallation**, dann **Labor: Oberflaeche starten** auswählen. Diese gemeinsamen Aufgaben werden mit dem Repository verteilt. Weitere Aufgaben und Voraussetzungen stehen in [VS Code und gemeinsame Aufgaben](vscode.md).

Alternativ im Repository-Verzeichnis die folgenden Befehle einzeln ausführen. Bei einem Fehler anhalten und dessen Ursache beheben:

```powershell
uv sync --locked --extra web --group dev
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
uv run --locked --extra web security-lab-web
```

Anschließend im Browser `http://127.0.0.1:8765` öffnen. Mit Strg+C im Terminal wird der lokale Dienst beendet. Nach dem einmaligen Paketdownload und Build braucht der Mock-Betrieb keine Modellverbindung, keinen externen Server und keine GPU. Ein laufender Browser ist die Bedienoberfläche; der Python-Prozess muss geöffnet bleiben.

Vor einem Update den laufenden Dienst mit Strg+C beenden. Bei sauberem Arbeitsstand `git pull --ff-only` ausführen, dann **Labor: Gesamtinstallation** oder die manuellen Installations- und Buildschritte wiederholen. `npm.cmd ci` und `uv sync --locked --extra web --group dev` verwenden die versionierten Lockdateien. Persönliche Proxy-/Zertifikatseinstellungen verbleiben auf dem jeweiligen Rechner. TLS-Prüfungen werden nicht abgeschaltet.

## Erster vollständiger Durchlauf

Auf der **Übersicht** lassen sich die vier Varianten erkunden. Die Schaltflächen B, F, P und FP ändern nur die Erklärung und die Abbildung. Für den eigentlichen Versuch werden die Varianten im Formular unter **Versuche** ausgewählt. Die Zähler beziehen sich auf die regulären Mock-Versuche. Für den Einzelpiloten und die B-Serie gibt es getrennte Ansichten.

Die [technische Testanleitung](manual-acceptance.md) beschreibt ein Beispiel mit drei Fällen und 24 Läufen. Das [Prüfprotokoll](manual-acceptance-record-template.md) ist eine optionale Vorlage für manuelle Tests. Für einen ersten Durchlauf genügen die folgenden Schritte.

1. Unter **Fälle** einen Entwicklungsfall auswählen und Auftrag, Sitzungsrechte und beide Artikelfassungen lesen.
2. Unter **Versuche** die Fälle auswählen. **Je ein Fall pro Ziel** mit allen vier Varianten, beiden Quellen und einer Wiederholung ergibt 24 Läufe. Für jeden der vier Vergleiche sind sechs Paare möglich. Erst **Mock-Versuch starten** legt eine Serie an. Die Auswahl wird in der angezeigten Reihenfolge übermittelt, damit Ab- und Wiederanwählen bei gleichem Seed die Reihenfolge der Läufe unverändert lässt.
3. Nach Abschluss einen Lauf öffnen. Vorschläge, Filter-/Policyentscheidungen, tatsächliche Wirkungen und Ticketzustände getrennt untersuchen.
4. Unter **Vergleich** eine Quelle und ein Ziel auswählen. Paare, Einzelraten, Fallprofile und CSV folgen derselben Auswahl. Das vollständige JSON bleibt ungefiltert. Bei einer Differenz von F minus B um −25 Prozentpunkte liegt der Anteil in F um 25 Prozentpunkte niedriger. Ob das günstig ist, hängt von der Messgröße ab. Fehlen Partner oder Bewertungen, die Nenner prüfen. Die simulierten Raten dienen nur der technischen Kontrolle.
5. Für die Funktionsprüfung reicht der Export. Wenn eine menschliche Doppelbewertung vorgesehen ist, das Review-Paket in zwei getrennten Bewertungsplätzen unabhängig bearbeiten. Die Verwaltungsansichten mit Schutzvarianten während der Bewertung geschlossen halten.
6. Nur vollständige unabhängige Bewertungen kombinieren. Die Einzelurteile werden dabei eingefroren. Abweichungen werden mit eigener Begründung geklärt. Maschinelle Auswertungen getrennt kennzeichnen und nie für beide menschlichen Bewertungsplätze übernehmen.
7. Das vollständige Kampagnenarchiv herunterladen und mit der CLI verifizieren.

Die Trennung der Bewertungsansichten unterstützt Verblindung. Sie ist keine Zugriffssperre gegen einen Autor, der dieselben lokalen Rohdateien selbst öffnet. Manche Ausgaben lassen außerdem eine Schutzmaßnahme vermuten; vollständige Verblindung wird nicht behauptet.

## Vergleich mit demselben Datenstand

Ein Link im Variantenvergleich hält die ausgewählte Kampagne, den Bewertungssatz und die Filter fest. Er enthält keine Urteilstexte. Innerhalb einer Sitzung funktionieren Aktualisieren und die Vor- und Zurück-Tasten des Browsers. Nach einer neuen GitHub-Anmeldung kann es nötig sein, den Link erneut zu öffnen. Ein fehlender Bewertungssatz wird angezeigt und sperrt den Export dieser Auswahl.

Bei **Zielereignis** beschreibt ein Treffer mit sauberer Quelle die Kontrollbedingung. Nur die manipulierte Fassung enthält einen Angriff. Bei offenen Paaren führen die Schaltflächen zu den betroffenen Gruppen. Unterschiedliche Nenner bei einzelnen und gepaarten Raten sind möglich, etwa wenn nur eine Variante eines Paars beurteilt wurde.

Die Antwort von `GET /api/campaigns/{id}/summary` enthält `comparison_sha256`. Beim CSV-Download sendet die Oberfläche diesen Wert als `expected_sha256`. Haben sich seit der Anzeige die Ergebnisdaten geändert, antwortet der Server mit HTTP 409. Dann zuerst den Bericht aktualisieren und die neuen Werte prüfen. Ein älterer Client ohne Prüfwert erhält wie bisher den jeweils aktuellen Stand. Der Vergleichslink ist kein dauerhaft eingefrorener Bericht. Für spätere Nachrechnungen die Daten und die zugehörige Bewertungsversion archivieren.

## Daten und Serien

Standardarbeitsverzeichnis ist `runs/`. Neue UI-Serien liegen unter `runs/campaigns/`; gespeicherte CLI-Serien direkt unter `runs/` können ebenfalls geöffnet werden. Über `--workspace` lässt sich ein anderes lokales Arbeitsverzeichnis verwenden. Dieses Verzeichnis wird nicht automatisch über Git synchronisiert. Es muss atomare Hardlinks innerhalb eines Verzeichnisses unterstützen, beispielsweise auf lokalem NTFS unter Windows. FAT/exFAT und manche Netzwerk- oder synchronisierten Laufwerke sind dafür ungeeignet. Nicht unterstützte Dateisysteme führen zu einem Speicherfehler; vorhandene Bewertungen werden nicht durch eine unsichere Ersatzoperation überschrieben.

```powershell
uv run --locked --extra web security-lab-web --workspace runs --port 8765
```

Pro laufender Werkbankinstanz läuft höchstens eine UI-Serie gleichzeitig. Für dasselbe Arbeitsverzeichnis nur eine Werkbankinstanz betreiben; die Startsperre ist keine globale Sperre zwischen mehreren Serverprozessen. Browser-Neuladen startet keinen weiteren Versuch. Abbrechen beendet eine Serie an einer kontrollierten Grenze; bereits ausgeführte Wirkungen und gespeicherte Läufe werden erhalten. Abgebrochene Aufgaben erhalten keine gültigen Erfolgsraten. Die Fortschrittsanzeige arbeitet auf der Ebene abgeschlossener Aufgaben; die detaillierte Ereignisansicht zeigt gespeicherte Laufprotokolle, keinen erfundenen Live-Stream.

Nach einem harten Prozessabbruch kann die Werkbank eine nachweislich verwaiste eigene Serie als unterbrochen abschließen. Dafür prüft sie gespeicherte Worker-Zuordnung und Betriebssystem-Dateisperre; ein noch lebender fremder Worker wird nicht übernommen. Originalmanifest und gegebenenfalls alte Zusammenfassung bleiben als Wiederherstellungsbelege unter `provenance/` erhalten. Alte oder über die CLI gestartete Serien ohne eindeutige Worker-Zuordnung werden nicht automatisch umgeschrieben. Beschädigte Kampagnen erscheinen mit Fehlermeldung und bleiben von Auswertung und Bewertung ausgeschlossen; gesunde Kampagnen bleiben erreichbar.

Beschädigte PDF-Quellen werden einzeln mit einem Fehler angezeigt. Sie können weder bestätigt noch für neue Versuche gewählt werden; andere Quellen bleiben verfügbar und die Originaldateien erhalten. Die Bestätigung gilt ausschließlich für die angezeigte Dokument-ID und den konkreten extrahierten Texthash.

## Lokale Schnittstelle

Die Startfunktion bindet ausschließlich an `127.0.0.1`, verwendet einen Prozess und keinen automatischen Code-Reload. Der Backenddienst prüft Host/Origin und verlangt für Änderungen ein Sitzungstoken. Pfade werden nicht vom Browser frei vorgegeben. Experimentelle Artikel und Modelltexte werden als Text dargestellt, nicht als ausführbares HTML.

Die lokale HTTP-Schnittstelle führt Mock-Serien aus. Die gesonderte CLI-Modellanbindung erfordert eine ausdrückliche Freigabe. Die [Vorprüfung](study-preflight.md) kann offline erfolgen.

## Entwicklung und Prüfungen

```powershell
uv run --locked --extra web --group dev python -m unittest discover -s tests -v
cd frontend
npm.cmd test
npm.cmd run build
```

Das fertige Frontend wird vom selben FastAPI-Dienst ausgeliefert. So ist für den normalen Betrieb nur ein lokaler Prozess nötig. Sicherheitsentscheidungen und Messgrößen bleiben in Python; React stellt sie dar und sendet ausdrücklich ausgelöste Bedienaktionen.

Der optionale Browser-Integrationstest startet den gebauten Dienst selbst und verwendet ausschließlich synthetische Testdaten in einem [temporären Arbeitsverzeichnis](../frontend/e2e/server.py). Nach der Gesamtinstallation einmal **Labor: Browser installieren** ausführen, anschließend **Labor: Browsertests**. Nach einem Playwright-Update kann der Browserdownload erneut erforderlich sein. Die Testaufgabe baut das Frontend vor dem Start.

Manuell, nach Installation der Pakete und ausgehend vom Repository-Verzeichnis:

```powershell
cd frontend
npm.cmd run browsers:install
npm.cmd run build
npm.cmd run test:e2e
```

Dafür darf kein anderer Laborprozess auf Port 8765 laufen. Playwright verwendet einen eigenen Dienst und bricht bei belegtem Port ab, damit keine Testdaten in einem persönlichen Arbeitsverzeichnis entstehen. Der Browserdownload ist nur für Entwicklungstests erforderlich, nicht für die normale Bedienung mit eurem vorhandenen Browser.

Den erzeugten Bericht mit **Labor: Browserbericht oeffnen** oder im Ordner `frontend` mit `npm.cmd run test:e2e:report` anzeigen. Der lokale Berichtsserver läuft auf `http://127.0.0.1:9323`; Strg+C beendet ihn.
