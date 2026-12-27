# Ausführungsumgebung und Ausfallprobe

Für die Studienarbeit wählen wir eine **private Debian-13-VM auf einem dauerhaft verfügbaren Linux-Rechner des Teams**. QEMU startet ein festes Systemabbild. Eine eigene ext4-Datenplatte hält den Zustand unabhängig vom Gaststart. Jede Probe bekommt eine frische Platte. Das Original eines abgebrochenen Laufs bleibt gesperrt. Die öffentliche Render-Werkbank bleibt beim bisherigen Betrieb.

Für die synthetischen Belege ist der private Projektordner „Studienarbeit“ in der ChatGPT-Dateibibliothek der zweite Speicherort. Vor der Bestätigung der letzten Sicherung muss eine neu abgerufene Kopie vollständig wiederherstellbar sein. Die Referenzsumme wird außerhalb dieser Datei aufbewahrt. Der Testordner des Entwicklungsrechners ist entbehrlich. Der dauerhafte Rechner muss dem Team auch nach Ende einer Sitzung zur Verfügung stehen.

Die spätere [laufende Sicherung mit vollständigen Laufakten](live-recovery.md) erweitert den Gast um zwei zusätzliche Startmodi. Das folgende Beispiel und seine Prüfsummen gehören zur ursprünglichen Buchungsprobe. Ein neu gebautes Abbild erhält eine eigene Prüfsumme.

## Was die Probe prüft

1. **Start und Isolation.** Der Gast erhält nur die neue Testplatte, eine serielle Verbindung zum Prüfprogramm und die Loopback-Schnittstelle. Weder Netzwerkadapter noch freigegebene Hostverzeichnisse oder Zugangsdaten werden eingebunden. Der Gast prüft die Gerätezuordnung von `/dev/vda`, ext4, die Mountoptionen und UID 1000. Ein eigener Referenzprozess durchläuft die [14 Isolationsprüfungen](study-preflight.md). Ein separater lokaler Socket-Test prüft seccomp. Übersprungene Prüfungen brechen die Probe ab.
2. **Kontrollfälle.** Im Gast läuft die [Prozessprobe](study-preflight.md#abbruchprobe-mit-synthetischen-antworten) mit fünf Unterbrechungen. Jeder Zustand muss sich wiederherstellen lassen. In Original und Kopie muss der erneute Start jeweils scheitern.
3. **Laufende Serie.** Der Gast verwendet den vorhandenen Adapter mit synthetischem Transport. Der Host prüft und synchronisiert jeden der sieben aufeinanderfolgenden Dateistände vor der Empfangsbestätigung. Vor der letzten Bestätigung schreibt er beide Proben in eine eigene JSON-Datei. Mit `--wait-for-copy` wartet er zusätzlich auf die separat abgerufene Datei. Sie muss die gleiche Prüfsumme und beide inhaltlichen Prüfungen bestehen.
4. **Systemausfall.** Der dritte synthetische Abrechnungsvorgang schreibt unter Sperre nur den Anfang der neuen Datei bis zum dritten Feld `"state": "settled"`. Die Probe synchronisiert diese Bytes und den Verzeichniseintrag. Vor dem atomaren Ersetzen der Buchungsdatei wartet der Gast. Erst nach Prüfung des Fragments beendet der Host den gesamten eigenen QEMU-Prozess mit SIGKILL. Die Buchungsroutine im Gast kann keine Aufräumaktion mehr ausführen.
5. **Kaltstart.** Der Host prüft eine vollständige Plattenkopie gegen die Originalsumme. Nur diese Kopie startet in einem zweiten Gast mit neuer Boot-ID und identischem Kernel. Das Gastprogramm liest sie über einen schreibgeschützten Mount. Damit darf selbst eine Journalwiederherstellung durch ext4 beim Mounten nur die Kopie ändern. Die Probe vergleicht Buchungsdatei, Belege, Sperre und Fragment und prüft erneut die unveränderte Originalsumme.
6. **Getrennte Wiederherstellung.** Aus der JSON-Datei werden die abgeschlossenen Zustände in einen neuen Ordner geschrieben. Das Fragment bleibt separat im Ausfallabbild. Weder die dritte Abrechnung noch eine erneute Anfrage ist zulässig. Der offene Betrag muss auch den Start eines anderen Studienplans sperren.

Der Host vertraut dem geprüften Gastabbild, dem eigenen Betriebssystem sowie den installierten Werkzeugen. Ein Hash bindet Dateien an die separat bezogene Referenz. Er authentifiziert keinen unbekannten Herausgeber. Eine zweite lokale Datei allein belegt keine externe Speicherung. Der Nachweis erfordert einen tatsächlichen Upload und Rückabruf.

## Durchführung unter Linux

Vorausgesetzt sind ein vertrauenswürdiger Checkout mit Linux-Zeilenenden, Python ab 3.12, QEMU für x86-64 und `mke2fs` aus e2fsprogs im Suchpfad. Die Referenz nutzte Python 3.12.16, QEMU 10.0.13 mit TCG, zwei virtuellen CPUs und 512 MiB RAM sowie e2fsprogs 1.47.2. Ein unprivilegiertes Konto verwenden. Im Projektstamm arbeiten. Für den Gast ausschließlich ein geprüftes Abbild aus dem privaten Paket oder einem eigenen Bau verwenden. Niemals einen fremden Kernel oder ein fremdes Startabbild ausführen.

Im folgenden Beispiel liegt das geprüfte Verzeichnis `image` im privaten Ordner `$HOME/studienprobe`. Dort muss genügend freier Platz für zwei Platten von je 96 MiB und die Nachweise vorhanden sein. Das Skript verarbeitet keine vorhandenen Laufplatten.

```bash
umask 077
export PYTHONPATH=src
basis="$HOME/studienprobe"
lauf="$(mktemp -d "$basis/probe.XXXXXXXX")"
printf '%s\n' "$lauf"
python3 -B -S -m analysis.vm_drill run \
  --image "$basis/image" \
  --image-sha256 672b9838f34ab5186357676224a2c225e1b8eb6760536631e6e5264013dcb92b \
  --directory "$lauf/versuch" --backup "$lauf/sicherung.json" \
  --wait-for-copy "$lauf/rueckabruf.json"
```

Sobald `backup_sha256` erscheint, diese Summe getrennt sichern. Die Datei `sicherung.json` privat außerhalb des Rechners speichern. Von dort unter einem temporären Namen im selben Zielverzeichnis herunterladen. Die Summe prüfen und die vollständige Datei erst danach atomar in `rueckabruf.json` umbenennen. Bei einem Fehler bleiben die vorhandenen Dateien zur Diagnose erhalten. Ein neuer Versuch benötigt einen neuen Ordner. Das Prüfprogramm wartet höchstens 15 Minuten auf den Rückabruf. Ohne `--wait-for-copy` erfolgt nur eine lokale Funktionsprobe.

Das Ergebnis steht in `versuch/report.json`. Nur ein erfolgreicher Programmabschluss mit vollständigem Bericht, neuer Boot-ID, passendem Fragment und unveränderter Originalplatte zählt. `second_copy_checked` bezeichnet ausschließlich den zweiten Dateipfad. Die Ausgabe des unveränderten Prüflaufs zusammen mit Bild, Originalplatte und beiden Prüfsummen privat aufbewahren. Die Inspektionskopie ist entbehrlich.

### Nur aus der Sicherung wiederherstellen

Für diese Prüfung genügen Python, der passende Checkout, die JSON-Datei und die unabhängig protokollierte SHA-256-Summe. Das Ziel muss neu sein. Die Prüfung startet weder QEMU noch einen Aufgabenprozess.

```bash
export PYTHONPATH=src
python3 -B -S -m analysis.vm_drill verify \
  --backup "$lauf/rueckabruf.json" --sha256 "$referenz" \
  --directory "$lauf/gegenprobe"
```

Vorher `referenz` auf die separat aufbewahrte Summe setzen. Bei einer Abweichung die Originale unangetastet lassen und die Herkunft der Referenz klären.

### Abbild neu bauen

Der Bau benötigt zusätzlich Bash, curl, dpkg-deb und GNU cpio. Nur aus einem geprüften Checkout bauen. Die [Paketliste](../configs/vm-debian13.sha256) bindet 26 amd64-Pakete an ihre SHA-256-Summen. Sie wurden gegen den Paketindex des signierten Debian-13.8-Archivs vom 21. November 2026 geprüft. Die SHA-256-Summe des komprimierten Indexes `main/binary-amd64/Packages.xz` war `be3d7d96a040eda0505c1808cccc67f183bbc05dff0842c50f88e6c396557412`. Fehlt eine Version auf dem Spiegel, den gleichen Stand aus einem geprüften Archiv beziehen. Keine Prüfsumme zur Umgehung eines Fehlers ersetzen.

```bash
set -eu
umask 077
export PYTHONPATH=src
bau="$(mktemp -d)"
mkdir "$bau/debs"
while read -r summe paket; do
  ziel="$bau/debs/${paket##*/}"
  curl --fail --silent --show-error --proto '=https' \
    "https://deb.debian.org/debian/$paket" --output "$ziel"
  printf '%s  %s\n' "$summe" "$ziel" | sha256sum --check -
done < configs/vm-debian13.sha256
python3 -B -S -m analysis.vm_image --packages "$bau/debs" --image "$bau/image"
```

Der lokale Bau prüft die Paketbytes erneut vor dem Entpacken. Er übernimmt nur die festgelegten Labordateien und standardisiert Dateirechte, Besitzer und Zeitstempel im Startarchiv. Der erste Aufbau direkt auf dem anfänglichen Root-Dateisystem scheiterte bei `pivot_root`. Der Start wechselt daher vor der Isolation auf ein eigenes temporäres Dateisystem. Alle Schutzprüfungen bleiben aktiv. Bei einer anderen Abbildsumme zuerst Werkzeugstand und Quellen abgleichen und die neue Referenz eigenständig prüfen.

## Grenzen für die spätere Messung

Die Probe ist ein kontrollierter Ausfall des gesamten Gastbetriebssystems an **einer** festgelegten Schreibstelle. Der physische Host, sein Speicher und der Sicherungsdienst blieben verfügbar. Ausfälle vor der Sicherungsbestätigung, ein Stromverlust des Hosts oder Schäden an dessen Speichermedium sind damit nicht abgedeckt. Die Simulation läuft im Gast getrennt vom Referenzprozess der Isolationsprüfung. Der Gast besitzt keinen Zugang zum Anbieter.

Vor einer Messung auf dem konkret vorgesehenen Dauerrechner die Probe einschließlich Rückabruf erneut ausführen und die dauerhafte Aufbewahrung nach einer Unterbrechung des Hosts nachweisen. Den isolierten Sender mit seiner tatsächlichen Verbindung, die vollständige Sicherung der Laufdaten und die Wiederherstellung aus dem getrennten Speicher am Messort prüfen. Für den Anbieterzugang und echte Daten gelten die [bestehenden Grenzen](freigaben.md). Der Offline-Test erteilt keine Messfreigabe.

## Referenzlauf am 27. Dezember 2026

Zwei Builds mit `umask 077` und `022` lieferten dieselben Bytes. Der Gast nutzte Kernel `6.12.117+deb13-cloud-amd64`, bubblewrap 0.12.0 und util-linux 2.41.5. Er bestand alle 14 Prüfungen des Referenzprozesses und den lokalen seccomp-Test. Die separat gespeicherte und zurückgeholte JSON-Datei umfasste 36.119 Bytes. Der Abbruch erfolgte nach 1.377 von 1.830 vorgesehenen Bytes der dritten Abrechnung. Der zweite Systemstart hatte eine andere Boot-ID. Die sieben regulären Dateien, alle fünf Kontrollarchive mit Index, die Sperre und das Fragment stimmten mit den Referenzen überein.

| Bezug | SHA-256 |
| --- | --- |
| Abbildmanifest `image.json` | `672b9838f34ab5186357676224a2c225e1b8eb6760536631e6e5264013dcb92b` |
| Externe Sicherung `Studienarbeit_VM_Sicherung_2026-12-27.json` | `76f9d733fc0ee0e830c8ba16b1186b0e43f35ad245dabbeb7b25cf41ef2937dc` |
| Testplatte vor und nach Inspektion der Kopie | `823dd344bcfc60ac36cb7f41fa50403f6e4542b97162c2e2684c1f743952ec78` |

Die Wiederherstellung ergab drei simulierte Sendungen, zwei Quittungen und eine weiterhin offene Reservierung. Die beiden abgerechneten Beträge und die Reservierung ergaben 0,004598 Test-EUR. Ein anderer Plan konnte die Sperre ebenfalls nicht umgehen. Die Dateien eines neuen Laufs haben eigene Kennungen und andere Prüfsummen.

Am Linux-Host bestanden zwei separate Isolationsproben jeweils alle 14 Prüfungen. Beim Sendertest blieben neue Sockets und Verbindungsversuche gesperrt. Die bestehende TLS-Verbindung lieferte auf beide HEAD-Anfragen an die Wurzel des Anbieterhosts HTTP 421. Das Ergebnis belegt die getestete Sperre. Eine erfolgreiche Modellanfrage war weder Gegenstand noch Ergebnis des Tests.
