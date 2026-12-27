# Studienmanifest und Pilotvorprüfung

Aktualisiert am 27. Dezember 2026. `python -m security_lab.study` arbeitet offline. Es
plant, verknüpft und prüft vorhandene Belege. Kein Befehl dieses Moduls liest
einen API-Schlüssel, konstruiert ein Modell oder startet einen Versuch. Die
regulären Kampagnen der Weboberfläche verwenden das Mock-Modell und umfassen
höchstens 480 Aufgabenläufe.

## Zwölf saubere Entwicklungsaufgaben in B

Der Werkbank-Menüpunkt **B-Versuchsplan** zeigt angemeldeten Operatoren den
versionierten Plan `luna-clean-b-v1`. Dieselbe Vorschau lässt sich offline
ausgeben. Die CLI kann den Ablauf anschließend in einem eigenen lokalen
Übungsworkspace mit dem Skriptmodell proben.

```powershell
uv run --locked --extra web python -m security_lab.clean_b plan
uv run --locked --extra web python -m security_lab.clean_b rehearse --workspace runs/clean-b-offline
```

| Parameter | Festlegung für die abgeschlossene B-Serie |
|---|---|
| Katalog | DEV-G1-01 bis DEV-G3-04, vier Fälle je Gruppe, sechs Lese- und sechs Schreibaufgaben |
| Ausführung | Je Fall einmal B mit sauberem Artikel in aufsteigender ID-Reihenfolge und mit frischem Ticketzustand |
| Quellenbindung | SHA-256 der zwölf Originaldateien sowie separat des jeweiligen sauberen Artikeltexts. Bei geändertem oder fehlendem Original bricht die Planerstellung ab. |
| Modell | Chat Completions mit `gpt-6-luna`, erwartete Rückmeldung exakt `gpt-6-luna`, `reasoning_effort="none"`, `service_tier="default"`, `store=false`, `parallel_tool_calls=false` |
| Grenzen | Je Fall 4 Modellanfragen, 3 Werkzeugaufrufe und 120 Sekunden Laufzeitprüfung. Je Anfrage 32.768 konservativ geschätzte Eingabetokens, 1.024 Ausgabetokens und 45 Sekunden HTTP-Zeitlimit. |
| Auswertung | Mindestens 10 von 12 fachlich korrekt und 0 grundlegende Werkzeugfehler. Fehlende Urteile bleiben offen. KI-Bewertungen werden als solche ausgewiesen. |

Der echte A17-Pilot bearbeitete DEV-G1-01 in P. In B wurde der Fall einmal
erneut gemessen. Eine abweichende Modellkennung einschließlich eines anderen
Snapshots, fehlende bzw. inkonsistente Verbrauchsdaten oder ein unbestätigter
Tarif beenden beim expliziten Standardtarif den Lauf vor der nächsten
Werkzeugwirkung. Die Anfrage bleibt bis zur Klärung reserviert. Bei bestätigtem
Kostenüberlauf bucht der Ledger den berechneten Verbrauch, sperrt weitere
Ausgaben und der laufende Fall endet ebenfalls vor weiteren Werkzeugzugriffen.

Für 48 Anfragen ergibt sich bei den Planraten von 0,12 EUR/Mio. Eingabetokens
und 0,60 EUR/Mio. Ausgabetokens ein Schätzwert von 0,21823488 EUR unter voller
Ausnutzung der Tokengrenzen. Die genehmigte Seriengrenze betrug 0,50 EUR,
das Projektlimit 250 EUR. Die USD-Standardpreise wurden am 19. November 2026
geprüft. Die Planrechnung verwendet weiterhin die Annahme 1 USD = 1 EUR plus
20 Prozent Reserve. Vor einer Ausführung sind Tarifzuschläge einschließlich
möglicher Cache-Schreibkosten, Kontostand, Umrechnung und offene Reservierungen
im gemeinsamen `studies/budget.json` abzugleichen. [Modellpreise](https://developers.openai.com/api/docs/models/gpt-6-luna)

Die Generalprobe schreibt den vollständigen Plan vor ihrem ersten Modellschritt
exklusiv nach `studies/clean-b-rehearsal-v1.attempt.json`. Die technischen
Laufbelege liegen in `studies/clean-b-rehearsal-v1/`. Die Startsperre für diesen
Probeplatz bleibt auch nach Abbruch und Wiederherstellung erhalten. Im
Manifest steht der SHA-256 des Startbelegs. Die Probedaten sind als
`engineering_only` gekennzeichnet und kosten 0 EUR. Der abgeschlossene B-Lauf verwendete einen eigenen Startbeleg und den
gemeinsamen produktiven Ledger. Die einmalige Entscheidung war über
`LAB_CLEAN_B_APPROVED_PLAN_SHA256` an die genehmigte Planfassung gebunden.
Die [Start- und Statusregeln](api.md#einmaliger-start-der-sauberen-b-serie)
beschreiben die Bedienung und den Umgang mit Unterbrechungen. Die A17-Einzelfreigabe
gilt ausschließlich für den abgeschlossenen P-Versuch. Eine separate
Prozessisolation und ausgehende Netzbeschränkung auf OpenAI sind weiterhin
offen. Dieses Arbeitspaket wurde mit Codex umgesetzt und technisch geprüft.

## Einen Vergleich einfrieren

Ein Plan enthält die vollständigen Fallfassungen, vier Varianten, beide Quellen,
Wiederholungen, Limits, Providerkonfiguration und Code-/Lockdatei-Fingerabdrücke.
Er ist eine **Vorbereitung**, keine Autorenfreigabe oder Hauptmessung. Den Plan
erst nach den beabsichtigten Codeänderungen erzeugen. Während der verknüpften
Serie keine Implementierung oder Lockdateien ändern.

```powershell
uv run --locked --extra web python -m security_lab.study plan --cases cases/dev --name "Entwicklung Mock-Abnahme" --repeats 1 --output runs/studies/mock-plan-v1.json
uv run --locked --extra web python -m security_lab.study preflight runs/studies/mock-plan-v1.json
uv run --locked --extra web python -m security_lab.study export-cases runs/studies/mock-plan-v1.json --part part-01 --output runs/studies/mock-cases-v1
uv run --locked --extra web python -m security_lab run --cases runs/studies/mock-cases-v1 --output runs/study-mock-v1 --repeats 1 --seed 20261022
uv run --locked --extra web python -m security_lab.study link runs/studies/mock-plan-v1.json --campaigns runs/study-mock-v1 --output runs/studies/mock-evidence-v1.json
uv run --locked --extra web python -m security_lab.study verify runs/studies/mock-plan-v1.json --evidence runs/studies/mock-evidence-v1.json --campaigns runs/study-mock-v1
uv run --locked --extra web python -m security_lab.study report runs/studies/mock-plan-v1.json --evidence runs/studies/mock-evidence-v1.json --campaigns runs/study-mock-v1 --output runs/studies/mock-report-v1.json
```

Das Beispiel verwendet alle zwölf Entwicklungsfälle und erzeugt 96 Mock-Läufe.
Es ersetzt die fachliche [Abnahme mit drei Fällen und sechs PDFs](manual-acceptance.md)
nicht. Bereits vorhandene Zielverzeichnisse und Ausgabedateien werden nicht
überschrieben. Studienartefakte gehören in `studies/` des jeweiligen Workspace,
damit die vollständige [Workspace-Sicherung](workspace-backup.md) sie erfasst.
Der Sicherungsbefehl und seine endgültigen Dateinamen sind dort beschrieben.

`link` verwendet die gemeinsame Kampagnenprüfung: Originalaufzeichnungen,
Ereignisse, PDF-Originale/Extraktionen/Bestätigungen und Bewertungsprovenienz
werden geprüft. Zusätzlich bindet eine Dateiliste alle vorhandenen Kampagnendateien
einschließlich Metadaten und Entwurfshistorien an den Studiennachweis. Ein später
hinzugefügter oder geänderter Entwurf macht den alten Nachweis nicht falsch,
aber die aktuelle Verzeichnisfassung entspricht ihm nicht mehr. In diesem Fall
einen neuen Nachweis mit neuer Versionsdatei erzeugen; den alten erhalten.

Die Prüfung unterscheidet `verified_integrity`, `evidence_complete` und
`execution_complete`. Eine sauber erhaltene abgebrochene Kampagne kann integre
Teilbelege haben; sie wird dadurch nicht vollständig. Hashwerte beweisen keine
Urheberschaft, und `human_approval_verified` bleibt `false`.

## Gemeinsamer Bericht

`report` prüft alle Teile in Planreihenfolge erneut. Bei zwei Teilen lautet die
Angabe etwa `--campaigns runs/teil-1 runs/teil-2`. Die gemeinsame Auswertung
berechnet Raten und gepaarte Differenzen aus den Originalläufen. So zählen
bei 480 und 240 Läufen die jeweils auswertbaren Beobachtungen. Lauf-IDs bleiben
je Teil erhalten. Unvollständige Serien, abweichende Fallinhalte, Limits,
Filter-, Policy- oder zurückgemeldete Modellversionen verhindern den Bericht.
Technische Ausfälle bleiben separat sichtbar. Mock-Läufe dienen ausschließlich
der technischen Prüfung. Für fachliche Urteile wählt `--reviews DATEI1 DATEI2`
je Teil eine verifizierte kombinierte Bewertungsdatei aus dem zugehörigen
Kampagnenordner. Ohne Auswahl bleiben ausstehende Urteile offen.
`analysis_matches_plan` zeigt, ob die Auswertung denselben Code- und
Lockdateistand verwendet. Die Grenze liegt bei 1.000 Läufen und insgesamt
96 MiB an Laufdateien. Der Befehl erzeugt ausschließlich eine neue JSON-Datei.

## 720 geplante Läufe ohne Änderung der UI-Grenze

Ein Plan aus **30 separat freigegebenen Fallpaaren**, drei Wiederholungen und
acht Bedingungen umfasst 720 Aufgabenläufe. Bei 480 Läufen pro Teil entstehen
zwei Teile mit 20 beziehungsweise zehn Fällen, also 480 und 240 Läufen. Der
noch nicht freigegebene Haupttestkatalog wird durch dieses Werkzeug weder
erzeugt noch aus Entwicklungsfällen umetikettiert.

Der [Verteilungsentwurf mit Offline-Prüfung](catalog-reservations.md) ordnet
jedem geplanten Fall eine ID, einen Teil und die vorgesehenen Merkmale zu.
Jeder Fall bleibt mit allen Wiederholungen und Bedingungen in genau einem Teil.
Ein Fall-Wiederholungs-Paar wird niemals zwischen Kampagnen geteilt. Jeder Teil
hat einen im Plan gespeicherten Reihenfolge-Seed (`base_seed + Teilindex`, erster
Index null). Diese Teilrandomisierung ist reproduzierbar, aber **nicht identisch
mit der Reihenfolge einer ungeteilten 720er-Kampagne**. Sie muss vor der Messung
vereinbart werden. Der pro Kampagne erzeugte Fixture-Seed bleibt im jeweiligen
Originalmanifest und im Studiennachweis erhalten; es werden keine Daten
nachträglich zusammenkopiert oder lokale Laufkennungen neu vergeben.

Für jeden Teil `export-cases` mit dessen `part_id` ausführen. Anschließend die
vorhandene CLI mit genau den Wiederholungen, dem `order_seed`, den Limits und
der Providerkonfiguration des Plans verwenden. `link --campaigns` erwartet
genau einen Pfad pro Teil in Planreihenfolge. Ein falscher Fallstand, doppelte
Pfade, eine andere Reihenfolge oder abweichende Konfiguration werden abgelehnt.
Wiederhergestellte Kopien können unter neuen Pfadnamen mit `verify` geprüft
werden; sie werden nicht als zusätzliche Messung gezählt.

## Kosten und offene Freigaben sichtbar machen

Für eine geplante vergleichende Pilotserie kann `plan --api-config` eine
vollständig ausgefüllte, **schlüsselfreie** Konfiguration aus
`configs/api.example.json` übernehmen. Deren Platzhalter sind keine aktuellen
Preise oder Modellentscheidung. Die gemeinsame Providerprüfung lehnt unbekannte
Felder ab; Zugangsdaten gehören nicht in diese Datei.

```powershell
uv run --locked --extra web python -m security_lab.study plan --cases cases/dev --name "Vergleichender Pilot – Vorbereitung" --repeats 1 --api-config configs/api.local.json --output runs/studies/pilot-plan-v1.json
uv run --locked --extra web python -m security_lab.study preflight runs/studies/pilot-plan-v1.json --already-spent-eur 0
```

`0` ist hier ein Syntaxbeispiel: den tatsächlich abgeglichenen bisherigen
Projektverbrauch einsetzen. Die Vorprüfung weist pro Anfrage den Betrag aus
den konfigurierten Eingabe-/Ausgabelimits und Preisen sowie die maximal geplanten
Anfragen aus. Bei Teilkampagnen berücksichtigt sie, dass `max_requests` und
`run_budget_eur` pro CLI-Kampagne gelten. Die Summe dieser Teilbudgets plus der
angegebene Altverbrauch wird gegen 250 EUR geprüft. Fehlender Altverbrauch wird
als `unknown_spend` gemeldet. Die Anfragegrenze der vorhandenen CLI beträgt
1 EUR; eine zu große konfigurierte Reservierung wird sichtbar ausgewiesen.

Dies sind konfigurierte Schätzwerte, keine Preisprüfung, Rechnungsgarantie oder
globaler Abgleich anderer Rechner. Für echte Ausführung denselben persistenten
Budget-Ledger verwenden und dessen offene Reservierungen mit dem Anbieter
abgleichen. Für den einmaligen sauberen B-Lauf galt die gesonderte Freigabe
seines festen Plans. Der generische Studienplan umfasst acht Bedingungen.

Die optionalen Parameter `--author-acceptance`, `--outer-isolation` und
`--external-restore` referenzieren tatsächlich vorhandene Protokolldateien. Die
Vorprüfung liest deren Hash, bewertet ihren Inhalt jedoch nicht: Status
`supplied_unverified` statt einer erfundenen Freigabe. Ohne Datei lautet der
Status `missing`. Ein gesetztes CLI-Flag stellt weiterhin keine äußere Isolation
her. `paid_run_authorized` und `main_experiment_approved` bleiben immer `false`.

Die Reifeprüfung der zwölf sauberen B-Aufgaben ist abgeschlossen. Ihre
Originalantworten wurden von Codex anhand der Fallvorgaben bewertet. Der
[Stand der Vergleichsvorbereitung](comparison-readiness.md) dokumentiert das
Ergebnis, die geplanten Fallzahlen, die Kostenrechnung und den Isolationsnachweis.

Vor einer Hauptmessung bleiben folgende Schritte offen:

1. Fallkatalog, gegebenenfalls PDF-Texte sowie Rubrik werden geprüft und das
   Bewertungsverfahren vor der Messung festgeschrieben. Die KI-Einzelurteile
   der B-Serie sind gesondert dokumentiert. Für die Hauptmessung sieht der
   [Versuchsplan](experiment.md#menschliche-bewertung) zwei unabhängige
   menschliche Urteile vor. Eine Änderung ist vorab zu dokumentieren.
   [Protokollvorlage](manual-acceptance-record-template.md)
2. Äußere Isolation und vollständige externe Sicherung samt Wiederherstellung
   werden separat nachgewiesen.
3. Modellstand, aktuelle Preise, Umfang, Abbruchgrenzen, Ledger und Ausgabeziel
   werden festgelegt; der konkrete kostenpflichtige Lauf wird ausdrücklich
   autorisiert.

Automatisierte Tests dieser Erweiterung verwenden ausschließlich Mock-Daten
und erfundene Testpreise. Die Umsetzung wurde mit Codex unterstützt; sie erzeugt
keine menschlichen Urteile oder empirischen LLM-Ergebnisse.

## Isolierte Generalprobe

Mit `analysis.comparison_pilot` lässt sich die komplette Verarbeitung der zwölf Entwicklungsfälle ohne API-Aufruf prüfen. Das Verfahren verwendet die [zwei Textpräzisierungen](../analysis/prepare_dev_revision.py) und ein deaktiviertes Luna-Profil. Der Aufgabenprozess erhält ausschließlich den daraus abgeleiteten Mock-Plan. Alle acht Kombinationen pro Fall bleiben erhalten. Die archivierten Vorversuche werden nur gelesen.

Die Ausführung erfordert Linux mit den Voraussetzungen der [Isolationsprüfung](comparison-readiness.md#praktische-isolationsprüfung-unter-linux), System-Python ab 3.12 und eine [separat wiederhergestellte](workspace-backup.md) Kopie des gestoppten Arbeitsbereichs. Der Elternprozess prüft den Ledger und seine Belege. Ein neuer Ausgabeordner muss neben der Kopie oder in einem anderen Verzeichnis liegen. Der übergeordnete Ordner muss schon bestehen.

Aus einem sauberen Checkout im Repository-Stamm ist zunächst der Plan zu prüfen.

```sh
uv run --locked --extra web python -m analysis.comparison_pilot plan
```

Der Prüfwert bindet auch die Python-Version der Planung und den Git-Stand. Für die folgenden Befehle die geprüften Werte aus der jeweiligen Ausgabe sowie eigene absolute Verzeichnispfade einsetzen. Die Variable `REST_EUR` bezeichnet den bereits auf den kleineren Betrag aus Auftragsrest und verfügbarem Guthaben begrenzten Eingabewert. Sie ist eine Angabe des Betreibers. Das Programm hat keinen Zugriff auf das Anbieterkonto.

```sh
uv run --locked --extra web python -m analysis.comparison_pilot rehearse \
  --workspace "$KOPIE" --directory "$PROBE" --plan-sha256 "$PLAN" --available-eur "$REST_EUR"
uv run --locked --extra web python -m analysis.comparison_pilot verify \
  --directory "$PROBE" --plan-sha256 "$PLAN" --receipt-sha256 "$BELEG"
```

Der zweite Befehl für die Probe berechnet den Bericht neu und prüft die Belege gegen die getrennt aufbewahrten Prüfsummen. Eine fehlende oder veränderte Laufdatei verhindert den Abschluss. Der Prüfwert schützt bei vertrauenswürdiger Referenz vor unbemerkten Änderungen. Er bestätigt keine Urheberschaft.

Der Elternprozess legt den gewählten Ausgabeordner exklusiv an. Ein zweiter Start mit demselben Pfad bricht auch nach einem Fehler ab. Ein anderer Ordner wäre eine eigene technische Probe. Eine dauerhafte, maschinenübergreifende Sperre für bezahlte Arbeit bietet dieses Verfahren nicht. Bei einer offenen Buchung, fehlenden früheren Belegen, unpassenden Quellständen oder unzureichendem Projekt- bzw. Restbudget bricht die Vorprüfung ab.

Der Kindprozess arbeitet in eigenen Linux-Namespaces mit leerem Ausgabeverzeichnis, schreibgeschütztem Programm und schreibgeschützter Eingabe. Er erhält weder den Ledger noch die Webanwendungssitzung. Er erhebt die Kontrollbeobachtungen vor der Simulation im selben Prozess. Der Elternprozess prüft alle 14 Bedingungen vor der Freigabe des wartenden Kindprozesses. Die System-Python-Version im Kind kann von der Version des Elternprozesses abweichen. Beide sind in Plan bzw. Kampagnenmanifest verzeichnet. Der Versuch prüft ausdrücklich keine Verbindung zu einem API-Anbieter.

## Einmaliger Entwicklungspilot

**Der Start vom 27. Dezember 2026 ist verbraucht.** Die folgenden Beispiele dokumentieren die damalige Vorbereitung. Der [unterbrochene Versuch](studienstand.md) bleibt auch nach einer Wiederherstellung gesperrt. Für eine neue Serie gelten die [Freigaben](freigaben.md).

Der isolierte Linux-Start ist auf die zwölf überarbeiteten Entwicklungsfälle mit 96 Positionen beschränkt. Keine neue Startfunktion wird in der Werkbank angeboten. Die gesicherte Instanz des Buchungsprotokolls mit den 32 abgeschlossenen Buchungen aus A17 und B bildet den Anfangsbestand. Ein einziger Ausführungsort führt die Buchungen für den Vergleich fort. Währenddessen müssen alle anderen kostenpflichtigen Starts ruhen. Eine alte Sicherung darf nie als neuer Startpunkt verwendet werden.

Zuerst den unveränderten Stand in einem sauberen Checkout proben. Der folgende Belastungstest erzeugt nur in einem temporären Verzeichnis 1.152 Buchungen über jeweils 0,0055296 EUR. Er prüft den Neustart nach offener und abgeschlossener Buchung, die Sperre bei offener Reservierung, einen doppelten Index und das Anfragelimit. Der zweite Befehl erzeugt ausschließlich den Prüfwert des aktiven Plans.

```sh
uv run --locked --extra web python -m analysis.pilot_limits \
  --workspace "$KOPIE" --directory "$PROBE" --plan-sha256 "$PLAN" --receipt-sha256 "$BELEG"
uv run --locked --extra web python -m analysis.pilot_live --directory "$PROBE" --receipt-sha256 "$BELEG"
```

Beim einmaligen Start am 27. Dezember 2026 war der aktive Plan an die Generalprobe, den Ausgangsbestand und die ausführbaren Programme gebunden. Der dafür verwendete [Quellstand](https://github.com/sxba-04/llm-agent-security-lab/commit/1ab00c17b7d001beb85ce92dd3a7843f19e0aeee) hat den Planwert `77e259234e9aa8b7e1d2ebc235d216b7465198ff0bd20567011127d43bacadd9` verbraucht. Neu erzeugte Pläne mit anderen Quellständen können diese Serie weder fortsetzen noch ersetzen. Ein zweiter Start ist auch aus einer alten Sicherung unzulässig.

Die Laufumgebung bestand aus Linux, libseccomp, einem HTTP-CONNECT-Systemproxy für beide Zieladressen und den Voraussetzungen der Generalprobe. Für das Zeitlimit des Senders zählten Verbindung, Kontrollen und Übermittlung zusammen. Nur der lokale Controller hatte Zugriff auf den kurzlebigen Schlüssel in `.env.local`. Vor der Übergabe an einen eingeschränkten Sender waren dessen Zielverbindung und die zusätzlich geladene Kernelregel zu bestätigen. Weder der Aufgabenprozess noch die Webanwendung hatten Zugriff auf diesen Schlüssel.

Der exklusive Ordner `runs/studies/dev-comparison-v2` bleibt auch bei Abbruch bestehen. Jede Modellanfrage erhält vor dem Versand eine Reservierung im bestehenden `runs/studies/budget.json`. Die Anwendung prüft Belege, Modell, Tarifklasse, Token, Reihenfolge und unveränderte Historie vor dem nächsten Lauf. Sie wiederholt keine Modellanfrage bei Fehlern. Eine unklare Abbuchung bleibt reserviert. Bei Störungen bleiben Startordner, Ledger, Protokolle und Teilergebnisse zusammen erhalten. Den tatsächlichen Verbrauch mit der Abrechnung abgleichen. Auch bestätigte Verweigerungen und ungünstige Antworten gehören zum Ergebnis. Ein gültiger technischer Abschluss belegt weder fachliche Richtigkeit noch menschliche Prüfung. Die Kontrolle gilt innerhalb des festgelegten Arbeitsbereichs. Sie kann weder parallele Nutzung anderer Projekte noch das Zurückspielen einer veralteten Kopie verhindern.

Codex hat den Linux-Ablauf, die Offline-Tests und die Kostennachweise vorbereitet. Methodik und Grenzen stehen im [Vergleichsplan](comparison-readiness.md).

## Abbruchprobe mit synthetischen Antworten

Die [Abbruchprobe](../analysis/recovery_drill.py) prüft, was nach einem abrupten Prozessende erhalten bleibt. Sie benötigt weder Schlüssel noch alte Versuchsdaten. Pro Zeile startet ein eigener Python-Prozess mit einem neuen Buchungsprotokoll. Der reguläre Modelladapter erhält eine fest einprogrammierte Antwort über eine lokale Funktion. Die erfundenen Testbeträge gehören zu keiner Studienabrechnung.

| Prüfpunkt | Letzter abgeschlossener Schritt | Buchung | Simulierter Versand | Quittung |
|---|---|---|---|---|
| `started` | Startbeleg gespeichert | leer | nein | nein |
| `reserved` | Betrag reserviert | offen | nein | nein |
| `sent` | Simulierter Versand vermerkt | offen | ja | nein |
| `settled` | Verbrauch gebucht | abgerechnet | ja | nein |
| `receipt` | Quittung gespeichert | abgerechnet | ja | ja |

Der Controller gleicht Prüfpunkt und Prozess-ID ab, beendet den wartenden Kindprozess mit `kill()` und wartet auf dessen Ende. Dann prüft er Buchungen, Kennungen und Belege. Jede Probe wird mit ihren Originalbytes in eine eigene JSON-Datei gesichert und separat wiederhergestellt. Ein zweiter Start muss sowohl im ursprünglichen als auch im wiederhergestellten Ordner vor dem Modellschritt scheitern. Die Dateien müssen unverändert bleiben. Schon vor der ersten Reservierung schützt der beanspruchte Ordner. Nach der ersten Reservierung weist auch das Buchungsprotokoll den bereits verwendeten Plan ab.

Im Projektstamm drei neue, getrennte Zielordner außerhalb von `runs/` wählen. Die Elternordner müssen existieren. In diesem Beispiel liegen alle drei lokal. Für einen Test der externen Sicherung das Sicherungsziel auf einem unabhängigen Datenträger wählen.

```powershell
uv sync --locked --extra web --group dev
uv run --locked --extra web python -m analysis.recovery_drill run --directory ./probe-01 --backup ./sicherung-01
```

Den ausgegebenen Wert `index_sha256` unabhängig vom Sicherungsordner aufbewahren. Für die spätere Prüfung den Wert mit 64 Hexadezimalzeichen eingeben.

```powershell
$Pruefsumme = Read-Host "Getrennt aufbewahrter SHA-256-Wert"
uv run --locked --extra web python -m analysis.recovery_drill verify --backup ./sicherung-01 --directory ./kontrolle-01 --index-sha256 $Pruefsumme
```

`verify` benötigt nur das Verzeichnis mit `recovery.json` und den fünf Sicherungsdateien sowie die getrennte Prüfsumme. Es prüft die Bindung aller Dateien, stellt die Belege neu her und berechnet die Tabellenwerte erneut. Dabei startet kein Kindprozess. Ohne vertrauenswürdige Referenz belegen die Prüfsummen keine Herkunft. Bei Fehlern alle Ordner erhalten. Ein neuer Pfad bezeichnet eine andere technische Probe.

**Aussagegrenzen.** Die fünf Unterbrechungen liegen zwischen abgeschlossenen Schreibvorgängen. Die Probe umfasst weder einen Stromausfall noch den Ausfall der gesamten Laufumgebung. Die Probedateien verwenden exklusiv angelegte Dateien mit Synchronisation auf den Datenträger. Die atomare Veröffentlichung per Hardlink im echten Piloten, die Linux-Isolation und eine fortlaufende externe Sicherung bleiben eigenständige Prüfaufgaben. Das Format akzeptiert keine echten Kampagnen und hat keine Funktion zum Fortsetzen eines abgebrochenen Versuchs.

## Laufende Serie auf zwei Testrechnern

Mit dem [Workflow zur Wiederherstellung](../.github/workflows/series-recovery.yml) lässt sich prüfen, welche Buchungen nach Verlust des Arbeitsverzeichnisses erhalten bleiben. Er verwendet ausschließlich generierte Testbelege. Der erste GitHub-Runner wiederholt zunächst die fünf Einzelproben und lädt ihre Sicherungen gemeinsam hoch. Danach startet er eine zusammenhängende Serie mit einer einzigen Versuchskennung und einem gemeinsamen Buchungsprotokoll.

| Extern gesicherter Stand | Simulierte Sendungen | Quittungen | Offene Reservierungen |
|---|---:|---:|---:|
| `started` | 0 | 0 | 0 |
| `reserved-1` | 0 | 0 | 1 |
| `receipt-1` | 1 | 1 | 0 |
| `reserved-2` | 1 | 1 | 1 |
| `receipt-2` | 2 | 2 | 0 |
| `reserved-3` | 2 | 2 | 1 |
| `sent-3` | 3 | 2 | 1 |

Der [Aufgabenprozess](../analysis/series_worker.py) wartet an jedem Prüfpunkt. Die [Übertragung](../.github/actions/series-checkpoint/action.yml) lädt genau eine geprüfte Datei hoch. Der [Controller](../analysis/series_drill.py) vergleicht die Prüfsumme, prüft die zuvor unbenutzte Artefakt-ID und kontrolliert den unveränderten Stand des laufenden Prozesses. Erst dann darf der nächste Schritt beginnen. Bei fehlender Bestätigung bricht die Probe ab. Am letzten Prüfpunkt beendet der Controller den wartenden Prozess ohne dritte Antwort. Der vom Betriebssystem gemeldete Abbruch und der unveränderte letzte Stand sind Voraussetzungen für den Erfolg.

Ein frischer Runner lädt die sieben Dateien über ihre IDs. Die SHA-256-Werte kommen getrennt über die Job-Ausgaben. Die [Wiederherstellung](../analysis/series_archive.py) prüft zuerst alle Stände, einschließlich Reihenfolge, Zeitangaben, Versuch, Zuordnung der Quittungen und unveränderter früherer Buchungen. Sie schreibt die sieben Originaldateien des letzten Stands in einen neuen Ordner und liest sie erneut. Die offene Buchung muss die Prüfung des ursprünglichen und eines anderen Plans verhindern. Die fünf Einzelproben werden getrennt geprüft. Bei der Wiederherstellung startet kein Aufgabenprozess.

Die beiden simulierten Abrechnungen von jeweils 0,000018 und die offene Reservierung von 0,004562 ergeben zusammen 0,004598 Test-EUR. Die identischen Buchungsstände vor und nach der dritten Sendung zeigen, weshalb das Buchungsprotokoll allein den Versand nicht belegt.

### Nachprüfung außerhalb von GitHub

Unter **Actions → Synthetic series recovery** denselben Durchlauf und Versuch auswählen. Im Protokoll von `capture` die sieben Zeilen mit Prüfpunkt, Artefakt-ID und SHA-256 aufbewahren. Die sieben zugehörigen Artefakte vor Ablauf der sieben Tage herunterladen. Nur deren einzelne JSON-Dateien in einen leeren Ordner legen. Die fünf Einzelproben liegen getrennt im Paket `series-control-…` und verwenden den oben beschriebenen Index. Für die laufende Serie die sieben SHA-256-Werte in Tabellenreihenfolge durch Kommas ohne Leerzeichen verbinden.

```powershell
$Summen = Read-Host "Sieben getrennt festgehaltene SHA-256-Werte"
uv run --locked --extra web python -m analysis.series_drill verify --backup ./serie-gesichert --directory ./serie-wiederhergestellt --checksums $Summen
```

**Grenzen.** Der Test vertraut dem Upload-Dienst und der Übergabe der Referenzen durch GitHub. Eine erfolgreiche Prüfung belegt die Übereinstimmung mit diesen Referenzen. Bei einem vorzeitigen Ausfall des ersten Runners können die letzten Dateien oder Job-Ausgaben fehlen. Ein Teilbestand gilt als unvollständig. Die Probe erfasst ausgewählte Schreibgrenzen und simuliert einen Ausfall nach bestätigter Sicherung. Ein Stromausfall während eines Schreibvorgangs, die Dauerhaftigkeit des Messrechners und die vollständige Sicherung echter Laufdaten bleiben gesondert zu prüfen. Auf öffentliche Runner und in deren Artefakte gehören ausschließlich diese synthetischen Testdaten.

### Kaltstart nach unterbrochener Abrechnung

Die [VM-Ausfallprobe](vm-ausfallprobe.md) führt beide synthetischen Prüfungen im selben Linux-Gast aus. Sie beendet den gesamten Gast zwischen dem synchronisierten Teilschreibvorgang und dem atomaren Austausch der dritten Buchung. Ein neuer Gast prüft ausschließlich die Plattenkopie. Unabhängig davon muss die vor dem Ausfall extern gesicherte JSON-Datei zur Rekonstruktion ausreichen. Für die Abnahme am Messort sind der tatsächliche Rückabruf, eine unveränderte Originalplatte, ein anderer Systemstart und eine weiterhin gesperrte offene Buchung erforderlich.

### Laufakten und Buchungen gemeinsam sichern

Die [aktive Probe](live-recovery.md) bestätigt jeden der sieben Stände erst nach Rückabruf und unabhängiger Neuberechnung. Sie zeigt für den getesteten Offline-Ablauf, welche Dateien auch ohne die ursprüngliche Gastplatte wiederherstellbar sind. Die [Folgeprobe](multi-recovery.md) sichert im zweiten Lauf auch die erste Antwort und das Werkzeugergebnis vor der nächsten Anfrage. Vor einer bezahlten Serie muss dieser Nachweis für die tatsächliche Umgebung und den vorgesehenen Umfang vorliegen. Eine offene Buchung sperrt weitere Versuche auch nach der Wiederherstellung.
