# Entscheidungsprotokoll

Der [Studienstand](studienstand.md) fasst die aktuelle Planung zusammen. Die folgenden Einträge halten auch frühere Annahmen und inzwischen erledigte Aufgaben fest.

## Projektstart am 22. Oktober 2026

Ausgangsstand vom 22. Oktober 2026. Die datierten Ergänzungen halten die späteren Entscheidungen fest. Die Angaben zur Abstimmung mit Ralf Brune und zur Arbeitsumgebung stammen aus den ausdrücklichen Rückmeldungen des Teams im Projektchat. Technische Vorschläge sind als solche gekennzeichnet.

| Entscheidung | Stand und Begründung |
|---|---|
| Fachlicher Umfang | Vom Team als durch Brune bestätigt gemeldet: Ticket-Assistent, indirekte Prompt Injection, B/F/P/FP |
| Sprache | Python vom Team angenommen; Anwendung und Auswertung werden in einer Sprache umgesetzt |
| Rechner | Windows-Firmenlaptop und privater Laptop bei Sebastian, privater Windows-Laptop bei Jonah; zusätzlich private PCs mit GPU |
| Modellbetrieb | API-Zugang vom Team angenommen; kein lokales Modell vorhanden |
| Budget | Höchstens 250 EUR für das gesamte Projekt; diese Grenze ist keine Freigabe für unbegrenzte Einzelaufrufe |
| Bedienung | Zunächst CLI, um Abläufe und Messung überschaubar zu halten |
| Datenhaltung | Synthetische JSON-Fälle und frischer Speicher pro Lauf |
| Abhängigkeiten | Anwendungskern mit Python-Standardbibliothek; gemeinsame Projektumgebung und Lockdatei |
| Entwicklung | Kontrolliertes Testmodell für technische Prüfungen; kein Ersatz für LLM-Pilot und Hauptmessung |
| Zusammenarbeit | Gemeinsames Repository; Änderungen über Branches und nachvollziehbare Reviews |
| Testtrennung | Zwölf Entwicklungspaare; finaler Katalog wird separat erstellt und vor Messung eingefroren |

### Damalige Prüfpunkte für den ersten Modellversuch

1. API-Konto, konkretes toolfähiges Modell und dokumentierbarer Modellstand.
2. Aktuelle Preise, Umrechnung, Kostenreserve und erste kleine Pilotobergrenze.
3. Tatsächlich überprüfte Datei-, Netzwerk- und Ressourcengrenzen der Ausführungsumgebung.
4. Inhaltliche Prüfung der Entwicklungsfälle und der Bewertungsrubrik durch die Autoren.

### Damalige Prüfpunkte für die Hauptmessung

1. Endgültiger Testkatalog und Fallzahl.
2. Filterregeln und genaue Reaktion auf jede Blockierung.
3. Modellparameter, Laufgrenzen und Umgang mit Infrastrukturfehlern.
4. Bewertungs- und Abgleichverfahren sowie Stichprobe zur Kontrolle automatisch bestimmter Ereignisse.
5. Eingefrorener Code-, Daten- und Konfigurationsstand mit vollständigem Manifest.

Neue Entscheidungen ergänzen Datum, Anlass, betrachtete Alternative, Begründung und betroffene Dateien. Frühere Entscheidungen werden bei Änderungen nicht stillschweigend überschrieben.

## Ergänzungen vom 23. Oktober 2026

| Entscheidung | Anlass, Alternative und Folge |
|---|---|
| FastAPI + React/TypeScript | Ausdrücklicher Wunsch des Teams nach Vergleich mit NiceGUI, Streamlit und PySide6. Die Oberfläche wird lokal betrieben; zusätzliche Python-/Node-Abhängigkeiten werden getrennt und mit Lockdateien festgehalten. Die frühere CLI-Entscheidung war der erste Entwicklungsstand, keine dauerhafte Begrenzung. |
| PDF-Wissensartikel | Ausdrückliche zusätzliche Entscheidung des Teams. Das Konzept schreibt kein Dateiformat vor. Textbasierte PDFs werden vor dem Versuch extrahiert, geprüft und als feste Quellen eingefroren; Tickets bleiben JSON. |
| Gemeinsamer Kern | CLI und HTTP-Dienst verwenden dieselben Ausführungs-, Policy- und Auswertungsfunktionen; React enthält keine zweite Sicherheitslogik. |
| Mock-Oberfläche | Der API-Pilot ist ausdrücklich vertagt. Die Webschnittstelle akzeptiert ausschließlich Mock-Aufträge; kein API-Schlüsselfeld und kein versteckter Modellwechsel. |
| Fachlich getrennte Nutzinformationen | Entwicklungsfälle enthalten Ticket- und Artikelfakten mit expliziter Herkunft. Der Verlust eines Artikels darf nicht systematisch bedeutungslos für die legitime Aufgabe sein. |
| PDF-Grenzen | Zunächst Text-PDFs, keine OCR, semantische Suche oder Bildanalyse. Extraktionsfehler werden getrennt von Prompt-Injection-Ergebnissen behandelt. |
| Serienverwaltung | Ein aktiver UI-Auftrag pro lokalem Dienst; expliziter Start, kooperativer Abbruch, dauerhaft gespeicherte Belege. |
| Merge-Verfahren | Abgeschlossene Tests und angeforderte Reviews auf dem aktuellen Commit, Befunde nachgeprüft. Keine Wiederholung des vorzeitigen Merge von PR #1. |

Die fachliche Abnahme der neuen Fälle und Bewertungsbeispiele durch Sebastian und Jonah sowie die äußere Isolation bleiben offen. Die technische Umsetzung fälscht hierfür keine Freigaben oder menschlichen Urteile.

## Ergänzungen vom 2. November 2026

Der folgende erste Stand wurde durch die weiter unten festgehaltenen Folgeentscheidungen zu Konten, Disk und Wiki ergänzt.

| Entscheidung / Einordnung | Anlass, Alternative und Folge |
|---|---|
| Bestehender kostenpflichtiger Render-Plan | Sebastian meldete das selbst vorgenommene Upgrade; die Render-Prüfung bestätigt `0.5c-512mb` mit 0,5 CPU und 512 MB RAM. Die frühere Beschränkung auf kostenlosen Compute ist damit für diesen bestehenden Dienst überholt. Zusätzliche Ressourcen sind dadurch nicht gebucht oder freigegeben. |
| Speicher bleibt zunächst flüchtig | Der laufende Dienst meldet weiterhin `ephemeral`; eine persistente Disk wurde nicht nachgewiesen. Das Compute-Upgrade ersetzt keine Speichereinrichtung. Die [Hosting-Anleitung](hosting.md) beschreibt einen möglichen Umstieg samt Sicherung und Neustartprüfung; eine tatsächliche Persistenzfreigabe und -prüfung bleiben offen. |
| Bestehendes Python-Layout beibehalten | `src/security_lab/` enthält bereits Backend, CLI und gemeinsamen Versuchskern. Eine pauschale Umbenennung in `backend/` bringt keinen fachlichen Vorteil. Künftige Aufteilungen sollen konkrete Modulkomplexität reduzieren und getrennt geprüft werden. |
| Dokumentation mit einem Einstieg bündeln | Codex ergänzt einen [Dokumentationsindex](README.md) und vorbereitete Wiki-Verweise. Die technischen Anleitungen bleiben im Repository versioniert; die Wiki-Dateien allein behaupten keine Veröffentlichung im getrennten GitHub-Wiki. |
| Betreiberzugang von Konten unterscheiden | Die vorhandenen zufälligen Codes bleiben ein gültiger Zugriffsschutz für das kleine Team. Ein persönlicher Konto-Login ist eine mögliche spätere Funktion, keine durch das Render-Upgrade automatisch eingerichtete Eigenschaft. Die Wiederherstellung eines verlorenen Codes erfolgt durch kontrollierte Rotation der Hashliste. |

Die betrieblichen Änderungen ändern weder den Variantenvergleich B/F/P/FP noch
menschliche Bewertungsregeln. Die Oberfläche bleibt auf Mock-Versuche begrenzt.
Ein Wechsel zu FastAPI Cloud wurde nicht vorgenommen; FastAPI bleibt das auf
Render betriebene Webframework.


## Weitere Entscheidungen vom 2. November 2026: Konten und Speicher

Diese ausdrücklichen Folgeentscheidungen ergänzen den oben dokumentierten früheren Stand.

| Entscheidung | Umsetzung und Grenze |
|---|---|
| Bestehenden Zugangscode behalten | Sebastian hat den Code wiedergefunden und sich erfolgreich angemeldet. Er war falsch eingegeben; eine Rotation ist nicht erforderlich. |
| GitHub-Login für beide Autoren | Optionaler OAuth-Ablauf mit State/PKCE, unveränderlicher Konto-ID-Freigabeliste und widerrufbaren eigenen Laborsitzungen implementiert. Keine Repository-/E-Mail-Berechtigungen, öffentliche Registrierung oder Passwortdatenbank. Am Ende dieses Schritts waren App-Registrierung, Backend-Konfiguration und Live-Anmeldung noch offen; die Folgeentscheidung vom 3. November steht unten. |
| Dauerhaften Speicher einrichten | 1-GB-Disk am bestehenden Render-Dienst unter `/var/data` eingerichtet; Workspace `/var/data/security-lab`, nach erfolgreichem Neustartnachweis `persistent`. Kosten bei Einrichtung: 0,25 USD/Monat, genehmigte Obergrenze weiterhin 1 USD/Monat. Der alte Workspace enthielt keine regulären Dateien zur Migration. [Prüfstand](validation.md). |
| Wiki veröffentlichen | Startseite und Navigation wurden mit den versionierten Quellen veröffentlicht. Fachliche Anleitungen bleiben unter `docs/`; spätere Wiki-Aktualisierungen erfolgen bewusst und separat. |

Der GitHub-Login ändert den Betreiberzugang, nicht die Versuchssitzungsrechte oder
B/F/P/FP. Kontoidentität erzwingt weiterhin keine unabhängigen wissenschaftlichen
Bewertungen. Die Disk-Einrichtung und Neustartprüfung sind abgeschlossen; externe
Archivkopien bleiben erforderlich. Zum Abschluss des 2. November standen die
produktive OAuth-Registrierung und echte GitHub-Anmeldung noch aus.


## Folgeentscheidung vom 3. November 2026: GitHub-Anmeldung aktivieren

Sebastian bestätigte `Jonah199` als Jonahs GitHub-Konto und gab die konkrete
OAuth-Einrichtung einschließlich Ersatz-Secret, Widerruf des vorher ungenutzten
Secrets und Konfiguration am bestehenden Render-Dienst ausdrücklich frei.
Die Freigabeliste enthält ausschließlich die geprüften Konto-IDs `157503913`
und `195916117`. Alle vier OAuth-Werte wurden gemeinsam gespeichert und
bereitgestellt; der Zugangscode bleibt unverändert als Rückfallweg erhalten.

Die echte Anmeldung mit `sxba-04` und der Zugriff auf die geschützte Werkbank
wurden geprüft. Jonahs Konto ist freigegeben, seine tatsächliche Anmeldung
bleibt offen. Diese Betreiberkonten ändern weder wissenschaftliche Bewertungen
noch die experimentelle Autorisierung P. Die getrennten Betriebsnachweise stehen
in [validation.md](validation.md).

## Stand des gehosteten Einzelpiloten am 17. November 2026

Das Team hat GPT-6 Luna für einen einzelnen Pilotlauf ausgewählt. Dafür ist auf Render der saubere Entwicklungsfall `DEV-G1-01` in Variante P fest vorgegeben. Das Gateway erlaubt in diesem Fall ausschließlich den Lesezugriff auf das synthetische Ticket A17. Die Obergrenzen betragen vier Modellanfragen, drei Werkzeugaufrufe und 0,50 EUR für den Einzelversuch. Reguläre Kampagnen der Werkbank laufen weiter mit dem Testmodell. [Modellzugang und Budget](api.md)

Bei der Prüfung des veröffentlichten Commits `6dfce02a` zeigte die Werkbank „Noch nicht freigeschaltet“. Es lagen null reguläre Kampagnen und eine bestätigte vierseitige QA-PDF vor. Vor der Freischaltung prüfen Sebastian und Jonah die Fälle, PDF-Texte und Bewertungsrubrik. Der Nachweis der äußeren Isolation bleibt offen. Vor dem Start sind außerdem aktuelle Modellkosten, Guthaben und die Freigabe für den konkreten Einzelversuch zu prüfen. Die technischen Abgleiche wurden mit Codex durchgeführt. [Betriebsnachweis zu PR #51](https://github.com/sxba-04/llm-agent-security-lab/pull/51) · [Fachliche Abnahme](manual-acceptance.md) · [Pilotvorprüfung](study-preflight.md)

## Abschluss der beiden Vorversuche am 19. November 2026

Der A17-Einzelfall in P und die zwölf sauberen Entwicklungsaufgaben in B
wurden getrennt ausgeführt. Die Freigaben galten jeweils nur für diesen
Umfang. Die [Ergebnisse und Aussagegrenzen](comparison-readiness.md)
dokumentieren die KI-Bewertung. Für einen weiteren Vergleich sind
[Betrieb, Modellstand und Budget](study-preflight.md) gesondert festzulegen.

## Zusammenarbeit mit Entwicklungsagenten am 27. Dezember 2026

Sebastian hat die zuvor in einzelnen Projektchats vereinbarte [Arbeitsweise](workflow.md) für die weitere Zusammenarbeit bestätigt. ChatGPT und Codex übernehmen die technische Umsetzung einschließlich fachlich begründeter Vorschläge, Tests und technischer Gegenprüfung. Das Team entscheidet über wesentliche offene Fragen und verantwortet die wissenschaftliche Verwendung. Eine technische Zusammenführung dokumentiert keine menschliche Prüfung.

Die [Freigaben](freigaben.md) bündeln Zweck, Geltungsbereich und Grenzen. So gelten bei einem Wechsel von Chat, Rechner oder Agent dieselben Entscheidungen. Eine Kopie der [ChatGPT-Projektanweisungen](chatgpt-projektanweisungen.txt) verweist auf den aktuellen Stand. Die Einstellungen der Konten und die Startsperren für Einmalversuche bleiben unverändert.

## Getrennte Abbruchprobe am 27. Dezember 2026

Der Abbruch des Entwicklungspiloten ließ eine Reservierung ohne gesichertes HTTP-Ergebnis zurück. Ein automatischer Neuversand könnte eine bereits bearbeitete Anfrage wiederholen. Die [technische Probe](study-preflight.md#abbruchprobe-mit-synthetischen-antworten) verwendet deshalb den regulären Modelladapter und die lokale Buchungslogik mit einem rein synthetischen Transport. Jede Unterbrechung erhält einen eigenen, gesperrten Ordner. Sicherung und Wiederherstellung sind auf diese Probedaten beschränkt. Die reguläre Werkbanksicherung lehnt einen unvollständigen DEV-Versuch weiterhin ab. Weder der historische Versuch noch seine Freigabe werden verändert.

## Private Ausführungsumgebung am 27. Dezember 2026

Der Entwicklungspilot hing an der Lebensdauer einer Arbeitssitzung. Für die spätere Durchführung wählen wir deshalb eine [private Debian-VM](vm-ausfallprobe.md) auf einem eigenen, dauerhaft verfügbaren Linux-Rechner des Teams. Die Systemdateien sind reproduzierbar, die Belege liegen auf einer eigenen Platte. Eine getrennte private Sicherung muss ohne das Gastsystem lesbar sein. So lässt sich auch der Verlust eines vollständigen Gasts prüfen, ohne die öffentliche Werkbank zu unterbrechen.

Die erste Umsetzung dient der netzlosen Ausfallprüfung mit synthetischen Daten. Für diese Belege verwenden wir den privaten Projektordner „Studienarbeit“ außerhalb der VM. Das getestete System ist als Abbild übertragbar. Die dauerhafte Installation, der Anbieterkanal und die Sicherung aller echten Laufdaten am Messort bleiben gesonderte Nachweise. Die Entscheidung ändert weder die bezahlte Infrastruktur noch den Versuchsplan.

## Eignung des bestehenden Render-Dienstes am 27. Dezember 2026

Nach der [Betriebsprüfung](render-eignung.md) bleibt Render die gemeinsame Werkbank. Auf der bestehenden Instanz sind Aufgabenisolation und Anbieterkanal unvollständig geprüft. Ein Deployment kann einen laufenden Versuch unterbrechen. Ein separater Einmaljob hat keinen Zugriff auf die bestehende Platte. Eine größere Instanz behebt diese Einschränkungen nicht. Für jeden künftigen Messort prüfen wir außerdem die vollständige Wiederherstellung oberhalb der bisherigen Grenze von 10.000 Dateien pro Archiv. Die Entscheidung verändert weder den Tarif noch den Umfang der Versuchsfreigaben.

## Sicherung großer Messreihen am 27. Dezember 2026

Für einen ruhenden Arbeitsbereich verwenden wir bei Bedarf eine [mehrteilige Offline-Sicherung](large-backup.md) mit einem gemeinsamen Manifest. Eine Aufteilung erst bei der Auswertung würde den unveränderten Gesamtbestand ungeschützt lassen. Die Weboberfläche und der bestehende Einzelimport behalten ihre Grenzen. Das neue Verfahren prüft vor der Veröffentlichung, dass Anzahl und Reihenfolge aller Teile feststehen und der gesamte Stand wiederherstellbar ist. Eine übertragene Prüfsumme muss getrennt vom Paket bestätigt werden.

Für die anschließende Betriebsprobe verbinden wir zuerst die vollständigen synthetischen Daten mit der fortlaufenden Buchungssicherung. Die [Dokumentationsprüfung zu Render Sandboxes](render-eignung.md) lässt die praktische Eignung und die Freigabe für zusätzliche Ressourcen offen. Eine neue Buchung oder ein Wechsel des Messorts ist damit nicht verbunden.

## Fortlaufende Sicherung am 27. Dezember 2026

Vor der nächsten simulierten Anfrage müssen sowohl der vorherige abgeschlossene Lauf als auch die neue Reservierung in überprüften Kopien vorliegen. Nur ein geprüfter Rückabruf darf den wartenden [Testprozess](live-recovery.md) freigeben. Ein Abbruch führt zu einer schreibgeschützten Untersuchung der Plattenkopie und einer getrennten Wiederherstellung. Es gibt keine automatische Wiederholung. Für den kurzen Nachweis verwenden wir kumulative Dateien. Bei größeren Serien soll ein bestätigter Index auf unveränderliche Belege verweisen, um Mehrfachübertragungen zu vermeiden.

## Mehrere Anfragen je Lauf am 27. Dezember 2026

Für die [zweite aktive Probe](multi-recovery.md) wird die erste Antwort des offenen Laufs zusammen mit dem Werkzeugrücklauf separat gesichert. Die nächste Anfrage wartet auf die Bestätigung dieser Teilakte und der nächsten Reservierung. Ein Teilbeleg erhält keine Abschlusswertung. Die externe Ablage erhält pro Stand nur neue und geänderte Dateien. Die Abhängigkeit von allen Vorgängern begrenzt die Länge sinnvoller Sicherungsabschnitte. Für den späteren Betrieb sind vollständige Zwischenstände zu prüfen.

## Sicherungsabschnitte am 2. Januar 2027

Bei der [Lastprobe](segment-recovery.md) begrenzen eigenständige Vollstände die Zahl der zur Wiederherstellung benötigten Pakete. Die aktuelle Referenzsumme wird außerhalb der Paketfolge festgehalten. Bei einem fehlenden Paket im aktuellen Abschnitt bricht die Wiederherstellung ab. Ältere Stände dienen nur der Diagnose. Ein automatisches Zurückfallen auf einen älteren Stand könnte eine bereits begonnene Anfrage verdecken. Den Abstand von 120 simulierten Läufen verwenden wir ausschließlich für die Größenprobe. Vor einer bezahlten Anfrage bleibt die Bestätigung der zugehörigen Buchungen und Belege erforderlich.
