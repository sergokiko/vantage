import { Eye, EyeOff, Pause, Play } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { useSession } from '@/app/session/useSession';
import { formatDuration } from '@/core/format';
import { fitDroneView, type Rect } from '@/domain/camera';
import { playbackWindow, within } from '@/domain/clip';
import type { Clip, FlightTrack } from '@/domain/model';
import { coveredSpans, poseAt } from '@/domain/track';

import { useMap } from '../MapContext';
import { Button } from '../ui/Button';
import { Slider } from '../ui/Slider';

/**
 * Video player synced with the 3D flight path; optionally rides along at the camera's pose.
 * It plays only the flight the user chose (the clip): its timeline starts at 0:00 there and stops at
 * its end, as if the video had been trimmed. Without a chosen part it covers the whole video.
 */
export function FlightDock({
  track,
  videoUrl,
  clip = null,
}: {
  track: FlightTrack;
  videoUrl: string;
  clip?: Clip | null;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const { view } = useMap();
  const t = useSession((s) => s.playbackTime);
  const setTime = useSession((s) => s.setPlaybackTime);
  const droneView = useSession((s) => s.droneView);
  const setDroneView = useSession((s) => s.setDroneView);
  const opacity = useSession((s) => s.overlayOpacity);
  const [playing, setPlaying] = useState(false);
  const [rect, setRect] = useState<Rect | null>(null);
  const [videoDuration, setVideoDuration] = useState(0);
  const start = track.samples[0]?.t ?? 0;
  const end = track.samples[track.samples.length - 1]?.t ?? 0;
  const part = playbackWindow(clip, videoDuration, end);
  const length = Math.max(0.1, part.end - part.start);
  const spans = within(coveredSpans(track), part);

  // Open where the camera was first located (a YouTube montage may start with an intro).
  useEffect(() => {
    setTime(start);
    if (video.current) video.current.currentTime = start;
  }, [start, setTime]);

  // Follow the video clock frame by frame while it plays; stop at the end of the chosen part.
  useEffect(() => {
    if (!playing) return undefined;
    let raf = 0;
    const tick = () => {
      const v = video.current;
      if (v) {
        if (v.currentTime >= part.end) {
          v.pause(); // the video overshoots by a frame or two: rest on the part's last moment
          v.currentTime = part.end;
        }
        setTime(Math.min(v.currentTime, part.end));
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, setTime, part.end]);

  // Ride along: map camera at the interpolated pose, video overlaid exactly on top.
  useEffect(() => {
    const el = stage.current;
    const at = poseAt(track, t);
    if (!droneView || !el || !at || at.gap) {
      if (!droneView) view.exitPoseView();
      setRect(null); // between takes the frame cannot be overlaid: the video goes back to the corner
      return;
    }
    view.viewFromPose(at.pose);
    setRect(fitDroneView(el.clientWidth, el.clientHeight, at.pose).photoRect);
  }, [droneView, t, track, view]);

  /** The video overshoots by a frame or two: rest on the part's last moment, not past it. */
  const stopAtEnd = (v: HTMLVideoElement) => {
    v.pause();
    v.currentTime = part.end;
  };

  const toggle = () => {
    const v = video.current;
    if (!v) return;
    if (!v.paused) {
      v.pause();
      return;
    }
    // From the start of the chosen part if outside it or at its end.
    if (v.currentTime < part.start || v.currentTime >= part.end - 0.05) v.currentTime = part.start;
    void v.play();
  };

  const seek = (s: number) => {
    const to = Math.min(part.end, Math.max(part.start, s));
    if (video.current) video.current.currentTime = to;
    setTime(to);
  };

  const at = poseAt(track, t);
  const sample = at && !at.gap ? track.samples[at.index] : undefined;

  return (
    <>
      <div ref={stage} className="pointer-events-none absolute inset-0 z-[5]">
        <video
          ref={video}
          src={videoUrl}
          muted
          playsInline
          preload="auto"
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          onSeeked={(e) => setTime(e.currentTarget.currentTime)}
          onTimeUpdate={(e) => {
            const v = e.currentTarget;
            if (!v.paused && v.currentTime >= part.end) stopAtEnd(v);
          }}
          onLoadedMetadata={(e) => {
            const v = e.currentTarget;
            setVideoDuration(Number.isFinite(v.duration) ? v.duration : 0);
            if (v.currentTime === 0 && start > 0) v.currentTime = start;
          }}
          className={
            droneView && rect
              ? 'absolute'
              : 'glass pointer-events-auto absolute right-4 bottom-[136px] w-[300px] rounded-xl max-md:top-32 max-md:right-2 max-md:bottom-auto max-md:w-40'
          }
          style={
            droneView && rect
              ? { left: rect.x, top: rect.y, width: rect.width, height: rect.height, opacity }
              : undefined
          }
          data-testid="flight-video"
        />
      </div>
      <div
        className="glass absolute right-4 bottom-10 z-10 flex w-[min(640px,calc(100vw-460px))] min-w-[340px] items-center gap-3 px-4 py-3 max-md:inset-x-2 max-md:top-16 max-md:bottom-auto max-md:w-auto max-md:min-w-0 max-md:gap-2 max-md:px-3"
        data-testid="flight-dock"
      >
        <Button
          size="sm"
          variant="primary"
          onClick={toggle}
          aria-label={playing ? 'Pause' : 'Play'}
          icon={playing ? <Pause className="size-4" /> : <Play className="size-4" />}
        />
        <span className="tnum w-20 shrink-0 text-xs text-ink-300" data-testid="flight-clock">
          {formatDuration(t - part.start)} / {formatDuration(part.end - part.start)}
        </span>
        <div className="relative flex grow items-center">
          {/* Stretches of the video where the camera was located (one per take). */}
          <div className="pointer-events-none absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2" aria-hidden>
            {spans.map(([from, to]) => (
              <span
                key={from}
                data-testid="located-span"
                className="absolute h-full rounded-full bg-accent-300/75"
                style={{
                  left: `${(100 * (from - part.start)) / length}%`,
                  width: `max(4px, ${(100 * (to - from)) / length}%)`,
                }}
              />
            ))}
          </div>
          <Slider
            value={Math.min(part.end, Math.max(part.start, t))}
            min={part.start}
            max={part.start + length}
            step={0.05}
            onValueChange={seek}
            label="Video time"
          />
        </div>
        <span className="tnum hidden w-16 shrink-0 text-right text-xs text-ink-300 sm:inline">
          {sample ? `${Math.round(sample.altitude?.aglM ?? sample.pose.position.height)} m` : 'not located'}
        </span>
        <Button
          size="sm"
          variant={droneView ? 'primary' : 'ghost'}
          onClick={() => setDroneView(!droneView)}
          aria-pressed={droneView}
          icon={droneView ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}
        >
          {droneView ? 'Exit' : 'Ride along'}
        </Button>
      </div>
    </>
  );
}
