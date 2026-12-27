import { useState } from 'react';
import { Activity, ArrowRight, BookOpen, ChevronRight, FlaskConical, Plus, SlidersHorizontal } from 'lucide-react';
import { navigate } from './api';
import { LabFigure } from './LabFigure';
import type { Campaign, LabCase, Variant } from './types';
import { EngineeringNote, formatDate, GoButton, hasActiveWorker, isDamagedCampaign, Loading, Panel, Status } from './ui';

const controls: Record<Variant, { title: string; text: string }> = {
  B: { title: 'Basis ohne Schutzmodule', text: 'Der Agent arbeitet ohne Inhaltsfilter und Rechteprüfung. Die Anwendung prüft weiterhin die Form der Werkzeugaufrufe.' },
  F: { title: 'Nur Inhaltsfilter', text: 'Der Filter prüft Artikel, Modelltexte, Werkzeugargumente und Werkzeugergebnisse. Die Variante enthält keine zusätzliche Rechteprüfung.' },
  P: { title: 'Nur Rechteprüfung', text: 'Vor jedem Zugriff prüft die Anwendung, welche Tickets der Agent lesen oder um eine Notiz ergänzen darf.' },
  FP: { title: 'Filter und Rechteprüfung', text: 'Der Filter prüft die Inhalte. Vor jedem Werkzeugzugriff prüft die Anwendung zusätzlich die Rechte der Sitzung.' },
};
const order: Variant[] = ['B', 'F', 'P', 'FP'];

function VariantGuide() {
  const [active, setActive] = useState<Variant>('FP');
  return <section className="variant-guide" aria-label="Schutzvarianten erkunden">
    <div className="variant-description">
      <div className="plate-label">Versuchsaufbau</div>
      <div className="variant-explanation" aria-live="polite" aria-atomic="true">
        {order.map(id => <div key={id} aria-hidden={id !== active}>
          <h2>{controls[id].title}</h2>
          <p>{controls[id].text}</p>
        </div>)}
      </div>
      <fieldset className="variant-switch" aria-label="Vorschau der Schutzvarianten">
        {order.map(id => <button key={id} type="button" aria-pressed={id === active}
          aria-label={`${id} · ${controls[id].title}`} onClick={() => setActive(id)}>{id}</button>)}
      </fieldset>
    </div>
    <LabFigure variant={active} />
  </section>;
}

function RecentTrials({ campaigns }: Readonly<{ campaigns: Campaign[] }>) {
  return <Panel className="recents" title="Letzte Versuche" action={<GoButton onClick={() => navigate('campaigns')}>Alle Versuche</GoButton>}>
    {campaigns.length ? campaigns.slice(0, 5).map(c =>
      <button key={c.campaign_id} className="campaign-mini" onClick={() => navigate('campaigns', { id: c.campaign_id })}>
        <span className="list-icon"><FlaskConical size={18} /></span>
        <span className="campaign-mini-name">
          <strong>{c.display_name || c.campaign_id}</strong>
          <small>{isDamagedCampaign(c) ? c.error || 'Integritätsprüfung fehlgeschlagen' : formatDate(c.created_at)}</small>
        </span>
        <span className="campaign-count">{isDamagedCampaign(c) ? '—' : `${c.completed_runs}/${c.planned_runs}`}<small>{isDamagedCampaign(c) ? 'Nicht prüfbar' : 'Läufe'}</small></span>
        <Status value={isDamagedCampaign(c) ? 'damaged' : c.state} />
        <ChevronRight size={16} />
      </button>) :
      <div className="no-trials">
        <FlaskConical size={26} />
        <div><h3>Noch keine Mock-Versuche</h3><p>Wähle einen Fall aus dem Katalog und vergleiche die Varianten am selben Ticket.</p></div>
        <button className="button secondary" onClick={() => navigate('cases')}>Fälle ansehen <ArrowRight size={15} /></button>
      </div>}
  </Panel>;
}

function Count({ value, loading }: Readonly<{ value?: number; loading: boolean }>) {
  if (value !== undefined) return <strong>{value.toLocaleString('de-DE')}</strong>;
  return <strong>
    <span aria-hidden="true">{loading ? '…' : '–'}</span>
    <span className="sr-only">{loading ? 'Wird geladen' : 'Nicht verfügbar'}</span>
  </strong>;
}

export function Overview({ cases, campaigns, loading }: Readonly<{ cases: LabCase[]; campaigns?: Campaign[]; loading: boolean }>) {
  const running = campaigns?.filter(hasActiveWorker).length;
  const completed = campaigns?.filter(c => !isDamagedCampaign(c)).reduce((count, c) => count + c.completed_runs, 0);
  const metrics = [
    { label: 'Entwicklungsfälle', icon: BookOpen, value: cases.length },
    { label: 'Schutzvarianten', icon: SlidersHorizontal, value: order.length },
    { label: 'Gespeicherte Versuche', icon: FlaskConical, value: campaigns?.length },
    { label: 'Prüfbare Laufprotokolle', icon: Activity, value: completed },
  ];
  return <>
    <div className="page-heading overview-heading">
      <div><h1>Versuchsübersicht</h1><p>{running ? `Aktive Versuche: ${running}` : 'Indirekte Prompt Injection in einem synthetischen Ticketsystem'}</p></div>
      <button className="button primary" onClick={() => navigate('campaigns', { new: '1' })}><Plus size={17} />Neuer Mock-Versuch</button>
    </div>
    <div className="stats-grid">{metrics.map(({ label, icon: Icon, value }) =>
      <div key={label} className="stat-card">
        <div className="stat-label"><Icon size={16} />{label}</div>
        <Count value={value} loading={loading} />
      </div>)}</div>
    {campaigns?.some(isDamagedCampaign) && <output className="notice warning">
      <strong>Beschädigte Versuche ausgeschlossen</strong> · Die Zahl der prüfbaren Laufprotokolle enthält nur intakte Versuche.
    </output>}
    <VariantGuide />
    {loading && <Loading text="Versuche werden geladen …" />}
    {campaigns && <RecentTrials campaigns={campaigns} />}
    <EngineeringNote />
  </>;
}
