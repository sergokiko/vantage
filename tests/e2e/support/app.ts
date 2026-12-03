import { expect, type Page } from '@playwright/test';

/** Waits until Cesium has drawn the synthetic city (WebGL in software is slow to start). */
export async function openApp(page: Page): Promise<void> {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Find where it was shot' })).toBeVisible();
  await expect(page.locator('.cesium-widget canvas')).toBeVisible({ timeout: 60_000 });
}

export async function startSample(page: Page, id: 'photo-gps' | 'photo-plain' | 'video-srt'): Promise<void> {
  await page.getByTestId(`sample-${id}`).click();
  await expect(page).toHaveURL(/\?job=job_[0-9a-f]{16}/);
}

/** Metres from the "Demo ground truth: X m horizontal, Y m vertical" line. */
export async function truthError(page: Page): Promise<{ horizontal: number; vertical: number }> {
  const text = (await page.getByTestId('truth-error').textContent()) ?? '';
  const m = /([\d.]+) m horizontal, ([\d.]+) m\s*vertical/.exec(text);
  if (!m) throw new Error(`unexpected ground-truth text: ${text}`);
  return { horizontal: Number(m[1]), vertical: Number(m[2]) };
}
