# Eine laufende Serie in unabhängigen Abschnitten sichern

**Technische Lastprobe am 2. Januar 2027.** Lässt sich eine große Serie noch aus der externen Ablage rekonstruieren, wenn die ersten Sicherungen fehlen? Im untersuchten Aufbau genügten die Pakete 07 bis 13. Alle **27.385 Dateien** stimmten bytegenau mit dem jeweils letzten Stand überein. Die Pakete 01 bis 06 waren für diese Wiederherstellung entbehrlich.

## Was während des Versuchs lief

Ein eigener Linux-Prozess erzeugte mit Python 3.12.16 auf dem [geprüften Quellstand](https://github.com/sxba-04/llm-agent-security-lab/commit/c369445888b2925a1db1f9366bedb69dc11a9f36) zwei getrennte Datensätze.

1. **Lastserie.** Wie bei der [ruhenden Sicherung](large-backup.md) liefen drei Kampagnen mit je 240 Durchgängen des Testmodells. Alle 120 Läufe hielt die Produktion an, also auch in der Mitte jeder Kampagne. Die 25.920 zusätzlichen Dateien sind Größenplatzhalter für zwölf mögliche Anfragepositionen je Lauf mit je drei Belegarten. Sie belegen weder Sendungen noch Abrechnungen. Aus den Laufakten wurden alle drei Einzelberichte und der gemeinsame Bericht neu berechnet.
2. **Buchungsprobe bei vollem Datenbestand.** Im selben Prozess folgte der getrennte [Test mit mehreren Anfragen](multi-recovery.md). Vor jeder weiteren simulierten Anfrage wartete der Prozess auf die Prüfung der zugehörigen Belege. Die Sicherung enthielt unverändert die 27.372 Dateien der Lastserie. Am Ende kamen 13 Dateien der Buchungsprobe hinzu. Nur deren erster Lauf war abgeschlossen. Die erste Antwort und das lokale Werkzeugergebnis des zweiten Laufs blieben als Teilakte erhalten. Die dritte Testsendung blieb ohne Quittung. Die offene Reservierung blockierte auch einen anderen Plan.

Der [Controller](../analysis/segment_drill.py) schrieb zu jedem Halt ein komprimiertes Paket. Eine getrennte Steuerung speicherte das Paket einmal in der privaten externen Projektablage und rief diese Fassung zurück. Der Controller rekonstruierte den aktuellen Bestand aus den zurückgelieferten Paketen des Abschnitts und verglich die Bytes mit dem pausierenden Original. Bei einer Abweichung gibt er die nächste Arbeitseinheit nicht frei.

Nach der letzten Prüfung beendete der Controller den wartenden Kindprozess mit `SIGKILL`, ohne die letzte Sendung zu quittieren. Er forderte anschließend nur den letzten Abschnitt erneut aus der externen Ablage an. Die Wiederherstellung nutzte ein neues Verzeichnis. Ein zusätzlicher Vergleich mit dem erhaltenen Original diente ausschließlich der Kontrolle. Anders als bei der [VM-Probe](vm-ausfallprobe.md) blieben Betriebssystem, Datenträger, Controller und Ablage verfügbar.

## Messergebnis

| Stand | Prüfpunkt | Form | Dateien im Bestand | Paket in Bytes | Vollstand in Bytes | Warten in s |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| 01 | 120 Läufe | Voll | 4.563 | 181.992 | 181.992 | 33,09 |
| 02 | 240 Läufe | Änderungen | 9.124 | 201.051 | 366.881 | 7,27 |
| 03 | 360 Läufe | Voll | 13.686 | 520.620 | 520.620 | 7,52 |
| 04 | 480 Läufe | Änderungen | 18.247 | 211.056 | 714.321 | 7,02 |
| 05 | 600 Läufe | Voll | 22.809 | 864.817 | 864.817 | 8,79 |
| 06 | 720 Läufe | Änderungen | 27.372 | 265.888 | 1.112.391 | 7,26 |
| 07 | Start Buchungsprobe | Voll | 27.377 | 1.116.653 | 1.116.653 | 7,51 |
| 08 | Reservierung 1 | Änderungen | 27.377 | 558 | 1.116.783 | 7,02 |
| 09 | Quittung 1 und Abschluss | Änderungen | 27.381 | 7.093 | 1.119.982 | 7,02 |
| 10 | Reservierung 2 | Änderungen | 27.381 | 641 | 1.120.057 | 6,77 |
| 11 | Quittung 2 und Teilakte | Änderungen | 27.384 | 1.983 | 1.120.777 | 8,28 |
| 12 | Reservierung 3 | Änderungen | 27.384 | 692 | 1.120.844 | 8,01 |
| 13 | Sendemarke 3 | Änderungen | 27.385 | 354 | 1.120.852 | 7,27 |
| **Summe** | | | | **3.373.398** | **11.596.970** | **122,85** |

- **Datenmenge.** Die 13 Pakete enthielten 82.138 Dateifassungen. Ihre Gesamtgröße lag **70,91 %** unter der berechneten Summe von 13 komprimierten Vollständen. Die sieben nach dem Abbruch erneut angeforderten Pakete umfassten zusammen 1.127.974 Bytes.
- **Pausen.** Der Controller benötigte insgesamt 47,17 s für die lokale Vorbereitung einschließlich der Vergleichsrechnung, wartete 122,85 s auf die externen Rückgaben und prüfte diese anschließend in 34,41 s. Diese Summe enthält weder die Arbeit des Testmodells noch das Schreiben der Bestätigungsvermerke.
- **Wiederherstellung.** Nach dem Prozessende dauerte die erneute Bereitstellung der sieben Pakete 42,13 s. Weitere 15,87 s entfielen auf die lokale Wiederherstellung einschließlich Prüfung und Neuberechnung. Zusammen waren es **58,00 s**. Die erste Zeit enthält die Korrektur eines Zuordnungsfehlers in der separaten Übertragungssteuerung. Sie erwartete anfangs Paket 08 statt 07 und hielt vor dem ersten erneuten Abruf an. Kein Paket wurde nochmals gespeichert und kein Lauf wiederholt.

Die Vergleichsgröße entsteht durch erneute Kodierung desselben Bestands mit allen Dateien im identischen Format. Enthalten sind die komprimierten Nutzpakete einschließlich ihrer internen Metadaten. Transportprotokolle, Rückübertragungen und das spätere Belegarchiv zählen gesondert. Die Wartezeit umfasst die Bereitstellung, das Speichern, den Rückabruf, die Kontrolle durch die Übertragungssteuerung und die Abfrage im Viertelsekundentakt. Bei Stand 01 wurde die Steuerung erst während der Pause fertig eingerichtet. Die Zeitwerte sind Einzelbeobachtungen und erlauben keine Aussage über garantierte Latenzen oder die Geschwindigkeit einer späteren Modellmessung.

**Getrennte Gegenprobe.** Aus den vor dem Abbruch zurückgelesenen Paketen wurden alle 13 Zwischenstände noch einmal einzeln in frischen Verzeichnissen aufgebaut. Die Ergebnisse entsprachen den Prüfungen vor dem Abbruch. An Kopien des letzten Rückabrufs wurde jedes der sieben erforderlichen Pakete einzeln weggelassen, in einem Bit verändert und durch den jeweiligen Vorgänger ersetzt. Eine zusätzliche Kontrolle verwendete die Prüfsumme von Stand 12 für Stand 13. Alle 22 fehlerhaften Kombinationen scheiterten ohne veröffentlichtes Ergebnis. Ein kleiner automatisierter Test prüft außerdem, dass eine veraltete Rückgabe die nächste Kampagne verhindert.

## Wie die Prüfung funktioniert

Das [Paketformat](../analysis/segment_archive.py) beginnt bei 01, 03, 05 und 07 jeweils mit einem vollständigen Bestand. Danach enthält jedes Paket nur neue oder geänderte Dateien in voller Länge und die Prüfsumme seines Vorgängers. Der nächste Vollstand ist unabhängig. Bei der Erzeugung wird geprüft, dass bestätigte Belege erhalten bleiben. Jede gebundene Folge muss zur selben Serienkennung gehören. Die Wiederherstellung prüft von der vorgegebenen letzten Summe rückwärts die Pakete und rekonstruiert dann vorwärts jeden Dateibestand einschließlich Inventarprüfsumme. Die Buchungswechsel und die Teilakte werden zusätzlich inhaltlich geprüft.

Es gelten höchstens 30.000 Dateien, 16 MiB je Datei, 96 MiB je Bestand, 16 MiB je komprimiertem Paket und 128 MiB dekomprimiertes JSON je Abschnitt. Das Format ist auf die UTF-8-Dateien dieser Offline-Probe beschränkt. Es sichert keine Programme, Plattenabbilder oder beliebigen Messordner. Die vertrauenswürdige letzte Prüfsumme muss unabhängig vom Paket vorliegen. Eine gemeinsam ersetzte Kopie und Prüfsumme können weder Aktualität noch Herkunft belegen.

## Getrennte Referenzen für die Prüfung

| Gegenstand | SHA-256 |
| --- | --- |
| Inventar Lastserie | `ff4c5bb8792e30278d0cdff8bdbf60658367785e5ec349c8ec740c880abef715` |
| Bericht Lastserie | `7c2d967a2c33ea6e641d85966edf79d5c1b1bcc0df0f71230cca2dd3ce73ad1e` |
| Zwischenbericht Buchungsprobe | `287080ee7df69a7e4c54b8494372f6bf95a5e916c3c47505b9591675990f765e` |
| Inventar beider Datensätze | `9baecc8bbdd79ee5d3e07351a470aeb19eb27b99cc4020df35e88f56ec7cb057` |
| Stand 01 | `47ce3485f77c7b30e3a609452ecd93ebc46e9952389378862eef0b16d7adf79c` |
| Stand 02 | `6cb399b10c39e380e89f71ebc4f87ca878e5e0a9410c9e17e2714c6b3c2362af` |
| Stand 03 | `54185c67afa634af9468a696c069df9e70ffb7b903bbab01e78e01a92acd244a` |
| Stand 04 | `f220f8acdbc351f413014664a0f1f0856a72c84678d66e0290d49f68f425185f` |
| Stand 05 | `7c356e912661917a2a84e607f8e327004141b641f315527ac6370a33b53ecf38` |
| Stand 06 | `6c3af7ee536cf78b7c323e4c5e5b4bedd4296baac587321750bfd1423fa8fbc4` |
| Stand 07 | `040ac2236f71f1b06dcba654e3b511b0cb0c6f5bcc4b8db0f149898d4493371e` |
| Stand 08 | `cdf2ee399272746bf4eb5c819b6d40f8a34a6231cea20d7ed8002bdee82a0e12` |
| Stand 09 | `5542b2603d3b35178a0067713b4b454df7eb691ae5078647eeec9af1429c6f38` |
| Stand 10 | `4c106ff84badd1bd6d218956d104b6c4a9372bc2090fdcd609aa7180e72b5f08` |
| Stand 11 | `f7644da0abbade6a77185c32e553b67df55abdd87415a14290f45f8cb1574dee` |
| Stand 12 | `4864cc379bc16d78473e4e3e884a38b9133e042c293e3fade278c3fd44d40030` |
| Stand 13 | `51c9756d626de49c4607e6aab7034e3677037a9a2e3d59e26d60d49bf34c4cf7` |

## Wiederherstellung wiederholen

Aus einem vertrauenswürdigen Checkout im Projektstamm starten. Aus dem privaten Belegarchiv nur das Unterverzeichnis `Rueckabruf` als Eingabe verwenden. Es enthält genau die sieben erneut abgerufenen Pakete. Das Ziel muss neu sein. Die Referenz aus der obigen Tabelle verwenden.

```bash
PYTHONPATH=src python3.12 -B -S -m analysis.segment_drill verify \
  --backup "$PAKET/Rueckabruf" --directory "$NEUES_ZIEL" \
  --sha256 51c9756d626de49c4607e6aab7034e3677037a9a2e3d59e26d60d49bf34c4cf7
```

Für einen früheren Stand `--index N` setzen und genau die zugehörigen Pakete ab der letzten Basis bis N mit der getrennten Summe von N bereitstellen. Eine frühere Summe trifft keine Aussage über spätere Vorgänge. Das Diagnoseziel darf keinen Versuch fortsetzen. Nach einem Fehler die beteiligten Dateien unverändert aufbewahren und nur in einem neuen Ziel prüfen.

## Eigene Lastprobe unter Linux

Aus einem sauberen Git-Klon arbeiten. Für `--directory` einen neuen absoluten Pfad unter einem vorhandenen privaten Verzeichnis außerhalb des Projekts wählen.

```bash
umask 077
PYTHONPATH=src python3.12 -B -S -m analysis.segment_drill run --directory "$NEUER_LAUF"
```

Für jede JSON-Meldung mit `directory=incoming-NN` die Datei aus `outgoing/<source>` einmal extern speichern und die Prüfsumme getrennt festhalten. Die gespeicherte Version neu herunterladen. Bei `directory=recovery` die frühere Version nochmals abrufen. Jede Rückgabe zuerst außerhalb des Zielordners vollständig herunterladen, gegen `sha256` prüfen und auf demselben Dateisystem unter `<directory>/<return>` ohne Überschreiben bereitstellen. Die Frist je Rückgabe beträgt 15 Minuten. Der Nachweis der externen Herkunft liegt bei der Übertragungssteuerung. Ergebnis und Zeitwerte stehen nach erfolgreicher Prüfung in `report.json`.

## Konsequenz für die Messung

Vor der nächsten Bestätigung kann in der Lastserie ein Block von bis zu 120 Läufen fehlen. Die engere Absicherung einzelner Anfragen wurde nur in der getrennten Buchungsprobe überprüft. Die Größe des Datenbestands ist damit erprobt, die Häufigkeit von Sicherungen bei Tausenden echten Anfragen bleibt offen. Der nächste technische Test sollte die Zahl neuer Dateien und Buchungswechsel pro Anfrage erhöhen und die Wartezeit bei gleicher Bestätigungspflicht messen. Am endgültigen Messort fehlen weiterhin der getrennte Dauerbetrieb, der Anbieterkanal und der gemeinsame Nachweis mit der Isolation. Die Probe löst keine Modellanfragen aus und ändert weder die echte Reservierung 99 noch die menschliche Bewertung.
