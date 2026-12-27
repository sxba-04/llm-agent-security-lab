# Eignet sich die bestehende Render-Werkbank für die Messreihen?

**Entscheidung vom 27. Dezember 2026.** Die Werkbank bleibt auf Render. Der aktuelle Webdienst ist für die isolierte Hauptmessung ungeeignet. Seine Platte hat die geprüften Dateien erhalten. Für einen Messbetrieb fehlen die vollständige Prozessisolation, ein geprüfter Anbieterkanal und die vom Dienst unabhängige Wiederherstellung laufender Versuche. Mehr CPU oder RAM löst diese Probleme nicht. Für die Werkbank ergibt sich aus der Prüfung kein Anlass für einen Tarifwechsel.

## Was auf Render geprüft wurde

Im Cloud-Browser liefen die Prüfungen in der regulären [Shell](https://render.com/docs/ssh) des bestehenden Frankfurter Webdienstes. Das Dashboard zeigte eine Instanz mit 0,5 CPU, 512 MB RAM und 1 GB Disk. Der Dienst lief auf [`b16f7c6`](https://github.com/sxba-04/llm-agent-security-lab/commit/b16f7c6fed9310669e02946b30c1c808222f2b50). Die SHA-256-Werte beider Isolationsskripte und des Sendertests stimmten mit dem untersuchten [Projektstand `7b1e3d7`](https://github.com/sxba-04/llm-agent-security-lab/commit/7b1e3d74bdd984c6d2e646d70d7d22a70c44aeb4) überein.

| Prüfung | Beobachtung | Reichweite |
| --- | --- | --- |
| Persistenz | `/var/data` separat eingebunden, Workspace darunter, Modus `persistent`. Zum Prüfzeitpunkt 956 MiB verfügbar. | Die im November geprüften Dateien liegen im dauerhaften Bereich. |
| Integrität | Zuerst SHA-256 des Prüfplans gegen die [Referenz vom 2. November](validation.md) geprüft, danach alle **15 von 15** Dateihashes identisch. Sieben Snapshots vom 21. bis 27. Dezember sichtbar. | Stichprobe über mehrere Deployments. Kein heutiger Neustart, keine Rücksicherung auf die produktive Platte. |
| [Aufgabenprozess](../scripts/check_worker_isolation.py) | 17:45:17 UTC, Rückgabecode 2, `inconclusive`. Das erwartete `/usr/bin/bwrap` fehlte. Das vom Skript vorgesehene System-Python war 3.11.2, der Dienst nutzte 3.12.16. | Keine der 14 Einzelprüfungen wurde erreicht. Das [Projekt](../pyproject.toml) setzt Python ab 3.12 voraus. |
| Linux-Namensräume | Einfache Trennung von Benutzer- und Netzwerkraum gelang. Der erweiterte Versuch mit Mount- und PID-Raum endete beim Ändern der Mount-Weitergabe mit `Permission denied`. | Die erste Probe allein belegt keine Dateisystemtrennung. Das Ergebnis gilt für den getesteten Aufruf auf dieser Instanz. |
| [Sender](../scripts/check_sender_isolation.py) | Der [lokale seccomp-Test](../tests/test_sender_isolation.py) mit einem temporären Socket gelang. In der Shell fehlte der erforderliche HTTPS-Proxy. Die Vorprüfung der Senderumgebung brach ab. | Kein TLS-Nachweis für das erlaubte Ziel und keine Sperrprobe am Kontrollziel über denselben Kanal. Die Anforderung an den CONNECT-Proxy stammt aus unserem Sender. |

Die lokalen Betriebssystemproben liefen ohne übernommene Zugangsdaten. Die folgenden Befehle dokumentieren die beiden unterschiedlich weit reichenden Namespace-Proben und die Prüfung des Aufgabenprozesses.

```sh
env -i PATH=/usr/bin:/bin LC_ALL=C /usr/bin/unshare --user --net -- /usr/bin/true
env -i PATH=/usr/bin:/bin LC_ALL=C /usr/bin/unshare --user --map-root-user --net --mount --pid --fork -- /usr/bin/python3 -IBS -c 'import os,socket;print("child_pid_is_one",os.getpid()==1,"loopback_only",[n for _,n in socket.if_nameindex()]==["lo"])'
env -i PATH=/usr/bin:/bin LC_ALL=C "$(command -v python)" -IBS scripts/check_worker_isolation.py
```

Die Senderprüfung beschränkte sich auf den lokalen Test und die Konfigurationsprüfung mit `sender_environment()`. Es gab keine Modellanfrage, Installation, Änderung an der Dienstkonfiguration oder Ausfallprobe auf dem Webdienst. Die anschließende Abfrage von `/healthz` ergab `ok`.

## Weshalb die vorhandenen Betriebswege ausscheiden

- **Im Webprozess.** Die Oberfläche führt Kampagnen mit dem Testmodell aus. Der frühere [B-Versuch](../src/security_lab/hosted_clean_b.py) lief in einem Thread mit gemeinsamem Workspace. Die beiden gehosteten [Einmalfreigaben](freigaben.md) sind verbraucht. Bei einem Deployment mit Disk beendet Render die alte Instanz vor dem Start der neuen. Damit kann eine laufende Serie ihren Prozess verlieren.
- **Über die Shell.** Der [Linux-Entwicklungspilot](../analysis/pilot_live.py) schreibt in `runs` unter dem Projektverzeichnis. Dieser Pfad lag auf der Instanz außerhalb von `/var/data`. Ein Pfadwechsel allein würde weder den Versuch vom Webdienst trennen noch seine Schreibzugriffe mit der [Werkbanksicherung](workspace-backup.md) koordinieren. Die frühere Pilotsteuerung ist an den damaligen Anfangsbestand gebunden.
- **Als einmaliger Job oder weiterer Dienst.** Nur die laufende Instanz kann auf ihre [Render-Disk](https://render.com/docs/disks) zugreifen. Ein [One-off-Job](https://render.com/docs/one-off-jobs) übernimmt Umgebungsvariablen und läuft separat ohne diese Platte. Auch ein zweiter Dienst kann die Platte nicht mitbenutzen. Er bräuchte eine eigene Lösung für Zugriff, Belege und Kosten.
- **Nach einem Ausfall.** Render erstellt alle 24 Stunden einen Snapshot in derselben Region und hält ihn sieben Tage vor. Bei der Wiederherstellung wird die gesamte Platte zurückgesetzt. Seit dem Snapshot entstandene Buchungen könnten fehlen. Der normale [Export](../src/security_lab/pilot_backup.py) lehnt zudem einen unvollständigen DEV-Versuch bewusst ab. Für einen abgebrochenen Versuch brauchen wir einen gesonderten, laufend bestätigten Sicherungsweg.

Die Angaben zum Plattformverhalten stammen aus der am 27. Dezember 2026 abgerufenen Render-Dokumentation. Die Bewertung betrifft die vorhandene Konfiguration. Andere Render-Architekturen erfordern eine eigene Prüfung.

## Lokale Simulation der Datenmenge

Unter Linux wurden mit `7b1e3d7` zwei technische Serien mit je **720 von 720** Läufen vollständig erzeugt, verknüpft, geprüft, ausgewertet, gesichert und separat wiederhergestellt. Die relativen Pfade und SHA-256-Werte aller Workspace-Dateien stimmten jeweils überein.

| Läufe je Teil | Workspace-Dateien | Datenmenge | ZIP mit Quellen | Höchster RAM-Wert eines Kampagnenprozesses | Berichtsprozess |
| --- | ---: | ---: | ---: | ---: | ---: |
| 240 + 240 + 240 | 1.452 | 25,00 MiB | 5,13 MiB | 25,38 MiB | 62,13 MiB |
| 480 + 240 | 1.449 | 24,89 MiB | 5,12 MiB | 33,57 MiB | 62,20 MiB |

**Nachstellung.** Die zwölf nach Dateiname sortierten JSON-Dateien aus `cases/dev` zyklisch auf 30 Kopien verteilen. Jeweils die zweistellige laufende Nummer als Dateinamen und `CAPACITY-01-` bis `CAPACITY-30-` als Präfix der Fallkennung verwenden. Für jede Aufteilung in einem leeren Workspace die [Studien-CLI](study-preflight.md) ausführen.

1. `plan` mit Seed `20261022`, drei Wiederholungen und `--max-part-runs` 240 bzw. 480. Pro Teil `export-cases` und `security_lab run --provider mock` mit drei Wiederholungen und dem jeweiligen `order_seed`.
2. `link`, `verify` und `report` über alle Teile. Plan, Verknüpfung und Bericht unter `studies` und die Kampagnen unter `campaigns` ablegen.
3. Bei gestoppten Schreibern `security_lab.backup export` mit Quellen und `restore` in ein frisches Ziel. Dateigrößen aufsummieren und je Kindprozess den höchsten residenten Speicher aus `wait4` erfassen. Ein MiB entspricht 1.048.576 Byte.

Die Kopien dienen ausschließlich der technischen Größenprüfung. Sie sind keine eigenständigen Testfälle. Die Werte hängen von Laufzeitumgebung und Dateien ab. Es gab weder parallelen Webbetrieb noch echte Antworten, PDF-Importe oder die Ressourcenbegrenzung des Render-Dienstes. Die Tabelle erlaubt keine Vorhersage von Laufzeit, Gesamtspitze oder Verfügbarkeit auf Render.

### Geprüfte Grenze des Sicherungsformats

Der [Export](../src/security_lab/backup.py) zählt Workspace und Quellen gemeinsam. Die [Grenzen](../src/security_lab/archives.py) betragen 10.000 Nutzdateien zuzüglich Index, 64 MiB pro Datei und je 512 MiB für Archiv und entpackte Nutzdaten. Im dreiteiligen Beispiel waren es 1.452 Workspace- und 320 Quelldateien. In einer Kopie kamen unter `studies/mock-size-fixtures` synthetische JSON-Dateien mit je 32 Byte hinzu.

| Zusatzdateien | Nutzdateien gesamt | Beobachtung |
| ---: | ---: | --- |
| 8.228 | 10.000 | Export, ZIP-Prüfung und Wiederherstellung erfolgreich |
| 8.229 | 10.001 | Export abgewiesen, kein Archiv erzeugt |
| 8.640 | 10.412 | Bereits der Workspace überschritt die Grenze, kein Archiv erzeugt |

**Planungsrisiko.** Bei [höchstens zwölf Anfragen je Lauf](comparison-readiness.md) und einer einzelnen Quittungsdatei je erfolgreicher Antwort wie im Entwicklungspiloten könnten 8.640 Quittungen entstehen. Zusammen mit 720 Laufdateien und 720 Ereignisprotokollen wären das bereits 10.080 Dateien vor allen weiteren Belegen. Das ist eine Obergrenze für dieses Szenario. Die Platzhalter prüfen allein die Dateizahl. Die tatsächliche Zahl der Antworten ist offen. Die Aufteilung von Kampagnen hilft nur, wenn auch die Sicherung getrennte, vollständig überprüfbare Teile unterstützt.

## Was vor einer Hauptmessung nachzuweisen ist

1. Einen dauerhaft verfügbaren, getrennten Messort bestätigen. Die [private Debian-VM](vm-ausfallprobe.md) ist eine getestete Offline-Vorlage. Ihre dauerhafte Installation steht aus.
2. Am Ziel alle 14 Prüfungen des Aufgabenprozesses und den [positiven und negativen Verbindungstest](comparison-readiness.md) des getrennten Senders bestehen. Das System muss fehlende Voraussetzungen vor dem ersten Versand erkennen.
3. Versuchskennung, Startsperre, Reservierungen, Quittungen und vollständige Laufdaten fortlaufend außerhalb des Messrechners sichern. Die Vollständigkeit auch bei maximaler Dateizahl nachweisen, etwa über einzeln prüfbare Teilarchive mit gemeinsamem Verzeichnis. Nach Prozess- und Systemabbruch auf einem zweiten System wiederherstellen und jeden automatischen Neuversand ausschließen.
4. Den [offenen Buchungsstand](studienstand.md) einschließlich Reservierung 99 abgleichen. Eine neue Messreihe braucht einen eigenen Plan und eine Kostenentscheidung. Bis dahin nur technische Proben mit synthetischen Daten.

## Ergänzung zur getrennten Ausführung mit Render Sandboxes

Die [neue Größenprobe](large-backup.md) berücksichtigt auch die beiden Transportdateien je Anfrage. Sie prüft eine ruhende Kopie. Für die Auswahl des Messorts bleibt entscheidend, welche Belege während des Betriebs einen Ausfall überstehen.

Die folgende Einschätzung beruht auf der am 27. Dezember 2026 abgerufenen Anbieterdokumentation. Keine Sandbox wurde gebucht oder praktisch getestet.

| Anforderung | Render Sandboxes | Konsequenz für die Studie |
| --- | --- | --- |
| Standort und Trennung | [Öffentliche Beta](https://render.com/docs/sandboxes), laut [Grenzen und Preisen](https://render.com/docs/sandboxes-limits) derzeit nur Oregon. Keine private Verbindung zu anderen Render-Diensten. | Standort und Datenweg vorab entscheiden. Die Frankfurter Werkbank stellt keinen privaten Speicherkanal bereit. |
| Netzwerk | [Standardeinstellung](https://render.com/docs/sandboxes-creating) erlaubt ausgehenden Verkehr. Vollsperre oder eine HTTPS-Zielliste sind möglich. | Aufgabenprozess ohne Netz und ohne Schlüssel testen. Getrennter Sender mit gültigem CONNECT-Proxy und Positiv- und Negativkontrolle bleibt nachzuweisen. |
| Laufzeit | Voreinstellung 24 Stunden, Leerlaufpause nach 15 Minuten. Hintergrundprozesse allein setzen den Leerlaufzähler nicht zurück. Beide Zeiten sind konfigurierbar. | 720 × 120 Sekunden ergeben bei sequenzieller Ausschöpfung genau 24 Stunden ohne Steuerung und Sicherung. Bei 240 Läufen ergeben sich acht Stunden. Das sind Rechenbeispiele. |
| Wiederanlauf | Terminierung entfernt das lokale Dateisystem. [Laufzeit-Snapshots](https://render.com/docs/sandboxes-snapshots) können alte Prozesse fortsetzen. | Bei unklarem Versand Startsperre erhalten. Externen letzten bestätigten Stand ohne laufenden Sender prüfen. Keine Wiederaufnahme aus einem Prozessabbild mit Sendeberechtigung. |
| Kosten | Hobby unterstützt die Funktion. Für 1 CPU und 2 GB fallen pro aktiver Stunde 0,038 USD für RAM zuzüglich 0,12 USD je verbrauchter CPU-Stunde an. | Eine Instanz unter 24 Stunden Volllast kostet rechnerisch 3,792 USD reine Rechenzeit. Ausgaben für weitere Instanzen, Datenverkehr, Ablage und Modelle sind nicht enthalten. |

**Empfehlung.** Nach der [ersten fortlaufenden Sicherung](live-recovery.md) die Übertragung für mehrere Anfragen pro Lauf und größere Serien erproben. Ein vom Team dauerhaft betriebener Linux-Host mit der [privaten VM](vm-ausfallprobe.md) bleibt die Referenz, sofern ein solcher Host verfügbar ist. Eine getrennte Sandbox kommt für eine ausdrücklich genehmigte technische Probe infrage. Die dokumentierten Funktionen allein belegen weder unsere 14 Isolationskriterien noch einen geeigneten Anbieterkanal.
