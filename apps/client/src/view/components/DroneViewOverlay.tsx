import { Columns2, X } from 'lucide-react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';

import { useSession } from '@/app/session/useSession';
import { fitDroneView, type Rect } from '@/domain/camera';
import type { Estimate, Pose } from '@/domain/model';

import { useMap } from '../MapContext';
import { Button } from '../ui/Button';
import { Slider } from '../ui/Slider';

/** Where the photo sits on screen so it lines up with the map camera at the same pose. */
function usePhotoRect(pose: Pose): [React.RefObject<HTMLDivElement | null>, Rect | null] {
  const ref = useRef<HTMLDivElement>(null);
  const [rect, setRect] = useState<Rect | null>(null);
  const { view } = useMap();
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const update = () => {
      setRect(fitDroneView(el.clientWidth, el.clientHeight, pose).photoRect);
      view.viewFromPose(pose); // the map's field of view depends on the window's aspect ratio too
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, [pose, view]);
  return [ref, rect];
}

export function DroneViewOverlay({ estimate, photoUrl }: { estimate: Estimate; photoUrl: string }) {
  const opacity = useSession((s) => s.overlayOpacity);
  const setOpacity = useSession((s) => s.setOverlayOpacity);
  const setDroneView = useSession((s) => s.setDroneView);
  const preview = useSession((s) => s.localPreviewUrl);
  const [swipe, setSwipe] = useState(false);
  const [ref, rect] = usePhotoRect(estimate.pose);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDroneView(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [setDroneView]);

  return (
    <div ref={ref} className="pointer-events-none absolute inset-0 z-[5]" data-testid="drone-view">
      {rect && (
        <img
          src={preview ?? photoUrl}
          alt="Your photo, overlaid on the 3D map"
          className="absolute select-none"
          style={{
            left: rect.x,
            top: rect.y,
            width: rect.width,
            height: rect.height,
            opacity: swipe ? 1 : opacity,
            clipPath: swipe ? `inset(0 ${100 - opacity * 100}% 0 0)` : undefined,
          }}
          draggable={false}
        />
      )}
      {swipe && rect && (
        <div
          className="absolute top-0 bottom-0 w-0.5 bg-accent-400 shadow-[0_0_12px_#5eead4]"
          style={{ left: rect.x + rect.width * opacity }}
        />
      )}
      <div className="glass pointer-events-auto absolute bottom-12 left-1/2 flex w-[min(520px,90vw)] -translate-x-1/2 items-center gap-4 px-4 py-3 max-md:top-16 max-md:bottom-auto max-md:w-[calc(100vw-1rem)] max-md:gap-2">
        <span className="shrink-0 text-xs text-ink-300">{swipe ? 'Swipe' : 'Photo'}</span>
        <Slider
          value={opacity}
          onValueChange={setOpacity}
          label={swipe ? 'Swipe position' : 'Photo opacity'}
        />
        <Button
          size="sm"
          variant={swipe ? 'primary' : 'ghost'}
          onClick={() => setSwipe((s) => !s)}
          icon={<Columns2 className="size-3.5" />}
          aria-pressed={swipe}
        >
          Swipe
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => setDroneView(false)}
          icon={<X className="size-3.5" />}
          aria-label="Exit drone view"
        >
          Exit
        </Button>
      </div>
    </div>
  );
}
