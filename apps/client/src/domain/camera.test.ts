import { makePose } from './__mock__/fixtures';
import { basis, fitDroneView, frustumCorners } from './camera';
import { dot, norm, sub } from './vec';

describe('camera basis', () => {
  it('derives a right-handed basis from direction and up', () => {
    const b = basis(makePose({ ecef: [0, 0, 0], direction: [0, 1, 0], up: [0, 0, 1] }));
    expect(b.right).toEqual([1, 0, 0]);
    expect(dot(b.right, b.forward)).toBe(0);
  });
});

describe('frustumCorners', () => {
  it('spreads the corners by the field of view, top-left first', () => {
    const pose = makePose({ ecef: [0, 0, 0], direction: [0, 1, 0], up: [0, 0, 1], hfov: 90, vfov: 90 });
    const [tl, tr, br, bl] = frustumCorners(pose, 10);
    for (const c of [tl, tr, br, bl]) expect(norm(c)).toBeCloseTo(10);
    expect(tl[0]).toBeLessThan(0);
    expect(tl[2]).toBeGreaterThan(0);
    expect(tr[0]).toBeGreaterThan(0);
    expect(br[2]).toBeLessThan(0);
    // 90° FOV: each corner ray is 45° off-axis in both directions
    expect(tl[0]).toBeCloseTo(-10 / Math.sqrt(3));
    expect(norm(sub(tl, tr))).toBeCloseTo(2 * (10 / Math.sqrt(3)));
    expect(bl[1]).toBeCloseTo(10 / Math.sqrt(3));
  });
});

describe('fitDroneView', () => {
  const pose = makePose({
    hfov: (2 * (Math.atan(4 / 3) * 180)) / Math.PI,
    vfov: 90,
    imageWidth: 4000,
    imageHeight: 3000,
  });

  it('letterboxes a 4:3 photo inside a wide canvas, filling its height', () => {
    const fit = fitDroneView(1600, 900, pose);
    expect(fit.photoRect).toEqual({ x: 200, y: 0, width: 1200, height: 900 });
    // canvas is wider than tall → Cesium fov is horizontal: tan = tan(vfov/2) * aspect
    expect(Math.tan(fit.cesiumFov / 2)).toBeCloseTo(1 * (1600 / 900));
  });

  it('fills the width of a tall canvas and uses a vertical fov', () => {
    const fit = fitDroneView(600, 1000, pose);
    expect(fit.photoRect.width).toBe(600);
    expect(fit.photoRect.height).toBeCloseTo(450);
    expect(fit.photoRect.y).toBeCloseTo(275);
    expect(Math.tan(fit.cesiumFov / 2)).toBeCloseTo(4 / 3 / 0.6);
  });

  it('matches exactly when aspect ratios agree', () => {
    const fit = fitDroneView(800, 600, pose);
    expect(fit.photoRect).toEqual({ x: 0, y: 0, width: 800, height: 600 });
    expect((fit.cesiumFov * 180) / Math.PI).toBeCloseTo(pose.hfov);
  });
});
