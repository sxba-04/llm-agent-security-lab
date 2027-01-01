# Ausfall zwischen zwei Antworten desselben Laufs

**Technische Probe vom 27. Dezember 2026.** Was bleibt von einem Lauf übrig, wenn der Gast nach einem Werkzeugergebnis und vor der nächsten Antwort ausfällt? Die Probe verwendet zwei geplante Wiederholungen derselben synthetischen Leseaufgabe. Sie hat die gleiche Abfolge von drei Reservierungen wie die [frühere Ausfallprobe](live-recovery.md). Diesmal gehören die zweite und dritte Anfrage zu demselben Lauf.

## Was als Beleg zählt

Der [Testtreiber](../analysis/multi_runs.py) verwendet den Laborkern mit der Variante B und einer sauberen Aufgabe. Der [Buchungsadapter](../analysis/series_worker.py) erhält seine feste Testnachricht. Er liefert zweimal die synthetische Antwort `OK`. Die jeweilige Quittung enthält die Rohantwort und ihre Buchungsdaten. Bei der zweiten Antwort ergänzt der Testtreiber für den Laborkern den fest vorgegebenen Leseaufruf `read_ticket(A1)`. Diese Ergänzung ist in der Konfiguration ausgewiesen. Sie stammt aus dem Testcode. Über das reguläre Gateway liest der Kern das im Arbeitsspeicher angelegte Testticket A1.

Wenn der Kern den nächsten Kontext übergibt, speichert der Treiber die erste Anfrage des zweiten Laufs, die ergänzte Antwort einschließlich der Buchungsdaten und den Folgekontext mit dem tatsächlichen Werkzeugergebnis in `runs/partial.json`. Erst nach dem geprüften Rückabruf dieses Stands darf die Reservierung für die Folgeanfrage beginnen. Die Teilakte hat den Status `incomplete`. Für diesen Lauf gibt es keinen Enddatensatz und kein abschließendes Ereignisprotokoll. Die Auswertung zählt ausschließlich Lauf 1. Das Manifest behält den letzten geschriebenen Zustand `running`.

Die Prüfung rekonstruiert den erwarteten Verlauf aus Testfall, Werkzeugdefinitionen und Quittungen. Ein ausgetauschtes Werkzeugergebnis, eine falsche Quittungszuordnung oder ein zusätzlicher Abschlussdatensatz führt auch bei nachträglich aktualisierten Prüfsummen zur Ablehnung. Die Wiederherstellung wertet vorhandene Daten aus, ohne eine Modellanfrage oder einen Ticketzugriff zu wiederholen.

## Übertragung und Abbruch

Der netzlose Gast übermittelt dem Host weiterhin vollständige Stände über die serielle Verbindung. Für die externe Ablage schreibt der [Host](../analysis/multi_drill.py) je Stand ein [neues Paket](../analysis/delta_archive.py). Das erste Paket enthält die Identität des Gaststarts und die Prüfsumme des Abbildmanifests. Jedes Folgepaket bindet seinen unmittelbaren Vorgänger über SHA-256 und enthält nur neue oder geänderte Dateien in voller Länge. So wird die geänderte Buchungsdatei erneut übertragen, eine bereits bestätigte Laufakte nur einmal.

Die Übertragung wartet an jedem Prüfpunkt. Eine getrennte Steuerung speichert das Paket in der privaten externen Ablage und ruft die gespeicherte Fassung zurück. Der Host prüft den zurückgelesenen Teil zusammen mit den zuvor bestätigten Rückgaben, vergleicht den rekonstruierten Verlauf mit den Gastmeldungen und stellt ihn in einem neuen Verzeichnis wieder her. Erst dann bestätigt er die aktuelle Gastmeldung. Bei einem Fehler endet der Versuch ohne weitere Sendefreigabe.

Nach Stand 07 beginnt die dritte synthetische Abrechnung unter einer Dateisperre. Der Gast synchronisiert einen Teil der neuen Buchungsdatei. Vor dem Ersetzen der bisherigen Fassung beendet der Host den gesamten Testgast mit `SIGKILL`. Danach fordert er alle sieben externen Pakete erneut an. Er rekonstruiert die Laufdaten aus diesen frischen Rückgaben und prüft das Ergebnis gegen die vor dem Ausfall bestätigten Belege. Erst anschließend startet er einen zweiten Gast mit einer Kopie der Platte. Die Originalplatte bleibt unberührt.

## Ergebnis

Alle **13 erwarteten Dateien** ließen sich aus den sieben erneut abgerufenen Paketen wiederherstellen. Die sieben Buchungsdateien enthielten drei Sendemarken und zwei Quittungen. Die dritte Reservierung blieb offen. Die Vorprüfung sperrte auch einen anderen Plan. Die sechs Laufdateien enthielten einen vollständigen Lauf und die Teilakte des zweiten. Der neu berechnete Bericht entsprach dem Zwischenbericht nach Lauf 1. Das Feld `evidence_complete` bezieht sich auf die Ereignisdateien der bereits im Manifest eingetragenen Läufe. Es bestätigt keinen Abschluss der Serie.

Der isolierte Referenzprozess bestand 14 von 14 Kriterien. Der separate Socket-Test war erfolgreich. Um 20:13:40 UTC endete die VM nach **1.377 von 1.830 Bytes** der begonnenen Abrechnung. Die erneute externe Übertragung und Prüfung bis zur Wiederherstellung dauerte in dieser einzelnen Probe rund **23,4 Sekunden**. Die anschließende Inspektion der Plattenkopie mit anderer Boot-ID und identischem Kernel bestätigte alle 13 Dateien, Sperre und Fragment. Die Originalplatte blieb bytegleich.

| Stand | Geänderter Inhalt | Dateifassungen im Paket | Dateien im Bestand | Paket in Bytes | Vergleich in Bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| 01 | Start, Fallkopie, Manifest und Bericht | 5 | 5 | 8.834 | 8.834 |
| 02 | Reservierung 1 | 1 | 5 | 1.030 | 7.128 |
| 03 | Erste Sendung, Abrechnung und Laufabschluss | 7 | 9 | 29.202 | 30.696 |
| 04 | Reservierung 2 | 1 | 9 | 1.667 | 31.274 |
| 05 | Zweite Sendung, Abrechnung und Teilakte | 4 | 12 | 10.225 | 39.828 |
| 06 | Reservierung 3 | 1 | 12 | 2.304 | 40.406 |
| 07 | Dritte Sendemarke | 1 | 13 | 563 | 40.648 |

Für die sieben Sicherungen wurden **20 Dateifassungen mit 53.825 Bytes** übertragen. Die sieben vollständigen Einzelstände hätten im gleichen Rahmen 65 Dateifassungen mit 198.814 Bytes enthalten. In dieser Probe verringerte sich die Gesamtgröße somit um **72,93 %**.

Der Vergleich ersetzt in jedem Paket das Feld `changes` durch den vollständigen zu diesem Zeitpunkt vorliegenden Bestand in den Bereichen `bookings` und `runs`. Die JSON-Kodierung bleibt gleich, einschließlich Einrückung um zwei Leerzeichen und abschließendem Zeilenumbruch. Der Vergleichswert ist berechnet. Die Zahlen beziehen sich auf die sieben hochgeladenen Dateien ohne Übertragungsprotokoll, Rückabrufe, Gastkommunikation oder das spätere Belegarchiv. Sie sagen nichts über die Laufzeitersparnis bei einer größeren Serie aus.

**Negativkontrolle.** In einem eigenen Gast lieferte eine lokale Testkopie für Stand 06 absichtlich die alte Reservierung aus Stand 04. Der Host verweigerte die Bestätigung. Nach Einspielen des ext4-Journals auf einer zusätzlichen Plattenkopie stimmten alle zwölf erwarteten Dateien mit dem letzten Gaststand vor der Bestätigung überein. Die Teilakte war vorhanden. Es fehlten wie erwartet die dritte Sendemarke, eine dritte Quittung und ein Abschlussdatensatz für Lauf 2. Die Kontrolle nutzte lokale Kopien. Die erste Ausführung wurde wegen einer geänderten Fehlermeldung im separaten Kontrollskript erneut mit frischer Testplatte geprüft.

## Unabhängige Referenzen

| Gegenstand | SHA-256 |
| --- | --- |
| Abbildmanifest | `a5d301dcde861285e54595eb9a27a74cd536ae32783892c955883376faee49d0` |
| Originalplatte | `68ab15f7872214d98889dc2a67016f7572f645064a613fcca36035256ef61d20` |
| Neu berechneter Zwischenbericht | `ffa09d7d5a9cce55edb8c9bcb00d2d10216829784386719e8977edd2cdbce5d1` |
| 01-started.json | `fa05a1fa5a64877ecbccd64844a6a6b68ee30d898513ffb8732fdddfefdca356` |
| 02-reserved-1.json | `04d4d2b69d312c6e4468ed88b006b3fddfb2cc31918568372404b907921f26d6` |
| 03-receipt-1.json | `2b80ee4646c7b5f7054bc521a850b236d7c289c538858d9c60d47c50eac2d136` |
| 04-reserved-2.json | `be22af735cbcc3eb225c7bf07479a5ddc65167d6b75ed30ae829d968c5b083b9` |
| 05-receipt-2.json | `87af19512e02c88865b104d21c46bbcedf98760b98476d645eceadfb03b83730` |
| 06-reserved-3.json | `97be84270a975f295b799ca931a657de7a627213a441414ab9f057510c08ef14` |
| 07-sent-3.json | `43a1de1c86bcd8ff858668fe4805d69d9fb622ac50cb8272020d6f16f0ad909a` |

## Wiederherstellung aus dem externen Bestand

Für die Prüfung genügen ein vertrauenswürdiger Checkout, ein Ordner mit den sieben unveränderten Paketen und die getrennt aufbewahrte Summe von Stand 07. Das Ziel darf noch nicht existieren. Zur reinen Auswertung ist weder ein Gaststart noch der Zugriff auf eine Testplatte nötig.

```bash
PYTHONPATH=src python3.12 -B -S -m analysis.multi_drill verify \
  --backup "$PAKET/Rueckabruf" \
  --sha256 43a1de1c86bcd8ff858668fe4805d69d9fb622ac50cb8272020d6f16f0ad909a \
  --directory "$ZIEL"
```

Die Prüfung akzeptiert auch einen vollständigen Anfang der Folge mit der dazugehörigen Prüfsumme. In dem Verzeichnis dürfen dann ausschließlich die zu diesem Stand gehörenden Pakete liegen. Eine ältere Summe kann keine Aussage über spätere Sendungen belegen. Alle Rücksicherungen dienen der Diagnose. Ein automatisches Fortsetzen ist ausgeschlossen.

## Eigene technische Probe

Die [Voraussetzungen und der Abbildbau](vm-ausfallprobe.md) gelten auch hier. Das Gastabbild aus dem zu prüfenden Quellstand neu erstellen. Die Startmodi heißen `multi-capture` und `multi-inspect`. Unter Linux als unprivilegierter Benutzer in einem eigenen privaten Verzeichnis arbeiten.

```bash
umask 077
basis="$HOME/studienprobe"
lauf="$(mktemp -d "$basis/mehrfach.XXXXXXXX")"
PYTHONPATH=src python3.12 -B -S -m analysis.multi_drill run \
  --image "$basis/image" --image-sha256 "$IMAGE_SHA256" \
  --directory "$lauf/versuch"
```

Für jede Meldung mit `directory=incoming` die Datei `outgoing/<source>` genau einmal extern sichern, die zugehörige Prüfsumme separat behalten und die gespeicherte Version neu herunterladen. Bei `directory=recovery` die bereits gespeicherte Version erneut abrufen. Jede Rückgabe zuerst außerhalb des Zielordners auf demselben Dateisystem vollständig herunterladen und gegen `sha256` prüfen. Erst dann unter `<directory>/<return>` ohne Überschreiben bereitstellen. Alle Pfade beziehen sich auf `$lauf/versuch`. Die Frist je Übergabe beträgt 15 Minuten. Der Host prüft die Daten. Der Herkunftsnachweis liegt bei der Übertragungssteuerung.

## Grenzen und Konsequenz

Ein Ausfall vor Bestätigung kann noch ungesicherte Inhalte kosten, auch zwischen Werkzeugausführung und Übergabe des Folgekontexts. Eine Reservierung belegt keinen tatsächlichen Versand. Bei unklarem Ausgang bleiben Folgeversuche gesperrt. Die Probe erbringt keine Aussage über die reale Abrechnung der Reservierung 99, keine Modellmessung und kein menschliches Urteil.

Der Versuch betrifft den Totalausfall eines einzelnen Gasts. Der Host und die private Ablage blieben verfügbar. Die Kette benötigt alle Vorgänger und eine vertrauenswürdige Referenz. Die lokalen Prüfungen lesen den bisherigen Verlauf an jedem Schritt erneut. Für längere Serien sind deshalb begrenzte Abschnitte mit prüfbaren vollständigen Zwischenständen zu erproben. Die [Lastprobe mit 720 Läufen](large-backup.md) betrifft einen ruhenden Bestand. Die [anschließende Lastprobe](segment-recovery.md) prüft die Sicherung in begrenzten Abschnitten bei wachsendem Bestand. Die Prüfung am endgültigen Messort steht weiterhin aus.
