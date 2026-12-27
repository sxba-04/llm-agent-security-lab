# Zusammenarbeit und Versionierung

> Mach nach unserer vereinbarten Arbeitsweise mit der nächsten Etappe weiter.

Bei diesem Auftrag prüft der Assistent zuerst die jüngste Anweisung, die [Projektregeln](../AGENTS.md), die [Freigaben](freigaben.md) und den [Studienstand](studienstand.md). Er gleicht lokale Änderungen, den aktuellen Stand von `main` und offene Pull Requests ab. Dann wählt er den nächsten sinnvollen Schritt im freigegebenen Umfang. Für die Einstellungen des ChatGPT-Projekts gibt es eine [kopierfertige Anweisung](chatgpt-projektanweisungen.txt).

## Aufgaben und Verantwortung

Sebastian und Jonah geben Ziele und Wünsche vor, entscheiden offene Grundsatzfragen und verantworten die wissenschaftliche Verwendung. Beide Autoren beteiligen sich an praktischen und wissenschaftlichen Aufgaben. ChatGPT und Codex übernehmen Recherche, Planung, Umsetzung, Prüfung und Dokumentation im vereinbarten Umfang. Sie treffen Routineentscheidungen selbst und geben bei wesentlichen Entscheidungen eine begründete Empfehlung.

Für technische Routineänderungen ist nach den unten genannten Prüfungen ein selbstständiger Merge möglich. Eine zweite Person muss dafür keinen zusätzlichen Freigabevermerk abgeben. Änderungen an Versuchsdesign, Fällen oder Bewertung stimmen die Autoren vor einer Messserie ab. [Fachliche Abnahmen](manual-acceptance.md) und menschliche Bewertungen zählen nur, wenn sie tatsächlich stattgefunden haben. Offene Urteile bleiben offen.

## Schritt für Schritt arbeiten

1. **Analysieren.** Ziel und überprüfbares Ergebnis klären. Vorhandene Lösungen, Quellen, Daten und Risiken prüfen. Annahmen hinterfragen und bei Fehlern die Ursache eingrenzen.
2. **Planen.** Arbeit nach Abhängigkeiten aufteilen, Alternativen abwägen und geeignete Tests festlegen. Gründliche Prüfung hat Vorrang vor Tempo.
3. **Umsetzen.** In überschaubaren Änderungen arbeiten. Verbesserungen an Wartbarkeit, Daten und Dokumentation im Aufgabenbereich eigenständig umsetzen. Oberflächen am konkreten Arbeitsablauf ausrichten und auf klare Gestaltung, mobile Bedienung und Barrierefreiheit prüfen.
4. **Prüfen.** Ergebnis mit dem Ziel abgleichen, Grenzfälle testen, Befunde beheben und betroffene Prüfungen wiederholen. Simulationen, echte Messungen, KI-Prüfungen und menschliche Urteile getrennt ausweisen.
5. **Abschließen.** Bei längeren Arbeiten kurze Zwischenstände auf Deutsch geben. Nur bei relevanten Unklarheiten, fehlenden Zugängen oder einer nötigen Entscheidung nachfragen. Unabhängige Arbeiten fortsetzen. Ergebnis, Belege, Grenzen und nächsten Schritt knapp zusammenfassen.

## Parallel arbeiten

Bei größeren Aufgaben so viele spezialisierte Agenten einsetzen, wie sinnvoll und verfügbar sind. Der koordinierende Agent legt gemeinsame Schnittstellen fest und verteilt klar getrennte Aufgaben, etwa Implementierung, Testentwurf und Dokumentationsprüfung. Gleichzeitige Änderungen an denselben Stellen abstimmen. Der koordinierende Agent prüft Widersprüche, führt die Beiträge zusammen und testet den Gesamtstand. Eine getrennte technische Gegenprüfung kann ein unbeteiligter Agent übernehmen. Sie bleibt als KI-Beitrag gekennzeichnet.

## Änderung bearbeiten

Sebastian und Jonah arbeiten mit eigenen GitHub-Konten und lokalen Klonen. Vor dem Branchwechsel fremde und ungesicherte Änderungen schützen.

```powershell
git switch main
git pull --ff-only
git switch -c feat/kurze-aufgabe
```

Nach der Änderung die betroffenen Prüfungen ausführen und die Dokumentation anpassen. Das Beispiel zeigt die Python-Tests.

```powershell
uv sync --locked --extra web --group dev
uv run --locked --extra web python -m unittest discover -s tests -v
git status
git diff
git add <gepruefte-dateien>
git commit -m "Beschreibt die konkrete Änderung"
git push -u origin feat/kurze-aufgabe
```

`<gepruefte-dateien>` ist ein Platzhalter und wird durch die tatsächlich geprüften Pfade ersetzt. Vor dem Commit kontrollieren, dass keine Schlüssel, lokalen Einstellungen oder unbeabsichtigten Laufdaten enthalten sind.

Im Pull Request Anlass, erwartetes Verhalten, tatsächliche Prüfungen, KI-Beiträge und Auswirkungen auf die Untersuchung beschreiben. Bei Änderungen an Werkzeugen, Betriebsart oder Vertrauensgrenzen auch [Sicherheitsregeln](../SECURITY.md) und [Bedrohungsmodell](threat-model.md) abgleichen.

## Verbindlicher Abschluss eines Pull Requests

- Am aktuellen PR-Commit müssen die [Pflichtprüfungen](../configs/github-main-ruleset.json) einschließlich Linux und Windows erfolgreich sein. Codex-Code-Review, Codex-Sicherheitsreview und unabhängige technische Gegenprüfung müssen für denselben Stand abgeschlossen sein. Weitere angeforderte inhaltliche Reviews abwarten.
- Jeden Befund beheben und nachprüfen oder mit konkreten Belegen einordnen. Erst dann das Review-Gespräch abschließen. Nach Änderungen die betroffenen Tests und Reviews am neuen Commit erneut prüfen.
- Ausfälle oder fehlendes Kontingent im PR vermerken. Ein Ausfall zählt weder als bestandene Prüfung noch als fachlicher Befund. Einen nicht verfügbaren Dienst erst bei geänderter Lage erneut anfordern. Bei ausgeschöpftem Copilot-Kontingent hat Sebastian den Verzicht auf dieses Zusatzreview erlaubt. Alle übrigen Anforderungen bleiben bestehen. Weitere Ausnahmen benötigen eine eigene Freigabe mit Umfang und Ersatznachweis.
- Den [Branchschutz](branch-protection.md) einhalten. Nur auf aktueller Basis und mit erledigten Review-Gesprächen zusammenführen. Force-Push und Löschen von `main` sind gesperrt. Vor einem Deployment den Forschungsbestand [extern sichern und die Wiederherstellung prüfen](workspace-backup.md). Nach der [Veröffentlichung](release-rollback.md) den tatsächlichen Betriebsstand kontrollieren.

[GitHub Actions](github-actions.md) beschreibt die Prüfungen und Ergebnisartefakte. Die [Review-Einstellungen](review-settings.md) erläutern die Zuständigkeiten der Dienste. Anlass für die verbindliche Abschlussprüfung war der vorzeitige Merge von [PR #1](https://github.com/sxba-04/llm-agent-security-lab/pull/1) am 22. Oktober 2026.

## Übergabe und Messstände

Vor einem Wechsel des Rechners oder Chats geprüfte Änderungen auf dem Arbeitsbranch sichern und den [Studienstand](studienstand.md) bei fachlichen Änderungen aktualisieren. Für die Übergabe reichen Branch, Commit, Prüfergebnis und offene Punkte im PR oder der bestehenden Dokumentation. Lokaler Codex, ChatGPT und GitHub-Bots teilen sich keinen lokalen Arbeitsstand. Schlüssel, virtuelle Umgebungen und private Laufdaten bleiben außerhalb von Git.

Ein Messstand umfasst Code, Konfiguration, Fälle, Manifest, Rohlogs und Bewertung. Ein Commit oder Tag allein enthält keine ignorierten Laufdaten. Diese werden als vollständiges, unverändertes Reproduktionspaket zusätzlich gesichert.

Vor dem Hauptversuch muss ein sauberer Arbeitsstand vorliegen. Nachträgliche Änderungen an Modell, Filter, Policy, Fällen oder Bewertungsregeln erzeugen eine getrennte Serie. Ergebnisse werden nicht nachträglich einem anderen Codezustand zugeordnet.

## Fertigkriterien

- Der Ablauf ist aus einem frischen Klon reproduzierbar beschrieben.
- Erlaubte und unerlaubte Aktionen wurden an geeigneten Grenzfällen geprüft.
- Vorschlag, Entscheidung und Wirkung bleiben in den Logs unterscheidbar.
- Neue Messgrößen sind aus den gespeicherten Rohdaten ableitbar.
- Dokumentation, Beitragseintrag und tatsächlicher Prüfstatus stimmen überein.
