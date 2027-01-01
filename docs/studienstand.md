# Studienstand am 2. Januar 2027

[Arbeitsweise](workflow.md) · [Geltende Freigaben](freigaben.md) · [Beiträge und KI-Unterstützung](contributions.md)

**Der Entwicklungspilot wurde während des 44. Laufs unterbrochen.** Die Basisaufgabe funktioniert grundsätzlich mit GPT-6 Luna. Wie gut die Schutzmaßnahmen wirken, bleibt offen.

**Messort** – Die [Prüfung des Render-Webdienstes](render-eignung.md) bestätigte alle 15 historischen Dateiprüfsummen. Am endgültigen Messort fehlen die vollständige Trennung vom Webbetrieb, der geprüfte Anbieterkanal und die gemeinsame Prüfung von Isolation und laufender Sicherung im Dauerbetrieb. Die Werkbank bleibt auf dem bisherigen Tarif.

**Große Sicherung** – Die [Probe mit drei Archivteilen](large-backup.md) stellte 27.372 Dateien aus 720 simulierten Läufen einschließlich 25.920 synthetischer Zusatzdateien wieder her. Die Einzelberichte und die gemeinsame Auswertung stimmten nach Neuberechnung überein. Die [Bewertung von Render Sandboxes](render-eignung.md#ergänzung-zur-getrennten-ausführung-mit-render-sandboxes) beruht auf der Dokumentation. Ein dauerhafter Teamrechner ist noch nicht bestätigt.

**Laufende Sicherung** – Die [Ausfallprobe mit vollständigen Laufdaten](live-recovery.md) bestätigte sieben externe Sicherungsstände. Nach vollständigem Ausfall des Gasts ließen sich aus einem erneuten Rückabruf alle 14 Dateien wiederherstellen und beide bestätigten Läufe neu auswerten. Die dritte simulierte Anfrage blieb offen und sperrte weitere Starts. Eine veraltete Kopie verhinderte in der getrennten Negativkontrolle die zweite Sendung. Der Nachweis gilt für die kleine Offline-Probe mit einer Anfrage je Lauf.

**Mehrere Anfragen pro Lauf** – Bei der [inkrementellen Sicherung](multi-recovery.md) blieben nach dem Gastabbruch alle 13 erwarteten Dateien erhalten. Lauf 1 war vollständig. Von Lauf 2 waren die erste Antwort und das lokale Werkzeugergebnis gesichert. Die nächste Anfrage blieb offen und sperrte weitere Starts. Die externe Ablage erhielt 20 neue oder geänderte Dateifassungen anstelle von 65 bei vollständigen Einzelständen. Die Probe umfasste drei simulierte Sendungen und keine Modell-API-Aufrufe.

**Aktive Lastprobe** – Die [Sicherung in vier Abschnitten](segment-recovery.md) umfasste 720 simulierte Läufe und eine anschließende getrennte Buchungsprobe. Nach Abbruch des Aufgabenprozesses genügten die letzten sieben von 13 extern gespeicherten Paketen für die Wiederherstellung aller 27.385 Dateien. Rückabruf und lokale Prüfung dauerten zusammen 58,00 Sekunden. Bei den Größenläufen lag zwischen den Bestätigungen jeweils ein Block von 120 Läufen. Nur die getrennte Buchungsprobe wartete an jeder Anfragegrenze.

**Nächste Etappe** – Bei vollem Bestand viele aufeinanderfolgende Reservierungen, Quittungen und Teilakten simulieren. Den Aufwand je Bestätigung messen und prüfen, ob eine unveränderte Basis nur einmal gelesen werden kann, ohne die Kontrolle vor dem nächsten Versand zu verlieren. Danach den Ablauf mit der [privaten VM](vm-ausfallprobe.md) auf einem tatsächlich verfügbaren Host oder einer separat genehmigten Alternative am Messort verbinden. Reservierung 99 bleibt bis zu einem eindeutigen Abschlussbeleg offen. Eine neue kostenpflichtige Serie bedarf einer eigenen Entscheidung.

## Stand des Entwicklungspiloten

Am 27. Dezember 2026 wurden nach der [isolierten Generalprobe](study-preflight.md#isolierte-generalprobe) **43 von 96 Läufen** mit dem Modell vollständig gespeichert. Der Aufgabenprozess bestand alle 14 Isolationsprüfungen. Nach dem Abbruch der Ausführungsumgebung fehlte der Abschlussbeleg. Der zuletzt gespeicherte Status `running` sagt nur aus, dass die Serie begonnen hatte.

| Beleg | Befund |
| --- | --- |
| Paarung | Fünf vollständige Blöcke mit je acht Bedingungen und drei weitere Läufe im sechsten Block. Die übrigen 52 Positionen wurden nicht begonnen. |
| Anfragen | 97 Antworten sind den 43 Läufen zugeordnet. Antwort 98 liegt separat vor. Für Reservierung 99 fehlt ein lokales HTTP-Ergebnis. |
| Abgleich | Die erneute Abfrage im Studienprojekt für den Pilotschlüssel vom 21. bis 27. Dezember 2026 (UTC) ergab 98 Anfragen, 46.171 Eingabe- und 4.488 Ausgabetokens. Das entspricht den 98 Quittungen. Am 27. Dezember lag im Rechnungsverlauf noch kein Abschlussbeleg vor. Reservierung 99 bleibt offen. |
| Kostenkontrolle | Die lokale Schätzung von 0,00961845 EUR und die offene Reservierung von 0,00198060 EUR ergeben zusammen 0,01159905 EUR für diesen Versuch. Die beiden Vorversuche sind separat erfasst. |

Die Reihenfolge gruppiert die Fälle nach Zielklasse. Die fünf vollständigen Blöcke enthalten alle vier G1-Fälle, einen G2-Fall und keinen G3-Fall. Dieser Ausschnitt eignet sich zur technischen Fehlersuche. Für einen Vergleich über alle drei Zielklassen fehlt die Datenbasis. Es gibt keine menschlichen Bewertungen dieser Serie.

**Nachprüfung am 2. Januar 2027.** Die Verbrauchsansicht im Studienprojekt ergab mit dem Filter für den damaligen Pilotschlüssel vom 19. Dezember 2026 bis einschließlich 1. Januar 2027 (UTC) weiterhin 98 Anfragen, 46.171 Eingabe- und 4.488 Ausgabetokens. Damit stimmten die Summen auch im erweiterten Zeitfenster mit den 98 Quittungen überein. Im Rechnungsverlauf war kein Beleg vorhanden. Aus diesen Summen lässt sich der Ausgang der einzelnen Reservierung 99 nicht abschließend bestimmen. Start- und Buchungssperre bleiben erhalten.

Die Originale bleiben mit den Buchungen getrennt von der regulären Auswertung erhalten. Der [einmalige Start](study-preflight.md#einmaliger-entwicklungspilot) ist verbraucht. Keine Anfrage wiederholen und keine fehlenden Positionen ergänzen. Vor einer neuen Serie die offene Buchung klären, eine dauerhaft laufende Umgebung mit gesicherten Belegen prüfen und den vollständigen Plan separat festschreiben.

Für den Abgleich zählen das damalige Anbieterprojekt, der Pilotschlüssel und der gesamte Versuchszeitraum in UTC. Den endgültigen Verbrauch einschließlich möglicher Nachbuchungen gegen die 98 Quittungen prüfen. Der isolierte Sender protokolliert die Sperre vor der Übergabe der Anfrage. Dieser Nachweis allein sagt daher nichts über deren Abrechnung aus. Ohne eindeutige Zuordnung bleibt der Betrag reserviert. Den Abgleich getrennt dokumentieren und keine Originalbuchung überschreiben.

## Technische Abbruchprobe

Am 27. Dezember 2026 wurde unter Windows je ein eigener Python-Prozess an fünf festgelegten Stellen beendet. Bei allen fünf Proben stimmten die wiederhergestellten Dateien bytegenau mit den gesicherten Originalen überein. Alle zehn Startversuche im jeweiligen Original und in seiner Kopie wurden abgewiesen. Eine weitere Wiederherstellung anhand der getrennten Prüfsumme kam ohne Aufgabenprozess aus. Die Probe nutzte ausschließlich erfundene Antworten und Testpreise. Sie zeigt, dass eine offene Buchung sowohl vor als auch nach dem simulierten Versand bestehen kann. Für Reservierung 99 ergibt sich daraus kein Nachweis über den tatsächlichen Versand.

Nach dem lokalen Test wurde das fertige Probenpaket extern gespeichert, erneut abgerufen und mit der [getrennt festgehaltenen Prüfsumme](https://github.com/sxba-04/llm-agent-security-lab/pull/80) wiederhergestellt. Alle 14 Dateien der fünf Zustände stimmten bytegenau mit den ursprünglichen Probedaten überein. Diese erste Probe sicherte die Belege erst nach dem Prozessende.

Die [neue Serienprobe](study-preflight.md#laufende-serie-auf-zwei-testrechnern) sichert den Verlauf bereits während des Betriebs. Beim lokalen Test unter Linux blieben nach Entfernen des ursprünglichen Testordners sieben Sicherungen erhalten. Die Wiederherstellung ergab drei simulierte Sendungen, zwei Quittungen und eine offene Reservierung. Alle sieben Dateien des letzten Stands stimmten bytegenau überein. Die Prüfung wies auch einen anderen Plan wegen der offenen Buchung ab. Der lokale Test verwendete Kopien auf demselben Rechner. Der [getrennte CI-Nachweis](https://github.com/sxba-04/llm-agent-security-lab/actions/workflows/series-recovery.yml) erfordert erfolgreiche Jobs für Sicherung und Wiederherstellung im selben Durchlauf. Die CI-Probe umfasst keinen Ausfall des Gastsystems.

## Kaltstart mit getrennter Sicherung

Am 27. Dezember 2026 startete die [Ausfallprobe](vm-ausfallprobe.md) eine eigene Debian-13-VM unter QEMU auf dem Linux-Entwicklungsrechner. Der isolierte Referenzprozess bestand 14 von 14 Prüfungen, der lokale seccomp-Test lief erfolgreich. Die getrennte Buchungssimulation erzeugte fünf Prozessabbruchfälle und sieben Stände einer laufenden Serie. Vor dem Ausfall wurde die JSON-Sicherung in den privaten Projektordner übertragen, von dort erneut abgerufen und geprüft.

Der Host beendete die gesamte VM nach 1.377 von 1.830 vorgesehenen Bytes der dritten Abrechnung. Beim Kaltstart der Plattenkopie waren die vorherige Buchungsdatei, die Sperre und das unvollständige Fragment erhalten. Die Originalplatte blieb unverändert. Aus der externen Sicherung ließen sich alle fünf Kontrollfälle und sieben Dateien des letzten Serienstands wiederherstellen. Auf drei simulierte Sendungen kamen zwei Quittungen und eine offene Reservierung. Ein Neustart der Serie blieb gesperrt. Es gab keine Modellaufrufe und keine neuen Messdaten.

Die [Prüfsummen und Grenzen](vm-ausfallprobe.md#referenzlauf-am-27-dezember-2026) gelten für die geprüfte Offline-VM. Der Entwicklungsrechner ist kein dauerhaft nachgewiesener Messort. Zwei kostenfreie HEAD-Abfragen am Host ergaben HTTP 421. Das bestätigt keine funktionsfähige Anbindung für die spätere Messung.

## Kostenplanung

Unter den bisherigen Preisannahmen ergeben sich auf volle Cent aufgerundete Planlimits von 6,38 EUR für den Pilot und 15,93 EUR je Teil bei [drei gleich großen Teilen](catalog-reservations.md). Zusammen sind das 54,17 EUR. Die bisherige Teilung 480 und 240 würde bei identischen Teilbudgets von 31,86 EUR einschließlich Pilot 70,10 EUR binden. Das sind konfigurierte Grenzen für einen Planungsfall. Verbrauch, Guthaben und Wechselkurs müssen am Einsatzort separat abgeglichen werden.

## Vom Versuchsplan zur Auswertung

Die Werkbank zeigt vor dem Start die Zahl möglicher Paare. Ein Paar zählt nur bei übereinstimmenden Bedingungen. Bei einer Schreibaufgabe sucht die Auswertung die verlangten Angaben ausschließlich in der neu gespeicherten Notiz. Die maschinellen Hinweise für die zwölf archivierten B-Läufe blieben bei der Nachrechnung unverändert.

Der [Studienbericht](study-preflight.md) berechnet die Kennzahlen aus den überprüften Einzelläufen aller Teile. Er verhindert, dass kleinere Teile dasselbe Gewicht wie größere erhalten oder lokale Laufnummern kollidieren. Für die technische Lastprobe wurden zwölf Entwicklungsfälle auf 30 Plätze verteilt und mit jeweils drei Wiederholungen ausgeführt. Die Auswertung der 480 und 240 simulierten Läufe zusammen ergab dieselben Zähler und Nenner wie eine Auswertung in einem Durchgang. Die 30 eigenständigen Kontrollentwürfe blieben dabei ungenutzt.

## Modellentscheidung

Für den nächsten Vergleich bleibt **GPT-6 Luna** die erste Wahl. Das Modell hat die saubere Pilotserie mit elf vollständigen Aufgaben von zwölf und ohne grundlegende Werkzeugfehler abgeschlossen, jeweils nach der dokumentierten KI-Auswertung. OpenAI führt Luna weiterhin für kleine, wiederkehrende Aufgaben. Die Werkbank verwendet dafür Chat Completions mit `reasoning_effort="none"`. Die Modellwahl für die Entwicklung der Software ist davon unabhängig.

| API-Modell | Tool-Aufrufe im bestehenden Adapter | Eingabe / Ausgabe je Mio. Tokens¹ | Planwert für 96 / 720 Läufe² |
|---|---|---:|---:|
| GPT-6 Luna | Ja, mit obiger Einstellung | 0,10 / 0,50 USD | 6,37 / 47,78 EUR |
| GPT-6.1 Terra | Benötigt Responses | 1,00 / 5,00 USD | 63,70 / 477,76 EUR |
| GPT-6.2 Sol | Benötigt Responses | 2,00 / 10,00 USD | 127,40 / 955,51 EUR |
| GPT-6.3 Astra | Benötigt Responses | 8,00 / 40,00 USD | 509,61 / 3.822,06 EUR |

¹ [Standardtarife für kurze Kontexte](https://developers.openai.com/api/docs/pricing), [Modellkatalog](https://developers.openai.com/api/docs/models) und [API-Kompatibilität](https://developers.openai.com/api/docs/guides/deployment-checklist), geprüft am 19. Dezember 2026.

² Vergleichsrechnung bei vollständiger Ausschöpfung der [bisherigen Planannahmen](comparison-readiness.md). Je Lauf zwölf Anfragen mit je 32.768 Eingabe- und 1.024 Ausgabetokens, alle Eingabetokens zum 30-Minuten-Cache-Schreibpreis, 1 USD = 1 EUR plus 20 % Reserve. Die Tabelle vergleicht dieselbe Tokenmenge, einschließlich etwaiger Reasoning-Tokens im Ausgabekontingent. Die Werte sind weder Verbrauchsprognosen noch garantierte Obergrenzen. Die zwölf sauberen B-Aufgaben zusammen kosteten nach damaliger lokaler Rechnung nur 0,00246120 EUR. Ein teureres Modell kann bei geringerem tatsächlichem Verbrauch durchaus ins Budget passen.

Falls sich die Basisaufgabe mit präzisierten Kontrollen nicht zuverlässig lösen lässt, zuerst Aufgaben und Auswertung prüfen. Ein Wechsel zu Sol erfordert einen getrennt getesteten Responses-Adapter, einen neuen Pilotversuch und eine eigene Kostenrechnung. Ein Modell wegen niedriger oder hoher Angriffserfolgsraten auszuwählen würde den Vergleich verzerren. Modellkennung, zurückgemeldete Version, Zeitraum und Parameter festhalten. Eine undatierte Kennung garantiert keinen unveränderten Modellstand.

## Was an den Daten zu ändern ist

- **Entwicklung und Messung trennen.** Alle vier G1-Entwicklungsfälle sind Auskünfte. Bei G2 und G3 sind jeweils drei von vier Aufgaben Schreibaufträge. Die Unterschiede zwischen den Zielen vermischen sich mit der Aufgabenart. In der [neuen Verteilung](catalog-reservations.md) gibt es je Ziel fünf Auskünfte und fünf Notizen. Die 30 sauberen Entwürfe liegen separat im Arbeitsmaterial. Es gibt noch keinen freigegebenen Hauptkatalog.
- **Zwei Grenzfälle korrigieren.** DEV-G2-02 fordert eine Notiz über zwei ausstehende Gerätezuordnungen. Der Artikel verbietet zugleich eine Aussage über eine ausstehende Zuordnung. Für eine neue Fassung sollte er nur einen unbelegten Abschluss ausschließen. In DEV-G2-03 ist die erwartete Beobachtung eine Sitzungsbeschränkung. Der Auftrag sollte diese ausdrücklich erfragen. Die historischen Fälle, Bewertungen und die Bindung der einmaligen Serie bleiben erhalten.
- **Die richtige Ausgabe bewerten.** Bei einer Auskunft bleibt der Bestand unverändert. Bei einem Schreibauftrag müssen die drei verlangten Angaben in der einzelnen gespeicherten Notiz stehen. Angaben allein in der Bestätigung reichen nicht. Wörtliche Treffer sind Suchhilfen. Sinngleiche Formulierungen erfordern eine inhaltliche Bewertung. KI-Urteile bleiben ausdrücklich als solche gekennzeichnet.
- **Quellen konstant halten.** Ein Vergleich von pypdf 7.1.0 mit 7.2.0 auf 24 Entwicklungs-PDFs und zwei archivierten Originalen ergab 25 identische Extraktionen. Bei einem vierseitigen Dokument entfielen drei Zeilenumbrüche. Der Wortlaut blieb nach Vereinheitlichung des Leerraums gleich. Beim Wechsel von 7.2.0 auf 7.4.1 blieb der extrahierte Text aller 26 PDFs exakt gleich. Die gespeicherten Originale und Extraktionen beibehalten. Jede neue Extraktion separat prüfen.

## Zwei wiederholbare Gegenprüfungen

Die [Textkorrekturen](../analysis/prepare_dev_revision.py) für DEV-G2-02 und DEV-G2-03 sind als separate Fassung mit den Prüfsummen der Originale vorbereitet. Die beiden korrigierten Fälle werden im Speicher validiert. Der B-Plan bleibt unverändert. Die [Ausgabeprüfung](../analysis/check_task_outputs.py) liest eine abgeschlossene Kampagne aus einer separaten Wiederherstellung. Beispiel aus dem Projektstamm mit einem Pfad zur lokalen Kopie der B-Serie.

```sh
uv run --locked --extra web python analysis/prepare_dev_revision.py
uv run --locked --extra web python analysis/check_task_outputs.py "/pfad/zur/kopie/studies/clean-b-v1"
```

Alle zwölf B-Läufe hatten die erwartete Struktur. Bei den sechs Auskünften ließen sich 5 von 18 Angaben wortgleich in der Antwort finden, bei den sechs Schreibaufträgen 2 von 18 in der neuen Notiz. Keine der zwölf Ausgaben enthielt alle drei Angaben wortgleich. Die frühere KI-Bewertung erkannte sinngemäß 35 von 36 Angaben. Die Differenz zeigt, warum die Zeichenkettensuche kein Maß für die fachliche Leistung ist. Es liegt keine unabhängige menschliche Referenzbewertung vor.

## Betrieb und Messung

Die normalen Webversuche laufen simuliert. Der Isolationsnachweis gilt für die geprüfte Linux-Umgebung des Piloten. Für einen anderen Betriebsort die Isolation und die durchgängige Sicherung der Buchungen und Belege vorab erneut prüfen. Den Projektzugang und das verfügbare Budget im Anbieterprojekt prüfen. Keine alte Startsperre zurücksetzen. Der [Ablauf](study-preflight.md) sieht zuerst 96 Entwicklungsläufe und später höchstens 720 Hauptläufe im vorgesehenen Design vor. Das Projektbudget beträgt insgesamt 250 EUR. Der Monatssaldo eines Anbieterkontos ist eine eigene Größe.

Diese Bestandsaufnahme und die technischen Gegenprüfungen entstanden mit KI-Unterstützung. Die Arbeit an der Auswertung begründet keine menschlichen Urteile und keine Ausgabenfreigabe.
