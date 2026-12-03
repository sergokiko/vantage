/**
 * Choosing one flight out of a video: the trimmer's arithmetic, free of the DOM.
 *
 * Videos are often montages of several flights. The user drags a start and an end handle along
 * the video; only that part is located. The server takes the part as `{startS, endS}`, with
 * `endS: null` meaning "to the end of the video".
 */
import type { Clip } from './model';

/** A part of a video, in seconds. */
export interface Span {
  start: number;
  end: number;
}

export type Handle = 'start' | 'end';

/** The server refuses shorter parts: too few frames to locate. */
export const MIN_CLIP_S = 2;

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

export function wholeVideo(duration: number): Span {
  return { start: 0, end: duration };
}

/** Moves one handle to `t`, inside the video and at least MIN_CLIP_S from the other handle. */
export function moveHandle(span: Span, handle: Handle, t: number, duration: number): Span {
  const gap = Math.min(MIN_CLIP_S, duration);
  if (handle === 'start') return { start: clamp(t, 0, Math.max(0, span.end - gap)), end: span.end };
  return { start: span.start, end: clamp(t, Math.min(duration, span.start + gap), duration) };
}

/** The time under a point `x` pixels into a track `width` pixels wide. */
export function timeAt(x: number, width: number, duration: number): number {
  return width > 0 ? clamp((x / width) * duration, 0, duration) : 0;
}

/** Where `t` lies along the video, 0..1. */
export function fractionOf(t: number, duration: number): number {
  return duration > 0 ? clamp(t / duration, 0, 1) : 0;
}

/** The middle of each of `count` equal slots of the video: when to grab the filmstrip's frames. */
export function filmstripTimes(duration: number, count: number): number[] {
  if (duration <= 0 || count <= 0) return [];
  return Array.from({ length: count }, (_, i) => ((i + 0.5) * duration) / count);
}

/** "1:05", or "1:05.3" while dragging a handle; rounded to the nearest second (or tenth). */
export function formatClock(t: number, precise = false): string {
  const step = precise ? 10 : 1;
  const total = Math.round(Math.max(0, t) * step) / step; // round first: 59.97 s is 1:00.0, not 0:60.0
  const minutes = Math.floor(total / 60);
  const seconds = total - minutes * 60;
  const shown = precise ? seconds.toFixed(1).padStart(4, '0') : String(Math.round(seconds)).padStart(2, '0');
  return `${minutes}:${shown}`;
}

/** A handle this close to either end of the video counts as being at the end. */
const AT_END_S = 0.05;

export function isWholeVideo(span: Span, duration: number): boolean {
  return span.start <= AT_END_S && span.end >= duration - AT_END_S;
}

/** The trimmer's one-line summary of the part that will be located. */
export function spanSummary(span: Span | null, duration: number | null): string {
  if (!span || !duration) return 'Loading the video…';
  return isWholeVideo(span, duration)
    ? `The whole video (${formatClock(duration)}) will be located.`
    : `Locating ${formatClock(span.start)}–${formatClock(span.end)}, ${(span.end - span.start).toFixed(0)} s of ${formatClock(duration)}.`;
}

/** The part as the server takes it: a handle at the very end means "to the end". */
export function toClip(span: Span, duration: number): Clip {
  return { startS: round(span.start), endS: span.end >= duration - AT_END_S ? null : round(span.end) };
}

/** A part the server suggested (or chose), on a video this long; the whole video if none. */
export function fromClip(clip: Clip | null | undefined, duration: number): Span {
  if (!clip) return wholeVideo(duration);
  return { start: clamp(clip.startS, 0, duration), end: clamp(clip.endS ?? duration, 0, duration) };
}

/** The take a time falls in, if takes are known. */
export function takeAt(takes: readonly (readonly [number, number])[], t: number): number {
  return takes.findIndex(([a, b]) => t >= a && t < b);
}

/** Whether a span is exactly one of the takes (to highlight it). */
export function isTake(span: Span, take: readonly [number, number]): boolean {
  return Math.abs(span.start - take[0]) < 0.05 && Math.abs(span.end - take[1]) < 0.05;
}

/**
 * What the flight player shows: the chosen part of the video, or all of it when none was chosen.
 * `videoDuration` is 0 until the browser knows it; the located track's last moment is a lower bound.
 */
export function playbackWindow(
  clip: Clip | null | undefined,
  videoDuration: number,
  lastSampleT: number,
): Span {
  const end = Math.max(videoDuration, lastSampleT);
  if (!clip) return { start: 0, end };
  // A chosen end was checked against the video by the server; only "to the end" needs its length.
  return { start: clip.startS, end: Math.max(clip.startS, clip.endS ?? end) };
}

/** Stretches [from, to] cut to a window, dropping those outside it. */
export function within(spans: readonly (readonly [number, number])[], window: Span): Array<[number, number]> {
  return spans.flatMap(([from, to]) => {
    const a = Math.max(from, window.start);
    const b = Math.min(to, window.end);
    return b > a ? [[a, b] as [number, number]] : [];
  });
}

const round = (t: number) => Math.round(t * 100) / 100;
