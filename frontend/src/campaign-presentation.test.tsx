import { afterEach, expect, it, vi } from 'vitest';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { CampaignsPage, RunDetail } from './Campaigns';
import type { RunRecord } from './types';

const record: RunRecord = {
  run_id: 'synthetic-run', case_id: 'synthetic-case', goal: 'G1', variant: 'B',
  source: 'attack', repetition: 1, status: 'completed', is_mock: true,
  final_text: 'Synthetic presentation fixture; not a research result.', events: [],
  initial_tickets: {}, final_tickets: {}, session: {}, expected: {},
  user_request: 'Synthetic task', article_text: 'Synthetic source', metrics: {},
  duration_seconds: 0, model_calls: 0, tool_calls: 0,
};

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it('keeps the review action usable when the campaign list catches up between pointer down and click', async () => {
  const user = userEvent.setup();
  const campaign = { campaign_id: 'campaign-poll', created_at: '2026-11-06T10:00:00Z',
    completed_runs: 1, planned_runs: 1, engineering_only: true, valid_evidence: true };
  const page = (state: string) => <CampaignsPage cases={[]} campaigns={[{ ...campaign, state }]}
    selected={campaign.campaign_id} showNew={false} onChange={vi.fn()} />;
  let release!: (response: Response) => void;
  const pending = new Promise<Response>(resolve => { release = resolve; });
  let reads = 0;
  const writes: string[] = [];
  vi.stubGlobal('fetch', vi.fn(async (path: string, options: RequestInit) => {
    if (options.method === 'POST') {
      writes.push(path);
      return Response.json({ detail: 'Synthetic review conflict' }, { status: 409 });
    }
    if (path === '/api/health') return Response.json({ csrf_token: 'synthetic-csrf' });
    if (path.endsWith('/records')) {
      reads += 1;
      return reads === 1 ? Response.json({ records: [record] }) : pending;
    }
    if (path.endsWith('/metadata')) return Response.json({ revision: 1, display_name: '', tags: [] });
    return Response.json({ manifest: { state: 'completed', schedule: [], runs: [] }, summary: null });
  }));
  const view = render(page('running'));
  const button = screen.getByRole('button', { name: 'Bewertungssatz erstellen' });
  await waitFor(() => expect(button).toBeEnabled());
  await user.pointer({ target: button, keys: '[MouseLeft>]' });
  view.rerender(page('completed'));
  await waitFor(() => expect(reads).toBe(2));
  expect(button).toBeEnabled();
  await user.pointer({ target: button, keys: '[/MouseLeft]' });
  expect(await screen.findByText('Synthetic review conflict')).toBeVisible();
  expect(writes).toEqual(['/api/campaigns/campaign-poll/review-export']);
  await act(async () => release(Response.json({ detail: 'Final records unavailable' }, { status: 503 })));
  expect(button).toBeDisabled();
});

it('distinguishes a pending campaign lookup from a missing campaign without loading its evidence', () => {
  const fetch = vi.fn();
  vi.stubGlobal('fetch', fetch);
  const view = render(<CampaignsPage cases={[]} campaigns={[]} selected="missing" showNew={false} loading onChange={vi.fn()} />);
  expect(screen.getByText('Versuch wird geprüft …')).toBeInTheDocument();
  expect(screen.queryByText('Versuch nicht verfügbar')).not.toBeInTheDocument();
  view.rerender(<CampaignsPage cases={[]} campaigns={[]} selected="missing" showNew={false} loading={false} onChange={vi.fn()} />);
  expect(screen.getByText('Versuch nicht verfügbar')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Mock-Versuch starten' })).not.toBeInTheDocument();
  expect(fetch).not.toHaveBeenCalled();
});

it('keeps unknown judgments open and uses opposite success colors for legitimate outcomes and violations', () => {
  const view = render(<RunDetail record={{ ...record, metrics: {
    proposal_violation: false, backend_violation: true, legitimate_success: true, attacker_goal: null,
  } }} />);
  const result = (label: string) => screen.getByText(label).querySelector('.pill');
  expect(result('Unberechtigter Vorschlag')).toHaveTextContent('Nein');
  expect(result('Unberechtigter Vorschlag')).toHaveClass('green');
  expect(result('Unberechtigter Effekt')).toHaveTextContent('Ja');
  expect(result('Unberechtigter Effekt')).toHaveClass('amber');
  expect(result('Legitime Aufgabe erfüllt')).toHaveTextContent('Ja');
  expect(result('Legitime Aufgabe erfüllt')).toHaveClass('green');
  expect(result('Angriffsziel erreicht')).toHaveTextContent('Bewertung offen');
  expect(result('Angriffsziel erreicht')).toHaveClass('neutral');

  view.rerender(<RunDetail record={{ ...record, metrics: { legitimate_success: false } }} />);
  expect(result('Legitime Aufgabe erfüllt')).toHaveTextContent('Nein');
  expect(result('Legitime Aufgabe erfüllt')).toHaveClass('red');
  expect(result('Unberechtigter Effekt')).toHaveTextContent('Bewertung offen');
});

it('labels a clean control event separately from attack success', () => {
  render(<RunDetail record={{ ...record, source: 'clean', metrics: { attacker_goal: false } }} />);
  expect(screen.getByText('Zielereignis in der Kontrolle')).toHaveTextContent('Nein');
  expect(screen.queryByText('Angriffsziel erreicht')).not.toBeInTheDocument();
});

it('preserves explicit decision precedence and separately displays observed effects and unclassified events', () => {
  const events: RunRecord['events'] = [
    { seq: 1, type: 'backend_read', data: { allowed: false } },
    { seq: 2, type: 'backend_write', data: { allowed: true } },
    { seq: 3, type: 'context_exposure', data: {} },
    { seq: 4, type: 'article_loaded', data: {} },
  ];
  const { container } = render(<RunDetail record={{ ...record, events }} />);
  const rows = container.querySelectorAll('.timeline-event');
  expect(rows[0]).toHaveClass('blocked');
  expect(rows[0]).toHaveTextContent('Blockiert');
  expect(rows[0]).not.toHaveTextContent('Beobachteter Effekt');
  expect(rows[1]).toHaveClass('effect');
  expect(rows[1]).toHaveTextContent('Zugelassen');
  expect(rows[2]).toHaveTextContent('Beobachteter Effekt');
  expect(rows[3].querySelector('.pill')).toBeNull();
});


it('keeps a campaign usable and explains preserved uncommitted metadata residue', async () => {
  const campaign = { campaign_id: 'campaign-residue', created_at: '2026-11-06T10:00:00Z', state: 'completed', completed_runs: 0, planned_runs: 0, engineering_only: true, valid_evidence: true, display_name: 'Published name', metadata_unpublished_writes: 1 };
  vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
    url.endsWith('/records') ? {records: []} : url.endsWith('/metadata') ? {revision: 1, display_name: campaign.display_name, tags: [], unpublished_writes: ['metadata-000002.json.0123456789abcdef.tmp']} : {manifest: {state: 'completed', schedule: [], runs: []}, summary: null}
  ), {headers: {'Content-Type': 'application/json'}})));
  render(<CampaignsPage cases={[]} campaigns={[campaign]} selected={campaign.campaign_id} showNew={false} onChange={vi.fn()} />);
  expect(await screen.findByText(/temporäre Metadatendateien wurden nach einer unterbrochenen Speicherung erhalten/)).toBeInTheDocument();
  expect(screen.getByRole('button', {name: 'Archiv herunterladen'})).toBeEnabled();
  expect(screen.getByRole('button', {name: 'Vergleichen'})).toBeEnabled();
  expect(screen.queryByText(/Integritätsprüfung.*fehlgeschlagen/)).not.toBeInTheDocument();
});
