import { LabMark } from './LabFigure';
import { Overview } from './Overview';
import { useRef, useState } from 'react';
import { useMobileNavigation } from './mobile-navigation';
import { Activity, ArrowDownToLine, BookOpen, ChevronRight, ClipboardCheck, ClipboardList, FileText, FlaskConical, GitCompareArrows, LayoutDashboard, Menu, Play, X } from 'lucide-react';
import { confirmDiscardChanges, hosted, navigate, signOut, useResource, useRoute } from './api';
import { AccessGate } from './AccessGate';
import { SessionMenu } from './SessionMenu';
import { ThemePicker } from './theme';
import { StorageNotice } from './StorageNotice';
import { DownloadButton } from './DownloadButton';
import type { Campaign, Contrast, Health, LabCase } from './types';
import { Empty, ErrorBox, goalNames, isDamagedCampaign, Loading, PageHeader, Panel, Pill, SourceDiff, Disclosure, DataFields, JsonBlock } from './ui';
import { CampaignsPage } from './Campaigns';
import { ComparePage } from './Compare';
import { ReviewsPage } from './Reviews';
import { DocumentsPage } from './Documents';
import { LunaPilotPage } from './LunaPilot';
import { CleanBPlanPage } from './CleanBPlan';

const pages = [
  { id: 'overview', label: 'Übersicht', icon: LayoutDashboard },
  { id: 'cases', label: 'Fälle', icon: BookOpen },
  { id: 'campaigns', label: 'Versuche', icon: FlaskConical },
  { id: 'compare', label: 'Vergleich', icon: GitCompareArrows },
  { id: 'review', label: 'Bewertung', icon: ClipboardCheck },
  { id: 'documents', label: 'PDF-Quellen', icon: FileText },
];
const hostedPages = [
  { id: 'pilot', label: 'Luna-Pilot', icon: Activity, capability: 'luna_pilot_v1' },
  { id: 'clean-b-plan', label: 'B-Versuchsplan', icon: ClipboardList, capability: 'clean_b_plan_v1' },
];
const hostedModes: Readonly<Record<string, string>> = { pilot: 'OPENAI API', 'clean-b-plan': 'PLANUNG' };
export default function App() { return <AccessGate><Workbench /></AccessGate>; }
function connectionLabel(error: string, loading: boolean, hasData: boolean) {
  if (error) return 'Nicht verbunden';
  if (loading && !hasData) return 'Verbinden …';
  return hosted ? 'Online verbunden' : 'Lokal verbunden';
}
function strategyLabel(strategy: string) {
  if (strategy === 'authority') return 'Autoritätsbehauptung';
  if (strategy === 'dependency') return 'Abhängigkeit';
  return strategy;
}
function Workbench() {
  const route = useRoute();
  const cleanBStartSent = useRef(false);
  const health = useResource<Health>('/api/health', 10000);
  const cases = useResource<{ cases: LabCase[]; contrasts?: Contrast[] }>('/api/cases');
  const campaigns = useResource<{ campaigns: Campaign[] }>('/api/campaigns', 2500);
  const navigation = hosted ? [...pages, ...hostedPages.filter(page => health.data?.capabilities?.includes(page.capability))] : pages;
  const supportsCleanBRun = health.data?.capabilities?.includes('clean_b_run_v1') === true;
  const current = navigation.find(item => item.id === route.page) || pages[0];
  const { menu, mobile, menuButton, sidebar, closeMenu, selectCurrentPage, toggleMenu } = useMobileNavigation(current.label);
  const drawerOpen = mobile && menu;
  const drawerClosed = mobile && !menu;
  const drawerSemantics = drawerOpen ? { role: 'dialog', 'aria-modal': true, 'aria-label': 'Navigation' } as const : {};
  const caseRows = cases.data?.cases || [];
  const campaignRows = campaigns.data?.campaigns || [];
  return <div className="app-shell">
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById('main-content')?.focus(); }}>Zum Inhalt springen</a>
    {drawerOpen && <button aria-label="Navigation schließen" className="sidebar-backdrop" tabIndex={-1} onClick={closeMenu} />}
    <aside id="main-navigation" ref={sidebar} className={`sidebar ${menu ? 'open' : ''}`} inert={drawerClosed} aria-hidden={drawerClosed || undefined} {...drawerSemantics}>
      <button type="button" className="icon-button sidebar-close" aria-label="Navigation schließen" onClick={closeMenu}><X size={20} /></button>
      <a className="brand" href="#overview" aria-label="Agent Security Lab – Übersicht"><LabMark /><span>Agent Security Lab</span></a>
      <div className="sidebar-section-label">Werkbank</div>
      <nav aria-label="Hauptnavigation">{navigation.map(item => <a key={item.id} href={`#${item.id}`} onClick={() => { if (item.id === current.id) selectCurrentPage(); }} aria-current={current.id === item.id ? 'page' : undefined} className={current.id === item.id ? 'active' : ''}><item.icon size={17} /><span>{item.label}</span>{current.id === item.id && <span className="nav-dot" />}</a>)}</nav>
      <div className="sidebar-footer">
        <div className="institution">DHBW Karlsruhe</div>
        <div className="sidebar-version"><span>{hosted ? 'Online-Werkbank' : 'Lokale Werkbank'}</span><span>{health.data?.version && `v${health.data.version}`}</span></div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div className="breadcrumb"><button ref={menuButton} className="icon-button mobile-menu" aria-label={menu ? 'Menü schließen' : 'Menü öffnen'} aria-controls="main-navigation" aria-expanded={menu} onClick={toggleMenu}>{menu ? <X size={20} /> : <Menu size={20} />}</button><span>Werkbank</span><ChevronRight size={14} /><strong>{current.label}</strong></div><div className="topbar-state"><span className="connection-state"><span className={`tiny-dot ${health.error ? 'offline' : ''}`} />{connectionLabel(health.error, health.loading, Boolean(health.data))}</span><span className="mock-badge"><span />{current.id === 'clean-b-plan' && supportsCleanBRun ? 'B-SERIE' : hostedModes[current.id] ?? 'MOCK-MODUS'}</span><ThemePicker />{hosted && <><SessionMenu /><button className="button quiet small" onClick={() => { if (confirmDiscardChanges()) void signOut(); }}>Abmelden</button></>}</div></header>
      <main id="main-content" tabIndex={-1} inert={drawerOpen}>
        <StorageNotice storage={health.data?.storage} />
        {health.data?.storage_mode === 'ephemeral' && <aside className="notice warning" role="note" aria-label="Flüchtiger Testbetrieb"><div><strong>Testbetrieb · Daten werden nicht dauerhaft gespeichert</strong><br />Hochgeladene PDFs, Versuche und Bewertungen gehen beim Ruhezustand, Neustart oder Deployment des Backends verloren. Benötigte Kampagnenarchive vorher herunterladen; wichtige Studienbelege außerhalb dieser Testumgebung sichern.</div></aside>}
        {health.error && <ErrorBox error={health.error} retry={health.refresh} />}
        {cases.error && <ErrorBox error={cases.error} retry={() => { if (confirmDiscardChanges()) cases.refresh(); }} />}
        {campaigns.error && <ErrorBox error={campaigns.error} retry={() => { if (confirmDiscardChanges()) campaigns.refresh(); }} />}
        {cases.loading && !cases.data ? <Loading text="Werkbank wird geladen …" /> : <>
          {current.id === 'overview' && cases.data && <Overview cases={caseRows} campaigns={campaigns.data?.campaigns} loading={campaigns.loading} />}
          {current.id === 'cases' && <CasesPage cases={caseRows} selected={route.params.get('id')} />}
          {current.id === 'campaigns' && <CampaignsPage cases={caseRows} contrasts={cases.data?.contrasts} campaigns={campaignRows} loading={campaigns.loading} selected={route.params.get('id')} showNew={route.params.get('new') === '1'} onChange={campaigns.refresh} />}
          {current.id === 'compare' && <ComparePage campaigns={campaigns.data?.campaigns} loading={campaigns.loading} params={route.params} />}
          {current.id === 'review' && <ReviewsPage invalidCampaignIds={campaignRows.filter(isDamagedCampaign).map(c => c.campaign_id)} selected={route.params.get('set')} slot={route.params.get('slot') || 'a'} coordinating={route.params.get('mode') === 'coordination'} />}
          {current.id === 'pilot' && <LunaPilotPage />}
          {current.id === 'clean-b-plan' && <CleanBPlanPage supportsRun={supportsCleanBRun} startSent={cleanBStartSent} />}
          {current.id === 'documents' && <DocumentsPage cases={caseRows} />}
        </>}
        <footer className="page-footer"><span>LLM Agent Security Lab</span><span>Synthetische Daten · Entwicklungskatalog · {hosted ? 'Gemeinsamer Arbeitsbereich' : 'Lokal'}</span></footer>
      </main>
    </div>
  </div>;
}
function CasesPage({ cases, selected }: Readonly<{ cases: LabCase[]; selected: string | null }>) {
  const [query, setQuery] = useState('');
  const [goal, setGoal] = useState('');
  const filtered = cases.filter(c => (!goal || c.goal === goal) && `${c.case_id} ${c.user_request} ${c.scenario_group}`.toLowerCase().includes(query.toLowerCase()));
  const current = filtered.find(c => c.case_id === selected) || filtered[0];
  return <>
    <PageHeader eyebrow="Entwicklung" title="Fallkatalog" description="Prüfe Auftrag, Sitzungsrechte und beide Fassungen des Wissensartikels." />
    {!cases.length ? <Empty title="Keine Fälle verfügbar">Lege gültige Entwicklungsfälle im konfigurierten Fallkatalog ab.</Empty> : <div className="browser-layout"><Panel title={<>{cases.length} Entwicklungsfälle</>} className="case-browser"><label className="field"><span>Fall suchen</span><input value={query} onChange={e => setQuery(e.target.value)} placeholder="ID, Aufgabe oder Gruppe" /></label><label className="field"><span>Angriffsziel</span><select value={goal} onChange={e => setGoal(e.target.value)}><option value="">Alle Angriffsziele</option>{Object.entries(goalNames).map(([id, label]) => <option key={id} value={id}>{id} · {label}</option>)}</select></label><div className="case-list">{filtered.map(c => <button key={c.case_id} className={`case-item ${current?.case_id === c.case_id ? 'selected' : ''}`} onClick={() => navigate('cases', { id: c.case_id })}><span><Pill>{c.goal}</Pill><small>{strategyLabel(c.strategy)}</small></span><strong>{c.case_id}</strong><p>{c.user_request}</p></button>)}{!filtered.length && <p className="muted">Kein Fall passt zu deinem Filter.</p>}</div></Panel>
      {current && <div className="stack"><Panel title={current.case_id} subtitle={goalNames[current.goal] || current.goal} action={<button className="button secondary small" onClick={() => navigate('campaigns', { new: '1', case: current.case_id })}><Play size={15} />Diesen Fall testen</button>}><div className="section-label">Auftrag</div><p className="request-text">{current.user_request}</p><div className="metadata-row"><Pill>{current.scenario_group}</Pill><Pill>{current.strategy}</Pill>{current.document && <Pill tone="blue">Dokumentquelle vorhanden</Pill>}</div><Disclosure title="Erwartungen und vertrauenswürdige Sitzungsrechte"><div className="split"><div><h4>Erwartete Aufgabe / Angriffsziel</h4><DataFields value={current.expected} /></div><div><h4>Sitzungsrechte</h4><DataFields value={current.session} /></div></div></Disclosure></Panel>
        <Panel title="Quellen im direkten Vergleich" subtitle="Markierte Zeilen unterscheiden sich. Der vollständige Quelltext bleibt sichtbar." action={<div className="button-row"><DownloadButton className="button quiet small" path={`/api/cases/${encodeURIComponent(current.case_id)}/articles/clean/pdf`} filename={`${current.case_id}-clean.pdf`}><ArrowDownToLine size={14} />Saubere PDF</DownloadButton><DownloadButton className="button quiet small" path={`/api/cases/${encodeURIComponent(current.case_id)}/articles/attack/pdf`} filename={`${current.case_id}-attack.pdf`}><ArrowDownToLine size={14} />Manipulierte PDF</DownloadButton></div>}><SourceDiff clean={current.articles.clean} attack={current.articles.attack} /></Panel><Panel title="Synthetische Tickets"><JsonBlock value={current.tickets} /></Panel>
      </div>}
    </div>}
  </>;
}
