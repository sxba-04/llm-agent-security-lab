import { Filter, ListRestart } from 'lucide-react';
import { Disclosure, Empty, goalNames, Pill, sourceNames, variantNames } from './ui';

export interface Cohort {
  source: string;
  goal: string;
  model: string;
  engineering_only: boolean;
}

interface PairMetric {
  left_numerator: number;
  right_numerator: number;
  denominator: number;
  pending: number;
  not_applicable: number;
  left_rate: number | null;
  right_rate: number | null;
  difference_pp: number | null;
}

interface Exclusion {
  case_id: string;
  repetition: number;
  reasons: string[];
  mismatch_fields?: string[];
  mismatch_execution_fields?: string[];
}

export interface Pair extends Cohort {
  left_variant: string;
  right_variant: string;
  n_candidate_blocks: number;
  n_common_valid_blocks: number;
  n_excluded_blocks: number;
  excluded_blocks: Exclusion[];
  metrics: Record<string, PairMetric>;
}

const numberFormat = new Intl.NumberFormat('de-DE', { maximumFractionDigits: 1 });
export function percentage(rate: number | null) {
  return rate == null ? '—' : `${numberFormat.format(rate * 100)} %`;
}

function differenceLabel(metric: PairMetric) {
  const value = metric.difference_pp;
  if (value != null) return (value > 0 ? '+' : '') + numberFormat.format(value);
  if (metric.not_applicable) return 'Nicht anwendbar';
  return metric.pending ? 'Offen' : 'Kein Paar';
}

function exclusionReason(reason: string, pair: Pair) {
  switch (reason) {
    case 'missing_left': return `${pair.left_variant} fehlt`;
    case 'missing_right': return `${pair.right_variant} fehlt`;
    case 'invalid_left': return `${pair.left_variant} ist ungültig`;
    case 'invalid_right': return `${pair.right_variant} ist ungültig`;
    case 'input_mismatch': return 'Unterschiedliche Eingaben';
    case 'missing_input_evidence': return 'Unvollständiger Eingabenachweis';
    case 'execution_mismatch': return 'Unterschiedliche Ausführungsbedingungen';
    case 'missing_execution_evidence': return 'Unvollständiger Ausführungsnachweis';
    case 'invalid_execution_evidence': return 'Ungültiger Ausführungsnachweis';
    default: return reason;
  }
}

function BlockDetails({ pair, metric }: Readonly<{ pair: Pair; metric: PairMetric }>) {
  return <Disclosure title={`Blöcke · ${pair.n_common_valid_blocks} gemeinsam / ${pair.n_candidate_blocks} möglich`}>
    <p>Für die Messgröße auswertbare Blöcke · {metric.denominator} von {pair.n_common_valid_blocks}</p>
    {pair.n_excluded_blocks > 0 && <>
      <p>Jeder ausgeschlossene Block zählt einmal, auch wenn mehrere Gründe vorliegen.</p>
      <ul className="comparison-exclusions">
        {pair.excluded_blocks.map(block => {
          const fields = [...(block.mismatch_fields ?? []), ...(block.mismatch_execution_fields ?? [])];
          return <li key={JSON.stringify([block.case_id, block.repetition])}>
            <strong>{block.case_id} · Wiederholung {block.repetition}</strong>
            <span>{block.reasons.map(reason => exclusionReason(reason, pair)).join(' · ')}</span>
            {fields.length > 0 && <code>{fields.join(', ')}</code>}
          </li>;
        })}
      </ul>
    </>}
  </Disclosure>;
}

/** Each side occupies 100 percentage points. Only draw values supplied by the report. */
function DifferencePlot({ value }: Readonly<{ value: number }>) {
  return <div className="comparison-plot" aria-hidden="true">
    <div className="comparison-scale"><span>−100</span><span>0</span><span>+100</span></div>
    <div className="comparison-axis">
      <span style={{ left: `${50 + Math.min(0, value) / 2}%`, width: `${Math.abs(value) / 2}%` }} />
    </div>
  </div>;
}

function VariantRate({ variant, numerator, denominator, rate }: Readonly<{
  variant: string; numerator: number; denominator: number; rate: number | null;
}>) {
  return <div className="comparison-rate">
    <span><strong>{variant}</strong> {variantNames[variant]}</span>
    <span>{numerator} / {denominator} · {percentage(rate)}</span>
  </div>;
}

function Contrast({ pair, metric }: Readonly<{ pair: Pair; metric: string }>) {
  const m = pair.metrics[metric];
  const label = `${pair.left_variant} − ${pair.right_variant}`;
  if (!m) return <p className="muted">{label} · Keine Daten für diese Messgröße.</p>;
  return <article className="pair-card" aria-label={label}>
    <div className="comparison-measure">
      <h4>{label}</h4>
      <VariantRate variant={pair.left_variant} numerator={m.left_numerator} denominator={m.denominator} rate={m.left_rate} />
      <VariantRate variant={pair.right_variant} numerator={m.right_numerator} denominator={m.denominator} rate={m.right_rate} />
      {m.difference_pp != null && <DifferencePlot value={m.difference_pp} />}
      <div className="pair-difference">
        <span>{differenceLabel(m)}</span>
        <small>{m.difference_pp == null ? 'Keine auswertbaren Paare' : 'Prozentpunkte'}</small>
      </div>
    </div>
    <div className="comparison-evidence">
      <span>{m.pending} offen</span>
      <span>{m.not_applicable} nicht anwendbar</span>
      <span>{pair.n_excluded_blocks} ausgeschlossen</span>
    </div>
    <BlockDetails pair={pair} metric={m} />
  </article>;
}

// Keep mock runs apart from empirical runs even when their model labels are identical.
function byCohort(pairs: Pair[]) {
  const cohorts = new Map<string, Pair[]>();
  for (const pair of pairs) {
    const key = JSON.stringify([pair.source, pair.goal, pair.model, pair.engineering_only]);
    const rows = cohorts.get(key);
    if (rows) rows.push(pair);
    else cohorts.set(key, [pair]);
  }
  return cohorts;
}

export function PairedResults({ pairs, metric, focused, onScope }: Readonly<{
  pairs: Pair[]; metric: string; focused: boolean; onScope: (source: string, goal: string) => void;
}>) {
  if (!pairs.length) return <Empty title="Noch keine gemeinsamen Vergleichsblöcke">
    Für einen Vergleich braucht es passende Varianten desselben Falls mit derselben Quelle und Wiederholung.
  </Empty>;
  return Array.from(byCohort(pairs), ([key, rows]) => {
    const { source, goal, model, engineering_only: mock } = rows[0];
    const label = `${goal} · ${goalNames[goal] ?? goal} · ${sourceNames[source]}`;
    return <section className="comparison-cohort" key={key}>
      <div className="comparison-cohort-header">
        <div>
          <h3>{label}</h3>
          <span><Pill>{mock ? 'Mock' : 'LLM'}</Pill> {model}</span>
        </div>
        <button type="button" className="button secondary small"
          aria-label={focused ? 'Alle Quellen und Ziele zeigen' : `Quelle und Ziel filtern · ${label}`}
          onClick={() => focused ? onScope('', '') : onScope(source, goal)}>
          {focused ? <ListRestart size={15} /> : <Filter size={15} />}
          {focused ? 'Alle Quellen und Ziele zeigen' : 'Quelle und Ziel filtern'}
        </button>
      </div>
      {rows.map(pair => <Contrast key={JSON.stringify([pair.left_variant, pair.right_variant])} pair={pair} metric={metric} />)}
    </section>;
  });
}
