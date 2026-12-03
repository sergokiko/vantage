import { useEffect, useState } from 'react';

import { filmstripTimes } from '@/domain/clip';

const FRAME_HEIGHT = 96; // drawn at twice the strip's height, for sharp thumbnails

/**
 * Frames spread over a video, for the trimmer's filmstrip. A hidden <video> seeks to the middle
 * of each slot and a canvas copies the frame; frames appear one by one as they are ready. Where
 * the browser cannot decode the video the strip simply stays empty: the handles still work.
 */
export function useFilmstrip(src: string, duration: number | null, count: number): (string | null)[] {
  const key = `${src}|${duration ?? ''}|${count}`;
  const [drawn, setDrawn] = useState<{ key: string; frames: Record<number, string> }>({
    key: '',
    frames: {},
  });

  useEffect(() => {
    if (!duration || count <= 0) return undefined;
    const times = filmstripTimes(duration, count);
    const run = { cancelled: false };
    const video = document.createElement('video');
    video.muted = true;
    video.playsInline = true;
    video.preload = 'auto';
    video.src = src;

    const once = (event: string) =>
      new Promise<void>((resolve, reject) => {
        const ok = () => {
          video.removeEventListener('error', bad);
          resolve();
        };
        const bad = () => {
          video.removeEventListener(event, ok);
          reject(new Error(`video ${event} failed`));
        };
        video.addEventListener(event, ok, { once: true });
        video.addEventListener('error', bad, { once: true });
      });

    void (async () => {
      try {
        await once('loadeddata');
        const canvas = document.createElement('canvas');
        canvas.height = FRAME_HEIGHT;
        canvas.width = Math.round(FRAME_HEIGHT * (video.videoWidth / video.videoHeight || 16 / 9));
        const ctx = canvas.getContext('2d');
        if (!ctx) return;
        for (const [i, t] of times.entries()) {
          const seeked = once('seeked');
          video.currentTime = t;
          await seeked;
          if (run.cancelled) return;
          ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
          const frame = canvas.toDataURL('image/jpeg', 0.7);
          setDrawn((prev) => ({ key, frames: { ...(prev.key === key ? prev.frames : {}), [i]: frame } }));
        }
      } catch {
        // Not decodable here (codec, network): no thumbnails.
      }
    })();

    return () => {
      run.cancelled = true;
      video.removeAttribute('src');
      video.load();
    };
  }, [key, src, duration, count]);

  const frames = drawn.key === key ? drawn.frames : {};
  return duration && count > 0 ? Array.from({ length: count }, (_, i) => frames[i] ?? null) : [];
}
