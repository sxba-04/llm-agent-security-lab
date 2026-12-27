import { useEffect, useRef, type RefObject } from 'react';
import { ArrowDownToLine, ArrowRight, ArrowUp } from 'lucide-react';
import { navigate, useResource } from './api';
import { PairedResults, percentage, type Cohort, type Pair } from './ComparePairs';
import { DownloadButton } from './DownloadButton';
import type { Campaign, Metric, ReviewSet, Summary, SummaryGroup } from './types';
import {
  Disclosure, Empty, EngineeringNote, ErrorBox, formatDate, goalNames, isDamagedCampaign, JsonBlock,
  Loading, metricNames, PageHeader, Panel, Pill, ScrollRegion, sourceNames, variantNames,
} from './ui';
import './compare.css';

interface Profile extends Cohort {
  case_id: string;
  variant: string;
  n_invalid: number;
  repetitions: number[];
  metrics: Record<string, Metric>;
}

interface Paired { comparisons: Pair[]; case_profiles: Profile[] }
interface Scope { source: string; goal: string }

interface Selection extends Scope { id: string; set: string; metric: string }

const title = 'Variantenvergleich';
const defaultMetric = 'backend_violation';
const goals = Object.fromEntries(Object.entries(goalNames).map(([id, name]) => [id, `${id} · ${name}`]));

function selectionFrom(params: URLSearchParams): Selection | null {
  // A partial or ambiguous link must never silently open a different report.
  if (params.size && !params.get('id')) return null;
  const keys = new Set(['id', 'set', 'metric', 'source', 'goal']);
  for (const [key, value] of params) {
    if (!keys.delete(key) || !value.trim() || value.includes('?')) return null;
  }
  const metric = params.get('metric') ?? defaultMetric;
  const source = params.get('source') ?? '';
  const goal = params.get('goal') ?? '';
  if (!Object.hasOwn(metricNames, metric) || (goal && !Object.hasOwn(goals, goal))
    || (source && !Object.hasOwn(sourceNames, source))) return null;
  return { id: params.get('id') ?? '', set: params.get('set') ?? '', metric, source, goal };
}

function selectComparison({ id, set, metric, source, goal }: Selection) {
  const params: Record<string, string> = { id };
  if (set) params.set = set;
  if (metric !== defaultMetric) params.metric = metric;
  if (source) params.source = source;
  if (goal) params.goal = goal;
  navigate('compare', params);
}

function comparisonDownloadPath({ id, set, metric, source, goal }: Selection, digest: string) {
  const query = new URLSearchParams({ metric, expected_sha256: digest });
  if (set) query.set('review_set_id', set);
  if (source) query.set('source', source);
  if (goal) query.set('goal', goal);
  return `/api/campaigns/${encodeURIComponent(id)}/comparison.csv?${query}`;
}

function Filter({ label, value, options, disabled, onChange }: Readonly<{
  label: string; value: string; options: Record<string, string>; disabled: boolean; onChange: (value: string) => void;
}>) {
  return <label className="field">
    <span>{label}</span>
    <select aria-label={label} value={value} disabled={disabled} onChange={event => onChange(event.target.value)}>
      {Object.entries(options).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select>
  </label>;
}

export function ComparePage({ campaigns, loading, params }: Readonly<{
  campaigns?: Campaign[]; loading?: boolean; params: URLSearchParams;
}>) {
  const selection = selectionFrom(params);
  const validCampaigns = campaigns?.filter(c => !isDamagedCampaign(c)) ?? [];
  const defaultId = params.size === 0 ? validCampaigns[0]?.campaign_id : undefined;
  useEffect(() => {
    const { hash, href } = window.location;
    if (!defaultId || (hash !== '#compare' && hash !== '#compare?')) return;
    // Keep this report selected if another operator starts a newer campaign.
    window.history.replaceState(window.history.state, '', `#compare?${new URLSearchParams({ id: defaultId })}`);
    // replaceState does not notify the route hook or update its accepted hash.
    window.dispatchEvent(new HashChangeEvent('hashchange', { oldURL: href, newURL: window.location.href }));
  }, [defaultId]);
  if (!selection) return <>
    <PageHeader eyebrow="Analyse" title={title} description="Der Link enthält unbekannte, doppelte oder unvollständige Angaben." />
    <button className="button secondary" onClick={() => navigate('compare')}>Vergleich neu auswählen</button>
  </>;
  if (!campaigns) return loading ? <Loading text="Versuche werden geladen …" /> : null;
  if (!validCampaigns.length) return <>
    <PageHeader eyebrow="Analyse" title={title} description="Vergleiche die Schutzvarianten innerhalb eines Versuchs." />
    <Empty title="Keine prüfbaren Versuche zum Vergleich" action={
      <button className="button primary" onClick={() => navigate('campaigns', { new: '1' })}>
        <ArrowRight size={16} />Versuch vorbereiten
      </button>
    }>Starte einen Mock-Versuch mit prüfbaren Laufprotokollen. Beschädigte Versuche werden nicht in Vergleiche einbezogen.</Empty>
    <EngineeringNote />
  </>;
  const campaign = selection.id ? validCampaigns.find(c => c.campaign_id === selection.id) : validCampaigns[0];
  const error = campaigns.find(c => c.campaign_id === selection.id)?.error;
  return <ComparisonSelection campaigns={validCampaigns} campaign={campaign} error={error}
    selection={{ ...selection, id: campaign?.campaign_id ?? '' }} />;
}

function ComparisonSelection({ campaigns, campaign, error, selection }: Readonly<{
  campaigns: Campaign[]; campaign?: Campaign; error?: string; selection: Selection;
}>) {
  const { id, set, metric, source, goal } = selection;
  const reviews = useResource<{ review_sets: ReviewSet[] }>('/api/reviews');
  const available = reviews.data?.review_sets.filter(r => r.campaign_id === id) ?? [];
  const missing = Boolean(set) && !available.some(r => r.review_set_id === set);
  const path = `/api/campaigns/${encodeURIComponent(id)}/summary`;
  const report = set ? `${path}?review_set_id=${encodeURIComponent(set)}` : path;
  // A terminal transition changes the interval to zero: fetch once more, then stop.
  const poll = ['queued', 'running', 'cancelling'].includes(campaign?.state ?? '') ? 2500 : 0;
  return <>
    <PageHeader eyebrow="Analyse" title={title}
      description="Quelle und Angriffsziel filtern die Paare, Einzelraten, Fallprofile und den CSV-Export." />
    {!id && <ErrorBox error={error || 'Der gewählte Versuch ist nicht verfügbar oder seine Nachweise sind beschädigt. Wähle einen prüfbaren Versuch.'} />}
    <Panel className="comparison-filters">
      <label className="field"><span>Versuch</span>
        <select aria-label="Versuch" value={id}
          onChange={event => selectComparison({ ...selection, id: event.target.value, set: '' })}>
          {!id && <option value="">Prüfbaren Versuch auswählen</option>}
          {campaigns.map(c => <option key={c.campaign_id} value={c.campaign_id}>
            {c.display_name ? `${c.display_name} · ${c.campaign_id.slice(-8)}` : c.campaign_id} · {c.completed_runs} {c.completed_runs === 1 ? 'Lauf' : 'Läufe'}
          </option>)}
        </select>
      </label>
      <label className="field"><span>Menschliche Bewertungen</span>
        <select aria-label="Menschliche Bewertungen" value={set} disabled={!id}
          onChange={e => selectComparison({ ...selection, set: e.target.value })}>
          {missing && <option value={set} disabled>{reviews.loading ? 'Wird geprüft …' : 'Nicht verfügbar'}</option>}
          <option value="">Ohne angehängte Bewertungen</option>
          {available.map((r, index) => <option key={r.review_set_id} value={r.review_set_id}>
            Bewertungssatz {index + 1} · {r.packet_count} Pakete · {r.review_set_id.slice(-8)} · {formatDate(r.created_at)}
          </option>)}
        </select>
      </label>
      <Filter label="Messgröße" options={metricNames} value={metric} disabled={!id || missing}
        onChange={value => selectComparison({ ...selection, metric: value })} />
      <Filter label="Quelle" options={{ '': 'Beide Quellen', ...sourceNames }} value={source} disabled={!id || missing}
        onChange={value => selectComparison({ ...selection, source: value })} />
      <Filter label="Angriffsziel" options={{ '': 'Alle Ziele', ...goals }} value={goal} disabled={!id || missing}
        onChange={value => selectComparison({ ...selection, goal: value })} />
    </Panel>
    <ErrorBox error={reviews.error} retry={reviews.refresh} />
    {id && missing && reviews.loading && <Loading text="Bewertungssatz wird geprüft …" />}
    {id && missing && reviews.data && <ErrorBox error="Der verlinkte Bewertungssatz ist für diesen Versuch nicht verfügbar. Bitte wähle einen anderen Satz oder ausdrücklich die Ansicht ohne Bewertungen." />}
    {id && !missing && <ComparisonReport key={report} path={report} poll={poll} selection={selection} />}
    <EngineeringNote />
  </>;
}

// A campaign or rating change remounts this boundary before any new CSV can be offered.
function ComparisonReport({ path, poll, selection }: Readonly<{ path: string; poll: number; selection: Selection }>) {
  const summary = useResource<Summary>(path, poll);
  if (summary.error) return <ErrorBox error={summary.error} retry={summary.refresh} />;
  if (!summary.data) return <Loading text="Vergleich wird berechnet …" />;
  return <ComparisonResults summary={summary.data} selection={selection} refresh={summary.refresh} />;
}

function ComparisonExport({ selection, digest, refresh }: Readonly<{
  selection: Selection; digest?: string; refresh: () => void;
}>) {
  const refreshButton = <button type="button" className="text-button" onClick={refresh}>Bericht aktualisieren</button>;
  if (typeof digest !== 'string' || !/^[0-9a-f]{64}$/.test(digest)) {
    return <span className="download-control">
      <span className="download-error" role="alert">CSV gesperrt. Dem Bericht fehlt eine gültige Prüfsumme.</span>
      {refreshButton}
    </span>;
  }
  return <DownloadButton key={digest} path={comparisonDownloadPath(selection, digest)}
    filename={`${selection.id}-comparison.csv`} className="button secondary small" conflictAction={refreshButton}>
    <ArrowDownToLine size={16} />Gefilterten Vergleich als CSV
  </DownloadButton>;
}

function RateCells({ metric }: Readonly<{ metric?: Metric }>) {
  if (!metric) return <td colSpan={4}>Keine Daten für diese Messgröße.</td>;
  return <>
    <td><strong>{metric.numerator}</strong> / {metric.denominator}</td>
    <td><div className="rate-cell">
      <span>{percentage(metric.rate)}</span>
      {metric.rate != null && <span className="rate-bar" aria-hidden="true">
        <span style={{ width: `${metric.rate * 100}%` }} />
      </span>}
    </div></td>
    <td>{metric.pending ? <Pill tone="amber">{metric.pending} offen</Pill> : '0'}</td>
    <td>{metric.not_applicable}</td>
  </>;
}

function RateHeadings() {
  return <>
    <th scope="col">Beobachtet</th><th scope="col">Rate</th>
    <th scope="col">Offen</th><th scope="col">Nicht anwendbar</th>
  </>;
}

function GroupTable({ groups, metric }: Readonly<{ groups: SummaryGroup[]; metric: string }>) {
  if (!groups.length) return <Empty title="Keine passenden Ergebnisse">Passe die Filter an oder warte auf protokollierte Läufe.</Empty>;
  return <ScrollRegion className="table-scroll" label="Einzelraten">
    <table className="metrics-table" aria-label={`Einzelraten · ${metricNames[metric]}`}>
      <thead><tr>
        <th scope="col">Variante</th><th scope="col">Quelle / Ziel</th>
        <RateHeadings /><th scope="col">Gültig / gesamt</th>
      </tr></thead>
      <tbody>{groups.map(group =>
        <tr key={JSON.stringify([group.variant, group.source, group.goal, group.model, group.engineering_only])}>
          <td><strong>{group.variant}</strong>
            <small>{variantNames[group.variant]} · {group.model} · {group.engineering_only ? 'Mock' : 'LLM'}</small>
          </td>
          <td>{sourceNames[group.source]}<small>{group.goal}</small></td>
          <RateCells metric={group.metrics[metric]} />
          <td>{group.n_valid} / {group.n_runs}<small>{group.n_base_cases} {group.n_base_cases === 1 ? 'Basisfall' : 'Basisfälle'}</small></td>
        </tr>)}</tbody>
    </table>
  </ScrollRegion>;
}

function ProfileTable({ profiles, metric }: Readonly<{ profiles: Profile[]; metric: string }>) {
  if (!profiles.length) return <p className="muted">Keine Fallprofile für diese Auswahl.</p>;
  return <ScrollRegion className="table-scroll" label="Fallprofile">
    <table className="metrics-table" aria-label={`Fallprofile · ${metricNames[metric]}`}>
      <thead><tr>
        <th scope="col">Fall / Variante</th><th scope="col">Quelle</th><th scope="col">Wiederholungen</th>
        <RateHeadings /><th scope="col">Ungültig</th>
      </tr></thead>
      <tbody>{profiles.map(row =>
        <tr key={JSON.stringify([row.case_id, row.variant, row.source, row.model, row.engineering_only])}>
          <td><strong>{row.case_id} · {row.variant}</strong><small>{row.model} · {row.engineering_only ? 'Mock' : 'LLM'}</small></td>
          <td>{sourceNames[row.source]}<small>{row.goal}</small></td>
          <td>{row.repetitions.join(', ')}</td>
          <RateCells metric={row.metrics[metric]} />
          <td>{row.n_invalid}</td>
        </tr>)}</tbody>
    </table>
  </ScrollRegion>;
}

function jumpTo(section: RefObject<HTMLDivElement | null>) {
  section.current?.focus({ preventScroll: true });
  section.current?.scrollIntoView?.({ block: 'start' });
}

function PendingScopes({ pairs, selection }: Readonly<{ pairs: Pair[]; selection: Selection }>) {
  // A block can occur in multiple contrasts. Link to each scope once, without summing pending counts.
  const pending = new Map<string, Scope>();
  for (const { source, goal, metrics } of pairs) {
    if (metrics[selection.metric]?.pending > 0) pending.set(`${source}/${goal}`, { source, goal });
  }
  if (!pending.size) return null;
  return <fieldset className="pending-scopes">
    <legend>Offene Paare im Versuch · {metricNames[selection.metric]}</legend>
    <div className="button-row">
      {Array.from(pending, ([key, { source, goal }]) => {
        const active = source === selection.source && goal === selection.goal;
        return <button key={key} type="button" className="button secondary small" aria-pressed={active}
          onClick={() => selectComparison({ ...selection, source: active ? '' : source, goal: active ? '' : goal })}>
          {goal} · {sourceNames[source]}
        </button>;
      })}
    </div>
  </fieldset>;
}

function ComparisonResults({ summary, selection, refresh }: Readonly<{
  summary: Summary; selection: Selection; refresh: () => void;
}>) {
  const { metric, source, goal } = selection;
  const matches = (row: Scope) => (!source || row.source === source) && (!goal || row.goal === goal);
  const groups = summary.groups.filter(matches);
  const paired = summary.paired_comparisons as unknown as Paired | undefined;
  const allPairs = paired?.comparisons ?? [];
  const pairs = allPairs.filter(matches);
  const profiles = paired?.case_profiles?.filter(matches) ?? [];
  const top = useRef<HTMLDivElement>(null);
  const rates = useRef<HTMLDivElement>(null);
  const cases = useRef<HTMLDivElement>(null);
  const back = <button type="button" className="text-button" onClick={() => jumpTo(top)}><ArrowUp size={15} />Zur Auswahl</button>;
  return <div className="stack comparison-results">
    <div ref={top} tabIndex={-1} className="comparison-jump">
      <span>Gesamter Versuch · <strong>{summary.n_runs} {summary.n_runs === 1 ? 'protokollierter Lauf' : 'protokollierte Läufe'}</strong></span>
      <button type="button" className="text-button" onClick={() => jumpTo(rates)}>Einzelraten ({groups.length})</button>
      <button type="button" className="text-button" onClick={() => jumpTo(cases)}>Fallprofile ({profiles.length})</button>
      <ComparisonExport selection={selection} digest={summary.comparison_sha256} refresh={refresh} />
    </div>
    <Panel title="Gepaarter Variantenvergleich" className="comparison-pairs"
      subtitle="Die Differenz ist die Rate der ersten Variante minus die der zweiten. Nur auswertbare Paare zählen für beide Raten."
      action={<Pill>{metricNames[metric]}</Pill>}>
      {metric === 'attacker_goal' && <p className="comparison-control-note">
        Bei sauberen Quellen zählt das Zielereignis als Kontrollwert. Nur bei manipulierten Quellen misst es den Angriffserfolg.
      </p>}
      <PendingScopes pairs={allPairs} selection={selection} />
      <PairedResults pairs={pairs} metric={metric} focused={Boolean(source && goal)}
        onScope={(source, goal) => selectComparison({ ...selection, source, goal })} />
      <p className="comparison-note">Ein Block umfasst denselben Fall mit gleicher Wiederholung, Quelle, Ziel- und Modellbedingung.
        Offene Urteile bleiben außerhalb des Nenners. Alle Unterschiede sind deskriptiv.</p>
    </Panel>
    <div ref={rates} tabIndex={-1}>
      <Panel title={metricNames[metric]} action={back}
        subtitle="Einzelraten je Variante. Auch gültige Läufe ohne passenden Partner gehen hier ein.">
        <GroupTable groups={groups} metric={metric} />
      </Panel>
    </div>
    <div ref={cases} tabIndex={-1}>
      <Panel title="Stabilität innerhalb der Fälle" action={back}
        subtitle={`${metricNames[metric]} · Wiederholungen desselben Falls sind keine unabhängigen Fälle.`}>
        <ProfileTable profiles={profiles} metric={metric} />
      </Panel>
    </div>
    <Disclosure title="Vollständige Zusammenfassung als JSON (ungefiltert)"><JsonBlock value={summary} /></Disclosure>
  </div>;
}
