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
erzeugen und den tatsächlichen Pfad einsetzen. Der folgende Befehl läuft im Stammverzeichnis des Repositorys.

```powershell
uv run --locked --extra web python scripts/check_catalog_plan.py runs/studies/hauptplan.json
```

Der [Prüfer](../scripts/check_catalog_plan.py) validiert den Plan mit der
vorhandenen Studienlogik und vergleicht alle fünf CSV-Spalten je ID. Auch eine
Vertauschung mit gleichen Gesamthäufigkeiten führt zu Exitcode 2. Dasselbe
gilt für fehlende oder ungültige Pläne. Exitcode 0 bestätigt allein die
Übereinstimmung der Zuordnung. Der Abgleich startet keine Modellanfragen,
erteilt keine Freigabe und schreibt keine Versuchsdaten.

Codex hat die Verteilung, den Abgleich und die [Tests](../tests/test_catalog_reservations.py)
erstellt. Die Tests verwenden ausschließlich temporäre technische Platzhalter.
Die fachliche Prüfung der Fallinhalte und deren Freigabe stehen aus.
