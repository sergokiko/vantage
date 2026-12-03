import { ChevronLeft, ChevronRight, Pause, Play } from 'lucide-react';
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react';

import { cn } from '@/core/format';
import { formatClock, fractionOf, isTake, moveHandle, timeAt, type Handle, type Span } from '@/domain/clip';

import { LatestSeek } from './latestSeek';
import { useFilmstrip } from './useFilmstrip';

const FILMSTRIP_FRAMES = 10;
const NUDGE: Record<string, number> = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 };

export interface VideoTrimmerProps {
  src: string;
  /** Known length (from the server), or null until the preview reports it. */
  duration: number | null;
  span: Span | null;
  onSpanChange(span: Span): void;
  onDuration?(duration: number): void;
  /** Continuous takes found between cuts: marked on the strip, and one click selects one. */
  takes?: readonly (readonly [number, number])[];
}

/**
 * Trim a video to one flight, like a phone's video editor: a filmstrip of the whole video with a
 * start and an end handle. While a handle is dragged, the preview and a bubble above the handle
 * show the frame under it, so the cut can be put exactly where the flight starts or ends.
 */
export function VideoTrimmer({
  src,
  duration: known,
  span,
  onSpanChange,
  onDuration,
  takes = [],
}: VideoTrimmerProps) {
  const video = useRef<HTMLVideoElement | null>(null);
  const track = useRef<HTMLDivElement>(null);
  const bubble = useRef<HTMLCanvasElement>(null);
  const grabOffset = useRef(0); // pointer minus the handle's edge, so a grabbed handle does not jump
  const [seeker] = useState(() => new LatestSeek());
  useEffect(() => {
    seeker.whenShown((v) => {
      const canvas = bubble.current;
      canvas?.getContext('2d')?.drawImage(v, 0, 0, canvas.width, canvas.height);
    });
  }, [seeker]);
  const [reported, setReported] = useState<number | null>(null);
  const duration = known ?? reported;
  const [active, setActive] = useState<Handle | null>(null);
  const [playhead, setPlayhead] = useState(0);
  const [playing, setPlaying] = useState(false);
  const frames = useFilmstrip(src, duration, FILMSTRIP_FRAMES);

  const move = (handle: Handle, t: number) => {
    if (!span || !duration) return;
    const next = moveHandle(span, handle, t, duration);
    onSpanChange(next);
    seeker.seek(handle === 'start' ? next.start : next.end);
  };

  const pointerTime = (clientX: number, offset = 0) => {
    const box = track.current?.getBoundingClientRect();
    return box && duration ? timeAt(clientX - offset - box.left, box.width, duration) : 0;
  };

  const onGrab = (handle: Handle, e: PointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    const box = track.current?.getBoundingClientRect();
    if (box && span && duration) {
      const edge = fractionOf(handle === 'start' ? span.start : span.end, duration) * box.width;
      grabOffset.current = e.clientX - box.left - edge;
    }
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      // not every environment captures pointers (tests); dragging still follows the pointer
    }
    video.current?.pause();
    setActive(handle);
  };

  const onDrag = (handle: Handle, e: PointerEvent<HTMLDivElement>) => {
    if (active === handle) move(handle, pointerTime(e.clientX, grabOffset.current));
  };

  const onNudge = (handle: Handle, e: KeyboardEvent<HTMLDivElement>) => {
    if (!span || !duration) return;
    const at = handle === 'start' ? span.start : span.end;
    const direction = NUDGE[e.key];
    const t =
      direction !== undefined
        ? at + direction * (e.shiftKey ? 1 : 0.1)
        : e.key === 'Home'
          ? 0
          : e.key === 'End'
            ? duration
            : null;
    if (t === null) return;
    e.preventDefault();
    move(handle, t);
  };

  const togglePlay = () => {
    const v = video.current;
    if (!v || !span) return;
    if (!v.paused) {
      v.pause();
      return;
    }
    if (v.currentTime < span.start || v.currentTime >= span.end - 0.1) v.currentTime = span.start;
    void v.play().catch(() => setPlaying(false));
  };

  const onTimeUpdate = () => {
    const v = video.current;
    if (!v) return;
    setPlayhead(v.currentTime);
    if (span && !v.paused && v.currentTime >= span.end) v.pause();
  };

  const startAt = span && duration ? fractionOf(span.start, duration) : 0;
  const endAt = span && duration ? fractionOf(span.end, duration) : 1;
  const activeTime = active && span ? (active === 'start' ? span.start : span.end) : null;

  return (
    <div className="flex flex-col gap-3" data-testid="video-trimmer">
      <div className="relative overflow-hidden rounded-xl bg-black ring-1 ring-white/10">
        <video
          ref={(el) => {
            video.current = el;
            seeker.attach(el);
          }}
          src={src}
          muted
          playsInline
          preload="auto"
          className="aspect-video w-full object-contain"
          data-testid="trim-preview"
          onLoadedMetadata={(e) => {
            const d = e.currentTarget.duration;
            if (Number.isFinite(d) && d > 0) {
              setReported(d);
              onDuration?.(d);
            }
            if (span) seeker.seek(span.start); // show where the chosen part starts
          }}
          onTimeUpdate={onTimeUpdate}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
        />
        {activeTime !== null && (
          <span className="absolute top-3 left-3 rounded-md bg-ink-950/80 px-2 py-1 text-xs font-medium text-warn-400 tabular-nums">
            {active === 'start' ? 'Starts' : 'Ends'} at {formatClock(activeTime, true)}
          </span>
        )}
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={togglePlay}
          disabled={!span}
          aria-label={playing ? 'Pause' : 'Play the chosen part'}
          className="grid size-14 shrink-0 place-items-center rounded-lg bg-white/8 text-ink-50 ring-1 ring-white/10 hover:bg-white/14 disabled:opacity-40"
        >
          {playing ? <Pause className="size-5" /> : <Play className="size-5" />}
        </button>

        <div className="relative h-14 flex-1 touch-none select-none">
          {/* The time axis, inset by a handle's width on each side: the handles sit outside the chosen
              part (what lies between them is exactly what is located), even at the very start or end. */}
          <div
            ref={track}
            className="absolute inset-y-0 right-4 left-4"
            data-testid="trim-track"
            onPointerDown={(e) => {
              if (duration) seeker.seek(pointerTime(e.clientX));
            }}
          >
            {/* the whole video */}
            <div className="absolute inset-0 flex overflow-hidden rounded-lg bg-ink-800" aria-hidden>
              {frames.map((f, i) =>
                f ? (
                  <img
                    key={i}
                    src={f}
                    alt=""
                    className="h-full min-w-0 flex-1 object-cover"
                    draggable={false}
                  />
                ) : (
                  <div key={i} className="h-full flex-1 border-r border-ink-950/40 bg-ink-700/60" />
                ),
              )}
            </div>
            {/* cuts between takes */}
            {duration !== null &&
              takes
                .slice(1)
                .map(([t]) => (
                  <span
                    key={t}
                    className="pointer-events-none absolute inset-y-0 w-0.5 -translate-x-1/2 bg-ink-50/80"
                    style={{ left: `${fractionOf(t, duration) * 100}%` }}
                    aria-hidden
                  />
                ))}
            {/* outside the chosen part */}
            <div
              className="pointer-events-none absolute inset-y-0 left-0 rounded-l-lg bg-ink-950/70"
              style={{ width: `${startAt * 100}%` }}
            />
            <div
              className="pointer-events-none absolute inset-y-0 right-0 rounded-r-lg bg-ink-950/70"
              style={{ width: `${(1 - endAt) * 100}%` }}
            />
            {/* playhead */}
            {duration !== null && active === null && (
              <span
                className="pointer-events-none absolute -inset-y-1 w-0.5 -translate-x-1/2 rounded-full bg-white shadow"
                style={{ left: `${fractionOf(playhead, duration) * 100}%` }}
                aria-hidden
              />
            )}
            {span && duration !== null && (
              <div
                className="pointer-events-none absolute inset-y-0 border-y-[3px] border-warn-400"
                style={{ left: `${startAt * 100}%`, right: `${(1 - endAt) * 100}%` }}
              >
                {(['start', 'end'] as const).map((handle) => (
                  <HandleGrip
                    key={handle}
                    handle={handle}
                    time={handle === 'start' ? span.start : span.end}
                    duration={duration}
                    active={active === handle}
                    onGrab={onGrab}
                    onDrag={onDrag}
                    onRelease={() => setActive(null)}
                    onNudge={onNudge}
                  />
                ))}
              </div>
            )}
            {/* the frame under the dragged handle */}
            {activeTime !== null && duration !== null && (
              <div
                className="pointer-events-none absolute bottom-full mb-3 flex -translate-x-1/2 flex-col items-center gap-1"
                style={{ left: `${fractionOf(activeTime, duration) * 100}%` }}
                data-testid="trim-bubble"
              >
                <canvas
                  ref={bubble}
                  width={160}
                  height={90}
                  className="h-[72px] w-32 rounded-md bg-black shadow-lg ring-2 ring-warn-400"
                />
                <span className="rounded bg-ink-950/90 px-1.5 py-0.5 text-[11px] font-medium text-warn-400 tabular-nums">
                  {formatClock(activeTime, true)}
                </span>
              </div>
            )}
          </div>
        </div>
      </div>

      <div
        className="flex items-center justify-between text-xs text-ink-300 tabular-nums"
        data-testid="trim-times"
      >
        <span>{span ? formatClock(span.start, true) : '–'}</span>
        <span className="text-ink-400">
          {span && duration !== null
            ? `${(span.end - span.start).toFixed(1)} s of ${formatClock(duration)}`
            : 'Loading the video…'}
        </span>
        <span>{span ? formatClock(span.end, true) : '–'}</span>
      </div>

      {duration !== null && takes.length > 1 && (
        <div className="flex flex-wrap gap-1.5" role="group" aria-label="Takes">
          {takes.map((take, i) => (
            <button
              key={take[0]}
              type="button"
              onClick={() => {
                onSpanChange({ start: take[0], end: take[1] });
                seeker.seek(take[0]);
              }}
              aria-pressed={span ? isTake(span, take) : false}
              className={cn(
                'rounded-lg px-2.5 py-1 text-xs tabular-nums ring-1 transition-colors',
                span && isTake(span, take)
                  ? 'bg-warn-400/15 text-warn-400 ring-warn-400/50'
                  : 'bg-white/5 text-ink-200 ring-white/10 hover:bg-white/10',
              )}
            >
              Take {i + 1} · {formatClock(take[0])}–{formatClock(take[1])}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

interface HandleGripProps {
  handle: Handle;
  time: number;
  duration: number;
  active: boolean;
  onGrab(handle: Handle, e: PointerEvent<HTMLDivElement>): void;
  onDrag(handle: Handle, e: PointerEvent<HTMLDivElement>): void;
  onRelease(): void;
  onNudge(handle: Handle, e: KeyboardEvent<HTMLDivElement>): void;
}

function HandleGrip({ handle, time, duration, active, onGrab, onDrag, onRelease, onNudge }: HandleGripProps) {
  const start = handle === 'start';
  return (
    <div
      role="slider"
      tabIndex={0}
      aria-label={start ? 'Start of the flight' : 'End of the flight'}
      aria-valuemin={0}
      aria-valuemax={Math.round(duration * 10) / 10}
      aria-valuenow={Math.round(time * 10) / 10}
      aria-valuetext={formatClock(time, true)}
      className={cn(
        'pointer-events-auto absolute -inset-y-[3px] grid w-4 cursor-ew-resize place-items-center bg-warn-400 text-ink-950',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white',
        start ? 'right-full rounded-l-md' : 'left-full rounded-r-md', // outside the chosen part
        active && 'brightness-110',
      )}
      onPointerDown={(e) => onGrab(handle, e)}
      onPointerMove={(e) => onDrag(handle, e)}
      onPointerUp={onRelease}
      onPointerCancel={onRelease}
      onKeyDown={(e) => onNudge(handle, e)}
    >
      {start ? (
        <ChevronLeft className="size-4" strokeWidth={3} />
      ) : (
        <ChevronRight className="size-4" strokeWidth={3} />
      )}
    </div>
  );
}
