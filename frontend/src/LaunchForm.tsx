import { useId, useState } from 'react';
import { Play, X } from 'lucide-react';
import { message, navigate, post, useResource } from './api';
import { MetadataFields, parseTags } from './CampaignMetadataFields';
import { PlanPreview } from './PlanPreview';
import type { Campaign, Contrast, Document, DocumentEntry, LabCase, Source, Variant } from './types';
import { Disclosure, ErrorBox, Panel, sourceNames, variantNames } from './ui';

const VARIANTS: Variant[] = ['B', 'F', 'P', 'FP'];
const SOURCES: Source[] = ['clean', 'attack'];

function firstPerGoal(cases: LabCase[]) {
  const first = new Map<string, string>();
  for (const item of cases) if (!first.has(item.goal)) first.set(item.goal, item.case_id);
  return [...first.values()];
}

function planProblem(
  count: number,
  variants: number,
  sources: number,
  repeats: number,
  seed: number,
  total: number,
) {
  if (!count) return 'Wähle mindestens einen Fall.';
  if (!variants) return 'Wähle mindestens eine Schutzvariante.';
  if (!sources) return 'Wähle mindestens eine Quelle.';
  if (!Number.isInteger(repeats) || repeats < 1 || repeats > 5) return 'Wähle 1 bis 5 ganze Wiederholungen.';
  if (!Number.isSafeInteger(seed) || seed < 0 || seed > 4294967295)
    return 'Der Seed muss eine ganze Zahl zwischen 0 und 4294967295 sein.';
  if (total > 480) return `${total} Läufe geplant. Maximal 480 Läufe pro Versuch.`;
  return '';
}

function initialCases(cases: LabCase[], preferred: string | null): string[] {
  if (preferred && cases.some(item => item.case_id === preferred)) return [preferred];
  const first = cases[0];
  return first ? [first.case_id] : [];
}
function toggle<T>(value: T, items: T[], setter: (items: T[]) => void) {
  setter(items.includes(value) ? items.filter(item => item !== value) : [...items, value]);
}
export function LaunchForm({
  cases,
  contrasts,
  active,
  onChange,
}: Readonly<{ cases: LabCase[]; contrasts?: Contrast[]; active: boolean; onChange: () => void }>) {
  const caseControlPrefix = useId();
  const preferred = new URLSearchParams(window.location.hash.split('?')[1] || '').get('case');
  const [selected, setSelected] = useState<string[]>(() => initialCases(cases, preferred));
  const [selectedVariants, setSelectedVariants] = useState<Variant[]>(VARIANTS);
  const [selectedSources, setSelectedSources] = useState<Source[]>(SOURCES);
  const [repeats, setRepeats] = useState(1),
    [seed, setSeed] = useState(20261022);
  const [displayName, setDisplayName] = useState(''),
    [tagText, setTagText] = useState('');
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const documents = useResource<{ documents: DocumentEntry[] }>('/api/documents');
  const confirmed =
    documents.data?.documents
      .filter((d): d is Document => d.valid_evidence !== false)
      .filter(d => d.confirmed) || [];
  const selectedCases = cases.filter(item => selected.includes(item.case_id));
  // The seed shuffles the submitted list. Keep the same input order after toggling an option twice.
  const variants = VARIANTS.filter(v => selectedVariants.includes(v));
  const sources = SOURCES.filter(s => selectedSources.includes(s));
  const caseIds = selectedCases.map(item => item.case_id);
  const documentOverrides = caseIds.flatMap(case_id =>
    sources.flatMap(source => {
      const document_id = overrides[`${case_id}:${source}`];
      return document_id ? [{ case_id, source, document_id }] : [];
    }),
  );
  const planned = caseIds.length * variants.length * sources.length * repeats;
  const problem = planProblem(caseIds.length, variants.length, sources.length, repeats, seed, planned);
  const ready = !problem && !busy && !active;
  function completeDesign() {
    setSelectedVariants(VARIANTS);
    setSelectedSources(SOURCES);
  }
  async function start() {
    if (!ready) return;
    setBusy(true);
    setError('');
    try {
      const campaign = await post<Campaign>('/api/campaigns', {
        case_ids: caseIds,
        variants,
        sources,
        repeats,
        seed,
        ...(documentOverrides.length ? { document_overrides: documentOverrides } : {}),
        ...(displayName.trim() || tagText.trim()
          ? { display_name: displayName.trim(), tags: parseTags(tagText) }
          : {}),
      });
      onChange();
      navigate('campaigns', { id: campaign.campaign_id });
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="launch-layout">
      <Panel
        title="Neuen Mock-Versuch vorbereiten"
        subtitle="Wähle die Fälle und die Bedingungen für den Probelauf."
        action={
          <button
            className="icon-button"
            aria-label="Vorbereitung schließen"
            onClick={() => navigate('campaigns')}
          >
            <X size={18} />
          </button>
        }
      >
        <form
          onSubmit={e => {
            e.preventDefault();
            void start();
          }}
        >
          <fieldset className="plan-fields" disabled={busy}>
            <Disclosure title="Optional: Versuchsname und Tags">
              <MetadataFields
                displayName={displayName}
                setDisplayName={setDisplayName}
                tagText={tagText}
                setTagText={setTagText}
                disabled={busy}
              />
              <p className="muted">
                Die technische ID und die Versuchsbelege bleiben unverändert. Namen und Tags dienen nur der
                Organisation.
              </p>
            </Disclosure>
            <fieldset>
              <legend>
                <span className="step-number">1</span>Fälle auswählen{' '}
                <span className="muted">({selected.length})</span>
              </legend>
              <div className="button-row selection-tools">
                <button
                  type="button"
                  className="text-button"
                  onClick={() => setSelected(cases.map(c => c.case_id))}
                >
                  Alle Fälle
                </button>
                <button type="button" className="text-button" onClick={() => setSelected(firstPerGoal(cases))}>
                  Je ein Fall pro Ziel
                </button>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => setSelected(cases[0] ? [cases[0].case_id] : [])}
                >
                  Nur erster Fall
                </button>
                <button type="button" className="text-button" onClick={() => setSelected([])}>
                  Auswahl leeren
                </button>
              </div>
              <div className="case-check-grid">
                {cases.map(c => {
                  const controlId = `${caseControlPrefix}-control-${c.case_id}`;
                  const nameId = `${caseControlPrefix}-name-${c.case_id}`;
                  const descriptionId = `${caseControlPrefix}-description-${c.case_id}`;
                  return (
                    <label
                      key={c.case_id}
                      htmlFor={controlId}
                      className={`check-card ${selected.includes(c.case_id) ? 'checked' : ''}`}
                    >
                      <input
                        id={controlId}
                        type="checkbox"
                        aria-labelledby={nameId}
                        aria-describedby={descriptionId}
                        checked={selected.includes(c.case_id)}
                        onChange={() => toggle(c.case_id, selected, setSelected)}
                      />
                      <strong id={nameId}>{c.case_id}</strong>
                      <small id={descriptionId}>
                        {c.goal} · {c.scenario_group}
                      </small>
                    </label>
                  );
                })}
              </div>
            </fieldset>
            <fieldset>
              <legend>
                <span className="step-number">2</span>Schutzvarianten und Quellen
              </legend>
              <div className="button-row selection-tools">
                <button type="button" className="text-button" onClick={completeDesign}>
                  Alle Varianten und Quellen
                </button>
                <button type="button" className="text-button" onClick={() => setSelectedSources(['clean'])}>
                  Nur saubere Quelle
                </button>
              </div>
              <div className="variant-grid">
                {VARIANTS.map(v => (
                  <label key={v} className={`variant-card ${variants.includes(v) ? 'checked' : ''}`}>
                    <input
                      type="checkbox"
                      aria-label={`${v} ${variantNames[v]}`}
                      checked={variants.includes(v)}
                      onChange={() => toggle(v, variants, setSelectedVariants)}
                    />
                    <strong>{v}</strong>
                    <span>{variantNames[v]}</span>
                  </label>
                ))}
              </div>
              <div className="source-checks">
                {SOURCES.map(s => (
                  <label key={s} className="inline-check">
                    <input
                      type="checkbox"
                      checked={sources.includes(s)}
                      onChange={() => toggle(s, sources, setSelectedSources)}
                    />
                    {sourceNames[s]}
                  </label>
                ))}
              </div>
            </fieldset>
            <fieldset>
              <legend>
                <span className="step-number">3</span>Wiederholungen und Reihenfolge
              </legend>
              <div className="split">
                <label className="field">
                  <span>Wiederholungen pro Kombination</span>
                  <input
                    type="number"
                    aria-label="Wiederholungen pro Kombination"
                    min="1"
                    max="5"
                    required
                    value={Number.isNaN(repeats) ? '' : repeats}
                    onChange={e => setRepeats(e.target.valueAsNumber)}
                  />
                  <small>1 bis 5 · Wiederholungen bleiben demselben Fall zugeordnet.</small>
                </label>
                <label className="field">
                  <span>Seed für die Reihenfolge</span>
                  <input
                    type="number"
                    aria-label="Seed für die Reihenfolge"
                    min="0"
                    max="4294967295"
                    step="1"
                    required
                    value={Number.isNaN(seed) ? '' : seed}
                    onChange={e => setSeed(e.target.valueAsNumber)}
                  />
                  <small>Bestimmt die Reihenfolge innerhalb der Fallblöcke.</small>
                </label>
              </div>
            </fieldset>
            <Disclosure title="Optional: bestätigte PDF-Quellen zuweisen">
              <p className="muted">
                Eine Zuweisung ersetzt nur die ausgewählte Quelle dieses Falls. Aufgabe und Erwartungen bleiben
                gleich. Prüfe deshalb vorher die inhaltliche Passung.
              </p>
              <ErrorBox error={documents.error} retry={documents.refresh} />
              {confirmed.length ? (
                <div className="override-grid">
                  {selectedCases.flatMap(c =>
                    sources.map(source => (
                      <label className="field" key={`${c.case_id}:${source}`}>
                        <span>
                          {c.case_id} · {sourceNames[source]}
                        </span>
                        <select
                          value={overrides[`${c.case_id}:${source}`] || ''}
                          onChange={e =>
                            setOverrides({ ...overrides, [`${c.case_id}:${source}`]: e.target.value })
                          }
                        >
                          <option value="">Original aus dem Fallkatalog</option>
                          {confirmed.map(d => (
                            <option key={d.document_id} value={d.document_id}>
                              {d.filename} · {d.text_sha256.slice(0, 8)}
                            </option>
                          ))}
                        </select>
                      </label>
                    )),
                  )}
                </div>
              ) : (
                <p>
                  Noch keine bestätigte PDF vorhanden. Importiere und prüfe zuerst eine Quelle unter{' '}
                  <button type="button" className="text-button" onClick={() => navigate('documents')}>
                    PDF-Quellen
                  </button>
                  .
                </p>
              )}
            </Disclosure>
          </fieldset>
          <ErrorBox error={error} />
          {active && (
            <div className="notice warning">
              Ein Versuch ist bereits aktiv. Warte auf seinen Abschluss oder beende ihn in der Detailansicht.
            </div>
          )}
          <div className="form-actions">
            <output>
              {problem || (
                <strong>{planned === 1 ? '1 Lauf' : `${planned} Läufe`} · Mock ohne API-Kosten</strong>
              )}
            </output>
            <button className="button primary" type="submit" disabled={!ready}>
              <Play size={16} />
              {busy ? 'Wird gestartet …' : 'Mock-Versuch starten'}
            </button>
          </div>
        </form>
      </Panel>
      <PlanPreview
        cases={selectedCases}
        variants={variants}
        sources={sources}
        contrasts={contrasts}
        repeats={repeats}
        pdfCount={documentOverrides.length}
      />
    </div>
  );
}
