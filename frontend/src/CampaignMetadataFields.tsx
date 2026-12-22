export function parseTags(text: string) {
  return text
    .split(',')
    .map(value => value.trim())
    .filter(Boolean);
}
export function MetadataFields({
  displayName,
  setDisplayName,
  tagText,
  setTagText,
  disabled,
}: Readonly<{
  displayName: string;
  setDisplayName: (value: string) => void;
  tagText: string;
  setTagText: (value: string) => void;
  disabled: boolean;
}>) {
  return (
    <div className="split">
      <label className="field">
        <span>Versuchsname (optional)</span>
        <input
          value={displayName}
          onChange={event => setDisplayName(event.target.value)}
          maxLength={120}
          disabled={disabled}
          placeholder="Zum Beispiel: PDF-Abnahme November"
        />
      </label>
      <label className="field">
        <span>Tags (durch Komma getrennt)</span>
        <input
          aria-label="Tags (durch Komma getrennt)"
          value={tagText}
          onChange={event => setTagText(event.target.value)}
          maxLength={500}
          disabled={disabled}
          placeholder="Abnahme, PDF, Kontrolllauf"
        />
        <small>Bis zu zwölf Tags mit jeweils höchstens 40 Zeichen.</small>
      </label>
    </div>
  );
}
