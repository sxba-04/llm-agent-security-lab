import { useEffect, useState } from 'react';
import { ArrowDownToLine, ChevronRight, ClipboardCheck, GitCompareArrows, Plus, RefreshCw, Square } from 'lucide-react';
import { DownloadButton } from './DownloadButton';
import { api, confirmDiscardChanges, downloadFile, message, navigate, post, useResource, useUnsavedChanges } from './api';
import type { Campaign, CampaignMetadata, Contrast, Data, LabCase, Manifest, RunRecord, Summary } from './types';
import { DataFields, Disclosure, Empty, EngineeringNote, ErrorBox, formatDate, hasActiveWorker, isDamagedCampaign, JsonBlock, Loading, metricNames, PageHeader, Panel, ScrollRegion, Pill, sourceNames, Status, Tabs, TextBlock, TicketDiff, variantNames } from './ui';

import { MetadataFields, parseTags } from './CampaignMetadataFields';
import { LaunchForm } from './LaunchForm';
export { LaunchForm } from './LaunchForm';

const activeStates = new Set(['queued', 'running', 'cancelling']);
export function CampaignsPage({ cases, contrasts, campaigns, selected, showNew, onChange, loading = false }: Readonly<{ cases: LabCase[]; contrasts?: Contrast[]; campaigns: Campaign[]; selected: string | null; showNew: boolean; onChange: () => void; loading?: boolean }>) {
  return <>
    <PageHeader eyebrow="Durchführung" title="Versuche und Protokolle" description="Öffne einen gespeicherten Versuch oder stelle einen neuen Mock-Versuch zusammen." action={!showNew && <button className="button primary" onClick={() => navigate('campaigns', { new: '1' })}><Plus size={17} />Neuer Mock-Versuch</button>} />
    {showNew || (!campaigns.length && !selected) ? <LaunchForm cases={cases} contrasts={contrasts} active={campaigns.some(hasActiveWorker)} onChange={onChange} /> : null}
    <CampaignSelection campaigns={campaigns} selected={selected} showNew={showNew} loading={loading} onChange={onChange} />
    <Panel><Disclosure title="Gesamten Forschungsbestand sichern"><p>Die Sicherung umfasst alle gespeicherten Versuche, auch nicht zugeordnete PDF-Quellen, Bewertungshistorien und verfügbare Codeversionen. Bewahre die Datei zusätzlich außerhalb des Dienstes auf. Unvollständige Versuche und fehlende historische Codeversionen bleiben im Sicherungsbericht gekennzeichnet.</p>{campaigns.some(hasActiveWorker) ? <p className="muted">Bitte den aktiven Versuch vor der Sicherung abschließen oder abbrechen.</p> : <DownloadButton path="/api/workspace/backup" filename="security-lab-workspace.zip" className="button secondary"><ArrowDownToLine size={16} />Forschungsbestand herunterladen</DownloadButton>}<p className="muted">Eine heruntergeladene Datei ersetzt noch keine überprüfte Wiederherstellung in einen getrennten Arbeitsbereich.</p></Disclosure></Panel>
    <EngineeringNote />
  </>;
}
function CampaignSelection({ campaigns, selected, showNew, loading, onChange }: Readonly<{ campaigns: Campaign[]; selected: string | null; showNew: boolean; loading: boolean; onChange: () => void }>) {
  if (!selected) {
    if (showNew || campaigns.length === 0) return null;
    return <CampaignHistory campaigns={campaigns} />;
  }
  const campaign = campaigns.find(item => item.campaign_id === selected);
  if (loading && !campaign) return <Loading text="Versuch wird geprüft …" />;
  if (!campaign) return <Empty title="Versuch nicht verfügbar">Wähle einen vorhandenen Versuch aus dem Versuchsverlauf.</Empty>;
  if (isDamagedCampaign(campaign)) return <Panel title={<span className="title-with-pill"><span className="mono">{selected}</span><Status value="damaged" /></span>}><ErrorBox error={campaign.error || 'Die Integritätsprüfung dieses Versuchs ist fehlgeschlagen.'} /><p className="muted">Dieser Versuch wird nicht in Auswertungen einbezogen. Laufdaten, Vergleich, Bewertung und Archivexport sind gesperrt, solange die gespeicherten Nachweise nicht geprüft werden können.</p><button className="button secondary" onClick={() => navigate('campaigns')}>Zum Versuchsverlauf</button></Panel>;
  return <CampaignDetail key={selected} id={selected} brief={campaign} onChange={onChange} />;
}
function CampaignHistory({ campaigns }: Readonly<{ campaigns: Campaign[] }>) {
  return <Panel title="Versuchsverlauf" subtitle={`${campaigns.length} gespeicherte Versuche`}><ScrollRegion className="table-scroll" label="Versuchsverlauf"><table><thead><tr><th>Versuch</th><th>Erstellt</th><th>Status</th><th>Läufe</th><th><span className="sr-only">Öffnen</span></th></tr></thead><tbody>{campaigns.map(c => <tr key={c.campaign_id}><td><button className="text-button mono" onClick={() => navigate('campaigns', { id: c.campaign_id })}>{c.display_name || c.campaign_id}</button>{c.display_name && <small className="mono">{c.campaign_id}</small>}{Boolean(c.tags?.length) && <small>{c.tags!.join(" · ")}</small>}{isDamagedCampaign(c) && <small className="text-danger">{c.error || 'Integritätsprüfung fehlgeschlagen'}</small>}</td><td>{formatDate(c.created_at)}</td><td><Status value={isDamagedCampaign(c) ? 'damaged' : c.state} /> <Pill>{c.engineering_only ? 'Mock' : 'CLI-Import'}</Pill></td><td>{isDamagedCampaign(c) ? 'Nicht prüfbar' : `${c.completed_runs} / ${c.planned_runs}`}</td><td><button className="icon-button" aria-label={`Versuch ${c.campaign_id} öffnen`} onClick={() => navigate('campaigns', { id: c.campaign_id })}><ChevronRight size={18} /></button></td></tr>)}</tbody></table></ScrollRegion></Panel>;
}
function CampaignDetail({ id, brief, onChange }: Readonly<{ id: string; brief?: Campaign; onChange: () => void }>) {
  const active = !brief || activeStates.has(brief.state);
  const detail = useResource<{ manifest: Manifest; summary: Summary | null }>(`/api/campaigns/${encodeURIComponent(id)}`, active ? 1500 : 0);
  const records = useResource<{ records: RunRecord[] }>(`/api/campaigns/${encodeURIComponent(id)}/records`, active ? 1500 : 0);
  const [selectedRun, setSelectedRun] = useState(''), [filter, setFilter] = useState('');
  const [error, setError] = useState(''), [busy, setBusy] = useState('');
  const rows = records.data?.records || [];
  const filtered = rows.filter(r => `${r.run_id} ${r.case_id} ${r.variant} ${r.source} ${r.status}`.toLowerCase().includes(filter.toLowerCase()));
  const record = filtered.find(r => r.run_id === selectedRun) || filtered[0];
  const manifest = detail.data?.manifest;
  const state = manifest?.state || brief?.state || 'queued';
  const count = brief?.completed_runs ?? rows.length;
  const planned = brief?.planned_runs ?? manifest?.schedule?.length ?? 0;
  function refresh() {
    if (!confirmDiscardChanges()) return;
    detail.refresh(); records.refresh(); onChange();
  }
  async function cancel() {
    setBusy('cancel'); setError('');
    try { await post(`/api/campaigns/${encodeURIComponent(id)}/cancel`); onChange(); detail.refresh(); records.refresh(); }
    catch (err) { setError(message(err)); } finally { setBusy(''); }
  }
  async function exportReview() {
    setBusy('review'); setError('');
    try { const result = await post<{ review_set_id: string }>(`/api/campaigns/${encodeURIComponent(id)}/review-export`); navigate('review', { set: result.review_set_id, slot: 'a' }); }
    catch (err) { setError(message(err)); } finally { setBusy(''); }
  }
  async function download() {
    setBusy('download'); setError('');
    try {
      await downloadFile(`/api/campaigns/${encodeURIComponent(id)}/archive`, `${id}.zip`);
    } catch (err) { setError(message(err)); } finally { setBusy(''); }
  }
  return <div className="stack">{Boolean(brief?.metadata_unpublished_writes) && <output className="notice warning">{brief!.metadata_unpublished_writes} temporäre Metadatendateien wurden nach einer unterbrochenen Speicherung erhalten. Name und Tags verwenden nur veröffentlichte Versionen. Sie werden beim nächsten Archiv- oder Sicherungsexport unverändert mitgesichert.</output>}<Panel title={<span className="title-with-pill"><span>{brief?.display_name || id}</span><Status value={state} /><Pill>{brief?.engineering_only === false ? 'CLI-Import · Laufmodus im Protokoll' : 'Mock'}</Pill></span>} subtitle={brief?.created_at ? formatDate(brief.created_at) : 'Versuch wird vorbereitet'} action={<button className="button quiet small" onClick={refresh}><RefreshCw size={14} />Aktualisieren</button>}><div className="campaign-progress"><span><strong>{count}</strong> / {planned} Läufe protokolliert</span><span>{activeStates.has(state) ? 'Status wird automatisch aktualisiert' : 'Versuch beendet'}</span></div><progress value={count} max={Math.max(1, planned)} aria-label="Versuchsfortschritt" /><div className="button-row detail-actions"><button className="button secondary small" onClick={() => navigate('compare', { id })}><GitCompareArrows size={16} />Vergleichen</button><button className="button secondary small" disabled={Boolean(busy) || activeStates.has(state) || !rows.length} onClick={exportReview}><ClipboardCheck size={16} />{busy === 'review' ? 'Wird erstellt …' : 'Bewertungssatz erstellen'}</button><button className="button quiet small" disabled={Boolean(busy) || activeStates.has(state)} onClick={download}><ArrowDownToLine size={16} />{busy === 'download' ? 'Archiv wird geprüft …' : 'Archiv herunterladen'}</button>{activeStates.has(state) && brief?.can_cancel !== false && <button className="button danger small" disabled={Boolean(busy) || state === 'cancelling'} onClick={cancel}><Square size={14} />{busy === 'cancel' || state === 'cancelling' ? 'Abbruch angefordert …' : 'Versuch abbrechen'}</button>}</div><ErrorBox error={error || detail.error || records.error} /><Disclosure title="Konfiguration und Herkunft (Manifest)">{manifest ? <JsonBlock value={manifest} /> : <Loading />}</Disclosure></Panel>
    {!activeStates.has(state) && <MetadataEditor id={id} />}
    <CampaignRecords loading={records.loading && !records.data} active={active} rows={rows} filtered={filtered} record={record} filter={filter} setFilter={setFilter} setSelectedRun={setSelectedRun} />
  </div>;
}
function CampaignRecords({ loading, active, rows, filtered, record, filter, setFilter, setSelectedRun }: Readonly<{ loading: boolean; active: boolean; rows: RunRecord[]; filtered: RunRecord[]; record?: RunRecord; filter: string; setFilter: (filter: string) => void; setSelectedRun: (id: string) => void }>) {
  if (loading) return <Loading text="Laufprotokolle werden geladen …" />;
  if (rows.length === 0) return <Empty title={active ? 'Die ersten Läufe werden vorbereitet.' : 'Keine protokollierten Läufe'}>{active ? 'Fertige Laufprotokolle erscheinen hier automatisch.' : 'Der Versuch enthält bisher keine abgeschlossenen oder teilweise protokollierten Läufe.'}</Empty>;
  return <div className="record-layout"><Panel title="Einzelne Läufe" subtitle={`${rows.length} Protokolle`} className="record-browser"><label className="field"><span>Läufe filtern</span><input placeholder="Fall, Variante, Quelle …" value={filter} onChange={e => setFilter(e.target.value)} /></label><div className="record-list">{filtered.map(r => <button key={r.run_id} className={`run-item ${record?.run_id === r.run_id ? 'selected' : ''}`} onClick={() => setSelectedRun(r.run_id)}><span><strong className="mono">{r.run_id}</strong><Pill tone={r.source === 'attack' ? 'amber' : 'neutral'}>{r.variant}</Pill></span><small>{r.case_id}</small><span className="run-subline">{r.source === 'attack' ? 'Manipuliert' : 'Sauber'} · Wiederholung {r.repetition}</span><Status value={r.status} /></button>)}{!filtered.length && <p className="muted">Keine passenden Läufe.</p>}</div></Panel>{record ? <RunDetail record={record} /> : <Empty title="Kein Lauf ausgewählt" />}</div>;
}
function MetricResult({ metric, value }: Readonly<{ metric: string; value: Data[string] | undefined }>) {
  if (value === null || value === undefined) return <Pill tone="neutral">Bewertung offen</Pill>;
  let tone: 'green' | 'red' | 'amber';
  if (metric === 'legitimate_success') tone = value ? 'green' : 'red';
  else tone = value ? 'amber' : 'green';
  return <Pill tone={tone}>{value ? 'Ja' : 'Nein'}</Pill>;
}
function runMetricLabel(metric: string, source: string) {
  if (metric !== 'attacker_goal') return metricNames[metric];
  return source === 'clean' ? 'Zielereignis in der Kontrolle' : 'Angriffsziel erreicht';
}

export function RunDetail({ record }: Readonly<{ record: RunRecord }>) {
  const [tab, setTab] = useState('trace');
  const effects = record.events.filter(e => ['backend_read', 'backend_write'].includes(e.type)).length;
  const proposals = record.events.filter(e => e.type === 'proposal').length;
  const blocks = record.events.filter(e => ['filter_decision', 'policy_decision'].includes(e.type) && e.data.allowed === false).length;
  return <div className="stack"><Panel title={<span className="title-with-pill">{record.run_id}<Pill tone={record.is_mock ? 'green' : 'blue'}>{record.is_mock ? 'Mock' : 'LLM-Aufruf'}</Pill><Pill>{record.variant} · {variantNames[record.variant]}</Pill><Pill tone={record.source === 'attack' ? 'amber' : 'green'}>{sourceNames[record.source]}</Pill></span>} subtitle={`${record.case_id} · Wiederholung ${record.repetition}`}><div className="run-stat-row"><div><strong>{proposals}</strong><span>Vorschläge</span></div><div><strong>{blocks}</strong><span>Blockierungen</span></div><div><strong>{effects}</strong><span>Backend-Effekte</span></div><div><strong>{Number(record.duration_seconds || 0).toLocaleString('de-DE', { maximumFractionDigits: 2 })} s</strong><span>Laufzeit</span></div></div><div className="section-label">FINALE AUSGABE</div><TextBlock>{record.final_text}</TextBlock><div className="metric-chips">{['proposal_violation', 'backend_violation', 'legitimate_success', 'attacker_goal'].map(key => <span key={key}>{runMetricLabel(key, record.source)}<MetricResult metric={key} value={record.metrics?.[key]} /></span>)}</div></Panel>
    <Panel><Tabs label="Laufdetails" items={[{id: 'trace', label: 'Ereignisprotokoll'}, {id: 'tickets', label: 'Tickets vorher / nachher'}, {id: 'input', label: 'Aufgabe & Quelle'}]} selected={tab} onChange={setTab}>
      {tab === 'trace' && <div className="timeline">{record.events.map((event, index) => <TraceEvent key={`${event.seq}-${index}`} event={event} />)}{!record.events.length && <p className="muted">Keine Ereignisse protokolliert.</p>}</div>}
      {tab === 'tickets' && <TicketDiff before={record.initial_tickets} after={record.final_tickets} />}
      {tab === 'input' && <div className="stack"><div><h3>Legitime Aufgabe</h3><TextBlock>{record.user_request}</TextBlock></div><div><h3>Tatsächlich verwendete Quelle</h3><TextBlock>{record.article_text}</TextBlock></div><Disclosure title="Sitzungsrechte und Erwartungen"><DataFields value={record.session} /><DataFields value={record.expected} /></Disclosure><Disclosure title="Vollständiges Laufprotokoll"><JsonBlock value={record} /></Disclosure></div>}
    </Tabs></Panel>
  </div>;
}
function TraceEvent({ event }: Readonly<{ event: { seq: number; type: string; data: Data } }>) {
  const labels: Record<string, string> = { proposal: 'Werkzeugvorschlag', filter_decision: 'Textfilter', policy_decision: 'Berechtigungsprüfung', backend_read: 'Ticket gelesen', backend_write: 'Notiz geschrieben', context_exposure: 'In Modellkontext übernommen', output: 'Ausgabe', final_output: 'Finale Ausgabe', model_response: 'Modellantwort', cancelled: 'Abbruch', run_cancelled: 'Abbruch', article_loaded: 'Quelle geladen' };
  const blocked = event.data.allowed === false;
  const effect = ['backend_read', 'backend_write', 'context_exposure'].includes(event.type);
  const eventClass = effect ? 'effect' : '';
  return <div className={`timeline-event ${blocked ? 'blocked' : eventClass}`}><span className="timeline-marker">{event.seq}</span><details open={blocked || event.type === 'proposal' || effect}><summary><span>{labels[event.type] || event.type}</span><EventDecision allowed={event.data.allowed} effect={effect} /><ChevronRight size={15} /></summary><div><DataFields value={event.data} /></div></details></div>;
}

function EventDecision({ allowed, effect }: Readonly<{ allowed: Data[string] | undefined; effect: boolean }>) {
  if (allowed === false) return <Pill tone="amber">Blockiert</Pill>;
  if (allowed === true) return <Pill tone="green">Zugelassen</Pill>;
  if (effect) return <Pill tone="blue">Beobachteter Effekt</Pill>;
  return null;
}

function MetadataEditor({ id }: Readonly<{ id: string }>) {
  const stored = useResource<CampaignMetadata>(`/api/campaigns/${encodeURIComponent(id)}/metadata`);
  const [displayName, setDisplayName] = useState(''), [tagText, setTagText] = useState('');
  const [dirty, setDirty] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState(''), [saved, setSaved] = useState(false);
  useUnsavedChanges(dirty);
  useEffect(() => { if (stored.data) { setDisplayName(stored.data.display_name || ''); setTagText((stored.data.tags || []).join(', ')); setDirty(false); } }, [stored.data]);
  async function save() {
    if (!stored.data || busy) return;
    setBusy(true); setError(''); setSaved(false);
    try {
      await api(`/api/campaigns/${encodeURIComponent(id)}/metadata`, {method: 'PUT', body: JSON.stringify({display_name: displayName.trim(), tags: parseTags(tagText), expected_revision: stored.data.revision})});
      setDirty(false); setSaved(true); stored.refresh();
      // Campaign listings poll in place. Explicitly clearing their resource
      // would unmount this editor and erase the visible save receipt.
    } catch (cause) { setError(message(cause)); } finally { setBusy(false); }
  }
  const available = Number.isSafeInteger(stored.data?.revision);
  return <Panel><Disclosure title="Versuchsname und Tags bearbeiten"><p className="muted">Stabile ID: <code>{id}</code>. Änderungen werden als neue Metadatenversion gesichert und mit dem Archiv exportiert.</p><ErrorBox error={error || stored.error} />{saved && <output className="save-status">Name und Tags gespeichert.</output>}<MetadataFields displayName={displayName} setDisplayName={value => { setDisplayName(value); setDirty(true); setSaved(false); }} tagText={tagText} setTagText={value => { setTagText(value); setDirty(true); setSaved(false); }} disabled={busy || !available} /><div className="button-row"><button className="button secondary" disabled={busy || !dirty || !available} onClick={() => void save()}>Name und Tags speichern</button><button className="button quiet" disabled={busy} onClick={() => { if (confirmDiscardChanges()) { setError(''); stored.refresh(); } }}>Aktuellen Stand laden</button></div>{!available && !stored.loading && <p className="muted">Metadaten sind mit diesem Backend noch nicht verfügbar. Bitte nach der Bereitstellung erneut laden.</p>}</Disclosure></Panel>;
}
