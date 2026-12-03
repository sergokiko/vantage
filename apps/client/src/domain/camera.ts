/**
 * Camera geometry for display: the view frustum, and fitting a photo exactly over
 * the 3D map ("view from drone").
 *
 * Orientation comes from the server as ECEF direction/up vectors (OpenCV camera:
 * x right, y down, z forward), so no Euler-angle convention is re-derived here.
 */
import type { Pose, Vec3 } from './model';
import { add, cross, normalize, scale } from './vec';

const DEG = Math.PI / 180;

export interface CameraBasis {
  position: Vec3;
  forward: Vec3;
  up: Vec3;
  right: Vec3;
}

export function basis(pose: Pose): CameraBasis {
  const forward = normalize(pose.direction);
  const up = normalize(pose.up);
  // OpenCV: x = y × z with y = -up, so right = forward × up.
  const right = normalize(cross(forward, up));
  return { position: pose.ecef, forward, up, right };
}

/** ECEF points where the four image corners' rays reach `distance` metres (TL, TR, BR, BL). */
export function frustumCorners(pose: Pose, distance: number): [Vec3, Vec3, Vec3, Vec3] {
  const b = basis(pose);
  const tx = Math.tan((pose.hfov * DEG) / 2);
  const ty = Math.tan((pose.vfov * DEG) / 2);
  const corner = (sx: number, sy: number): Vec3 =>
    add(
      b.position,
      scale(normalize(add(add(b.forward, scale(b.right, sx * tx)), scale(b.up, sy * ty))), distance),
    );
  return [corner(-1, 1), corner(1, 1), corner(1, -1), corner(-1, -1)];
}

export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface DroneViewFit {
  /** Cesium PerspectiveFrustum.fov (radians): horizontal if the canvas is wider than tall, else vertical. */
  cesiumFov: number;
  /** Where the photo must sit on the canvas (CSS pixels) to line up with the rendered view. */
  photoRect: Rect;
}

/**
 * Letterbox the photo inside the canvas and choose the map camera's FOV so that the
 * photo's own field of view covers exactly that rectangle.
 */
export function fitDroneView(canvasWidth: number, canvasHeight: number, pose: Pose): DroneViewFit {
  const canvasAspect = canvasWidth / canvasHeight;
  const photoAspect = pose.imageWidth / pose.imageHeight;
  const tanH = Math.tan((pose.hfov * DEG) / 2);
  const tanV = Math.tan((pose.vfov * DEG) / 2);
  let width: number;
  let height: number;
  let canvasTanH: number;
  let canvasTanV: number;
  if (canvasAspect > photoAspect) {
    height = canvasHeight;
    width = height * photoAspect;
    canvasTanV = tanV;
    canvasTanH = tanV * canvasAspect;
  } else {
    width = canvasWidth;
    height = width / photoAspect;
    canvasTanH = tanH;
    canvasTanV = tanH / canvasAspect;
  }
  const cesiumFov = 2 * Math.atan(canvasAspect >= 1 ? canvasTanH : canvasTanV);
  return {
    cesiumFov,
    photoRect: { x: (canvasWidth - width) / 2, y: (canvasHeight - height) / 2, width, height },
  };
}
