import { expect, test } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { audit, noPageOverflow, startCampaign } from './helpers';

test('a paired group scopes the rates, profiles and exported rows together', async ({ page }, testInfo) => {
  await page.goto('/');
  await startCampaign(page);
  await page.getByRole('button', { name: 'Vergleichen', exact: true }).click();
  const focus = page.getByRole('button', { name: /Quelle und Ziel filtern.*Manipulierte Quelle/ });
  await expect(focus).toBeVisible();
  await focus.click();
  await page.screenshot({ path: testInfo.outputPath('desktop-comparison.png') });
  const goal = await page.getByLabel('Angriffsziel', { exact: true }).inputValue();
  expect(goal).toMatch(/^G[123]$/);
  await expect(page.getByLabel('Quelle', { exact: true })).toHaveValue('attack');
  await expect(page.getByRole('article')).toHaveCount(4);
  await expect(page.getByRole('table', { name: /^Einzelraten/ }).locator('tbody tr')).toHaveCount(4);
  await expect(page.getByRole('table', { name: /^Fallprofile/ }).locator('tbody tr')).toHaveCount(4);
  const downloadPromise = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Gefilterten Vergleich als CSV' }).click();
  const csv = await readFile(await (await downloadPromise).path(), 'utf8');
  const records = csv.trim().split(/\r?\n/).slice(1);
  expect(records).toHaveLength(12);
  for (const record of records) expect(record).toContain(`,attack,${goal},`);

  await page.getByRole('combobox', { name: 'Farbschema', exact: true }).selectOption('dark');
  await page.setViewportSize({ width: 320, height: 800 });
  await page.getByLabel('Messgröße', { exact: true }).selectOption('false_block');
  const pair = page.getByRole('article', { name: 'F − B', exact: true });
  await expect(pair.getByText('Nicht anwendbar', { exact: true })).toBeVisible();
  await pair.locator('summary').click();
  await expect(pair.getByText(/Für die Messgröße auswertbare Blöcke/)).toBeVisible();
  await noPageOverflow(page);
  await pair.screenshot({ path: testInfo.outputPath('narrow-comparison.png') });
  await audit(page, testInfo, 'paired-comparison-dark');
  await page.getByRole('button', { name: 'Alle Quellen und Ziele zeigen' }).click();
  await expect(page.getByRole('article')).toHaveCount(8);
});
