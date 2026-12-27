# Studienarbeit und Labor

**[Aktueller Studienstand](studienstand.md)** · [Online-Werkbank öffnen](https://sxba-04.github.io/llm-agent-security-lab/) · [Lokaler Start](setup-windows.md)

Reguläre Kampagnen in der Werkbank laufen mit einem Testmodell. Die beiden abgeschlossenen
Vorversuche mit GPT-6 Luna verwendeten ausschließlich saubere Artikel.
Der isolierte Entwicklungspilot wurde unterbrochen. Wie gut die Schutzmaßnahmen wirken, bleibt offen.

## Gemeinsam weiterarbeiten

| Wo geht es weiter? | Maßgebliche Unterlage |
|---|---|
| Neuer Chat oder Wechsel des Rechners | [Arbeitsweise und Übergabe](workflow.md) · [Aktueller Stand](studienstand.md) |
| Berechtigungen, Kosten oder eine offene Entscheidung | [Geltende Freigaben](freigaben.md) · [Entscheidungen](decisions.md) |
| Codex oder ChatGPT einrichten | [Regeln für Entwicklungsagenten](../AGENTS.md) · [Projektanweisungen zum Kopieren](chatgpt-projektanweisungen.txt) |

Den vollständigen Text der Vorlage in den ChatGPT-Projekteinstellungen unter **Anweisungen** einfügen. Änderungen am Repository aktualisieren eine dort eingefügte Kopie nicht automatisch. Die Vorlage verweist deshalb für veränderliche Angaben auf die Projektdateien.

## Untersuchung vorbereiten

| Aufgabe | Unterlagen |
| --- | --- |
| Fragestellung und Messgrößen nachvollziehen | [Versuchsablauf und Bewertung](experiment.md) · [Bedrohungsmodell](threat-model.md) |
| Ergebnisse der Vorversuche einordnen | [Pilotbefunde und Vergleichsplan](comparison-readiness.md) |
| Hauptstudie planen | [Verteilung der Fallpaare](catalog-reservations.md) · [Studienmanifest und Vorprüfung](study-preflight.md) |
| Vor einem neuen Modellaufruf | [Modellzugang, Freigaben und Kosten](api.md) |

## Mit der Werkbank arbeiten

| Aufgabe | Anleitung |
| --- | --- |
| Online anmelden oder lokal einrichten | [Hosting und Zugangscode](hosting.md) · [GitHub-Anmeldung](github-login.md) · [VS Code](vscode.md) |
| Fälle und Versuche verwalten | [Bedienung](workbench.md) · [PDF-Quellen](pdf-sources.md) · [Vergleich und Bewertung](campaign-organization.md) |
| Gemeinsam einen Testlauf prüfen | [Schritt für Schritt](manual-acceptance.md) · [Leeres Protokoll](manual-acceptance-record-template.md) |
| Belege sichern und wiederherstellen | [Gesamter Workspace](workspace-backup.md) · [Einzelne Kampagne](archives.md) |

## Entwickeln und veröffentlichen

| Aufgabe | Anleitung |
| --- | --- |
| Änderung vorbereiten | [Architektur](architecture.md) · [Mitwirken](../CONTRIBUTING.md) · [Projektregeln](../AGENTS.md) · [Sicherheit](../SECURITY.md) |
| Qualität prüfen | [Tests und Coverage](quality-tooling.md) · [GitHub Actions](github-actions.md) · [Sonar-Befunde](sonar-inventory.md) |
| Oberfläche und Ressourcen prüfen | [Browser und Barrierefreiheit](browser-quality.md) · [Ressourcenmessung](performance.md) |
| Pull Request prüfen und ausliefern | [Arbeitsablauf](workflow.md) · [Reviews](review-settings.md) · [Branchschutz](branch-protection.md) · [Veröffentlichung und Rückkehr](release-rollback.md) |

## Entscheidungen und Nachweise

Die [Entscheidungen](decisions.md), [technischen Prüfungen](validation.md) und
[Beiträge einschließlich KI-Unterstützung](contributions.md) sind nach Datum
dokumentiert. Im [Berichtsarchiv](archive/README.md) stehen frühere Ausbaupläne,
Wartungsberichte und Einzelprüfungen. Ihr Befund gilt für den jeweils genannten
Stand.

Die [Wiki-Quellen](wiki/README.md) werden im Repository gepflegt. Änderungen am
[GitHub-Wiki](https://github.com/sxba-04/llm-agent-security-lab/wiki) werden
separat veröffentlicht.
