import { expect, test } from '@playwright/test';
import { audit, noPageOverflow } from './helpers';

test('planning shows achievable pairs without starting any campaign', async ({ page }, testInfo) => {
  const writes: string[] = [];
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().endsWith('/api/campaigns')) writes.push(request.url());
  });
  await page.goto('/#campaigns?new=1');
  const preview = page.getByRole('complementary', { name: 'Versuchsplan' });
  await page.getByRole('button', { name: 'Je ein Fall pro Ziel' }).click();
  await expect(preview.getByRole('listitem')).toHaveCount(4);
  await expect(preview.getByRole('listitem').first()).toContainText('6 mögliche Paare');
  await page.getByRole('button', { name: 'Alle Fälle', exact: true }).click();
  await expect(preview.getByRole('listitem').last()).toContainText('24 mögliche Paare');
  await expect(preview.locator('strong')).toContainText('96 Läufe');
  await noPageOverflow(page);
  await page.setViewportSize({ width: 320, height: 780 });
  await page.getByRole('combobox', { name: 'Farbschema' }).selectOption('dark');
  await page.getByRole('button', { name: 'Nur saubere Quelle' }).click();
  await expect(preview.getByText(/Nur Kontrollaufgaben/)).toBeVisible();
  await expect(preview.locator('strong')).toContainText('48 Läufe');
  await noPageOverflow(page);
  await audit(page, testInfo, 'plan-mobile-dark');
  expect(writes).toEqual([]);
});
