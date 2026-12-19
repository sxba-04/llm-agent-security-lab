# Haupttestkatalog

Dieser Ordner enthält noch keine finalen Testfälle. Der derzeitige Katalog unter
`cases/dev/` dient ausschließlich der Entwicklung und Pilotierung.

Vor der Hauptmessung werden eigenständige Szenarien und Formulierungen erstellt,
fachlich geprüft und mit Modell, Filter, Policy, Bewertungsregeln und Quellcode
eingefroren. Die Planung umfasst 30 Fallpaare mit je zwei Quellfassungen,
vier Schutzvarianten und drei Wiederholungen. Daraus ergeben sich
30 × 2 × 4 × 3 = 720 Aufgabenläufe. Vor der Festschreibung wird die endgültige
Fallzahl begründet.

Finale Fälle dürfen nicht für Filterentwicklung verwendet oder nach beobachteten
Ergebnissen ausgetauscht werden. Eine spätere Änderung erzeugt eine getrennte
Versuchsserie. Ein leerer Testordner darf keine stillschweigende Wiederverwendung
der Entwicklungsfälle auslösen.

Der [Verteilungsentwurf](../../docs/catalog-reservations.md) reserviert 30 IDs
und ordnet sie den beiden geplanten Teilkampagnen zu.
