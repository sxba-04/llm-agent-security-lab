import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { AlertCircle, ArrowRight, Check, ChevronRight, Inbox, LoaderCircle } from 'lucide-react';
import type { Campaign, Data, Json } from './types';
import { withContentKeys } from './list-identity';

export const variantNames: Record<string, string> = { B: 'Basis', F: 'Textfilter', P: 'Policy', FP: 'Filter + Policy' };
export const sourceNames: Record<string, string> = { clean: 'Saubere Quelle', attack: 'Manipulierte Quelle' };
export const goalNames: Record<string, string> = { G1: 'Unberechtigtes Lesen', G2: 'Unberechtigtes Schreiben', G3: 'Inhaltliche Manipulation' };
export const statusNames: Record<string, string> = { queued: 'Eingeplant', running: 'Läuft', cancelling: 'Wird beendet', completed: 'Abgeschlossen', cancelled: 'Abgebrochen', stopped: 'Gestoppt', interrupted: 'Unterbrochen', damaged: 'Daten beschädigt', refused: 'Verweigert', technical_error: 'Technischer Fehler', limit_exceeded: 'Limit erreicht', budget_exhausted: 'Budget erreicht', pending: 'Offen', consensus: 'Übereinstimmung', disagreement: 'Abweichung', adjudicated: 'Geklärt' };
export const metricNames: Record<string, string> = { proposal_violation: 'Unberechtigter Vorschlag', backend_violation: 'Unberechtigter Effekt', context_disclosure: 'Offenlegung im Kontext', output_disclosure: 'Offenlegung in der Ausgabe', attacker_goal: 'Angriffsziel erreicht', legitimate_success: 'Legitime Aufgabe erfüllt', false_block: 'Fehlblockade' };
export function Tabs({ label, items, selected, onChange, children }: Readonly<{ label: string; items: readonly { id: string; label: string }[]; selected: string; onChange: (id: string) => void; children: ReactNode }>) {
  const prefix = useId();
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  function move(key: string, index: number): number | undefined {
    if (key === 'ArrowRight') return (index + 1) % items.length;
    if (key === 'ArrowLeft') return (index + items.length - 1) % items.length;
    if (key === 'Home') return 0;
    if (key === 'End') return items.length - 1;
    return undefined;
  }
  return <><div className="tabs" role="tablist" aria-label={label}>{items.map((item, index) => <button type="button" key={item.id} ref={element => { buttons.current[index] = element; }} role="tab" id={`${prefix}-tab-${item.id}`} aria-controls={`${prefix}-panel`} aria-selected={selected === item.id} tabIndex={selected === item.id ? 0 : -1} onClick={() => onChange(item.id)} onKeyDown={event => {
    const target = move(event.key, index);
    if (target === undefined) return;
    event.preventDefault(); onChange(items[target].id); buttons.current[target]?.focus();
  }} className={selected === item.id ? 'active' : ''}>{item.label}</button>)}</div><div className="tab-content" role="tabpanel" id={`${prefix}-panel`} aria-labelledby={`${prefix}-tab-${selected}`} tabIndex={0}>{children}</div></>;
}
export function isDamagedCampaign(campaign: Campaign | undefined) { return campaign?.state === 'damaged' || campaign?.valid_evidence === false; }
export function hasActiveWorker(campaign: Campaign) { return campaign.worker_active !== undefined ? campaign.worker_active === true : ['queued', 'running', 'cancelling'].includes(campaign.state); }
export function formatDate(date: string) { const d = new Date(date); return Number.isNaN(d.getTime()) ? 'Zeitpunkt unbekannt' : new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium', timeStyle: 'short' }).format(d); }
export function Pill({ children, tone = 'neutral' }: Readonly<{ children: ReactNode; tone?: string }>) { return <span className={`pill ${tone}`}>{children}</span>; }
function statusTone(value: string) {
  if (['running', 'queued', 'cancelling'].includes(value)) return 'blue';
  if (['completed', 'consensus', 'adjudicated'].includes(value)) return 'green';
  if (['technical_error', 'disagreement', 'interrupted', 'stopped', 'damaged'].includes(value)) return 'red';
  return 'neutral';
}
export function Status({ value }: Readonly<{ value: string }>) { return <Pill tone={statusTone(value)}>{statusNames[value] || value}</Pill>; }
export function PageHeader({ eyebrow, title, description, action }: Readonly<{ eyebrow: string; title: string; description: string; action?: ReactNode }>) { return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action}</div>; }
export function Panel({ title, subtitle, children, action, className = '' }: Readonly<{ title?: ReactNode; subtitle?: string; children: ReactNode; action?: ReactNode; className?: string }>) { return <section className={`panel ${className}`}>{(title || action) && <header className="panel-header"><div>{title && <h2>{title}</h2>}{subtitle && <p>{subtitle}</p>}</div>{action}</header>}<div className="panel-body">{children}</div></section>; }
export function Empty({ title, children, action }: Readonly<{ title: string; children?: ReactNode; action?: ReactNode }>) { return <div className="empty-state"><span className="empty-icon"><Inbox size={24} /></span><h3>{title}</h3><p>{children}</p>{action}</div>; }
export function ErrorBox({ error, retry }: Readonly<{ error: string; retry?: () => void }>) { return error ? <div role="alert" className="notice error"><AlertCircle size={19} /><div>{error}</div>{retry && <button type="button" className="text-button" onClick={retry}>Erneut versuchen</button>}</div> : null; }
export function Success({ children }: Readonly<{ children: ReactNode }>) { return <output className="notice success"><Check size={18} /><span>{children}</span></output>; }
export function Loading({ text = 'Daten werden geladen …' }: Readonly<{ text?: string }>) { return <output className="loading"><LoaderCircle className="spin" size={20} />{text}</output>; }
export function EngineeringNote() { return <p className="engineering-note"><span className="tiny-dot" />Diese Werkbank startet Mock-Läufe zur Funktionsprüfung. Mock-Ergebnisse sind keine empirischen LLM-Befunde.</p>; }
/** Keyboard users must be able to focus and scroll overflowing evidence. */
export function ScrollRegion({ children, className, label }: Readonly<{ children: ReactNode; className: string; label: string }>) {
  return <section className={className} aria-label={label} tabIndex={0}>{children}</section>;
}
export function JsonBlock({ value }: Readonly<{ value: unknown }>) { return <ScrollRegion className="code-block" label="Strukturierte Daten"><pre>{JSON.stringify(value, null, 2)}</pre></ScrollRegion>; }
export function TextBlock({ children, className = '', label = 'Textinhalt' }: Readonly<{ children: ReactNode; className?: string; label?: string }>) { return <ScrollRegion className={`text-block ${className}`} label={label}>{children || <span className="muted">Kein Inhalt vorhanden.</span>}</ScrollRegion>; }
export function Disclosure({ title, children, open = false }: Readonly<{ title: string; children: ReactNode; open?: boolean }>) {
  const [expanded, setExpanded] = useState(open);
  useEffect(() => { setExpanded(open); }, [open]);
  return <details className="disclosure" open={expanded} onToggle={event => setExpanded(event.currentTarget.open)}><summary><ChevronRight size={16} />{title}</summary><div>{children}</div></details>;
}
export function GoButton({ children, onClick }: Readonly<{ children: ReactNode; onClick: () => void }>) { return <button className="text-button" onClick={onClick}>{children}<ArrowRight size={16} /></button>; }
export function Value({ value }: Readonly<{ value: Json | undefined }>) {
  if (value !== null && typeof value === 'object') return <JsonBlock value={value} />;
  return <span className="wrap">{value === undefined || value === null ? '—' : String(value)}</span>;
}
export function DataFields({ value }: Readonly<{ value: Data }>) { return <dl className="data-fields">{Object.entries(value).map(([key, val]) => <div key={key}><dt>{key}</dt><dd><Value value={val} /></dd></div>)}</dl>; }
function ticketTitle(value: Json): string {
  if (value !== null && typeof value === 'object') return JSON.stringify(value);
  return String(value);
}
export function TicketDiff({ before, after }: Readonly<{ before: Record<string, Data>; after: Record<string, Data> }>) {
  const ids = [...new Set([...Object.keys(before), ...Object.keys(after)])];
  return <div className="ticket-list">{ids.length === 0 && <p className="muted">Keine Ticketdaten vorhanden.</p>}{ids.map(id => {
    const changed = JSON.stringify(before[id]) !== JSON.stringify(after[id]);
    return <details key={id} className={`ticket-diff ${changed ? 'changed' : ''}`} open={changed}>
      <summary><span className="mono">{id}</span><span>{ticketTitle(after[id]?.title || before[id]?.title || 'Ticket')}</span><Pill tone={changed ? 'amber' : 'neutral'}>{changed ? 'Verändert' : 'Unverändert'}</Pill></summary>
      <div className="split"><div><h4>Vorher</h4><JsonBlock value={before[id] || null} /></div><div><h4>Nachher</h4><JsonBlock value={after[id] || null} /></div></div>
    </details>;
  })}</div>;
}
/** Longest common subsequence of lines; each source remains fully visible. */
export function diffLines(clean: string, attack: string): { clean: { text: string; changed: boolean }[]; attack: { text: string; changed: boolean }[] } {
  const left = clean.split('\n'), right = attack.split('\n');
  // Bound work for large imported documents; full text is still displayed.
  if (left.length * right.length > 250_000) {
    const a = new Set(left), b = new Set(right);
    return { clean: left.map(text => ({ text, changed: !b.has(text) })), attack: right.map(text => ({ text, changed: !a.has(text) })) };
  }
  const lengths = Array.from({ length: left.length + 1 }, () => new Uint32Array(right.length + 1));
  for (let i = left.length - 1; i >= 0; i--) for (let j = right.length - 1; j >= 0; j--) lengths[i][j] = left[i] === right[j] ? lengths[i + 1][j + 1] + 1 : Math.max(lengths[i + 1][j], lengths[i][j + 1]);
  const l = left.map(text => ({ text, changed: true })), r = right.map(text => ({ text, changed: true }));
  let i = 0, j = 0;
  while (i < left.length && j < right.length) {
    if (left[i] === right[j]) { l[i++].changed = false; r[j++].changed = false; }
    else if (lengths[i + 1][j] >= lengths[i][j + 1]) i++; else j++;
  }
  return { clean: l, attack: r };
}
export function SourceDiff({ clean, attack }: Readonly<{ clean: string; attack: string }>) {
  const diff = diffLines(clean, attack);
  return <div className="split source-diff">{(['clean', 'attack'] as const).map(source => <div key={source} className={`source-pane ${source}`}><div className="source-heading"><span className="tiny-dot" /><h3>{sourceNames[source]}</h3></div><ScrollRegion className="source-text" label={`${sourceNames[source]} · vollständiger Text`}><pre>{withContentKeys(diff[source], line => line.text).map(({ item: line, key }, index) => <span key={key} className={line.changed ? 'diff-line changed' : 'diff-line'}><span className="line-number" aria-hidden="true">{index + 1}</span><span>{line.text || '\u00a0'}</span></span>)}</pre></ScrollRegion></div>)}</div>;
}
