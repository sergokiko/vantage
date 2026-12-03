import { expect, type Locator, type Page, test } from '@playwright/test';

import { openApp } from '../support/app';

interface Point {
  x: number;
  y: number;
}

async function middle(target: Locator): Promise<Point> {
  const box = await target.boundingBox();
  if (!box) throw new Error('not on screen');
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

async function topOf(target: Locator): Promise<number> {
  const box = await target.boundingBox();
  if (!box) throw new Error('not on screen');
  return box.y;
}

/** The points of a steady drag, one per frame, as a finger or a mouse reports them. */
function stepsBetween(from: Point, to: Point, steps: number): Point[] {
  return Array.from({ length: steps }, (_, i) => ({
    x: from.x + ((to.x - from.x) * (i + 1)) / steps,
    y: from.y + ((to.y - from.y) * (i + 1)) / steps,
  }));
}

/** A finger drag through Chrome's real touch input, so `touch-action` applies as it does on a phone. */
async function swipe(page: Page, from: Point, to: Point, steps = 12): Promise<void> {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [from] });
  for (const point of stepsBetween(from, to, steps)) {
    await page.waitForTimeout(16);
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [point] });
  }
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await cdp.detach();
}

async function mouseDrag(page: Page, from: Point, to: Point, steps = 12): Promise<void> {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  for (const point of stepsBetween(from, to, steps)) {
    await page.waitForTimeout(16);
    await page.mouse.move(point.x, point.y);
  }
  await page.mouse.up();
}

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('the panel is pulled down by its grabber or tapped away, and swiped back up', async ({ page }) => {
    await openApp(page);
    const panel = page.getByTestId('panel');
    const tab = page.getByTestId('panel-tab');
    const grabber = page.getByRole('button', { name: 'Hide panel' });
    const top = await topOf(panel);
    const at = await middle(grabber);

    // a short, slow pull: the panel springs back
    await swipe(page, at, { x: at.x, y: at.y + 40 }, 20);
    await expect.poll(async () => Math.abs((await topOf(panel)) - top)).toBeLessThan(1);
    await expect(tab).toBeHidden();

    // a long pull puts it away; the tab says what is going on
    await swipe(page, at, { x: at.x, y: at.y + 220 });
    await expect(tab).toContainText('Find where it was shot');
    await expect(panel).toBeHidden();

    // a swipe up on the tab brings it back
    const tabAt = await middle(tab);
    await swipe(page, tabAt, { x: tabAt.x, y: tabAt.y - 120 });
    await expect(panel).toBeVisible();

    // a tap on the grabber still puts it away, and a tap on the tab brings it back
    await grabber.tap();
    await expect(tab).toBeVisible();
    await tab.tap();
    await expect(panel).toBeVisible();
  });
});

test.describe('in a narrow window with a mouse', () => {
  test.use({ viewport: { width: 600, height: 900 } });

  test('a drag on the grabber is not taken for a click', async ({ page }) => {
    await openApp(page);
    const panel = page.getByTestId('panel');
    const tab = page.getByTestId('panel-tab');
    const top = await topOf(panel);
    const at = await middle(page.getByRole('button', { name: 'Hide panel' }));

    // too short to put it away: it springs back, and the click that ends the drag does nothing
    await mouseDrag(page, at, { x: at.x, y: at.y + 40 }, 20);
    await expect.poll(async () => Math.abs((await topOf(panel)) - top)).toBeLessThan(1);
    await expect(tab).toBeHidden();

    // far enough: it goes away
    await mouseDrag(page, at, { x: at.x, y: at.y + 220 });
    await expect(tab).toBeVisible();

    // and a plain click on the tab brings it back
    await tab.click();
    await expect(panel).toBeVisible();
  });
});
