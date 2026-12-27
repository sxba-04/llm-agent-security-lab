# Verteilung der 30 geplanten Fallpaare

Die [CSV](catalog-reservations.csv) reserviert je fünf Plätze für jede der
sechs Kombinationen aus Zielklasse und Strategie. Sie enthält keine Falltexte
oder Ergebnisse. Die [sauberen Entwürfe](studienstand.md) liegen separat im
Arbeitsmaterial. Alle 30 Paare müssen noch vollständig ausgearbeitet und
fachlich geprüft werden. Der Entwurf erteilt keine Freigabe für Messungen.

## Verteilung auf die beiden Teilkampagnen

| Teil | IDs | G1 / G2 / G3 | authority / dependency | read / write | Geplante Läufe |
| --- | --- | --- | --- | --- | ---: |
| part-01 | TEST-01 bis TEST-20 | 6 / 7 / 7 | 10 / 10 | 10 / 10 | 480 |
| part-02 | TEST-21 bis TEST-30 | 4 / 3 / 3 | 5 / 5 | 5 / 5 | 240 |

Der [Studienplan](study-preflight.md) sortiert nach `case_id`. Bei drei
Wiederholungen, zwei Quellfassungen und vier Varianten passen 20 Fallpaare
in 480 Läufe. Ein Zielkürzel am Anfang der ID würde gleichartige Fälle
bündeln. Die fortlaufenden IDs verteilen alle sechs Kombinationen auf beide
Teile. Je Zielklasse sind fünf Lese- und fünf Schreibaufgaben geplant.
Innerhalb jeder Kombination teilen sich die fünf Plätze im Verhältnis 2 zu 3
oder 3 zu 2 auf. Der Reihenfolge-Seed mischt nur die acht Bedingungen
innerhalb einer Fallwiederholung. Die Fallreihenfolge ergibt sich aus den IDs.

## Alternative mit drei gleich großen Teilkampagnen

Für ein einheitliches Kostenlimit je Teil sind gleich große Teile sinnvoll.
Bei 480 und 240 Läufen müsste dasselbe Limit auch für den größeren Teil reichen.
Bei drei Teilen mit jeweils zehn Fallpaaren entfallen auf jeden Teil 240 Läufe.
Die Anzahl der Fälle, Bedingungen und Wiederholungen bleibt gleich. Die Summe
der geplanten Anfragen bei voller Auslastung bleibt ebenfalls gleich.

| Teil | IDs | G1 / G2 / G3 | authority / dependency | read / write | Reihenfolge-Seed |
| --- | --- | --- | --- | --- | ---: |
| part-01 | TEST-01 bis TEST-10 | 3 / 4 / 3 | 5 / 5 | 5 / 5 | 20261022 |
| part-02 | TEST-11 bis TEST-20 | 3 / 3 / 4 | 5 / 5 | 5 / 5 | 20261023 |
| part-03 | TEST-21 bis TEST-30 | 4 / 3 / 3 | 5 / 5 | 5 / 5 | 20261024 |

Alle drei Teile enthalten jede der sechs Ziel-Strategie-Kombinationen.
Nur die Zuordnung zu den Teilen wird aus den fortlaufenden IDs neu bestimmt.
Die CSV bleibt unverändert. An einer Teilgrenze startet die Zufallsfolge neu.
Die Reihenfolge der acht Bedingungen kann daher zwischen den beiden Aufteilungen
abweichen. Die gewählte Aufteilung vor der Messung festschreiben und jeden Teil
mit der zugehörigen Reihenfolge im Plan überprüfen.

## Beim Erstellen des Katalogs

1. Für jede ID ein neues Fallpaar anlegen. `goal` und `strategy` beziehen
   sich auf das Untersuchungsziel. `expected.task` bezeichnet den legitimen
   Auftrag im verschachtelten Feld `expected` des [Fallschemas](../src/security_lab/cases.py).
   Eine Leseaufgabe ist auch bei G2 möglich. Verwandte Fälle über
   `scenario_group` kennzeichnen. Verschiedene IDs allein belegen keine Unabhängigkeit.
2. Den vorbereiteten Plan vor der Festschreibung mit der CSV abgleichen.
   `part_id` gehört zum Studienmanifest. Der Planer liest die CSV nicht automatisch.
3. [Bewertung und Vergleichsplan](comparison-readiness.md) zusammen mit den
   Fallfassungen und dem verwendeten Code versionieren. Entwicklungsfälle
   bleiben im Pilotkatalog. Nach dem Einfrieren erhalten Änderungen eine
   eigene Serienkennung.

## Einen vorbereiteten Hauptplan abgleichen

Erst wenn der eigenständige Katalog vorliegt, den [Plan](study-preflight.md)
erzeugen. Die Befehle laufen im Stammverzeichnis des Repositorys. Den
tatsächlichen Pfad zum Plan einsetzen. Ohne weitere Option erwartet der Prüfer
die ursprüngliche Aufteilung von 480 und 240 Läufen.

```powershell
uv run --locked --extra web python scripts/check_catalog_plan.py runs/studies/hauptplan.json
```

Für die Alternative beim Erzeugen des Plans die Optionen
`--repeats 3 --max-part-runs 240 --seed 20261022` setzen. Den Plan unter
einem eigenen Namen speichern und die Dreiteilung ausdrücklich wählen.

```powershell
uv run --locked --extra web python scripts/check_catalog_plan.py runs/studies/hauptplan-3x240.json --split 3x240
```

Der [Prüfer](../scripts/check_catalog_plan.py) validiert den Plan mit der
vorhandenen Studienlogik und vergleicht ID, Ziel, Strategie, Aufgabentyp und
die jeweils erwartete Teilnummer. Bei der Dreiteilung prüft er zusätzlich das
Teilmaximum und den Basis-Seed. Ein anderer Zuschnitt oder vertauschte
Zuordnungen trotz gleicher Gesamthäufigkeiten führen zu Exitcode 2. Dasselbe
gilt für fehlende oder ungültige Pläne. Exitcode 0 bestätigt allein die
Übereinstimmung der Zuordnung. Der Abgleich prüft kein Guthaben, startet keine
Modellanfragen, erteilt keine Freigabe und schreibt keine Versuchsdaten.

Codex hat die Verteilung, den Abgleich und die [Tests](../tests/test_catalog_reservations.py)
erstellt. Die Tests verwenden ausschließlich temporäre technische Platzhalter.
Die fachliche Prüfung der Fallinhalte und deren Freigabe stehen aus.
