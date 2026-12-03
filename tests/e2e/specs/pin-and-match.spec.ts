import { expect, test } from '@playwright/test';

import { openApp, startSample, truthError } from '../support/app';

test('a photo without metadata is found by matching it to the 3D city after a rough pin', async ({ page }) => {
  await openApp(page);
  await startSample(page, 'photo-plain');

  const prompt = page.getByTestId('region-prompt');
  await expect(prompt).toBeVisible({ timeout: 60_000 });
  await expect(prompt.getByRole('button', { name: /Click the map/ })).toBeVisible();

  // Drop the pin near the middle of the city, where the photo looks.
  const map = page.getByTestId('map');
  const box = (await map.boundingBox())!;
  await page.waitForTimeout(2_500); // let the camera settle over the city
  await map.click({ position: { x: box.width * 0.62, y: box.height * 0.5 } });
  await prompt.getByRole('button', { name: 'Search here' }).click();

  await expect(page.getByTestId('result')).toBeVisible({ timeout: 150_000 });
  await expect(page.getByTestId('confidence')).toContainText('Found automatically');
  const err = await truthError(page);
  expect(err.horizontal).toBeLessThan(8);
  expect(err.vertical).toBeLessThan(8);
  await expect(page.getByRole('button', { name: /Why this pose/ })).toBeVisible();
});
