import { useLayoutEffect, useRef, useState, type RefObject } from 'react';

import { fitDroneView, type Rect } from '@/domain/camera';
import type { Pose } from '@/domain/model';

import { useMap } from '../MapContext';

/** Where the photo sits on screen so it lines up with the map camera at the same pose. */
export function usePhotoRect(pose: Pose): [RefObject<HTMLDivElement | null>, Rect | null] {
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
