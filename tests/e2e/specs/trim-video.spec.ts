import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { expect, test, type Page } from '@playwright/test';

import { openApp } from '../support/app';

const DEMO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../../apps/server/var/e2e/demo');

/** Ends the chosen part 5 s earlier: the end handle is a slider, Shift+Arrow moves it by 1 s. */
async function trimEnd(page: Page) {
  const end = page.getByTestId('trim-workspace').getByRole('slider', { name: 'End of the flight' });
  await end.focus();
  for (let i = 0; i < 5; i++) await end.press('Shift+ArrowLeft');
}

test('a video is trimmed to one flight, and only that part is located', async ({ page }) => {
  await openApp(page);
  await page.getByTestId('file-input').setInputFiles([
    path.join(DEMO, 'DJI_0002.MP4'),
    path.join(DEMO, 'DJI_0002.SRT'),
  ]);
  const trimmer = page.getByTestId('trim-workspace');
  await expect(trimmer).toBeVisible();
  await expect(trimmer).toContainText('Choose one flight');

  // A browser that can decode the video trims it before the upload; one that cannot (Chromium
  // without H.264) uploads it whole and the server asks, with the same trimmer.
  const readable = await page
    .getByTestId('chosen-part')
    .filter({ hasText: 'Whole video' })
    .waitFor({ timeout: 5_000 })
    .then(() => true)
    .catch(() => false);
  if (readable) {
    await trimEnd(page);
    await expect(page.getByTestId('chosen-part')).toContainText('Flight 0:00–0:07');
    await page.getByRole('button', { name: /Locate the camera/ }).click();
  } else {
    await page.getByRole('button', { name: /Locate the camera/ }).click();
    await expect(trimmer.getByRole('button', { name: /Locate this flight/ })).toBeVisible({ timeout: 30_000 });
    await expect(trimmer.getByTestId('trim-summary')).toContainText('The whole video (0:12)');
    await trimEnd(page);
    await expect(trimmer.getByTestId('trim-summary')).toContainText('Locating 0:00–0:07');
    await trimmer.getByRole('button', { name: /Locate this flight/ }).click();
  }

  await expect(page.getByTestId('result')).toBeVisible({ timeout: 60_000 });
  const positions = Number(/(\d+) positions/.exec((await page.getByTestId('result').textContent()) ?? '')?.[1]);
  expect(positions).toBeGreaterThan(60); // about 7 of the video's 12 s, at 10 per second
  expect(positions).toBeLessThan(80);
});
