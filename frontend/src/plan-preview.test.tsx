import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { LaunchForm } from './LaunchForm';
import type { LabCase } from './types';

const cases: LabCase[] = ['G1', 'G1', 'G2', 'G3'].map((goal, i) => ({
  case_id: 'sample-' + i,
  scenario_group: 'synthetic',
  goal,
  strategy: 'authority',
  user_request: 'Test',
  articles: { clean: 'Text', attack: 'Version 2' },
  tickets: {},
  session: {},
  expected: {},
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function openForm(entries = cases) {
  const request = vi.fn(
    async () =>
      new Response(JSON.stringify({ documents: [] }), {
        headers: { 'Content-Type': 'application/json' },
      }),
  );
  vi.stubGlobal('fetch', request);
  // One non-default contrast ensures the preview reads the server definition.
  render(<LaunchForm cases={entries} contrasts={[['P', 'F']]} active={false} onChange={vi.fn()} />);
  return { request, plan: within(screen.getByRole('complementary', { name: 'Versuchsplan' })) };
}

it('previews the actual server contrasts and changes the design without submitting', async () => {
  const { request, plan } = openForm();
  const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }));
  click('Je ein Fall pro Ziel');
  expect(screen.getByRole('checkbox', { name: 'sample-1' })).not.toBeChecked();
  expect(plan.getByRole('listitem')).toHaveTextContent('P − F6 mögliche Paare');
  fireEvent.change(screen.getByLabelText('Wiederholungen pro Kombination'), { target: { value: '3' } });
  expect(plan.getByRole('listitem')).toHaveTextContent('18 mögliche Paare');
  click('Nur saubere Quelle');
  expect(plan.getByRole('listitem')).toHaveTextContent('9 mögliche Paare');
  expect(screen.getByRole('status')).toHaveTextContent('36 Läufe');
  fireEvent.click(screen.getByRole('checkbox', { name: 'P Policy' }));
  expect(plan.getByRole('listitem')).toHaveTextContent('nicht geplant');
  click('Alle Varianten und Quellen');
  expect(screen.getByRole('status')).toHaveTextContent('72 Läufe');
  expect(await screen.findByText(/Noch keine bestätigte PDF/)).toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(1);
  expect(request.mock.calls[0]).toContain('/api/documents');
});

it('explains empty selections and invalid bounds before any run', () => {
  const { plan } = openForm();
  const start = screen.getByRole('button', { name: 'Mock-Versuch starten' });
  const check = (text: string) => {
    expect(screen.getByRole('status')).toHaveTextContent(text);
    expect(start).toBeDisabled();
  };
  fireEvent.click(screen.getByRole('button', { name: 'Auswahl leeren' }));
  check('mindestens einen Fall');
  fireEvent.click(screen.getByRole('button', { name: 'Nur erster Fall' }));
  fireEvent.click(screen.getByRole('checkbox', { name: 'Saubere Quelle' }));
  expect(plan.getByText(/Fehlblockaden/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole('checkbox', { name: 'Manipulierte Quelle' }));
  check('mindestens eine Quelle');
  fireEvent.click(screen.getByRole('button', { name: 'Nur saubere Quelle' }));
  for (const name of ['F Textfilter', 'P Policy', 'B Basis', 'FP Filter + Policy']) {
    fireEvent.click(screen.getByRole('checkbox', { name }));
  }
  check('mindestens eine Schutzvariante');
  fireEvent.click(screen.getByRole('button', { name: 'Alle Varianten und Quellen' }));
  fireEvent.change(screen.getByLabelText('Wiederholungen pro Kombination'), { target: { value: '1.5' } });
  check('ganze Wiederholungen');
  fireEvent.change(screen.getByLabelText('Wiederholungen pro Kombination'), { target: { value: '2' } });
  fireEvent.change(screen.getByLabelText('Seed für die Reihenfolge'), { target: { value: '-1' } });
  check('Seed muss');
});

it('only retries the document query after a transient failure', async () => {
  const request = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ detail: 'PDFs nicht erreichbar' }, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ documents: [] }));
  vi.stubGlobal('fetch', request);
  render(<LaunchForm cases={cases} active={false} onChange={vi.fn()} />);
  fireEvent.click(screen.getByText(/bestätigte PDF-Quellen zuweisen/));
  fireEvent.click(await screen.findByRole('button', { name: 'Erneut versuchen' }));
  expect(await screen.findByText(/Noch keine bestätigte PDF/)).toBeInTheDocument();
  expect(request.mock.calls.map(([url]) => url)).toEqual(['/api/documents', '/api/documents']);
});

it('preserves the input order for a fixed seed when conditions are reselected', async () => {
  const request = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ documents: [] }))
    .mockResolvedValueOnce(Response.json({ csrf_token: 'fixture' }))
    .mockResolvedValueOnce(Response.json({ campaign_id: 'sample' }));
  vi.stubGlobal('fetch', request);
  const changed = vi.fn();
  render(<LaunchForm cases={cases} active={false} onChange={changed} />);
  await screen.findByText(/Noch keine bestätigte PDF/);
  fireEvent.click(screen.getByRole('button', { name: 'Alle Fälle' }));
  for (const name of ['sample-0', 'B Basis', 'Saubere Quelle']) {
    const checkbox = screen.getByRole('checkbox', { name });
    fireEvent.click(checkbox);
    fireEvent.click(checkbox);
  }
  fireEvent.click(screen.getByRole('button', { name: 'Mock-Versuch starten' }));
  await vi.waitFor(() => expect(changed).toHaveBeenCalledOnce());
  expect(JSON.parse(request.mock.calls[2][1].body)).toMatchObject({
    case_ids: cases.map(c => c.case_id),
    seed: 20261022,
    variants: ['B', 'F', 'P', 'FP'],
    sources: ['clean', 'attack'],
  });
});
