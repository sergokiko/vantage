/**
 * Flight-track playback: the camera pose at any video time, between samples.
 * An edited video is several takes filmed in different places; `track.breaks` marks where
 * each take starts. Poses are interpolated within a take, never across a cut.
 */
import type { Estimate, FlightTrack, Pose, Vec3 } from './model';
import { cross, dot, haversineM, lerp, normalize } from './vec';

export interface TrackPoint {
  pose: Pose;
  /** Index of the sample at or before `t` (for showing its confidence). */
  index: number;
  /** True when `t` falls outside every located take: the pose is only the nearest known one. */
  gap: boolean;
}

function sampleTime(s: Estimate): number {
  return s.t ?? 0;
}

/** Sample index ranges `[start, end)` of the takes, in time order. */
export function segments(track: FlightTrack): Array<[number, number]> {
  const edges = [0, ...track.breaks, track.samples.length];
  const out: Array<[number, number]> = [];
  for (let k = 1; k < edges.length; k++) {
    if (edges[k]! > edges[k - 1]!) out.push([edges[k - 1]!, edges[k]!]);
  }
  return out;
}

/** The samples of each take. */
export function takes(track: FlightTrack): Estimate[][] {
  return segments(track).map(([a, b]) => track.samples.slice(a, b));
}

/** Video time spans `[from, to]` in which the camera was located, one per take. */
export function coveredSpans(track: FlightTrack): Array<[number, number]> {
  return segments(track).map(([a, b]) => [sampleTime(track.samples[a]!), sampleTime(track.samples[b - 1]!)]);
}

/**
 * The take playing at `time` (or the nearest one) as a track of its own: for framing the map on
 * one place rather than on every place an edited video visits.
 */
export function takeNear(track: FlightTrack, time: number): FlightTrack {
  const segs = segments(track);
  if (segs.length <= 1) return track;
  const spans = coveredSpans(track);
  let best = 0;
  let bestGap = Number.POSITIVE_INFINITY;
  spans.forEach(([from, to], k) => {
    const gap = time < from ? from - time : time > to ? time - to : 0;
    if (gap < bestGap) {
      bestGap = gap;
      best = k;
    }
  });
  const [start, end] = segs[best]!;
  const samples = track.samples.slice(start, end);
  let lengthM = 0;
  for (let i = 1; i < samples.length; i++) {
    lengthM += haversineM(samples[i - 1]!.pose.position, samples[i]!.pose.position);
  }
  return {
    samples,
    breaks: [],
    durationS: sampleTime(samples[samples.length - 1]!) - sampleTime(samples[0]!),
    lengthM,
  };
}

/** Binary search: last sample index with t <= time (clamped to the track). */
export function indexAt(track: FlightTrack, time: number): number {
  const samples = track.samples;
  if (samples.length === 0) return -1;
  let lo = 0;
  let hi = samples.length - 1;
  if (time <= sampleTime(samples[0]!)) return 0;
  if (time >= sampleTime(samples[hi]!)) return hi;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (sampleTime(samples[mid]!) <= time) lo = mid;
    else hi = mid;
  }
  return lo;
}

/** Re-orthogonalise an interpolated direction/up pair. */
function orthonormal(direction: Vec3, up: Vec3): [Vec3, Vec3] {
  const d = normalize(direction);
  const right = normalize(cross(d, up));
  return [d, normalize(cross(right, d))];
}

/** Frames are sampled about every 0.5 s: just past the track's ends is still the same flight. */
const HOLD_AT_ENDS_S = 0.6;

export function poseAt(track: FlightTrack, time: number): TrackPoint | null {
  const i = indexAt(track, time);
  if (i < 0) return null;
  const a = track.samples[i]!;
  const last = track.samples.length - 1;
  const cutAfter = i === last || track.breaks.includes(i + 1);
  if (cutAfter || time <= sampleTime(a)) {
    // Past a cut the camera jumped; past the very end (or before the start) it is held a moment.
    const hold = i === last ? HOLD_AT_ENDS_S : 0;
    const outside =
      time < sampleTime(track.samples[0]!) - HOLD_AT_ENDS_S || (cutAfter && time > sampleTime(a) + hold);
    return { pose: a.pose, index: i, gap: outside };
  }
  const b = track.samples[i + 1]!;
  const span = sampleTime(b) - sampleTime(a);
  const f = span > 0 ? Math.min(1, Math.max(0, (time - sampleTime(a)) / span)) : 0;
  if (f === 0) return { pose: a.pose, index: i, gap: false };
  const [direction, up] = orthonormal(
    lerp(a.pose.direction, b.pose.direction, f),
    lerp(a.pose.up, b.pose.up, f),
  );
  const pose: Pose = {
    ...a.pose,
    ecef: lerp(a.pose.ecef, b.pose.ecef, f) as Pose['ecef'],
    direction: direction as Pose['direction'],
    up: up as Pose['up'],
    position: {
      lat: a.pose.position.lat + (b.pose.position.lat - a.pose.position.lat) * f,
      lon: a.pose.position.lon + (b.pose.position.lon - a.pose.position.lon) * f,
      height: a.pose.position.height + (b.pose.position.height - a.pose.position.height) * f,
    },
    heading: a.pose.heading + angleDelta(a.pose.heading, b.pose.heading) * f,
  };
  return { pose, index: i, gap: false };
}

function angleDelta(from: number, to: number): number {
  return ((((to - from) % 360) + 540) % 360) - 180;
}

/** Cosine of the angle between two samples' view directions (for detecting jumps). */
export function directionAgreement(a: Pose, b: Pose): number {
  return dot(normalize(a.direction), normalize(b.direction));
}
