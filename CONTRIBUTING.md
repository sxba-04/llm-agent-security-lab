# Gemeinsam am Labor arbeiten

Die [Arbeitsweise](docs/workflow.md) regelt Aufgabenteilung, Gegenprüfung und Merge.
Für Entwicklungsagenten gilt [AGENTS.md](AGENTS.md). Vor der nächsten Etappe
[Studienstand](docs/studienstand.md), [Freigaben](docs/freigaben.md) und
[Sicherheitsregeln](SECURITY.md) prüfen. Die lokale Einrichtung steht im
[README](README.md).

1. Aktuellen Stand und offene Änderungen prüfen. Von `main` auf einem eigenen
   Branch arbeiten. Abhängigkeiten über `uv.lock` und `frontend/package-lock.json`
   synchronisieren. Nur synthetische Beispiele verwenden. Schlüssel, echte Tickets
   und private Laufdaten bleiben außerhalb von Git.
2. Betroffene Tests ausführen und im PR das Verhalten, die Prüfung, KI-Beiträge
   und wissenschaftliche Auswirkungen beschreiben. Technische Routinearbeiten
   können im freigegebenen Umfang selbstständig abgeschlossen werden.
   Die fachliche Verantwortung und tatsächliche Autorenurteile bleiben bei
   Sebastian und Jonah.
3. Die [Merge-Kriterien](docs/workflow.md#verbindlicher-abschluss-eines-pull-requests)
   auch bei Dependabot-Updates einhalten. Vor der Veröffentlichung aus `main`
   den Forschungsbestand [sichern und die Wiederherstellung prüfen](docs/workspace-backup.md).

## Prüfungen und Coverage

```sh
uv sync --locked --extra web --group dev
uv run --locked --extra web coverage run -m unittest discover -s tests -v
uv run --locked --extra web coverage xml
uv run --locked --extra web coverage html
npm ci --prefix frontend
npm run test:coverage --prefix frontend
npm run build --prefix frontend
```

Coverage-Dateien bleiben lokal beziehungsweise in den CI-Artefakten und werden
nicht eingecheckt. Browser-Integrationstests und synthetische Serien sind
zusätzliche Prüfungen. Ihre Ausführung wird nicht in diese Unit-Coverage
eingerechnet. [Qualitätswerkzeuge](docs/quality-tooling.md) erläutert die Berichte,
Sonar-Konfiguration und Grenzen.

Fehler und Wünsche lassen sich über die Issue-Formulare erfassen. Mögliche
Sicherheitslücken bitte über
[private Sicherheitsmeldungen](https://github.com/sxba-04/llm-agent-security-lab/security/advisories/new)
melden. Keine Zugangsdaten oder ausnutzbaren Details in öffentliche Issues setzen.
