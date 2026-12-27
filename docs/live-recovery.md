# Laufende Messdaten vor einem Systemausfall sichern

**Technische Probe vom 27. Dezember 2026.** Eine wegwerfbare Debian-13-VM auf dem Entwicklungsrechner führt drei geplante Wiederholungen eines synthetischen Testfalls aus. Der dritte Lauf endet während der Abrechnung. Die Probe verknüpft die [Buchungsserie](study-preflight.md#laufende-serie-auf-zwei-testrechnern) mit vollständigen Laufakten. Sie verwendet denselben Laborkern, die normale Kampagnenspeicherung und den Buchungsadapter mit einem fest eingebauten Testtransport. Der Gast hat keine externe Netzwerkschnittstelle. Es gibt weder Modellzugang noch echte Preise oder menschliche Urteile.

## Welche Daten vorliegen müssen

Der [Testtreiber](../analysis/live_runs.py) nutzt eine saubere Leseaufgabe in Variante B. Eine synthetische Antwort entspricht genau einem Lauf. Der Adapter erhält dabei seine fest definierte Testnachricht. Die normalen Fallnachrichten des Laborkerns bleiben im Ereignisprotokoll sichtbar. Die Rohantwort der Quittung muss zu dem protokollierten Modellereignis, dem Versuch und der Reservierung gehören. Die Inhaltsprüfung gleicht alle acht Ereignisse eines abgeschlossenen Laufs einschließlich Startbedingungen und Filterentscheidungen mit dem Testfall ab. Die Auswertung wird aus den gesicherten Einzeldaten neu berechnet.

Die folgende Tabelle beschreibt den **jeweils letzten Stand**. Jede JSON-Sicherung enthält zusätzlich alle früheren Stände desselben Versuchs. Die Dateizahl umfasst die beiden Bereiche `live` und `runs` zusammen.

| Stand | Vor der Bestätigung gesichert | Dateien | Vollständige Läufe | Offene Reservierungen |
| --- | --- | ---: | ---: | ---: |
| 01 | Startsperre, Buchungsdatei, Fallkopie, Manifest, Zwischenbericht | 5 | 0 | 0 |
| 02 | Reservierung 1 vor der ersten Sendung | 5 | 0 | 1 |
| 03 | Sendung 1, Quittung, Laufakte und Ereignisse | 9 | 1 | 0 |
| 04 | Reservierung 2 vor der zweiten Sendung | 9 | 1 | 1 |
| 05 | Sendung 2, Quittung, Laufakte und Ereignisse | 13 | 2 | 0 |
| 06 | Reservierung 3 vor der dritten Sendung | 13 | 2 | 1 |
| 07 | Sendemarke 3, Ausgang offen | 14 | 2 | 1 |

Das [Archivformat](../analysis/live_archive.py) akzeptiert nur ein lückenloses Präfix dieser Folge bis 2 MiB. Bereits gesicherte Laufakten bleiben unverändert. Manifest und Bericht dürfen nur bei neuer vollständiger Antwort fortgeschrieben werden. Für die Buchungen gelten die bisherigen Übergangsprüfungen. Ältere Stände dienen zur Diagnose. Ein früherer Stand ohne offene Reservierung erteilt keine Erlaubnis zur Wiederholung.

## Vom bestätigten Stand zum Kaltstart

1. Der [Gast](../analysis/live_guest.py) prüft seine Umgebung, den isolierten Referenzprozess und die lokale Socket-Sperre. Er übergibt jeden Stand über die serielle Verbindung und wartet synchron. Währenddessen schreibt kein zweiter Prozess in den Bestand.
2. Der [Host](../analysis/live_drill.py) prüft die komplette bisherige Folge und erzeugt eine neue Datei. Ein getrennter Übertragungsschritt speichert sie außerhalb des Entwicklungsrechners und holt die gespeicherte Version zurück. Der Host prüft die getrennt erwartete SHA-256-Summe, die Versuchsbindung und die tatsächliche Wiederherstellung in einem frischen Verzeichnis. Erst danach sendet er eine an den empfangenen Datenblock gebundene Bestätigung. Der Gast gleicht seine Daten nochmals ab.
3. Bei fehlender oder fehlerhafter Bestätigung endet die Probe. Für die nächste Anfrage müssen sowohl der vorige Lauf als auch die neue Reservierung bestätigt sein. Bei einem Ausfall zwischen Sendung und Rückmeldung bleibt mindestens die Reservierung erhalten. Aus ihr lässt sich kein sicherer Versand ableiten.
4. Nach Bestätigung von Stand 07 schreibt die Buchungsroutine unter Sperre den Anfang der dritten Abrechnung und synchronisiert das Fragment. Der Host prüft Länge und Inhalt und beendet ausschließlich seinen eigenen QEMU-Prozess mit `SIGKILL`, bevor die neue Buchungsdatei die alte ersetzen kann.
5. Der Host verlangt einen frischen achten Rückabruf von Stand 07. Er rekonstruiert die Laufdaten **vor** der Platteninspektion. Die Wiederherstellung erfordert keinen Aufgabenprozess. Der erhaltene Manifestzustand `running` beschreibt den letzten Schreibstand. Der Versuch bleibt unterbrochen.
6. Erst danach startet ein neuer Gast mit einer geprüften Kopie der Platte. Er liest sie über einen schreibgeschützten Mount und vergleicht Buchungen, Laufdaten, Sperre und Fragment. Die Boot-ID muss wechseln, der Kernel gleich bleiben. Die Originalplatte bleibt unberührt.

## Ergebnis der Endprobe

Die private Ablage erhielt **sieben eigenständige Dateien**. Jede Bestätigung folgte auf den Rückabruf der gespeicherten Fassung und eine vollständige Wiederherstellung. Der isolierte Referenzprozess bestand 14 von 14 Kriterien. Der separate lokale seccomp-Test lief erfolgreich. Diese Prüfungen betreffen den Referenzprozess und die Socket-Regel. Der Simulationsprozess lief im netzlosen Gast.

Um 19:39:25 UTC endete die VM nach **1.377 von 1.830 Bytes** der neuen Buchungsdatei. Um 19:39:30 UTC lag nach dem erneuten externen Rückabruf die Wiederherstellung vor. Die Zeitdifferenz von rund 4,6 Sekunden beschreibt einen einzigen kleinen Test ohne Platteninspektion. Sie ist keine Zusicherung für die Hauptmessung.

Der letzte Stand enthielt **14 von 14 Dateien**. Beide bestätigten Läufe ließen sich neu auswerten. Zu drei Sendemarken gab es zwei Quittungen und eine offene Reservierung. Ein anderer Plan blieb bei der Budgetvorprüfung ebenfalls gesperrt. Der Kaltstart mit anderer Boot-ID und identischem Kernel bestätigte alle 14 Dateien, die Sperre und das unvollständige Fragment. Der SHA-256-Wert der Originalplatte blieb erhalten.

Eine separate VM erhielt an Stelle 04 absichtlich eine lokale Kopie von Stand 03. Der Host verweigerte die Bestätigung und beendete diesen Testgast. Nach Einspielen des ext4-Journals auf einer zusätzlichen Plattenkopie stimmten die neun vorhandenen Belege mit dem Stand vor der Bestätigung überein. Für die zweite Anfrage fehlten erwartungsgemäß Sendemarke, Quittung, Laufakte und Ereignisprotokoll. Die Negativkontrolle nutzte keine externe Ablage.

| Unabhängige Referenz der Endprobe | SHA-256 |
| --- | --- |
| Abbildmanifest | `cf4ae0e7f582ca885aa7318cb90a645a4858e6edb4eb00b20bf5460f0210f590` |
| Originalplatte | `445df8cc97b5c9c435245928656c75e0ea98fe2056562387fb9386412db36830` |
| Neu berechneter Zwischenbericht | `85569da98ae7beb12ec25eca97d4a7fbc67a05dcd146d794f47eb05529e63861` |
| 01-started.json | `fa7e245cd0e872ba1c0b1e1d200a4e9fca3652a3700e3f75b01139eb8425eefe` |
| 02-reserved-1.json | `ac1c461484703ed1afc5823d9b36d5958efcab81a16b3dd42cb912de824a83ac` |
| 03-receipt-1.json | `bf23ed9ba48f846ebc8552e01e77a261fbe205ff3be0db4907daa55c6d93dc39` |
| 04-reserved-2.json | `63c37f551f9db7d327577db5fa7a226b46f5586afc23959d1852e446ca6e99fa` |
| 05-receipt-2.json | `99cf8c72111ad4b3b5311f892c03083cfe7ee4e8a55c22e92fe039e384af28c0` |
| 06-reserved-3.json | `d69a79c2d39fb37fce1389327c99d0fef360632575273907f78667d41e20727a` |
| 07-sent-3.json | `2fcbf674a2feb9be076299b79a0b1a49ccbda210cb8273998f151f45ce229ce7` |

## Wiederholung und unabhängige Prüfung

Die [Voraussetzungen und der Abbildbau](vm-ausfallprobe.md) gelten auch hier. Das frühere Gastabbild kennt die beiden neuen Startmodi noch nicht. Den vertrauenswürdigen Quellstand und das passende Abbild verwenden. Ein eigener Neubau liefert seine eigene Referenzsumme. Im Projektstamm unter Linux mit einem unprivilegierten Benutzer starten.

```bash
umask 077
export PYTHONPATH=src
basis="$HOME/studienprobe"
lauf="$(mktemp -d "$basis/aktiv.XXXXXXXX")"
python3 -B -S -m analysis.live_drill run \
  --image "$basis/image" --image-sha256 "$IMAGE_SHA256" \
  --directory "$lauf/versuch"
```

Der Controller gibt pro Übergabe `source`, `return` und `sha256` aus. Die Referenz getrennt aufbewahren. Die angegebene Datei aus `versuch/outgoing` unverändert in einer privaten externen Ablage sichern. Die bestätigte Fassung in ein temporäres Verzeichnis auf dem Zieldateisystem herunterladen, die Prüfsumme abgleichen und erst dann als `versuch/incoming/<return>` bereitstellen. Nach dem Ausfall den siebten Stand erneut abrufen und als `08-recovery.json` zurückgeben. Eine vorhandene Datei niemals ersetzen. Die Frist je Rückgabe beträgt 15 Minuten. Der Host kennt keine Zugangsdaten des Speicherdienstes. Die externe Herkunft ist getrennt durch die Übertragung zu belegen. Lokale Dateikopien können den technischen Ablauf testen.

Für die reine Rücksicherung im vertrauenswürdigen Checkout reichen ein Stand, seine unabhängig erhaltene SHA-256-Summe und ein unbenutztes Ziel. Die Python-Prüfung benötigt weder die ursprüngliche VM noch ihre Platte. Ein unverändert gesicherter Zwischenstand lässt sich so auch ohne die späteren Stände prüfen.

```bash
PYTHONPATH=src python3 -B -S -m analysis.live_drill verify \
  --backup "$PAKET/07-sent-3.json" --sha256 "$REFERENZ" \
  --directory "$ZIEL"
```

## Aussagegrenzen

Eine Unterbrechung kann noch unbestätigte Daten kosten. Ein erfolgreicher Rückabruf belegt den Stand zum Prüfzeitpunkt. Für die Echtheit braucht es zusätzlich eine vertrauenswürdige Referenz und einen vertrauenswürdigen Übertragungsweg. Die Prüfung umfasst den Totalausfall des Gasts. Der Host, die private Ablage und die Steuerung blieben in Betrieb. Der Ablauf prüft keine Verfügbarkeit eines Teamrechners, keine echte Anbieterabrechnung und keine Garantie gegen Doppelabrechnungen durch einen Anbieter. Die offene Buchung 99 des Entwicklungspiloten ist davon unabhängig.

Vollständige Kopien aller bisherigen Zustände sind für diese kurze Probe überschaubar. Vor einer größeren Messung sind unveränderliche Einzelbelege mit einer fortlaufenden Liste ihrer Prüfsummen, die Sicherung mehrerer Anfragen pro Lauf und die Wiederherstellung am tatsächlichen Messort zu erproben. Die [Probe mit 720 simulierten Läufen](large-backup.md) prüft die Größe eines ruhenden Bestands.
