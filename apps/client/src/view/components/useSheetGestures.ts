import { type PanInfo, useAnimate, useDragControls } from 'motion/react';
import { type PointerEvent, useRef } from 'react';

/** Let go of the sheet this far down (px), or while it moves down this fast (px/s), and it goes away. */
const HIDE_DISTANCE = 80;
const HIDE_SPEED = 500;
/** A swipe up this far (px) on the folded tab brings the sheet back. */
const SHOW_DISTANCE = 24;

/**
 * Finger gestures for the bottom sheet on a phone, on top of the taps that already work:
 * - pulling the grabber down: the sheet follows the finger (never up). Let go far or fast enough
 *   and it slides away; otherwise it springs back.
 * - swiping up on the folded tab: the sheet comes back.
 *
 * Spread `sheet` on the sheet (a motion element), `grabber` on its grabber button and `tab` on the
 * folded tab. Only the grabber starts a drag, so the content of the sheet still scrolls.
 */
export function useSheetGestures({ hide, show }: { hide(): void; show(): void }) {
  const controls = useDragControls();
  const [scope, animate] = useAnimate<HTMLElement>();
  // A mouse drag ends with a click on the grabber: that click is the end of the drag, not a tap.
  const dragging = useRef(false);

  return {
    sheet: {
      ref: scope,
      drag: 'y' as const,
      dragListener: false,
      dragControls: controls,
      dragConstraints: { top: 0, bottom: 0 },
      dragElastic: { top: 0, bottom: 1 },
      onDragStart: () => {
        dragging.current = true;
      },
      onDragEnd: (_event: unknown, { offset, velocity }: PanInfo) => {
        setTimeout(() => {
          dragging.current = false; // once that click has gone by
        });
        if (offset.y < HIDE_DISTANCE && velocity.y < HIDE_SPEED) return; // it springs back by itself
        const away = Math.max(scope.current.offsetHeight, offset.y);
        void animate(scope.current, { y: away, opacity: 0 }, { duration: 0.2, ease: 'easeOut' }).then(hide);
      },
    },
    grabber: {
      onPointerDown: (e: PointerEvent) => {
        controls.start(e);
      },
      onClick: () => {
        if (!dragging.current) hide();
      },
    },
    tab: {
      onPanEnd: (_event: unknown, { offset }: PanInfo) => {
        if (offset.y < -SHOW_DISTANCE) show();
      },
    },
  };
}
