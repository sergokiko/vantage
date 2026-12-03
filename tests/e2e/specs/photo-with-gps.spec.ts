import { expect, test } from '@playwright/test';

import { openApp, startSample, truthError } from '../support/app';

test('a DJI photo is located from its metadata and can be viewed from the drone', async ({ page }) => {
  await openApp(page);
  await startSample(page, 'photo-gps');

  const result = page.getByTestId('result');
  await expect(result).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId('confidence')).toContainText('From GPS metadata');
  await expect(result).toContainText('36° NE');
  const err = await truthError(page);
  expect(err.horizontal).toBeLessThan(0.5);
  expect(err.vertical).toBeLessThan(0.5);

  await page.getByRole('button', { name: 'View from drone' }).click();
  await expect(page.getByTestId('drone-view')).toBeVisible();
  await expect(page.getByTestId('compact-panel')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('result')).toBeVisible();
});
