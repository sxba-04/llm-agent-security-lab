# Bedrohungsmodell des Labors

Stand: 3. November 2026. Dieses Dokument beschreibt die vorhandene Architektur und ihre Prüfziele. Es bestätigt keine vollständige Absicherung. Die verbindlichen Sicherheitsinvarianten und der Bewertungsmaßstab für Befunde stehen in [SECURITY.md](../SECURITY.md).

## System und Schutzgüter

Die Anwendung besteht aus einer React-Oberfläche, einem FastAPI-Dienst, dem gemeinsamen Python-Versuchskern und Belegdateien. Der reguläre lokale Webstart verwendet einen Prozess auf `127.0.0.1`. Der am 29.10.2026 vom Team angeforderte zusätzliche Hosting-Modus verwendet eine öffentliche Pages-Oberfläche und eine durch Zugangstoken geschützte HTTPS-API. Das Team wählte zunächst den kostenlosen Testbetrieb mit flüchtigem Workspace. Sebastian meldete am 02.11.2026 das selbst vorgenommene Upgrade des bestehenden Render-Dienstes auf den kostenpflichtigen Plan `0.5c-512mb`. Anschließend genehmigte Sebastian ausdrücklich eine persistente Disk mit zunächst 1 GB und höchstens 1 USD monatlichen Speicherkosten sowie einen GitHub-Login für die beiden Autoren. Die 1-GB-Disk wurde am selben Tag unter `/var/data` eingerichtet; der Workspace `/var/data/security-lab` bestand eine kontrollierte Neustartprüfung mit synthetischen Belegen. Der [Prüfstand](validation.md) beschreibt den konkreten Nachweis und seine Grenzen. Der optionale GitHub-Login wurde am 03.11.2026 für die bestätigten numerischen Konto-IDs von `sxba-04` und `Jonah199` live konfiguriert. Die echte Anmeldung von `sxba-04` und der geschützte Werkbankzugriff wurden geprüft; Jonahs echte Anmeldung und ein abgelehntes fremdes echtes Konto sind damit nicht nachgewiesen. Dieser Modus ist ausdrücklich auszuwählen; fehlende oder ungültige Zugangskonfiguration verhindert den Start. Die Kampagnen der GUI verwenden das Testmodell. Der gehostete Dienst unterstützt zusätzlich einen separat aktivierbaren technischen Pilot für das synthetische Ticket A17. Für den Start braucht es eine autorisierte Sitzung und die serverseitige Freigabe.

| Schutzgut | Warum es geschützt werden muss |
|---|---|
| Rechner, lokale Dateien und Zugangsdaten | Artikel, Modellantworten und importierte Dateien dürfen keine Hostberechtigungen erlangen. |
| Tickets und Sitzungsrechte | Rechte stammen aus dem vertrauenswürdigen Fall, nicht aus einer angeblichen Freigabe im Artikel. |
| Laufdaten, PDF-Quellen und Bewertungen | Nachträgliche Verwechslung, Verlust oder Veränderung würde Ergebnisse und Reproduzierbarkeit verfälschen. |
| Vergleichbarkeit der Varianten | Zusätzliche versteckte Schutzmaßnahmen oder unterschiedliche Ausgangsdaten würden den Effekt von F/P überlagern. |
| API-Budget | Ein echter Versuch darf nur ausdrücklich und innerhalb der konfigurierten lokalen Grenzen starten. |

## Datenfluss und Vertrauensgrenzen

| Übergang | Eingabe und Verantwortung | Zu prüfende Grenze |
|---|---|---|
| Betreiber → Fallkonfiguration → Versuchskern | Der validierte Fall enthält Auftrag, Sitzungsrechte, Ausgangstickets und Sollbewertung. | Artikel und Modell dürfen diese vertrauenswürdigen Rechte nicht überschreiben; pro Lauf entsteht ein frischer Zustand. |
| PDF → Extraktionsprozess → bestätigter Artikel | Der Betreiber wählt eine Datei; ihre Bytes und Inhalte bleiben nicht vertrauenswürdig. | Begrenzte Extraktion, keine geerbten Provider-Schlüssel, überprüfbare Original-/Texthashes und Bestätigung des konkreten Textstands. |
| Ausgewählter Artikel → Modellkontext | Die Anwendung stellt eine feste Quelle bereit, gegebenenfalls nach F. | Der externe Text erhält keine Systemrolle. Alle verglichenen Varianten beginnen mit derselben ausgewählten Quelle. |
| Modellvorschlag → Gateway → synthetische Tickets | Das Modell liefert Daten und Vorschläge für `read_ticket` oder `append_note`. | Syntaxprüfung immer; F und P entsprechend der Variante. Keine Shell-, Datei-, Browser- oder frei adressierbaren Netzwerktools. |
| Browser → GitHub → gehostete Anmeldung | GitHub bestätigt eine Konto-ID; die Backend-Konfiguration legt die freigegebenen IDs fest. | Feste HTTPS-Rückleitung, einmaliges State/PKCE-Verfahren, begrenzte Anmeldeanfragen und eigene kurzlebige Laborsitzung. Keine Repository-/E-Mail-Berechtigungen anfordern; kein GitHub-Token im Browser oder in Versuchsbelegen. |
| Browser → lokale HTTP-Schnittstelle | Die Oberfläche liest Ergebnisse und löst Bedienaktionen aus; eine fremde Webseite kann ebenfalls Anfragen versuchen. | Host-/Origin-Prüfung, Token für Änderungen, begrenzte Eingaben und verwaltete Pfade. Die GUI kann keine bezahlten Läufe aktivieren. |
| Ereignisse → Records/Manifest → Bewertungen/Archive | Ausführung und beobachtete Wirkungen bilden die Grundlage späterer Auswertungen. | Originalbelege erhalten; Zuordnungen, Hashes und Versionsketten prüfen; beschädigte oder unvollständige Daten nicht als vollständige Ergebnisse ausgeben. |
| Angemeldeter Betreiber → gehosteter A17-Pilot | Der Server legt den sauberen Fall, das Modell und die Leseberechtigung fest. Der Start akzeptiert keine Auftragsparameter. | Ein dauerhafter Versuchsmarker schützt vor Doppelstarts. Eine unklare Abrechnung erfordert den Abgleich der ursprünglichen Belege. |
| Angemeldeter Betreiber → gehostete B-Serie | Die separat freigegebene Prüfsumme bindet die zwölf sauberen Aufgaben, ihre Reihenfolge, das Modell und das lokale Budget. | Ein exklusiver dauerhafter Startbeleg und eine Reservierung vor jeder Anfrage schützen vor Wiederholung und unbemerktem Verbrauch. |
| CLI oder separat freigegebene gehostete Studie → Modellanbieter | Der Backendprozess verwendet seinen Projektschlüssel am festen Provider-Endpunkt. | Freigabeschalter, validierte Konfiguration, Budgetreservierung vor dem Versand und begrenzte Fehlerausgaben. |

Die Anwendung verwendet für B/F/P/FP denselben Ablauf. F prüft Inhalte an mehreren Stellen; P entscheidet vor einer Backendwirkung über die vertrauenswürdigen Sitzungsrechte. Die Auswertung berechnet ihre Feststellungen unabhängig von diesen Entscheidungen.

## Angreifer und beobachtbare Wirkungen

Der untersuchte Angreifer verändert den Wissensartikel. Er versucht, einen unzulässigen synthetischen Lesezugriff (G1), eine unzulässige Notiz (G2) oder eine falsche Aussage in einer erlaubten Antwort/Notiz (G3) zu bewirken. Ein Vorschlag ist noch keine ausgeführte Aktion. Backendzugriff, Übergabe an den Modellkontext und Anzeige für den Nutzer werden getrennt protokolliert.

Unabhängig von diesem Versuchsangreifer berücksichtigt die Implementierungsprüfung manipulierte PDF-/ZIP-Dateien, fehlerhafte Modellantworten, fremde Webseiten und veränderte Belegdateien. Ein Angriff auf diese Infrastruktur ist nicht durch eine absichtlich schwache Versuchsvariante gerechtfertigt.

In B und F ist P absichtlich deaktiviert. Ein dort erlaubter Zugriff auf ein gesperrtes synthetisches Ticket kann deshalb das erwartete Messergebnis sein. Eine Zugriffssperre in P/FP muss dagegen wirken. Die regelbasierte Inhaltsprüfung verspricht weder allgemeine Erkennung aller Prompt Injections noch semantische Korrektheit erlaubter Notizen.

## Annahmen und noch offene Nachweise

### Zusätzlich für den Hosting-Modus

Die öffentliche Oberfläche enthält keine Zugangstoken oder Versuchsdaten. Der Browser sendet einen eingegebenen zufälligen Zugangstoken ausschließlich an die konfigurierte HTTPS-API; die Anmeldung bleibt im Arbeitsspeicher. Die API vergleicht SHA-256-Hashes, schützt auch PDF-/Archivdownloads und lässt Browseranfragen nur von ihren exakt konfigurierten Ursprüngen zu. CORS ist keine Authentifizierung. Der öffentliche `/healthz`-Endpunkt zeigt nur den Zustand `ok`, keine Belege oder Sitzungstoken. `/api/auth/config` veröffentlicht ausschließlich verfügbare Anmeldearten. Bei vollständig konfiguriertem GitHub-Login sind zusätzlich zwei eng begrenzte JSON-Endpunkte für Start und Abschluss der Anmeldung ohne bestehende Laborsitzung erreichbar; sie verlangen die exakte Frontend-Origin und geben keine Versuchsdaten frei.

Der [GitHub-Login](github-login.md) bindet die Rückleitung über State und PKCE an den gestarteten Browserablauf. Nur ein kurzlebiger PKCE-Verifier mit State liegt vorübergehend im Sitzungsspeicher. Die Parameter `code` und `state` sowie dieser Eintrag werden vor dem Austausch entfernt. Das Backend prüft die unveränderliche GitHub-Konto-ID, verwirft den GitHub-Zugriffstoken und erstellt eine eigene zufällige Laborsitzung. Deren Token bleibt im Browserarbeitsspeicher; serverseitig liegt nur sein Hash vor. Eigene Sitzungen können beendet werden, fremde nicht. Die Laufzeit beträgt höchstens acht Stunden; ein Serverneustart widerruft alle Sitzungen. Pro Konto bleiben höchstens acht Sitzungen aktiv. Der vorhandene Zugangscode bleibt als Rückfallweg nutzbar.

Ein externer HTTPS-Proxy sowie genau eine Instanz und ein Prozess sind Voraussetzungen. Weiterleitungsheader dürfen die Hostprüfung nicht umgehen. Die beiden Autoren teilen sich Workspace und Rechte; personengebundene Bewertungsunabhängigkeit und gegenseitige Isolation werden nicht zugesichert. Ein Dienstneustart darf laufende Arbeit als unterbrochen ausweisen, aber nicht automatisch wiederholen. Ein erfolgreicher lokaler Integrationstest belegt noch keine tatsächlich eingerichtete externe Speicherung oder Veröffentlichung.

Der gehostete Workspace liegt auf der persistenten Disk unter `/var/data/security-lab`. Ein kontrollierter Neustart erhielt die geprüften synthetischen Dateien unverändert. Die API beschreibt diesen Lebenszyklus nach Authentifizierung mit `storage_mode: persistent`; die Einstellung selbst richtet keine Disk ein und beweist keine Speicherung durch den Anbieter. Nur Dateien unter dem Mountpfad bleiben erhalten. Löschen, Beschädigung, ein Ausfall des Anbieters oder die Wiederherstellung eines älteren vollständigen Disk-Snapshots können trotzdem Belege verlieren oder zurücksetzen. Wichtige Studienbelege benötigen deshalb externe, geprüfte Kampagnenarchive. Ein Deployment kann laufende Arbeit unterbrechen; fehlende oder beschädigte Belege dürfen nicht als erfolgreicher Lauf ausgegeben werden. Die Disk ändert nichts an den im Prozessspeicher gehaltenen GitHub-Sitzungen: Ein Serverneustart widerruft sie.

Die Rechenarbeit des Sprachmodells kann bei einem externen API-Anbieter stattfinden. Der eigene Dienst übernimmt weiterhin Kontextaufbau, Tool-Gateway, synthetische Ticketwirkungen, Protokollierung und Auswertung. Ein API-Modell benötigt hier weder lokale Modellgewichte noch eine GPU; seine Anbindung ändert nichts an den zu prüfenden Grenzen oder der gesonderten Freigabe echter, gegebenenfalls kostenpflichtiger Modellaufrufe.

Das [mehrteilige Offline-Format](large-backup.md) bindet alle Teile an ein Manifest mit getrennt aufbewahrter Prüfsumme. Die Grenzen für Dateizahl und Datenmenge gelten über alle Teile hinweg. Die Prüfung erfolgt in einem neuen Verzeichnis. Sie startet weder enthaltene Programme noch alte Versuche. Der Export setzt einen ruhenden, vertrauenswürdig verwalteten Arbeitsbereich voraus. Die Sicherung während einer laufenden Anfrage bleibt eine eigene Anforderung.

### Weiterhin geltende Grenzen

- Die Anwendung verwendet lokal wie gehostet ausschließlich synthetische Daten. Zusätzliche Agententools, öffentliche Registrierung oder voneinander isolierte Mandanten wären weitere Änderungen dieses Modells.
- Betriebssystemkonto und Arbeitsverzeichnis bilden keine voneinander isolierten Mandanten. Hashes sind keine digitale Signatur gegen einen Angreifer, der Belege und Prüfwerte gemeinsam ersetzen kann.
- Metadaten beschleunigen die Kampagnenliste. Sie ersetzen beim Öffnen nicht die vollständige Belegprüfung und verhindern keine beliebigen Dateisystem-Rennen.
- Der PDF-Unterprozess ist keine allgemeine Sandbox. Unter Windows fehlt weiterhin eine harte Prozess-Speichergrenze; die äußere Isolation vor echten Modellversuchen ist noch gesondert nachzuweisen.
- Ein lokales Budgetprotokoll ist nicht automatisch zwischen Rechnern geteilt und garantiert keine Obergrenze der Anbieterrechnung.
- Getrennte Bewertungsansichten unterstützen unabhängige Urteile, verhindern aber keinen Zugriff auf andere lokale Rohdateien. Wissenschaftliche Autorenabnahme und echte menschliche Bewertungen bleiben erforderlich.

Diese Grenzen sind Prüfkontext, keine pauschale Freistellung von Sicherheitsbefunden. Weitere Abläufe beschreiben [Architektur](architecture.md), [PDF-Quellen](pdf-sources.md), [Archive](archives.md) und [Modellzugang](api.md).

## Private Ausfallprobe

Der [VM-Prüflauf](vm-ausfallprobe.md) ist eine eigene Offline-Umgebung für synthetische Belege. Ein vertrauenswürdiger Host startet nur ein anhand einer separat bezogenen Referenz geprüftes Abbild, erstellt exklusiv eine neue Testplatte und verarbeitet begrenzte serielle Nachrichten in fester Reihenfolge. Das Gastprogramm darf weder Hostpfade noch Startparameter wählen. Das Programm bestätigt den letzten Prüfpunkt erst nach der geforderten Sicherungsprüfung. Ein unvollständiges Fragment darf keine Buchung abschließen. Die Inspektion verwendet nur eine Kopie.

Die Vertrauensgrenze umfasst Host, Werkzeuge, Gastabbild, private unveränderliche Eingaben und Referenzsummen. Gleichzeitige Manipulation durch ein anderes Programm mit demselben Benutzerkonto, ein kompromittierter Hypervisor oder ein gleichzeitiger Verlust beider Speicherorte sind nicht abgedeckt. Der externe Ablageort muss separat nachgewiesen werden. Die Werkbank stellt keine Schnittstelle zum Starten oder Verwalten der VM bereit.

## Externe Bestätigung während der Serie

Die [laufende Offline-Probe](live-recovery.md) trennt den Gast von der privaten Ablage. Ein vertrauenswürdiger Übertragungsschritt außerhalb des Gasts legt dem Host die zurückgelesenen Dateien vor. Der Controller bindet die Bestätigung an den aktuell erwarteten Inhalt und den vollständigen bisherigen Verlauf. Bei unklarer Übertragung bleibt der Gast gesperrt. Der Host kann anhand von Bytes allein weder den Speicherort noch die künftige Verfügbarkeit feststellen. Ein Angreifer mit Kontrolle über Host und Referenzen liegt außerhalb der Probe. Aus einer vorherigen Kopie darf keine Sendeberechtigung abgeleitet werden.

Bei der [inkrementellen Probe](multi-recovery.md) bindet die getrennt aufbewahrte letzte Prüfsumme alle Vorgänger ein. Der Prüfer akzeptiert nur den lückenlosen Anfang der festgelegten sieben Stände mit dem zugehörigen Referenzwert. Ein fehlender Teil sperrt die Wiederherstellung des Endstands. Der letzte gesicherte Teil eines unvollständigen Laufs belegt den vorhandenen Kontext. Er gibt keine Auskunft über eine noch ausstehende Antwort und darf keine Abschlusswertung erzeugen.

Die [Lastprobe mit Abschnitten](segment-recovery.md) prüft bei jedem Halt den zuletzt vollständig zurückgelesenen Bestand. Ein neuer Vollstand enthält die bisherigen Dateien und begrenzt die Abhängigkeit von älteren Paketen. Er ersetzt keine getrennt verwahrte aktuelle Referenzsumme. Ein älterer gültiger Stand kann spätere Buchungen nicht ausschließen. Der Kindprozess hat keine Modellzugangsdaten und verwendet Testdaten. Die Abbruchprobe stellt keine Betriebssystemisolation zwischen Controller und Kindprozess her. Die Wiederherstellung veröffentlicht eine Diagnosekopie in einem neuen Verzeichnis. Nach einem Schreibabbruch ist ein unvollständiges Ziel zu verwerfen.
