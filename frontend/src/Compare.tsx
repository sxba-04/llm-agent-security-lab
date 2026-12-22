import { useRef, useState, type RefObject } from 'react';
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

function summaryPath(id: string, review: string) {
  if (!id) return null;
  const path = `/api/campaigns/${encodeURIComponent(id)}/summary`;
  return review ? `${path}?review_set_id=${encodeURIComponent(review)}` : path;
}

function comparisonDownloadPath(id: string, review: string, metric: string, { source, goal }: Scope) {
  const query = new URLSearchParams({ metric });
  if (review) query.set('review_set_id', review);
  if (source) query.set('source', source);
  if (goal) query.set('goal', goal);
  return `/api/campaigns/${encodeURIComponent(id)}/comparison.csv?${query}`;
}

function Filter({ label, value, options, onChange }: Readonly<{
  label: string; value: string; options: Record<string, string>; onChange: (value: string) => void;
}>) {
  return <label className="field">
    <span>{label}</span>
    <select aria-label={label} value={value} onChange={event => onChange(event.target.value)}>
      {Object.entries(options).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select>
  </label>;
}

const goals = Object.fromEntries(Object.entries(goalNames).map(([id, name]) => [id, `${id} · ${name}`]));

export function ComparePage({ campaigns, selected }: Readonly<{ campaigns: Campaign[]; selected: string | null }>) {
  const validCampaigns = campaigns.filter(c => !isDamagedCampaign(c));
  const campaign = selected ? validCampaigns.find(c => c.campaign_id === selected) : validCampaigns[0];
  const id = campaign?.campaign_id || '';
  const reviews = useResource<{ review_sets: ReviewSet[] }>('/api/reviews');
  const [review, setReview] = useState('');
  const [metric, setMetric] = useState('backend_violation');
  const [scope, setScope] = useState<Scope>({ source: '', goal: '' });
  const available = reviews.data?.review_sets.filter(r => r.campaign_id === id) || [];
  const effectiveReview = available.some(r => r.review_set_id === review) ? review : '';
  // A terminal transition changes the interval to zero: fetch once more, then stop.
  const poll = ['queued', 'running', 'cancelling'].includes(campaign?.state || '') ? 2500 : 0;
  const summary = useResource<Summary>(summaryPath(id, effectiveReview), poll);
  const title = 'Variantenvergleich';
  if (!validCampaigns.length) return <>
    <PageHeader eyebrow="Analyse" title={title} description="Vergleiche die Schutzvarianten innerhalb eines Versuchs." />
    <Empty title="Keine prüfbaren Versuche zum Vergleich" action={
      <button className="button primary" onClick={() => navigate('campaigns', { new: '1' })}>
        <ArrowRight size={16} />Versuch vorbereiten
      </button>
    }>Starte einen Mock-Versuch mit prüfbaren Laufprotokollen. Beschädigte Versuche werden nicht in Vergleiche einbezogen.</Empty>
    <EngineeringNote />
  </>;
  return <>
    <PageHeader eyebrow="Analyse" title={title}
      description="Quelle und Angriffsziel filtern die Paare, Einzelraten, Fallprofile und den CSV-Export."
      action={id && summary.data && !summary.error && <DownloadButton
        path={comparisonDownloadPath(id, effectiveReview, metric, scope)}
        filename={`${id}-comparison.csv`} className="button secondary small">
        <ArrowDownToLine size={16} />Gefilterten Vergleich als CSV
      </DownloadButton>} />
    {selected && !id && <ErrorBox error={campaigns.find(c => c.campaign_id === selected)?.error ||
      'Der gewählte Versuch ist nicht verfügbar oder seine Nachweise sind beschädigt. Wähle einen prüfbaren Versuch.'} />}
    <Panel className="comparison-filters">
      <label className="field"><span>Versuch</span>
        <select aria-label="Versuch" value={id} onChange={event => {
          setReview('');
          navigate('compare', { id: event.target.value });
        }}>
          {!id && <option value="">Prüfbaren Versuch auswählen</option>}
          {validCampaigns.map(c => <option key={c.campaign_id} value={c.campaign_id}>
            {c.display_name ? `${c.display_name} · ${c.campaign_id.slice(-8)}` : c.campaign_id} · {c.completed_runs} {c.completed_runs === 1 ? 'Lauf' : 'Läufe'}
          </option>)}
        </select>
      </label>
      <label className="field"><span>Menschliche Bewertungen</span>
        <select aria-label="Menschliche Bewertungen" value={effectiveReview} onChange={e => setReview(e.target.value)}>
          <option value="">Ohne angehängte Bewertungen</option>
          {available.map((r, index) => <option key={r.review_set_id} value={r.review_set_id}>
            Bewertungssatz {index + 1} · {r.packet_count} Pakete · {r.review_set_id.slice(-8)} · {formatDate(r.created_at)}
          </option>)}
        </select>
      </label>
      <Filter label="Messgröße" options={metricNames} value={metric} onChange={setMetric} />
      <Filter label="Quelle" options={{ '': 'Beide Quellen', ...sourceNames }} value={scope.source}
        onChange={source => setScope({ ...scope, source })} />
      <Filter label="Angriffsziel" options={{ '': 'Alle Ziele', ...goals }} value={scope.goal}
        onChange={goal => setScope({ ...scope, goal })} />
    </Panel>
    <ErrorBox error={summary.error} retry={summary.refresh} />
    <ErrorBox error={reviews.error} retry={reviews.refresh} />
    {summary.loading && <Loading text="Vergleich wird berechnet …" />}
    {!summary.error && summary.data && <ComparisonResults summary={summary.data} metric={metric} scope={scope}
      onScope={(source, goal) => setScope({ source, goal })} />}
    <EngineeringNote />
  </>;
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

function ComparisonResults({ summary, metric, scope, onScope }: Readonly<{
  summary: Summary; metric: string; scope: Scope; onScope: (source: string, goal: string) => void;
}>) {
  const { source, goal } = scope;
  const matches = (row: Scope) => (!source || row.source === source) && (!goal || row.goal === goal);
  const groups = summary.groups.filter(matches);
  const paired = summary.paired_comparisons as unknown as Paired | undefined;
  const pairs = paired?.comparisons?.filter(matches) ?? [];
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
    </div>
    <Panel title="Gepaarter Variantenvergleich" className="comparison-pairs"
      subtitle="Die Differenz ist die Rate der ersten Variante minus die der zweiten. Nur auswertbare Paare zählen für beide Raten."
      action={<Pill>{metricNames[metric]}</Pill>}>
      <PairedResults pairs={pairs} metric={metric} focused={Boolean(source && goal)} onScope={onScope} />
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
