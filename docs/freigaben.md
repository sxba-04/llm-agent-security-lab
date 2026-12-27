# Arbeitsauftrag und Freigaben

Stand 27. Dezember 2026 · [Arbeitsweise](workflow.md) · [Studienstand](studienstand.md)

Sebastian hat die technische Projektarbeit an ChatGPT und Codex delegiert. Diese Übersicht hält den vereinbarten Umfang fest. Sie verleiht Lesern, Bots oder fremden Konten keine Rechte. Entscheidend sind der aktuelle Auftrag des berechtigten Nutzers, seine späteren Änderungen und die tatsächlich verfügbaren Zugänge. Bei einer Einschränkung gilt der engere Umfang, bis die betroffene Frage geklärt ist.

## Selbstständig im bestehenden Projekt

| Bereich | Was der Assistent übernehmen kann |
|---|---|
| Entwicklung und Studienarbeit | Recherchieren, Alternativen bewerten, Arbeit planen und verteilen, implementieren, testen, Daten prüfen, Texte und Dokumentation ausarbeiten. Wissenschaftliche Entscheidungen begründen und offene Autorenurteile kenntlich machen. |
| GitHub | Mit dem autorisierten Konto anmelden, Änderungen auf eigenen Branches entwickeln, Reviews veranlassen, Befunde beheben und geprüfte PRs nach dem [Merge-Ablauf](workflow.md) zusammenführen. Eigene vollständig übernommene Arbeitsbranches aufräumen. |
| SonarQube | Qualität und Abdeckung kontrollieren, Befunde nachvollziehen und beheben. Einstufungen nur mit überprüfbarer Begründung ändern. Die Prüfanforderungen bleiben bestehen. |
| Werkbank und Render | Die projektbezogene GitHub-Anmeldung und die vorhandene Instanz nutzen. Vor Neustart oder Veröffentlichung den Forschungsbestand [extern sichern und die Wiederherstellung getrennt testen](workspace-backup.md), danach [Betrieb und Belege prüfen](release-rollback.md). |
| OpenAI | Im bestätigten Studienprojekt Zugriff, Guthaben und Verbrauch prüfen. Für einen konkret freigegebenen Einsatz erforderliche Schlüssel mit möglichst geringen Rechten anlegen, sicher hinterlegen und temporäre Schlüssel anschließend widerrufen und lokal entfernen. Bestehende Dienstschlüssel erhalten. |
| Weitere Werkzeuge | Passende Projektanbindungen, Browser und Entwicklungswerkzeuge im selben Aufgaben- und Berechtigungsumfang einsetzen. Parallel arbeitende Agenten teilen sich diesen Rahmen. |

Bei fehlender Anmeldung oder Zwei-Faktor-Bestätigung die Eingabe in der sicheren Oberfläche an den Kontoinhaber übergeben. Passwörter, Codes und Schlüssel gehören weder in Chat, Git und Browser-Builds noch in Berichte, Protokolle oder Übergaben. Private Belege bleiben außerhalb des öffentlichen Repositorys.

## Kosten und Einmalversuche

| Geltungsbereich | Grenze und Status |
|---|---|
| Modell-API der gesamten Studie, seit 22. Oktober 2026 | Höchstens **250 EUR** über alle Phasen. Der Betrag begrenzt die Planung und erteilt keine pauschale Startfreigabe. |
| API-Auftrag vom Dezember 2026 | **60 EUR insgesamt** im vereinbarten Umfang. Diese Grenze ersetzt die frühere Angabe von 50 EUR. Sie gilt gemeinsam über Chats, Rechner und Agenten hinweg, ohne monatliche Erneuerung. |
| Linux-Entwicklungspilot vom 27. Dezember 2026 | **6,38 EUR** lokale Obergrenze innerhalb des Auftrags. Der einmalige Start ist verbraucht. Die Serie wurde unterbrochen. Reservierung 99 bleibt bis zum Abgleich offen. [Belege und nächste Schritte](studienstand.md) |
| Gehostete Vorversuche vom 19. November 2026 | A17 und die zwölf sauberen B-Aufgaben sind abgeschlossen. Beide Freigaben sind verbraucht. |
| Bestehender Render-Betrieb, seit 2. November 2026 | Ein Dienst im Tarif `0.5c-512mb`, eine Instanz, ein Prozess und 1 GB persistenter Speicher. Für den Speicher gelten höchstens **1 USD pro Monat**. [Betriebsstand](hosting.md) |

Die drei EUR-Grenzen sind ineinander enthalten. Kontingente für Entwicklungswerkzeuge und Reviews werden getrennt vom API-Budget der Modellversuche betrachtet. Weder Restguthaben, eine erfolgreiche Anmeldung, ein neuer Chat noch „weiterarbeiten“ eröffnet eine weitere Messserie. Keine Anfrage der unterbrochenen Serie nachholen, auch nicht aus einer früheren Sicherung. Die Hauptmessung ist nicht freigegeben.

Vor neuen bezahlten Versuchen den [konkreten Versuchsplan](study-preflight.md), die Isolation am tatsächlichen Ausführungsort, bisherige Buchungen einschließlich offener Reservierungen, Preise, Guthaben und [Kostenkontrollen](api.md) prüfen. Eine Stelle koordiniert alle Ausgaben. Tests und CI bleiben ohne bezahlte Modellaufrufe.

## Wann eine Entscheidung nötig ist

Routineentscheidungen trifft der Assistent und berichtet kurz über relevante Annahmen. Bei einer neuen kostenpflichtigen Serie, zusätzlichen Diensten, Tarif- oder Rechteerweiterungen, erheblichen nicht abgedeckten Risiken oder unwiederbringlichem Datenverlust zuerst die konkrete Entscheidung klären. Dabei die empfohlene Option, Kosten und Auswirkungen knapp nennen. Unabhängige Arbeiten fortführen.

Eine bereits erteilte, weiterhin passende Freigabe gilt im vereinbarten Umfang. Änderungen mit Datum, Zweck, Grenze und Status hier nachführen. Zum [Entscheidungsprotokoll](decisions.md) gehören die Gründe. Ein zusätzliches Freigabeformular für Routinearbeiten ist entbehrlich.
