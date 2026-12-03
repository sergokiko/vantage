import { expect, test } from '@playwright/test';

import { openApp, startSample } from '../support/app';

test('a drone video with its flight log becomes a path synced to playback', async ({ page }) => {
  await openApp(page);
  await startSample(page, 'video-srt');

  await expect(page.getByTestId('result')).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId('confidence')).toContainText('From flight telemetry');
  await expect(page.getByTestId('result')).toContainText('120 positions');

  const dock = page.getByTestId('flight-dock');
  await expect(dock).toBeVisible();
  await dock.getByRole('button', { name: 'Play' }).click();
  await expect(dock).not.toContainText('0:00 / ', { timeout: 10_000 });
  await dock.getByRole('button', { name: /Ride along/ }).click();
  await expect(page.getByTestId('compact-panel')).toBeVisible();
});
