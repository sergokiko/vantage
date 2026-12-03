import path from 'node:path';

import { expect, test } from '@playwright/test';

import { openApp, startSample } from '../support/app';

/** Regenerates the README screenshots: SCREENSHOTS=1 npx playwright test screenshots */
test.skip(!process.env.SCREENSHOTS, 'only when regenerating docs images');

const out = (name: string) => path.resolve(import.meta.dirname, '../../../docs/images', name);

test('docs screenshots', async ({ page }) => {
  test.setTimeout(400_000);
  await openApp(page);
  await page.waitForTimeout(3_000);
  await page.screenshot({ path: out('01-start.png') });

  await startSample(page, 'photo-gps');
  await expect(page.getByTestId('result')).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(3_500);
  await page.screenshot({ path: out('02-photo-located.png') });

  await page.getByRole('button', { name: 'View from drone' }).click();
  await page.waitForTimeout(2_500);
  await page.screenshot({ path: out('03-view-from-drone.png') });
  await page.keyboard.press('Escape');

  await page.getByRole('button', { name: /New/ }).click();
  await startSample(page, 'photo-plain');
  const prompt = page.getByTestId('region-prompt');
  await expect(prompt).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(3_000);
  const map = page.getByTestId('map');
  const box = (await map.boundingBox())!;
  await map.click({ position: { x: box.width * 0.62, y: box.height * 0.5 } });
  await page.waitForTimeout(500);
  await page.screenshot({ path: out('04-drop-a-pin.png') });
  await prompt.getByRole('button', { name: 'Search here' }).click();
  await expect(page.getByTestId('result')).toBeVisible({ timeout: 150_000 });
  await page.waitForTimeout(3_500);
  await page.screenshot({ path: out('05-auto-matched.png') });
  await page.getByRole('button', { name: /Why this pose/ }).click();
  await page.getByRole('tab', { name: 'Matches' }).click();
  await page.waitForTimeout(1_000);
  await page.screenshot({ path: out('06-why-this-pose.png') });
  await page.keyboard.press('Escape');

  await page.getByRole('button', { name: /New/ }).click();
  await startSample(page, 'video-srt');
  await expect(page.getByTestId('flight-dock')).toBeVisible({ timeout: 60_000 });
  await page.waitForTimeout(3_500);
  await page.getByTestId('flight-dock').getByRole('button', { name: 'Play' }).click();
  await page.waitForTimeout(2_500);
  await page.screenshot({ path: out('07-flight-track.png') });
});
