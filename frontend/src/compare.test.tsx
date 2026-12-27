import { cleanup, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, it, vi } from 'vitest';
import { renderComparison } from '../test/comparison';
import type { Campaign } from './types';

const campaign: Campaign = {
  campaign_id: 'synthetic', created_at: '2026-12-01T00:00:00Z', state: 'completed',
  completed_runs: 10, planned_runs: 10, engineering_only: true,
};

const cohort = { model: 'test', source: 'attack', goal: 'G2', engineering_only: true };
const metric = { numerator: 1, denominator: 3, pending: 1, not_applicable: 0, rate: 1 / 3 };
const group = { ...cohort, variant: 'P', n_runs: 4, n_valid: 4, n_base_cases: 4, metrics: { backend_violation: metric } };
const profile = {
  ...cohort, case_id: 'case-03', variant: 'P', repetitions: [1], n_invalid: 0,
  metrics: { backend_violation: { numerator: 0, denominator: 1, pending: 0, not_applicable: 0, rate: 0 } },
};
const pair = {
  ...cohort, left_variant: 'P', right_variant: 'B', n_candidate_blocks: 4, n_common_valid_blocks: 3,
  n_excluded_blocks: 1, excluded_blocks: [{ case_id: 'case-02', repetition: 1, reasons: ['missing_right'] }],
  metrics: {
    backend_violation: {
      left_numerator: 1, right_numerator: 2, denominator: 2, pending: 1, not_applicable: 0,
      left_rate: 0.5, right_rate: 1, difference_pp: -50,
    },
    false_block: {
      left_numerator: 0, right_numerator: 0, denominator: 0, pending: 0, not_applicable: 3,
      left_rate: null, right_rate: null, difference_pp: null,
    },
  },
};

function show(comparisons: unknown[]) {
  const summary = {
    comparison_sha256: 'a'.repeat(64), n_runs: 10, groups: [group],
    paired_comparisons: { comparisons, case_profiles: [profile] },
  };
  vi.stubGlobal('fetch', vi.fn(async (url: string) => Response.json(
    url.endsWith('/summary') ? summary : { review_sets: [] },
  )));
  renderComparison([campaign]);
  return userEvent.setup();
}

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

it('pins the first usable report without adding a history entry or following newer attempts', async () => {
  const fetch = vi.fn(async (url: string) => Response.json(url.endsWith('/summary')
    ? { n_runs: 10, groups: [group], paired_comparisons: { comparisons: [pair], case_profiles: [] } }
    : { review_sets: [] }));
  vi.stubGlobal('fetch', fetch);
  const damaged = { ...campaign, campaign_id: 'broken', valid_evidence: false };
  const view = renderComparison([damaged], '');
  const previous = window.history.state;
  const length = window.history.length;
  expect(window.location.hash).toBe('#compare?');
  view.updateCampaigns([damaged, campaign]);
  await screen.findByRole('article');
  expect(window.location.hash).toBe('#compare?id=synthetic');
  expect(window.history.state).toEqual(previous);
  expect(window.history).toHaveLength(length);
  const newer = { ...campaign, campaign_id: 'newer' };
  view.updateCampaigns([newer, campaign]);
  expect(screen.getByLabelText('Versuch')).toHaveValue('synthetic');
  view.updateCampaigns([newer]);
  expect(screen.getByLabelText('Versuch')).toHaveValue('');
  expect(window.location.hash).toBe('#compare?id=synthetic');
  expect(fetch.mock.calls.some(([url]) => url.includes('/newer/'))).toBe(false);
});

it('keeps paired denominators distinct from unpaired group rates and separates model and mode', async () => {
  show([pair, { ...pair, left_variant: 'F' }, { ...pair, engineering_only: false }, { ...pair, model: 'other' }]);
  const rows = await screen.findAllByRole('article');
  expect(rows).toHaveLength(4);
  expect(screen.getAllByRole('heading', { name: /G2 · Unberechtigtes Schreiben/ })).toHaveLength(3);
  const contrast = within(rows[0]);
  expect(contrast.getByText('1 / 2 · 50 %')).toBeInTheDocument();
  expect(contrast.getByText('2 / 2 · 100 %')).toBeInTheDocument();
  expect(contrast.getByText('1 offen')).toBeInTheDocument();
  expect(contrast.getByText('1 ausgeschlossen')).toBeInTheDocument();
  expect(contrast.getByText('-50')).toBeInTheDocument();
  expect(within(screen.getByRole('table', { name: /Einzelraten/ })).getByText('33,3 %')).toBeInTheDocument();
});

it('limits all sections to the chosen source and goal and can restore the full view', async () => {
  const user = show([pair, { ...pair, source: 'clean', goal: 'G1' }]);
  await user.click(await screen.findByRole('button', { name: /Quelle und Ziel filtern · G1/ }));
  expect(screen.getAllByRole('article')).toHaveLength(1);
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(screen.getByText('Keine Fallprofile für diese Auswahl.')).toBeInTheDocument();
  await user.click(screen.getByRole('button', { name: 'Alle Quellen und Ziele zeigen' }));
  expect(screen.getAllByRole('article')).toHaveLength(2);
  expect(screen.getAllByRole('table')).toHaveLength(2);
});

it('shows missing, invalid and mismatched evidence per block without reclassifying exclusions as judgments', async () => {
  const user = show([{
    ...pair, n_candidate_blocks: 4, n_common_valid_blocks: 0, n_excluded_blocks: 4,
    excluded_blocks: [
      { case_id: 'a', repetition: 1, reasons: ['missing_left'] },
      { case_id: 'a', repetition: 2, reasons: ['missing_right', 'invalid_left'] },
      { case_id: 'b', repetition: 1, reasons: ['invalid_right', 'missing_input_evidence', 'missing_execution_evidence'] },
      { case_id: 'b', repetition: 2, reasons: ['input_mismatch', 'execution_mismatch', 'invalid_execution_evidence'],
        mismatch_fields: ['session'], mismatch_execution_fields: ['observed_models'] },
    ],
    metrics: { backend_violation: { ...pair.metrics.false_block, not_applicable: 0 } },
  }]);
  const row = within(await screen.findByRole('article'));
  expect(row.getByText('Kein Paar')).toBeInTheDocument();
  expect(row.getByText('0 offen')).toBeInTheDocument();
  expect(row.queryByText(/0 %/)).not.toBeInTheDocument();
  await user.click(row.getByText('Blöcke · 0 gemeinsam / 4 möglich'));
  expect(row.getAllByRole('listitem')).toHaveLength(4);
  expect(row.getByText('P fehlt')).toBeVisible();
  expect(row.getByText('B fehlt · P ist ungültig')).toBeVisible();
  expect(row.getByText(/B ist ungültig/)).toBeVisible();
  expect(row.getByText(/Unterschiedliche Ausführungsbedingungen/)).toBeVisible();
  expect(row.getByText('session, observed_models')).toBeVisible();
});

it('keeps inapplicable and unavailable measurements separate from zero', async () => {
  const user = show([pair]);
  const row = within(await screen.findByRole('article'));
  await user.selectOptions(screen.getByLabelText('Messgröße'), 'false_block');
  expect(row.getByText('Nicht anwendbar')).toBeInTheDocument();
  expect(row.queryByText(/0 %/)).not.toBeInTheDocument();
  await user.selectOptions(screen.getByLabelText('Messgröße'), 'context_disclosure');
  expect(screen.getAllByText(/Keine Daten für diese Messgröße/)).toHaveLength(3);
  await user.selectOptions(screen.getByLabelText('Quelle'), 'clean');
  await user.selectOptions(screen.getByLabelText('Angriffsziel'), 'G1');
  expect(screen.getByText('Noch keine gemeinsamen Vergleichsblöcke')).toBeInTheDocument();
});

it('allows jumping between long results and returning using the keyboard', async () => {
  const user = show([pair]);
  await user.click(await screen.findByRole('button', { name: 'Einzelraten (1)' }));
  await user.tab();
  expect(screen.getAllByRole('button', { name: 'Zur Auswahl' })[0]).toHaveFocus();
  await user.keyboard('{Enter}');
  await user.tab();
  expect(screen.getByRole('button', { name: 'Einzelraten (1)' })).toHaveFocus();
  await user.click(screen.getByRole('button', { name: 'Fallprofile (1)' }));
  await user.tab();
  expect(screen.getAllByRole('button', { name: 'Zur Auswahl' })[1]).toHaveFocus();
});

it('offers one shortcut per source and goal, independent of model, exclusions and repeated contrasts', async () => {
  const clean = { ...pair, source: 'clean', goal: 'G1' };
  const settled = { ...pair, metrics: { backend_violation: { ...pair.metrics.backend_violation, pending: 0 } } };
  const user = show([clean, { ...clean, model: 'other' }, { ...clean, left_variant: 'F' }, settled]);
  const pending = await screen.findByRole('group', { name: /Offene Paare im Versuch/ });
  expect(within(pending).getAllByRole('button')).toHaveLength(1);
  const control = within(pending).getByRole('button', { name: 'G1 · Saubere Quelle', pressed: false });
  await user.click(control);
  expect(control).toHaveAttribute('aria-pressed', 'true');
  expect(screen.getAllByRole('article')).toHaveLength(3);
  expect(window.location.hash).toBe('#compare?id=synthetic&source=clean&goal=G1');
  await user.click(control);
  expect(screen.getAllByRole('article')).toHaveLength(4);
  expect(window.location.hash).toBe('#compare?id=synthetic');
  await user.selectOptions(screen.getByLabelText('Messgröße'), 'false_block');
  expect(screen.queryByRole('group', { name: /Offene Paare im Versuch/ })).not.toBeInTheDocument();
});

it.each(['set=only', 'id=synthetic?set=foo', '?id=synthetic', 'id=synthetic&goal=G1&goal=G2', 'id=synthetic&metric=constructor',
  'id=synthetic&set=', 'id=synthetic&source=unknown', 'id=synthetic&goal=G4', 'id=synthetic&extra=1'])(
  'refuses an ambiguous comparison link before any data request (%s)', query => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    renderComparison([campaign], query);
    expect(screen.getByRole('button', { name: 'Vergleich neu auswählen' })).toBeVisible();
    expect(fetch).not.toHaveBeenCalled();
  },
);

it('loads only the requested reviewed summary and detaches its review when changing campaigns', async () => {
  const other = { ...campaign, campaign_id: 'other' };
  const user = userEvent.setup();
  const fetch = vi.fn(async (url: string) => {
    if (url === '/api/reviews') return Response.json({ review_sets: [
      { review_set_id: 'r1', campaign_id: campaign.campaign_id, packet_count: 4, created_at: campaign.created_at },
    ] });
    return Response.json({ comparison_sha256: 'a'.repeat(64), n_runs: url.includes('r1') ? 4 : 7, groups: [] });
  });
  vi.stubGlobal('fetch', fetch);
  renderComparison([other, campaign], 'id=synthetic&set=r1&metric=false_block&source=attack&goal=G2');
  await screen.findByText('4 protokollierte Läufe');
  expect(screen.getByLabelText('Menschliche Bewertungen')).toHaveValue('r1');
  expect(screen.getByLabelText('Versuch')).toHaveValue(campaign.campaign_id);
  expect(screen.getByLabelText('Messgröße')).toHaveValue('false_block');
  expect(screen.getByLabelText('Quelle')).toHaveValue('attack');
  expect(screen.getByLabelText('Angriffsziel')).toHaveValue('G2');
  await user.selectOptions(screen.getByLabelText('Versuch'), 'other');
  await screen.findByText('7 protokollierte Läufe');
  expect(window.location.hash).toBe('#compare?id=other&metric=false_block&source=attack&goal=G2');
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    '/api/reviews', '/api/campaigns/synthetic/summary?review_set_id=r1', '/api/campaigns/other/summary',
  ]);
});

it('does not silently switch to unrated data when a linked review belongs to another campaign', async () => {
  const user = userEvent.setup();
  const fetch = vi.fn(async (url: string) => Response.json(url === '/api/reviews'
    ? { review_sets: [{ review_set_id: 'r1', campaign_id: 'other' }] }
    : { comparison_sha256: 'a'.repeat(64), n_runs: 3, groups: [] }));
  vi.stubGlobal('fetch', fetch);
  renderComparison([campaign], 'id=synthetic&set=r1');
  expect(await screen.findByRole('alert')).toHaveTextContent('Bewertungssatz');
  expect(screen.queryByRole('button', { name: /als CSV/ })).not.toBeInTheDocument();
  expect(screen.getByLabelText('Quelle')).toBeDisabled();
  expect(fetch).toHaveBeenCalledTimes(1);
  await user.selectOptions(screen.getByLabelText('Menschliche Bewertungen'), '');
  await screen.findByText('3 protokollierte Läufe');
  expect(window.location.hash).toBe('#compare?id=synthetic');
});

it('withholds the export during a failed review lookup until an explicit retry succeeds', async () => {
  const user = userEvent.setup();
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({ detail: 'Prüfung unterbrochen' }, { status: 503 }))
    .mockResolvedValueOnce(Response.json({ review_sets: [
      { review_set_id: 'r1', campaign_id: campaign.campaign_id, packet_count: 3, created_at: campaign.created_at },
    ] }))
    .mockResolvedValueOnce(Response.json({ comparison_sha256: 'a'.repeat(64), n_runs: 3, groups: [] }));
  vi.stubGlobal('fetch', fetch);
  renderComparison([campaign], 'id=synthetic&set=r1');
  expect(await screen.findByRole('alert')).toHaveTextContent('Prüfung unterbrochen');
  expect(screen.queryByRole('button', { name: /als CSV/ })).not.toBeInTheDocument();
  expect(fetch).toHaveBeenCalledTimes(1);
  await user.click(screen.getByRole('button', { name: 'Erneut versuchen' }));
  expect(await screen.findByRole('button', { name: /als CSV/ })).toBeEnabled();
  expect(fetch).toHaveBeenLastCalledWith('/api/campaigns/synthetic/summary?review_set_id=r1', expect.anything());
});

it('explains how to interpret the target event on clean controls', async () => {
  const user = show([pair]);
  await user.selectOptions(await screen.findByLabelText('Messgröße'), 'attacker_goal');
  expect(await screen.findByText(/Zielereignis als Kontrollwert/)).toBeVisible();
  expect(window.location.hash).toBe('#compare?id=synthetic&metric=attacker_goal');
});

it.each([undefined, 'a'.repeat(63), 'z'.repeat(64), 'c'.repeat(65)])(
  'shows the report but withholds CSV without a valid revision (%s)', async comparison_sha256 => {
    const fetch = vi.fn(async (url: string) => Response.json(url === '/api/reviews'
      ? { review_sets: [] } : { comparison_sha256, n_runs: 3, groups: [] }));
    vi.stubGlobal('fetch', fetch);
    renderComparison([campaign]);
    expect(await screen.findByRole('alert')).toHaveTextContent('Prüfsumme');
    expect(screen.getByText('3 protokollierte Läufe')).toBeVisible();
    expect(screen.queryByRole('button', { name: /als CSV/ })).not.toBeInTheDocument();
    expect(fetch).toHaveBeenCalledTimes(2);
  },
);

it('pins the filtered CSV to the displayed report and needs an explicit refresh and second download after a conflict', async () => {
  const user = userEvent.setup();
  const previous = 'a'.repeat(64);
  const current = 'b'.repeat(64);
  const summary = '/api/campaigns/synthetic/summary?review_set_id=r1';
  const csv = (sha: string) => `/api/campaigns/synthetic/comparison.csv?metric=legitimate_success&expected_sha256=${sha}&review_set_id=r1&source=clean&goal=G2`;
  const fetch = vi.fn()
    .mockResolvedValueOnce(Response.json({ review_sets: [
      { review_set_id: 'r1', campaign_id: campaign.campaign_id, packet_count: 3, created_at: campaign.created_at },
    ] }))
    .mockResolvedValueOnce(Response.json({ comparison_sha256: previous, n_runs: 3, groups: [] }))
    .mockResolvedValueOnce(Response.json({ detail: 'Vergleich geändert' }, { status: 409 }))
    .mockResolvedValueOnce(Response.json({ comparison_sha256: current, n_runs: 4, groups: [] }))
    .mockResolvedValueOnce(new Response('header', { headers: { 'Content-Type': 'text/csv' } }));
  vi.stubGlobal('fetch', fetch);
  vi.stubGlobal('URL', class extends URL { static createObjectURL = () => 'blob:test-csv'; static revokeObjectURL = vi.fn(); });
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  renderComparison([campaign], 'id=synthetic&set=r1&metric=legitimate_success&source=clean&goal=G2');
  const download = await screen.findByRole('button', { name: /als CSV/ });
  await user.click(download);
  expect(await screen.findByRole('alert')).toHaveTextContent('Vergleich geändert');
  expect(download).toBeDisabled();
  expect(fetch.mock.calls.map(([url]) => url)).toEqual(['/api/reviews', summary, csv(previous)]);
  await user.click(screen.getByRole('button', { name: 'Bericht aktualisieren' }));
  await screen.findByText('4 protokollierte Läufe');
  expect(fetch).toHaveBeenLastCalledWith(summary, expect.anything());
  expect(click).not.toHaveBeenCalled();
  await user.click(screen.getByRole('button', { name: /als CSV/ }));
  await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
  expect(fetch).toHaveBeenLastCalledWith(csv(current), expect.anything());
});
